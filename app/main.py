from fastapi import FastAPI, Request, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from .database import supabase
import uuid
import os
from decimal import Decimal, ROUND_HALF_UP
import httpx
import random
import string
from datetime import datetime


app = FastAPI()
templates = Jinja2Templates(directory="app/templates")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============ PÁGINAS ============

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/gastos", response_class=HTMLResponse)
async def gastos(request: Request):
    # NO mostrar todos los grupos por seguridad
    # Solo mostramos el formulario para crear o unirse
    return templates.TemplateResponse("gastos.html", {"request": request, "grupos": []})

@app.get("/grupo/{grupo_id}", response_class=HTMLResponse)
async def ver_grupo(request: Request, grupo_id: str):
    grupo_resp = supabase.table("grupos").select("*").eq("id", grupo_id).execute()
    if not grupo_resp.data:
        return HTMLResponse("<h1>Grupo no encontrado</h1>", status_code=404)
    
    grupo = grupo_resp.data[0]
    
    miembros_resp = supabase.table("miembros").select("*").eq("grupo_id", grupo_id).execute()
    miembros = miembros_resp.data or []
    miembros_aliases = [m['alias'] for m in miembros]
    
    gastos_resp = supabase.table("gastos").select("*").eq("grupo_id", grupo_id).order("fecha", desc=True).execute()
    gastos = gastos_resp.data or []
    
    # Obtener todos los participantes de todos los gastos
    participantes_gastos = []
    for gasto in gastos:
        parts_resp = supabase.table("participantes_gasto").select("*").eq("gasto_id", gasto['id']).execute()
        participantes_gastos.extend(parts_resp.data or [])
    
    return templates.TemplateResponse("grupo.html", {
        "request": request,
        "grupo": grupo,
        "miembros": miembros_aliases,
        "miembros_detalle": miembros,
        "gastos": gastos,
        "participantes_gastos": participantes_gastos  # <--- AGREGAR ESTO
    })

# ============ API DE GRUPOS ============

@app.post("/api/grupos")
async def crear_grupo(
    nombre: str = Form(...),
    descripcion: str = Form(""),
    creado_por: str = Form(...),
    alias_pago: str = Form("")
):
    codigo_invite = str(uuid.uuid4())[:8].upper()
    
    grupo_data = {
        "nombre": nombre,
        "descripcion": descripcion,
        "creado_por": creado_por,
        "codigo_invite": codigo_invite
    }
    
    response = supabase.table("grupos").insert(grupo_data).execute()
    if not response.data:
        return HTMLResponse("Error al crear grupo", status_code=400)
    
    grupo = response.data[0]
    
    miembro_data = {
        "grupo_id": grupo['id'],
        "alias": creado_por,
        "alias_pago": alias_pago if alias_pago else None
    }
    supabase.table("miembros").insert(miembro_data).execute()
    
    return RedirectResponse(url=f"/grupo/{grupo['id']}", status_code=303)

@app.post("/api/grupos/unirse")
async def unirse_grupo(
    codigo_invite: str = Form(...),
    alias: str = Form(...),
    alias_pago: str = Form("")
):
    grupo_resp = supabase.table("grupos").select("*").eq("codigo_invite", codigo_invite.upper()).execute()
    if not grupo_resp.data:
        return HTMLResponse("""
        <div class="alert alert-danger">
            <i class="bi bi-exclamation-triangle me-2"></i>
            Código de invitación inválido. Verificá que sea correcto.
        </div>
        """, status_code=404)
    
    grupo = grupo_resp.data[0]
    
    existing = supabase.table("miembros").select("*").eq("grupo_id", grupo['id']).eq("alias", alias).execute()
    if existing.data:
        return HTMLResponse(f"""
        <div class="alert alert-warning">
            <i class="bi bi-exclamation-circle me-2"></i>
            El alias <strong>'{alias}'</strong> ya está en uso en este grupo.
            <br><small>Elegí otro nombre (ej: {alias}2, {alias}_2, etc.)</small>
        </div>
        """, status_code=400)
    
    miembro_data = {
        "grupo_id": grupo['id'],
        "alias": alias,
        "alias_pago": alias_pago if alias_pago else None
    }
    supabase.table("miembros").insert(miembro_data).execute()
    
    return RedirectResponse(url=f"/grupo/{grupo['id']}", status_code=303)

