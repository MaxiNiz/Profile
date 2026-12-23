"""Punto de entrada: crea la app, registra los módulos y las cabeceras de seguridad."""
import logging
import os
import re
import secrets
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import analitica, gastos, limites, peliculas
from .database import BACKEND, supabase
from .soc.routes import router as soc_router
from .templating import ASSET_V, render

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # no loguear cada consulta a Supabase/TMDB
EN_PRODUCCION = os.getenv("COOKIE_SECURE", "false").lower() == "true"

# Sin /docs, /redoc ni /openapi.json: no hace falta publicar el mapa completo de la API.
app = FastAPI(title="Maximiliano Niz · Portfolio", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(gastos.router)
app.include_router(peliculas.router)
app.include_router(soc_router)
app.include_router(analitica.router)


MAX_CUERPO = 3 * 1024 * 1024      # ningún formulario del sitio necesita más (el Mini-SOC acepta 2 MB)


class LimiteDeCuerpo:
    """Corta los pedidos de más de MAX_CUERPO antes de leerlos enteros (con o sin Content-Length).
    Sin esto, el servidor recibía y guardaba en disco un archivo de 20 MB antes de rechazarlo."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        largo = dict(scope.get("headers") or []).get(b"content-length")
        if largo is not None and (not largo.isdigit() or int(largo) > MAX_CUERPO):
            return await _demasiado_grande(send)
        recibido = 0

        async def receive_con_tope():
            nonlocal recibido
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibido += len(mensaje.get("body", b""))
                if recibido > MAX_CUERPO:
                    # HTTPException (y no otra): FastAPI la deja pasar tal cual en vez de convertirla en 400
                    raise StarletteHTTPException(413, "El pedido es demasiado grande.")
            return mensaje

        await self.app(scope, receive_con_tope, send)


async def _demasiado_grande(send):
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
    await send({"type": "http.response.body", "body": "El pedido es demasiado grande.".encode()})


app.add_middleware(LimiteDeCuerpo)
# Comprime HTML, CSS y JS (Bootstrap pasa de 227 KB a 30 KB): menos tráfico de salida en Render
# y páginas más rápidas en el celular. Las fuentes woff2 ya vienen comprimidas y no se tocan.
app.add_middleware(GZipMiddleware, minimum_size=800)


# ---------- límites de abuso por ruta ----------
_CREAR = {"/api/grupos", "/api/peliculas/crear-sesion"}
_UNIRSE = {"/api/grupos/unirse", "/api/peliculas/unirse"}
# Rutas donde un 404 significa "código o sala inexistente": se cuentan para frenar a quien adivina
_RE_BUSQUEDA = re.compile(r"^/(?:gastos|peliculas|peliculas/sesion/[^/]+(?:/qr\.svg)?|api/peliculas/estado/[^/]+|"
                          r"grupo/[^/]+(?:/qr\.svg)?|api/deudas/[^/]+)$")


def _demasiados(request: Request):
    mensaje = "Demasiados intentos seguidos. Esperá unos minutos y probá de nuevo."
    if request.url.path.startswith("/api/") and request.headers.get("hx-request") != "true":
        return JSONResponse({"error": mensaje}, status_code=429, headers={"Retry-After": "60"})
    return render(request, "error.html", {"titulo": "Pará un poco", "mensaje": mensaje, "icono": "bi-hourglass-split"},
                  429, headers={"Retry-After": "60"})


@app.middleware("http")
async def limites_de_uso(request: Request, call_next):
    ruta, ip = request.url.path, limites.ip_cliente(request)
    es_busqueda = request.method in ("GET", "HEAD") and _RE_BUSQUEDA.match(ruta)
    if es_busqueda and limites.CODIGO_FALLIDO.bloqueado(ip):
        return _demasiados(request)
    if request.method == "POST":
        if ruta in _CREAR:
            limitador = limites.CREAR
        elif ruta in _UNIRSE:
            limitador = limites.UNIRSE
        elif ruta.startswith("/soc/"):
            limitador = None                      # el Mini-SOC tiene su propio límite (y mensaje)
        else:
            limitador = limites.ESCRITURA
        if limitador and not limitador.permitir(ip):
            return _demasiados(request)
    response = await call_next(request)
    if response.status_code == 404 and (es_busqueda or ruta in _UNIRSE):
        limites.CODIGO_FALLIDO.registrar(ip)
    return response


# ---------- analítica propia (ver app/analitica.py) ----------
@app.middleware("http")
async def medir_visitas(request: Request, call_next):
    response = await call_next(request)
    if analitica.debe_registrarse(request, response.status_code, response.headers.get("content-type", "")):
        await analitica.registrar_visita(request)
    return response


# ---------- cabeceras de seguridad ----------
def _csp(nonce: str) -> str:
    """Solo se ejecuta JavaScript propio: archivos de /static y bloques con el nonce de esta respuesta.
    Un script inyectado (XSS) no tiene el nonce y el navegador lo bloquea."""
    return "; ".join([
        "default-src 'self'",
        f"script-src 'self' 'nonce-{nonce}'",
        "style-src 'self' 'unsafe-inline'",           # atributos style="" del diseño (no ejecutan código)
        "img-src 'self' data: https://image.tmdb.org",  # pósters y logos de plataformas
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ] + (["upgrade-insecure-requests"] if EN_PRODUCCION else []))


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Cabeceras de seguridad para todas las respuestas."""
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = _csp(nonce)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if request.url.path.startswith("/api/") or request.url.path.startswith("/grupo/"):
        response.headers.setdefault("Cache-Control", "no-store")   # datos de grupos: que no queden en cachés
    ruta = request.url.path
    if ruta.startswith(("/static/vendor/", "/static/fonts/")):
        # Librerías y fuentes: casi nunca cambian. El navegador las guarda 7 días y no las vuelve a pedir.
        response.headers["Cache-Control"] = "public, max-age=604800"
    elif ruta.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=3600"     # CSS/JS propios: 1 hora
    if EN_PRODUCCION:   # solo con HTTPS: obliga al navegador a usar siempre HTTPS
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


logger = logging.getLogger("profile")

try:  # errores de la API de Supabase (tabla inexistente, permisos, etc.)
    from postgrest.exceptions import APIError
except ImportError:  # pragma: no cover
    APIError = None


def _error_datos(request: Request, exc: Exception):
    logger.error("Error de base de datos (%s): %s", BACKEND, exc)
    if "42501" in str(exc) or "row-level security" in str(exc):
        logger.error("RLS bloqueó la consulta: SUPABASE_KEY tiene que ser la clave secreta (sb_secret_... o service_role).")
        return render(request, "error.html", {
            "titulo": "La base de datos rechazó la operación", "reintentar": True,
            "mensaje": "Los permisos de la base de datos no permiten esta acción en este momento.",
            "pista": ("Si sos el administrador: RLS está activo y SUPABASE_KEY tiene la clave pública. "
                      "Poné la clave secreta (sb_secret_... o service_role) en el .env del servidor y reiniciá."),
        }, 503)
    return render(request, "error.html", {
        "titulo": "El servicio de datos no responde", "reintentar": True,
        "mensaje": "No pudimos conectarnos a la base de datos. Probá de nuevo en unos minutos.",
        "pista": ("Si sos el administrador: revisá SUPABASE_URL y SUPABASE_KEY en el .env, que el proyecto "
                  "no esté pausado en el dashboard de Supabase, o usá DB_BACKEND=local."),
    }, 503)



from fastapi.responses import JSONResponse


@app.exception_handler(StarletteHTTPException)
async def error_http(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return render(request, "error.html", {
            "titulo": "Esta página no existe", "icono": "bi-signpost-split",
            "mensaje": "El link puede estar incompleto o la página se movió.",
        }, 404)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.exception_handler(httpx.HTTPError)
async def error_conexion(request: Request, exc: httpx.HTTPError):
    return _error_datos(request, exc)


if APIError is not None:
    @app.exception_handler(APIError)
    async def error_api(request: Request, exc):
        return _error_datos(request, exc)


_vitrina = None


async def vitrina_soc():
    """Analiza una vez el log de ejemplo para mostrar en la portada una detección real del Mini-SOC."""
    global _vitrina
    if _vitrina is None:
        from pathlib import Path
        from .soc.analyzer import analizar
        try:
            texto = (Path(__file__).parent / "soc" / "samples" / "auth.log").read_text(encoding="utf-8")
        except OSError:
            # Sin el log de ejemplo la portada igual tiene que cargar (solo se omite la vitrina).
            logger.warning("Falta app/soc/samples/auth.log: la vitrina del Mini-SOC queda vacía")
            return {"principal": None, "alertas": [], "lineas": 0, "tecnicas": 0}
        r = await analizar(texto, enriquecer_ips=False)
        _vitrina = {"principal": r.alertas[0] if r.alertas else None, "alertas": r.alertas,
                    "lineas": r.total_lineas, "tecnicas": len({a.mitre_id for a in r.alertas})}
    return _vitrina


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def home(request: Request):
    impacto = await run_in_threadpool(analitica.impacto)
    return render(request, "index.html", {"soc": await vitrina_soc(), "impacto": impacto})


# ---------- app instalable (PWA) ----------
@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse({
        "name": "WW · Maximiliano Niz",
        "short_name": "WW",
        "description": "Ciberseguridad y desarrollo web: Mini-SOC, gastos compartidos, match de películas y tokenización.",
        "id": "/", "start_url": "/?app=1", "scope": "/",
        "display": "standalone", "lang": "es-AR",
        "background_color": "#0F1B2D", "theme_color": "#0F1B2D",
        "icons": [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Mini-SOC", "url": "/soc", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
            {"name": "Dividir gastos", "url": "/gastos", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
            {"name": "Match de películas", "url": "/peliculas", "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192"}]},
        ],
    }, media_type="application/manifest+json", headers={"Cache-Control": "public, max-age=3600"})


@app.get("/sw.js")
def service_worker():
    from pathlib import Path
    from fastapi.responses import Response
    js = (Path(__file__).parent / "static" / "sw.js").read_text(encoding="utf-8").replace("__V__", ASSET_V)
    return Response(js, media_type="text/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/app/qr.svg")
def app_qr(request: Request):
    import seo
    from .qr import qr_svg
    return qr_svg(f"{seo.base(request)}/app")


@app.get("/app", response_class=HTMLResponse)
def app_page(request: Request):
    return render(request, "app.html")


@app.get("/offline", response_class=HTMLResponse)
def offline(request: Request):
    return render(request, "offline.html")


@app.get("/tokenizacion", response_class=HTMLResponse)
def tokenizacion(request: Request):
    return render(request, "tokenizacion.html")


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    """Para el monitoreo del hosting."""
    return {"status": "ok", "db": BACKEND}


@app.api_route("/health/db", methods=["GET", "HEAD"])
def health_db():
    """Para un monitor externo (UptimeRobot): hace una consulta mínima a la base.
    Mantiene despierto Render (se duerme a los 15 min sin tráfico) y activo Supabase
    (el plan gratis se pausa tras 7 días sin actividad). Si la base falla responde 503
    sin detalles internos, así el monitor avisa."""
    global _ultimo_ok_db
    if time.monotonic() - _ultimo_ok_db < 20:   # que martillar este endpoint no martille la base
        return {"status": "ok", "db": BACKEND}
    try:
        supabase.table("grupos").select("id").limit(1).execute()
    except Exception as exc:  # noqa: BLE001 - cualquier falla de la base es "caída" para el monitor
        logger.error("Health check de base de datos falló (%s): %s", BACKEND, exc)
        return JSONResponse({"status": "error", "db": BACKEND}, status_code=503)
    _ultimo_ok_db = time.monotonic()
    return {"status": "ok", "db": BACKEND}


_ultimo_ok_db = -1e9
