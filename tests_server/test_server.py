"""El servidor anfitrión: las tres apps en un solo servicio, cada una en su ruta y con sus links bien armados."""
import os
import re
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.setdefault("IGNORAR_DOTENV", "1")
os.environ["VECINO_CARGA_INICIAL"] = "0"
os.environ["VECINO_CLIMA"] = "0"
os.environ.setdefault("DB_BACKEND", "local")
os.environ.setdefault("LOCAL_DB_PATH", ":memory:")
os.environ.setdefault("VOTA_DB_PATH", os.path.join(_tmp, "vota.db"))
os.environ.setdefault("VECINO_DB_PATH", os.path.join(_tmp, "vecino.db"))

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402


def links(html: str) -> list[str]:
    # La firma WW apunta a propósito al perfil ("/"), que vive en el mismo servidor.
    return [u for u in re.findall(r'(?:href|hx-post|action|src)="(/[^"]*)"', html) if u != "/"]


def test_three_apps_and_prefixed_links():
    with TestClient(server.app) as c:
        assert c.get("/").status_code == 200  # perfil
        assert c.get("/health").status_code == 200

        vota = c.get("/vota/")
        assert vota.status_code == 200 and "Votá Informado" in vota.text
        assert all(u.startswith("/vota/") for u in links(vota.text)), links(vota.text)

        vecino = c.get("/vecino/")
        assert vecino.status_code == 200 and "Che, Vecino" in vecino.text
        assert all(u.startswith("/vecino/") for u in links(vecino.text)), links(vecino.text)

        sw = c.get("/vecino/sw.js")
        assert 'const ROOT = "/vecino"' in sw.text and sw.headers["service-worker-allowed"] == "/vecino/"
        assert c.get("/vecino/manifest.webmanifest").json()["scope"] == "/vecino/"
        assert c.get("/vecino/static/css/app.css").status_code == 200
        assert c.get("/vota/static/style.css").status_code == 200