# ============ API DE GASTOS ============

@app.post("/api/gastos")
async def crear_gasto(
    grupo_id: str = Form(...),
    nombre: str = Form(...),
    monto: float = Form(...),
    pagado_por: str = Form(...),
    participantes: str = Form(...),
    descripcion: str = Form("")
):
    # Obtener miembros del grupo para normalizar nombres
    miembros_resp = supabase.table("miembros").select("alias").eq("grupo_id", grupo_id).execute()
    miembros = [m['alias'] for m in (miembros_resp.data or [])]
    
    # Normalizar el pagador (case insensitive)
    pagador_normalizado = pagado_por
    for m in miembros:
        if m.lower() == pagado_por.lower():
            pagador_normalizado = m
            break
    
    # Procesar participantes - separar por coma y normalizar
    participantes_list = [p.strip() for p in participantes.split(",") if p.strip()]
    participantes_normalizados = []
    for p in participantes_list:
        p_normalizado = p
        for m in miembros:
            if m.lower() == p.lower():
                p_normalizado = m
                break
        participantes_normalizados.append(p_normalizado)
    
    print(f"📝 Creando gasto:")
    print(f"  - grupo_id: {grupo_id}")
    print(f"  - nombre: {nombre}")
    print(f"  - monto: {monto}")
    print(f"  - pagado_por original: {pagado_por} -> normalizado: {pagador_normalizado}")
    print(f"  - participantes original: {participantes_list} -> normalizado: {participantes_normalizados}")
    print(f"  - descripcion: {descripcion}")
    
    if not participantes_normalizados:
        return HTMLResponse("Error: Debes seleccionar al menos un participante", status_code=400)
    
    # 1. Crear el gasto
    gasto_data = {
        "grupo_id": grupo_id,
        "nombre": nombre,
        "monto": monto,
        "pagado_por": pagador_normalizado,
        "descripcion": descripcion
    }
    
    response = supabase.table("gastos").insert(gasto_data).execute()
    if not response.data:
        print("❌ Error al crear gasto en Supabase")
        return HTMLResponse("Error al crear gasto", status_code=400)
    
    gasto = response.data[0]
    print(f"✅ Gasto creado con ID: {gasto['id']}")
    
    # 2. Calcular monto por persona CON PRECISIÓN
    from decimal import Decimal, ROUND_HALF_UP
    monto_decimal = Decimal(str(monto))
    num_participantes = len(participantes_normalizados)
    monto_por_persona = (monto_decimal / Decimal(str(num_participantes))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    print(f"  - Monto por persona: {monto_por_persona}")
    
    # 3. Registrar participantes
    for participante in participantes_normalizados:
        part_data = {
            "gasto_id": gasto['id'],
            "miembro_alias": participante,
            "monto_individual": float(monto_por_persona),
            "es_pagador": participante.lower() == pagador_normalizado.lower()
        }
        print(f"  - Registrando participante: {part_data}")
        result = supabase.table("participantes_gasto").insert(part_data).execute()
        if not result.data:
            print(f"❌ Error al registrar participante {participante}")
    
    print(f"✅ Gasto creado exitosamente")
    return RedirectResponse(url=f"/grupo/{grupo_id}", status_code=303)

@app.get("/api/participantes/{gasto_id}")
async def get_participantes_gasto(gasto_id: str):
    response = supabase.table("participantes_gasto").select("*").eq("gasto_id", gasto_id).execute()
    return response.data or []

@app.get("/api/gastos/{grupo_id}")
async def get_gastos_partial(grupo_id: str):
    response = supabase.table("gastos").select("*").eq("grupo_id", grupo_id).order("fecha", desc=True).execute()
    gastos = response.data or []
    
    if not gastos:
        return '<p class="text-secondary text-center py-4">No hay gastos aún</p>'
    
    html = ""
    for gasto in gastos:
        html += f"""
        <div style="background: rgba(255,255,255,0.03); padding: 12px; margin: 8px 0; border-radius: 8px; border-left: 3px solid #007bff;">
            <div class="d-flex justify-content-between align-items-start">
                <div>
                    <h6 class="text-white mb-1">🛒 {gasto['nombre']}</h6>
                    <p class="text-secondary small mb-0">
                        <span class="text-primary">$ {gasto['monto']:.2f}</span>
                        <span class="text-secondary mx-1">·</span>
                        <span class="text-info">{gasto['pagado_por']}</span>
                        <span class="text-secondary">pagó</span>
                    </p>
                </div>
                <small class="text-secondary">{gasto['fecha'][:10] if gasto.get('fecha') else ''}</small>
            </div>
        </div>
        """
    return html

# ============ CÁLCULO DE DEUDAS PRECISO ============

@app.get("/api/deudas/{grupo_id}")
async def calcular_deudas(grupo_id: str):
    from decimal import Decimal, ROUND_HALF_UP
    
    print(f"🔍 Calculando deudas para grupo: {grupo_id}")
    
    # 1. Obtener gastos
    gastos_resp = supabase.table("gastos").select("*").eq("grupo_id", grupo_id).execute()
    gastos = gastos_resp.data or []
    
    if not gastos:
        return '<div style="text-align:center;padding:30px 20px;background:rgba(255,255,255,0.03);border-radius:12px;"><div style="font-size:3rem;margin-bottom:12px;">📭</div><p style="color:#6c757d;">No hay gastos para calcular</p></div>'
    
    # 2. Obtener miembros
    miembros_resp = supabase.table("miembros").select("alias").eq("grupo_id", grupo_id).execute()
    miembros = [m['alias'] for m in (miembros_resp.data or [])]
    
    # 3. Calcular balance
    balance = {m: Decimal('0.0') for m in miembros}
    
    for gasto in gastos:
        parts_resp = supabase.table("participantes_gasto").select("*").eq("gasto_id", gasto['id']).execute()
        parts = parts_resp.data or []
        
        if not parts:
            continue
        
        monto_decimal = Decimal(str(gasto['monto']))
        
        # El pagador recibe el monto TOTAL
        pagador = gasto['pagado_por']
        balance[pagador] = balance.get(pagador, Decimal('0.0')) + monto_decimal
        
        # Cada participante resta su parte
        for part in parts:
            if part['monto_individual'] is not None:
                monto_individual = Decimal(str(part['monto_individual']))
                balance[part['miembro_alias']] = balance.get(part['miembro_alias'], Decimal('0.0')) - monto_individual
    
    # Redondear balances
    balance = {k: v.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) for k, v in balance.items()}
    print(f"Balances finales: {balance}")
    
    # 4. Generar deudas
    deudores = []
    acreedores = []
    
    for persona, saldo in balance.items():
        if saldo < -Decimal('0.01'):
            deudores.append({"nombre": persona, "monto": abs(saldo)})
        elif saldo > Decimal('0.01'):
            acreedores.append({"nombre": persona, "monto": saldo})
    
    # Generar deudas
    deudas = []
    i, j = 0, 0
    while i < len(deudores) and j < len(acreedores):
        deudor = deudores[i]
        acreedor = acreedores[j]
        pago = min(deudor["monto"], acreedor["monto"])
        if pago > Decimal('0.01'):
            deudas.append({"deudor": deudor["nombre"], "acreedor": acreedor["nombre"], "monto": float(pago)})
        deudor["monto"] -= pago
        acreedor["monto"] -= pago
        if deudor["monto"] <= Decimal('0.01'):
            i += 1
        if acreedor["monto"] <= Decimal('0.01'):
            j += 1
    
    # 5. Generar HTML (CONSTRUIR PASO A PASO SIN \n)
    html_parts = []
    
    # Abrir contenedor
    html_parts.append('<div style="background:rgba(255,255,255,0.05);padding:1.2rem;border-radius:12px;font-family:system-ui,-apple-system,sans-serif;">')
    
    # Título
    html_parts.append('<h6 style="color:#e0e0e0;margin-bottom:16px;font-weight:600;font-size:1rem;font-family:inherit;">📊 Resumen de Balances</h6>')
    
    # Balances
    for persona, saldo in balance.items():
        if saldo > Decimal('0.01'):
            html_parts.append(f'<div style="background:rgba(40,167,69,0.12);padding:10px 14px;margin:6px 0;border-radius:10px;border-left:4px solid #28a745;display:flex;justify-content:space-between;align-items:center;font-family:inherit;"><div><span style="color:#e0e0e0;font-weight:500;font-family:inherit;">{persona}</span><span style="color:#28a745;font-size:0.75rem;margin-left:8px;background:rgba(40,167,69,0.2);padding:2px 10px;border-radius:50px;font-family:inherit;">✅ te deben</span></div><span style="color:#28a745;font-weight:700;font-size:1.1rem;font-family:inherit;">+$ {float(saldo):.2f}</span></div>')
        elif saldo < -Decimal('0.01'):
            html_parts.append(f'<div style="background:rgba(220,53,69,0.12);padding:10px 14px;margin:6px 0;border-radius:10px;border-left:4px solid #dc3545;display:flex;justify-content:space-between;align-items:center;font-family:inherit;"><div><span style="color:#e0e0e0;font-weight:500;font-family:inherit;">{persona}</span><span style="color:#dc3545;font-size:0.75rem;margin-left:8px;background:rgba(220,53,69,0.2);padding:2px 10px;border-radius:50px;font-family:inherit;">❌ debés</span></div><span style="color:#dc3545;font-weight:700;font-size:1.1rem;font-family:inherit;">$ {float(abs(saldo)):.2f}</span></div>')
        else:
            html_parts.append(f'<div style="background:rgba(255,255,255,0.03);padding:10px 14px;margin:4px 0;border-radius:8px;border-left:4px solid #6c757d;display:flex;justify-content:space-between;align-items:center;font-family:inherit;"><div><span style="color:#e0e0e0;font-weight:500;font-family:inherit;">{persona}</span><span style="color:#6c757d;font-size:0.75rem;margin-left:8px;background:rgba(108,117,125,0.2);padding:2px 10px;border-radius:50px;font-family:inherit;">⚪ al día</span></div><span style="color:#6c757d;font-weight:700;font-family:inherit;">$ 0.00</span></div>')
    
    # Deudas
    if deudas:
        html_parts.append('<hr style="border-color:rgba(255,255,255,0.08);margin:16px 0;">')
        html_parts.append('<h6 style="color:#e0e0e0;margin-bottom:12px;font-weight:600;font-size:1rem;font-family:inherit;">💳 Deudas pendientes</h6>')
        for d in deudas:
            html_parts.append(f'<div style="background:rgba(255,193,7,0.08);padding:12px 16px;margin:6px 0;border-radius:10px;border-left:4px solid #ffc107;display:flex;justify-content:space-between;align-items:center;font-family:inherit;"><div><span style="color:#dc3545;font-weight:600;font-family:inherit;">{d["deudor"]}</span><span style="color:#6c757d;margin:0 6px;font-family:inherit;">➜</span><span style="color:#28a745;font-weight:600;font-family:inherit;">{d["acreedor"]}</span></div><span style="color:#007bff;font-weight:700;font-size:1.1rem;font-family:inherit;">$ {d["monto"]:.2f}</span></div>')
        html_parts.append('<div style="text-align:center;margin-top:12px;padding:8px;background:rgba(255,255,255,0.03);border-radius:8px;"><small style="color:#6c757d;font-family:inherit;"><i class="bi bi-info-circle me-1"></i>Transferí el monto a la persona correspondiente</small></div>')
    else:
        if any(v != 0 for v in balance.values()):
            html_parts.append('<hr style="border-color:rgba(255,255,255,0.08);margin:16px 0;"><div style="text-align:center;padding:12px;background:rgba(40,167,69,0.08);border-radius:10px;"><span style="color:#28a745;font-weight:500;font-family:inherit;"><i class="bi bi-check-circle me-2"></i>Los saldos están compensados, no hay deudas pendientes</span></div>')
        else:
            html_parts.append('<hr style="border-color:rgba(255,255,255,0.08);margin:16px 0;"><div style="text-align:center;padding:20px;"><div style="font-size:2.5rem;">🎉</div><h6 style="color:#28a745;font-weight:600;margin-top:8px;font-family:inherit;">¡Todos están al día!</h6><p style="color:#6c757d;font-size:0.9rem;font-family:inherit;">No hay deudas pendientes</p></div>')
    
    # Cerrar contenedor
    html_parts.append('</div>')
    
    # Unir todo SIN \n
    return ''.join(html_parts)


