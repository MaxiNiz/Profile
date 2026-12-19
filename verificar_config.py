"""Revisa la configuración de las tres apps sin mostrar ninguna clave.

Uso:  python verificar_config.py

Lee el .env de esta carpeta (o las variables del sistema, como en Render), se conecta a cada base y avisa qué
está bien, qué falta y cómo arreglarlo. No modifica nada.
"""

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
if (ROOT / ".env").exists():
    load_dotenv(ROOT / ".env", override=True)

OK, BAD, WARN = "  ✔", "  ✘", "  !"
problems = 0


def out(mark: str, text: str) -> None:
    global problems
    if mark == BAD:
        problems += 1
    print(f"{mark} {text}")


def secret(name: str, min_len: int, default_bad: tuple = ("dev-solo-local-cambiar",)) -> None:
    v = os.getenv(name, "")
    if not v:
        out(BAD, f"{name} está vacía (generala con: python -c \"import secrets; print(secrets.token_urlsafe(32))\")")
    elif v in default_bad or len(v) < min_len:
        out(BAD, f"{name} es muy corta o es la de ejemplo (mínimo {min_len} caracteres)")
    else:
        out(OK, f"{name} configurada ({len(v)} caracteres)")


def db_url(name: str, tables: list[str], extra_sql: list[tuple[str, str]] = ()) -> None:
    url = os.getenv(name, "").strip()
    if not url:
        out(WARN, f"{name} vacía: esta app usa SQLite local (bien para probar, NO para Render: se borra en cada deploy)")
        return
    u = urlparse(url)
    host = u.hostname or "?"
    out(OK, f"{name}: usuario {u.username}, servidor {host}, puerto {u.port}")
    if host.startswith("db.") and host.endswith(".supabase.co"):
        out(BAD, "Es la conexión directa (solo IPv6): Render no llega. Usá Supabase > Connect > Session pooler")
    if "pooler.supabase.com" in host and u.port == 6543:
        out(WARN, "Puerto 6543 es el Transaction pooler: funciona, pero se recomienda el Session pooler (5432)")
    if u.password in (None, "", "TU_PASSWORD") or "TU_REF" in url:
        out(BAD, "La URL todavía tiene valores de ejemplo (TU_REF / TU_PASSWORD)")
        return
    try:
        import psycopg
        with psycopg.connect(url, connect_timeout=10) as c:
            for t in tables:
                found = c.execute("SELECT to_regclass(%s)", (f"public.{t}",)).fetchone()[0]
                out(OK if found else BAD, f"tabla {t}" + ("" if found else ": falta. Corré el SQL de docs/ en ESTE proyecto"))
            for label, q in extra_sql:
                try:
                    val = c.execute(q).fetchone()[0]
                    out(BAD if str(val).startswith("NO") else OK, f"{label}: {val}")
                except Exception as exc:
                    out(BAD, f"{label}: {str(exc).splitlines()[0]}")
                    c.rollback()
    except Exception as exc:
        out(BAD, f"No se pudo conectar: {str(exc).splitlines()[0]}")
        out(WARN, "Revisá la contraseña de la base, que el proyecto no esté pausado y que la URL sea la del Session pooler")


print("\n== Perfil (/) ==")
url, key = os.getenv("SUPABASE_URL", ""), os.getenv("SUPABASE_KEY", "")
if url and key:
    out(OK, f"SUPABASE_URL: {urlparse(url).hostname}")
    out(OK if key.startswith(("sb_secret_", "eyJ")) else WARN,
        "SUPABASE_KEY " + ("parece la clave secreta" if key.startswith(("sb_secret_", "eyJ")) else "no parece una clave de Supabase"))
else:
    out(WARN, "SUPABASE_URL/KEY vacías: el perfil usa la base local data/local.db")
pc = os.getenv("PANEL_CLAVE", "")
out(OK if len(pc) >= 12 else WARN, "PANEL_CLAVE " + ("configurada: panel de visitas en /panel" if len(pc) >= 12 else "vacía o corta: el panel /panel no deja entrar"))

print("\n== Votá Informado (/vota) ==")
secret("VOTA_SECRET_KEY", 16)
db_url("VOTA_DATABASE_URL", ["challenges", "plays", "results", "answer_stats", "vota_push_subs"],
       [("partidas guardadas", "SELECT count(*) FROM results"),
        ("modo liga habilitado", "SELECT CASE WHEN pg_get_constraintdef(oid) LIKE '%liga%' THEN 'sí' ELSE 'NO: corré docs/vota_schema.sql' END "
                                 "FROM pg_constraint WHERE conname = 'results_mode_check'")])

