"""Regresiones de los XSS y bugs corregidos en el divisor de gastos y el match de películas."""
from decimal import Decimal

PAYLOAD = '<img src=x onerror=alert(1)>'


def _crear_grupo(client, creador="Maxi"):
    r = client.post("/api/grupos", data={"nombre": "Asado", "creado_por": creador}, follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"].split("/")[-1]


def test_nombres_con_html_no_se_reflejan(client):
    gid = _crear_grupo(client, creador=PAYLOAD)
    r = client.post(f"/api/grupos/{gid}/miembros", data={"alias": PAYLOAD})     # duplicado -> mensaje de error
    assert r.status_code == 400
    assert PAYLOAD not in r.text and "&lt;img" in r.text
    assert "<nav" in r.text          # el error se muestra dentro de la página, no como fragmento suelto


def test_deudas_escapa_nombres_y_devuelve_html(client):
    gid = _crear_grupo(client, creador=PAYLOAD)
    client.post("/api/grupos/unirse", data={"codigo_invite": client.db.db["grupos"][0]["codigo_invite"], "alias": "Homero"})
    client.post("/api/gastos", data={"grupo_id": gid, "nombre": PAYLOAD, "monto": "100",
                                     "pagado_por": PAYLOAD, "participantes": f"{PAYLOAD}, Homero"})
    r = client.get(f"/api/deudas/{gid}")
    assert r.headers["content-type"].startswith("text/html")   # antes devolvía un string JSON
    assert PAYLOAD not in r.text and "&lt;img" in r.text
    r = client.get(f"/grupo/{gid}")
    assert PAYLOAD not in r.text


def test_division_no_pierde_centavos(client):
    import app.gastos as gastos
    partes = gastos.dividir_monto(Decimal("100"), 3)
    assert sum(partes) == Decimal("100")
    assert partes == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]


def test_cabeceras_de_seguridad(client):
    r = client.get("/soc")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
