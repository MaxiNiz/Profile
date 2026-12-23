"""Persistencia de Che Vecino: Postgres (VECINO_DATABASE_URL) o SQLite local.

No se guardan nombres, teléfonos, mails ni IPs. Cada dispositivo se identifica con un HMAC
de una cookie aleatoria (ver security.device_key), solo para evitar votos repetidos.
"""

import math
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from vecino import cache, config

USE_PG = config.DATABASE_URL.startswith(("postgres://", "postgresql://"))
_pool = None

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    description TEXT,
    address TEXT,
    photo_key TEXT,
    status TEXT NOT NULL DEFAULT 'abierto',
    hidden INTEGER NOT NULL DEFAULT 0,
    hidden_reason TEXT,
    me_too INTEGER NOT NULL DEFAULT 0,
    resolve_votes INTEGER NOT NULL DEFAULT 0,
    flags INTEGER NOT NULL DEFAULT 0,
    reporter_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_reports_geo ON reports(lat, lon);
CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status, hidden);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    username_lc TEXT NOT NULL UNIQUE,
    pass_hash TEXT NOT NULL,
    zone_lat REAL,
    zone_lon REAL,
    zone_radius INTEGER,
    last_seen TEXT,
    banned INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    body TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0,
    flags INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_report ON comments(report_id, created_at);
