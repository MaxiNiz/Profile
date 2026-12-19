"""Servidor anfitrión: tres apps independientes en un solo servicio de Render.

    /           -> perfil profesional (paquete app/)
    /vota       -> Votá Informado (paquete vota/)
    /vecino     -> Che Vecino (paquete vecino/)

Con dominio propio, cada app responde en la raíz de su dominio:
    VOTA_HOSTS=votainformado.com.ar,www.votainformado.com.ar
    VECINO_HOSTS=chevecino.com.ar,www.chevecino.com.ar

Cada app conserva sus middlewares, su política de seguridad (CSP), sus cookies y su base de datos.
"""

import os
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# El .env de la raíz se lee ANTES de importar las apps: todas toman su configuración de acá.
# En Render no hay .env: las variables vienen del panel. Los tests lo desactivan con IGNORAR_DOTENV=1.
_ENV = Path(__file__).resolve().parent / ".env"
if _ENV.exists() and os.getenv("IGNORAR_DOTENV") != "1":
    load_dotenv(_ENV, override=True)

from starlette.applications import Starlette
from starlette.responses import RedirectResponse
from starlette.routing import Host, Mount, Route

import seo
from app.main import app as perfil_app
from vecino.main import app as vecino_app
from vota.main import app as vota_app

SUBAPPS = [perfil_app, vota_app, vecino_app]


def _hosts(var: str) -> list[str]:
    return [h.strip().lower() for h in os.getenv(var, "").split(",") if h.strip()]


@asynccontextmanager
async def lifespan(_):
    # Starlette no ejecuta el lifespan de las apps montadas: se arrancan acá (bases de datos, pools).
    async with AsyncExitStack() as stack:
        for sub in SUBAPPS:
            await stack.enter_async_context(sub.router.lifespan_context(sub))
        yield


def _con_barra(request):
    # /vota y /vecino sin barra final no entran en el Mount: se redirigen a /vota/ y /vecino/.
    url = request.url
    return RedirectResponse(url.replace(path=url.path + "/"), status_code=308)


routes = (
    [Host(h, app=vota_app) for h in _hosts("VOTA_HOSTS")]
    + [Host(h, app=vecino_app) for h in _hosts("VECINO_HOSTS")]
    + [
        Route("/robots.txt", seo.robots, methods=["GET", "HEAD"]),
        Route("/sitemap.xml", seo.sitemap, methods=["GET", "HEAD"]),
        Route("/vota", _con_barra, methods=["GET", "HEAD"]),
        Route("/vecino", _con_barra, methods=["GET", "HEAD"]),
        Mount("/vota", app=vota_app),
        Mount("/vecino", app=vecino_app),
        Mount("", app=perfil_app),
    ]
)

app = Starlette(routes=routes, lifespan=lifespan)
