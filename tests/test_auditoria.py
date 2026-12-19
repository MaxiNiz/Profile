"""Pruebas de la auditoría de seguridad (diciembre 2026). Cada una reproduce un ataque real."""
import re

import pytest
from fastapi.testclient import TestClient


def _otro(client):
    import app.main as main
    return TestClient(main.app, raise_server_exceptions=False)


# ---------- superficie expuesta ----------

@pytest.mark.parametrize("ruta", ["/openapi.json", "/docs", "/redoc"])
def test_no_se_publica_el_mapa_de_la_api(client, ruta):
    assert client.get(ruta).status_code == 404


def test_cabeceras_con_csp_y_nonce_distinto_por_respuesta(client):
    r1, r2 = client.get("/"), client.get("/")
    csp = r1.headers["content-security-policy"]
    assert "script-src 'self' 'nonce-" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    n1 = re.search(r"'nonce-([^']+)'", csp).group(1)
    n2 = re.search(r"'nonce-([^']+)'", r2.headers["content-security-policy"]).group(1)
    assert n1 != n2
    assert r1.headers["cross-origin-opener-policy"] == "same-origin"


@pytest.mark.parametrize("ruta", ["/", "/soc", "/gastos", "/peliculas", "/tokenizacion", "/no-existe"])
def test_todo_script_en_linea_lleva_el_nonce_y_no_hay_cdn(client, ruta):
    r = client.get(ruta)
    nonce = re.search(r"'nonce-([^']+)'", r.headers["content-security-policy"]).group(1)
    for tag in re.findall(r"<script\b[^>]*>", r.text):
        assert 'src="/static/' in tag or f'nonce="{nonce}"' in tag or 'type="application/json"' in tag, tag
    assert "unpkg.com" not in r.text and "cdn.jsdelivr.net" not in r.text
    assert not re.search(r"\son(?:error|click|load)\s*=", r.text)


def test_librerias_propias_se_sirven(client):
    for ruta in ["/static/vendor/htmx/htmx.min.js", "/static/vendor/bootstrap/bootstrap.bundle.min.js",
                 "/static/vendor/bootstrap/bootstrap.min.css", "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
                 "/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2"]:
        assert client.get(ruta).status_code == 200, ruta


# ---------- tamaño de los pedidos ----------

def test_subida_enorme_se_corta_antes_de_leerla(client):
    r = client.post("/soc/analizar", files={"archivo": ("x.log", b"A" * (5 * 1024 * 1024), "text/plain")})
    assert r.status_code == 413


def test_subida_sin_content_length_tambien_se_corta(client):
    """Envío por partes (chunked): no hay Content-Length que mirar, igual se corta al pasar el tope."""
    def trozos():
        yield b'--XX\r\nContent-Disposition: form-data; name="archivo"; filename="x.log"\r\nContent-Type: text/plain\r\n\r\n'
        for _ in range(50):
            yield b"A" * (100 * 1024)
        yield b"\r\n--XX--\r\n"
    r = client.post("/soc/analizar", content=trozos(), headers={"content-type": "multipart/form-data; boundary=XX"})
    assert r.status_code == 413


# ---------- abuso: creación masiva, adivinar códigos, IP falsa ----------

def test_creacion_masiva_de_grupos_se_frena(client):
    from app import limites
    codigos = [client.post("/api/grupos", data={"nombre": f"g{i}", "creado_por": "x"}, follow_redirects=False).status_code
               for i in range(limites.CREAR.maximo + 2)]
    assert codigos[:limites.CREAR.maximo] == [303] * limites.CREAR.maximo and codigos[-1] == 429


def test_adivinar_codigos_se_frena(client):
    from app import limites
    codigos = [client.get(f"/peliculas/sesion/ZZ{i:04d}", follow_redirects=False).status_code
               for i in range(limites.CODIGO_FALLIDO.maximo + 3)]
    assert 429 in codigos


def test_adivinar_codigos_de_grupo_se_frena(client):
    from app import limites
    codigos = [client.get(f"/gastos?codigo=ZZZZ{i:04d}").status_code for i in range(limites.CODIGO_FALLIDO.maximo + 2)]
    assert codigos[0] == 404 and codigos[-1] == 429