# ============ MATCH DE PELÍCULAS ============



def generar_codigo():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

PELICULAS_EJEMPLO = [
    {"titulo": "Inception", "anio": "2010", "generos": ["Acción", "Ciencia Ficción"], "poster": "https://image.tmdb.org/t/p/w500/9gk7adHYeDvHkCSEqAvQNLV5Uge.jpg"},
    {"titulo": "The Dark Knight", "anio": "2008", "generos": ["Acción", "Drama"], "poster": "https://image.tmdb.org/t/p/w500/qJ2tW6WMUDux911r6m7haRef0WH.jpg"},
    {"titulo": "Interstellar", "anio": "2014", "generos": ["Ciencia Ficción", "Drama"], "poster": "https://image.tmdb.org/t/p/w500/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg"},
    {"titulo": "Parasite", "anio": "2019", "generos": ["Drama", "Suspenso"], "poster": "https://image.tmdb.org/t/p/w500/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg"},
    {"titulo": "Spider-Man: Across the Spider-Verse", "anio": "2023", "generos": ["Animación", "Acción"], "poster": "https://image.tmdb.org/t/p/w500/8Vt6mWEReuy4Of61Lnj5Xj704m8.jpg"},
]

@app.get("/peliculas", response_class=HTMLResponse)
async def home_peliculas(request: Request):
    return templates.TemplateResponse("peliculas/index.html", {"request": request})

