"""Punto de entrada: crea la app, registra los módulos y las cabeceras de seguridad."""
import logging

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import gastos, peliculas
from .database import BACKEND, supabase
from .soc.routes import router as soc_router
from .templating import render

import os

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # no loguear cada consulta a Supabase/TMDB
EN_PRODUCCION = os.getenv("COOKIE_SECURE", "false").lower() == "true"

app = FastAPI(title="Maximiliano Niz · Portfolio", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.include_router(gastos.router)
app.include_router(peliculas.router)
app.include_router(soc_router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Cabeceras de seguridad básicas para todas las respuestas."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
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


from starlette.exceptions import HTTPException as StarletteHTTPException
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
        texto = (Path(__file__).parent / "soc" / "samples" / "auth.log").read_text(encoding="utf-8")
        r = await analizar(texto, enriquecer_ips=False)
        _vitrina = {"principal": r.alertas[0] if r.alertas else None, "alertas": r.alertas,
                    "lineas": r.total_lineas, "tecnicas": len({a.mitre_id for a in r.alertas})}
    return _vitrina


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
async def home(request: Request):
    return render(request, "index.html", {"soc": await vitrina_soc()})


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
    try:
        supabase.table("grupos").select("id").limit(1).execute()
    except Exception as exc:  # noqa: BLE001 - cualquier falla de la base es "caída" para el monitor
        logger.error("Health check de base de datos falló (%s): %s", BACKEND, exc)
        return JSONResponse({"status": "error", "db": BACKEND}, status_code=503)
    return {"status": "ok", "db": BACKEND}
