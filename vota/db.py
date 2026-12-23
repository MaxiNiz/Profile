"""Persistencia.

- Con DATABASE_URL (producción): Postgres en Supabase. Las tablas se crean una vez con sql/schema.sql.
- Sin DATABASE_URL (desarrollo local): SQLite en DB_PATH, que se crea solo.

Solo se guardan un alias elegido por el usuario y sus puntajes: ningún dato personal.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

DATABASE_URL = (os.getenv("VOTA_DATABASE_URL") or os.getenv("DATABASE_URL") or "").strip()
DB_PATH = os.getenv("VOTA_DB_PATH") or os.getenv("DB_PATH") or "data/vota.db"
USE_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

_pool = None

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS challenges (
    code TEXT PRIMARY KEY,
    creator TEXT NOT NULL,
    question_ids TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL REFERENCES challenges(code),
    alias TEXT NOT NULL,
    correct INTEGER NOT NULL,
    points INTEGER NOT NULL,
    seconds INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS results (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    category TEXT,
    correct INTEGER NOT NULL,
    total INTEGER NOT NULL,
    points INTEGER NOT NULL DEFAULT 0,
    alias TEXT,
    code TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS answer_stats (
    question_id INTEGER NOT NULL,
    option_idx INTEGER NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (question_id, option_idx)
);
CREATE INDEX IF NOT EXISTS idx_plays_code ON plays(code);
CREATE INDEX IF NOT EXISTS idx_plays_created ON plays(created_at);
CREATE TABLE IF NOT EXISTS vota_push_subs (
    endpoint TEXT PRIMARY KEY,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vota_push_log (
    key TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
"""
PUSH_READY = True   # en Postgres pasa a False si todavía no se creó la tabla de avisos


def _now():
    now = datetime.now(timezone.utc)
    return now if USE_PG else now.isoformat()


def _sql(query: str) -> str:
    """Las consultas se escriben con ? (SQLite); en Postgres se pasan a %s."""
    return query.replace("?", "%s") if USE_PG else query


@contextmanager
def conn():
    if USE_PG:
        with _get_pool().connection() as c:  # commit/rollback automático al salir
            yield c
        return
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def _get_pool():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            DATABASE_URL,
            min_size=1,
            max_size=int(os.getenv("DB_POOL_MAX", "5")),
            # prepare_threshold=None: compatible también con el pooler en modo transacción.
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 10,
                    "keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3},
            # Sin chequeo en cada uso (costaba un viaje extra a la base por consulta). En su lugar, las conexiones
            # quietas más de 60 s se cierran solas, antes de que el pooler de Supabase las corte.
            max_idle=60, max_lifetime=900, open=True,
        )
    return _pool


def _rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def init_db() -> None:
    if USE_PG:
        # Verifica la conexión y que las tablas existan (se crean con sql/schema.sql).
        with conn() as c:
            row = c.execute("SELECT to_regclass('public.results') AS t").fetchone()
        if not row or not row["t"]:
            raise RuntimeError("Faltan las tablas en Postgres: ejecutá sql/schema.sql en Supabase.")
        global PUSH_READY
        with conn() as c:
            row = c.execute("SELECT to_regclass('public.vota_push_subs') AS t").fetchone()
        PUSH_READY = bool(row and row["t"])
        return
    if DB_PATH != ":memory:" and os.path.dirname(DB_PATH):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with conn() as c:
        c.executescript(SQLITE_SCHEMA)


def close_db() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def create_challenge(code: str, creator: str, question_ids: list[int]) -> None:
    with conn() as c:
        c.execute(
            _sql("INSERT INTO challenges (code, creator, question_ids, created_at) VALUES (?, ?, ?, ?)"),
            (code, creator, json.dumps(question_ids), _now()),
        )


def get_challenge(code: str) -> dict | None:
    with conn() as c:
        row = c.execute(_sql("SELECT * FROM challenges WHERE code = ?"), (code,)).fetchone()
    if not row:
        return None
    data = dict(row)
    if isinstance(data["question_ids"], str):  # SQLite guarda texto; Postgres devuelve la lista
        data["question_ids"] = json.loads(data["question_ids"])
    return data


_home_cache: dict = {}


def cached(key: str, ttl: float, fn):
    """Caché corta para la portada (la base puede estar lejos)."""
    import time
    hit = _home_cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _home_cache[key] = (time.monotonic(), value)
    return value


def save_play(code: str, alias: str, correct: int, points: int, seconds: int) -> None:
    _home_cache.clear()
    with conn() as c:
        c.execute(
            _sql("INSERT INTO plays (code, alias, correct, points, seconds, created_at) VALUES (?, ?, ?, ?, ?, ?)"),
            (code, alias, correct, points, seconds, _now()),
        )


def challenge_ranking(code: str, limit: int = 20) -> list[dict]:
    """Mejor partida de cada alias en un desafío."""
    with conn() as c:
        cur = c.execute(
            _sql("""
            SELECT alias, MAX(points) AS points, MAX(correct) AS correct, MIN(seconds) AS seconds
            FROM plays WHERE code = ?
            GROUP BY alias ORDER BY points DESC, seconds ASC LIMIT ?
            """),
            (code, limit),
        )
        return _rows(cur)


def weekly_ranking(limit: int = 20) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=7)
    with conn() as c:
        cur = c.execute(
            _sql("""
            SELECT alias, MAX(points) AS points, COUNT(*) AS games
            FROM plays WHERE created_at >= ?
            GROUP BY alias ORDER BY points DESC LIMIT ?
            """),
            (since if USE_PG else since.isoformat(), limit),
        )
        return _rows(cur)


