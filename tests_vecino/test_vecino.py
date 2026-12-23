import os
import tempfile
from io import BytesIO

_tmp = tempfile.mkdtemp()
os.environ.setdefault("VECINO_DB_PATH", os.path.join(_tmp, "vecino.db"))
os.environ["VECINO_FOTOS_PATH"] = os.path.join(_tmp, "fotos")
os.environ["VECINO_ADMIN_KEY"] = "clave-de-prueba-larga-123"
os.environ["VECINO_SECRET_KEY"] = "secreto-de-prueba"
os.environ.pop("VECINO_SUPABASE_URL", None)
os.environ["VECINO_CLIMA"] = "0"  # sin llamadas a internet en los tests
os.environ["VECINO_CARGA_INICIAL"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from vecino import db, security, storage  # noqa: E402
from vecino.main import app  # noqa: E402

CENTER = (-27.4513, -58.9867)


@pytest.fixture(autouse=True)
def _reset():
    for lim in security.ALL_LIMITERS:
        lim.reset()
    from vecino import cache
    cache.clear()
    db.init_db()
    with db.conn() as c:
        c.execute(db._sql(f"DELETE FROM {db._t('comment_flags')}"))
        c.execute(db._sql(f"DELETE FROM {db._t('comments')}"))
        c.execute(db._sql(f"DELETE FROM {db._t('votes')}"))
        c.execute(db._sql(f"DELETE FROM {db._t('reports')}"))
        c.execute(db._sql(f"DELETE FROM {db._t('users')}"))
    yield


def client():
    c = TestClient(app)
    c.__enter__()
    c.get("/")  # recibe su cookie anónima
    return c


def jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (2400, 1800), "#777")
    exif = Image.Exif()
    exif[0x010F] = "CelularDePrueba"  # Make
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "S", (27.0, 27.0, 5.0)
    gps[3], gps[4] = "W", (58.0, 59.0, 12.0)
    out = BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def post_report(c, cat="bache", lat=CENTER[0], lon=CENTER[1], photo=None, force=0, **extra):
    files = {"photo": ("foto.jpg", photo, "image/jpeg")} if photo is not None else None
    data = {"category": cat, "lat": lat, "lon": lon, "force": force, **extra}
    return c.post("/api/reportes", data=data, files=files)


# ---------------------------------------------------------------- Páginas y PWA

def test_pages_ok():
    c = client()
    for url in ["/", "/reportar", "/reclamados", "/privacidad", "/offline", "/reclamados?tipo=bache", "/mapa",
                "/mapa?tipo=anegada", "/entrar", "/registrarme", "/?ver=reclamados", "/?ver=cerca"]:
        assert c.get(url).status_code == 200, url
    m = c.get("/manifest.webmanifest").json()
    assert m["display"] == "standalone" and m["start_url"].startswith("/")
    assert any(i.get("purpose") == "maskable" for i in m["icons"])
    sw = c.get("/sw.js")
    assert "__ROOT__" not in sw.text and sw.headers["service-worker-allowed"] == "/"
    assert c.get("/health").json() == {"status": "ok", "db": "ok"}
    assert c.head("/health").status_code == 200


def test_device_cookie_is_random_and_httponly():
    r = TestClient(app).get("/")
    cookie = r.headers["set-cookie"]
    assert security.DEVICE_COOKIE in cookie and "httponly" in cookie.lower() and "samesite=lax" in cookie.lower()


def test_strict_csp():
    csp = client().get("/").headers["content-security-policy"]
    assert "script-src 'self';" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp


# ---------------------------------------------------------------- Crear reportes

def test_create_report_strips_exif_and_gps():
    c = client()
    original = jpeg_with_gps()
    assert Image.open(BytesIO(original)).getexif()  # la original sí trae EXIF
    r = post_report(c, photo=original, address="Av. Sarmiento 1200", description="Se cayó una moto")
    assert r.status_code == 201, r.text
    rep = db.get_report(r.json()["id"])
    saved = storage.load(rep["photo_key"])
    img = Image.open(BytesIO(saved))
    assert img.format == "JPEG" and max(img.size) == 1600
    assert not img.getexif() and "exif" not in img.info
    page = c.get(r.json()["url"]).text
    assert "Av. Sarmiento 1200" in page and "Se cayó una moto" in page
    assert rep["me_too"] == 1  # quien reporta cuenta como el primer reclamo


