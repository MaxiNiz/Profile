"""Diagnóstico de la conexión a la base de datos.

Uso (desde la carpeta del proyecto, con el venv activado):
    python -m app.diagnostico
"""
import os
import sys

from . import database as db


def main() -> int:
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    print("=== Diagnóstico de base de datos ===")
    print(f"Archivo .env esperado : {db.ENV_PATH}  ({'existe' if db.ENV_PATH.exists() else 'NO EXISTE'})")
    otros = [p for p in db.RAIZ.rglob(".env") if p != db.ENV_PATH and "venv" not in p.parts]
    if otros:
        print(f"Otros .env encontrados: {', '.join(str(p) for p in otros)}  <- no se usan, conviene borrarlos")
    print(f"Base en uso           : {db.BACKEND}")
    if db.BACKEND != "supabase":
        print("Usando SQLite local (no hay credenciales de Supabase o DB_BACKEND=local).")
        return 0

    tipo = db.tipo_de_clave(key)
    print(f"Proyecto              : {url.split('//')[-1].split('.')[0]}")
    print(f"SUPABASE_KEY          : {db.enmascarar(key)}")
    print(f"Tipo de clave         : {tipo.upper()}")
    print(f"Tomada de             : {db.origen_de('SUPABASE_KEY')}")
    if tipo == "publica":
        print("\n✗ Es la clave PÚBLICA. Con RLS activo no puede escribir.")
        print("  Supabase > Project Settings > API Keys > Secret keys > copiar (sb_secret_...).")
        print("  Ojo: la ventana 'Connect' muestra la PÚBLICA, no la secreta.")
        return 1

    print("\nProbando una escritura real (crea y borra una fila de prueba)...")
    try:
        fila = db.supabase.table("usuarios_peliculas").insert({"nombre": "__diagnostico__"}).execute().data[0]
        db.supabase.table("usuarios_peliculas").delete().eq("id", fila["id"]).execute()
    except Exception as exc:  # noqa: BLE001 - se muestra tal cual para diagnosticar
        print(f"✗ Falló: {exc}")
        if "42501" in str(exc):
            print("  RLS rechazó la escritura: Supabase recibió una clave sin permisos de servidor.")
        elif "Invalid API key" in str(exc) or "401" in str(exc):
            print("  La clave no corresponde a este proyecto: revisá que URL y clave sean del MISMO proyecto.")
        return 1
    print("✓ Escritura OK: la app puede leer y escribir en Supabase.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
