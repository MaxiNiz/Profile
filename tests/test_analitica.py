"""Analítica propia, contador de impacto, opiniones y panel privado."""
import pytest
from fastapi.testclient import TestClient

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UA_CEL = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"


@pytest.fixture(autouse=True)
def sincronico(monkeypatch):
    from app import analitica
    monkeypatch.setattr(analitica, "SINCRONO", True)
    analitica._impacto.update(hasta=0, valor=None)


def _visitas(client):
    return client.db.db.get("visitas", [])


def test_visita_se_registra_sin_ip_ni_cookies(client):
    r = client.get("/?ref=LinkedIn", headers={"user-agent": UA_CEL, "referer": "https://www.linkedin.com/feed/",
                                               "accept-language": "es-AR,es;q=0.9"})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    v = _visitas(client)[-1]
    assert v["ruta"] == "/" and v["ref"] == "linkedin" and v["origen"] == "linkedin.com"
    assert v["dispositivo"] == "celular" and v["navegador"] == "Chrome" and v["idioma"] == "es-AR"
    assert "testclient" not in str(v) and len(v["visitante"]) == 16


@pytest.mark.parametrize("cabeceras", [
    {"user-agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"},
    {"user-agent": "UptimeRobot/2.0"},
    {"user-agent": UA, "sec-gpc": "1"},
    {"user-agent": UA, "dnt": "1"},
    {"user-agent": UA, "hx-request": "true"},
])
def test_no_se_registran_bots_ni_quien_pide_no_ser_rastreado(client, cabeceras):
    client.get("/", headers=cabeceras)
    assert _visitas(client) == []


def test_no_se_registran_recursos_ni_errores(client):
    for ruta in ["/static/css/site.css", "/health", "/no-existe", "/api/deudas/x"]:
        client.get(ruta, headers={"user-agent": UA})
    assert _visitas(client) == []


def test_no_se_guardan_ids_ni_codigos_de_grupos(client):
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": "Maxi"}, follow_redirects=False)
    gid = r.headers["location"].rsplit("/", 1)[1]
    client.get(f"/grupo/{gid}", headers={"user-agent": UA})
    assert gid not in str(_visitas(client)) and _visitas(client)[-1]["ruta"] == "/grupo/:id"


def test_ref_invalido_se_descarta(client):
    client.get("/?ref=<script>alert(1)</script>", headers={"user-agent": UA})
    assert _visitas(client)[-1]["ref"] is None


def test_mismo_visitante_mismo_hash_distinto_navegador_distinto(client):
    client.get("/", headers={"user-agent": UA}); client.get("/soc", headers={"user-agent": UA})
    client.get("/", headers={"user-agent": UA_CEL})
    hashes = [v["visitante"] for v in _visitas(client)]
    assert hashes[0] == hashes[1] != hashes[2]


def test_si_falla_la_base_la_pagina_igual_carga(client, monkeypatch):
    from app import analitica
    def roto(*a, **k): raise RuntimeError("caída")
    monkeypatch.setattr(analitica.supabase, "table", roto)
    assert client.get("/peliculas", headers={"user-agent": UA}).status_code == 200


# ---------- opiniones ----------

def test_opinion_se_guarda_y_escapa(client):
    r = client.post("/api/opinion", data={"herramienta": "soc", "util": "si", "comentario": "<b>muy</b>   útil"})
    assert r.status_code == 200 and "Gracias" in r.text
    o = client.db.db["opiniones"][-1]
    assert o["util"] is True and o["comentario"] == "<b>muy</b> útil"


def test_opinion_invalida_o_bot(client):
    assert client.post("/api/opinion", data={"herramienta": "otra", "util": "si"}).status_code == 400
    client.post("/api/opinion", data={"herramienta": "soc", "util": "si", "sitio_web": "spam.com"})
    assert client.db.db.get("opiniones", []) == []


def test_opiniones_limitadas(client):
    codigos = [client.post("/api/opinion", data={"herramienta": "gastos", "util": "no"}).status_code for _ in range(8)]
    assert codigos.count(200) == 6 and codigos[-1] == 429


def test_widget_aparece_en_las_herramientas(client):
    assert 'name="herramienta" value="soc"' in client.post("/soc/analizar", data={"ejemplo": "auth"}).text
    assert 'value="tokenizacion"' in client.get("/tokenizacion").text


# ---------- impacto ----------

def test_impacto_oculto_con_numeros_chicos(client):
    client.post("/soc/analizar", data={"ejemplo": "auth"})
    assert "Las herramientas de esta web ya se usan" not in client.get("/").text


def test_impacto_visible_con_uso_real(client, monkeypatch):
    monkeypatch.setenv("IMPACTO_MINIMO", "3")
    for _ in range(3):
        client.post("/soc/analizar", data={"ejemplo": "auth"})
    for _ in range(3):
        client.post("/api/opinion", data={"herramienta": "soc", "util": "si"})
    html = client.get("/").text
    assert "Las herramientas de esta web ya se usan" in html and "análisis hechos en el Mini-SOC" in html
    assert "100 %" in html


# ---------- panel ----------

CLAVE = "una-clave-larga-de-prueba"


def test_panel_no_existe_sin_clave(client, monkeypatch):
    monkeypatch.delenv("PANEL_CLAVE", raising=False)
    assert client.get("/panel").status_code == 404
    monkeypatch.setenv("PANEL_CLAVE", "corta")
    assert client.get("/panel").status_code == 404


def test_panel_pide_clave_y_muestra_datos(client, monkeypatch):
    monkeypatch.setenv("PANEL_CLAVE", CLAVE)
    client.get("/?ref=cv-globant", headers={"user-agent": UA})
    client.post("/api/opinion", data={"herramienta": "peliculas", "util": "no", "comentario": "faltan series"})
    r = client.get("/panel")
    assert "Clave" in r.text and "páginas vistas" not in r.text
    assert client.post("/panel/entrar", data={"clave": "mala-mala-mala"}).status_code == 401
    r = client.post("/panel/entrar", data={"clave": CLAVE}, follow_redirects=False)
    assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
    html = client.get("/panel").text
    assert "páginas vistas" in html and "?ref=cv-globant" in html and "faltan series" in html
    assert client.get("/panel").headers["x-robots-tag"] == "noindex"


def test_panel_frena_fuerza_bruta(client, monkeypatch):
    monkeypatch.setenv("PANEL_CLAVE", CLAVE)
    codigos = [client.post("/panel/entrar", data={"clave": f"intento-{i}"}).status_code for i in range(7)]
    assert codigos[:5] == [401] * 5 and codigos[-1] == 429
    assert client.post("/panel/entrar", data={"clave": CLAVE}).status_code == 429


def test_cookie_de_panel_falsa_no_entra(client, monkeypatch):
    monkeypatch.setenv("PANEL_CLAVE", CLAVE)
    otro = TestClient(client.app)
    otro.cookies.set("panel", "0" * 64, path="/panel")
    assert "páginas vistas" not in otro.get("/panel").text


def test_purga_de_visitas_viejas(client, monkeypatch):
    from app import analitica
    monkeypatch.setenv("PANEL_CLAVE", CLAVE)
    client.db.base.table("visitas").insert({"ruta": "/", "fecha": "2020-01-01T00:00:00+00:00"}).execute()
    analitica._ultima_purga["dia"] = None
    analitica.resumen(30)
    assert all(not str(v["fecha"]).startswith("2020") for v in _visitas(client))