def test_create_without_photo_and_validation():
    c = client()
    assert post_report(c).status_code == 201
    r = post_report(c, cat="ovni", force=1)
    assert r.status_code == 400 and "tipo" in r.json()["error"]
    r = post_report(c, lat=-34.6, lon=-58.4)  # Buenos Aires: fuera de zona
    assert r.status_code == 400 and "Chaco" in r.json()["error"]
    r = post_report(c, cat="luz", photo=b"esto no es una imagen")
    assert r.status_code == 400 and "foto" in r.json()["error"].lower()


def test_oversized_photo_rejected():
    c = client()
    r = post_report(c, cat="luz", photo=b"0" * (8 * 1024 * 1024 + 10))
    assert r.status_code == 413


def test_duplicate_detection_and_force():
    c = client()
    first = post_report(c).json()
    near = post_report(c, lat=CENTER[0] + 0.0001, lon=CENTER[1])  # ~11 m
    assert near.status_code == 200
    dups = near.json()["duplicates"]
    assert dups[0]["id"] == first["id"] and dups[0]["dist"] < 20
    assert post_report(c, cat="luz", lat=CENTER[0] + 0.0001).status_code == 201  # otro tipo: no es duplicado
    assert post_report(c, lat=CENTER[0] + 0.0001, force=1).status_code == 201


# ---------------------------------------------------------------- Votos

def test_metoo_counts_once_per_device():
    a = client()
    rid = post_report(a).json()["id"]
    b = client()
    assert "A mí también me pasa" in b.get(f"/r/{rid}").text
    r = b.post(f"/r/{rid}/metoo")
    assert "Ya sumaste tu reclamo (2)" in r.text
    b.post(f"/r/{rid}/metoo")
    a.post(f"/r/{rid}/metoo")  # quien reportó ya estaba contado
    assert db.get_report(rid)["me_too"] == 2


def test_resolved_after_threshold():
    rid = post_report(client()).json()["id"]
    for _ in range(3):
        client().post(f"/r/{rid}/arreglado")
    rep = db.get_report(rid)
    assert rep["status"] == "resuelto" and rep["resolved_at"] is not None
    r = client().post(f"/r/{rid}/metoo")
    assert r.status_code == 400
    assert "Lo arreglaron" in client().get(f"/r/{rid}").text


def test_flags_hide_report_until_review():
    rid = post_report(client()).json()["id"]
    for _ in range(3):
        client().post(f"/r/{rid}/denunciar")
    assert client().get(f"/r/{rid}").status_code == 404
    admin = client()
    admin.post("/admin/entrar", data={"clave": "clave-de-prueba-larga-123"})
    assert rid in admin.get("/admin?ver=ocultos").text
    admin.post(f"/admin/r/{rid}/mostrar")
    assert client().get(f"/r/{rid}").status_code == 200


def test_flood_reports_expire_after_48h():
    c = client()
    rid = post_report(c, cat="anegada").json()["id"]
    bbox = "-27.5,-59.05,-27.4,-58.9"
    assert any(m["id"] == rid for m in c.get(f"/api/reportes?bbox={bbox}").json())
    from datetime import datetime, timedelta, timezone
    old = datetime.now(timezone.utc) - timedelta(hours=49)
    with db.conn() as conn:
        conn.execute(db._sql(f"UPDATE {db._t('reports')} SET updated_at = ? WHERE id = ?"), (db._ts(old), rid))
    assert not any(m["id"] == rid for m in c.get(f"/api/reportes?bbox={bbox}").json())


