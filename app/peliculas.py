"""Match de películas.

Flujo:
  1. Alguien crea una sala y comparte el link o el QR.
  2. Sala de espera: cada persona marca los géneros que le gustan.
  3. Quien creó la sala toca "Empezar": se buscan películas de los géneros que eligieron todos
     (o, si no coinciden, de los más votados). Todos reciben la MISMA lista en el MISMO orden.
  4. Cada uno vota en su teléfono. La votación es instantánea: el navegador ya tiene todas las
     películas y manda cada voto en segundo plano. Hay match cuando todos votan que sí.

Las rutas son funciones normales (no async) a propósito: el cliente de Supabase es síncrono y,
dentro de una función async, cada consulta bloqueaba el servidor entero. Así FastAPI las corre
en un pool de hilos y varias personas pueden votar a la vez.
"""
from __future__ import annotations

import logging
import re
import os
import random
import secrets
import string
import threading
import time
from collections import Counter, defaultdict

import httpx
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import limites
from .database import supabase
from .qr import qr_svg
from .templating import render

router = APIRouter()
logger = logging.getLogger("profile.peliculas")

COOKIE_MAX_AGE = 60 * 60 * 24 * 7  # 7 días
TMDB_IMG = "https://image.tmdb.org/t/p/w500"
TMDB_LOGO = "https://image.tmdb.org/t/p/w92"
MIN_PERSONAS = 2
REGION = os.getenv("TMDB_REGION", "AR")       # país para saber qué hay en cada plataforma
MAX_PLATAFORMAS = 12          # las que se ven de entrada; el resto queda en "Ver más plataformas"

# Tiendas de alquiler/compra (no son suscripciones): no sirven para "¿qué tenemos para ver?"
TIENDAS = {2, 3, 10, 68, 192}   # Apple TV (tienda), Google Play, Amazon Video, Microsoft Store, YouTube
# Marcas que la gente busca primero: van arriba aunque TMDB las ordene más abajo
PRINCIPALES = ["netflix", "prime video", "disney+", "hbo max", "apple tv", "paramount+", "mercado play",
               "flow", "star+", "crunchyroll", "mubi", "universal+"]
_ALIAS = {"max": "hbo max", "hbo": "hbo max", "disney plus": "disney+", "amazon prime video": "prime video",
          "paramount plus": "paramount+", "apple tv plus": "apple tv", "apple tv+": "apple tv",
          "star plus": "star+", "universal plus": "universal+"}
_RE_VARIANTE = re.compile(r"\s+(?:standard|basic)?\s*with ads$|\s+kids$|\s+premium$", re.I)
_RE_CANAL = re.compile(r"\s+(?:amazon|apple tv|roku premium)?\s*channels?$", re.I)


def _marca(nombre: str) -> tuple[str, bool]:
    """('hbo max', es_canal). Junta 'Max', 'HBO Max', 'Netflix Standard with Ads', etc. en una sola marca."""
    n = " ".join(nombre.lower().split())
    es_canal = bool(_RE_CANAL.search(n))
    n = _RE_CANAL.sub("", n)
    n = _RE_VARIANTE.sub("", n).strip()
    return _ALIAS.get(n, n), es_canal

GENEROS = {
    28: "Acción", 12: "Aventura", 16: "Animación", 35: "Comedia", 80: "Crimen", 99: "Documental",
    18: "Drama", 10751: "Familia", 14: "Fantasía", 36: "Historia", 27: "Terror", 10402: "Música",
    9648: "Misterio", 10749: "Romance", 878: "Ciencia ficción", 53: "Suspenso", 10752: "Bélica", 37: "Western",
}

