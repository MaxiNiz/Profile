"""Servidor anfitrión: tres apps independientes en un solo servicio de Render.

    /           -> perfil profesional (paquete app/)
    /vota       -> Votá Informado (paquete vota/)
    /vecino     -> Che Vecino (paquete vecino/)

Con dominio propio, cada app responde en la raíz de su subdominio y las rutas viejas redirigen:
    SITIO_URL=https://wwdesarrollo.com.ar
    VOTA_HOSTS=vota.wwdesarrollo.com.ar         (/vota/liga  -> https://vota.wwdesarrollo.com.ar/liga)
    VECINO_HOSTS=vecino.wwdesarrollo.com.ar     (/vecino/... -> https://vecino.wwdesarrollo.com.ar/...)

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
from starlette.responses import FileResponse
from starlette.routing import Host, Mount, Route, Router
from starlette.staticfiles import StaticFiles

import marcas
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


def _a_subdominio(host: str, prefix: str):
    """/vota/liga en el dominio principal -> https://vota.dominio/liga (301, conserva los parámetros)."""
    def redirect(request):
        rest = request.url.path[len(prefix):] or "/"
        query = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"https://{host}{rest}{query}", status_code=301)
    return redirect


_FAVICONS = {"vota": Path(__file__).parent / "vota/static/favicon.ico",
             "vecino": Path(__file__).parent / "vecino/static/favicon.ico",
             "main": Path(__file__).parent / "app/static/favicon.ico"}


def _favicon(kind: str):
    def handler(request):
        return FileResponse(_FAVICONS[kind], media_type="image/x-icon", headers={"Cache-Control": "public, max-age=604800"})
    return handler


def _comunes(kind: str = "main") -> list:
    """Rutas que existen en todos los dominios: buscadores e íconos de redes."""
    out = [Route("/favicon.ico", _favicon(kind), methods=["GET", "HEAD"]),
           Route("/robots.txt", seo.robots, methods=["GET", "HEAD"]),
           Route("/sitemap.xml", seo.sitemap, methods=["GET", "HEAD"])]
    if marcas.DIR.is_dir():
        out.append(Mount(marcas.URL_PREFIX, app=StaticFiles(directory=marcas.DIR), name="marcas"))
    return out


def _app_de_subdominio(sub, kind: str) -> Router:
    return Router(routes=_comunes(kind) + [Mount("", app=sub)])


VOTA_HOSTS, VECINO_HOSTS = _hosts("VOTA_HOSTS"), _hosts("VECINO_HOSTS")


def _rutas_de(prefix: str, sub, hosts: list[str]) -> list:
    if hosts:   # con subdominio: las direcciones viejas siguen funcionando, pero redirigen
        go = _a_subdominio(hosts[0], prefix)
        return [Route(prefix, go, methods=["GET", "HEAD"]), Route(prefix + "/{rest:path}", go, methods=["GET", "HEAD"])]
    return [Route(prefix, _con_barra, methods=["GET", "HEAD"]), Mount(prefix, app=sub)]


routes = (
    [Host(h, app=_app_de_subdominio(vota_app, "vota")) for h in VOTA_HOSTS]
    + [Host(h, app=_app_de_subdominio(vecino_app, "vecino")) for h in VECINO_HOSTS]
    + _comunes()
    + _rutas_de("/vota", vota_app, VOTA_HOSTS)
    + _rutas_de("/vecino", vecino_app, VECINO_HOSTS)
    + [Mount("", app=perfil_app)]
)

app = Starlette(routes=routes, lifespan=lifespan)