def save_result(rid: str, mode: str, category: str | None, correct: int, total: int,
                points: int = 0, alias: str | None = None, code: str | None = None) -> None:
    """Resultado público para compartir. Solo puntaje y, en desafíos, el alias elegido."""
    with conn() as c:
        c.execute(
            _sql("INSERT INTO results (id, mode, category, correct, total, points, alias, code, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"),
            (rid, mode, category, correct, total, points, alias, code, _now()),
        )


def get_result(rid: str) -> dict | None:
    with conn() as c:
        row = c.execute(_sql("SELECT * FROM results WHERE id = ?"), (rid,)).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- Qué respondió la gente

def record_answer(question_id: int, option_idx: int) -> dict[int, int]:
    """Suma una respuesta anónima y devuelve el escrutinio de esa pregunta, en un solo viaje a la base."""
    upsert = """INSERT INTO answer_stats (question_id, option_idx, n) VALUES (?, ?, 1)
                ON CONFLICT (question_id, option_idx) DO UPDATE SET n = answer_stats.n + 1"""
    with conn() as c:
        if USE_PG:
            # Una sola sentencia: el SELECT ve la tabla antes del INSERT, así que se suma 1 a mano.
            cur = c.execute(
                "WITH up AS (" + _sql(upsert) + " RETURNING 1) "
                "SELECT option_idx, n FROM answer_stats WHERE question_id = %s",
                (question_id, option_idx, question_id),
            )
            stats = {int(r["option_idx"]): int(r["n"]) for r in cur.fetchall()}
            stats[option_idx] = stats.get(option_idx, 0) + 1
            return stats
        c.execute(upsert, (question_id, option_idx))
        cur = c.execute("SELECT option_idx, n FROM answer_stats WHERE question_id = ?", (question_id,))
        return {int(r["option_idx"]): int(r["n"]) for r in cur.fetchall()}


def answer_stats(question_id: int) -> dict[int, int]:
    with conn() as c:
        cur = c.execute(_sql("SELECT option_idx, n FROM answer_stats WHERE question_id = ?"), (question_id,))
        return {int(r["option_idx"]): int(r["n"]) for r in cur.fetchall()}


# ---------------------------------------------------------------- Liga semanal

def ensure_challenge(code: str, creator: str, question_ids: list[int]) -> dict:
    """Crea el desafío si no existe (la liga de cada semana se crea con el primer jugador)."""
    with conn() as c:
        c.execute(
            _sql("""INSERT INTO challenges (code, creator, question_ids, created_at) VALUES (?, ?, ?, ?)
                    ON CONFLICT (code) DO NOTHING"""),
            (code, creator, json.dumps(question_ids), _now()),
        )
    return get_challenge(code)


def has_played(code: str, alias: str) -> bool:
    with conn() as c:
        row = c.execute(_sql("SELECT 1 FROM plays WHERE code = ? AND lower(alias) = lower(?) LIMIT 1"),
                        (code, alias)).fetchone()
    return row is not None


def first_play_ranking(code: str, limit: int = 50) -> list[dict]:
    """Ranking de la liga: cuenta solo la primera partida de cada alias (no vale repetir sabiendo las respuestas)."""
    with conn() as c:
        cur = c.execute(
            _sql("""
            SELECT p.alias, p.points, p.correct, p.seconds FROM plays p
            JOIN (SELECT lower(alias) AS a, MIN(id) AS first_id FROM plays WHERE code = ? GROUP BY lower(alias)) f
              ON p.id = f.first_id
            ORDER BY p.points DESC, p.seconds ASC LIMIT ?
            """),
            (code, limit),
        )
        return _rows(cur)


def count_players(code: str) -> int:
    with conn() as c:
        row = c.execute(_sql("SELECT COUNT(DISTINCT lower(alias)) AS n FROM plays WHERE code = ?"), (code,)).fetchone()
    return int(dict(row)["n"] or 0)


def ping() -> None:
    """Consulta mínima para el monitor de disponibilidad (y mantiene activa la base)."""
    with conn() as c:
        c.execute("SELECT 1").fetchone()



# ---------------------------------------------------------------- Avisos push

def save_push(sub: dict) -> None:
    with conn() as c:
        c.execute(_sql("""INSERT INTO vota_push_subs (endpoint, p256dh, auth, created_at) VALUES (?, ?, ?, ?)
                          ON CONFLICT (endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth"""),
                  (sub["endpoint"], sub["p256dh"], sub["auth"], _now()))


def delete_push(endpoint: str) -> None:
    with conn() as c:
        c.execute(_sql("DELETE FROM vota_push_subs WHERE endpoint = ?"), (endpoint,))


def get_push(endpoint: str) -> dict | None:
    if not PUSH_READY:
        return None
    with conn() as c:
        row = c.execute(_sql("SELECT endpoint, p256dh, auth FROM vota_push_subs WHERE endpoint = ?"), (endpoint,)).fetchone()
    return dict(row) if row else None


def all_push(limit: int = 20000) -> list[dict]:
    if not PUSH_READY:
        return []
    with conn() as c:
        return _rows(c.execute(_sql("SELECT endpoint, p256dh, auth FROM vota_push_subs LIMIT ?"), (limit,)))


def push_once(key: str) -> bool:
    if not PUSH_READY:
        return False
    with conn() as c:
        cur = c.execute(_sql("INSERT INTO vota_push_log (key, created_at) VALUES (?, ?) ON CONFLICT DO NOTHING"),
                        (key, _now()))
        return cur.rowcount == 1