CREATE TABLE IF NOT EXISTS comment_flags (
    comment_id INTEGER NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    PRIMARY KEY (comment_id, user_id)
);
CREATE TABLE IF NOT EXISTS votes (
    report_id TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    voter_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (report_id, voter_key, kind)
);
CREATE TABLE IF NOT EXISTS push_subs (
    endpoint TEXT PRIMARY KEY,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    device_key TEXT,
    last_zone_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_push_user ON push_subs(user_id);
CREATE INDEX IF NOT EXISTS idx_push_device ON push_subs(device_key);
CREATE TABLE IF NOT EXISTS push_log (
    key TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
"""

VOTE_COLUMNS = {"metoo": "me_too", "resolved": "resolve_votes", "flag": "flags"}
DATE_FIELDS = ("created_at", "updated_at", "resolved_at", "last_seen", "last_zone_at")
PUSH_READY = True   # en Postgres pasa a False si todavía no se creó la tabla de avisos

# Columnas que se sumaron después de la primera versión (se agregan solas en SQLite).
REPORT_NEW_COLUMNS = {"user_id": "TEXT", "official_ref": "TEXT", "comments": "INTEGER NOT NULL DEFAULT 0",
                      "source_name": "TEXT", "source_url": "TEXT", "photo_by": "TEXT",
                      "barrio": "TEXT", "localidad": "TEXT"}


# ---------------------------------------------------------------- Conexión

def _now():
    return datetime.now(timezone.utc)


def _ts(dt: datetime):
    """Fecha para guardar: datetime en Postgres, texto ISO en SQLite (ordena igual)."""
    return dt if USE_PG else dt.isoformat()


def _sql(query: str) -> str:
    return query.replace("?", "%s") if USE_PG else query


@contextmanager
def conn():
    if USE_PG:
        with _get_pool().connection() as c:
            yield c
        return
    c = sqlite3.connect(config.DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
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
            config.DATABASE_URL, min_size=1, max_size=int(os.getenv("VECINO_DB_POOL_MAX", "4")),
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "connect_timeout": 10,
                    "keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3},
            # Sin chequeo en cada uso (costaba un viaje extra por consulta): las conexiones quietas más de 60 s
            # se cierran solas, antes de que el pooler de Supabase las corte.
            max_idle=60, max_lifetime=900, open=True,
        )
    return _pool


def init_db() -> None:
    if USE_PG:
        with conn() as c:
            row = c.execute("SELECT to_regclass('public.vecino_reports') AS t").fetchone()
        if not row or not row["t"]:
            raise RuntimeError("Faltan las tablas de Che Vecino: ejecutá docs/vecino_schema.sql en Supabase.")
        with conn() as c:
            row = c.execute("SELECT to_regclass('public.vecino_users') AS t").fetchone()
        if not row or not row["t"]:
            raise RuntimeError("Faltan las tablas nuevas de Che Vecino (usuarios y comentarios): "
                               "ejecutá otra vez docs/vecino_schema.sql en Supabase.")
        global PUSH_READY
        with conn() as c:
            row = c.execute("SELECT to_regclass('public.vecino_push_subs') AS t").fetchone()
        PUSH_READY = bool(row and row["t"])
        if not PUSH_READY:
            import logging
            logging.getLogger("vecino").warning("Avisos push apagados: falta la tabla vecino_push_subs "
                                                "(ejecutá otra vez docs/vecino_schema.sql).")
        return
    if config.DB_PATH != ":memory:" and os.path.dirname(config.DB_PATH):
        os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    with conn() as c:
        c.executescript(SQLITE_SCHEMA)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(reports)").fetchall()}
        for col, kind in REPORT_NEW_COLUMNS.items():
            if col not in cols:
                c.execute(f"ALTER TABLE reports ADD COLUMN {col} {kind}")


def close_db() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


# En Postgres las tablas llevan prefijo (vecino_) para convivir con otras apps en el mismo proyecto.
def _t(name: str) -> str:
    return f"vecino_{name}" if USE_PG else name


def _row(r) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for f in DATE_FIELDS:
        v = d.get(f)
        if isinstance(v, str):
            d[f] = datetime.fromisoformat(v)
    for b in ("hidden", "banned"):
        if b in d:
            d[b] = bool(d[b])
    return d


def _rows(cur) -> list[dict]:
    return [_row(r) for r in cur.fetchall()]


def ping() -> None:
    with conn() as c:
        c.execute("SELECT 1").fetchone()


# ---------------------------------------------------------------- Reportes

def _changed() -> None:
    cache.clear("home:")


def create_report(rid: str, category: str, lat: float, lon: float, description: str | None,
                  address: str | None, photo_key: str | None, reporter_key: str, user_id: str | None = None) -> dict:
    now = _ts(_now())
    with conn() as c:
        c.execute(
            _sql(f"""INSERT INTO {_t('reports')} (id, category, lat, lon, description, address, photo_key,
                     status, hidden, me_too, resolve_votes, flags, reporter_key, user_id, comments,
                     created_at, updated_at)
                     VALUES (?, ?, ?, ?, ?, ?, ?, 'abierto', ?, 1, 0, 0, ?, ?, 0, ?, ?)"""),
            (rid, category, lat, lon, description, address, photo_key, False if USE_PG else 0,
             reporter_key, user_id, now, now),
        )
        # Quien reporta cuenta como el primer "a mí también".
        c.execute(
            _sql(f"INSERT INTO {_t('votes')} (report_id, voter_key, kind, created_at) VALUES (?, ?, 'metoo', ?)"),
            (rid, reporter_key, now),
        )
    return get_report(rid)


REPORT_COLS = "r.*, u.username AS author, pu.username AS photo_author"


def _report_from() -> str:
    return (f"{_t('reports')} r LEFT JOIN {_t('users')} u ON u.id = r.user_id "
            f"LEFT JOIN {_t('users')} pu ON pu.id = r.photo_by")


def get_report(rid: str) -> dict | None:
    with conn() as c:
        return _row(c.execute(_sql(f"SELECT {REPORT_COLS} FROM {_report_from()} WHERE r.id = ?"), (rid,)).fetchone())


def _visible_clause(a: str = "") -> tuple[str, tuple]:
    """Condición de "visible" (a = alias de la tabla, ej. "r.")."""
    now = _now()
    flood_cut = _ts(now - timedelta(hours=config.FLOOD_HOURS))
    resolved_cut = _ts(now - timedelta(days=config.RESOLVED_VISIBLE_DAYS))
    clause = f"""NOT {a}hidden AND (
        ({a}status = 'abierto' AND ({a}category <> 'anegada' OR {a}updated_at >= ?))
        OR ({a}status = 'resuelto' AND {a}resolved_at >= ?))"""
    return clause, (flood_cut, resolved_cut)


def reports_in_bbox(south: float, west: float, north: float, east: float, limit: int = 400) -> list[dict]:
    clause, params = _visible_clause()
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT id, category, lat, lon, status, me_too, created_at, resolved_at, photo_key
                     FROM {_t('reports')}
                     WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND {clause}
                     ORDER BY me_too DESC, created_at DESC LIMIT ?"""),
            (south, north, west, east, *params, limit),
        )
        return _rows(cur)