print("\n== Che Vecino (/vecino) ==")
secret("VECINO_SECRET_KEY", 16)
ak = os.getenv("VECINO_ADMIN_KEY", "")
out(OK if len(ak) >= 16 else WARN, "VECINO_ADMIN_KEY " + ("configurada: panel en /vecino/admin" if len(ak) >= 16 else "vacía o corta: el panel /vecino/admin está apagado"))
db_url("VECINO_DATABASE_URL", ["vecino_reports", "vecino_votes", "vecino_users", "vecino_comments", "vecino_push_subs"],
       [("columnas nuevas (fuente de los diarios)", "SELECT CASE WHEN count(*) = 2 THEN 'sí' ELSE 'NO: corré docs/vecino_schema.sql' END "
                                                   "FROM information_schema.columns WHERE table_name = 'vecino_reports' "
                                                   "AND column_name IN ('source_name', 'source_url')"),
        ("reportes", "SELECT count(*) FROM vecino_reports"),
        ("reclamos de los diarios cargados", "SELECT count(*) FROM vecino_reports WHERE source_url IS NOT NULL")])
su, sk = os.getenv("VECINO_SUPABASE_URL", "").rstrip("/"), os.getenv("VECINO_SUPABASE_KEY", "")
if su and sk:
    out(OK if sk.startswith(("sb_secret_", "eyJ")) else BAD,
        "VECINO_SUPABASE_KEY " + ("es una clave del servidor" if sk.startswith(("sb_secret_", "eyJ")) else "no es la clave secreta (sb_secret_...)"))
    if sk.startswith("sb_publishable_"):
        out(BAD, "Pusiste la clave PÚBLICA: las fotos no se van a poder subir. Usá la secreta")
    try:
        from supabase import create_client
        b = create_client(su, sk).storage.get_bucket(os.getenv("VECINO_BUCKET", "reportes"))
        out(OK, f"bucket de fotos '{b.name}' encontrado (público: {b.public})")
    except Exception as exc:
        out(BAD, f"bucket de fotos: {str(exc).splitlines()[0]}. Corré docs/vecino_schema.sql en el proyecto de VECINO_SUPABASE_URL")
    vurl = os.getenv("VECINO_DATABASE_URL", "")
    ref = (urlparse(su).hostname or "").split(".")[0]
    if vurl and ref and ref not in vurl:
        out(WARN, "VECINO_SUPABASE_URL y VECINO_DATABASE_URL parecen de proyectos distintos: deberían ser el mismo")
else:
    out(WARN, "VECINO_SUPABASE_URL/KEY vacías: las fotos se guardan en data/ (en Render se pierden con cada deploy)")

print("\n== Avisos push (las dos apps) ==")
vp, vk = os.getenv("VAPID_PUBLIC_KEY", "").strip(), os.getenv("VAPID_PRIVATE_KEY", "").strip()
if vp and vk:
    try:
        import base64
        pad = lambda x: x + "=" * (-len(x) % 4)
        ok = len(base64.urlsafe_b64decode(pad(vp))) == 65 and len(base64.urlsafe_b64decode(pad(vk))) == 32
    except Exception:
        ok = False
    out(OK if ok else BAD, "claves VAPID " + ("válidas" if ok else "con formato inválido: generalas con python generar_claves_push.py"))
    vc = os.getenv("VAPID_CONTACTO", "")
    out(OK if vc else WARN, "VAPID_CONTACTO " + (vc if vc else "vacío: poné mailto:tu-mail (lo piden los servicios de avisos)"))
else:
    out(WARN, "VAPID_PUBLIC_KEY/PRIVATE_KEY vacías: los avisos al celular están apagados (python generar_claves_push.py)")

print("\n== Google ==")
out(OK if os.getenv("SITIO_URL") else WARN, "SITIO_URL " + (os.getenv("SITIO_URL", "") or "vacía: en Render se usa la dirección .onrender.com (bien hasta tener dominio)"))
out(OK if os.getenv("GOOGLE_VERIFICACION") else WARN, "GOOGLE_VERIFICACION " + ("configurada" if os.getenv("GOOGLE_VERIFICACION") else "vacía: hace falta para verificar el sitio en Search Console"))

print("\n" + ("Todo en orden." if not problems else f"Hay {problems} cosa(s) para corregir (marcadas con ✘)."))
sys.exit(1 if problems else 0)
