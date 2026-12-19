import httpx
import pytest
from fastapi.testclient import TestClient

from app import peliculas


# ---------- lógica pura ----------

def test_elegir_generos_coincidencia_total():
    ids, txt = peliculas.elegir_generos([[35, 18], [35, 27], [35]])
    assert ids == [35] and "Coinciden todos" in txt


def test_elegir_generos_sin_coincidencia_usa_los_mas_votados():
    ids, txt = peliculas.elegir_generos([[35, 18], [27, 18], [28]])
    assert ids[0] == 18 and len(ids) == 3 and "más elegidos" in txt


def test_elegir_generos_ignora_a_quien_no_eligio():
    assert peliculas.elegir_generos([[], [27], []])[0] == [27]
    assert peliculas.elegir_generos([[], []]) == ([], "Populares de todos los géneros")


def test_respaldo_prioriza_los_generos():
    terror = 27
    elegidas = peliculas.respaldo([terror], 10)
    n_terror = sum("Terror" in p["generos"] for p in peliculas.PELICULAS_RESPALDO)
    assert len(elegidas) == 10
    assert all("Terror" in p["generos"] for p in elegidas[:n_terror])


# ---------- TMDB ----------

def _mock_tmdb(monkeypatch, handler):
    real = httpx.Client

    def fabrica(*a, **k):
        k["transport"] = httpx.MockTransport(handler)
        return real(*a, **k)
    monkeypatch.setattr(peliculas.httpx, "Client", fabrica)


@pytest.fixture()
def sin_tmdb(monkeypatch):
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("TMDB_READ_TOKEN", raising=False)
    peliculas._cache_plataformas.update(hasta=0.0, datos=[])


def test_tmdb_sin_credenciales_no_hace_requests(sin_tmdb):
    assert peliculas.buscar_en_tmdb([], 10) == []
    assert not peliculas.tmdb_configurado()


def test_tmdb_token_de_lectura_va_en_el_header(sin_tmdb, monkeypatch):
    monkeypatch.setenv("TMDB_READ_TOKEN", "eyJ" + "a" * 60)
    visto = {}

    def handler(request):
        visto.setdefault("auth", request.headers.get("authorization", ""))
        visto.setdefault("params", dict(request.url.params))       # la primera consulta
        return httpx.Response(200, json={"results": []})
    _mock_tmdb(monkeypatch, handler)
    peliculas.buscar_en_tmdb([35, 18], 5)
    assert visto["auth"].startswith("Bearer eyJ")
    assert "api_key" not in visto["params"]
    assert visto["params"]["with_genres"] == "35|18"          # cualquiera de los géneros


def test_tmdb_api_key_v3_va_como_parametro(sin_tmdb, monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "clavecorta123")
    visto = {}

    def handler(request):
        visto["params"] = dict(request.url.params)
        return httpx.Response(200, json={"results": [
            {"title": "Relatos salvajes", "release_date": "2014-08-21", "genre_ids": [35, 18], "poster_path": "/x.jpg"},
            {"title": "Sin póster", "release_date": "2020-01-01", "genre_ids": [35], "poster_path": None},
        ]})
    _mock_tmdb(monkeypatch, handler)
    res = peliculas.buscar_en_tmdb([], 10)
    assert visto["params"]["api_key"] == "clavecorta123"
    assert res == [{"titulo": "Relatos salvajes", "anio": "2014", "generos": ["Comedia", "Drama"],
                    "poster": peliculas.TMDB_IMG + "/x.jpg"}]          # descarta las que no tienen póster


def test_token_pegado_en_api_key_tambien_funciona(sin_tmdb, monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "eyJ" + "b" * 60)
    headers, params = peliculas.credenciales_tmdb()
    assert headers["Authorization"].startswith("Bearer") and params == {}


def test_tmdb_caido_devuelve_vacio(sin_tmdb, monkeypatch):
    monkeypatch.setenv("TMDB_API_KEY", "x")
    _mock_tmdb(monkeypatch, lambda request: httpx.Response(401))
    assert peliculas.buscar_en_tmdb([], 5) == []