def top_reports(limit: int = 10, category: str | None = None, offset: int = 0) -> list[dict]:
    """Los más reclamados que siguen sin resolver (para la portada y para medios)."""
    clause, params = _visible_clause("r.")
    extra, extra_params = ("AND r.category = ?", (category,)) if category else ("", ())
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT {REPORT_COLS} FROM {_report_from()} WHERE {clause} AND r.status = 'abierto' {extra}
                     ORDER BY r.me_too DESC, r.created_at ASC LIMIT ? OFFSET ?"""),
            (*params, *extra_params, limit, offset),
        )
        return _rows(cur)


def recent_reports(limit: int = 10, offset: int = 0) -> list[dict]:
    clause, params = _visible_clause("r.")
    with conn() as c:
        cur = c.execute(
            _sql(f"SELECT {REPORT_COLS} FROM {_report_from()} WHERE {clause} ORDER BY r.created_at DESC LIMIT ? OFFSET ?"),
            (*params, limit, offset),
        )
        return _rows(cur)


def _box(lat: float, lon: float, meters: float) -> tuple[float, float, float, float]:
    dlat = meters / 111_320
    dlon = meters / (111_320 * max(0.2, math.cos(math.radians(lat))))
    return lat - dlat, lat + dlat, lon - dlon, lon + dlon


def zone_reports(lat: float, lon: float, meters: int, limit: int = 10, offset: int = 0,
                 since: datetime | None = None) -> list[dict]:
    """Reportes visibles dentro de un radio, los más nuevos primero."""
    clause, params = _visible_clause("r.")
    s, n, w, e = _box(lat, lon, meters)
    extra, extra_params = ("AND r.created_at > ?", (_ts(since),)) if since else ("", ())
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT {REPORT_COLS} FROM {_report_from()}
                     WHERE {clause} AND r.lat BETWEEN ? AND ? AND r.lon BETWEEN ? AND ? {extra}
                     ORDER BY r.created_at DESC LIMIT ?"""),
            (*params, s, n, w, e, *extra_params, 400),
        )
        found = [r for r in _rows(cur) if distance_m(lat, lon, r["lat"], r["lon"]) <= meters]
    return found[offset:offset + limit]


def flood_history(limit: int = 300) -> list[dict]:
    """Puntos que alguna vez se reportaron como anegados (aunque ya no se vean): sirven para avisar si llueve."""
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT id, lat, lon, address, me_too, created_at FROM {_t('reports')}
                     WHERE category = 'anegada' AND NOT hidden ORDER BY me_too DESC LIMIT ?"""),
            (limit,),
        )
        return _rows(cur)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearby_open(category: str, lat: float, lon: float, meters: float = config.DUPLICATE_METERS) -> list[dict]:
    """Reportes abiertos del mismo tipo a pocos metros: probables duplicados."""
    dlat = meters / 111_320
    dlon = meters / (111_320 * max(0.2, math.cos(math.radians(lat))))
    clause, params = _visible_clause()
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT * FROM {_t('reports')}
                     WHERE category = ? AND status = 'abierto' AND {clause}
                     AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?"""),
            (category, *params, lat - dlat, lat + dlat, lon - dlon, lon + dlon),
        )
        found = [r for r in _rows(cur) if distance_m(lat, lon, r["lat"], r["lon"]) <= meters]
    return sorted(found, key=lambda r: distance_m(lat, lon, r["lat"], r["lon"]))[:3]


# ---------------------------------------------------------------- Votos

def voter_kinds(rid: str, voter_key: str | None) -> set[str]:
    if not voter_key:
        return set()
    with conn() as c:
        cur = c.execute(_sql(f"SELECT kind FROM {_t('votes')} WHERE report_id = ? AND voter_key = ?"),
                        (rid, voter_key))
        return {r["kind"] for r in cur.fetchall()}