@app.get("/peliculas/sesion/{codigo}", response_class=HTMLResponse)
async def sesion_peliculas(request: Request, codigo: str):
    sesion_resp = supabase.table("sesiones_match").select("*").eq("codigo_invite", codigo.upper()).execute()
    if not sesion_resp.data:
        return HTMLResponse("Sesión no encontrada", status_code=404)
    sesion = sesion_resp.data[0]
    
    usuarios_resp = supabase.table("sesion_usuarios").select("usuario_id").eq("sesion_id", sesion['id']).execute()
    usuarios_ids = [u['usuario_id'] for u in (usuarios_resp.data or [])]
    
    usuarios_detalle = []
    for uid in usuarios_ids:
        user_resp = supabase.table("usuarios_peliculas").select("*").eq("id", uid).execute()
        if user_resp.data:
            usuarios_detalle.append(user_resp.data[0])
    
    creador = sesion.get('creado_por', usuarios_detalle[0]['nombre'] if usuarios_detalle else None)
    usuario_actual = usuarios_detalle[0]['nombre'] if usuarios_detalle else None
    
    peliculas_resp = supabase.table("peliculas_sugeridas").select("*").eq("sesion_id", sesion['id']).order("fecha_creacion", desc=True).execute()
    peliculas = peliculas_resp.data or []
    matches = [p for p in peliculas if p.get('ya_match', False)]
    
    return templates.TemplateResponse("peliculas/sesion.html", {
        "request": request,
        "sesion": sesion,
        "usuarios": usuarios_detalle,
        "peliculas": peliculas,
        "creador": creador,
        "usuario_actual": usuario_actual,
        "matches": matches
    })