# ---------- flujo completo: dos personas, dos navegadores ----------

def _crear(client, nombre="Maxi"):
    r = client.post("/api/peliculas/crear-sesion", data={"nombre": nombre}, follow_redirects=False)
    return r.headers["location"].split("/")[-1]


def _otro_navegador():
    import app.main as main
    return TestClient(main.app)


def _unir(navegador, codigo, nombre):
    return navegador.post("/api/peliculas/unirse", data={"codigo": codigo, "nombre": nombre}, follow_redirects=False)


def _empezar(client, cantidad=5, quien=None):
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    return (quien or client).post("/api/peliculas/buscar", data={"sesion_id": sesion_id, "cantidad": str(cantidad)},
                       follow_redirects=False)


def test_sala_de_espera_y_no_se_puede_empezar_solo(client, sin_tmdb):
    codigo = _crear(client)
    pagina = client.get(f"/peliculas/sesion/{codigo}").text
    assert "Sala de espera" in pagina and "qr.svg" in pagina
    _empezar(client)
    assert not client.db.db.get("peliculas_sugeridas")        # hace falta al menos 2 personas


def test_generos_de_todos_definen_las_peliculas(client, sin_tmdb):
    codigo = _crear(client)
    juli = _otro_navegador()
    _unir(juli, codigo, "Juli")
    assert client.post(f"/api/peliculas/{codigo}/generos", data={"generos": ["35", "18"]}).json()["ok"]
    assert juli.post(f"/api/peliculas/{codigo}/generos", data={"generos": ["35"]}).json()["generos"] == [35]
    _empezar(client, 5)
    pelis = client.db.db["peliculas_sugeridas"]
    n_comedias = sum("Comedia" in p["generos"] for p in peliculas.PELICULAS_RESPALDO)
    assert len(pelis) == 5
    assert sum("Comedia" in p["generos"] for p in pelis) == min(5, n_comedias)


def test_todos_ven_la_misma_lista_en_el_mismo_orden_y_hay_match(client, sin_tmdb):
    codigo = _crear(client)
    juli = _otro_navegador()
    _unir(juli, codigo, "Juli")
    _empezar(client, 5)

    import json, re
    def lista(nav):
        html = nav.get(f"/peliculas/sesion/{codigo}").text
        datos = json.loads(re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S).group(1))
        return [p["id"] for p in datos["pendientes"]]

    orden_maxi, orden_juli = lista(client), lista(juli)
    assert orden_maxi == orden_juli and len(orden_maxi) == 5

    primera = orden_maxi[0]
    assert client.post("/api/peliculas/votar", data={"pelicula_id": primera, "voto": "true"}).json()["match"] is None
    match = juli.post("/api/peliculas/votar", data={"pelicula_id": primera, "voto": "true"}).json()["match"]
    assert match["id"] == primera
    estado = client.get(f"/api/peliculas/estado/{codigo}").json()
    assert [m["id"] for m in estado["matches"]] == [primera] and estado["empezo"]
    assert primera not in lista(client)                       # ya no hay que votarla


def test_un_no_impide_el_match(client, sin_tmdb):
    codigo = _crear(client)
    juli = _otro_navegador()
    _unir(juli, codigo, "Juli")
    _empezar(client)
    peli = client.db.db["peliculas_sugeridas"][0]["id"]
    client.post("/api/peliculas/votar", data={"pelicula_id": peli, "voto": "true"})
    assert juli.post("/api/peliculas/votar", data={"pelicula_id": peli, "voto": "false"}).json()["match"] is None


def test_un_nombre_en_uso_no_entrega_la_identidad(client, sin_tmdb):
    """Seguridad: escribir el nombre de otra persona no debe dar su sesión (ni sus votos)."""
    codigo = _crear(client)
    _unir(_otro_navegador(), codigo, "Juli")
    intruso = _otro_navegador()
    r = intruso.post("/api/peliculas/unirse", data={"codigo": codigo, "nombre": "juli"}, follow_redirects=False)
    assert r.status_code == 409 and "Ya hay alguien llamado" in r.text
    assert not any(k.startswith("pm_user_") for k in intruso.cookies.keys())
    assert len(client.db.db["sesion_usuarios"]) == 2