def add_vote(rid: str, voter_key: str, kind: str) -> tuple[bool, dict | None]:
    """Suma un voto si ese dispositivo no votó antes. Devuelve (se sumó, reporte actualizado)."""
    col = VOTE_COLUMNS[kind]
    now = _ts(_now())
    with conn() as c:
        cur = c.execute(
            _sql(f"""INSERT INTO {_t('votes')} (report_id, voter_key, kind, created_at) VALUES (?, ?, ?, ?)
                     ON CONFLICT DO NOTHING"""),
            (rid, voter_key, kind, now),
        )
        added = cur.rowcount == 1
        if added:
            c.execute(_sql(f"UPDATE {_t('reports')} SET {col} = {col} + 1, updated_at = ? WHERE id = ?"),
                      (now, rid))
            if kind == "resolved":
                c.execute(
                    _sql(f"""UPDATE {_t('reports')} SET status = 'resuelto', resolved_at = ?
                             WHERE id = ? AND status = 'abierto' AND resolve_votes >= ?"""),
                    (now, rid, config.RESOLVE_THRESHOLD),
                )
            if kind == "flag":
                c.execute(
                    _sql(f"""UPDATE {_t('reports')} SET hidden = ?, hidden_reason = 'denuncias'
                             WHERE id = ? AND flags >= ? AND hidden_reason IS NULL"""),
                    (True if USE_PG else 1, rid, config.FLAG_THRESHOLD),
                )
    if added:
        _changed()
    return added, get_report(rid)


# ---------------------------------------------------------------- Moderación

def admin_list(only: str = "pendientes", limit: int = 100) -> list[dict]:
    where = {
        "pendientes": "(flags > 0 OR hidden)",
        "ocultos": "hidden",
        "recientes": "1=1",
    }.get(only, "1=1")
    with conn() as c:
        cur = c.execute(
            _sql(f"SELECT * FROM {_t('reports')} WHERE {where} ORDER BY updated_at DESC LIMIT ?"), (limit,))
        return _rows(cur)


def admin_set(rid: str, **fields) -> dict | None:
    allowed = {"hidden", "hidden_reason", "status", "resolved_at", "photo_key", "flags", "official_ref"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if "hidden" in fields and not USE_PG:
        fields["hidden"] = int(fields["hidden"])
    if "resolved_at" in fields and fields["resolved_at"] is not None:
        fields["resolved_at"] = _ts(fields["resolved_at"])
    if not fields:
        return get_report(rid)
    sets = ", ".join(f"{k} = ?" for k in fields)
    with conn() as c:
        c.execute(_sql(f"UPDATE {_t('reports')} SET {sets}, updated_at = ? WHERE id = ?"),
                  (*fields.values(), _ts(_now()), rid))
    return get_report(rid)


def stats() -> dict:
    with conn() as c:
        row = c.execute(_sql(f"""SELECT COUNT(*) AS total,
                 SUM(CASE WHEN status = 'resuelto' THEN 1 ELSE 0 END) AS resueltos,
                 COALESCE(SUM(me_too), 0) AS vecinos
                 FROM {_t('reports')} WHERE NOT hidden""")).fetchone()
    d = dict(row)
    return {k: int(d[k] or 0) for k in ("total", "resueltos", "vecinos")}



# ---------------------------------------------------------------- Usuarios

def create_user(uid: str, username: str, pass_hash: str) -> dict | None:
    """Crea la cuenta. Devuelve None si el apodo ya existe."""
    now = _ts(_now())
    with conn() as c:
        cur = c.execute(
            _sql(f"""INSERT INTO {_t('users')} (id, username, username_lc, pass_hash, banned, created_at, last_seen)
                     VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING"""),
            (uid, username, username.lower(), pass_hash, False if USE_PG else 0, now, now),
        )
        if cur.rowcount != 1:
            return None
    return get_user(uid)


def get_user(uid: str) -> dict | None:
    with conn() as c:
        return _row(c.execute(_sql(f"SELECT * FROM {_t('users')} WHERE id = ?"), (uid,)).fetchone())


def get_user_by_name(username: str) -> dict | None:
    with conn() as c:
        return _row(c.execute(_sql(f"SELECT * FROM {_t('users')} WHERE username_lc = ?"),
                              (username.lower(),)).fetchone())


def set_zone(uid: str, lat: float | None, lon: float | None, radius: int | None) -> None:
    with conn() as c:
        cache.clear(f"u:{uid}")
        c.execute(_sql(f"UPDATE {_t('users')} SET zone_lat = ?, zone_lon = ?, zone_radius = ? WHERE id = ?"),
                  (lat, lon, radius, uid))


def touch_user(uid: str) -> None:
    with conn() as c:
        cache.clear(f"u:{uid}")
        c.execute(_sql(f"UPDATE {_t('users')} SET last_seen = ? WHERE id = ?"), (_ts(_now()), uid))


def set_password(uid: str, pass_hash: str) -> None:
    with conn() as c:
        cache.clear(f"u:{uid}")
        c.execute(_sql(f"UPDATE {_t('users')} SET pass_hash = ? WHERE id = ?"), (pass_hash, uid))


def set_banned(uid: str, banned: bool) -> None:
    with conn() as c:
        cache.clear(f"u:{uid}")
        c.execute(_sql(f"UPDATE {_t('users')} SET banned = ? WHERE id = ?"), (banned if USE_PG else int(banned), uid))


def delete_user(uid: str) -> None:
    """Borra la cuenta y sus comentarios. Sus reportes quedan, pero sin autor."""
    with conn() as c:
        cache.clear(f"u:{uid}")
        c.execute(_sql(f"UPDATE {_t('reports')} SET user_id = NULL WHERE user_id = ?"), (uid,))
        c.execute(_sql(f"DELETE FROM {_t('users')} WHERE id = ?"), (uid,))


def user_reports(uid: str, limit: int = 50) -> list[dict]:
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT {REPORT_COLS} FROM {_report_from()} WHERE r.user_id = ? AND NOT r.hidden
                     ORDER BY r.created_at DESC LIMIT ?"""), (uid, limit))
        return _rows(cur)


# ---------------------------------------------------------------- Comentarios

def add_comment(report_id: str, user_id: str, body: str) -> dict:
    now = _ts(_now())
    with conn() as c:
        if USE_PG:
            row = c.execute(
                f"""INSERT INTO {_t('comments')} (report_id, user_id, body, hidden, flags, created_at)
                    VALUES (%s, %s, %s, false, 0, %s) RETURNING id""", (report_id, user_id, body, now)).fetchone()
            cid = row["id"]
        else:
            cur = c.execute(
                """INSERT INTO comments (report_id, user_id, body, hidden, flags, created_at)
                   VALUES (?, ?, ?, 0, 0, ?)""", (report_id, user_id, body, now))
            cid = cur.lastrowid
        c.execute(_sql(f"UPDATE {_t('reports')} SET comments = comments + 1, updated_at = ? WHERE id = ?"),
                  (now, report_id))
    return get_comment(cid)


def get_comment(cid: int) -> dict | None:
    with conn() as c:
        return _row(c.execute(
            _sql(f"""SELECT cm.*, u.username FROM {_t('comments')} cm JOIN {_t('users')} u ON u.id = cm.user_id
                     WHERE cm.id = ?"""), (cid,)).fetchone())


def list_comments(report_id: str, limit: int = 200) -> list[dict]:
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT cm.*, u.username FROM {_t('comments')} cm JOIN {_t('users')} u ON u.id = cm.user_id
                     WHERE cm.report_id = ? AND NOT cm.hidden ORDER BY cm.created_at ASC LIMIT ?"""),
            (report_id, limit))
        return _rows(cur)


