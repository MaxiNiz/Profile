import os
import random
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import pushkit
from itsdangerous import URLSafeSerializer
from vota import db, share
from vota.data import decide, glossary, questions
from vota.security import clean_alias, create_limiter, play_limiter

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
SECRET_KEY = os.getenv("VOTA_SECRET_KEY") or os.getenv("SECRET_KEY") or "dev-solo-local-cambiar"
IS_PROD = os.getenv("ENV", "dev") == "prod"

SOLO_LEN = 8
CHALLENGE_LEN = 10
LIGA_LEN = 10
LIGA_CREATOR = "Votá Informado"
NATIONAL_ELECTION = "2027-10-24"  # cuarto domingo de octubre (Código Electoral Nacional)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if push_ready():
        pushkit.every(30 * 60, liga_push_job, "vota-liga")
    yield
    db.close_db()


app = FastAPI(title="Votá Informado", lifespan=lifespan,
              docs_url=None if IS_PROD else "/docs", redoc_url=None)

# Sesión en cookie firmada: el servidor calcula puntajes y tiempos; el navegador no puede editarlos.
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, session_cookie="vota_session", same_site="lax",
                   https_only=IS_PROD, max_age=60 * 60 * 2)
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
PUSH_ROOT = os.getenv("VOTA_PREFIJO", "" if os.getenv("VOTA_HOSTS") else "/vota")   # para los avisos programados, que no tienen pedido propio


def push_ready() -> bool:
    return pushkit.enabled() and db.PUSH_READY


def _root_ctx(request: Request) -> dict:
    # Prefijo donde está montada la app ("/vota" en el servidor compartido, "" con dominio propio).
    global PUSH_ROOT
    PUSH_ROOT = request.scope.get("root_path", "")
    return {"R": request.scope.get("root_path", ""), "V": ASSET_V,
            "PUSH_KEY": pushkit.public_key() if push_ready() else "",
            "PUSH_TEST": os.getenv("PUSH_PRUEBA") == "1",
            "DEV_NAME": os.getenv("DESARROLLO_NOMBRE", "William Wilson"), "DEV_URL": os.getenv("DESARROLLO_URL") or (os.getenv("SITIO_URL") or "").rstrip("/") + "/"}


templates = Jinja2Templates(directory=BASE_DIR / "templates", context_processors=[_root_ctx])
templates.env.globals["categories"] = questions.CATEGORIES
# Etiquetas para Google (URL canónica, verificación de Search Console). Ver seo.py.
__import__("seo").install(templates)
__import__("marcas").install(templates)


def _pct(stats: dict, idx: int) -> int:
    total = sum(stats.values())
    return round(stats.get(idx, 0) * 100 / total) if total else 0


templates.env.globals["pct"] = _pct


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"
    )
    return response


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    # HTMX muestra el mensaje en un aviso; una navegación normal ve una página de error.
    if request.headers.get("HX-Request"):
        return HTMLResponse(str(exc.detail), status_code=exc.status_code)
    return templates.TemplateResponse(request, "error.html", {"message": exc.detail},
                                      status_code=exc.status_code)


def page(request: Request, name: str, **ctx):
    return templates.TemplateResponse(request, name, ctx)


def root(request: Request) -> str:
    return request.scope.get("root_path", "")


def base_url(request: Request) -> str:
    # URL pública de esta app, con su prefijo (/vota). VOTA_PUBLIC_URL solo hace falta si el proxy
    # no informa bien el dominio.
    if os.getenv("VOTA_PUBLIC_URL"):
        return os.getenv("VOTA_PUBLIC_URL").rstrip("/")
    base, r = str(request.base_url).rstrip("/"), root(request)
    return base if not r or base.endswith(r) else base + r


def _share_ctx(request: Request, result: dict) -> dict:
    base = base_url(request)
    url = f"{base}/r/{result['id']}"
    text = share.share_text(result)
    return {
        "share_url": url,
        "share_text": text,
        "targets": share.share_targets(url, text),
        "story_url": f"{root(request)}/r/{result['id']}/story.png",
        "result_id": result["id"],
    }


# ---------------------------------------------------------------- Páginas

# ---------------------------------------------------------------- Liga semanal

