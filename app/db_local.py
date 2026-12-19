"""Base de datos local en SQLite con la misma interfaz que el cliente de Supabase.

Permite usar la app sin configurar nada (ideal para desarrollo y para la demo):
    supabase.table("gastos").select("*").eq("grupo_id", x).order("fecha", desc=True).execute().data

Cada fila se guarda como JSON; los filtros se aplican en Python. Para el volumen de
una demo es más que suficiente y evita mantener dos esquemas de base de datos.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# Columnas con valor por defecto, igual que en el esquema de Supabase (docs/supabase_schema.sql)
DEFAULTS: dict[str, dict[str, Callable[[], Any]]] = {
    "*": {"id": lambda: str(uuid.uuid4())},
    "grupos": {"fecha_creacion": lambda: _ahora()},
    "miembros": {"fecha_union": lambda: _ahora()},
    "gastos": {"fecha": lambda: _ahora()},
    "usuarios_peliculas": {"fecha_creacion": lambda: _ahora()},
    "sesiones_match": {"fecha_creacion": lambda: _ahora()},
    "peliculas_sugeridas": {"fecha_creacion": lambda: _ahora(), "ya_match": lambda: False},
    "matches_pelicula": {"fecha": lambda: _ahora()},
    "visitas": {"fecha": lambda: _ahora()},
    "eventos_uso": {"fecha": lambda: _ahora()},
    "opiniones": {"fecha": lambda: _ahora()},
}


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass
class Respuesta:
    data: list[dict]
    count: int | None = None


class _Consulta:
    def __init__(self, db: "BaseLocal", tabla: str):
        self.db, self.tabla = db, tabla
        self.op, self.payload = "select", None
        self.filtros: list[Callable[[dict], bool]] = []
        self.orden: tuple[str, bool] | None = None
        self.limite: int | None = None
        self.contar = False
        self.desde = 0

    # ---- builder (mismos nombres que supabase-py) ----
    def select(self, *_columnas, count=None, **_kw):
        self.op = "select"
        self.contar = count == "exact"
        return self

    def insert(self, datos):
        self.op, self.payload = "insert", datos
        return self

    def update(self, datos: dict):
        self.op, self.payload = "update", datos
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, columna: str, valor):
        self.filtros.append(lambda r: r.get(columna) == valor)
        return self

    def in_(self, columna: str, valores):
        conjunto = set(valores)
        self.filtros.append(lambda r: r.get(columna) in conjunto)
        return self

    def gte(self, columna: str, valor):
        self.filtros.append(lambda r: r.get(columna) is not None and str(r.get(columna)) >= str(valor))
        return self

    def lt(self, columna: str, valor):
        self.filtros.append(lambda r: r.get(columna) is not None and str(r.get(columna)) < str(valor))
        return self

    def order(self, columna: str, desc: bool = False):
        self.orden = (columna, desc)
        return self

    def range(self, inicio: int, fin: int):
        self.desde, self.limite = inicio, fin - inicio + 1
        return self

    def limit(self, n: int):
        self.limite = n
        return self

    def execute(self) -> Respuesta:
        return self.db._ejecutar(self)


class BaseLocal:
    def __init__(self, ruta: str | Path):
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._con = sqlite3.connect(self.ruta, check_same_thread=False)
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute(
            "CREATE TABLE IF NOT EXISTS filas ("
            " seq INTEGER PRIMARY KEY AUTOINCREMENT,"
            " tabla TEXT NOT NULL, id TEXT NOT NULL, datos TEXT NOT NULL,"
            " UNIQUE (tabla, id))")
        self._con.commit()

    def table(self, nombre: str) -> _Consulta:
        return _Consulta(self, nombre)

    # ---- implementación ----
    def _filas(self, tabla: str) -> list[tuple[int, dict]]:
        cur = self._con.execute("SELECT seq, datos FROM filas WHERE tabla = ? ORDER BY seq", (tabla,))
        return [(seq, json.loads(d)) for seq, d in cur.fetchall()]

    def _ejecutar(self, q: _Consulta) -> Respuesta:
        with self._lock:
            if q.op == "insert":
                filas = q.payload if isinstance(q.payload, list) else [q.payload]
                nuevas = []
                for f in filas:
                    fila = {}
                    for col, fabrica in {**DEFAULTS["*"], **DEFAULTS.get(q.tabla, {})}.items():
                        fila[col] = fabrica()
                    fila.update(f)
                    self._con.execute("INSERT INTO filas (tabla, id, datos) VALUES (?, ?, ?)",
                                      (q.tabla, str(fila["id"]), json.dumps(fila, ensure_ascii=False)))
                    nuevas.append(fila)
                self._con.commit()
                return Respuesta(nuevas)

            coincidencias = [(seq, r) for seq, r in self._filas(q.tabla) if all(f(r) for f in q.filtros)]

            if q.op == "update":
                for seq, r in coincidencias:
                    r.update(q.payload)
                    self._con.execute("UPDATE filas SET datos = ? WHERE seq = ?", (json.dumps(r, ensure_ascii=False), seq))
                self._con.commit()
                return Respuesta([r for _, r in coincidencias])

            if q.op == "delete":
                self._con.executemany("DELETE FROM filas WHERE seq = ?", [(seq,) for seq, _ in coincidencias])
                self._con.commit()
                return Respuesta([r for _, r in coincidencias])

            filas = [r for _, r in coincidencias]
            total = len(filas) if q.contar else None
            if q.orden:
                col, desc = q.orden
                filas.sort(key=lambda r: (r.get(col) is None, str(r.get(col, ""))), reverse=desc)
            if q.desde:
                filas = filas[q.desde:]
            if q.limite is not None:
                filas = filas[:q.limite]
            return Respuesta(filas, total)
