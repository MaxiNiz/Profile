"""Fixtures: los tests usan la base SQLite local en memoria (la misma que usa la app sin Supabase)."""
import os
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# Antes de importar la app: forzar la base local en memoria y desactivar APIs externas
os.environ["IGNORAR_DOTENV"] = "1"          # nunca leer el .env real (no tocar tu Supabase)
os.environ["DB_BACKEND"] = "local"
os.environ["LOCAL_DB_PATH"] = ":memory:"
for var in ("TMDB_API_KEY", "ABUSEIPDB_API_KEY", "VIRUSTOTAL_API_KEY"):
    os.environ.pop(var, None)

from app import database  # noqa: E402


class _Tablas:
    """Acceso de solo lectura para los asserts: db["gastos"] -> lista de filas."""

    def __init__(self, base):
        self.base = base

    def __getitem__(self, tabla):
        return [fila for _, fila in self.base._filas(tabla)]

    def get(self, tabla, defecto=None):
        return self[tabla] or defecto


class _DB:
    def __init__(self, base):
        self.base = base
        self.db = _Tablas(base)


@pytest.fixture()
def fake_db():
    base = database.supabase
    base._con.execute("DELETE FROM filas")
    base._con.commit()
    return _DB(base)


@pytest.fixture()
def client(fake_db, monkeypatch):
    monkeypatch.chdir(RAIZ)
    import app.main as main
    from app import limites
    for limitador in limites.TODOS:
        limitador.reiniciar()
    main._ultimo_ok_db = -1e9
    from fastapi.testclient import TestClient
    with TestClient(main.app, raise_server_exceptions=False) as c:
        c.db = fake_db
        yield c