# Respaldo cuando no hay credenciales de TMDB o TMDB no responde.
PELICULAS_RESPALDO = [
    {"titulo": "Inception", "anio": "2010", "generos": ["Acción", "Ciencia ficción"], "poster": f"{TMDB_IMG}/9gk7adHYeDvHkCSEqAvQNLV5Uge.jpg"},
    {"titulo": "The Dark Knight", "anio": "2008", "generos": ["Acción", "Drama"], "poster": f"{TMDB_IMG}/qJ2tW6WMUDux911r6m7haRef0WH.jpg"},
    {"titulo": "Interstellar", "anio": "2014", "generos": ["Ciencia ficción", "Drama"], "poster": f"{TMDB_IMG}/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg"},
    {"titulo": "Parasite", "anio": "2019", "generos": ["Drama", "Suspenso"], "poster": f"{TMDB_IMG}/7IiTTgloJzvGI1TAYymCfbfl3vT.jpg"},
    {"titulo": "Spider-Man: Across the Spider-Verse", "anio": "2023", "generos": ["Animación", "Acción"], "poster": f"{TMDB_IMG}/8Vt6mWEReuy4Of61Lnj5Xj704m8.jpg"},
    {"titulo": "El secreto de sus ojos", "anio": "2009", "generos": ["Drama", "Crimen"], "poster": ""},
    {"titulo": "Relatos salvajes", "anio": "2014", "generos": ["Comedia", "Drama"], "poster": ""},
    {"titulo": "Nueve reinas", "anio": "2000", "generos": ["Crimen", "Suspenso"], "poster": ""},
    {"titulo": "Argentina, 1985", "anio": "2022", "generos": ["Drama", "Historia"], "poster": ""},
    {"titulo": "Coco", "anio": "2017", "generos": ["Animación", "Familia"], "poster": ""},
    {"titulo": "Mad Max: Fury Road", "anio": "2015", "generos": ["Acción", "Aventura"], "poster": ""},
    {"titulo": "Get Out", "anio": "2017", "generos": ["Terror", "Misterio"], "poster": ""},
    {"titulo": "La La Land", "anio": "2016", "generos": ["Romance", "Música"], "poster": ""},
    {"titulo": "The Grand Budapest Hotel", "anio": "2014", "generos": ["Comedia", "Aventura"], "poster": ""},
    {"titulo": "Whiplash", "anio": "2014", "generos": ["Drama", "Música"], "poster": ""},
    {"titulo": "Superbad", "anio": "2007", "generos": ["Comedia"], "poster": ""},
    {"titulo": "Hereditary", "anio": "2018", "generos": ["Terror", "Drama"], "poster": ""},
    {"titulo": "Toy Story", "anio": "1995", "generos": ["Animación", "Familia", "Comedia"], "poster": ""},
    {"titulo": "Gladiator", "anio": "2000", "generos": ["Acción", "Drama", "Historia"], "poster": ""},
    {"titulo": "Pride & Prejudice", "anio": "2005", "generos": ["Romance", "Drama"], "poster": ""},
]


# ============ GÉNEROS: combinar las preferencias de todos ============

def elegir_generos(preferencias: list[list[int]]) -> tuple[list[int], str]:
    """Devuelve (géneros a buscar, explicación).
    - Si hay géneros que marcaron todos los que eligieron algo: esos.
    - Si no coinciden: los 3 más votados.
    - Si nadie eligió: populares de cualquier género."""
    elegidas = [set(p) & set(GENEROS) for p in preferencias if p]
    elegidas = [p for p in elegidas if p]
    if not elegidas:
        return [], "Populares de todos los géneros"
    comunes = set.intersection(*elegidas)
    if comunes:
        ids = sorted(comunes, key=lambda g: GENEROS[g])
        return ids, "Coinciden todos: " + ", ".join(GENEROS[g] for g in ids)
    conteo = Counter(g for p in elegidas for g in p)
    ids = [g for g, _ in sorted(conteo.items(), key=lambda x: (-x[1], GENEROS[x[0]]))[:3]]
    return ids, "No hubo coincidencia total; los más elegidos: " + ", ".join(GENEROS[g] for g in ids)


# ============ TMDB ============

def credenciales_tmdb() -> tuple[dict, dict]:
    """Prefiere el token de lectura (v4, va en el header). Acepta también la API key (v3)."""
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    clave = os.getenv("TMDB_API_KEY", "").strip()
    if not token and len(clave) > 40:   # alguien pegó el token en TMDB_API_KEY
        token, clave = clave, ""
    if token:
        return {"Authorization": f"Bearer {token}", "accept": "application/json"}, {}
    if clave:
        return {"accept": "application/json"}, {"api_key": clave}
    return {}, {}


def tmdb_configurado() -> bool:
    return bool(credenciales_tmdb()[0])


_cache_plataformas: dict = {"hasta": 0.0, "datos": []}