@app.post("/api/peliculas/crear-sesion")
async def crear_sesion_peliculas(nombre: str = Form(...)):
    codigo = generar_codigo()
    
    usuario_data = {"nombre": nombre}
    usuario_resp = supabase.table("usuarios_peliculas").insert(usuario_data).execute()
    usuario = usuario_resp.data[0]
    
    sesion_data = {"codigo_invite": codigo, "creado_por": nombre}
    sesion_resp = supabase.table("sesiones_match").insert(sesion_data).execute()
    sesion = sesion_resp.data[0]
    
    supabase.table("sesion_usuarios").insert({
        "sesion_id": sesion['id'],
        "usuario_id": usuario['id']
    }).execute()
    
    return RedirectResponse(url=f"/peliculas/sesion/{codigo}", status_code=303)

@app.post("/api/peliculas/unirse")
async def unirse_sesion_peliculas(codigo: str = Form(...), nombre: str = Form(...)):
    sesion_resp = supabase.table("sesiones_match").select("*").eq("codigo_invite", codigo.upper()).execute()
    if not sesion_resp.data:
        return HTMLResponse("Código inválido", status_code=404)
    sesion = sesion_resp.data[0]
    
    usuario_data = {"nombre": nombre}
    usuario_resp = supabase.table("usuarios_peliculas").insert(usuario_data).execute()
    usuario = usuario_resp.data[0]
    
    supabase.table("sesion_usuarios").insert({
        "sesion_id": sesion['id'],
        "usuario_id": usuario['id']
    }).execute()
    
    return RedirectResponse(url=f"/peliculas/sesion/{codigo.upper()}", status_code=303)

