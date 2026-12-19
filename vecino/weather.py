"""Clima de Resistencia con Open-Meteo (gratis, sin clave, datos de servicios meteorológicos nacionales).

Se consulta como mucho cada 30 minutos y se guarda en memoria. Si falla, la página se muestra igual sin clima.
"""

import threading
import time

import httpx

from vecino import config

URL = "https://api.open-meteo.com/v1/forecast"
TTL = 30 * 60
FAIL_TTL = 10 * 60

_lock = threading.Lock()
_cache: dict = {}  # por zona aproximada (medio grado), para todo el Chaco

# Códigos WMO más comunes, en palabras simples.
_CODES = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado", 45: "niebla", 48: "niebla",
    51: "llovizna", 53: "llovizna", 55: "llovizna intensa", 61: "lluvia débil", 63: "lluvia", 65: "lluvia fuerte",
    80: "chaparrones", 81: "chaparrones", 82: "chaparrones fuertes", 95: "tormenta", 96: "tormenta con granizo",
    99: "tormenta con granizo",
}


def _fetch(lat: float, lon: float) -> dict:
    params = {
        "latitude": lat, "longitude": lon, "timezone": "America/Argentina/Buenos_Aires", "forecast_days": 2,
        "current": "temperature_2m,weather_code,precipitation",
        "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,temperature_2m_min,weather_code",
    }
    r = httpx.get(URL, params=params, timeout=4.0)
    r.raise_for_status()
    j = r.json()
    cur, daily = j.get("current", {}), j.get("daily", {})
    rain = daily.get("precipitation_sum") or [0, 0]
    prob = daily.get("precipitation_probability_max") or [0, 0]
    rain_48 = float(sum(x or 0 for x in rain[:2]))
    return {
        "temp": round(cur.get("temperature_2m", 0)),
        "now": _CODES.get(int(cur.get("weather_code", 0) or 0), "—"),
        "max": round((daily.get("temperature_2m_max") or [0])[0]),
        "min": round((daily.get("temperature_2m_min") or [0])[0]),
        "rain_today": round(float(rain[0] or 0), 1),
        "rain_tomorrow": round(float(rain[1] or 0), 1) if len(rain) > 1 else 0.0,
        "prob": int(max(prob[:2] or [0]) or 0),
        "rain_48": round(rain_48, 1),
        "alert": rain_48 >= config.WEATHER_RAIN_ALERT_MM,
    }


def current(lat: float | None = None, lon: float | None = None) -> dict | None:
    """Pronóstico para la zona del vecino (o Resistencia). Se agrupa por medio grado: alcanza y cachea mejor."""
    if not config.WEATHER_ON:
        return None
    lat, lon = (lat, lon) if lat is not None else config.CENTER
    key = (round(lat * 2) / 2, round(lon * 2) / 2)
    now = time.time()
    with _lock:
        hit = _cache.get(key) or _cache.get("tests")
        if hit and now - hit["at"] < (TTL if hit["ok"] else FAIL_TTL):
            return hit["data"]
    try:
        data, ok = _fetch(lat, lon), True
    except Exception:
        data, ok = None, False
    with _lock:
        _cache[key] = {"at": now, "data": data, "ok": ok}
    return data


def _set_for_tests(data: dict | None) -> None:
    with _lock:
        _cache.clear()
        if data is not None:
            _cache["tests"] = {"at": time.time(), "data": data, "ok": True}