def test_api_markers_and_top_list():
    c = client()
    rid = post_report(c, address="Calle Falsa 123").json()["id"]
    markers = c.get("/api/reportes?bbox=-27.5,-59.05,-27.4,-58.9").json()
    m = next(x for x in markers if x["id"] == rid)
    assert m["c"] == "bache" and m["n"] == 1 and m["u"] == f"/r/{rid}"
    assert "Calle Falsa 123" in c.get("/").text


# ---------------------------------------------------------------- Compartir

def test_share_card_and_og_tags():
    c = client()
    rid = post_report(c, photo=jpeg_with_gps()).json()["id"]
    page = c.get(f"/r/{rid}").text
    assert 'property="og:image"' in page and f"/r/{rid}/tarjeta.png" in page and "wa.me" in page
    png = c.get(f"/r/{rid}/tarjeta.png")
    assert png.headers["content-type"] == "image/png"
    assert Image.open(BytesIO(png.content)).size == (1200, 630)


# ---------------------------------------------------------------- Seguridad

def test_cross_origin_post_blocked():
    c = client()
    rid = post_report(c).json()["id"]
    r = c.post(f"/r/{rid}/metoo", headers={"Origin": "https://sitio-malicioso.com"})
    assert r.status_code == 403


def test_report_rate_limit():
    c = client()
    for i in range(6):
        assert post_report(c, lat=CENTER[0] + i * 0.01, force=1).status_code == 201
    assert post_report(c, lat=CENTER[0] + 0.07, force=1).status_code == 429


def test_admin_requires_key_and_session():
    c = client()
    assert c.post("/admin/entrar", data={"clave": "incorrecta"}).status_code == 401
    rid = post_report(c).json()["id"]
    assert c.post(f"/admin/r/{rid}/ocultar").status_code == 403
    for _ in range(5):
        c.post("/admin/entrar", data={"clave": "otra-incorrecta"})
    assert c.post("/admin/entrar", data={"clave": "clave-de-prueba-larga-123"}).status_code == 429


def test_local_photo_path_traversal():
    c = client()
    assert c.get("/foto/../../server.py").status_code == 404
    assert c.get("/foto/%2e%2e/%2e%2e/etc/passwd").status_code == 404


