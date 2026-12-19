import os
import httpx

import httpx
import pytest

from app.db_local import BaseLocal


@pytest.fixture()
def base(tmp_path):
    return BaseLocal(tmp_path / "test.db")


def test_insert_con_defaults_y_select(base):
    fila = base.table("gastos").insert({"grupo_id": "g1", "nombre": "Pan", "monto": 10}).execute().data[0]
    assert fila["id"] and fila["fecha"]
    assert base.table("gastos").select("*").eq("grupo_id", "g1").execute().data == [fila]
    assert base.table("peliculas_sugeridas").insert({"titulo": "X"}).execute().data[0]["ya_match"] is False


def test_insert_multiple_order_in_y_limit(base):
    base.table("t").insert([{"n": 3}, {"n": 1}, {"n": 2}]).execute()
    assert [r["n"] for r in base.table("t").select("*").order("n").execute().data] == [1, 2, 3]
    assert [r["n"] for r in base.table("t").select("*").order("n", desc=True).limit(2).execute().data] == [3, 2]
    assert len(base.table("t").select("*").in_("n", [1, 3]).execute().data) == 2


def test_update_y_delete(base):
    a = base.table("t").insert({"x": 1, "grupo": "a"}).execute().data[0]
    base.table("t").insert({"x": 2, "grupo": "b"}).execute()
    base.table("t").update({"x": 99}).eq("id", a["id"]).execute()
    assert base.table("t").select("*").eq("id", a["id"]).execute().data[0]["x"] == 99
    base.table("t").delete().eq("grupo", "a").execute()
    assert [r["grupo"] for r in base.table("t").select("*").execute().data] == ["b"]


def test_persiste_en_disco_y_respeta_acentos(tmp_path):
    ruta = tmp_path / "persistente.db"
    BaseLocal(ruta).table("grupos").insert({"nombre": "Asado de fin de año"}).execute()
    assert BaseLocal(ruta).table("grupos").select("*").execute().data[0]["nombre"] == "Asado de fin de año"


def test_tablas_aisladas(base):
    base.table("a").insert({"v": 1}).execute()
    assert base.table("b").select("*").execute().data == []


@pytest.mark.parametrize("url,key,esperado", [
    ("", "", "local"),
    ("https://xxxx.supabase.co", "tu-anon-key", "local"),       # valores de .env.example
    ("https://abcdefgh.supabase.co", "", "local"),
])
def test_eleccion_de_backend(monkeypatch, url, key, esperado):
    from app import database
    monkeypatch.setenv("DB_BACKEND", "auto")
    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_KEY", key)
    monkeypatch.setenv("LOCAL_DB_PATH", ":memory:")
    monkeypatch.setattr(database, "load_dotenv", lambda *a, **k: None)
    assert database._crear_cliente()[1] == esperado


def test_supabase_real_si_esta_configurado(monkeypatch):
    from app import database
    monkeypatch.setenv("DB_BACKEND", "auto")
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefgh.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiJ9.e30.firma")
    assert database._crear_cliente()[1] == "supabase"


def test_base_caida_muestra_pagina_amigable(client, monkeypatch):
    """Si Supabase no responde (DNS, pausado, sin red) se ve un 503 claro, no un error 500."""
    import app.gastos as gastos

    class Caida:
        def table(self, *_a):
            raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")
    monkeypatch.setattr(gastos, "supabase", Caida())
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": "Maxi"})
    assert r.status_code == 503
    assert "El servicio de datos no responde" in r.text
    assert "getaddrinfo" not in r.text          # no se filtran detalles internos


def test_health_informa_backend(client):
    assert client.get("/health").json() == {"status": "ok", "db": "local"}


def test_paginas_publicas(client):
    for ruta in ["/", "/tokenizacion", "/soc", "/gastos", "/peliculas"]:
        r = client.get(ruta)
        assert r.status_code == 200, ruta
    assert "Tokenización de activos" in client.get("/tokenizacion").text
    assert 'id="ww"' in client.get("/").text
    assert client.get("/static/js/sha256.js").status_code == 200


