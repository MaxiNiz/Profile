"""Lo que lee Google: /robots.txt y /sitemap.xml para las tres apps del servicio.

El sitemap lista las páginas públicas del perfil, de Votá Informado y de Che Vecino, y además cada reclamo
visible de Che Vecino (cada uno es una página propia que Google puede mostrar cuando alguien busca
"bache calle tal Resistencia").

SITIO_URL (opcional): la dirección pública, por ejemplo https://maxiniz.ar. Sin ella se usa la del pedido.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

PERFIL = ["/", "/soc", "/gastos", "/peliculas", "/tokenizacion"]
VOTA = ["/vota/", "/vota/liga", "/vota/desafio", "/vota/trivia", "/vota/pregunta-del-dia",
        "/vota/quien-decide", "/vota/glosario", "/vota/app"]
VECINO = ["/vecino/", "/vecino/mapa", "/vecino/reclamados", "/vecino/barrios", "/vecino/app", "/vecino/privacidad"]

# Lo que no tiene sentido que aparezca en Google (paneles, formularios de cuenta, APIs, partidas en curso).
PRIVADO = ["/panel", "/api/", "/grupo/", "/peliculas/sesion/", "/health",
           "/vota/quiz", "/vota/resultado/", "/vota/push/",
           "/vecino/admin", "/vecino/entrar", "/vecino/registrarme", "/vecino/perfil", "/vecino/novedades",
           "/vecino/api/", "/vecino/push/", "/vecino/reportar", "/vecino/feed"]


def base(request: Request) -> str:
    """Dirección pública. Sale de la configuración (no del encabezado Host, que el visitante puede falsear)."""
    env = (os.getenv("SITIO_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
    if env:
        return env
    return f"{request.url.scheme}://{request.url.netloc}"


def canonical(request: Request) -> str:
    """URL canónica de la página: dirección pública + ruta completa (con /vota o /vecino), sin parámetros."""
    root, path = request.scope.get("root_path", ""), request.scope.get("path", "/")
    if root and not path.startswith(root):   # según la versión de Starlette, path trae o no el prefijo
        path = root + path
    return base(request) + path


def install(templates) -> None:
    """Agrega a las plantillas de una app lo que usan las etiquetas para buscadores."""
    templates.env.globals["canonical"] = canonical
    templates.env.globals["site_base"] = base
    templates.env.globals["GOOGLE_VERIF"] = os.getenv("GOOGLE_VERIFICACION", "").strip()


async def robots(request: Request) -> Response:
    lines = ["User-agent: *", "Allow: /"] + [f"Disallow: {p}" for p in PRIVADO]
    lines += ["", f"Sitemap: {base(request)}/sitemap.xml", ""]
    return PlainTextResponse("\n".join(lines), headers={"Cache-Control": "public, max-age=86400"})


def _reports(limit: int = 5000) -> list[tuple[str, datetime | None]]:
    try:
        from vecino import db
        clause, params = db._visible_clause()
        with db.conn() as c:
            cur = c.execute(db._sql(f"SELECT id, updated_at FROM {db._t('reports')} WHERE {clause} "
                                    f"ORDER BY me_too DESC, updated_at DESC LIMIT ?"), (*params, limit))
            rows = db._rows(cur)
        return [(r["id"], r.get("updated_at")) for r in rows]
    except Exception:
        return []


def _url(loc: str, lastmod: datetime | None = None, prio: str | None = None, freq: str | None = None) -> str:
    out = [f"<url><loc>{escape(loc)}</loc>"]
    if lastmod:
        out.append(f"<lastmod>{lastmod.astimezone(timezone.utc).strftime('%Y-%m-%d')}</lastmod>")
    if freq:
        out.append(f"<changefreq>{freq}</changefreq>")
    if prio:
        out.append(f"<priority>{prio}</priority>")
    out.append("</url>")
    return "".join(out)


async def sitemap(request: Request) -> Response:
    from starlette.concurrency import run_in_threadpool

    b = base(request)
    items = [_url(b + p, prio="1.0" if p == "/" else "0.7", freq="weekly") for p in PERFIL]
    items += [_url(b + p, prio="0.9" if p == "/vota/" else "0.7", freq="daily" if p in ("/vota/", "/vota/liga") else "weekly")
              for p in VOTA]
    items += [_url(b + p, prio="0.9" if p == "/vecino/" else "0.7", freq="hourly" if p == "/vecino/" else "daily")
              for p in VECINO]
    for rid, updated in await run_in_threadpool(_reports):
        items.append(_url(f"{b}/vecino/r/{rid}", lastmod=updated, prio="0.5", freq="daily"))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(items) + "\n</urlset>\n")
    return Response(xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})