def test_html_is_escaped():
    c = client()
    rid = post_report(c, description="<script>alert(1)</script>", address="<b>x</b>").json()["id"]
    page = c.get(f"/r/{rid}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page



# ---------------------------------------------------------------- Cuentas, comentarios, zona y novedades

def signup(c, name="vecina_test", pw="clave-segura-1"):
    return c.post("/registrarme", data={"apodo": name, "clave": pw, "acepto": "1", "sig": "/"},
                  follow_redirects=False)


def test_signup_login_logout_and_password_storage():
    c = client()
    r = signup(c)
    assert r.status_code == 303 and r.headers["location"].endswith("/perfil?nuevo=1")
    assert "@vecina_test" in c.get("/perfil").text
    u = db.get_user_by_name("VECINA_TEST")
    assert u and u["pass_hash"].startswith("scrypt$") and "clave-segura-1" not in u["pass_hash"]
    # Apodo repetido (sin importar mayúsculas)
    c2 = client()
    assert signup(c2, "Vecina_Test").status_code == 422
    # Salir y volver a entrar
    c.post("/salir")
    assert c.get("/perfil", follow_redirects=False).status_code == 303
    bad = c.post("/entrar", data={"apodo": "vecina_test", "clave": "otra", "sig": "/"}, follow_redirects=False)
    assert bad.status_code == 401
    ok = c.post("/entrar", data={"apodo": "vecina_test", "clave": "clave-segura-1", "sig": "/perfil"},
                follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/perfil"


def test_signup_rules():
    c = client()
    assert signup(c, "ab").status_code == 422
    assert signup(c, "admin").status_code == 422
    assert signup(c, "boludo").status_code == 422
    assert signup(c, "buen_nombre", "123").status_code == 422
    r = c.post("/registrarme", data={"apodo": "sin_acepto", "clave": "clave-segura-1", "sig": "/"})
    assert r.status_code == 422


def test_login_redirect_only_internal():
    c = client()
    signup(c, "redir_test")
    c.post("/salir")
    for evil in ["https://malo.com", "//malo.com", "/\\malo.com"]:
        r = c.post("/entrar", data={"apodo": "redir_test", "clave": "clave-segura-1", "sig": evil}, follow_redirects=False)
        assert r.headers["location"] == "/", evil


def test_session_dies_when_password_changes():
    from vecino import accounts
    c = client()
    signup(c, "cambio_clave")
    u = db.get_user_by_name("cambio_clave")
    db.set_password(u["id"], accounts.hash_password("nueva-clave-123"))
    assert c.get("/perfil", follow_redirects=False).status_code == 303


def test_report_with_account_shows_author_and_comments_flow():
    c = client()
    signup(c, "autora")
    rid = post_report(c).json()["id"]
    page = c.get(f"/r/{rid}").text
    assert "@autora" in page

    other = client()
    # Sin cuenta no se comenta
    assert other.post(f"/r/{rid}/comentar", data={"texto": "hola"}).status_code == 401
    signup(other, "vecino_dos")
    r = other.post(f"/r/{rid}/comentar", data={"texto": "Hace un mes que está así"}, headers={"HX-Request": "true"})
    assert r.status_code == 200 and "Hace un mes que está así" in r.text
    assert db.get_report(rid)["comments"] == 1
    # Insultos y datos personales no pasan
    bad = other.post(f"/r/{rid}/comentar", data={"texto": "son unos boludos"}, headers={"HX-Request": "true"})
    assert bad.status_code == 422 and "insultos" in bad.text
    phone = other.post(f"/r/{rid}/comentar", data={"texto": "llamen al 3624 555123"}, headers={"HX-Request": "true"})
    assert phone.status_code == 422
    # La autora ve la novedad
    notif = c.get("/novedades").text
    assert "@vecino_dos" in notif and "comentó tu reporte" in notif
    # El feed muestra el conteo
    assert "1</b> comentario" in c.get("/?ver=recientes").text


def test_comment_flags_hide_and_admin_restores():
    owner = client()
    signup(owner, "duenia")
    rid = post_report(owner).json()["id"]
    owner.post(f"/r/{rid}/comentar", data={"texto": "comentario discutible"})
    cid = db.list_comments(rid)[0]["id"]
    for i in range(3):
        f = client()
        signup(f, f"denunciante{i}")
        assert f.post(f"/c/{cid}/denunciar").status_code == 200
        f.post(f"/c/{cid}/denunciar")  # repetir no suma
    assert db.list_comments(rid) == []
    assert db.get_comment(cid)["flags"] == 3
    adm = client()
    adm.post("/admin/entrar", data={"clave": "clave-de-prueba-larga-123"})
    assert "comentario discutible" in adm.get("/admin?ver=comentarios").text
    adm.post(f"/admin/c/{cid}/mostrar")
    assert len(db.list_comments(rid)) == 1 and db.get_report(rid)["comments"] == 1


def test_zone_feed_and_new_reports_in_zone():
    c = client()
    signup(c, "con_zona")
    r = c.post("/perfil/zona", data={"lat": CENTER[0], "lon": CENTER[1], "radio": 500}, follow_redirects=False)
    assert r.status_code == 303
    other = client()
    near = post_report(other, "luz").json()["id"]
    far = post_report(other, "agua", lat=-27.50, lon=-58.95).json()["id"]
    page = c.get("/").text  # con zona, el feed arranca en "Cerca tuyo"
    feed = page[page.index('id="feed"'):page.index('<aside')]  # sin la columna lateral
    assert f"/r/{near}" in feed and f"/r/{far}" not in feed
    assert "Nuevo en tu zona" in c.get("/novedades").text
    # Fuera del Gran Resistencia no se puede elegir zona
    assert c.post("/perfil/zona", data={"lat": -34.6, "lon": -58.4, "radio": 500}).status_code == 400


def test_feed_pagination():
    c = client()
    for i in range(12):
        security.report_limiter.reset()
        post_report(c, "bache", lat=CENTER[0] + i * 0.002, lon=CENTER[1])
    first = c.get("/?ver=recientes").text
    assert first.count('class="card"') == 10 and "desde=10" in first
    more = c.get("/feed?ver=recientes&desde=10").text
    assert more.count('class="card"') == 2


def test_official_claim_number():
    c = client()
    rid = post_report(c).json()["id"]
    assert c.post(f"/r/{rid}/reclamo-oficial", data={"numero": "RD-2026-1234"}).status_code == 401
    signup(c, "reclamadora")
    assert c.post(f"/r/{rid}/reclamo-oficial", data={"numero": "<script>"}).status_code == 400
    r = c.post(f"/r/{rid}/reclamo-oficial", data={"numero": "RD-2026-1234"})
    assert r.status_code == 200 and "RD-2026-1234" in r.text
    assert "Reclamo oficial" in c.get("/?ver=recientes").text


def test_weather_banner_and_flood_points():
    from vecino import weather
    c = client()
    post_report(c, "anegada")
    weather._set_for_tests({"temp": 24, "now": "lluvia", "max": 27, "min": 21, "rain_today": 30, "rain_tomorrow": 12,
                            "prob": 90, "rain_48": 42, "alert": True})
    from vecino import config
    config.WEATHER_ON = True
    try:
        html = c.get("/").text
        assert "Se esperan 42 mm" in html and "/mapa?tipo=anegada" in html
    finally:
        config.WEATHER_ON = False
        weather._set_for_tests(None)
    assert '"floods": [[' in c.get("/mapa?tipo=anegada").text.replace("&#34;", '"')


def test_delete_account_keeps_reports_without_author():
    c = client()
    signup(c, "me_voy")
    rid = post_report(c).json()["id"]
    c.post(f"/r/{rid}/comentar", data={"texto": "chau"})
    assert c.post("/perfil/borrar", data={"confirmo": "otro"}).status_code == 400
    c.post("/perfil/borrar", data={"confirmo": "me_voy"})
    assert db.get_user_by_name("me_voy") is None
    rep = db.get_report(rid)
    assert rep and rep["user_id"] is None and db.list_comments(rid) == []


def test_moderation_filter():
    from vecino import moderation as m
    assert not m.is_clean("qué pelotudos")
    assert m.is_clean("el vecino forrado de la esquina")
    assert m.is_clean("Av. Sarmiento al 1200")
    assert m.has_personal_data("escribime a juan@mail.com")
    assert not m.has_personal_data("cuesta $1.200.000")


def test_app_page_and_versioned_assets():
    c = client()
    assert c.get("/app").status_code == 200
    home = c.get("/").text
    assert "app.css?v=" in home and "install.js?v=" in home and "data-app-download" in home
    assert home.count(">Entrar<") <= 2  # menú de escritorio y barra inferior, nunca repetido en la misma barra
    sw = c.get("/sw.js").text
    assert "__V__" not in sw and "app.css?v=" in sw


def test_seed_loads_official_reports_once(tmp_path, monkeypatch):
    import json
    from vecino import seed
    items = json.loads(seed.DATA.read_text(encoding="utf-8"))[:3]
    for it in items:
        it["lat"], it["lon"] = CENTER
    f = tmp_path / "seed.json"
    f.write_text(json.dumps(items))
    monkeypatch.setattr(seed, "DATA", f)
    seed.main()
    seed.main()
    reps = db.recent_reports(10)
    assert len(reps) == 3 and all(r["author"] == "che_vecino" and r["source_url"] for r in reps)
    page = client().get(f"/r/{reps[0]['id']}").text
    assert "Fuente:" in page and reps[0]["source_name"] in page
    # La cuenta oficial no permite iniciar sesión
    from vecino import accounts
    assert accounts.authenticate("che_vecino", "!sin-acceso") is None


def test_address_search(monkeypatch):
    from vecino import geocode
    c = client()
    monkeypatch.setattr(geocode, "search", lambda *a, **k: [{"lat": -27.45, "lon": -58.98, "label": "Av. Sarmiento 1200"}])
    assert c.get("/api/buscar?q=Sarmiento 1200").json()[0]["label"] == "Av. Sarmiento 1200"
    assert c.get("/api/buscar?q=ab").json() == []
    monkeypatch.setattr(geocode, "search", lambda *a, **k: None)
    assert c.get("/api/buscar?q=Sarmiento").status_code == 503
    assert c.get("/app/qr.svg").headers["content-type"].startswith("image/svg")


def test_neighbor_adds_photo_to_report_without_one():
    c = client()
    rid = post_report(c).json()["id"]
    assert "Sumale una foto" in c.get(f"/r/{rid}").text
    jpg = jpeg_with_gps()
    assert c.post(f"/r/{rid}/foto", files={"photo": ("f.jpg", jpg, "image/jpeg")}).status_code == 401
    signup(c, "fotografa")
    r = c.post(f"/r/{rid}/foto", files={"photo": ("f.jpg", jpg, "image/jpeg")}, follow_redirects=False)
    assert r.status_code == 303
    rep = db.get_report(rid)
    assert rep["photo_key"] and rep["photo_author"] == "fotografa"
    assert "Foto: @fotografa" in c.get(f"/r/{rid}").text
    assert c.post(f"/r/{rid}/foto", files={"photo": ("f.jpg", jpg, "image/jpeg")}).status_code == 409
    assert c.get(f"/r/{rid}/tarjeta.png").status_code == 200


def test_whole_province_birthdays_and_places(monkeypatch):
    from datetime import datetime, timedelta, timezone
    c = client()
    # Presidencia Roque Sáenz Peña (interior del Chaco) ahora está dentro de la zona
    assert post_report(c, "bache", lat=-26.785, lon=-60.438).status_code == 201
    rid = post_report(c, "luz").json()["id"]
    old = (datetime.now(timezone.utc) - timedelta(days=101))
    with db.conn() as cn:
        cn.execute(db._sql(f"UPDATE {db._t('reports')} SET created_at = ? WHERE id = ?"),
                   (old if db.USE_PG else old.isoformat(), rid))
    page = c.get(f"/r/{rid}").text
    assert "cumple 100 días" in page
    img = c.get(f"/r/{rid}/cumple.png")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert "Cumplió 100 días" in c.get("/?ver=recientes").text
    db.set_place(rid, "Villa Prosperidad", "Resistencia")
    from vecino import cache
    cache.clear()
    html = c.get("/barrios").text
    assert "Villa Prosperidad" in html
    assert "Resistencia" in c.get("/barrios?por=localidad").text
    # Íconos dibujados en lugar de letras
    assert "<svg" in c.get("/mapa").text


def test_places_departamento_no_es_localidad_y_ciudad_no_es_barrio():
    from vecino import places, db
    assert places.classify({"district": "Resistencia", "county": "San Fernando"}) == (None, "Resistencia")
    assert places.classify({"locality": "Villa Prosperidad", "city": "Resistencia", "county": "Departamento San Fernando"}) == ("Villa Prosperidad", "Resistencia")
    assert places.classify({"county": "San Fernando"}) == (None, None)
    assert places.classify({"city": "Quitilipi", "county": "Quitilipi"}) == (None, "Quitilipi")
    # Corrige lo guardado mal y el ranking por barrio no muestra localidades
    db.create_report("plcuno01", "otro", -26.2, -61.2, None, None, None, "kplc")
    db.set_place("plcuno01", "Resistencia", "San Fernando")
    assert db.reset_bad_places(places.is_valid) >= 1
    db.set_place("plcuno01", None, "Resistencia")
    assert all(x["lugar"] != "Resistencia" for x in db.place_ranking("barrio"))
    assert any(x["lugar"] == "Resistencia" for x in db.place_ranking("localidad"))


def _fake_sub(n):
    return {"endpoint": f"https://push.example.com/{n}", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}


def test_push_avisos(monkeypatch):
    import pushkit
    from vecino import notify
    pub, priv = pushkit.generate_keys()
    monkeypatch.setenv("VAPID_PUBLIC_KEY", pub)
    monkeypatch.setenv("VAPID_PRIVATE_KEY", priv)
    monkeypatch.setenv("PUSH_PRUEBA", "1")
    sent = []
    monkeypatch.setattr(pushkit, "_sender", lambda sub, payload: sent.append((sub["endpoint"], payload)) or 201)
    monkeypatch.setattr(pushkit, "send", lambda subs, payload, on_gone=None, wait=False:
                        [pushkit._send_one(s, payload) for s in subs])
    with db.conn() as c:
        c.execute(db._sql(f"DELETE FROM {db._t('push_subs')}"))
        c.execute(db._sql(f"DELETE FROM {db._t('push_log')}"))

    owner = client()
    signup(owner, "duenia")
    owner.post("/perfil/zona", data={"lat": CENTER[0], "lon": CENTER[1], "radio": 1500})
    assert 'data-key="' in owner.get("/novedades").text           # el botón aparece con claves cargadas
    assert owner.post("/push/suscribir", json=_fake_sub("owner")).status_code == 204
    assert owner.post("/push/suscribir", json={"endpoint": "http://x"}).status_code == 400

    # Reclamo nuevo en la zona de "duenia" hecho por otro vecino -> aviso de zona (y no se repite enseguida)
    other = client()
    signup(other, "otro_vecino")
    rid = post_report(other).json()["id"]
    assert [e for e, p in sent if p["title"] == "Nuevo reclamo en tu zona"] == ["https://push.example.com/owner"]
    post_report(other, cat="luz", lat=CENTER[0] + 0.002)
    assert len([1 for e, p in sent if p["title"] == "Nuevo reclamo en tu zona"]) == 1

    # Reclamo de "duenia": un comentario le avisa a ella, no al que comenta
    sent.clear()
    mine = post_report(owner, cat="agua", lat=CENTER[0] - 0.004).json()["id"]
    other.post("/push/suscribir", json=_fake_sub("other"))
    other.post(f"/r/{mine}/comentar", data={"texto": "Acá también pasa lo mismo"})
    assert [(e, p["title"]) for e, p in sent] == [("https://push.example.com/owner", "@otro_vecino comentó tu reclamo")]

    # Se resuelve: avisa a la dueña y a los que se sumaron
    sent.clear()
    other.post(f"/r/{mine}/metoo")
    report = db.get_report(mine)
    notify.resolved(report)
    assert {e for e, _ in sent} == {"https://push.example.com/owner", "https://push.example.com/other"}

    # Aviso de prueba: solo a quien lo pide
    sent.clear()
    assert owner.post("/push/prueba", json={"endpoint": "https://push.example.com/owner"}).status_code == 204
    assert [e for e, _ in sent] == ["https://push.example.com/owner"]
    assert owner.post("/push/prueba", json={"endpoint": "https://push.example.com/nadie"}).status_code == 404

    # Baja
    owner.post("/push/baja", json={"endpoint": "https://push.example.com/owner"})
    assert db.push_for_user(db.get_user_by_name("duenia")["id"]) == []
    assert db.push_once("k1") and not db.push_once("k1")


def test_push_apagado_sin_claves(monkeypatch):
    monkeypatch.delenv("VAPID_PUBLIC_KEY", raising=False)
    c = client()
    assert "push.js" not in c.get("/").text
    assert c.post("/push/suscribir", json=_fake_sub("x")).status_code == 404


def test_aviso_de_prueba_apagado_en_produccion(monkeypatch):
    monkeypatch.delenv("PUSH_PRUEBA", raising=False)
    assert client().post("/push/prueba", json={"endpoint": "https://push.example.com/x"}).status_code == 404


def test_reclamos_de_diarios_con_fecha_de_la_nota():
    from datetime import datetime, timezone
    from vecino import seed
    assert seed.since("octubre de 2026") == datetime(2026, 10, 31, 15, 0, tzinfo=timezone.utc)
    assert seed.since("sin fecha") is None
    assert seed.since("diciembre de 2099") <= datetime.now(timezone.utc)
