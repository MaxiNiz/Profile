import re
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

ALIAS_RE = re.compile(r"^[A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ _.-]{2,20}$")


def clean_alias(raw: str) -> str:
    alias = " ".join((raw or "").split())
    if not ALIAS_RE.fullmatch(alias):
        raise HTTPException(400, "El alias debe tener entre 2 y 20 letras, números, espacios, '.', '_' o '-'.")
    return alias


def client_ip(request: Request) -> str:
    """En Render, Cloudflare escribe la IP real en True-Client-IP y pisa lo que mande el cliente.
    X-Forwarded-For no sirve para esto: el primer valor lo elige el visitante y se puede falsificar."""
    import os

    trust = os.getenv("CONFIAR_IP_CDN")
    trust_cdn = trust.lower() == "true" if trust is not None else os.getenv("RENDER", "").lower() == "true"
    if trust_cdn:
        for header in ("true-client-ip", "cf-connecting-ip"):
            value = request.headers.get(header, "").strip()
            if value:
                return value[:64]
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Límite simple en memoria por IP. En producción con varias instancias, pasar a Redis."""

    def __init__(self, max_hits: int, window_s: int):
        self.max_hits = max_hits
        self.window_s = window_s
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, request: Request) -> None:
        ip = client_ip(request)
        now = time.monotonic()
        q = self.hits[ip]
        while q and now - q[0] > self.window_s:
            q.popleft()
        if len(q) >= self.max_hits:
            raise HTTPException(429, "Demasiados intentos. Probá de nuevo en un rato.")
        q.append(now)


create_limiter = RateLimiter(max_hits=10, window_s=600)
play_limiter = RateLimiter(max_hits=30, window_s=600)
