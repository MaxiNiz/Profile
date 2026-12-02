from decimal import Decimal

import pytest

from app.gastos import calcular_balances, dividir_monto, parsear_monto, simplificar_deudas

D = Decimal


# ---------- lógica pura ----------

@pytest.mark.parametrize("entrada,esperado", [
    ("1500", D("1500.00")), ("1500.5", D("1500.50")), ("1.500,50", D("1500.50")),
    ("$ 2.000", D("2000.00")), ("1.250.000", D("1250000.00")), ("$2000", D("2000.00")), ("0,01", D("0.01")),
])
def test_parsear_monto(entrada, esperado):
    assert parsear_monto(entrada) == esperado


@pytest.mark.parametrize("entrada", ["", "abc", "0", "-50", "1e12", "999999999999"])
def test_parsear_monto_invalido(entrada):
    assert parsear_monto(entrada) is None


def test_dividir_siempre_suma_el_total():
    for total in ["100", "0.05", "1234.57", "10"]:
        for n in range(1, 8):
            assert sum(dividir_monto(D(total), n)) == D(total)


def _gasto(gid, monto, pagador):
    return {"id": gid, "monto": monto, "pagado_por": pagador}


def _parts(gid, montos: dict):
    return [{"gasto_id": gid, "miembro_alias": a, "monto_individual": m} for a, m in montos.items()]


def test_balances_y_deudas_caso_asado():
    # Maxi pagó 3000 entre 3; Juli pagó 600 solo entre Juli y Homero
    gastos = [_gasto("g1", 3000, "Maxi"), _gasto("g2", 600, "Juli")]
    partes = _parts("g1", {"Maxi": 1000, "Juli": 1000, "Homero": 1000}) + _parts("g2", {"Juli": 300, "Homero": 300})
    balance = calcular_balances(["Maxi", "Juli", "Homero"], gastos, partes)
    assert balance == {"Maxi": D("2000.00"), "Juli": D("-700.00"), "Homero": D("-1300.00")}
    assert sum(balance.values()) == 0
    deudas = simplificar_deudas(balance)
    assert {(d["deudor"], d["acreedor"], d["monto"]) for d in deudas} == {
        ("Homero", "Maxi", D("1300.00")), ("Juli", "Maxi", D("700.00"))}


def test_simplificar_deudas_minimiza_transferencias():
    balance = {"A": D("50"), "B": D("50"), "C": D("-100"), "D": D("0")}
    deudas = simplificar_deudas(balance)
    assert len(deudas) == 2 and all(d["deudor"] == "C" for d in deudas)


def test_todos_al_dia_no_genera_deudas():
    assert simplificar_deudas({"A": D("0"), "B": D("0.00")}) == []


# ---------- flujo completo por HTTP ----------

def _grupo_con_miembros(client, *otros):
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": "Maxi", "alias_pago": "maxi.mp"},
                    follow_redirects=False)
    gid = r.headers["location"].split("/")[-1]
    codigo = client.db.db["grupos"][0]["codigo_invite"]
    for alias in otros:
        client.post("/api/grupos/unirse", data={"codigo_invite": codigo, "alias": alias}, follow_redirects=False)
    return gid, codigo


def _agregar(client, gid, monto, pagador, participantes, nombre="Compra"):
    return client.post("/api/gastos", data={"grupo_id": gid, "nombre": nombre, "monto": monto,
                                            "pagado_por": pagador, "participantes": participantes},
                       follow_redirects=False)


def test_crear_gasto_con_checkboxes(client):
    gid, _ = _grupo_con_miembros(client, "Juli", "Homero")
    r = _agregar(client, gid, "3.000", "maxi", ["Maxi", "Juli", "Homero"])
    assert r.status_code == 303
    partes = client.db.db["participantes_gasto"]
    assert sorted(p["monto_individual"] for p in partes) == [1000.0, 1000.0, 1000.0]
    assert client.db.db["gastos"][0]["pagado_por"] == "Maxi"      # normalizado