def plataformas_disponibles() -> list[dict]:
    """Plataformas de streaming del país, ordenadas como las muestra JustWatch. Se cachean 24 h."""
    if time.time() < _cache_plataformas["hasta"]:
        return _cache_plataformas["datos"]
    headers, auth = credenciales_tmdb()
    if not headers:
        return []
    try:
        with httpx.Client(timeout=5) as client:
            r = client.get("https://api.themoviedb.org/3/watch/providers/movie",
                           params={"watch_region": REGION, "language": "es-AR", **auth}, headers=headers)
            r.raise_for_status()
            filas = r.json().get("results", [])
    except Exception as exc:
        logger.warning("No se pudo obtener la lista de plataformas: %s", type(exc).__name__)
        _cache_plataformas.update(hasta=time.time() + 300, datos=[])     # reintenta en 5 min
        return []
    datos = agrupar_plataformas(filas)
    _cache_plataformas.update(hasta=time.time() + 24 * 3600, datos=datos)
    return datos


def agrupar_plataformas(filas: list[dict]) -> list[dict]:
    """Una entrada por marca, con todos los ids de TMDB de esa marca (variantes con anuncios,
    nombres viejos y nuevos, canales dentro de Amazon o Apple). Las principales primero."""
    def prioridad(p):
        return p.get("display_priorities", {}).get(REGION, p.get("display_priority", 999))

    grupos: dict[str, dict] = {}
    canales = []
    for p in sorted(filas, key=prioridad):
        if p.get("provider_id") in TIENDAS:
            continue
        marca, es_canal = _marca(p.get("provider_name", ""))
        if es_canal:                  # "HBO Max Amazon Channel": suma a HBO Max, nunca crea una entrada propia
            canales.append((marca, p["provider_id"]))
            continue
        if marca not in grupos:
            nombre = p["provider_name"]
            if marca == "hbo max" and nombre.lower() == "max":
                nombre = "HBO Max"    # mismo servicio; en 2025 volvió a llamarse así
            grupos[marca] = {"id": p["provider_id"], "ids": [p["provider_id"]], "nombre": nombre,
                             "logo": f"{TMDB_LOGO}{p['logo_path']}" if p.get("logo_path") else "",
                             "orden": prioridad(p)}
        else:
            grupos[marca]["ids"].append(p["provider_id"])
    for marca, pid in canales:
        if marca in grupos:
            grupos[marca]["ids"].append(pid)

    def orden(item):
        marca, g = item
        return (0, PRINCIPALES.index(marca)) if marca in PRINCIPALES else (1, g["orden"])

    datos = []
    for i, (_, g) in enumerate(sorted(grupos.items(), key=orden)):
        g.pop("orden")
        g["destacada"] = i < MAX_PLATAFORMAS
        datos.append(g)
    return datos


def _discover(generos: list[int], plataformas: list[int], pagina: int) -> list[dict]:
    headers, auth = credenciales_tmdb()
    params = {"language": "es-AR", "sort_by": "popularity.desc", "vote_count.gte": 100 if plataformas else 200,
              "include_adult": "false", "page": pagina, **auth}
    if generos:
        params["with_genres"] = "|".join(str(g) for g in generos)          # | = cualquiera de los géneros
    if plataformas:
        params["with_watch_providers"] = "|".join(str(p) for p in plataformas)   # cualquiera de las plataformas
        params["watch_region"] = REGION
    with httpx.Client(timeout=6) as client:
        r = client.get("https://api.themoviedb.org/3/discover/movie", params=params, headers=headers)
        r.raise_for_status()
        return r.json().get("results", [])


def _convertir(resultados: list[dict]) -> list[dict]:
    return [{
        "titulo": p.get("title") or p.get("original_title") or "Sin título",
        "anio": (p.get("release_date") or "")[:4],
        "generos": [GENEROS[g] for g in p.get("genre_ids", []) if g in GENEROS][:3],
        "poster": f"{TMDB_IMG}{p['poster_path']}" if p.get("poster_path") else "",
    } for p in resultados if p.get("poster_path")]


