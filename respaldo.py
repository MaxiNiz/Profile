"""Respaldo de las bases de Supabase en un .zip en tu computadora.

    python respaldo.py            -> tablas de Votá Informado y Che Vecino (y del perfil si configurás PERFIL_DATABASE_URL)
    python respaldo.py --fotos    -> además descarga las fotos del bucket de Che Vecino

Deja el archivo en la carpeta respaldos/ (que NO se sube a GitHub: tiene datos personales de los usuarios).
Guardalo también fuera de la computadora (un pendrive o tu Drive personal) y conservá los últimos 4 o 5.

Para restaurar: crear las tablas con docs/*.sql en un proyecto nuevo y cargar cada CSV con
    \\copy nombre_tabla FROM 'nombre_tabla.csv' WITH (FORMAT csv, HEADER true)
en el orden: usuarios antes que reportes, reportes antes que votos y comentarios.
"""
from __future__ import annotations

import io
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
OUT_DIR = ROOT / "respaldos"


def dump_db(url: str, zf: zipfile.ZipFile, prefix: str) -> int:
    import psycopg

    total = 0
    with psycopg.connect(url, connect_timeout=15) as c:
        tables = [r[0] for r in c.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_type = 'BASE TABLE' ORDER BY table_name").fetchall()]
        for t in tables:
            buf = io.BytesIO()
            with c.cursor().copy(f'COPY public."{t}" TO STDOUT WITH (FORMAT csv, HEADER true)') as cp:
                for chunk in cp:
                    buf.write(chunk)
            rows = max(buf.getvalue().count(b"\n") - 1, 0)
            zf.writestr(f"{prefix}/{t}.csv", buf.getvalue())
            print(f"  {prefix}/{t}: {rows} filas")
            total += rows
    return total


def dump_photos(zf: zipfile.ZipFile) -> int:
    url, key = os.getenv("VECINO_SUPABASE_URL", ""), os.getenv("VECINO_SUPABASE_KEY", "")
    if not (url and key):
        print("  (sin VECINO_SUPABASE_URL/KEY: no hay fotos en Supabase para bajar)")
        return 0
    from supabase import create_client

    bucket = create_client(url, key).storage.from_(os.getenv("VECINO_BUCKET", "reportes"))
    n, offset = 0, 0
    while True:
        items = bucket.list("", {"limit": 100, "offset": offset})
        if not items:
            break
        for it in items:
            name = it.get("name")
            if not name or it.get("id") is None:       # carpetas
                continue
            zf.writestr(f"fotos/{name}", bucket.download(name))
            n += 1
        offset += len(items)
    print(f"  fotos: {n}")
    return n


def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    path = OUT_DIR / f"respaldo_{stamp}.zip"
    urls = {}
    for name, label in (("VOTA_DATABASE_URL", "apps"), ("VECINO_DATABASE_URL", "apps"), ("PERFIL_DATABASE_URL", "perfil")):
        u = os.getenv(name, "").strip()
        if u and u not in urls.values():
            urls[label if label not in urls else f"{label}_{name.lower()}"] = u
    if not urls:
        print("No hay ninguna DATABASE_URL en el .env: nada para respaldar.")
        return 1
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            for prefix, u in urls.items():
                print(f"Base '{prefix}':")
                dump_db(u, zf, prefix)
            if "--fotos" in sys.argv:
                print("Fotos:")
                dump_photos(zf)
    except Exception as exc:
        path.unlink(missing_ok=True)
        print(f"Falló el respaldo: {str(exc).splitlines()[0]}")
        return 1
    print(f"\nListo: {path} ({path.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