def test_gasto_rechaza_no_miembros_y_montos_invalidos(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    r = _agregar(client, gid, "-50", "Maxi", ["Maxi", "Fantasma"])
    assert r.status_code == 400
    assert "Fantasma" in r.text and "mayor a 0" in r.text
    assert not client.db.db.get("gastos")
    r = _agregar(client, gid, "100", "Intruso", ["Maxi"])
    assert r.status_code == 400 and "miembro del grupo" in r.text


def test_volver_a_entrar_con_un_nombre_existente(client):
    """Antes daba 'alias en uso' y la gente terminaba creando personas duplicadas."""
    from fastapi.testclient import TestClient
    import app.main as main
    gid, codigo = _grupo_con_miembros(client, "Juli")
    celular = TestClient(main.app)
    r = celular.post("/api/grupos/unirse", data={"codigo_invite": codigo.lower(), "alias": "JULI"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/grupo/{gid}"
    assert len(client.db.db["miembros"]) == 2
    assert "Entraste como" in celular.get(f"/grupo/{gid}").text


def test_link_de_invitacion_muestra_personas_y_redirige_si_ya_entro(client):
    from fastapi.testclient import TestClient
    import app.main as main
    gid, codigo = _grupo_con_miembros(client, "Juli")
    nuevo = TestClient(main.app).get(f"/gastos?codigo={codigo}")
    assert "Tocá tu nombre" in nuevo.text and "Juli" in nuevo.text
    r = client.get(f"/gastos?codigo={codigo}", follow_redirects=False)       # el creador ya tiene la cookie
    assert r.status_code == 303 and r.headers["location"] == f"/grupo/{gid}"


def test_agregar_persona_a_mano_y_usarla_en_un_gasto(client):
    gid, _ = _grupo_con_miembros(client)
    r = client.post(f"/api/grupos/{gid}/miembros", data={"alias": "Abuela"}, follow_redirects=False)
    assert r.status_code == 303
    assert _agregar(client, gid, "900", "Maxi", ["Maxi", "Abuela"]).status_code == 303
    assert {p["miembro_alias"] for p in client.db.db["participantes_gasto"]} == {"Maxi", "Abuela"}


def test_agregar_persona_duplicada(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    r = client.post(f"/api/grupos/{gid}/miembros", data={"alias": " juli "})
    assert r.status_code == 400 and "ya está en el grupo" in r.text


def test_quitar_persona_solo_sin_gastos(client):
    gid, _ = _grupo_con_miembros(client, "Juli", "Duplicado")
    _agregar(client, gid, "100", "Maxi", ["Maxi", "Juli"])
    ids = {m["alias"]: m["id"] for m in client.db.db["miembros"]}
    assert client.post(f"/api/grupos/{gid}/miembros/{ids['Juli']}/eliminar").status_code == 409
    assert client.post(f"/api/grupos/{gid}/miembros/{ids['Duplicado']}/eliminar").status_code == 204
    assert [m["alias"] for m in client.db.db["miembros"]] == ["Maxi", "Juli"]
    assert client.post(f"/api/grupos/otro/miembros/{ids['Juli']}/eliminar").status_code == 404


def test_quien_pago_viene_preseleccionado(client):
    gid, _ = _grupo_con_miembros(client)
    client.post(f"/api/grupos/{gid}/miembros", data={"alias": "Juli"})   # agregada a mano: no cambia quién soy
    html = client.get(f"/grupo/{gid}").text
    assert '<option value="Maxi" selected>' in html and '<option value="Juli" >' in html


def test_qr_del_grupo(client):
    gid, _ = _grupo_con_miembros(client)
    assert client.get(f"/grupo/{gid}/qr.svg").headers["content-type"].startswith("image/svg+xml")


def test_codigo_invalido_muestra_error_en_la_pagina(client):
    r = client.post("/api/grupos/unirse", data={"codigo_invite": "NOEXISTE", "alias": "Juli"})
    assert r.status_code == 404 and "Código de invitación inválido" in r.text and "<nav" in r.text


def test_link_de_invitacion_precarga_codigo(client):
    from fastapi.testclient import TestClient
    import app.main as main
    gid, codigo = _grupo_con_miembros(client)
    pagina = client.get(f"/grupo/{gid}").text
    assert f"/gastos?codigo={codigo}" in pagina and "wa.me" in pagina
    assert f'value="{codigo}"' in TestClient(main.app).get(f"/gastos?codigo={codigo}").text


def test_registrar_pago_salda_la_deuda(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    _agregar(client, gid, "1000", "Maxi", ["Maxi", "Juli"])
    deudas = client.get(f"/api/deudas/{gid}").text
    assert "Marcar pagado" in deudas and "maxi.mp" in deudas      # muestra el alias de pago del acreedor

    r = client.post(f"/api/grupos/{gid}/pagos", data={"deudor": "Juli", "acreedor": "Maxi", "monto": "500.00"})
    assert r.status_code == 204 and r.headers["HX-Refresh"] == "true"
    assert "todos al día" in client.get(f"/api/deudas/{gid}").text
    # el pago aparece en movimientos pero no suma al total gastado
    pagina = client.get(f"/grupo/{gid}").text
    assert "Pago de Juli a Maxi" in pagina and "1.000,00" in pagina


def test_pago_invalido(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    assert client.post(f"/api/grupos/{gid}/pagos", data={"deudor": "Juli", "acreedor": "Juli", "monto": "5"}).status_code == 400
    assert client.post(f"/api/grupos/{gid}/pagos", data={"deudor": "X", "acreedor": "Maxi", "monto": "5"}).status_code == 400


def test_eliminar_gasto_borra_participantes(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    _agregar(client, gid, "1000", "Maxi", ["Maxi", "Juli"])
    gasto_id = client.db.db["gastos"][0]["id"]
    r = client.post(f"/api/grupos/{gid}/gastos/{gasto_id}/eliminar")
    assert r.status_code == 204
    assert not client.db.db["gastos"] and not client.db.db["participantes_gasto"]


def test_no_se_puede_eliminar_gasto_de_otro_grupo(client):
    gid, _ = _grupo_con_miembros(client, "Juli")
    _agregar(client, gid, "1000", "Maxi", ["Maxi", "Juli"])
    gasto_id = client.db.db["gastos"][0]["id"]
    assert client.post(f"/api/grupos/otro-grupo/gastos/{gasto_id}/eliminar").status_code == 404
    assert client.db.db["gastos"]


def test_grupo_inexistente(client):
    r = client.get("/grupo/no-existe")
    assert r.status_code == 404 and "no existe" in r.text


def test_los_grupos_nunca_se_mezclan(client):
    """Puede haber un Maxi en cada grupo: personas, gastos y balances son de cada grupo."""
    from fastapi.testclient import TestClient
    import app.main as main
    g1, c1 = _grupo_con_miembros(client, "Juli")
    otro = TestClient(main.app)
    r = otro.post("/api/grupos", data={"nombre": "Viaje", "creado_por": "Maxi"}, follow_redirects=False)
    g2 = r.headers["location"].split("/")[-1]
    otro.post(f"/api/grupos/{g2}/miembros", data={"alias": "Juli"})

    _agregar(client, g1, "1000", "Maxi", ["Maxi", "Juli"])
    _agregar(otro, g2, "300", "Juli", ["Maxi", "Juli"])

    d1 = client.get(f"/api/deudas/{g1}").text
    d2 = otro.get(f"/api/deudas/{g2}").text
    assert "500,00" in d1 and "150,00" not in d1
    assert "150,00" in d2 and "500,00" not in d2
    # el "Maxi" del grupo 2 no es el del grupo 1: quitarlo en uno no afecta al otro
    m2 = [m for m in client.db.db["miembros"] if m["grupo_id"] == g2]
    assert len(m2) == 2 and len([m for m in client.db.db["miembros"] if m["grupo_id"] == g1]) == 2
    # entrar al grupo 1 con el código del grupo 1 no te mete en el grupo 2
    r = TestClient(main.app).post("/api/grupos/unirse", data={"codigo_invite": c1, "alias": "Maxi"}, follow_redirects=False)
    assert r.headers["location"] == f"/grupo/{g1}"
