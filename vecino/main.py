import os
"""Che Vecino: mapa colaborativo de problemas del barrio (baches, calles anegadas, luz, agua, basurales)."""

import json
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlparse

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

from vecino import accounts, cache, cards, config, db, images, moderation, storage, weather
import pushkit
from vecino import notify
from vecino.categories import CATEGORIES, icon_html
from markupsafe import Markup
from vecino.security import (
    ADMIN_COOKIE, ADMIN_MAX_AGE, DEVICE_COOKIE, admin_enabled, admin_login_limiter, admin_login_ok,
    admin_token, device_key, flag_limiter, is_admin, new_device_id, report_limiter, require_admin,
    require_device, vote_limiter, login_limiter, signup_limiter, comment_limiter, geo_limiter,
)

PAGE = 10

BASE_DIR = Path(__file__).resolve().parent
log = __import__("logging").getLogger("vecino")


def fill_places(limit: int = 200) -> None:
    """Completa barrio y localidad de los reclamos que no los tienen (en segundo plano)."""
    from vecino import geocode, places
    try:
        fixed = db.reset_bad_places(places.is_valid)
        if fixed:
            log.info("Barrios/localidades a corregir: %s", fixed)
        for r in db.without_place(limit):
            place = geocode.reverse(r["lat"], r["lon"])
            if place is None:  # el servicio no responde: se reintenta en el próximo arranque
                return
            db.set_place(r["id"], *place)
    except Exception as exc:
        log.warning("No se pudieron completar los barrios: %s", exc)


def _fill_place_later(rid: str, lat: float, lon: float) -> None:
    import threading

    from vecino import geocode

    def work():
        place = geocode.reverse(lat, lon)
        if place is not None:
            try:
                db.set_place(rid, *place)
            except Exception:
                pass
    if config.INITIAL_LOAD:
        threading.Thread(target=work, daemon=True).start()


def _initial_load_if_empty() -> None:
    """Si faltan reclamos de los diarios en la base, los carga en segundo plano (no repite los que ya están)."""
    if not config.INITIAL_LOAD:
        return
    import threading
    try:
        from vecino import seed
        need_seed = db.count_sourced() < seed.count_items()
    except Exception as exc:  # por ejemplo, si todavía falta correr el SQL nuevo
        log.warning("Carga inicial de reclamos: no se pudo revisar la base (%s)", exc)
        return

    def work():
        if need_seed:
            seed.main()
        try:
            fixed = seed.fix_dates()
            if fixed:
                log.info("Reclamos de los diarios con la fecha de la nota: %s", fixed)
        except Exception as exc:
            log.warning("No se pudieron corregir las fechas de los reclamos de los diarios: %s", exc)
        fill_places()
    threading.Thread(target=work, daemon=True, name="carga-inicial").start()


@asynccontextmanager
async def lifespan(_):
    db.init_db()
    _initial_load_if_empty()
    if notify.ready():
        pushkit.every(30 * 60, notify.birthdays_job, "vecino-cumples")
    yield
    db.close_db()