def flag_comment(cid: int, user_id: str) -> dict | None:
    """Denuncia de un comentario (una por usuario). Con varias denuncias se oculta hasta revisarlo."""
    with conn() as c:
        cur = c.execute(
            _sql(f"INSERT INTO {_t('comment_flags')} (comment_id, user_id) VALUES (?, ?) ON CONFLICT DO NOTHING"),
            (cid, user_id))
        if cur.rowcount == 1:
            c.execute(_sql(f"UPDATE {_t('comments')} SET flags = flags + 1 WHERE id = ?"), (cid,))
            c.execute(_sql(f"UPDATE {_t('comments')} SET hidden = ? WHERE id = ? AND flags >= ?"),
                      (True if USE_PG else 1, cid, config.COMMENT_FLAG_THRESHOLD))
    return get_comment(cid)


def set_comment_hidden(cid: int, hidden: bool) -> None:
    with conn() as c:
        c.execute(_sql(f"UPDATE {_t('comments')} SET hidden = ?, flags = CASE WHEN ? THEN flags ELSE 0 END WHERE id = ?"),
                  (hidden if USE_PG else int(hidden), hidden if USE_PG else int(hidden), cid))
        # El contador de la tarjeta cuenta solo los visibles.
        row = c.execute(_sql(f"SELECT report_id FROM {_t('comments')} WHERE id = ?"), (cid,)).fetchone()
        if row:
            rid = dict(row)["report_id"]
            c.execute(_sql(f"""UPDATE {_t('reports')} SET comments =
                              (SELECT COUNT(*) FROM {_t('comments')} WHERE report_id = ? AND NOT hidden) WHERE id = ?"""),
                      (rid, rid))


