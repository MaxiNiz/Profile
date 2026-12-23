"""Carga inicial: reclamos de público conocimiento tomados de notas periodísticas.

Uso (una sola vez, contra la base de producción o la local):

    python -m vecino.seed              # ubica cada dirección en el mapa y carga lo que falte
    python -m vecino.seed --probar     # solo muestra qué ubicación encontró, sin guardar nada

- Cada reclamo sale publicado por la cuenta @che_vecino, con el medio y el link a la nota. No se hace pasar por
  un vecino: es un punto de partida para que la gente sume su reclamo, comente o avise si ya lo arreglaron.
- Las ubicaciones se buscan con OpenStreetMap (Nominatim), una por segundo como pide su política de uso.
  Son aproximadas (calle o barrio): revisalas en el mapa y, si alguna está mal, ocultala desde /admin.
- Se puede correr varias veces: no repite los que ya cargó (los reconoce por el link de la nota).
- Usa las mismas variables que la app (VECINO_DATABASE_URL); sin ellas, la base local.
"""

import json
import secrets
import sys
from pathlib import Path

from datetime import datetime, timezone

from vecino import config, db

DATA = Path(__file__).resolve().parent / "data" / "reclamos_iniciales.json"


def geocode(queries: list[str]) -> tuple[float, float] | None:
    from vecino import geocode as geo
    return geo.first(queries)


def _items() -> list[dict]:
    return json.loads(DATA.read_text(encoding="utf-8"))


MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}


def since(when: str) -> datetime | None:
    """'octubre de 2026' -> último día de ese mes (12:00 de Argentina). Así el contador de días cuenta desde
    la nota del diario y nunca de más: el problema existe, como mínimo, desde ese mes."""
    import calendar
    try:
        month_name, year = when.lower().replace(" de ", " ").split()
        month, year = MESES[month_name], int(year)
    except (ValueError, KeyError):
        return None
    last = calendar.monthrange(year, month)[1]
    dt = datetime(year, month, last, 15, 0, tzinfo=timezone.utc)
    return min(dt, datetime.now(timezone.utc))


def fix_dates() -> int:
    """Pone la fecha de la nota a los reclamos de los diarios ya cargados (antes quedaban con la fecha de carga)."""
    fixed = 0
    for it in _items():
        dt = since(it.get("when", ""))
        r = db.report_by_source(it["source_url"])
        if dt and r and r["created_at"] > dt:
            db.set_created(r["id"], dt)
            fixed += 1
    return fixed


def count_items() -> int:
    return len(json.loads(DATA.read_text(encoding="utf-8")))


def main(dry_run: bool = False) -> None:
    try:
        _run(dry_run)
    except Exception as exc:  # corre en segundo plano: que el error quede a la vista en el log
        print(f"Carga inicial de reclamos: falló ({exc}). Revisá con python verificar_config.py")


def _run(dry_run: bool) -> None:
    items = json.loads(DATA.read_text(encoding="utf-8"))
    db.init_db()
    official = None if dry_run else db.ensure_official_user()
    loaded = skipped = missing = 0
    for it in items:
        if not dry_run and db.report_by_source(it["source_url"]):
            skipped += 1
            continue
        point = (it["lat"], it["lon"]) if "lat" in it else geocode(it["geo"])
        if not point:
            missing += 1
            print(f"  sin ubicación: {it['address']} (agregale lat y lon a mano en el JSON)")
            continue
        print(f"  {it['category']:8} {it['address']}: {point[0]:.5f}, {point[1]:.5f}")
        if dry_run:
            continue
        desc = f"Según {it['source_name']} ({it['when']}): {it['text']} ¿Sigue así? Sumá tu reclamo o avisá si ya lo arreglaron."
        rid = secrets.token_urlsafe(6)
        db.create_report(rid, it["category"], point[0], point[1], desc[:280], it["address"][:80], None,
                         "carga-inicial", user_id=official["id"])
        db.set_source(rid, it["source_name"], it["source_url"])
        dt = since(it.get("when", ""))
        if dt:
            db.set_created(rid, dt)
        loaded += 1
    print(f"Carga inicial de reclamos: {loaded} cargados, {skipped} ya estaban, {missing} sin ubicación.", flush=True)


if __name__ == "__main__":
    main(dry_run="--probar" in sys.argv)