app = FastAPI(title="Che, Vecino", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


def asset_version(folder) -> str:
    """Huella de los CSS y JS: cambia en cada versión y obliga al navegador a bajar los archivos nuevos."""
    import hashlib
    h = hashlib.sha1()
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.suffix in (".css", ".js"):
            h.update(p.read_bytes())
    return h.hexdigest()[:10]


ASSET_V = asset_version(BASE_DIR / "static")


def root(request: Request) -> str:
    return request.scope.get("root_path", "")


def base_url(request: Request) -> str:
    """URL pública de la app, con su prefijo (/vecino) si está montada. Para links e imágenes que se comparten."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL
    base, r = str(request.base_url).rstrip("/"), root(request)
    return base if not r or base.endswith(r) else base + r


def _ago(dt) -> str:
    """'hace 5 min', 'hace 3 h', 'hace 2 días' (para el feed)."""
    from datetime import datetime, timezone
    if not dt:
        return ""
    secs = (datetime.now(timezone.utc) - dt).total_seconds()
    if secs < 90:
        return "recién"
    if secs < 3600:
        return f"hace {int(secs // 60)} min"
    if secs < 86400:
        return f"hace {int(secs // 3600)} h"
    days = int(secs // 86400)
    return "ayer" if days == 1 else f"hace {days} días"


def _ctx(request: Request) -> dict:
    r = root(request)
    notify.ROOT = r
    me = accounts.current_user(request)
    return {
        "R": r,
        "V": ASSET_V,
        "CATEGORIES": CATEGORIES,
        "ico": lambda cat, cls="cat-ico": Markup(icon_html(cat, cls)),
        "photo_url": lambda key: storage.public_url(key, r),
        "days_open": cards.days_open,
        "ago": _ago,
        "is_admin": is_admin(request),
        "DEV_NAME": config.DEV_NAME,
        "DEV_URL": config.DEV_URL,
        "me": me,
        "unread": _unread(me),
        "PUSH_KEY": pushkit.public_key() if notify.ready() else "",
        "PUSH_TEST": os.getenv("PUSH_PRUEBA") == "1",
    }


def _unread(me: dict | None) -> int:
    if not me:
        return 0
    try:
        return cache.get(f"u:{me['id']}:unread", 60, lambda: db.unread_count(me))
    except Exception:
        return 0


templates = Jinja2Templates(directory=BASE_DIR / "templates", context_processors=[_ctx])
# Etiquetas para Google (URL canónica, verificación de Search Console). Ver seo.py.
__import__("seo").install(templates)
__import__("marcas").install(templates)


def page(request: Request, name: str, status_code: int = 200, **ctx):
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


# ---------------------------------------------------------------- Middlewares

def _csp() -> str:
    img = {"'self'", "data:", "blob:", f"https://{urlparse(config.TILES_URL.replace('{s}', 'a')).netloc}"}
    if storage.USE_SUPABASE:
        img.add(config.SUPABASE_URL)
    return (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        f"img-src {' '.join(sorted(img))}; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
        "frame-ancestors 'none'; form-action 'self'; base-uri 'none'; object-src 'none'"
    )


CSP = _csp()


@app.middleware("http")
async def guard(request: Request, call_next):
    # 1) Pedidos que modifican datos solo desde esta misma web (además de SameSite=Lax).
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin and urlparse(origin).netloc != request.url.netloc:
            return Response("Origen no permitido", status_code=403)

    # 2) Identificador anónimo del dispositivo (para no votar dos veces). Cookie aleatoria, sin datos.
    new_id = None
    if not request.cookies.get(DEVICE_COOKIE):
        new_id = new_device_id()
        request.scope["cv_new_device"] = new_id

    response = await call_next(request)

    if new_id:
        response.set_cookie(DEVICE_COOKIE, new_id, max_age=60 * 60 * 24 * 730, httponly=True,
                            samesite="lax", secure=config.IS_PROD, path=root(request) or "/")
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(self), camera=(self), microphone=()"
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    wants_json = request.url.path.startswith(f"{root(request)}/api/") or \
        "application/json" in request.headers.get("accept", "")
    if wants_json:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    if request.headers.get("HX-Request"):
        return HTMLResponse(str(exc.detail), status_code=exc.status_code)
    return page(request, "error.html", status_code=exc.status_code, message=exc.detail)


# ---------------------------------------------------------------- Helpers

def _in_zone(lat: float, lon: float) -> bool:
    s, w, n, e = config.BBOX
    return s <= lat <= n and w <= lon <= e


def _report_or_404(rid: str, allow_hidden: bool = False) -> dict:
    report = db.get_report(rid[:20])
    if not report or (report["hidden"] and not allow_hidden):
        raise HTTPException(404, "Ese reporte no existe o fue retirado.")
    return report


def _share(request: Request, report: dict) -> dict:
    url = f"{base_url(request)}/r/{report['id']}"
    cat = CATEGORIES[report["category"]]["name"].lower()
    days = cards.days_open(report)
    if report["status"] == "resuelto":
        text = f"¡Lo arreglaron! Este reclamo de {cat} se resolvió después de {days} días. Reclamar sirve:"
    elif days >= 1:
        text = f"{days} días sin resolver: {cat}. Ya somos {report['me_too']} vecinos reclamando. ¿A vos también te pasa?"
    else:
        text = f"Reporté un problema de {cat} en el barrio. ¿A vos también te pasa? Sumate:"
    return {
        "share_url": url,
        "share_text": text,
        "wa_url": "https://wa.me/?text=" + quote(f"{text} {url}", safe=""),
        "card_url": f"{root(request)}/r/{report['id']}/tarjeta.png",
        **_birthday_share(request, report, url, cat),
    }


def _birthday_share(request: Request, report: dict, url: str, cat: str) -> dict:
    m = db.milestone(cards.days_open(report)) if report["status"] == "abierto" else None
    if not m:
        return {}
    text = f"Feliz cumple: este reclamo de {cat} cumple {m} días sin arreglo. ¿A vos también te pasa? Sumate:"
    return {"cumple_text": text, "cumple_url": f"{root(request)}/r/{report['id']}/cumple.png",
            "cumple_wa": "https://wa.me/?text=" + quote(f"{text} {url}", safe="")}


def _marker(report: dict, r: str) -> dict:
    return {
        "id": report["id"], "c": report["category"], "lat": round(report["lat"], 6), "lon": round(report["lon"], 6),
        "s": report["status"], "n": report["me_too"], "d": cards.days_open(report),
        "u": f"{r}/r/{report['id']}",
    }


# ---------------------------------------------------------------- Páginas

FEED_TABS = {"cerca": "Cerca tuyo", "recientes": "Recientes", "reclamados": "Más reclamados"}


def _feed_items(tab: str, me: dict | None, offset: int) -> list[dict]:
    if tab == "cerca":
        if not me or me.get("zone_lat") is None:
            return []
        return db.zone_reports(me["zone_lat"], me["zone_lon"], me["zone_radius"] or 1000, PAGE, offset)
    if tab == "reclamados":
        return db.top_reports(PAGE, offset=offset)
    return db.recent_reports(PAGE, offset)


def _default_tab(me: dict | None) -> str:
    return "cerca" if me and me.get("zone_lat") is not None else "recientes"


@app.get("/", response_class=HTMLResponse)
async def home(request: Request, ver: str = ""):
    me = accounts.current_user(request)
    tab = ver if ver in FEED_TABS else _default_tab(me)
    zone = (me["zone_lat"], me["zone_lon"]) if me and me.get("zone_lat") is not None else None
    clima = await run_in_threadpool(weather.current, *(zone or ()))
    floods = db.flood_history(50) if clima and clima["alert"] else []
    return page(request, "feed.html", tab=tab, tabs=FEED_TABS, items=_feed_items(tab, me, 0), offset=0,
                stats=cache.get("home:stats", 20, db.stats), clima=clima, floods=floods,
                zone_set=bool(me and me.get("zone_lat") is not None),
                top=cache.get("home:top", 20, lambda: db.top_reports(5)),
                cumples=cache.get("home:cumples", 300, db.birthdays))


@app.get("/feed", response_class=HTMLResponse)
async def feed_more(request: Request, ver: str = "recientes", desde: int = 0):
    me = accounts.current_user(request)
    tab = ver if ver in FEED_TABS else "recientes"
    offset = max(0, min(desde, 500))
    return page(request, "partials/feed_page.html", tab=tab, items=_feed_items(tab, me, offset), offset=offset)


@app.get("/mapa", response_class=HTMLResponse)
async def map_page(request: Request, tipo: str = ""):
    return page(request, "mapa.html", tipo=tipo if tipo in CATEGORIES else "",
                map_cfg=json.dumps({"center": config.CENTER, "bbox": config.BBOX, "tiles": config.TILES_URL,
                                    "attribution": config.TILES_ATTRIBUTION,
                                    "api": f"{root(request)}/api/reportes",
                                    "only": tipo if tipo in CATEGORIES else "",
                                    "floods": [[round(f["lat"], 5), round(f["lon"], 5), f["me_too"]]
                                               for f in db.flood_history()] if tipo == "anegada" else [],
                                    "cats": {k: [c["svg"], c["name"]] for k, c in CATEGORIES.items()}}))


@app.get("/reportar", response_class=HTMLResponse)
async def report_form(request: Request):
    return page(request, "report_form.html", zone=config.ZONE_NAME,
                map_cfg=json.dumps({"center": config.CENTER, "bbox": config.BBOX, "tiles": config.TILES_URL,
                                    "attribution": config.TILES_ATTRIBUTION,
                                    "post": f"{root(request)}/api/reportes", "root": root(request)}))


@app.get("/reclamados", response_class=HTMLResponse)
async def most_claimed(request: Request, tipo: str = ""):
    cat = tipo if tipo in CATEGORIES else None
    return page(request, "top.html", top=db.top_reports(20, cat), selected=cat or "")


@app.get("/privacidad", response_class=HTMLResponse)
async def privacy(request: Request):
    return page(request, "privacy.html")


@app.get("/offline", response_class=HTMLResponse)
async def offline(request: Request):
    return page(request, "offline.html")


@app.get("/r/{rid}", response_class=HTMLResponse)
async def report_page(request: Request, rid: str):
    report = _report_or_404(rid)
    kinds = db.voter_kinds(report["id"], device_key(request))
    return page(request, "report.html", r=report, kinds=kinds, cat=CATEGORIES[report["category"]],
                days=cards.days_open(report), threshold=config.RESOLVE_THRESHOLD,
                comments=db.list_comments(report["id"]), official_url=config.OFFICIAL_CLAIM_URL,
                cumple=db.milestone(cards.days_open(report)) if report["status"] == "abierto" else None,
                official_name=config.OFFICIAL_CLAIM_NAME,
                og_image=f"{base_url(request)}/r/{report['id']}/tarjeta.png",
                map_cfg=json.dumps({"tiles": config.TILES_URL, "attribution": config.TILES_ATTRIBUTION,
                                    "point": [report["lat"], report["lon"]], "c": report["category"],
                                    "svg": CATEGORIES[report["category"]]["svg"]}),
                **_share(request, report))


@app.get("/r/{rid}/tarjeta.png")
async def report_card(request: Request, rid: str):
    report = _report_or_404(rid)
    photo = storage.load(report["photo_key"]) if report["photo_key"] else None
    png = cards.report_card(report, photo, urlparse(base_url(request)).netloc)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/r/{rid}/cumple.png")
async def birthday_card(request: Request, rid: str):
    report = _report_or_404(rid)
    days = cards.days_open(report)
    m = db.milestone(days)
    if not m or report["status"] != "abierto":
        raise HTTPException(404, "Este reclamo todavía no cumple años.")
    photo = storage.load(report["photo_key"]) if report["photo_key"] else None
    png = cards.birthday_card(report, photo, urlparse(base_url(request)).netloc, m)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/barrios", response_class=HTMLResponse)
async def places(request: Request, por: str = "barrio"):
    by = "localidad" if por == "localidad" else "barrio"
    rows = cache.get(f"home:places:{by}", 120, lambda: db.place_ranking(by))
    return page(request, "barrios.html", rows=rows, by=by)


@app.get("/foto/{key:path}")
async def local_photo(key: str):
    # Solo en desarrollo: en producción las fotos se sirven desde Supabase Storage.
    if storage.USE_SUPABASE or not storage.local_exists(key):
        raise HTTPException(404, "Foto no encontrada.")
    return FileResponse(storage._safe_local_path(key), media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ---------------------------------------------------------------- API

@app.get("/api/reportes")
async def api_reports(request: Request, bbox: str = ""):
    try:
        s, w, n, e = (float(x) for x in bbox.split(","))
    except ValueError:
        s, w, n, e = config.BBOX
    if n - s > 1 or e - w > 1:  # vista demasiado grande: se limita a la zona
        s, w, n, e = config.BBOX
    r = root(request)
    return JSONResponse([_marker(x, r) for x in db.reports_in_bbox(s, w, n, e)],
                        headers={"Cache-Control": "no-store"})


@app.get("/api/buscar")
async def search_address(request: Request, q: str = ""):
    """Busca una dirección dentro del Chaco (OpenStreetMap). El navegador nunca habla con terceros."""
    q = " ".join(q.split())[:120]
    if len(q) < 3:
        return JSONResponse([])
    geo_limiter.check(request, "Demasiadas búsquedas seguidas. Esperá un minuto.")
    from vecino import geocode
    hits = await run_in_threadpool(geocode.search, q, 6, False)
    if hits is None:
        return JSONResponse({"error": "El buscador de direcciones no responde. Mové el mapa a mano."}, status_code=503)
    return JSONResponse(hits, headers={"Cache-Control": "no-store"})


@app.get("/app/qr.svg")
async def app_qr(request: Request):
    from vecino import qr
    return Response(qr.svg(f"{base_url(request)}/app"), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/reportes")
async def api_create(
    request: Request,
    category: str = Form(...),
    lat: float = Form(...),
    lon: float = Form(...),
    description: str = Form(""),
    address: str = Form(""),
    force: int = Form(0),
    photo: UploadFile | None = File(None),
):
    voter = require_device(request)
    if category not in CATEGORIES:
        raise HTTPException(400, "Elegí qué tipo de problema es.")
    if not _in_zone(lat, lon):
        raise HTTPException(400, f"Por ahora Che Vecino funciona en {config.ZONE_NAME}.")
    description = " ".join(description.split())[:280] or None
    address = " ".join(address.split())[:80] or None

    if not force:
        dups = db.nearby_open(category, lat, lon)
        if dups:
            r = root(request)
            return JSONResponse({"duplicates": [
                {**_marker(d, r), "dist": round(db.distance_m(lat, lon, d["lat"], d["lon"])),
                 "address": d.get("address") or "", "photo": storage.public_url(d["photo_key"], r)}
                for d in dups]})

    report_limiter.check(request, "Llegaste al máximo de reportes por hora. Gracias por ayudar: probá más tarde.")

    photo_key = None
    if photo is not None and photo.filename:
        data = await photo.read(config.MAX_UPLOAD_BYTES + 1)
        if len(data) > config.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "La foto es muy pesada (máximo 8 MB).")
        if data:
            try:
                clean = images.process_upload(data)
            except images.InvalidImage as exc:
                raise HTTPException(400, str(exc)) from exc
            photo_key = storage.new_key()
            storage.save(photo_key, clean)

    rid = secrets.token_urlsafe(6)
    me = accounts.current_user(request)
    report = db.create_report(rid, category, lat, lon, description, address, photo_key, voter,
                              user_id=me["id"] if me else None)
    _fill_place_later(report["id"], lat, lon)
    notify.new_in_zone(report)
    return JSONResponse({"id": report["id"], "url": f"{root(request)}/r/{report['id']}"}, status_code=201)


# ---------------------------------------------------------------- Comentarios y reclamo oficial

def _comments_partial(request: Request, report: dict, error: str = "", status_code: int = 200):
    return page(request, "partials/comments.html", status_code=status_code, r=report,
                comments=db.list_comments(report["id"]), error=error)


@app.post("/r/{rid}/comentar", response_class=HTMLResponse)
async def comment(request: Request, rid: str, texto: str = Form("")):
    me = accounts.require_user(request)
    report = _report_or_404(rid)
    comment_limiter.check(request, "Muchos comentarios seguidos. Esperá unos minutos.")
    if db.recent_comment_count(me["id"]) >= 10:
        raise HTTPException(429, "Muchos comentarios seguidos. Esperá unos minutos.")
    try:
        body = moderation.check_comment(texto)
    except ValueError as exc:
        return _comments_partial(request, report, error=str(exc), status_code=422)
    db.add_comment(report["id"], me["id"], body)
    notify.comment(report, me, body)
    return _comments_partial(request, db.get_report(report["id"]))


@app.post("/r/{rid}/foto")
async def add_photo(request: Request, rid: str, photo: UploadFile = File(...)):
    """Un vecino con cuenta le suma la foto a un reclamo que no tenía (por ejemplo, los tomados de los diarios)."""
    me = accounts.require_user(request)
    report_limiter.check(request, "Subiste muchas fotos seguidas. Probá más tarde.")
    report = _report_or_404(rid)
    if report["photo_key"]:
        raise HTTPException(409, "Este reclamo ya tiene foto.")
    data = await photo.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "La foto es muy pesada (máximo 8 MB).")
    try:
        clean = images.process_upload(data)
    except images.InvalidImage as exc:
        raise HTTPException(400, str(exc)) from exc
    key = storage.new_key()
    storage.save(key, clean)
    db.set_photo(report["id"], key, me["id"])
    return RedirectResponse(f"{root(request)}/r/{report['id']}?foto=1", status_code=303)


@app.post("/c/{cid}/denunciar", response_class=HTMLResponse)
async def flag_comment(request: Request, cid: int):
    me = accounts.require_user(request)
    flag_limiter.check(request)
    c = db.get_comment(cid)
    if not c:
        raise HTTPException(404, "Ese comentario no existe.")
    db.flag_comment(cid, me["id"])
    return HTMLResponse('<p class="small muted">Gracias, lo vamos a revisar.</p>')


OFFICIAL_RE = re.compile(r"^[A-Za-z0-9/._ -]{3,30}$")


@app.post("/r/{rid}/reclamo-oficial", response_class=HTMLResponse)
async def official_claim(request: Request, rid: str, numero: str = Form("")):
    accounts.require_user(request)
    report = _report_or_404(rid)
    numero = " ".join(numero.split())
    if not OFFICIAL_RE.match(numero):
        raise HTTPException(400, "Escribí el número de reclamo tal como te lo dio la Municipalidad (solo letras, números y guiones).")
    db.admin_set(report["id"], official_ref=numero)
    report = db.get_report(report["id"])
    return page(request, "partials/official.html", r=report, official_url=config.OFFICIAL_CLAIM_URL,
                official_name=config.OFFICIAL_CLAIM_NAME)


VOTE_KINDS = {"metoo": "metoo", "arreglado": "resolved", "denunciar": "flag"}


@app.post("/r/{rid}/{action}", response_class=HTMLResponse)
async def vote(request: Request, rid: str, action: str):
    kind = VOTE_KINDS.get(action)
    if not kind:
        raise HTTPException(404, "Acción desconocida.")
    voter = require_device(request)
    (flag_limiter if kind == "flag" else vote_limiter).check(request)
    report = _report_or_404(rid)
    if kind == "metoo" and report["status"] != "abierto":
        raise HTTPException(400, "Este problema ya figura como resuelto.")
    was = report["status"]
    _, report = db.add_vote(report["id"], voter, kind)
    if was != "resuelto" and report["status"] == "resuelto":
        notify.resolved(report)
    if report["hidden"]:
        return HTMLResponse('<p class="note">Gracias. El reporte quedó oculto hasta que lo revisemos.</p>')
    kinds = db.voter_kinds(report["id"], voter)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"id": report["id"], "me_too": report["me_too"], "status": report["status"]})
    return page(request, "partials/actions.html", r=report, kinds=kinds, days=cards.days_open(report),
                threshold=config.RESOLVE_THRESHOLD, cat=CATEGORIES[report["category"]], **_share(request, report))


# ---------------------------------------------------------------- Cuentas

NEXT_RE = re.compile(r"^/(?!/)[A-Za-z0-9/_?=&.-]{0,120}$")


def _next_url(request: Request, nxt: str) -> str:
    # Solo rutas internas de esta app, relativas a su prefijo (evita redirecciones a otros sitios).
    return root(request) + (nxt if NEXT_RE.match(nxt or "") else "/")


@app.get("/entrar", response_class=HTMLResponse)
async def login_page(request: Request, sig: str = "/"):
    return page(request, "login.html", mode="entrar", nxt=sig)


@app.get("/registrarme", response_class=HTMLResponse)
async def signup_page(request: Request, sig: str = "/"):
    return page(request, "login.html", mode="registrarme", nxt=sig)


@app.post("/entrar")
async def login(request: Request, apodo: str = Form(""), clave: str = Form(""), sig: str = Form("/")):
    login_limiter.check(request, "Demasiados intentos. Esperá 15 minutos.")
    user = accounts.authenticate(apodo, clave)
    if not user or user["banned"]:
        return page(request, "login.html", status_code=401, mode="entrar", nxt=sig, apodo=apodo,
                    error="El apodo o la contraseña no coinciden.")
    resp = RedirectResponse(_next_url(request, sig), status_code=303)
    accounts.set_session(resp, request, user)
    return resp


@app.post("/registrarme")
async def signup(request: Request, apodo: str = Form(""), clave: str = Form(""), sig: str = Form("/"),
                 acepto: str = Form("")):
    signup_limiter.check(request, "Se crearon muchas cuentas desde esta conexión. Probá más tarde.")
    if not acepto:
        return page(request, "login.html", status_code=422, mode="registrarme", nxt=sig, apodo=apodo,
                    error="Para crear la cuenta tenés que aceptar las reglas de convivencia.")
    try:
        user = accounts.register(apodo, clave)
    except accounts.AccountError as exc:
        return page(request, "login.html", status_code=422, mode="registrarme", nxt=sig, apodo=apodo, error=str(exc))
    resp = RedirectResponse(_next_url(request, sig if sig != "/" else "/perfil?nuevo=1"), status_code=303)
    accounts.set_session(resp, request, user)
    return resp


@app.post("/salir")
async def logout(request: Request):
    resp = RedirectResponse(f"{root(request)}/", status_code=303)
    accounts.clear_session(resp, request)
    return resp


@app.get("/perfil", response_class=HTMLResponse)
async def profile(request: Request, nuevo: int = 0):
    me = accounts.current_user(request)
    if not me:
        return RedirectResponse(f"{root(request)}/entrar?sig=/perfil", status_code=303)
    return page(request, "profile.html", mine=db.user_reports(me["id"]), radii=config.ZONE_RADII, nuevo=nuevo,
                map_cfg=json.dumps({"center": [me["zone_lat"], me["zone_lon"]] if me["zone_lat"] is not None
                                    else config.CENTER, "tiles": config.TILES_URL,
                                    "attribution": config.TILES_ATTRIBUTION, "radius": me["zone_radius"] or 1000}))


@app.post("/perfil/zona")
async def set_zone(request: Request, lat: float = Form(...), lon: float = Form(...), radio: int = Form(1000)):
    me = accounts.require_user(request)
    if not _in_zone(lat, lon):
        raise HTTPException(400, f"Por ahora Che Vecino funciona en {config.ZONE_NAME}.")
    radio = radio if radio in config.ZONE_RADII else 1000
    db.set_zone(me["id"], lat, lon, radio)
    return RedirectResponse(f"{root(request)}/?ver=cerca", status_code=303)


@app.post("/perfil/borrar")
async def delete_account(request: Request, confirmo: str = Form("")):
    me = accounts.require_user(request)
    if confirmo.strip().lower() != me["username"].lower():
        raise HTTPException(400, "Para borrar la cuenta escribí tu apodo exactamente igual.")
    db.delete_user(me["id"])
    resp = RedirectResponse(f"{root(request)}/", status_code=303)
    accounts.clear_session(resp, request)
    return resp


@app.get("/novedades", response_class=HTMLResponse)
async def notifications(request: Request):
    me = accounts.current_user(request)
    if not me:
        return RedirectResponse(f"{root(request)}/entrar?sig=/novedades", status_code=303)
    items = db.notifications(me)
    db.touch_user(me["id"])
    return page(request, "notifications.html", items=items, unread=0)


# ---------------------------------------------------------------- PWA

@app.get("/manifest.webmanifest")
async def manifest(request: Request):
    r = root(request)
    data = {
        "name": "Che, Vecino",
        "short_name": "Che, Vecino",
        "description": "Reportá baches, calles anegadas, cortes de luz y agua, y basurales de tu barrio.",
        "id": f"{r}/",
        "start_url": f"{r}/?app=1",
        "scope": f"{r}/",
        "display": "standalone",
        "orientation": "portrait",
        "lang": "es-AR",
        "background_color": "#F4F4F1",
        "theme_color": "#1F2226",
        "icons": [
            {"src": f"{r}/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": f"{r}/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": f"{r}/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
        "shortcuts": [{"name": "Reportar un problema", "url": f"{r}/reportar"}],
    }
    return JSONResponse(data, media_type="application/manifest+json")


@app.get("/app", response_class=HTMLResponse)
async def app_page(request: Request):
    return page(request, "app.html")


@app.get("/sw.js")
async def service_worker(request: Request):
    # El service worker se sirve desde la raíz de la app para controlar todas sus páginas.
    js = (BASE_DIR / "static" / "sw.js").read_text().replace("__ROOT__", root(request)).replace("__V__", ASSET_V)
    return Response(js, media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": f"{root(request)}/"})


# ---------------------------------------------------------------- Panel de moderación

@app.get("/admin", response_class=HTMLResponse)
async def admin_home(request: Request, ver: str = "pendientes"):
    if not admin_enabled():
        raise HTTPException(404, "Página no encontrada.")
    if not is_admin(request):
        return page(request, "admin_login.html")
    return page(request, "admin.html", items=db.admin_list(ver) if ver != "comentarios" else [], ver=ver,
                stats=db.stats(), comments=db.admin_comments() if ver == "comentarios" else [])


@app.post("/admin/c/{cid}/{action}")
async def admin_comment(request: Request, cid: int, action: str):
    require_admin(request)
    c = db.get_comment(cid)
    if not c:
        raise HTTPException(404, "Ese comentario no existe.")
    if action == "ocultar":
        db.set_comment_hidden(cid, True)
    elif action == "mostrar":
        db.set_comment_hidden(cid, False)
    elif action == "bloquear-usuario":
        db.set_banned(c["user_id"], True)
        db.set_comment_hidden(cid, True)
    else:
        raise HTTPException(400, "Acción desconocida.")
    return RedirectResponse(f"{root(request)}/admin?ver=comentarios", status_code=303)


@app.post("/admin/entrar")
async def admin_login(request: Request, clave: str = Form(...)):
    if not admin_enabled():
        raise HTTPException(404, "Página no encontrada.")
    admin_login_limiter.check(request, "Demasiados intentos. Esperá 15 minutos.")
    if not admin_login_ok(clave):
        return page(request, "admin_login.html", status_code=401, error="Clave incorrecta.")
    resp = RedirectResponse(f"{root(request)}/admin", status_code=303)
    resp.set_cookie(ADMIN_COOKIE, admin_token(), max_age=ADMIN_MAX_AGE, httponly=True, samesite="strict",
                    secure=config.IS_PROD, path=root(request) or "/")
    return resp


@app.post("/admin/salir")
async def admin_logout(request: Request):
    resp = RedirectResponse(f"{root(request)}/", status_code=303)
    resp.delete_cookie(ADMIN_COOKIE, path=root(request) or "/")
    return resp


@app.post("/admin/cargar-iniciales")
async def admin_seed(request: Request):
    """Carga en segundo plano los reclamos de público conocimiento (docs en vecino/seed.py)."""
    require_admin(request)
    import threading

    from vecino import seed
    threading.Thread(target=seed.main, daemon=True).start()
    return RedirectResponse(f"{root(request)}/admin?ver=recientes&cargando=1", status_code=303)


@app.post("/admin/r/{rid}/{action}")
async def admin_action(request: Request, rid: str, action: str):
    require_admin(request)
    report = _report_or_404(rid, allow_hidden=True)
    from datetime import datetime, timezone

    if action == "ocultar":
        db.admin_set(report["id"], hidden=True, hidden_reason="moderación")
    elif action == "mostrar":
        db.admin_set(report["id"], hidden=False, hidden_reason=None, flags=0)
    elif action == "borrar-foto" and report["photo_key"]:
        storage.delete(report["photo_key"])
        db.admin_set(report["id"], photo_key=None)
    elif action == "resolver":
        updated = db.admin_set(report["id"], status="resuelto", resolved_at=datetime.now(timezone.utc))
        if report["status"] != "resuelto" and updated:
            notify.resolved(updated)
    elif action == "reabrir":
        db.admin_set(report["id"], status="abierto", resolved_at=None)
    else:
        raise HTTPException(400, "Acción desconocida.")
    return RedirectResponse(f"{root(request)}/admin?ver={request.query_params.get('ver', 'pendientes')}",
                            status_code=303)


# ---------------------------------------------------------------- Avisos push

@app.post("/push/suscribir")
async def push_subscribe(request: Request):
    if not notify.ready():
        raise HTTPException(404, "Los avisos no están activados en este servidor.")
    vote_limiter.check(request)
    try:
        data = await request.json()
    except Exception:
        data = None
    sub = pushkit.valid_subscription(data if isinstance(data, dict) else {})
    if not sub:
        raise HTTPException(400, "Suscripción inválida.")
    me = accounts.current_user(request)
    db.save_push(sub, me["id"] if me else None, device_key(request))
    return Response(status_code=204)


@app.post("/push/prueba")
async def push_test(request: Request):
    if os.getenv("PUSH_PRUEBA") != "1":           # solo en desarrollo
        raise HTTPException(404, "No encontrado.")
    """Manda un aviso de prueba solo a la suscripción de quien lo pide (para comprobar que llegan)."""
    if not notify.ready():
        raise HTTPException(404, "Los avisos no están activados en este servidor.")
    flag_limiter.check(request)
    try:
        endpoint = str((await request.json())["endpoint"])[:1000]
    except Exception:
        raise HTTPException(400, "Falta la suscripción.")
    sub = db.get_push(endpoint)
    if not sub:
        raise HTTPException(404, "Este dispositivo no tiene los avisos activados.")
    pushkit.send([sub], {"title": "¡Funciona! 🎉", "body": "Así te van a llegar los avisos de Che, Vecino.",
                         "url": f"{root(request)}/novedades", "tag": "prueba"}, on_gone=db.delete_push)
    return Response(status_code=204)


@app.post("/push/baja")
async def push_unsubscribe(request: Request):
    try:
        data = await request.json()
        endpoint = str(data["endpoint"])[:1000]
    except Exception:
        raise HTTPException(400, "Falta la suscripción.")
    db.delete_push(endpoint)
    return Response(status_code=204)


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    try:
        db.ping()
    except Exception:
        return JSONResponse({"status": "error", "db": "sin conexión"}, status_code=503)
    return {"status": "ok", "db": "ok"}