@app.post("/api/peliculas/buscar")
async def buscar_peliculas(sesion_id: str = Form(...)):
    existing = supabase.table("peliculas_sugeridas").select("*").eq("sesion_id", sesion_id).execute()
    if existing.data:
        sesion_resp = supabase.table("sesiones_match").select("codigo_invite").eq("id", sesion_id).execute()
        if sesion_resp.data:
            return RedirectResponse(url=f"/peliculas/sesion/{sesion_resp.data[0]['codigo_invite']}", status_code=303)
    
    for peli in PELICULAS_EJEMPLO:
        pelicula_data = {
            "sesion_id": sesion_id,
            "titulo": peli['titulo'],
            "anio": peli['anio'],
            "generos": peli['generos'],
            "poster_url": peli['poster'],
            "ya_match": False
        }
        supabase.table("peliculas_sugeridas").insert(pelicula_data).execute()
    
    sesion_resp = supabase.table("sesiones_match").select("codigo_invite").eq("id", sesion_id).execute()
    if sesion_resp.data:
        return RedirectResponse(url=f"/peliculas/sesion/{sesion_resp.data[0]['codigo_invite']}", status_code=303)
    return RedirectResponse(url="/peliculas", status_code=303)

@app.post("/api/peliculas/votar")
async def votar_pelicula(pelicula_id: str = Form(...), voto: str = Form(...), usuario_nombre: str = Form(...)):
    # Obtener película
    peli_resp = supabase.table("peliculas_sugeridas").select("*").eq("id", pelicula_id).execute()
    if not peli_resp.data:
        return HTMLResponse("Película no encontrada")
    pelicula = peli_resp.data[0]
    sesion_id = pelicula['sesion_id']
    
    # Obtener usuario
    user_resp = supabase.table("usuarios_peliculas").select("id").eq("nombre", usuario_nombre).execute()
    if not user_resp.data:
        user_data = {"nombre": usuario_nombre}
        user_resp = supabase.table("usuarios_peliculas").insert(user_data).execute()
    usuario_id = user_resp.data[0]['id']
    
    # Guardar voto
    voto_bool = True if voto == "true" else False
    existing = supabase.table("votos_pelicula").select("*").eq("pelicula_id", pelicula_id).eq("usuario_id", usuario_id).execute()
    if existing.data:
        supabase.table("votos_pelicula").update({"voto": voto_bool}).eq("id", existing.data[0]['id']).execute()
    else:
        supabase.table("votos_pelicula").insert({
            "pelicula_id": pelicula_id,
            "usuario_id": usuario_id,
            "voto": voto_bool
        }).execute()
    
    # Verificar match
    votos_resp = supabase.table("votos_pelicula").select("*").eq("pelicula_id", pelicula_id).eq("voto", True).execute()
    votos_like = len(votos_resp.data or [])
    
    usuarios_resp = supabase.table("sesion_usuarios").select("usuario_id").eq("sesion_id", sesion_id).execute()
    total_usuarios = len(usuarios_resp.data or [])
    
    print(f"🔍 {pelicula['titulo']}: {votos_like}/{total_usuarios} votos LIKE")
    
    # Si hay match, devolver HTML de match
    if votos_like >= total_usuarios and total_usuarios > 1:
        supabase.table("matches_pelicula").insert({
            "pelicula_id": pelicula_id,
            "sesion_id": sesion_id
        }).execute()
        supabase.table("peliculas_sugeridas").update({"ya_match": True}).eq("id", pelicula_id).execute()
        
        return HTMLResponse(f'''
        <div class="glass" style="border:3px solid #ff4081; padding:2rem; text-align:center;">
            <div style="font-size:4rem;">💖</div>
            <h2 class="text-white">¡ES UN MATCH!</h2>
            <div class="row align-items-center mt-3">
                <div class="col-4">
                    <img src="{pelicula.get('poster_url', '')}" style="width:100%;border-radius:12px;">
                </div>
                <div class="col-8">
                    <h3 class="text-white">{pelicula['titulo']}</h3>
                    <p class="text-secondary">{pelicula.get('anio', '')}</p>
                    <span class="badge bg-success" style="font-size:1rem;">✅ Match!</span>
                </div>
            </div>
            <a href="/peliculas/sesion/{pelicula['sesion_id']}" class="btn btn-futuristic mt-3">Ver más</a>
        </div>
        ''')
    
    # Siguiente película
    todas = supabase.table("peliculas_sugeridas").select("*").eq("sesion_id", sesion_id).order("fecha_creacion", desc=True).execute()
    todas = todas.data or []
    
    siguiente = None
    for p in todas:
        if p.get('ya_match', False):
            continue
        voto_existente = supabase.table("votos_pelicula").select("*").eq("pelicula_id", p['id']).eq("usuario_id", usuario_id).execute()
        if not voto_existente.data:
            siguiente = p
            break
    
    if siguiente:
        poster_html = f'<img src="{siguiente.get("poster_url", "")}" style="width:100%;height:400px;object-fit:cover;border-radius:16px;">' if siguiente.get('poster_url') else '<div style="font-size:4rem;color:#6c757d;"><i class="bi bi-film"></i></div>'
        return HTMLResponse(f'''
        <div class="glass" style="padding:1.5rem;text-align:center;">
            <div style="width:100%;height:400px;overflow:hidden;border-radius:16px;">{poster_html}</div>
            <h4 style="color:#e0e0e0;margin-top:1rem;">{siguiente["titulo"]}</h4>
            <p style="color:#6c757d;">{siguiente.get("anio", "")}</p>
            <p style="color:#a0a0a0;">{", ".join(siguiente.get("generos", []))}</p>
            <div style="display:flex;gap:2rem;justify-content:center;margin-top:1rem;">
                <button style="width:70px;height:70px;border-radius:50%;font-size:2rem;background:rgba(220,53,69,0.15);color:#dc3545;border:2px solid rgba(220,53,69,0.3);" 
                        hx-post="/api/peliculas/votar" 
                        hx-vals='{{"pelicula_id": "{siguiente["id"]}", "voto": "false", "usuario_nombre": "{usuario_nombre}"}}'
                        hx-target="#pelicula-container"
                        hx-swap="outerHTML">
                    <i class="bi bi-x-lg"></i>
                </button>
                <button style="width:70px;height:70px;border-radius:50%;font-size:2rem;background:rgba(40,167,69,0.15);color:#28a745;border:2px solid rgba(40,167,69,0.3);"
                        hx-post="/api/peliculas/votar"
                        hx-vals='{{"pelicula_id": "{siguiente["id"]}", "voto": "true", "usuario_nombre": "{usuario_nombre}"}}'
                        hx-target="#pelicula-container"
                        hx-swap="outerHTML">
                    <i class="bi bi-heart-fill"></i>
                </button>
            </div>
            <div class="mt-2">
                <small class="text-secondary">{len([p for p in todas if not p.get("ya_match", False)])} disponibles</small>
            </div>
        </div>
        ''')
    else:
        return HTMLResponse('''
        <div class="glass text-center py-5">
            <div style="font-size:3rem;">🎉</div>
            <h5 class="text-white">¡Ya votaste todas!</h5>
        </div>
        ''')