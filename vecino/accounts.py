"""Cuentas de Che Vecino: apodo y contraseña, sin mail ni teléfono.

- La contraseña se guarda con scrypt (sal aleatoria por usuario); nunca en texto.
- La sesión es una cookie firmada (itsdangerous) con el id del usuario y una huella del hash de la contraseña:
  si se cambia la contraseña, las sesiones anteriores dejan de valer.
- Mirar, votar "a mí también" y reportar siguen sin cuenta. La cuenta hace falta para comentar, seguir
  una zona y anotar el número del reclamo oficial: así hay alguien responsable de lo que se escribe.
"""

import base64
import hashlib
import hmac
import re
import secrets
import unicodedata

from fastapi import HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from vecino import cache, config, db, moderation

USER_COOKIE = "cv_user"
USER_MAX_AGE = 60 * 60 * 24 * 60  # 60 días

_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
_serializer = URLSafeTimedSerializer(config.SECRET_KEY, salt="cv-user")

USERNAME_RE = re.compile(r"^[A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ_.]{3,20}$")
RESERVED = {"admin", "administrador", "moderador", "chevecino", "che_vecino", "municipalidad", "intendente",
            "gobierno", "soporte", "oficial", "sameep", "secheep"}


class AccountError(ValueError):
    pass


# ---------------------------------------------------------------- Contraseñas

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, digest_b64 = stored.split("$")
        salt, digest = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    test = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(test, digest)


def _fingerprint(pass_hash: str) -> str:
    return hashlib.sha256(pass_hash.encode()).hexdigest()[:12]


# ---------------------------------------------------------------- Validación

def clean_username(raw: str) -> str:
    name = unicodedata.normalize("NFC", (raw or "").strip())
    if not USERNAME_RE.match(name):
        raise AccountError("El apodo tiene que tener entre 3 y 20 letras, números, puntos o guiones bajos (sin espacios).")
    plain = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    if plain.strip("._") in RESERVED or not moderation.is_clean(name):
        raise AccountError("Elegí otro apodo.")
    return name


def check_new_password(password: str, username: str) -> None:
    if len(password) < 8:
        raise AccountError("La contraseña tiene que tener al menos 8 caracteres.")
    if len(password) > 128:
        raise AccountError("La contraseña es demasiado larga.")
    if password.lower() == username.lower() or password.lower() in {"12345678", "123456789", "password", "contraseña"}:
        raise AccountError("Elegí una contraseña más difícil de adivinar.")


# ---------------------------------------------------------------- Registro y sesión

def register(username: str, password: str) -> dict:
    name = clean_username(username)
    check_new_password(password, name)
    user = db.create_user(secrets.token_urlsafe(12), name, hash_password(password))
    if not user:
        raise AccountError("Ese apodo ya está en uso. Probá con otro.")
    return user


def authenticate(username: str, password: str) -> dict | None:
    user = db.get_user_by_name((username or "").strip())
    if not user:
        hash_password(password or "x")  # mismo tiempo de respuesta exista o no el apodo
        return None
    if not check_password(password or "", user["pass_hash"]):
        return None
    return user


def session_token(user: dict) -> str:
    return _serializer.dumps({"u": user["id"], "f": _fingerprint(user["pass_hash"])})


def set_session(response, request: Request, user: dict) -> None:
    response.set_cookie(USER_COOKIE, session_token(user), max_age=USER_MAX_AGE, httponly=True, samesite="lax",
                        secure=config.IS_PROD, path=request.scope.get("root_path", "") or "/")


def clear_session(response, request: Request) -> None:
    response.delete_cookie(USER_COOKIE, path=request.scope.get("root_path", "") or "/")


def current_user(request: Request) -> dict | None:
    if "cv_user" in request.state.__dict__:
        return request.state.cv_user
    user = None
    token = request.cookies.get(USER_COOKIE)
    if token:
        try:
            data = _serializer.loads(token, max_age=USER_MAX_AGE)
            uid = str(data.get("u", ""))[:40]
            found = cache.get(f"u:{uid}:row", 30, lambda: db.get_user(uid))
            if found and not found["banned"] and data.get("f") == _fingerprint(found["pass_hash"]):
                user = found
        except (BadSignature, SignatureExpired):
            user = None
    request.state.cv_user = user
    return user


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(401, "Entrá con tu cuenta para hacer esto.")
    return user
