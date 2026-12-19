"""Búsqueda de direcciones en la provincia del Chaco, con datos de OpenStreetMap.

- Photon (photon.komoot.io): pensado para autocompletar mientras se escribe. Es el buscador principal.
- Nominatim (nominatim.openstreetmap.org): respaldo, solo para búsquedas completas (su política prohíbe
  autocompletar), como máximo una consulta por segundo.
Si no aparece la altura exacta (OpenStreetMap tiene pocas alturas cargadas en Resistencia), se busca la calle sola.
El navegador del vecino nunca habla con estos servicios: pasa por nuestro servidor, que además guarda las respuestas.
"""

import re
import threading
import time
from collections import OrderedDict

import httpx

from vecino import config

PHOTON = "https://photon.komoot.io/api/"
PHOTON_REVERSE = "https://photon.komoot.io/reverse"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "CheVecino/1.0 (mapa colaborativo de reclamos; Resistencia, Chaco)", "Accept-Language": "es"}

_lock = threading.Lock()
_last = {"photon": 0.0, "nominatim": 0.0}
_cache: "OrderedDict[str, list]" = OrderedDict()


def _wait(service: str, gap: float) -> None:
    with _lock:
        delay = gap - (time.time() - _last[service])
        _last[service] = time.time() + max(0.0, delay)
    if delay > 0:
        time.sleep(delay)


def _inside(lat: float, lon: float) -> bool:
    s, w, n, e = config.BBOX
    return s <= lat <= n and w <= lon <= e


def _photon(q: str, limit: int) -> list[dict] | None:
    s, w, n, e = config.BBOX
    _wait("photon", 0.25)
    try:
        r = httpx.get(PHOTON, params={"q": q, "limit": limit + 3, "bbox": f"{w},{s},{e},{n}",
                                      "lat": config.CENTER[0], "lon": config.CENTER[1]},
                      headers=HEADERS, timeout=6)
        if r.status_code != 200:
            return None
        feats = r.json().get("features", [])
    except Exception:
        return None
    out = []
    for f in feats:
        lon, lat = f["geometry"]["coordinates"][:2]
        if not _inside(lat, lon):
            continue
        p = f.get("properties", {})
        street = p.get("street") or (p.get("name") if p.get("type") in ("street", None) else None) or p.get("name") or ""
        num = p.get("housenumber", "")
        place = p.get("name") if p.get("name") and p.get("name") != street else ""
        zone = p.get("district") or p.get("locality") or p.get("city") or ""
        main = f"{street} {num}".strip() if street else place
        label = ", ".join(x for x in [main, place if place and place != main else "", zone] if x)
        out.append({"lat": round(lat, 6), "lon": round(lon, 6), "label": label[:90]})
    # Sin duplicados (OpenStreetMap tiene una calle partida en muchos tramos)
    seen, uniq = set(), []
    for o in out:
        if o["label"] not in seen:
            seen.add(o["label"])
            uniq.append(o)
    return uniq[:limit]


def _nominatim(q: str, limit: int) -> list[dict] | None:
    s, w, n, e = config.BBOX
    _wait("nominatim", 1.05)
    try:
        r = httpx.get(NOMINATIM, params={"q": q, "format": "jsonv2", "limit": limit, "countrycodes": "ar",
                                         "viewbox": f"{w},{n},{e},{s}", "bounded": 1},
                      headers=HEADERS, timeout=8)
        if r.status_code != 200:
            return None
        items = r.json()
    except Exception:
        return None
    return [{"lat": round(float(i["lat"]), 6), "lon": round(float(i["lon"]), 6),
             "label": i.get("display_name", "").split(", Departamento")[0][:90]}
            for i in items if _inside(float(i["lat"]), float(i["lon"]))]


def search(q: str, limit: int = 6, complete: bool = False) -> list[dict] | None:
    """Resultados ([] si no hay) o None si ningún servicio respondió. complete=True permite usar Nominatim."""
    q = " ".join(q.split())
    key = f"{int(complete)}:{q.lower()}"
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    # Si no dice la localidad, se agrega "Chaco"; los resultados se ordenan por cercanía a Resistencia.
    query = q if re.search(r"chaco", q, re.I) else f"{q}, Chaco"
    hits = _photon(query, limit)
    if not hits and re.search(r"\d", q):  # sin la altura: al menos la calle
        street = re.sub(r"\b(al\s+)?\d+\b", " ", q, flags=re.I).strip(" ,")
        if len(street) >= 3:
            more = _photon(street if re.search(r"chaco", street, re.I) else f"{street}, Chaco", limit)
            hits = more if more is not None else hits
    if not hits and complete:
        nom = _nominatim(query, limit)
        hits = nom if nom is not None else hits
    if hits is None:
        return None
    with _lock:
        _cache[key] = hits
        if len(_cache) > 1000:
            _cache.popitem(last=False)
    return hits


def first(queries: list[str]) -> tuple[float, float] | None:
    for q in queries:
        hits = search(q, limit=1, complete=True) or []
        if hits:
            return hits[0]["lat"], hits[0]["lon"]
    return None


def reverse(lat: float, lon: float) -> tuple[str | None, str | None] | None:
    """(barrio, localidad) de un punto, o None si el servicio no respondió."""
    _wait("photon", 0.25)
    try:
        r = httpx.get(PHOTON_REVERSE, params={"lat": lat, "lon": lon, "limit": 1}, headers=HEADERS, timeout=6)
        if r.status_code != 200:
            return None
        feats = r.json().get("features", [])
    except Exception:
        return None
    if not feats:
        return (None, None)
    p = feats[0].get("properties", {})
    localidad = p.get("city") or p.get("town") or p.get("village") or p.get("county")
    barrio = p.get("district") or p.get("locality") or p.get("suburb")
    if barrio and localidad and barrio.lower() == localidad.lower():
        barrio = None
    return ((barrio or None) and barrio[:60], (localidad or None) and localidad[:60])