def buscar_en_tmdb(generos: list[int], cantidad: int, plataformas: list[int] | None = None) -> list[dict]:
    """Busca películas en TMDB. Si con todos los filtros hay pocas, primero afloja los géneros
    (nunca las plataformas: no tiene sentido mostrar algo que no pueden ver)."""
    if not credenciales_tmdb()[0]:
        return []
    plataformas = plataformas or []
    intentos = [(generos, random.randint(1, 3)), (generos, 1)]  # nosec B311: orden de películas, no seguridad
    if generos:
        intentos.append(([], 1))
    juntadas: dict[str, dict] = {}
    try:
        for gens, pagina in intentos:
            for p in _convertir(_discover(gens, plataformas, pagina)):
                juntadas.setdefault(p["titulo"], p)
            if len(juntadas) >= cantidad:
                break
    except Exception as exc:  # TMDB caído o credencial inválida: se usa el respaldo
        logger.warning("TMDB no disponible: %s", type(exc).__name__)
        if not juntadas:
            return []
    peliculas = list(juntadas.values())
    random.shuffle(peliculas)
    return peliculas[:cantidad]


def respaldo(generos: list[int], cantidad: int) -> list[dict]:
    """Primero las de los géneros pedidos y después el resto, para llegar siempre a la cantidad."""
    nombres = {GENEROS[g] for g in generos if g in GENEROS}
    del_genero = [p for p in PELICULAS_RESPALDO if nombres & set(p["generos"])]
    resto = [p for p in PELICULAS_RESPALDO if p not in del_genero]
    random.shuffle(del_genero)
    random.shuffle(resto)
    return (del_genero + resto)[:cantidad]


# ============ SESIÓN / IDENTIDAD ============

def generar_codigo() -> str:
    # secrets en lugar de random: los códigos de invitación no deben ser predecibles
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))


def cookie_usuario(codigo: str) -> str:
    return f"pm_user_{codigo.upper()}"


def set_cookie_usuario(response, codigo: str, usuario_id: str):
    response.set_cookie(
        cookie_usuario(codigo), usuario_id,
        max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax",
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    )


def _sesion_por_codigo(codigo: str) -> dict | None:
    r = supabase.table("sesiones_match").select("*").eq("codigo_invite", codigo.strip().upper()).execute()
    return r.data[0] if r.data else None


def _miembros(sesion_id: str) -> list[dict]:
    """Filas de sesion_usuarios (incluye 'generos' si la columna existe)."""
    return supabase.table("sesion_usuarios").select("*").eq("sesion_id", sesion_id).execute().data or []


def _usuario_id(request: Request, sesion: dict, miembros: list[dict] | None = None) -> str | None:
    """ID del usuario de la cookie, solo si pertenece a esta sesión."""
    usuario_id = request.cookies.get(cookie_usuario(sesion["codigo_invite"]))
    if not usuario_id:
        return None
    if miembros is None:
        miembros = supabase.table("sesion_usuarios").select("usuario_id") \
            .eq("sesion_id", sesion["id"]).eq("usuario_id", usuario_id).execute().data or []
    return usuario_id if any(m["usuario_id"] == usuario_id for m in miembros) else None


