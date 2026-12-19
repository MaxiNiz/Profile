"""IP real, límites de uso, identificador anónimo del dispositivo y acceso al panel de moderación."""

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

from vecino import config

DEVICE_COOKIE = "cv_id"
ADMIN_COOKIE = "cv_admin"


def client_ip(request: Request) -> str:
    """En Render, Cloudflare escribe la IP real en True-Client-IP y pisa lo que mande el cliente.
    X-Forwarded-For no sirve: el primer valor lo elige el visitante."""
    trust = os.getenv("CONFIAR_IP_CDN")
    trust_cdn = trust.lower() == "true" if trust is not None else os.getenv("RENDER", "").lower() == "true"
    if trust_cdn:
        for header in ("true-client-ip", "cf-connecting-ip"):
            value = request.headers.get(header, "").strip()
            if value:
                return value[:64]
    return request.client.host if request.client else "desconocido"


class RateLimiter:
    """Ventana deslizante por clave, más un tope global (protege aunque alguien rote IPs)."""

    def __init__(self, max_hits: int, window_s: float, max_global: int | None = None):
        self.max_hits, self.window_s, self.max_global = max_hits, window_s, max_global
        self.hits: dict[str, deque] = defaultdict(deque)
        self.glob: deque = deque()
        self.lock = threading.Lock()

    def _trim(self, q: deque, now: float):
        while q and now - q[0] > self.window_s:
            q.popleft()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            self._trim(q, now)
            self._trim(self.glob, now)
            if len(q) >= self.max_hits or (self.max_global and len(self.glob) >= self.max_global):
                return False
            q.append(now)
            self.glob.append(now)
            if len(self.hits) > 10_000:  # que no crezca sin fin
                for k in [k for k, v in self.hits.items() if not v]:
                    del self.hits[k]
            return True

    def check(self, request: Request, msg: str = "Demasiados intentos. Probá de nuevo en un rato."):
        if not self.allow(client_ip(request)):
            raise HTTPException(429, msg)

    def reset(self):
        with self.lock:
            self.hits.clear()
            self.glob.clear()


report_limiter = RateLimiter(6, 3600, max_global=600)
vote_limiter = RateLimiter(60, 600)
flag_limiter = RateLimiter(15, 3600)
admin_login_limiter = RateLimiter(5, 900)
login_limiter = RateLimiter(10, 900)
signup_limiter = RateLimiter(5, 3600, max_global=200)
comment_limiter = RateLimiter(20, 600)
geo_limiter = RateLimiter(150, 600, max_global=3000)  # se busca mientras se escribe
ALL_LIMITERS = [report_limiter, vote_limiter, flag_limiter, admin_login_limiter, login_limiter, signup_limiter, comment_limiter, geo_limiter]


def new_device_id() -> str:
    return secrets.token_urlsafe(18)


def device_key(request: Request) -> str | None:
    """Identificador anónimo y estable del dispositivo, derivado de una cookie aleatoria.
    En la base se guarda solo este HMAC: no hay forma de volver a la cookie ni a la persona."""
    raw = request.cookies.get(DEVICE_COOKIE) or request.scope.get("cv_new_device")
    if not raw or len(raw) > 64:
        return None
    return hmac.new(config.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()[:32]


def require_device(request: Request) -> str:
    key = device_key(request)
    if not key:
        raise HTTPException(400, "Activá las cookies para poder participar.")
    return key


# ---------------------------------------------------------------- Panel de moderación

_signer = TimestampSigner(config.SECRET_KEY, salt="cv-admin")
ADMIN_MAX_AGE = 8 * 3600


def admin_enabled() -> bool:
    return len(config.ADMIN_KEY) >= 16


def admin_login_ok(password: str) -> bool:
    return admin_enabled() and hmac.compare_digest(password.encode(), config.ADMIN_KEY.encode())


def admin_token() -> str:
    return _signer.sign(b"admin").decode()


def is_admin(request: Request) -> bool:
    token = request.cookies.get(ADMIN_COOKIE)
    if not token or not admin_enabled():
        return False
    try:
        return _signer.unsign(token, max_age=ADMIN_MAX_AGE) == b"admin"
    except (BadSignature, SignatureExpired):
        return False


def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(403, "Necesitás entrar al panel.")
