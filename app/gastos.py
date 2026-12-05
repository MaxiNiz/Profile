"""Divisor de gastos: grupos, gastos, balances y registro de pagos."""
from __future__ import annotations

import re
import secrets
import string
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List
import os
from urllib.parse import quote, unquote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import limites
from .database import supabase
from .qr import qr_svg
from .templating import render

router = APIRouter()

CENTAVO = Decimal("0.01")
MONTO_MAXIMO = Decimal("100000000")
MARCA_PAGO = "[pago]"          # descripción que identifica un pago registrado (no es una compra)
MAX_TEXTO = 80
COOKIE_MAX_AGE = 60 * 60 * 24 * 90   # 90 días


def cookie_grupo(grupo_id: str) -> str:
    return f"gg_{grupo_id}"


def recordar_miembro(response, grupo_id: str, alias: str):
    """Recuerda en este navegador quién es la persona dentro del grupo (para preseleccionarla)."""
    response.set_cookie(cookie_grupo(grupo_id), quote(alias), max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax",
                        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true")


def miembro_actual(request: Request, grupo_id: str, miembros: list[str]) -> str | None:
    valor = request.cookies.get(cookie_grupo(grupo_id))
    return normalizar(unquote(valor), miembros) if valor else None


# ============ LÓGICA PURA (sin base de datos, testeable) ============

def dividir_monto(total: Decimal, partes: int) -> list[Decimal]:
    """Divide un monto en partes iguales sin perder centavos: 100 / 3 -> 33.34, 33.33, 33.33."""
    centavos = int((total * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    base, resto = divmod(centavos, partes)
    return [Decimal(base + (1 if i < resto else 0)) / 100 for i in range(partes)]


def calcular_balances(miembros: list[str], gastos: list[dict], participantes: list[dict]) -> dict[str, Decimal]:
    """Balance de cada persona: positivo = le deben, negativo = debe."""
    balance = {m: Decimal("0") for m in miembros}
    por_gasto = defaultdict(list)
    for p in participantes:
        por_gasto[p["gasto_id"]].append(p)

    for gasto in gastos:
        partes = por_gasto.get(gasto["id"])
        if not partes:
            continue
        pagador = gasto["pagado_por"]
        balance[pagador] = balance.get(pagador, Decimal("0")) + Decimal(str(gasto["monto"]))
        for p in partes:
            if p.get("monto_individual") is not None:
                alias = p["miembro_alias"]
                balance[alias] = balance.get(alias, Decimal("0")) - Decimal(str(p["monto_individual"]))
    return {k: v.quantize(CENTAVO, rounding=ROUND_HALF_UP) for k, v in balance.items()}


def simplificar_deudas(balance: dict[str, Decimal]) -> list[dict]:
    """Transferencias para saldar todo. Emparejar siempre al que más debe con el que más
    tiene que cobrar deja, en la práctica, la menor cantidad de transferencias."""
    deudores = sorted(([n, -s] for n, s in balance.items() if s < -CENTAVO / 2), key=lambda x: -x[1])
    acreedores = sorted(([n, s] for n, s in balance.items() if s > CENTAVO / 2), key=lambda x: -x[1])
    deudas = []
    i = j = 0
    while i < len(deudores) and j < len(acreedores):
        pago = min(deudores[i][1], acreedores[j][1])
        if pago >= CENTAVO:
            deudas.append({"deudor": deudores[i][0], "acreedor": acreedores[j][0], "monto": pago})
        deudores[i][1] -= pago
        acreedores[j][1] -= pago
        if deudores[i][1] < CENTAVO:
            i += 1
        if acreedores[j][1] < CENTAVO:
            j += 1
    return deudas


def parsear_monto(valor: str) -> Decimal | None:
    """Acepta '1500', '1500.50', '1.500' y '1.500,50' (formato argentino)."""
    v = (valor or "").strip().replace("$", "").replace(" ", "")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", v):   # '2.000' o '1.250.000' = separador de miles
        v = v.replace(".", "")
    try:
        monto = Decimal(v).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    if monto <= 0 or monto > MONTO_MAXIMO:
        return None
    return monto


def normalizar(nombre: str, miembros: list[str]) -> str | None:
    """Devuelve el alias exacto del miembro (sin distinguir mayúsculas) o None si no existe."""
    nombre = nombre.strip().lower()
    return next((m for m in miembros if m.lower() == nombre), None)


def generar_codigo() -> str:
    alfabeto = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alfabeto) for _ in range(8))


# ============ ACCESO A DATOS ============

def _grupo(grupo_id: str) -> dict | None:
    r = supabase.table("grupos").select("*").eq("id", grupo_id).execute()
    return r.data[0] if r.data else None


def _miembros(grupo_id: str) -> list[dict]:
    return supabase.table("miembros").select("*").eq("grupo_id", grupo_id).execute().data or []


def _gastos_y_participantes(grupo_id: str) -> tuple[list[dict], list[dict]]:
    gastos = supabase.table("gastos").select("*").eq("grupo_id", grupo_id).order("fecha", desc=True).execute().data or []
    if not gastos:
        return [], []
    # una sola consulta para todos los participantes (antes era una por gasto)
    ids = [g["id"] for g in gastos]
    participantes = supabase.table("participantes_gasto").select("*").in_("gasto_id", ids).execute().data or []
    return gastos, participantes


def _contexto_grupo(grupo: dict, request: Request, **extra) -> dict:
    miembros = _miembros(grupo["id"])
    gastos, participantes = _gastos_y_participantes(grupo["id"])
    por_gasto = defaultdict(list)
    for p in participantes:
        por_gasto[p["gasto_id"]].append(p["miembro_alias"])

    total = Decimal("0")
    gasto_por_persona = defaultdict(Decimal)
    for g in gastos:
        g["participantes"] = por_gasto.get(g["id"], [])
        g["es_pago"] = g.get("descripcion") == MARCA_PAGO
        if not g["es_pago"]:
            total += Decimal(str(g["monto"]))
            gasto_por_persona[g["pagado_por"]] += Decimal(str(g["monto"]))

    con_movimientos = {g["pagado_por"] for g in gastos} | {p["miembro_alias"] for p in participantes}
    alias_miembros = [m["alias"] for m in miembros]
    for m in miembros:
        m["con_movimientos"] = m["alias"] in con_movimientos
    link = limites.url_publica(request) + f"/gastos?codigo={grupo['codigo_invite']}"
    mensaje = (f"Sumate al grupo \"{grupo['nombre']}\" para dividir gastos. "
               f"Código: {grupo['codigo_invite']} → {link}")
    return {
        "grupo": grupo,
        "miembros": [m["alias"] for m in miembros],
        "miembros_detalle": miembros,
        "gastos": gastos,
        "total": total,
        "gasto_por_persona": sorted(gasto_por_persona.items(), key=lambda x: -x[1]),
        "link_invitacion": link,
        "whatsapp": "https://wa.me/?text=" + quote(mensaje),
        "yo": miembro_actual(request, grupo["id"], alias_miembros),
        **extra,
    }


# ============ PÁGINAS ============

@router.get("/gastos", response_class=HTMLResponse)
def pagina_gastos(request: Request, codigo: str = ""):
    codigo = codigo[:12].upper()
    ctx = {"codigo": codigo}
    if codigo:
        grupo = _grupo_por_codigo(codigo)
        if grupo:
            miembros = [m["alias"] for m in _miembros(grupo["id"])]
            if miembro_actual(request, grupo["id"], miembros):     # ya entró antes desde este navegador
                return RedirectResponse(url=f"/grupo/{grupo['id']}", status_code=303)
            ctx.update({"grupo_invitado": grupo, "miembros_invitado": miembros})
        else:   # 404: además de avisar, cuenta para el límite contra quien prueba códigos al azar
            return _error_inicio(request, "Ese código de invitación no existe. Verificá que esté bien escrito.", 404,
                                 codigo=codigo)
    return render(request, "gastos.html", ctx)


@router.get("/grupo/{grupo_id}", response_class=HTMLResponse)
def ver_grupo(request: Request, grupo_id: str):
    grupo = _grupo(grupo_id)
    if not grupo:
        return render(request, "gastos.html", {"error": "Ese grupo no existe o el link está incompleto."}, 404)
    return render(request, "grupo.html", _contexto_grupo(grupo, request))


@router.get("/grupo/{grupo_id}/qr.svg")
def qr_grupo(request: Request, grupo_id: str):
    grupo = _grupo(grupo_id)
    if not grupo:
        return Response(status_code=404)
    return qr_svg(limites.url_publica(request) + f"/gastos?codigo={grupo['codigo_invite']}")


# ============ GRUPOS Y PERSONAS ============

def _grupo_por_codigo(codigo: str) -> dict | None:
    r = supabase.table("grupos").select("*").eq("codigo_invite", codigo.strip().upper()).execute()
    return r.data[0] if r.data else None


def _error_inicio(request, mensaje, status=400, **valores):
    return render(request, "gastos.html", {"error": mensaje, **valores}, status)


def _alias_valido(alias: str) -> str | None:
    alias = " ".join(alias.split())
    return alias if 0 < len(alias) <= 40 else None


@router.post("/api/grupos")
def crear_grupo(
    request: Request,
    nombre: str = Form(...),
    descripcion: str = Form(""),
    creado_por: str = Form(...),
    alias_pago: str = Form(""),
):
    nombre, creado_por = nombre.strip(), _alias_valido(creado_por)
    if not nombre or not creado_por or len(nombre) > MAX_TEXTO:
        return _error_inicio(request, "Revisá el nombre del grupo y tu nombre (máx. 40 caracteres).")

    grupo = supabase.table("grupos").insert({
        "nombre": nombre,
        "descripcion": descripcion.strip()[:200],
        "creado_por": creado_por,
        "codigo_invite": generar_codigo(),
    }).execute().data[0]
    supabase.table("miembros").insert({
        "grupo_id": grupo["id"], "alias": creado_por, "alias_pago": alias_pago.strip()[:60] or None,
    }).execute()
    response = RedirectResponse(url=f"/grupo/{grupo['id']}", status_code=303)
    recordar_miembro(response, grupo["id"], creado_por)
    return response


@router.post("/api/grupos/unirse")
def unirse_grupo(
    request: Request,
    codigo_invite: str = Form(...),
    alias: str = Form(...),
    alias_pago: str = Form(""),
):
    codigo = codigo_invite.strip().upper()
    grupo = _grupo_por_codigo(codigo)
    if not grupo:
        return _error_inicio(request, "Código de invitación inválido. Verificá que esté bien escrito.", 404, codigo=codigo)
    alias = _alias_valido(alias)
    if not alias:
        return _error_inicio(request, "Escribí tu nombre (hasta 40 caracteres).", codigo=codigo)

    destino = RedirectResponse(url=f"/grupo/{grupo['id']}", status_code=303)
    existente = normalizar(alias, [m["alias"] for m in _miembros(grupo["id"])])
    if existente:
        # Ya está en el grupo (lo cargaron a mano o entra desde otro dispositivo): vuelve a entrar como esa persona
        recordar_miembro(destino, grupo["id"], existente)
        return destino

    supabase.table("miembros").insert({
        "grupo_id": grupo["id"], "alias": alias, "alias_pago": alias_pago.strip()[:60] or None,
    }).execute()
    recordar_miembro(destino, grupo["id"], alias)
    return destino


@router.post("/api/grupos/{grupo_id}/miembros")
def agregar_miembro(request: Request, grupo_id: str, alias: str = Form(...), alias_pago: str = Form("")):
    """Agregar a alguien a mano (por ejemplo, quien no usa la app)."""
    grupo = _grupo(grupo_id)
    if not grupo:
        return RedirectResponse(url="/gastos", status_code=303)
    alias_ok = _alias_valido(alias)
    existentes = [m["alias"] for m in _miembros(grupo_id)]
    error = None
    if not alias_ok:
        error = "Escribí un nombre de hasta 40 caracteres."
    elif normalizar(alias_ok, existentes):
        error = f"'{alias_ok}' ya está en el grupo."
    if error:
        return render(request, "grupo.html", _contexto_grupo(grupo, request, error_miembro=error), 400)
    supabase.table("miembros").insert({
        "grupo_id": grupo_id, "alias": alias_ok, "alias_pago": alias_pago.strip()[:60] or None,
    }).execute()
    return RedirectResponse(url=f"/grupo/{grupo_id}#personas", status_code=303)


@router.post("/api/grupos/{grupo_id}/miembros/{miembro_id}/eliminar")
def eliminar_miembro(grupo_id: str, miembro_id: str):
    """Quitar a alguien cargado por error. Solo si no participa en ningún gasto (si no, los balances no cierran)."""
    fila = supabase.table("miembros").select("*").eq("id", miembro_id).eq("grupo_id", grupo_id).execute().data
    if not fila:
        return HTMLResponse("Persona no encontrada", status_code=404)
    alias = fila[0]["alias"]
    gastos, participantes = _gastos_y_participantes(grupo_id)
    if any(g["pagado_por"] == alias for g in gastos) or any(p["miembro_alias"] == alias for p in participantes):
        return HTMLResponse(f"{alias} tiene gastos cargados. Eliminá esos gastos primero.", status_code=409)
    supabase.table("miembros").delete().eq("id", miembro_id).execute()
    return _refrescar()


# ============ GASTOS ============

@router.post("/api/gastos")
def crear_gasto(
    request: Request,
    grupo_id: str = Form(...),
    nombre: str = Form(...),
    monto: str = Form(...),
    pagado_por: str = Form(...),
    participantes: List[str] = Form([]),
    descripcion: str = Form(""),
):
    grupo = _grupo(grupo_id)
    if not grupo:
        return RedirectResponse(url="/gastos", status_code=303)
    miembros = [m["alias"] for m in _miembros(grupo_id)]

    # compatibilidad: también acepta "Maxi, Homero" en un solo campo
    nombres = [n for valor in participantes for n in valor.split(",") if n.strip()]
    elegidos, desconocidos = [], []
    for n in nombres:
        m = normalizar(n, miembros)
        if m and m not in elegidos:
            elegidos.append(m)
        elif not m:
            desconocidos.append(n.strip())

    pagador = normalizar(pagado_por, miembros)
    monto_dec = parsear_monto(monto)
    errores = []
    if not nombre.strip() or len(nombre) > MAX_TEXTO:
        errores.append(f"Poné qué se compró (máx. {MAX_TEXTO} caracteres).")
    if monto_dec is None:
        errores.append("El monto tiene que ser un número mayor a 0.")
    if not pagador:
        errores.append("Quien pagó tiene que ser miembro del grupo.")
    if desconocidos:
        errores.append(f"No son miembros del grupo: {', '.join(desconocidos)}.")
    if not elegidos:
        errores.append("Elegí al menos un participante.")
    if errores:
        ctx = _contexto_grupo(grupo, request, errores=errores,
                              form={"nombre": nombre, "monto": monto, "pagado_por": pagado_por,
                                    "participantes": elegidos, "descripcion": descripcion})
        return render(request, "grupo.html", ctx, 400)

    gasto = supabase.table("gastos").insert({
        "grupo_id": grupo_id,
        "nombre": nombre.strip(),
        "monto": float(monto_dec),
        "pagado_por": pagador,
        "descripcion": descripcion.strip()[:200],
    }).execute().data[0]

    supabase.table("participantes_gasto").insert([
        {"gasto_id": gasto["id"], "miembro_alias": alias, "monto_individual": float(parte), "es_pagador": alias == pagador}
        for alias, parte in zip(elegidos, dividir_monto(monto_dec, len(elegidos)))
    ]).execute()
    return RedirectResponse(url=f"/grupo/{grupo_id}#gastos", status_code=303)


def _refrescar() -> Response:
    """Le indica a HTMX que recargue la página para reflejar el cambio."""
    return Response(status_code=204, headers={"HX-Refresh": "true"})


@router.post("/api/grupos/{grupo_id}/gastos/{gasto_id}/eliminar")
def eliminar_gasto(grupo_id: str, gasto_id: str):
    gasto = supabase.table("gastos").select("id").eq("id", gasto_id).eq("grupo_id", grupo_id).execute()
    if not gasto.data:  # el gasto tiene que pertenecer al grupo de la URL
        return HTMLResponse("Gasto no encontrado", status_code=404)
    supabase.table("participantes_gasto").delete().eq("gasto_id", gasto_id).execute()
    supabase.table("gastos").delete().eq("id", gasto_id).execute()
    return _refrescar()


@router.post("/api/grupos/{grupo_id}/pagos")
def registrar_pago(grupo_id: str, deudor: str = Form(...), acreedor: str = Form(...), monto: str = Form(...)):
    """Registra que alguien saldó una deuda: se guarda como un gasto que solo 'consume' el acreedor."""
    if not _grupo(grupo_id):
        return HTMLResponse("Grupo no encontrado", status_code=404)
    miembros = [m["alias"] for m in _miembros(grupo_id)]
    d, a, m = normalizar(deudor, miembros), normalizar(acreedor, miembros), parsear_monto(monto)
    if not d or not a or d == a or m is None:
        return HTMLResponse("Datos de pago inválidos", status_code=400)

    gasto = supabase.table("gastos").insert({
        "grupo_id": grupo_id, "nombre": f"Pago de {d} a {a}", "monto": float(m),
        "pagado_por": d, "descripcion": MARCA_PAGO,
    }).execute().data[0]
    supabase.table("participantes_gasto").insert({
        "gasto_id": gasto["id"], "miembro_alias": a, "monto_individual": float(m), "es_pagador": False,
    }).execute()
    return _refrescar()


@router.get("/api/deudas/{grupo_id}", response_class=HTMLResponse)
def ver_deudas(request: Request, grupo_id: str):
    miembros = _miembros(grupo_id)
    gastos, participantes = _gastos_y_participantes(grupo_id)
    balance = calcular_balances([m["alias"] for m in miembros], gastos, participantes)
    return render(request, "partials/deudas.html", {
        "grupo_id": grupo_id,
        "hay_gastos": bool(gastos),
        "balance": sorted(balance.items(), key=lambda x: -x[1]),
        "deudas": simplificar_deudas(balance),
        "alias_pago": {m["alias"]: m.get("alias_pago") for m in miembros},
    })