def _nombres(ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    filas = supabase.table("usuarios_peliculas").select("*").in_("id", ids).execute().data or []
    return {f["id"]: f["nombre"] for f in filas}


def _peliculas(sesion_id: str) -> list[dict]:
    """Todas las películas de la sesión en un orden IDÉNTICO para todos.
    Se insertan juntas y comparten fecha_creacion, así que se desempata por id."""
    filas = supabase.table("peliculas_sugeridas").select("*").eq("sesion_id", sesion_id).execute().data or []
    return sorted(filas, key=lambda p: (str(p.get("fecha_creacion", "")), str(p["id"])))


_locks_salas: dict[str, threading.Lock] = defaultdict(threading.Lock)
_lock_global = threading.Lock()


def _lock_sala(codigo: str) -> threading.Lock:
    """Un candado por sala: dos clics seguidos en "Unirme" no pueden crear dos personas iguales."""
    with _lock_global:
        return _locks_salas[codigo]


def _personas_con_progreso(sesion_id: str, miembros: list[dict], peliculas: list[dict]) -> list[dict]:
    """Nombre y cantidad de votos de cada persona. Se identifica con el id de la fila de la sala
    (nunca con el usuario_id, que es el valor de la cookie)."""
    nombres = _nombres([m["usuario_id"] for m in miembros])
    votos_por_usuario: Counter = Counter()
    ids = [p["id"] for p in peliculas]
    if ids:
        for v in supabase.table("votos_pelicula").select("usuario_id").in_("pelicula_id", ids).execute().data or []:
            votos_por_usuario[v["usuario_id"]] += 1
    return [{"ref": m["id"], "nombre": nombres.get(m["usuario_id"], "?"), "votos": votos_por_usuario[m["usuario_id"]]}
            for m in miembros]


def revisar_matches(sesion_id: str) -> list[dict]:
    """Marca como match toda película a la que TODOS los miembros actuales le dieron sí.
    Se usa después de quitar a alguien (por ejemplo, un duplicado que nunca iba a votar)."""
    miembros = {m["usuario_id"] for m in _miembros(sesion_id)}
    if len(miembros) < MIN_PERSONAS:
        return []
    pendientes = [p for p in _peliculas(sesion_id) if not p.get("ya_match")]
    if not pendientes:
        return []
    likes: dict[str, set] = defaultdict(set)
    for v in supabase.table("votos_pelicula").select("*").in_("pelicula_id", [p["id"] for p in pendientes]) \
            .eq("voto", True).execute().data or []:
        likes[v["pelicula_id"]].add(v["usuario_id"])
    nuevos = []
    for p in pendientes:
        if miembros <= likes[p["id"]]:
            supabase.table("matches_pelicula").insert({"pelicula_id": p["id"], "sesion_id": sesion_id}).execute()
            supabase.table("peliculas_sugeridas").update({"ya_match": True}).eq("id", p["id"]).execute()
            nuevos.append(_publica(p))
    return nuevos


def _nombre_valido(nombre: str) -> str | None:
    nombre = nombre.strip()
    return nombre if 0 < len(nombre) <= 40 else None


def _link(request: Request, codigo: str) -> str:
    return limites.url_publica(request) + f"/peliculas?codigo={codigo}"


def _publica(p: dict) -> dict:
    return {"id": p["id"], "titulo": p["titulo"], "anio": p.get("anio") or "",
            "generos": p.get("generos") or [], "poster": p.get("poster_url") or ""}


# ============ PÁGINAS ============

@router.get("/peliculas", response_class=HTMLResponse)
def home_peliculas(request: Request, codigo: str = ""):
    codigo = codigo[:10].upper()
    if codigo:
        sesion = _sesion_por_codigo(codigo)
        if sesion and _usuario_id(request, sesion):      # ya estaba unido desde este navegador
            return RedirectResponse(url=f"/peliculas/sesion/{codigo}", status_code=303)
        if not sesion:
            return render(request, "peliculas/index.html",
                          {"error": "Esa sala no existe. Pedile el link de nuevo a quien la creó.", "codigo": codigo}, 404)
    return render(request, "peliculas/index.html", {"codigo": codigo})


@router.get("/peliculas/sesion/{codigo}", response_class=HTMLResponse)
def sesion_peliculas(request: Request, codigo: str):
    sesion = _sesion_por_codigo(codigo)
    if not sesion:
        return render(request, "peliculas/index.html", {"error": "Esa sala no existe. Revisá el código."}, 404)
    miembros = _miembros(sesion["id"])
    usuario_id = _usuario_id(request, sesion, miembros)
    if not usuario_id:
        return RedirectResponse(url=f"/peliculas?codigo={sesion['codigo_invite']}", status_code=303)

    nombres = _nombres([m["usuario_id"] for m in miembros])
    yo = nombres.get(usuario_id, "")
    peliculas = _peliculas(sesion["id"])
    mi_ref = next((m["id"] for m in miembros if m["usuario_id"] == usuario_id), "")
    ctx = {
        "sesion": sesion,
        "yo": yo,
        "mi_ref": mi_ref,
        "es_creador": yo == sesion.get("creado_por"),
        "creador": sesion.get("creado_por"),
        "personas": _personas_con_progreso(sesion["id"], miembros, peliculas),
        "link": _link(request, sesion["codigo_invite"]),
        "min_personas": MIN_PERSONAS,
    }

    if not peliculas:   # ---- sala de espera ----
        mis_generos = next((m.get("generos") or [] for m in miembros if m["usuario_id"] == usuario_id), [])
        return render(request, "peliculas/sala.html", {
            **ctx,
            "generos": sorted(GENEROS.items(), key=lambda g: g[1]),
            "mis_generos": [int(g) for g in mis_generos if str(g).isdigit()],
            "tmdb": tmdb_configurado(),
            "plataformas": plataformas_disponibles() if yo == sesion.get("creado_por") else [],
            "region": REGION,
        })

    # ---- votación ----
    votos = supabase.table("votos_pelicula").select("pelicula_id").eq("usuario_id", usuario_id).execute().data or []
    votadas = {v["pelicula_id"] for v in votos}
    pendientes = [_publica(p) for p in peliculas if not p.get("ya_match") and p["id"] not in votadas]
    matches = [_publica(p) for p in peliculas if p.get("ya_match")]
    return render(request, "peliculas/sesion.html", {
        **ctx, "pendientes": pendientes, "matches": matches, "total": len(peliculas),
    })


@router.get("/peliculas/sesion/{codigo}/qr.svg")
def qr_sesion(request: Request, codigo: str):
    if not _sesion_por_codigo(codigo):
        return Response(status_code=404)
    return qr_svg(_link(request, codigo.upper()))


@router.get("/api/peliculas/estado/{codigo}")
def estado_sesion(codigo: str):
    """Estado liviano para actualizar la pantalla sin recargar (sala de espera y matches)."""
    sesion = _sesion_por_codigo(codigo)
    if not sesion:
        return JSONResponse({"error": "no existe"}, status_code=404)
    miembros = _miembros(sesion["id"])
    peliculas = supabase.table("peliculas_sugeridas").select("*").eq("sesion_id", sesion["id"]).execute().data or []
    return {
        "personas": _personas_con_progreso(sesion["id"], miembros, peliculas),
        "empezo": bool(peliculas),
        "total": len(peliculas),
        "matches": [_publica(p) for p in peliculas if p.get("ya_match")],
    }


# ============ ACCIONES ============

@router.post("/api/peliculas/crear-sesion")
def crear_sesion_peliculas(request: Request, nombre: str = Form(...)):
    nombre = _nombre_valido(nombre)
    if not nombre:
        return render(request, "peliculas/index.html", {"error": "Poné un nombre de hasta 40 caracteres."}, 400)
    codigo = generar_codigo()

    usuario = supabase.table("usuarios_peliculas").insert({"nombre": nombre}).execute().data[0]
    sesion = supabase.table("sesiones_match").insert({"codigo_invite": codigo, "creado_por": nombre}).execute().data[0]
    supabase.table("sesion_usuarios").insert({"sesion_id": sesion["id"], "usuario_id": usuario["id"]}).execute()

    response = RedirectResponse(url=f"/peliculas/sesion/{codigo}", status_code=303)
    set_cookie_usuario(response, codigo, usuario["id"])
    return response


@router.post("/api/peliculas/unirse")
def unirse_sesion_peliculas(request: Request, codigo: str = Form(...), nombre: str = Form(...)):
    codigo = codigo.strip().upper()
    sesion = _sesion_por_codigo(codigo)
    if not sesion:
        return render(request, "peliculas/index.html",
                      {"error": "Código inválido. Pedile el código a quien creó la sala.", "codigo": codigo}, 404)
    nombre = _nombre_valido(nombre)
    if not nombre:
        return render(request, "peliculas/index.html", {"error": "Poné un nombre de hasta 40 caracteres.", "codigo": codigo}, 400)

    destino = RedirectResponse(url=f"/peliculas/sesion/{codigo}", status_code=303)
    with _lock_sala(codigo):
        miembros = _miembros(sesion["id"])
        if _usuario_id(request, sesion, miembros):          # ya estaba unido desde este navegador
            return destino

        # Un nombre ya usado NO devuelve la identidad de esa persona: cualquiera que supiera el nombre
        # (por ejemplo, el de quien creó la sala) podría votar por ella o manejar la sala.
        nombres = _nombres([m["usuario_id"] for m in miembros])
        if any(n.lower() == nombre.lower() for n in nombres.values()):
            return _nombre_ocupado(request, codigo, nombre)

        usuario = supabase.table("usuarios_peliculas").insert({"nombre": nombre}).execute().data[0]
        supabase.table("sesion_usuarios").insert({"sesion_id": sesion["id"], "usuario_id": usuario["id"]}).execute()
        if not _es_unico(sesion["id"], usuario, nombre):
            return _nombre_ocupado(request, codigo, nombre)
    set_cookie_usuario(destino, codigo, usuario["id"])
    return destino


def _nombre_ocupado(request: Request, codigo: str, nombre: str):
    return render(request, "peliculas/index.html", {
        "error": f"Ya hay alguien llamado «{nombre}» en esa sala. Si sos vos desde otro dispositivo, "
                 "entrá con otro nombre (por ejemplo, con tu inicial) y pedile a quien creó la sala que "
                 "quite el anterior.",
        "codigo": codigo,
    }, 409)


def _es_unico(sesion_id: str, usuario: dict, nombre: str) -> bool:
    """Red de seguridad si dos pedidos entraron a la vez con el mismo nombre: gana el más antiguo
    y el nuevo se retira (sin recibir la identidad del otro)."""
    miembros = _miembros(sesion_id)
    filas = supabase.table("usuarios_peliculas").select("*").in_("id", [m["usuario_id"] for m in miembros]).execute().data or []
    iguales = sorted((f for f in filas if f["nombre"].lower() == nombre.lower()),
                     key=lambda f: (str(f.get("fecha_creacion", "")), str(f["id"])))
    if len(iguales) > 1 and iguales[0]["id"] != usuario["id"]:
        supabase.table("sesion_usuarios").delete().eq("sesion_id", sesion_id).eq("usuario_id", usuario["id"]).execute()
        return False
    return True


@router.post("/api/peliculas/{codigo}/quitar/{ref}")
def quitar_persona(request: Request, codigo: str, ref: str):
    """Quien creó la sala puede quitar a alguien (por ejemplo, un duplicado que nunca va a votar).
    Se borran sus votos y se recalculan los matches con los que quedan."""
    sesion = _sesion_por_codigo(codigo)
    if not sesion:
        return JSONResponse({"error": "La sala no existe."}, status_code=404)
    miembros = _miembros(sesion["id"])
    yo_id = _usuario_id(request, sesion, miembros)
    nombres = _nombres([m["usuario_id"] for m in miembros])
    if not yo_id or nombres.get(yo_id) != sesion.get("creado_por"):
        return JSONResponse({"error": "Solo quien creó la sala puede quitar personas."}, status_code=403)
    fila = next((m for m in miembros if m["id"] == ref), None)
    if not fila:
        return JSONResponse({"error": "Esa persona ya no está en la sala."}, status_code=404)
    if fila["usuario_id"] == yo_id:
        return JSONResponse({"error": "No podés quitarte a vos."}, status_code=400)

    ids_peliculas = [p["id"] for p in _peliculas(sesion["id"])]
    if ids_peliculas:
        supabase.table("votos_pelicula").delete().eq("usuario_id", fila["usuario_id"]).in_("pelicula_id", ids_peliculas).execute()
    supabase.table("sesion_usuarios").delete().eq("id", ref).execute()
    return {"ok": True, "nuevos_matches": revisar_matches(sesion["id"])}


@router.post("/api/peliculas/{codigo}/generos")
def guardar_generos(request: Request, codigo: str, generos: list[str] = Form([])):
    sesion = _sesion_por_codigo(codigo)
    if not sesion:
        return Response(status_code=404)
    usuario_id = _usuario_id(request, sesion)
    if not usuario_id:
        return Response(status_code=403)
    ids = sorted({int(g) for g in generos if g.isdigit() and int(g) in GENEROS})
    try:
        supabase.table("sesion_usuarios").update({"generos": [str(g) for g in ids]}) \
            .eq("sesion_id", sesion["id"]).eq("usuario_id", usuario_id).execute()
    except Exception as exc:   # falta la columna en Supabase: ver docs/migracion_002_peliculas.sql
        logger.warning("No se pudieron guardar géneros (%s). ¿Corriste la migración 002?", exc)
        return JSONResponse({"ok": False, "error": "migracion"}, status_code=409)
    return {"ok": True, "generos": ids}


@router.post("/api/peliculas/buscar")
def empezar_votacion(request: Request, sesion_id: str = Form(...), cantidad: int = Form(10),
                     plataformas: list[str] = Form([])):
    sesion_resp = supabase.table("sesiones_match").select("*").eq("id", sesion_id).execute()
    if not sesion_resp.data:
        return RedirectResponse(url="/peliculas", status_code=303)
    sesion = sesion_resp.data[0]
    destino = RedirectResponse(url=f"/peliculas/sesion/{sesion['codigo_invite']}", status_code=303)

    miembros = _miembros(sesion["id"])
    usuario_id = _usuario_id(request, sesion, miembros)
    nombres = _nombres([m["usuario_id"] for m in miembros])
    # Solo quien creó la sala empieza, y hacen falta al menos 2 personas
    if not usuario_id or nombres.get(usuario_id) != sesion.get("creado_por") or len(miembros) < MIN_PERSONAS:
        return destino
    if supabase.table("peliculas_sugeridas").select("id").eq("sesion_id", sesion_id).execute().data:
        return destino

    preferencias = [[int(g) for g in (m.get("generos") or []) if str(g).isdigit()] for m in miembros]
    generos, _explicacion = elegir_generos(preferencias)
    cantidad = max(5, min(cantidad, 20))
    grupos = {p["id"]: p["ids"] for p in plataformas_disponibles()}
    elegidas = sorted({i for p in plataformas if p.isdigit() and int(p) in grupos for i in grupos[int(p)]})
    peliculas = buscar_en_tmdb(generos, cantidad, elegidas)
    if not peliculas:
        if elegidas and tmdb_configurado():
            logger.info("Sin resultados para las plataformas %s; se buscan sin filtrar plataforma.", elegidas)
            peliculas = buscar_en_tmdb(generos, cantidad)
        peliculas = peliculas or respaldo(generos, cantidad)

    supabase.table("peliculas_sugeridas").insert([{
        "sesion_id": sesion_id,
        "titulo": p["titulo"],
        "anio": p["anio"],
        "generos": p["generos"],
        "poster_url": p["poster"],
        "ya_match": False,
    } for p in peliculas]).execute()
    return destino


@router.post("/api/peliculas/votar")
def votar_pelicula(request: Request, pelicula_id: str = Form(...), voto: str = Form(...)):
    peli_resp = supabase.table("peliculas_sugeridas").select("*").eq("id", pelicula_id).execute()
    if not peli_resp.data:
        return JSONResponse({"error": "Película no encontrada"}, status_code=404)
    pelicula = peli_resp.data[0]
    sesion = supabase.table("sesiones_match").select("*").eq("id", pelicula["sesion_id"]).execute().data[0]

    # El votante sale de la cookie, no de un campo del formulario (evita votar en nombre de otro)
    miembros = supabase.table("sesion_usuarios").select("usuario_id").eq("sesion_id", sesion["id"]).execute().data or []
    usuario_id = _usuario_id(request, sesion, miembros)
    if not usuario_id:
        return JSONResponse({"error": "Tu sesión expiró. Volvé a unirte con el código."}, status_code=403)

    voto_bool = voto == "true"
    existente = supabase.table("votos_pelicula").select("id").eq("pelicula_id", pelicula_id) \
        .eq("usuario_id", usuario_id).execute().data
    if existente:
        supabase.table("votos_pelicula").update({"voto": voto_bool}).eq("id", existente[0]["id"]).execute()
    else:
        supabase.table("votos_pelicula").insert(
            {"pelicula_id": pelicula_id, "usuario_id": usuario_id, "voto": voto_bool}).execute()

    if not voto_bool or pelicula.get("ya_match"):
        return {"ok": True, "match": None}

    # ¿Match? Todos los miembros de la sala votaron que sí
    likes = {v["usuario_id"] for v in (supabase.table("votos_pelicula").select("usuario_id")
                                       .eq("pelicula_id", pelicula_id).eq("voto", True).execute().data or [])}
    todos = {m["usuario_id"] for m in miembros}
    if len(todos) >= MIN_PERSONAS and todos <= likes:
        supabase.table("matches_pelicula").insert({"pelicula_id": pelicula_id, "sesion_id": sesion["id"]}).execute()
        supabase.table("peliculas_sugeridas").update({"ya_match": True}).eq("id", pelicula_id).execute()
        return {"ok": True, "match": _publica(pelicula)}
    return {"ok": True, "match": None}