def test_vota_flow_under_prefix():
    with TestClient(server.app) as c:
        r = c.post("/vota/desafio/crear", data={"alias": "Prefijo"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/vota/d/")
        page = c.get(r.headers["location"])
        assert "Prefijo te desafía" in page.text
        assert "http%3A%2F%2Ftestserver%2Fvota%2Fd%2F" in page.text  # links para compartir con el prefijo


def test_vecino_report_under_prefix():
    with TestClient(server.app) as c:
        c.get("/vecino/")
        r = c.post("/vecino/api/reportes", data={"category": "bache", "lat": -27.45, "lon": -58.98})
        assert r.status_code == 201 and r.json()["url"].startswith("/vecino/r/")
        page = c.get(r.json()["url"]).text
        assert 'content="http://testserver/vecino/r/' in page  # og:image absoluta con prefijo
        cookie = [h for h in r.headers.get_list("set-cookie")] if hasattr(r.headers, "get_list") else []


def test_cookies_do_not_collide():
    with TestClient(server.app) as c:
        c.get("/vecino/")
        c.post("/vota/trivia/start", data={"category": "todas"}, headers={"HX-Request": "true"})
        names = set(c.cookies.keys())
        assert "cv_id" in names and "vota_session" in names


def test_host_routing(monkeypatch):
    monkeypatch.setenv("VECINO_HOSTS", "chevecino.com.ar")
    import importlib
    srv = importlib.reload(server)
    try:
        with TestClient(srv.app, base_url="http://chevecino.com.ar") as c:
            r = c.get("/")
            assert "Che, Vecino" in r.text and 'href="/reportar"' in r.text  # en su dominio, sin prefijo
    finally:
        monkeypatch.delenv("VECINO_HOSTS")
        importlib.reload(server)


def test_static_assets_point_to_their_own_app():
    """Cada app pide SUS estilos y scripts (url_for en apps montadas apuntaba a la app equivocada)."""
    with TestClient(server.app) as c:
        for prefix, marker in (("/vecino", "css/app.css"), ("/vota", "style.css")):
            html = c.get(f"{prefix}/").text
            assets = re.findall(r'(?:href|src)="([^"]*/static/[^"]*)"', html)
            assert assets and all(a.startswith(f"{prefix}/static/") for a in assets), assets
            assert any(marker in a for a in assets)
            for a in assets:
                assert c.get(a).status_code == 200, a


def test_sin_barra_redirige():
    from starlette.testclient import TestClient
    import server
    with TestClient(server.app) as c:
        for p in ("/vota", "/vecino"):
            r = c.get(p, follow_redirects=False)
            assert r.status_code == 308 and r.headers["location"].endswith(p + "/")
            assert c.get(p).status_code == 200


def test_seo_robots_sitemap_y_canonical(monkeypatch):
    from fastapi.testclient import TestClient
    import server
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://maxiniz.onrender.com")
    c = TestClient(server.app)
    robots = c.get("/robots.txt").text
    assert "Sitemap: https://maxiniz.onrender.com/sitemap.xml" in robots and "Disallow: /vecino/admin" in robots
    sm = c.get("/sitemap.xml")
    assert sm.headers["content-type"].startswith("application/xml")
    for path in ("/</loc>", "/vota/liga</loc>", "/vecino/barrios</loc>"):
        assert f"https://maxiniz.onrender.com{path}" in sm.text
    html = c.get("/vecino/mapa?tipo=bache", headers={"Host": "evil.example"}).text
    assert '<link rel="canonical" href="https://maxiniz.onrender.com/vecino/mapa">' in html
    assert "evil.example" not in html
    assert '"@type": "Person"' in c.get("/").text


def test_subdominios(monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setenv("SITIO_URL", "https://wwdesarrollo.com.ar")
    monkeypatch.setenv("VOTA_HOSTS", "vota.wwdesarrollo.com.ar")
    monkeypatch.setenv("VECINO_HOSTS", "vecino.wwdesarrollo.com.ar")
    import server
    srv = importlib.reload(server)
    try:
        TestClient(srv.app).__enter__()          # arranca las bases (lifespan)
        c = TestClient(srv.app, base_url="https://wwdesarrollo.com.ar")
        r = c.get("/vota/liga?x=1", follow_redirects=False)
        assert r.status_code == 301 and r.headers["location"] == "https://vota.wwdesarrollo.com.ar/liga?x=1"
        assert c.get("/vecino", follow_redirects=False).headers["location"] == "https://vecino.wwdesarrollo.com.ar/"
        sm = c.get("/sitemap.xml").text
        assert "https://wwdesarrollo.com.ar/</loc>" in sm and "/vota" not in sm
        v = TestClient(srv.app, base_url="https://vota.wwdesarrollo.com.ar")
        home = v.get("/")
        assert home.status_code == 200
        assert '<link rel="canonical" href="https://vota.wwdesarrollo.com.ar/">' in home.text
        assert 'href="/static/' in home.text or 'src="/static/' in home.text          # sin prefijo /vota
        assert "https://vota.wwdesarrollo.com.ar/liga</loc>" in v.get("/sitemap.xml").text
        assert "Disallow: /quiz" in v.get("/robots.txt").text
        assert v.get("/manifest.webmanifest").json()["start_url"].startswith("/")
        n = TestClient(srv.app, base_url="https://vecino.wwdesarrollo.com.ar")
        assert n.get("/").status_code == 200 and n.get("/mapa").status_code == 200
        assert "https://vecino.wwdesarrollo.com.ar/barrios</loc>" in n.get("/sitemap.xml").text
    finally:
        monkeypatch.delenv("VOTA_HOSTS"); monkeypatch.delenv("VECINO_HOSTS")
        importlib.reload(server)


def test_perfil_instalable():
    from fastapi.testclient import TestClient
    import server
    with TestClient(server.app) as c:
        m = c.get("/manifest.webmanifest").json()
        assert m["start_url"].startswith("/") and any(i.get("purpose") == "maskable" for i in m["icons"])
        for i in m["icons"]:
            assert c.get(i["src"]).status_code == 200
        sw = c.get("/sw.js")
        assert sw.status_code == 200 and "__V__" not in sw.text and "/vota" in sw.text
        assert c.get("/app").status_code == 200 and c.get("/app/qr.svg").headers["content-type"].startswith("image/svg")
        assert c.get("/offline").status_code == 200
        home = c.get("/").text
        assert 'rel="manifest"' in home and "data-app-download" in home and "install.js" in home
        for prefix in ("/vota", "/vecino"):      # el QR de las otras apps también carga
            assert c.get(f"{prefix}/app/qr.svg").status_code == 200
            assert f'src="{prefix}/app/qr.svg"' in c.get(f"{prefix}/app").text