def test_uso_normal_no_se_frena(client):
    """Una sala real consulta su estado cada pocos segundos: eso nunca debe dar 429."""
    r = client.post("/api/peliculas/crear-sesion", data={"nombre": "Maxi"}, follow_redirects=False)
    codigo = r.headers["location"].rsplit("/", 1)[1]
    assert all(client.get(f"/api/peliculas/estado/{codigo}").status_code == 200 for _ in range(100))


def test_x_forwarded_for_falso_no_saltea_el_limite_en_render(client, monkeypatch):
    """En Render la IP sale de la cabecera de Cloudflare: inventar X-Forwarded-For no sirve."""
    from app import limites
    monkeypatch.setenv("RENDER", "true")
    codigos = [client.post("/soc/analizar", data={"ejemplo": "auth"},
                           headers={"X-Forwarded-For": f"9.9.9.{i}", "True-Client-IP": "200.1.1.1"}).status_code
               for i in range(limites.SOC.maximo + 1)]
    assert codigos[-1] == 429


def test_tope_global_aunque_roten_ips(monkeypatch):
    from app.limites import Limitador
    lim = Limitador(maximo=5, ventana=60, maximo_global=8)
    permitidos = sum(lim.permitir(f"10.0.0.{i}") for i in range(50))
    assert permitidos == 8


def test_cabecera_cdn_ignorada_fuera_de_render(monkeypatch):
    from starlette.requests import Request
    from app import limites
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("CONFIAR_IP_CDN", raising=False)
    req = Request({"type": "http", "headers": [(b"true-client-ip", b"1.2.3.4")], "client": ("5.6.7.8", 1)})
    assert limites.ip_cliente(req) == "5.6.7.8"


# ---------- links de invitación ----------

def test_link_de_invitacion_no_usa_el_host_del_pedido(client, monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://maxiniz.onrender.com")
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": "Maxi"}, follow_redirects=False)
    html = client.get(r.headers["location"], headers={"Host": "evil.example"}).text
    assert "evil.example" not in html and "https://maxiniz.onrender.com/gastos?codigo=" in html


# ---------- ReDoS ----------

@pytest.mark.parametrize("linea", [
    '1.2.3.4 - - [01/Dec/2026:10:00:00 -0300] "GET /?q=union' + "/**/" * 50000 + ' HTTP/1.1" 200 1 "-" "x"',
    '1.2.3.4 - - [01/Dec/2026:10:00:00 -0300] "GET /?q=' + "select " * 40000 + ' HTTP/1.1" 200 1 "-" "x"',
])
def test_regex_no_se_cuelgan_con_texto_malicioso(linea):
    import time
    from app.soc.parsers import parsear
    from app.soc.rules import ejecutar_reglas
    t = time.time()
    f, ev, _ = parsear(linea)
    ejecutar_reglas(f, ev)
    assert time.time() - t < 1


def test_sqli_con_comentarios_se_sigue_detectando():
    from app.soc.parsers import parsear
    from app.soc.rules import ejecutar_reglas
    f, ev, _ = parsear('1.2.3.4 - - [01/Dec/2026:10:00:00 -0300] "GET /?id=1 UNION/**/SELECT pass/*x*/FROM users HTTP/1.1" 200 1 "-" "x"')
    assert any("SQL" in a.titulo for a in ejecutar_reglas(f, ev))


# ---------- tráfico: compresión y caché ----------

def test_html_css_y_js_salen_comprimidos(client):
    for ruta in ["/", "/static/vendor/bootstrap/bootstrap.min.css", "/static/vendor/htmx/htmx.min.js"]:
        r = client.get(ruta, headers={"accept-encoding": "gzip"})
        assert r.headers.get("content-encoding") == "gzip", ruta
    css = client.get("/static/vendor/bootstrap/bootstrap.min.css", headers={"accept-encoding": "gzip"})
    assert css.num_bytes_downloaded < 60_000 < len(css.content)          # ~30 KB viajan en vez de 227 KB


def test_archivos_fijos_se_guardan_en_el_navegador(client):
    assert "max-age=604800" in client.get("/static/vendor/htmx/htmx.min.js").headers["cache-control"]
    assert "max-age=3600" in client.get("/static/css/site.css").headers["cache-control"]
    assert "max-age" not in client.get("/").headers.get("cache-control", "")


def test_compresion_no_rompe_csp_ni_limites(client):
    r = client.get("/", headers={"accept-encoding": "gzip"})
    assert "nonce-" in r.headers["content-security-policy"] and "Maximiliano" in r.text
