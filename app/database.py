"""Elige la base de datos: Supabase si está configurado, SQLite local si no.

Variables (.env):
    SUPABASE_URL / SUPABASE_KEY  -> usa Supabase
    DB_BACKEND=local             -> fuerza SQLite aunque haya credenciales
    LOCAL_DB_PATH                -> ruta del archivo SQLite (por defecto data/local.db)
"""
import base64
import json
import logging
import os
import threading

from pathlib import Path

from dotenv import dotenv_values, load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
ENV_PATH = RAIZ / ".env"

# Variables que ya existían en Windows/la terminal ANTES de leer el .env (para diagnosticar)
_PREVIAS = {k: os.environ.get(k) for k in ("SUPABASE_URL", "SUPABASE_KEY", "DB_BACKEND")}

# El .env de la raíz del proyecto manda: pisa variables viejas que hayan quedado en el sistema.
# (En producción, Render no usa .env: toma las variables de entorno del panel.)
if ENV_PATH.exists() and os.getenv("IGNORAR_DOTENV") != "1":   # los tests lo desactivan
    load_dotenv(ENV_PATH, override=True)
logger = logging.getLogger("profile.db")

PLACEHOLDERS = ("xxxx", "tu-proyecto", "your-project", "example", "ejemplo")


def _supabase_configurado(url: str, key: str) -> bool:
    if not url or not key:
        return False
    if any(p in url.lower() for p in PLACEHOLDERS) or key.startswith("tu-"):
        logger.warning("SUPABASE_URL/KEY tienen valores de ejemplo: se usa la base local.")
        return False
    return True


def enmascarar(key: str) -> str:
    key = key.strip()
    return f"{key[:14]}…{key[-4:]}" if len(key) > 20 else "(vacía o muy corta)"


def origen_de(variable: str) -> str:
    """De dónde salió una variable: del .env del proyecto o del sistema."""
    en_env = ENV_PATH.exists() and dotenv_values(ENV_PATH).get(variable) not in (None, "")
    if en_env:
        previa = _PREVIAS.get(variable)
        if previa and previa != dotenv_values(ENV_PATH).get(variable):
            return f".env ({ENV_PATH}) — pisó una variable distinta que había en el sistema"
        return f".env ({ENV_PATH})"
    if _PREVIAS.get(variable):
        return "variable de entorno del sistema/terminal (no está en el .env)"
    return "no definida"


def tipo_de_clave(key: str) -> str:
    """'secreta', 'publica' o 'desconocida'. La app solo corre en el servidor: debe usar la secreta."""
    key = key.strip()
    if key.startswith("sb_secret_"):
        return "secreta"
    if key.startswith("sb_publishable_"):
        return "publica"
    partes = key.split(".")
    if len(partes) == 3:   # claves viejas: JWT con el rol en el payload
        try:
            payload = json.loads(base64.urlsafe_b64decode(partes[1] + "=" * (-len(partes[1]) % 4)))
            return {"service_role": "secreta", "anon": "publica"}.get(payload.get("role"), "desconocida")
        except (ValueError, json.JSONDecodeError):
            pass
    return "desconocida"


class SupabasePorHilo:
    """Un cliente de Supabase por hilo.

    FastAPI corre las rutas síncronas en varios hilos. El cliente de Supabase usa una conexión
    HTTP/2 que no se puede compartir entre hilos de forma segura: en Windows eso daba
    "[WinError 10035] No se puede completar de forma inmediata una operación de desbloqueo de socket".
    Con un cliente por hilo cada uno tiene su propia conexión y las consultas no se pisan."""

    def __init__(self, url: str, key: str):
        self._url, self._key = url, key
        self._local = threading.local()

    def _cliente(self):
        cliente = getattr(self._local, "cliente", None)
        if cliente is None:
            from supabase import create_client
            cliente = self._local.cliente = create_client(self._url, self._key)
        return cliente

    def table(self, nombre: str):
        return self._cliente().table(nombre)

    def __getattr__(self, nombre):
        return getattr(self._cliente(), nombre)


def _crear_cliente():
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    forzar_local = os.getenv("DB_BACKEND", "auto").lower() == "local"

    if not forzar_local and _supabase_configurado(url, key):
        logger.info("Base de datos: Supabase (%s), clave %s %s, tomada de: %s",
                    url.split("//")[-1].split(".")[0], tipo_de_clave(key).upper(), enmascarar(key), origen_de("SUPABASE_KEY"))
        if tipo_de_clave(key) == "publica":
            logger.warning("SUPABASE_KEY es la clave PÚBLICA (anon/publishable). Si activaste RLS, la app no va a "
                           "poder leer ni escribir: usá la clave secreta (sb_secret_... o service_role).")
        return SupabasePorHilo(url, key), "supabase"

    from .db_local import BaseLocal
    ruta = os.getenv("LOCAL_DB_PATH", "data/local.db")
    logger.info("Base de datos: SQLite local (%s)", ruta)
    return BaseLocal(ruta), "local"


supabase, BACKEND = _crear_cliente()
