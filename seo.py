"""Lo que lee Google: /robots.txt, /sitemap.xml y la URL canónica de cada página.

Funciona igual con rutas (/vota, /vecino) o con subdominios (VOTA_HOSTS, VECINO_HOSTS): cada dominio
publica su propio sitemap con sus páginas. El de Che Vecino incluye cada reclamo visible (cada uno es una
página propia que Google puede mostrar cuando alguien busca "bache calle tal Resistencia").

SITIO_URL: dirección pública del sitio principal (por ejemplo https://wwdesarrollo.com.ar).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.parse import urlparse
from xml.sax.saxutils import escape

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

PERFIL = ["/", "/soc", "/gastos", "/peliculas", "/tokenizacion"]
VOTA = ["/", "/liga", "/desafio", "/trivia", "/pregunta-del-dia", "/quien-decide", "/glosario", "/app"]
VECINO = ["/", "/mapa", "/reclamados", "/barrios", "/app", "/privacidad"]

# Lo que no tiene sentido que aparezca en Google (paneles, cuentas, APIs, partidas en curso).
PRIVADO_PERFIL = ["/panel", "/api/", "/grupo/", "/peliculas/sesion/", "/health"]
PRIVADO_VOTA = ["/quiz", "/resultado/", "/push/", "/health"]
PRIVADO_VECINO = ["/admin", "/entrar", "/registrarme", "/perfil", "/novedades", "/api/", "/push/", "/reportar",
                  "/feed", "/health"]


def _hosts(var: str) -> list[str]:
    return [h.strip().lower() for h in os.getenv(var, "").split(",") if h.strip()]


def _main_base() -> str:
    return (os.getenv("SITIO_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")


def _known_hosts() -> set[str]:
    hosts = set(_hosts("VOTA_HOSTS")) | set(_hosts("VECINO_HOSTS"))
    for u in (os.getenv("SITIO_URL"), os.getenv("RENDER_EXTERNAL_URL")):
        if u:
            hosts.add(urlparse(u.strip()).netloc.lower())
    return hosts


def base(request: Request) -> str:
    """Dirección pública del dominio del pedido. Solo se confía en el encabezado Host si es uno de los
    dominios configurados (si no, cualquiera podría falsearlo y aparecer en los links)."""
    host = request.url.netloc.lower()
    if host in _known_hosts():
        return f"https://{host}"
    main = _main_base()
    return main or f"{request.url.scheme}://{request.url.netloc}"


def canonical(request: Request) -> str:
    """URL canónica: dirección pública + ruta completa (con /vota o /vecino si corresponde), sin parámetros."""
    root, path = request.scope.get("root_path", ""), request.scope.get("path", "/")
    if root and not path.startswith(root):   # según la versión de Starlette, path trae o no el prefijo
        path = root + path
    return base(request) + path


def install(templates) -> None:
    """Agrega a las plantillas de una app lo que usan las etiquetas para buscadores."""
    templates.env.globals["canonical"] = canonical
    templates.env.globals["site_base"] = base
    templates.env.globals["GOOGLE_VERIF"] = os.getenv("GOOGLE_VERIFICACION", "").strip()


def _site(request: Request) -> str:
    host = request.url.netloc.lower()
    if host in _hosts("VOTA_HOSTS"):
        return "vota"
    if host in _hosts("VECINO_HOSTS"):
        return "vecino"
    return "main"


def _sections(request: Request) -> list[tuple[str, str, list[str], list[str]]]:
    """(app, prefijo, páginas, privadas) que publica el dominio del pedido."""
    site = _site(request)
    if site == "vota":
        return [("vota", "", VOTA, PRIVADO_VOTA)]
    if site == "vecino":
        return [("vecino", "", VECINO, PRIVADO_VECINO)]
    out = [("perfil", "", PERFIL, PRIVADO_PERFIL)]
    if not _hosts("VOTA_HOSTS"):
        out.append(("vota", "/vota", VOTA, PRIVADO_VOTA))
    if not _hosts("VECINO_HOSTS"):
        out.append(("vecino", "/vecino", VECINO, PRIVADO_VECINO))
    return out


async def robots(request: Request) -> Response:
    lines = ["User-agent: *", "Allow: /"]
    for _, prefix, _, private in _sections(request):
        lines += [f"Disallow: {prefix}{p}" for p in private]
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
    items = []
    for app, prefix, pages, _ in _sections(request):
        for p in pages:
            home = p == "/"
            freq = {"perfil": "weekly", "vota": "daily" if p in ("/", "/liga") else "weekly",
                    "vecino": "hourly" if home else "daily"}[app]
            prio = "1.0" if (app == "perfil" and home) else ("0.9" if home else "0.7")
            items.append(_url(b + prefix + p, prio=prio, freq=freq))
        if app == "vecino":
            for rid, updated in await run_in_threadpool(_reports):
                items.append(_url(f"{b}{prefix}/r/{rid}", lastmod=updated, prio="0.5", freq="daily"))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(items) + "\n</urlset>\n")
    return Response(xml, media_type="application/xml", headers={"Cache-Control": "public, max-age=3600"})


def app_url(app: str) -> str:
    """Dirección de una app para enlazarla desde otra (subdominio si está configurado; si no, la ruta)."""
    hosts = _hosts("VOTA_HOSTS" if app == "vota" else "VECINO_HOSTS")
    if hosts:
        return f"https://{hosts[0]}/"
    return f"{_main_base()}/{app}/"