def admin_comments(limit: int = 100) -> list[dict]:
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT cm.*, u.username FROM {_t('comments')} cm JOIN {_t('users')} u ON u.id = cm.user_id
                     WHERE cm.flags > 0 OR cm.hidden ORDER BY cm.created_at DESC LIMIT ?"""), (limit,))
        return _rows(cur)


def recent_comment_count(user_id: str, minutes: int = 10) -> int:
    since = _ts(_now() - timedelta(minutes=minutes))
    with conn() as c:
        row = c.execute(_sql(f"SELECT COUNT(*) AS n FROM {_t('comments')} WHERE user_id = ? AND created_at >= ?"),
                        (user_id, since)).fetchone()
    return int(dict(row)["n"] or 0)


# ---------------------------------------------------------------- Novedades

def notifications(user: dict, limit: int = 40) -> list[dict]:
    """Lo nuevo para un usuario: comentarios en sus reportes, sus reportes resueltos y reportes nuevos en su zona."""
    items = []
    since = user.get("last_seen") or (_now() - timedelta(days=7))
    week = _now() - timedelta(days=14)
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT cm.id, cm.body, cm.created_at, u.username, r.id AS report_id, r.category
                     FROM {_t('comments')} cm
                     JOIN {_t('reports')} r ON r.id = cm.report_id
                     JOIN {_t('users')} u ON u.id = cm.user_id
                     WHERE r.user_id = ? AND cm.user_id <> ? AND NOT cm.hidden AND cm.created_at >= ?
                     ORDER BY cm.created_at DESC LIMIT ?"""),
            (user["id"], user["id"], _ts(week), limit))
        for r in _rows(cur):
            items.append({"kind": "comment", **r})
        cur = c.execute(
            _sql(f"""SELECT id AS report_id, category, resolved_at AS created_at FROM {_t('reports')}
                     WHERE user_id = ? AND status = 'resuelto' AND resolved_at >= ?"""),
            (user["id"], _ts(week)))
        for r in _rows(cur):
            items.append({"kind": "resolved", **r})
    if user.get("zone_lat") is not None:
        for r in zone_reports(user["zone_lat"], user["zone_lon"], user["zone_radius"] or 1000, limit=20, since=week):
            if r.get("user_id") != user["id"]:
                items.append({"kind": "zone", "report_id": r["id"], "category": r["category"],
                              "created_at": r["created_at"], "address": r.get("address")})
    for it in items:
        it["new"] = it["created_at"] > since
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items[:limit]


def unread_count(user: dict) -> int:
    return sum(1 for it in notifications(user) if it["new"])



# ---------------------------------------------------------------- Carga inicial desde notas periodísticas

def set_photo(rid: str, key: str, user_id: str) -> None:
    """Solo si todavía no tiene foto (si dos vecinos suben a la vez, gana el primero)."""
    with conn() as c:
        c.execute(_sql(f"""UPDATE {_t('reports')} SET photo_key = ?, photo_by = ?, updated_at = ?
                           WHERE id = ? AND photo_key IS NULL"""), (key, user_id, _ts(_now()), rid))
    _changed()


def count_sourced() -> int:
    with conn() as c:
        row = c.execute(_sql(f"SELECT COUNT(*) AS n FROM {_t('reports')} WHERE source_url IS NOT NULL")).fetchone()
    return int(dict(row)["n"] or 0)


def report_by_source(url: str) -> dict | None:
    with conn() as c:
        return _row(c.execute(_sql(f"SELECT * FROM {_t('reports')} WHERE source_url = ?"), (url,)).fetchone())


def set_created(rid: str, when: datetime) -> None:
    with conn() as c:
        c.execute(_sql(f"UPDATE {_t('reports')} SET created_at = ? WHERE id = ?"), (_ts(when), rid))
    cache.clear("home:")


def set_source(rid: str, name: str, url: str) -> None:
    with conn() as c:
        c.execute(_sql(f"UPDATE {_t('reports')} SET source_name = ?, source_url = ? WHERE id = ?"), (name, url, rid))


