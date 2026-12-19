"""Caché en memoria con vencimiento: evita repetir consultas a la base en cada página (la base está lejos)."""
import threading
import time

_lock = threading.Lock()
_data: dict = {}


def get(key: str, ttl: float, fn):
    now = time.monotonic()
    with _lock:
        hit = _data.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _lock:
        _data[key] = (now, value)
        if len(_data) > 2000:
            for k in sorted(_data, key=lambda k: _data[k][0])[:500]:
                _data.pop(k, None)
    return value


def clear(prefix: str = "") -> None:
    with _lock:
        for k in [k for k in _data if k.startswith(prefix)]:
            _data.pop(k, None)
