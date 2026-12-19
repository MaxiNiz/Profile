"""Fotos: Supabase Storage en producción, carpeta local en desarrollo.

El bucket de Supabase es público para lectura (las fotos se muestran en el mapa), pero solo el
servidor puede subir o borrar, con la clave secreta. Los nombres son aleatorios: no se pueden adivinar.
Cuando se modera un reporte por privacidad (caras, patentes), la foto se borra del bucket.
"""

import os
import secrets
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from vecino import config

USE_SUPABASE = bool(config.SUPABASE_URL and config.SUPABASE_KEY)


def new_key() -> str:
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    return f"{month}/{secrets.token_urlsafe(16)}.jpg"


def _safe_local_path(key: str) -> Path:
    base = Path(config.LOCAL_PHOTOS).resolve()
    path = (base / key).resolve()
    if base not in path.parents:
        raise ValueError("ruta inválida")
    return path


@lru_cache(maxsize=1)
def _client():
    from supabase import create_client

    return create_client(config.SUPABASE_URL, config.SUPABASE_KEY)


def save(key: str, data: bytes) -> None:
    if USE_SUPABASE:
        _client().storage.from_(config.BUCKET).upload(
            key, data, {"content-type": "image/jpeg", "cache-control": "31536000", "upsert": "false"})
        return
    path = _safe_local_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def load(key: str) -> bytes | None:
    try:
        if USE_SUPABASE:
            return _client().storage.from_(config.BUCKET).download(key)
        return _safe_local_path(key).read_bytes()
    except Exception:
        return None


def delete(key: str) -> None:
    if USE_SUPABASE:
        _client().storage.from_(config.BUCKET).remove([key])
        return
    try:
        _safe_local_path(key).unlink(missing_ok=True)
    except ValueError:
        pass


def public_url(key: str | None, root: str = "") -> str | None:
    if not key:
        return None
    if USE_SUPABASE:
        return f"{config.SUPABASE_URL}/storage/v1/object/public/{config.BUCKET}/{key}"
    return f"{root}/foto/{key}"  # servida por la propia app en desarrollo


def local_exists(key: str) -> bool:
    try:
        return os.path.isfile(_safe_local_path(key))
    except ValueError:
        return False
