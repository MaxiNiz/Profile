"""Analítica propia, con privacidad desde el diseño.

Qué se guarda de cada visita: página, de dónde vino (sitio o etiqueta ?ref=), país (si Cloudflare lo
informa), idioma, tipo de dispositivo y navegador. Qué NO se guarda: IP, cookies, huella del navegador.
Para contar visitantes únicos se usa un hash de (IP + navegador + una sal aleatoria que vive solo en
memoria y cambia cada día): sirve para contar dentro del día y no permite reconstruir la IP ni seguir
a nadie de un día para otro. Si el navegador pide no ser rastreado (GPC / DNT), no se registra nada.
Las visitas se borran a los 180 días.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import limites
from .database import supabase
from .templating import render

router = APIRouter()
logger = logging.getLogger("profile.analitica")

HERRAMIENTAS = {
    "soc": "Mini-SOC",
    "gastos": "Divisor de gastos",
    "peliculas": "Match de películas",
    "tokenizacion": "Tokenización",
}
RETENCION_DIAS = 180
SINCRONO = False            # los tests lo ponen en True para no esperar al hilo de fondo

_RE_BOT = re.compile(
    r"bot|crawl|spider|slurp|preview|uptimerobot|monitor|curl|wget|python|httpx|aiohttp|go-http|java/|"
    r"headless|lighthouse|facebookexternalhit|whatsapp|telegram|discord|scan|okhttp|postman", re.I)
_RE_REF = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_RE_UUID = re.compile(r"/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def activa() -> bool:
    return os.getenv("ANALITICA", "true").lower() != "false"


# ---------------------------------------------------------------- visitas

_sal = {"dia": None, "valor": b""}
_sal_lock = threading.Lock()


def _sal_del_dia() -> bytes:
    hoy = datetime.now(timezone.utc).date()
    with _sal_lock:
        if _sal["dia"] != hoy:
            _sal.update(dia=hoy, valor=secrets.token_bytes(32))
        return _sal["valor"]


def _ruta_normalizada(ruta: str) -> str:
    """No guardar códigos ni ids de grupos/salas (son la llave de acceso a esos datos)."""
    ruta = _RE_UUID.sub("/:id", ruta)
    ruta = re.sub(r"^/peliculas/sesion/[^/]+", "/peliculas/sesion/:codigo", ruta)
    return ruta[:120]


def _dispositivo(ua: str) -> str:
    if re.search(r"iPad|Tablet", ua):
        return "tablet"
    return "celular" if re.search(r"Mobi|Android|iPhone", ua) else "computadora"


def _navegador(ua: str) -> str:
    for nombre, patron in (("Edge", r"Edg/"), ("Opera", r"OPR/"), ("Samsung", r"SamsungBrowser"),
                           ("Firefox", r"Firefox/"), ("Chrome", r"Chrome/"), ("Safari", r"Safari/")):
        if re.search(patron, ua):
            return nombre
    return "otro"


def _origen(request: Request) -> tuple[str | None, str | None]:
    """(etiqueta ?ref=, sitio que mandó la visita). La etiqueta la ponés vos en los links que compartís."""
    ref = (request.query_params.get("ref") or request.query_params.get("utm_source") or "").strip().lower()
    ref = ref if _RE_REF.match(ref) else None
    sitio = None
    referer = request.headers.get("referer", "")
    if referer:
        host = (urlparse(referer).hostname or "").lower().removeprefix("www.")
        propio = (urlparse(limites.url_publica(request)).hostname or "").lower().removeprefix("www.")
        if host and host != propio and host != (request.url.hostname or ""):
            sitio = host[:80]
    return ref, sitio


def no_quiere_ser_medido(request: Request) -> bool:
    return request.headers.get("sec-gpc") == "1" or request.headers.get("dnt") == "1"


def es_bot(request: Request) -> bool:
    ua = request.headers.get("user-agent", "")
    return not ua or bool(_RE_BOT.search(ua))


def debe_registrarse(request: Request, status: int, tipo: str) -> bool:
    ruta = request.url.path
    return (activa() and request.method == "GET" and status == 200 and tipo.startswith("text/html")
            and request.headers.get("hx-request") != "true"
            and not ruta.startswith(("/static", "/panel", "/api/", "/health"))
            and not no_quiere_ser_medido(request) and not es_bot(request))


def datos_de_visita(request: Request) -> dict:
    ua = request.headers.get("user-agent", "")
    ref, sitio = _origen(request)
    ip = limites.ip_cliente(request)
    pais = request.headers.get("cf-ipcountry", "") if limites._confiar_cabecera_cdn() else ""
    idioma = request.headers.get("accept-language", "").split(",")[0].split(";")[0].strip()[:12] or None
    return {
        "ruta": _ruta_normalizada(request.url.path),
        "ref": ref,
        "origen": sitio,
        "pais": pais.upper()[:2] if re.fullmatch(r"[A-Za-z]{2}", pais or "") and pais.upper() != "XX" else None,
        "idioma": idioma,
        "dispositivo": _dispositivo(ua),
        "navegador": _navegador(ua),
        "visitante": hashlib.sha256(_sal_del_dia() + f"{ip}|{ua}".encode()).hexdigest()[:16],
    }


def _insertar(tabla: str, fila: dict):
    try:
        supabase.table(tabla).insert(fila).execute()
    except Exception as exc:  # noqa: BLE001 - medir nunca debe romper la página
        logger.warning("No se pudo registrar en %s: %s", tabla, exc)


async def registrar_visita(request: Request):
    fila = datos_de_visita(request)
    if SINCRONO:
        _insertar("visitas", fila)
    else:   # en segundo plano: la página no espera a la base de datos
        asyncio.get_running_loop().run_in_executor(None, _insertar, "visitas", fila)


def registrar_evento(tipo: str):
    """Usos que no quedan en otras tablas (por ejemplo, logs analizados en el Mini-SOC)."""
    if activa():
        _insertar("eventos_uso", {"tipo": tipo})


# ---------------------------------------------------------------- impacto público

IMPACTO_TTL = 600
_impacto = {"hasta": 0.0, "valor": None}


def _contar(tabla: str, **filtros) -> int:
    q = supabase.table(tabla).select("id", count="exact")
    for col, val in filtros.items():
        q = q.eq(col, val)
    r = q.limit(1).execute()
    return int(r.count or 0)


def impacto() -> list[dict]:
    """Números reales de uso para la portada. Se esconden los que todavía son chicos:
    un '2 grupos' resta más de lo que suma."""
    if time.monotonic() < _impacto["hasta"] and _impacto["valor"] is not None:
        return _impacto["valor"]
    minimo = int(os.getenv("IMPACTO_MINIMO", "10"))
    try:
        si = _contar("opiniones", util=True)
        no = _contar("opiniones", util=False)
        datos = [
            {"valor": _contar("eventos_uso", tipo="soc") + _contar("eventos_uso", tipo="soc_ejemplo"),
             "texto": "análisis hechos en el Mini-SOC", "icono": "bi-shield-check"},
            {"valor": _contar("grupos"), "texto": "grupos dividieron gastos", "icono": "bi-people"},
            {"valor": _contar("gastos"), "texto": "gastos repartidos", "icono": "bi-receipt"},
            {"valor": _contar("matches_pelicula"), "texto": "matches de películas", "icono": "bi-film"},
        ]
        datos = [d for d in datos if d["valor"] >= minimo]
        if si + no >= minimo:
            datos.append({"valor": f"{round(100 * si / (si + no))} %", "texto": f"dijo que le sirvió ({si + no} opiniones)",
                          "icono": "bi-hand-thumbs-up"})
    except Exception as exc:  # noqa: BLE001 - la portada se muestra igual, sin el bloque
        logger.warning("No se pudo calcular el impacto: %s", exc)
        datos = []
    _impacto.update(hasta=time.monotonic() + IMPACTO_TTL, valor=datos)
    return datos


# ---------------------------------------------------------------- ¿te sirvió?

OPINION = limites.Limitador(maximo=6, ventana=600, maximo_global=200)
limites.TODOS.append(OPINION)


@router.post("/api/opinion", response_class=HTMLResponse)
def opinar(request: Request, herramienta: str = Form(...), util: str = Form(...),
           comentario: str = Form(""), sitio_web: str = Form("")):
    if herramienta not in HERRAMIENTAS or util not in ("si", "no"):
        return HTMLResponse('<p class="opinion-gracias">No se pudo guardar la opinión.</p>', status_code=400)
    gracias = '<p class="opinion-gracias" role="status"><i class="bi bi-check2-circle me-1"></i>¡Gracias! Me sirve un montón para mejorarla.</p>'
    if sitio_web:   # campo trampa invisible: solo lo completan los bots
        return HTMLResponse(gracias)
    if not OPINION.permitir(limites.ip_cliente(request)):
        return HTMLResponse('<p class="opinion-gracias">Ya recibí tus opiniones, ¡gracias!</p>', status_code=429)
    _insertar("opiniones", {
        "herramienta": herramienta,
        "util": util == "si",
        "comentario": " ".join(comentario.split())[:300] or None,
    })
    _impacto["hasta"] = 0
    return HTMLResponse(gracias)


# ---------------------------------------------------------------- panel privado

INTENTOS_PANEL = limites.Limitador(maximo=5, ventana=900)
limites.TODOS.append(INTENTOS_PANEL)
COOKIE_PANEL = "panel"


def _clave_panel() -> str:
    clave = os.getenv("PANEL_CLAVE", "")
    return clave if len(clave) >= 12 else ""     # sin clave (o muy corta) el panel no existe


def _ficha(clave: str) -> str:
    return hmac.new(clave.encode(), b"panel-v1", hashlib.sha256).hexdigest()


def _autorizado(request: Request) -> bool:
    clave = _clave_panel()
    return bool(clave) and hmac.compare_digest(request.cookies.get(COOKIE_PANEL, ""), _ficha(clave))


def _no_existe():
    return HTMLResponse("Not Found", status_code=404)


@router.get("/panel", response_class=HTMLResponse)
def panel(request: Request, dias: int = 30):
    if not _clave_panel():
        return _no_existe()
    if not _autorizado(request):
        return render(request, "panel/entrar.html", {}, headers={"X-Robots-Tag": "noindex"})
    dias = dias if dias in (7, 30, 90, 180) else 30
    ctx = resumen(dias)
    ctx["dias"] = dias
    return render(request, "panel/index.html", ctx, headers={"X-Robots-Tag": "noindex", "Cache-Control": "no-store"})


@router.post("/panel/entrar")
def panel_entrar(request: Request, clave: str = Form(...)):
    real = _clave_panel()
    if not real:
        return _no_existe()
    if INTENTOS_PANEL.bloqueado(limites.ip_cliente(request)):
        return render(request, "panel/entrar.html", {"error": "Demasiados intentos. Probá en 15 minutos."}, 429)
    if not hmac.compare_digest(clave.encode(), real.encode()):
        INTENTOS_PANEL.registrar(limites.ip_cliente(request))
        logger.warning("Intento fallido de entrar al panel")
        return render(request, "panel/entrar.html", {"error": "Clave incorrecta."}, 401)
    r = RedirectResponse("/panel", status_code=303)
    r.set_cookie(COOKIE_PANEL, _ficha(real), max_age=7 * 86400, httponly=True, samesite="strict",
                 secure=os.getenv("COOKIE_SECURE", "false").lower() == "true", path="/panel")
    return r


@router.post("/panel/salir")
def panel_salir():
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie(COOKIE_PANEL, path="/panel")
    return r


_ultima_purga = {"dia": None}


def _purgar_viejas():
    hoy = date.today()
    if _ultima_purga["dia"] == hoy:
        return
    limite = (datetime.now(timezone.utc) - timedelta(days=RETENCION_DIAS)).isoformat()
    try:
        supabase.table("visitas").delete().lt("fecha", limite).execute()
        _ultima_purga["dia"] = hoy
    except Exception as exc:  # noqa: BLE001
        logger.warning("No se pudo purgar visitas viejas: %s", exc)


def _top(contador: Counter, n: int = 8) -> list[dict]:
    total = sum(contador.values()) or 1
    return [{"nombre": k, "valor": v, "pct": round(100 * v / total)} for k, v in contador.most_common(n)]


def resumen(dias: int) -> dict:
    _purgar_viejas()
    desde = datetime.now(timezone.utc) - timedelta(days=dias - 1)
    desde = desde.replace(hour=0, minute=0, second=0, microsecond=0)
    visitas = []
    for inicio in range(0, 50000, 1000):    # Supabase devuelve como mucho 1000 filas por pedido
        pagina = (supabase.table("visitas").select("fecha,ruta,ref,origen,pais,idioma,dispositivo,navegador,visitante")
                  .gte("fecha", desde.isoformat()).order("fecha").range(inicio, inicio + 999).execute().data or [])
        visitas += pagina
        if len(pagina) < 1000:
            break

    por_dia: dict[str, set] = defaultdict(set)
    vistas_dia: Counter = Counter()
    for v in visitas:
        dia = str(v["fecha"])[:10]
        vistas_dia[dia] += 1
        por_dia[dia].add(v.get("visitante"))
    serie = []
    for i in range(dias):
        dia = (desde + timedelta(days=i)).date().isoformat()
        serie.append({"dia": dia, "visitas": vistas_dia.get(dia, 0), "personas": len(por_dia.get(dia, ()))})
    maximo = max((d["visitas"] for d in serie), default=0) or 1

    def origen(v):
        if v.get("ref"):
            return f"?ref={v['ref']}"
        return v.get("origen") or "directo / sin dato"

    opiniones = (supabase.table("opiniones").select("*").order("fecha", desc=True).limit(500).execute().data or [])
    por_herr = {k: {"nombre": n, "si": 0, "no": 0} for k, n in HERRAMIENTAS.items()}
    for o in opiniones:
        if o.get("herramienta") in por_herr:
            por_herr[o["herramienta"]]["si" if o.get("util") else "no"] += 1

    return {
        "total_visitas": len(visitas),
        "total_personas": sum(d["personas"] for d in serie),
        "serie": serie,
        "maximo": maximo,
        "paginas": _top(Counter(v["ruta"] for v in visitas)),
        "origenes": _top(Counter(origen(v) for v in visitas)),
        "refs": _top(Counter(v["ref"] for v in visitas if v.get("ref")), 20),
        "paises": _top(Counter(v.get("pais") or "sin dato" for v in visitas)),
        "idiomas": _top(Counter(v.get("idioma") or "sin dato" for v in visitas)),
        "dispositivos": _top(Counter(v.get("dispositivo") or "sin dato" for v in visitas)),
        "opiniones_resumen": list(por_herr.values()),
        "comentarios": [o for o in opiniones if o.get("comentario")][:40],
        "nombres_herramientas": HERRAMIENTAS,
        "uso": {
            "Logs propios analizados (Mini-SOC)": _contar("eventos_uso", tipo="soc"),
            "Ejemplos analizados (Mini-SOC)": _contar("eventos_uso", tipo="soc_ejemplo"),
            "Grupos de gastos": _contar("grupos"),
            "Gastos cargados": _contar("gastos"),
            "Salas de películas": _contar("sesiones_match"),
            "Matches": _contar("matches_pelicula"),
        },
    }