def ensure_official_user(username: str = "che_vecino") -> dict:
    """Cuenta de la propia plataforma para los reclamos tomados de los diarios. No se puede iniciar sesión con ella."""
    user = get_user_by_name(username)
    if user:
        return user
    now = _ts(_now())
    with conn() as c:
        c.execute(
            _sql(f"""INSERT INTO {_t('users')} (id, username, username_lc, pass_hash, banned, created_at, last_seen)
                     VALUES (?, ?, ?, '!sin-acceso', ?, ?, ?) ON CONFLICT DO NOTHING"""),
            ("cuenta-oficial-che-vecino", username, username.lower(), False if USE_PG else 0, now, now))
    return get_user_by_name(username)



# ---------------------------------------------------------------- Barrios y cumpleaños

MILESTONES = (30, 60, 100, 180, 365, 500, 730)


def set_place(rid: str, barrio: str | None, localidad: str | None) -> None:
    with conn() as c:
        c.execute(_sql(f"UPDATE {_t('reports')} SET barrio = ?, localidad = ? WHERE id = ?"),
                  (barrio, localidad or "", rid))
    cache.clear("home:")


def reset_bad_places(is_valid) -> int:
    """Vuelve a NULL los barrios/localidades guardados mal (p. ej. un departamento como localidad) para recalcularlos."""
    with conn() as c:
        rows = _rows(c.execute(_sql(f"SELECT id, barrio, localidad FROM {_t('reports')} WHERE localidad IS NOT NULL")))
        bad = [r["id"] for r in rows if not is_valid(r.get("barrio"), r.get("localidad"))]
        for rid in bad:
            c.execute(_sql(f"UPDATE {_t('reports')} SET barrio = NULL, localidad = NULL WHERE id = ?"), (rid,))
    if bad:
        cache.clear("home:")
    return len(bad)


def without_place(limit: int = 100) -> list[dict]:
    with conn() as c:
        cur = c.execute(_sql(f"SELECT id, lat, lon FROM {_t('reports')} WHERE localidad IS NULL LIMIT ?"), (limit,))
        return _rows(cur)


def place_ranking(by: str = "barrio", limit: int = 50) -> list[dict]:
    """Ranking por barrio (barrio + su localidad) o por localidad: reclamos, resueltos y vecinos que se sumaron."""
    if by == "barrio":
        # El barrio solo, sin caer a la localidad: "Resistencia" no es un barrio.
        group = "NULLIF(r.barrio, ''), NULLIF(r.localidad, '')"
        select = "NULLIF(r.barrio, '') AS lugar, NULLIF(r.localidad, '') AS localidad"
        where = "NULLIF(r.barrio, '') IS NOT NULL"
    else:
        group = "NULLIF(r.localidad, '')"
        select = "NULLIF(r.localidad, '') AS lugar, NULL AS localidad"
        where = "NULLIF(r.localidad, '') IS NOT NULL"
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT {select}, COUNT(*) AS total,
                     SUM(CASE WHEN r.status = 'resuelto' THEN 1 ELSE 0 END) AS resueltos,
                     SUM(CASE WHEN r.status = 'abierto' THEN 1 ELSE 0 END) AS abiertos,
                     COALESCE(SUM(r.me_too), 0) AS vecinos
                     FROM {_t('reports')} r WHERE NOT r.hidden AND {where}
                     GROUP BY {group} ORDER BY vecinos DESC, total DESC LIMIT ?"""), (limit,))
        rows = [dict(x) for x in cur.fetchall()]
    for x in rows:
        for k in ("total", "resueltos", "abiertos", "vecinos"):
            x[k] = int(x[k] or 0)
        x["pct"] = round(x["resueltos"] * 100 / x["total"]) if x["total"] else 0
    return rows


def birthdays(limit: int = 6, window_days: int = 7) -> list[dict]:
    """Reclamos abiertos que cumplieron 30, 60, 100... días en la última semana."""
    out = []
    for r in top_reports(200):
        d = _days(r)
        m = milestone(d)
        if m and d - m < window_days:
            out.append({**r, "cumple": m})
    return sorted(out, key=lambda x: (-x["cumple"], -x["me_too"]))[:limit]


def _days(r: dict) -> int:
    created = r["created_at"]
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return max(0, (_now() - created).days)


def milestone(days: int) -> int | None:
    reached = [m for m in MILESTONES if days >= m]
    return reached[-1] if reached else None



# ---------------------------------------------------------------- Avisos push

def save_push(sub: dict, user_id: str | None, device_key: str | None) -> None:
    with conn() as c:
        c.execute(
            _sql(f"""INSERT INTO {_t('push_subs')} (endpoint, p256dh, auth, user_id, device_key, created_at)
                     VALUES (?, ?, ?, ?, ?, ?)
                     ON CONFLICT (endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth,
                     user_id = COALESCE(excluded.user_id, {_t('push_subs')}.user_id), device_key = excluded.device_key"""),
            (sub["endpoint"], sub["p256dh"], sub["auth"], user_id, device_key, _ts(_now())))


def delete_push(endpoint: str) -> None:
    with conn() as c:
        c.execute(_sql(f"DELETE FROM {_t('push_subs')} WHERE endpoint = ?"), (endpoint,))


def get_push(endpoint: str) -> dict | None:
    if not PUSH_READY:
        return None
    with conn() as c:
        return _row(c.execute(_sql(f"SELECT endpoint, p256dh, auth FROM {_t('push_subs')} WHERE endpoint = ?"),
                              (endpoint,)).fetchone())


def has_push(device_key: str | None) -> bool:
    if not device_key or not PUSH_READY:
        return False
    with conn() as c:
        return c.execute(_sql(f"SELECT 1 FROM {_t('push_subs')} WHERE device_key = ? LIMIT 1"),
                         (device_key,)).fetchone() is not None


def push_for_report(report: dict, exclude_user: str | None = None) -> list[dict]:
    """Suscripciones de quien hizo el reclamo (cuenta o dispositivo) y de los dispositivos que se sumaron."""
    if not PUSH_READY:
        return []
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT DISTINCT p.endpoint, p.p256dh, p.auth FROM {_t('push_subs')} p
                     WHERE ((p.user_id IS NOT NULL AND p.user_id = ?)
                         OR p.device_key = ?
                         OR p.device_key IN (SELECT voter_key FROM {_t('votes')} WHERE report_id = ? AND kind = 'metoo'))
                       AND (p.user_id IS NULL OR p.user_id <> ?)"""),
            (report.get("user_id"), report.get("reporter_key") or "", report["id"], exclude_user or ""))
        return _rows(cur)