def liga_code(today: date | None = None) -> str:
    """Una liga por semana (lunes a domingo, hora argentina), con las mismas 10 preguntas para todos."""
    today = today or (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    year, week, _ = today.isocalendar()
    return f"liga-{year}-{week:02d}"


def liga_ids(code: str) -> list[int]:
    pool = sorted(questions.ids_for("gobiernos"))
    return random.Random(code).sample(pool, min(LIGA_LEN, len(pool)))


def liga_days_left() -> int:
    today = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    return 7 - today.isoweekday()


def last_week_champion() -> dict | None:
    today = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    code = liga_code(today - timedelta(days=7))
    top = db.cached(f"champ:{code}", 300, lambda: db.first_play_ranking(code, 1))
    if not top:
        return None
    year, week = code.split("-")[1:]
    return {**top[0], "code": code, "week": f"semana {int(week)} de {year}", "total": LIGA_LEN}


def liga_push_job(now: datetime | None = None) -> None:
    """Dos avisos por semana como máximo: el lunes cuando arranca la liga y el domingo a la tarde, antes del cierre."""
    if not push_ready():
        return
    local = (now or datetime.now(timezone.utc)) - timedelta(hours=3)
    code = liga_code(local.date())
    payload, key = None, None
    if local.isoweekday() == 1 and local.hour >= 10:
        champ = last_week_champion()
        body = (f"Ganó {champ['alias']} con {champ['points']} puntos. ¿Le ganás esta semana?" if champ
                else "Diez preguntas nuevas sobre qué hizo cada gobierno. Cuenta tu primera partida.")
        payload, key = {"title": "Arrancó la Liga de la semana", "body": body}, f"liga-inicio:{code}"
    elif local.isoweekday() == 7 and local.hour >= 18:
        payload, key = {"title": "Últimas horas de la Liga",
                        "body": "Esta noche se cierra la tabla. Si no jugaste, todavía estás a tiempo."}, f"liga-cierre:{code}"
    if payload and db.push_once(key):
        payload.update(url=f"{PUSH_ROOT}/liga", tag="liga")
        pushkit.send(db.all_push(), payload, on_gone=db.delete_push)


def _daily_id() -> int:
    all_ids = questions.ids_for(None)
    return all_ids[date.today().toordinal() % len(all_ids)]


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    code = liga_code()
    return page(request, "home.html", election_date=NATIONAL_ELECTION,
                liga_top=db.cached(f"top:{code}", 30, lambda: db.first_play_ranking(code, 5)),
                liga_players=db.cached(f"n:{code}", 30, lambda: db.count_players(code)),
                liga_days=liga_days_left(), total_questions=len(questions.QUESTIONS), champion=last_week_champion(),
                gov_count=len(questions.ids_for("gobiernos")))


@app.get("/liga", response_class=HTMLResponse)
async def liga_page(request: Request):
    code = liga_code()
    champ = last_week_champion()
    champ_share = None
    if champ:
        url = f"{base_url(request)}/liga"
        text = f"{champ['alias']} es el campeón de la Liga de Votá Informado ({champ['points']} puntos). ¿Le ganás esta semana?"
        champ_share = {"share_url": url, "share_text": text, "targets": share.share_targets(url, text),
                       "story_url": None, "img": f"{root(request)}/liga/campeon.png"}
    return page(request, "liga.html", ranking=db.first_play_ranking(code), players=db.count_players(code),
                champion=champ, champ_share=champ_share,
                days_left=liga_days_left(), alias=remembered_alias(request), length=LIGA_LEN)


@app.post("/push/suscribir")
async def push_subscribe(request: Request):
    if not push_ready():
        raise HTTPException(404, "Los avisos no están activados en este servidor.")
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.url.netloc:
        raise HTTPException(403, "Origen no permitido.")
    play_limiter.check(request)
    try:
        data = await request.json()
    except Exception:
        data = None
    sub = pushkit.valid_subscription(data if isinstance(data, dict) else {})
    if not sub:
        raise HTTPException(400, "Suscripción inválida.")
    db.save_push(sub)
    return Response(status_code=204)


@app.post("/push/prueba")
async def push_test(request: Request):
    if os.getenv("PUSH_PRUEBA") != "1":           # solo en desarrollo
        raise HTTPException(404, "No encontrado.")
    """Aviso de prueba solo para quien lo pide."""
    if not push_ready():
        raise HTTPException(404, "Los avisos no están activados en este servidor.")
    create_limiter.check(request)
    try:
        endpoint = str((await request.json())["endpoint"])[:1000]
    except Exception:
        raise HTTPException(400, "Falta la suscripción.")
    sub = db.get_push(endpoint)
    if not sub:
        raise HTTPException(404, "Este dispositivo no tiene los avisos activados.")
    pushkit.send([sub], {"title": "¡Funciona! 🎉", "body": "Así te vamos a avisar cuando arranque la Liga.",
                         "url": f"{root(request)}/liga", "tag": "prueba"}, on_gone=db.delete_push)
    return Response(status_code=204)


@app.post("/push/baja")
async def push_unsubscribe(request: Request):
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc != request.url.netloc:
        raise HTTPException(403, "Origen no permitido.")
    try:
        endpoint = str((await request.json())["endpoint"])[:1000]
    except Exception:
        raise HTTPException(400, "Falta la suscripción.")
    db.delete_push(endpoint)
    return Response(status_code=204)


@app.get("/liga/campeon.png")
async def champion_png(request: Request):
    champ = last_week_champion()
    if not champ:
        raise HTTPException(404, "Todavía no hay campeón.")
    png = share.champion_card(champ["alias"], int(champ["points"]), int(champ["correct"]), LIGA_LEN, champ["week"],
                              urlparse(base_url(request)).netloc)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


@app.post("/liga/start", response_class=HTMLResponse)
async def liga_start(request: Request, alias: str = Form(...)):
    play_limiter.check(request)
    alias = clean_alias(alias)
    code = liga_code()
    ch = db.ensure_challenge(code, LIGA_CREATOR, liga_ids(code))
    request.session["alias"] = alias
    # Solo cuenta la primera partida de cada alias: si ya jugó, es una partida de práctica.
    practice = db.has_played(code, alias)
    return _start_quiz(request, ch["question_ids"], "liga", code=code, alias=alias, practice=practice)


@app.get("/trivia", response_class=HTMLResponse)
async def trivia_page(request: Request):
    return page(request, "trivia.html")


@app.get("/elecciones-2027", response_class=HTMLResponse)
async def elections_page(request: Request):
    return page(request, "elecciones.html", election_date=NATIONAL_ELECTION)


@app.get("/glosario", response_class=HTMLResponse)
async def glossary_page(request: Request):
    return page(request, "glosario.html", terms=glossary.GLOSSARY)


@app.get("/desafio", response_class=HTMLResponse)
async def challenge_home(request: Request):
    return page(request, "desafio.html", ranking=db.weekly_ranking(), alias=remembered_alias(request))


@app.get("/pregunta-del-dia", response_class=HTMLResponse)
async def daily_page(request: Request):
    return page(request, "daily.html")


# ---------------------------------------------------------------- Motor de trivia

def _order(q: dict) -> list[int]:
    """Orden de las opciones en esta partida: se mezclan (salvo verdadero/falso) para que no haya patrón."""
    order = list(range(len(q["options"])))
    if q["type"] != "vf":
        random.shuffle(order)
    return order


# ---------------------------------------------------------------- Alias recordado
# El alias se guarda un año en una cookie firmada: se pide una sola vez y se puede cambiar cuando quieras.
ALIAS_COOKIE = "vota_alias"
_alias_signer = URLSafeSerializer(SECRET_KEY, salt="vota-alias")


def remembered_alias(request: Request) -> str:
    raw = request.cookies.get(ALIAS_COOKIE)
    if raw:
        try:
            return clean_alias(_alias_signer.loads(raw)) or ""
        except Exception:
            pass
    return request.session.get("alias", "")


def remember_alias(request: Request, response: Response, alias: str) -> Response:
    response.set_cookie(ALIAS_COOKIE, _alias_signer.dumps(alias), max_age=60 * 60 * 24 * 365,
                        path=(request.scope.get("root_path") or "") + "/", secure=IS_PROD, httponly=True, samesite="lax")
    return response


def _start_quiz(request: Request, ids: list[int], mode: str, **extra):
    request.session["quiz"] = {
        "ids": ids, "i": 0, "correct": 0, "points": 0, "answered": False,
        "orders": {str(i): _order(questions.BY_ID[i]) for i in ids},
        "mode": mode, "started": time.time(), "q_started": time.time(), "saved": False, **extra,
    }
    response = _render_question(request)
    if extra.get("alias"):
        remember_alias(request, response, extra["alias"])
    return response


def _quiz(request: Request) -> dict:
    quiz = request.session.get("quiz")
    if not quiz:
        raise HTTPException(400, "No hay una partida en curso.")
    return quiz


def _render_question(request: Request):
    quiz = _quiz(request)
    if quiz["i"] >= len(quiz["ids"]):
        return _render_result(request)
    q = questions.BY_ID[quiz["ids"][quiz["i"]]]
    quiz["answered"] = False
    quiz["q_started"] = time.time()
    request.session["quiz"] = quiz
    order = quiz.get("orders", {}).get(str(q["id"])) or list(range(len(q["options"])))
    return page(request, "partials/question.html", q=q, number=quiz["i"] + 1,
                total=len(quiz["ids"]), mode=quiz["mode"], order=order, points=quiz["points"])


def _render_result(request: Request):
    quiz = _quiz(request)
    total = len(quiz["ids"])
    correct = quiz["correct"]
    ctx = {"correct": correct, "total": total, "level": share.level_for(correct, total),
           "points": quiz["points"], "mode": quiz["mode"], "ranking": None, "code": None}

    if quiz["mode"] == "liga":
        code = quiz["code"]
        if not quiz["saved"] and not quiz.get("practice"):
            seconds = int(time.time() - quiz["started"])
            db.save_play(code, quiz["alias"], correct, quiz["points"], seconds)
        quiz["saved"] = True
        ranking = db.first_play_ranking(code)
        ctx["ranking"] = ranking
        ctx["practice"] = quiz.get("practice", False)
        ctx["position"] = next((i + 1 for i, r in enumerate(ranking)
                                if r["alias"].lower() == quiz["alias"].lower()), None)

    if quiz["mode"] == "desafio":
        code = quiz["code"]
        if not quiz["saved"]:
            seconds = int(time.time() - quiz["started"])
            db.save_play(code, quiz["alias"], correct, quiz["points"], seconds)
            quiz["saved"] = True
        ctx["ranking"] = db.challenge_ranking(code)
        ctx["code"] = code

    if not quiz.get("result_id"):
        quiz["result_id"] = secrets.token_urlsafe(8)
        db.save_result(quiz["result_id"], quiz["mode"], quiz.get("category"), correct, total,
                       quiz["points"], quiz.get("alias"), quiz.get("code"))
    request.session["quiz"] = quiz
    ctx.update(_share_ctx(request, db.get_result(quiz["result_id"])))
    return page(request, "partials/result.html", **ctx)


@app.post("/trivia/start", response_class=HTMLResponse)
async def trivia_start(request: Request, category: str = Form("todas")):
    pool = questions.ids_for(category)
    ids = random.sample(pool, min(SOLO_LEN, len(pool)))
    return _start_quiz(request, ids, "solo", category=category)


@app.post("/pregunta-del-dia/start", response_class=HTMLResponse)
async def daily_start(request: Request):
    return _start_quiz(request, [_daily_id()], "diaria")


@app.post("/quiz/answer", response_class=HTMLResponse)
async def quiz_answer(request: Request, option: int = Form(...)):
    quiz = _quiz(request)
    if quiz["i"] >= len(quiz["ids"]):
        return _render_result(request)
    q = questions.BY_ID[quiz["ids"][quiz["i"]]]
    if not 0 <= option < len(q["options"]):
        raise HTTPException(400, "Opción inválida")
    order = quiz.get("orders", {}).get(str(q["id"])) or list(range(len(q["options"])))

    correct = option == q["answer"]  # option es el índice original de la opción (no la posición en pantalla)
    gained = 0
    first_time = not quiz["answered"]
    if first_time:  # no se puede sumar dos veces la misma pregunta
        quiz["answered"] = True
        try:
            stats = db.record_answer(q["id"], option)
        except Exception:  # las estadísticas son un extra: nunca cortan la partida
            stats = {}
        if correct:
            elapsed = time.time() - quiz["q_started"]
            gained = 100 + max(0, int(50 - elapsed * 2.5))  # bonus por rapidez hasta 20 s
            quiz["correct"] += 1
            quiz["points"] += gained
        request.session["quiz"] = quiz

    else:  # repetir el envío (doble clic) no vuelve a sumar
        try:
            stats = db.answer_stats(q["id"])
        except Exception:
            stats = {}
    return page(request, "partials/feedback.html", q=q, chosen=option, correct=correct, order=order,
                stats=stats, answered_total=sum(stats.values()), gained=gained, mode=quiz["mode"],
                points=quiz["points"], is_last=quiz["i"] + 1 >= len(quiz["ids"]))


@app.post("/quiz/next", response_class=HTMLResponse)
async def quiz_next(request: Request):
    quiz = _quiz(request)
    if quiz["answered"]:
        quiz["i"] += 1
        request.session["quiz"] = quiz
    return _render_question(request)


# ---------------------------------------------------------------- Desafío competitivo

@app.post("/desafio/crear")
async def challenge_create(request: Request, alias: str = Form(...)):
    create_limiter.check(request)
    alias = clean_alias(alias)
    code = secrets.token_urlsafe(6)
    ids = random.sample(questions.ids_for(None), CHALLENGE_LEN)
    db.create_challenge(code, alias, ids)
    request.session["alias"] = alias
    return remember_alias(request, RedirectResponse(f"{root(request)}/d/{code}", status_code=303), alias)


@app.get("/d/{code}", response_class=HTMLResponse)
async def challenge_page(request: Request, code: str):
    ch = db.get_challenge(code)
    if not ch:
        raise HTTPException(404, "Ese desafío no existe.")
    link = f"{base_url(request)}/d/{code}"
    text = f"{ch['creator']} te desafía a una trivia de política en Votá Informado."
    return page(request, "challenge.html", ch=ch, ranking=db.challenge_ranking(code),
                alias=remembered_alias(request), targets=share.share_targets(link, text),
                share_url=link, share_text=text)


@app.post("/d/{code}/start", response_class=HTMLResponse)
async def challenge_start(request: Request, code: str, alias: str = Form(...)):
    play_limiter.check(request)
    ch = db.get_challenge(code)
    if not ch:
        raise HTTPException(404, "Ese desafío no existe.")
    alias = clean_alias(alias)
    request.session["alias"] = alias
    return _start_quiz(request, ch["question_ids"], "desafio", code=code, alias=alias)


@app.get("/ranking", response_class=HTMLResponse)
async def ranking_partial(request: Request):
    return page(request, "partials/ranking.html", ranking=db.weekly_ranking(), title="Ranking semanal")


# ---------------------------------------------------------------- ¿Quién decide?

@app.get("/quien-decide", response_class=HTMLResponse)
async def decide_page(request: Request):
    return page(request, "decide.html")


def _render_decide(request: Request):
    game = request.session["decide"]
    if game["i"] >= len(game["ids"]):
        total = len(game["ids"])
        if not game.get("result_id"):
            game["result_id"] = secrets.token_urlsafe(8)
            db.save_result(game["result_id"], "decide", None, game["correct"], total)
            request.session["decide"] = game
        result = db.get_result(game["result_id"])
        return page(request, "partials/decide_result.html", correct=game["correct"], total=total,
                    level=share.level_for(game["correct"], total), **_share_ctx(request, result))
    item = decide.BY_ID[game["ids"][game["i"]]]
    game["answered"] = False
    request.session["decide"] = game
    return page(request, "partials/decide_item.html", item=item, levels=decide.LEVELS,
                number=game["i"] + 1, total=len(game["ids"]))


@app.post("/quien-decide/start", response_class=HTMLResponse)
async def decide_start(request: Request):
    ids = [i["id"] for i in decide.ITEMS]
    random.shuffle(ids)
    request.session["decide"] = {"ids": ids, "i": 0, "correct": 0, "answered": False}
    return _render_decide(request)


@app.post("/quien-decide/answer", response_class=HTMLResponse)
async def decide_answer(request: Request, level: str = Form(...)):
    game = request.session.get("decide")
    if not game or level not in decide.LEVELS:
        raise HTTPException(400, "Respuesta inválida")
    if game["i"] >= len(game["ids"]):
        return _render_decide(request)
    item = decide.BY_ID[game["ids"][game["i"]]]
    ok = level == item["level"]
    if not game["answered"]:
        game["answered"] = True
        game["correct"] += int(ok)
        request.session["decide"] = game
    return page(request, "partials/decide_feedback.html", item=item, ok=ok,
                levels=decide.LEVELS, chosen=level)


@app.post("/quien-decide/next", response_class=HTMLResponse)
async def decide_next(request: Request):
    game = request.session.get("decide")
    if not game:
        raise HTTPException(400, "No hay partida")
    if game["answered"]:
        game["i"] += 1
        request.session["decide"] = game
    return _render_decide(request)


# ---------------------------------------------------------------- Resultados para compartir

def _result_or_404(rid: str) -> dict:
    result = db.get_result(rid)
    if not result:
        raise HTTPException(404, "Ese resultado no existe.")
    return result


def _png(result: dict, fmt: str, request: Request, download: bool = False) -> Response:
    host = urlparse(base_url(request)).netloc
    headers = {"Cache-Control": "public, max-age=86400"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="vota-informado-{result["id"]}.png"'
    return Response(share.render(result, fmt, host), media_type="image/png", headers=headers)


@app.get("/r/{rid}/og.png")
async def result_og(request: Request, rid: str):
    return _png(_result_or_404(rid), "og", request)


@app.get("/r/{rid}/story.png")
async def result_story(request: Request, rid: str, download: int = 0):
    return _png(_result_or_404(rid), "story", request, download=bool(download))


@app.get("/r/{rid}", response_class=HTMLResponse)
async def result_page(request: Request, rid: str):
    result = _result_or_404(rid)
    play_url = root(request) + (f"/d/{result['code']}" if result["mode"] == "desafio" and result["code"] else (
        "/quien-decide" if result["mode"] == "decide" else "/trivia"))
    return page(request, "result_page.html", r=result, title=share.title_for(result),
                level=share.level_for(result["correct"], result["total"]),
                invite=share.invite_for(result), play_url=play_url,
                og_image=f"{base_url(request)}/r/{rid}/og.png", **_share_ctx(request, result))


# ---------------------------------------------------------------- App instalable (PWA)

@app.get("/manifest.webmanifest")
async def manifest(request: Request):
    r = root(request)
    return JSONResponse({
        "name": "Votá Informado",
        "short_name": "Votá Informado",
        "description": "Liga semanal, desafíos y trivia sobre gobiernos, partidos e instituciones, con fuentes.",
        "id": f"{r}/", "start_url": f"{r}/?app=1", "scope": f"{r}/",
        "display": "standalone", "orientation": "portrait", "lang": "es-AR",
        "background_color": "#F1F4F8", "theme_color": "#0F2340",
        "icons": [
            {"src": f"{r}/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": f"{r}/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": f"{r}/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
        "shortcuts": [{"name": "Liga semanal", "url": f"{r}/liga"},
                      {"name": "Pregunta del día", "url": f"{r}/pregunta-del-dia"}],
    }, media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker(request: Request):
    js = (BASE_DIR / "static" / "sw.js").read_text().replace("__ROOT__", root(request)).replace("__V__", ASSET_V)
    return Response(js, media_type="text/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": f"{root(request)}/"})


@app.get("/app/qr.svg")
async def app_qr(request: Request):
    from vota import qr
    return Response(qr.svg(f"{base_url(request)}/app"), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.get("/app", response_class=HTMLResponse)
async def app_page(request: Request):
    return page(request, "app.html")


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    # GET y HEAD: algunos monitores (como UptimeRobot) consultan con HEAD.
    try:
        db.ping()
    except Exception:
        return JSONResponse({"status": "error", "db": "sin conexión"}, status_code=503)
    return {"status": "ok", "db": "ok"}
