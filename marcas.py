"""Íconos de las redes sociales para los botones de compartir.

Los íconos NO vienen en el repo: cada marca publica los suyos con sus reglas de uso. Bajalos de sus páginas
oficiales (ver marcas/LEEME.md) y guardalos en la carpeta marcas/ con estos nombres:
    whatsapp.svg  instagram.svg  facebook.svg  x.svg  telegram.svg  linkedin.svg
(también sirven .png). Si un archivo no está, el botón se muestra igual con el nombre y el color de la red.
"""
from __future__ import annotations

from pathlib import Path

from markupsafe import Markup, escape

DIR = Path(__file__).resolve().parent / "marcas"
NAMES = ("whatsapp", "instagram", "facebook", "x", "telegram", "linkedin")
URL_PREFIX = "/marcas"


def _find() -> dict[str, str]:
    found = {}
    for n in NAMES:
        for ext in ("svg", "png", "webp"):
            if (DIR / f"{n}.{ext}").is_file():
                found[n] = f"{URL_PREFIX}/{n}.{ext}"
                break
    return found


ICONS = _find()


def icon(name: str) -> Markup:
    url = ICONS.get(name)
    if not url:
        return Markup("")
    return Markup(f'<img class="sh-ico" src="{escape(url)}" alt="" width="20" height="20" loading="lazy">')


def install(templates) -> None:
    templates.env.globals["marca"] = icon
