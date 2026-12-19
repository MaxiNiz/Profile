"""Notificaciones push del navegador (Web Push con claves VAPID), compartido por Votá Informado y Che Vecino.

No hace falta Meta ni Google: el navegador del usuario da una "suscripción" (una URL de su servicio de avisos
más dos claves) y el servidor le manda el aviso cifrado firmándolo con las claves VAPID propias.

Variables:
  VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY  -> generarlas una vez con:  python generar_claves_push.py
  VAPID_CONTACTO                        -> mailto:tu@mail (lo piden los servicios de avisos por si hay abuso)
Sin las claves, todo sigue funcionando y simplemente no se ofrece activar avisos.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger("push")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")
_sender = None          # para tests: función (sub, payload) -> status


def public_key() -> str:
    return os.getenv("VAPID_PUBLIC_KEY", "").strip()


def enabled() -> bool:
    if os.getenv("PUSH_DESACTIVADO") == "1":
        return False
    return bool(public_key() and os.getenv("VAPID_PRIVATE_KEY", "").strip())


def _contact() -> str:
    c = os.getenv("VAPID_CONTACTO", "").strip() or "mailto:contacto@maxiniz.ar"
    return c if c.startswith(("mailto:", "https://")) else f"mailto:{c}"


def valid_subscription(data: dict) -> dict | None:
    """Valida lo que manda el navegador. Devuelve {endpoint, p256dh, auth} o None."""
    try:
        endpoint = str(data["endpoint"])
        keys = data.get("keys") or {}
        p256dh, auth = str(keys["p256dh"]), str(keys["auth"])
    except (KeyError, TypeError):
        return None
    if not endpoint.startswith("https://") or len(endpoint) > 1000 or not (40 <= len(p256dh) <= 200) or not (8 <= len(auth) <= 100):
        return None
    return {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}


def _send_one(sub: dict, payload: dict) -> int:
    """Manda un aviso. Devuelve el código HTTP (201 ok, 404/410 = suscripción vencida)."""
    if _sender:
        return _sender(sub, payload)
    from pywebpush import WebPushException, webpush
    try:
        r = webpush(
            subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=os.getenv("VAPID_PRIVATE_KEY", "").strip(),
            vapid_claims={"sub": _contact()},
            ttl=60 * 60 * 24,
            timeout=8,
        )
        return getattr(r, "status_code", 201)
    except WebPushException as exc:
        return getattr(exc.response, "status_code", 0) or 0
    except Exception as exc:  # red, timeouts
        log.warning("Aviso push no enviado: %s", exc)
        return 0


def send(subs: list[dict], payload: dict, on_gone=None, wait: bool = False) -> None:
    """Manda el mismo aviso a varias suscripciones, en segundo plano. `on_gone(endpoint)` borra las vencidas."""
    if not enabled() or not subs:
        return

    def work():
        for sub in subs:
            status = _send_one(sub, payload)
            if status in (404, 410) and on_gone:
                try:
                    on_gone(sub["endpoint"])
                except Exception as exc:
                    log.warning("No se pudo borrar una suscripción vencida: %s", exc)

    if wait:
        work()
    else:
        _pool.submit(work)


def every(seconds: int, fn, name: str) -> None:
    """Corre `fn` cada tantos segundos en un hilo aparte (para los avisos programados)."""
    stop = threading.Event()

    def loop():
        while not stop.wait(seconds):
            try:
                fn()
            except Exception as exc:
                log.warning("Tarea %s: %s", name, exc)

    threading.Thread(target=loop, name=name, daemon=True).start()


def generate_keys() -> tuple[str, str]:
    """(pública, privada) en base64url, el formato que usan el navegador y pywebpush."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_numbers().private_value.to_bytes(32, "big")
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    return b64(pub), b64(priv)
