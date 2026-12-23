"""Helpers de plantillas compartidos por todos los módulos."""
import inspect
import json
from html import escape

from fastapi import Request
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="app/templates")


def formato_pesos(valor) -> str:
    """1234.5 -> '1.234,50' (formato argentino)."""
    try:
        texto = f"{float(valor):,.2f}"
    except (TypeError, ValueError):
        return str(valor)
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


templates.env.filters["ars"] = formato_pesos
# Etiquetas para Google (URL canónica, verificación de Search Console). Ver seo.py.
__import__("seo").install(templates)


def _version_archivos() -> str:
    """Hash corto de los estilos y scripts propios: cambia la URL cuando cambian (el celular no usa uno viejo)."""
    import hashlib
    from pathlib import Path
    h = hashlib.sha256()
    for f in sorted(Path("app/static").glob("css/*.css")) + sorted(Path("app/static").glob("js/*.js")):
        h.update(f.read_bytes())
    return h.hexdigest()[:10]


ASSET_V = _version_archivos()
templates.env.globals["PV"] = ASSET_V
templates.env.globals["APP_URL"] = __import__("seo").app_url

# Starlette cambió la firma de TemplateResponse:
#   < 0.29     -> TemplateResponse(name, context, ...)   (context debe incluir "request")
#   0.29 - 0.x -> TemplateResponse(*args, **kwargs)      (acepta las dos)
#   >= 1.0     -> TemplateResponse(request, name, ...)   (la vieja se eliminó)
# Detectamos la versión instalada una sola vez para que funcione en cualquier entorno.
_primer_param = next(iter(inspect.signature(templates.TemplateResponse).parameters))
_FIRMA_NUEVA = _primer_param != "name"


def render(request: Request, nombre: str, contexto: dict | None = None, status_code: int = 200, headers=None):
    ctx = {"request": request, **(contexto or {})}
    if _FIRMA_NUEVA:
        return templates.TemplateResponse(request, nombre, ctx, status_code=status_code, headers=headers)
    return templates.TemplateResponse(nombre, ctx, status_code=status_code, headers=headers)


def e(value) -> str:
    """Escapa cualquier valor antes de insertarlo en HTML armado a mano."""
    return escape("" if value is None else str(value), quote=True)


def hx_vals(data: dict) -> str:
    """JSON seguro para usar dentro de un atributo hx-vals con comillas simples."""
    return escape(json.dumps(data), quote=True)