def push_for_user(user_id: str) -> list[dict]:
    if not PUSH_READY:
        return []
    with conn() as c:
        return _rows(c.execute(_sql(f"SELECT endpoint, p256dh, auth FROM {_t('push_subs')} WHERE user_id = ?"),
                               (user_id,)))


def push_zone_targets(lat: float, lon: float, exclude_user: str | None, min_hours: int = 3) -> list[dict]:
    """Suscripciones de vecinos cuya zona incluye el punto, como mucho un aviso de zona cada `min_hours`."""
    if not PUSH_READY:
        return []
    limit_ts = _now() - timedelta(hours=min_hours)
    with conn() as c:
        cur = c.execute(
            _sql(f"""SELECT p.endpoint, p.p256dh, p.auth, p.last_zone_at, u.zone_lat, u.zone_lon, u.zone_radius
                     FROM {_t('push_subs')} p JOIN {_t('users')} u ON u.id = p.user_id
                     WHERE u.zone_lat IS NOT NULL AND u.id <> ? AND NOT u.banned"""),
            (exclude_user or "",))
        rows = _rows(cur)
        out = []
        for r in rows:
            if r.get("last_zone_at") and r["last_zone_at"] > limit_ts:
                continue
            if distance_m(lat, lon, r["zone_lat"], r["zone_lon"]) <= (r["zone_radius"] or 1000):
                out.append({"endpoint": r["endpoint"], "p256dh": r["p256dh"], "auth": r["auth"]})
        for r in out:
            c.execute(_sql(f"UPDATE {_t('push_subs')} SET last_zone_at = ? WHERE endpoint = ?"),
                      (_ts(_now()), r["endpoint"]))
    return out


def push_once(key: str) -> bool:
    """True la primera vez que se pide esta clave (para no repetir avisos programados)."""
    if not PUSH_READY:
        return False
    with conn() as c:
        cur = c.execute(_sql(f"INSERT INTO {_t('push_log')} (key, created_at) VALUES (?, ?) ON CONFLICT DO NOTHING"),
                        (key, _ts(_now())))
        return cur.rowcount == 1
