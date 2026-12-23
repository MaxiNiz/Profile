"""Qué avisos push manda Che Vecino y a quién.

- Comentario nuevo en tu reclamo        -> a quien lo hizo.
- Arreglaron un reclamo                 -> a quien lo hizo y a los que se sumaron.
- Reclamo nuevo en tu zona              -> a los que eligieron esa zona (máximo uno cada 3 horas).
- Tu reclamo cumple 30/60/100... días   -> a quien lo hizo y a los que se sumaron (una sola vez por hito).
"""
from __future__ import annotations

import logging
import os

import pushkit
from vecino import db
from vecino.categories import CATEGORIES

log = logging.getLogger("vecino.push")
# Prefijo de la app (/vecino). Se toma del último pedido; los avisos programados no tienen pedido propio.
ROOT = os.getenv("VECINO_PREFIJO", "" if os.getenv("VECINO_HOSTS") else "/vecino")


def ready() -> bool:
    return pushkit.enabled() and db.PUSH_READY


def _name(report: dict) -> str:
    return CATEGORIES.get(report["category"], CATEGORIES["otro"])["name"]


def _where(report: dict) -> str:
    return report.get("address") or report.get("barrio") or report.get("localidad") or "tu zona"


def _send(subs: list[dict], payload: dict) -> None:
    if subs:
        pushkit.send(subs, payload, on_gone=db.delete_push)


def _safe(fn):
    def wrapper(*a, **kw):
        if not ready():
            return
        try:
            fn(*a, **kw)
        except Exception as exc:  # un aviso nunca puede romper la acción del usuario
            log.warning("Aviso no enviado (%s): %s", fn.__name__, exc)
    return wrapper


@_safe
def comment(report: dict, author: dict, body: str) -> None:
    subs = []
    if report.get("user_id") and report["user_id"] != author["id"]:
        subs = db.push_for_user(report["user_id"])
    _send(subs, {"title": f"@{author['username']} comentó tu reclamo",
                 "body": body[:140], "url": f"{ROOT}/r/{report['id']}#comentarios", "tag": f"c-{report['id']}"})


@_safe
def resolved(report: dict) -> None:
    _send(db.push_for_report(report),
          {"title": "¡Lo arreglaron!", "body": f"{_name(report)} en {_where(report)} figura como resuelto.",
           "url": f"{ROOT}/r/{report['id']}", "tag": f"r-{report['id']}"})


@_safe
def new_in_zone(report: dict) -> None:
    _send(db.push_zone_targets(report["lat"], report["lon"], exclude_user=report.get("user_id")),
          {"title": "Nuevo reclamo en tu zona", "body": f"{_name(report)} en {_where(report)}. ¿A vos también te pasa?",
           "url": f"{ROOT}/r/{report['id']}", "tag": "zona"})


def birthdays_job() -> None:
    """Se corre cada media hora: avisa los cumpleaños nuevos una sola vez."""
    if not ready():
        return
    for r in db.birthdays(limit=50, window_days=2):
        if db.push_once(f"cumple:{r['id']}:{r['cumple']}"):
            _send(db.push_for_report(r),
                  {"title": f"Un reclamo que seguís cumple {r['cumple']} días",
                   "body": f"{_name(r)} en {_where(r)} sigue sin arreglo. Compartí la tarjeta de cumpleaños.",
                   "url": f"{ROOT}/r/{r['id']}#cumple", "tag": f"cumple-{r['id']}"})