def test_nadie_se_hace_pasar_por_quien_creo_la_sala(client, sin_tmdb):
    codigo = _crear(client)                       # creada por "Maxi"
    intruso = _otro_navegador()
    r = intruso.post("/api/peliculas/unirse", data={"codigo": codigo, "nombre": "MAXI"}, follow_redirects=False)
    assert r.status_code == 409
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    r = intruso.post("/api/peliculas/buscar", data={"sesion_id": sesion_id, "cantidad": "5", "plataformas": ["8"]})
    assert r.status_code in (401, 403) or "Solo" in r.text
    assert len(client.db.db["peliculas_sugeridas"]) == 0


def test_link_con_codigo_redirige_si_ya_estaba_unido(client):
    codigo = _crear(client)
    r = client.get(f"/peliculas?codigo={codigo}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(codigo)


def test_sin_cookie_redirige_a_unirse(client):
    codigo = _crear(client)
    r = _otro_navegador().get(f"/peliculas/sesion/{codigo}", follow_redirects=False)
    assert r.status_code == 303 and f"codigo={codigo}" in r.headers["location"]


def test_no_se_puede_votar_sin_pertenecer(client, sin_tmdb):
    codigo = _crear(client)
    _unir(_otro_navegador(), codigo, "Juli")
    _empezar(client)
    peli = client.db.db["peliculas_sugeridas"][0]["id"]
    assert _otro_navegador().post("/api/peliculas/votar", data={"pelicula_id": peli, "voto": "true"}).status_code == 403


def test_solo_quien_creo_la_sala_puede_empezar(client, sin_tmdb):
    codigo = _crear(client)
    juli = _otro_navegador()
    _unir(juli, codigo, "Juli")
    _empezar(client, quien=juli)
    assert not client.db.db.get("peliculas_sugeridas")


def test_no_se_pueden_guardar_generos_ajenos(client):
    codigo = _crear(client)
    assert _otro_navegador().post(f"/api/peliculas/{codigo}/generos", data={"generos": ["35"]}).status_code == 403


def test_qr_de_la_sala(client):
    codigo = _crear(client)
    r = client.get(f"/peliculas/sesion/{codigo}/qr.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert client.get("/peliculas/sesion/NOEXIS/qr.svg").status_code == 404


def test_codigo_invalido_muestra_error(client):
    r = client.post("/api/peliculas/unirse", data={"codigo": "ZZZZZZ", "nombre": "Juli"})
    assert r.status_code == 404 and "Código inválido" in r.text and "<nav" in r.text


def test_nombre_vacio(client):
    assert client.post("/api/peliculas/crear-sesion", data={"nombre": "   "}).status_code == 400


def test_titulos_con_html_se_escapan(client, sin_tmdb, monkeypatch):
    monkeypatch.setattr(peliculas, "respaldo", lambda g, c: [
        {"titulo": "</script><script>alert(1)</script>", "anio": "2020", "generos": [], "poster": ""}])
    codigo = _crear(client)
    _unir(_otro_navegador(), codigo, "Juli")
    _empezar(client)
    html = client.get(f"/peliculas/sesion/{codigo}").text
    assert "<script>alert(1)</script>" not in html


# ---------- plataformas (JustWatch vía TMDB) ----------

PROVEEDORES = {"results": [
    {"provider_id": 337, "provider_name": "Disney Plus", "logo_path": "/d.jpg", "display_priorities": {"AR": 3}},
    {"provider_id": 8, "provider_name": "Netflix", "logo_path": "/n.jpg", "display_priorities": {"AR": 1}},
    {"provider_id": 119, "provider_name": "Amazon Prime Video", "logo_path": "/a.jpg", "display_priorities": {"AR": 2}},
]}


def _peli(titulo, generos=(35,)):
    return {"title": titulo, "release_date": "2020-01-01", "genre_ids": list(generos), "poster_path": "/p.jpg"}


@pytest.fixture()
def tmdb_falso(sin_tmdb, monkeypatch):
    """TMDB simulado: lista de plataformas + discover que registra cada consulta."""
    monkeypatch.setenv("TMDB_READ_TOKEN", "eyJ" + "c" * 60)
    llamadas = []
    respuestas = {"discover": lambda params: [_peli(f"Peli {i}") for i in range(20)]}

    def handler(request):
        params = dict(request.url.params)
        if request.url.path.endswith("/watch/providers/movie"):
            llamadas.append(("plataformas", params))
            return httpx.Response(200, json=PROVEEDORES)
        llamadas.append(("discover", params))
        return httpx.Response(200, json={"results": respuestas["discover"](params)})
    _mock_tmdb(monkeypatch, handler)
    return llamadas, respuestas


def test_lista_de_plataformas_ordenada_y_cacheada(tmdb_falso):
    llamadas, _ = tmdb_falso
    lista = peliculas.plataformas_disponibles()
    assert [p["nombre"] for p in lista] == ["Netflix", "Amazon Prime Video", "Disney Plus"]
    assert lista[0]["logo"] == peliculas.TMDB_LOGO + "/n.jpg"
    peliculas.plataformas_disponibles()
    assert sum(1 for t, _ in llamadas if t == "plataformas") == 1          # segunda vez sale del caché
    assert llamadas[0][1]["watch_region"] == "AR"


# Lista parecida a la real de Argentina: variantes, canales, tiendas y HBO Max muy abajo en la prioridad
PROVEEDORES_AR = [
    (8, "Netflix", 1), (119, "Amazon Prime Video", 2), (337, "Disney Plus", 3), (2, "Apple TV", 4),
    (3, "Google Play Movies", 5), (10, "Amazon Video", 6), (1796, "Netflix Standard with Ads", 7),
    (283, "Crunchyroll", 8), (11, "MUBI", 9), (167, "Claro video", 10), (300, "Pluto TV", 11),
    (531, "Paramount Plus", 12), (350, "Apple TV Plus", 13), (582, "Paramount+ Amazon Channel", 14),
    (1853, "Paramount Plus Apple TV Channel ", 15), (2100, "Amazon Prime Video with Ads", 16),
    (190, "Curiosity Stream", 17), (457, "VIX ", 18), (1899, "Max", 22), (384, "HBO Max", 23),
    (1825, "HBO Max Amazon Channel", 24), (2250, "Mercado Play", 25), (588, "MGM Amazon Channel", 26),
]


def test_agrupa_variantes_y_hbo_max_siempre_aparece():
    filas = [{"provider_id": i, "provider_name": n, "logo_path": "/x.jpg", "display_priorities": {"AR": pr}}
             for i, n, pr in PROVEEDORES_AR]
    lista = peliculas.agrupar_plataformas(filas)
    por_nombre = {p["nombre"]: p for p in lista}
    destacadas = [p["nombre"] for p in lista if p["destacada"]]
    assert destacadas[:5] == ["Netflix", "Amazon Prime Video", "Disney Plus", "HBO Max", "Apple TV Plus"]
    assert sorted(por_nombre["HBO Max"]["ids"]) == [384, 1825, 1899]
    assert sorted(por_nombre["Netflix"]["ids"]) == [8, 1796]
    assert sorted(por_nombre["Amazon Prime Video"]["ids"]) == [119, 2100]
    assert sorted(por_nombre["Paramount Plus"]["ids"]) == [531, 582, 1853]
    assert "Mercado Play" in destacadas
    nombres = set(por_nombre)
    assert not nombres & {"Google Play Movies", "Amazon Video", "Apple TV", "MGM Amazon Channel", "Max"}
    assert len(nombres) == len(lista)       # sin duplicados


def test_elegir_hbo_max_busca_con_todos_sus_ids(client, monkeypatch, sin_tmdb):
    monkeypatch.setattr(peliculas, "plataformas_disponibles", lambda: [
        {"id": 8, "ids": [8, 1796], "nombre": "Netflix", "logo": "", "destacada": True},
        {"id": 1899, "ids": [1899, 384, 1825], "nombre": "HBO Max", "logo": "", "destacada": True}])
    pedidas = []
    monkeypatch.setattr(peliculas, "buscar_en_tmdb", lambda g, c, pl=None: pedidas.append(pl) or [])
    codigo, _ = _sala_lista(client)
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    client.post("/api/peliculas/buscar", data={"sesion_id": sesion_id, "cantidad": "5", "plataformas": ["1899", "999"]})
    assert pedidas[0] == [384, 1825, 1899]


def test_sin_tmdb_no_hay_plataformas(sin_tmdb):
    assert peliculas.plataformas_disponibles() == []


def test_filtra_por_plataformas_y_region(tmdb_falso):
    llamadas, _ = tmdb_falso
    res = peliculas.buscar_en_tmdb([35], 10, [8, 337])
    params = [p for t, p in llamadas if t == "discover"][0]
    assert params["with_watch_providers"] == "8|337" and params["watch_region"] == "AR"
    assert params["with_genres"] == "35" and len(res) == 10


def test_si_hay_pocas_afloja_generos_pero_no_plataformas(tmdb_falso):
    llamadas, respuestas = tmdb_falso
    respuestas["discover"] = lambda params: [] if "with_genres" in params else [_peli("Solo sin género")]
    res = peliculas.buscar_en_tmdb([27], 5, [8])
    discovers = [p for t, p in llamadas if t == "discover"]
    assert res and res[0]["titulo"] == "Solo sin género"
    assert all(p["with_watch_providers"] == "8" for p in discovers)       # la plataforma nunca se suelta
    assert "with_genres" not in discovers[-1]


def _sala_lista(client):
    from fastapi.testclient import TestClient
    import app.main as main
    r = client.post("/api/peliculas/crear-sesion", data={"nombre": "Maxi"}, follow_redirects=False)
    codigo = r.headers["location"].split("/")[-1]
    juli = TestClient(main.app)
    juli.post("/api/peliculas/unirse", data={"codigo": codigo, "nombre": "Juli"}, follow_redirects=False)
    return codigo, juli


def test_creador_ve_plataformas_y_los_demas_no(client, tmdb_falso):
    codigo, juli = _sala_lista(client)
    assert "Netflix" in client.get(f"/peliculas/sesion/{codigo}").text
    assert "Netflix" not in juli.get(f"/peliculas/sesion/{codigo}").text
    assert "JustWatch" in client.get(f"/peliculas/sesion/{codigo}").text      # atribución obligatoria


def test_empezar_con_plataformas_ignora_ids_invalidos(client, tmdb_falso):
    llamadas, _ = tmdb_falso
    codigo, _ = _sala_lista(client)
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    client.post("/api/peliculas/buscar", data={"sesion_id": sesion_id, "cantidad": "5",
                                               "plataformas": ["8", "999", "abc"]}, follow_redirects=False)
    params = [p for t, p in llamadas if t == "discover"][0]
    assert params["with_watch_providers"] == "8"
    assert len(client.db.db["peliculas_sugeridas"]) == 5


def test_plataformas_sin_resultados_no_deja_la_sala_vacia(client, tmdb_falso):
    _, respuestas = tmdb_falso
    respuestas["discover"] = lambda params: [] if "with_watch_providers" in params else [_peli(f"X{i}") for i in range(10)]
    codigo, _ = _sala_lista(client)
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    client.post("/api/peliculas/buscar", data={"sesion_id": sesion_id, "cantidad": "5", "plataformas": ["8"]})
    assert len(client.db.db["peliculas_sugeridas"]) == 5


# ---------- duplicados y personas que no votan ----------

def test_doble_clic_en_unirme_no_duplica(client):
    """Dos pedidos simultáneos con el mismo nombre (doble clic) -> una sola persona."""
    import threading
    codigo = _crear(client)
    navegadores = [_otro_navegador() for _ in range(4)]
    hilos = [threading.Thread(target=_unir, args=(n, codigo, "Jorge")) for n in navegadores]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    nombres = [u["nombre"] for u in client.db.db["usuarios_peliculas"]
               if u["id"] in {m["usuario_id"] for m in client.db.db["sesion_usuarios"]}]
    assert sorted(nombres) == ["Jorge", "Maxi"]


def test_carrera_con_mismo_nombre_retira_al_nuevo_sin_darle_la_identidad(client):
    codigo = _crear(client)
    _unir(_otro_navegador(), codigo, "Jorge")
    sesion_id = client.db.db["sesiones_match"][0]["id"]
    # simula un duplicado que se coló (por ejemplo, desde otro servidor)
    dup = client.db.base.table("usuarios_peliculas").insert({"nombre": "jorge"}).execute().data[0]
    client.db.base.table("sesion_usuarios").insert({"sesion_id": sesion_id, "usuario_id": dup["id"]}).execute()
    original = next(u["id"] for u in client.db.db["usuarios_peliculas"] if u["nombre"] == "Jorge")
    assert original and peliculas._es_unico(sesion_id, dup, "jorge") is False
    assert dup["id"] not in {m["usuario_id"] for m in client.db.db["sesion_usuarios"]}


def _sala_trabada(client):
    """Maxi y Jorge votan que sí a todo, pero hay un 'Jorge 2' fantasma que nunca vota."""
    codigo = _crear(client)
    jorge = _otro_navegador()
    _unir(jorge, codigo, "Jorge")
    _unir(_otro_navegador(), codigo, "Jorge 2")
    _empezar(client, 5)
    for p in client.db.db["peliculas_sugeridas"]:
        assert client.post("/api/peliculas/votar", data={"pelicula_id": p["id"], "voto": "true"}).json()["match"] is None
        assert jorge.post("/api/peliculas/votar", data={"pelicula_id": p["id"], "voto": "true"}).json()["match"] is None
    return codigo, jorge


def test_progreso_por_persona_sin_exponer_ids_de_cookie(client, sin_tmdb):
    codigo, _ = _sala_trabada(client)
    estado = client.get(f"/api/peliculas/estado/{codigo}").json()
    assert {p["nombre"]: p["votos"] for p in estado["personas"]} == {"Maxi": 5, "Jorge": 5, "Jorge 2": 0}
    assert estado["total"] == 5
    ids_cookie = {m["usuario_id"] for m in client.db.db["sesion_usuarios"]}
    assert not any(i in str(estado) for i in ids_cookie)          # el ref no es el valor de la cookie


def test_quitar_al_fantasma_genera_los_matches(client, sin_tmdb):
    codigo, _ = _sala_trabada(client)
    fantasma = next(p for p in client.get(f"/api/peliculas/estado/{codigo}").json()["personas"] if p["nombre"] == "Jorge 2")
    r = client.post(f"/api/peliculas/{codigo}/quitar/{fantasma['ref']}").json()
    assert r["ok"] and len(r["nuevos_matches"]) == 5
    assert len(client.get(f"/api/peliculas/estado/{codigo}").json()["matches"]) == 5


def test_quitar_permisos(client, sin_tmdb):
    codigo, jorge = _sala_trabada(client)
    personas = {p["nombre"]: p["ref"] for p in client.get(f"/api/peliculas/estado/{codigo}").json()["personas"]}
    assert jorge.post(f"/api/peliculas/{codigo}/quitar/{personas['Jorge 2']}").status_code == 403   # no es el creador
    assert client.post(f"/api/peliculas/{codigo}/quitar/{personas['Maxi']}").status_code == 400     # a sí mismo
    assert client.post(f"/api/peliculas/{codigo}/quitar/no-existe").status_code == 404
