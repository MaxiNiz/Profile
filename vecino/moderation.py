"""Filtro básico de comentarios y apodos.

No reemplaza a la moderación humana: frena insultos frecuentes y datos personales (teléfonos, mails, DNI)
antes de publicarlos. Lo demás se resuelve con las denuncias de los vecinos y el panel de moderación.
"""

import re
import unicodedata

# Insultos y agresiones frecuentes en Argentina.
# Palabras enteras (con plural): así "forrado" o "putativo" no se confunden con un insulto.
_BAD_WORDS = ["boludo", "boluda", "forro", "forra", "hdp", "puto", "puta", "trolo", "garca", "idiota", "imbecil",
              "pajero", "pajera", "sorete"]
# Comienzos de palabra (cubren variantes: pelotudo, pelotuda, pelotudez...).
_BAD_STEMS = ["pelotud", "conchud", "mogolic", "tarad", "cornud", "hijo de puta", "hija de puta", "la concha",
              "concha de", "negro de mierda", "negros de mierda", "villero de mierda", "te voy a matar", "los voy a matar", "ojala se muera", "ojala te mueras"]

_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

PHONE_RE = re.compile(r"(?:\+?54[\s-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{4}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
DNI_RE = re.compile(r"\bdni\D{0,6}\d", re.IGNORECASE)


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    t = t.translate(_LEET)
    t = re.sub(r"(.)\1{2,}", r"\1", t)  # "boluuudo" -> "boludo"
    return re.sub(r"[^a-z\s]", " ", t)


def is_clean(text: str) -> bool:
    t = " " + " ".join(_normalize(text).split()) + " "
    if any(f" {w} " in t or f" {w}s " in t or f" {w}es " in t for w in _BAD_WORDS):
        return False
    return not any(f" {w}" in t for w in _BAD_STEMS)


def has_personal_data(text: str) -> bool:
    return bool(EMAIL_RE.search(text) or PHONE_RE.search(text) or DNI_RE.search(text))


def check_comment(text: str) -> str:
    """Devuelve el comentario limpio o levanta ValueError con un mensaje para el vecino."""
    body = " ".join((text or "").split())
    if len(body) < 2:
        raise ValueError("El comentario está vacío.")
    if len(body) > 500:
        raise ValueError("El comentario es muy largo (máximo 500 caracteres).")
    if not is_clean(body):
        raise ValueError("Tu comentario tiene palabras que no publicamos. Contalo sin insultos: así suma más.")
    if has_personal_data(body):
        raise ValueError("No publiques teléfonos, mails ni DNI, tuyos ni de otras personas.")
    return body