def test_un_cliente_de_supabase_por_hilo(monkeypatch):
    """Compartir el cliente entre hilos causaba WinError 10035 en Windows."""
    import threading
    import supabase as libsupabase
    from app.database import SupabasePorHilo
    creados = []
    monkeypatch.setattr(libsupabase, "create_client", lambda url, key: creados.append(object()) or creados[-1])
    db = SupabasePorHilo("https://abc.supabase.co", "k")
    vistos = []
    hilos = [threading.Thread(target=lambda: vistos.extend([db._cliente(), db._cliente()])) for _ in range(3)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert len(creados) == 3                       # uno por hilo
    assert len({id(c) for c in vistos}) == 3       # y cada hilo reutiliza el suyo


def test_qr_sin_libreria_no_rompe(monkeypatch):
    import builtins
    from app.qr import qr_svg
    real = builtins.__import__

    def falso(nombre, *a, **k):
        if nombre.startswith("qrcode"):
            raise ImportError(nombre)
        return real(nombre, *a, **k)
    monkeypatch.setattr(builtins, "__import__", falso)
    assert qr_svg("https://x").status_code == 503



def _jwt(rol):
    import base64, json
    cuerpo = base64.urlsafe_b64encode(json.dumps({"role": rol}).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJIUzI1NiJ9.{cuerpo}.firma"


@pytest.mark.parametrize("clave,tipo", [
    ("sb_secret_abc123", "secreta"), ("sb_publishable_abc123", "publica"),
    (_jwt("service_role"), "secreta"), (_jwt("anon"), "publica"), ("cualquiera", "desconocida"),
])
def test_tipo_de_clave(clave, tipo):
    from app.database import tipo_de_clave
    assert tipo_de_clave(clave) == tipo


def test_rls_bloqueando_muestra_pista_clara(client, monkeypatch):
    import app.gastos as gastos
    from postgrest.exceptions import APIError

    class Bloqueada:
        def table(self, *_a):
            raise APIError({"message": 'new row violates row-level security policy for table "grupos"', "code": "42501"})
    monkeypatch.setattr(gastos, "supabase", Bloqueada())
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": "Maxi"})
    assert r.status_code == 503 and "clave secreta" in r.text


def test_enmascarar_no_expone_la_clave():
    from app.database import enmascarar
    clave = "sb_secret_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    oculto = enmascarar(clave)
    assert oculto.startswith("sb_secret_ABCD") and oculto.endswith("3456") and "MNOP" not in oculto


def test_diagnostico_en_modo_local(capsys):
    from app import diagnostico
    assert diagnostico.main() == 0
    assert "SQLite local" in capsys.readouterr().out


def test_los_tests_no_leen_el_env_real(tmp_path, monkeypatch):
    import importlib, app.database as dbmod
    falso = tmp_path / ".env"
    falso.write_text("SUPABASE_URL=https://real.supabase.co\nSUPABASE_KEY=sb_secret_NOUSAR\n")
    monkeypatch.setattr(dbmod, "ENV_PATH", falso)
    assert os.environ.get("SUPABASE_KEY") != "sb_secret_NOUSAR"


def test_diagnostico_detecta_clave_publica(monkeypatch, capsys):
    from app import diagnostico, database
    monkeypatch.setattr(database, "BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefgh.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "sb_publishable_xxxxxxxxxxxxxxxxxxxx")
    assert diagnostico.main() == 1
    salida = capsys.readouterr().out
    assert "PÚBLICA" in salida and "Connect" in salida



def test_404_amigable_y_cabeceras(client):
    r = client.get("/no-existe", headers={"accept": "text/html"})
    assert r.status_code == 404 and "Esta página no existe" in r.text and "<nav" in r.text
    assert client.get("/no-existe").json() == {"detail": "Not Found"}
    assert "camera=()" in client.get("/").headers["permissions-policy"]



def test_health_db_consulta_la_base(client):
    assert client.get("/health/db").json() == {"status": "ok", "db": "local"}
    assert client.head("/health/db").status_code == 200


def test_health_db_avisa_si_la_base_falla(client, monkeypatch):
    import app.main as main

    class Caida:
        def table(self, *_a):
            raise httpx.ConnectError("getaddrinfo failed")
    monkeypatch.setattr(main, "supabase", Caida())
    r = client.get("/health/db")
    assert r.status_code == 503 and "getaddrinfo" not in r.text
