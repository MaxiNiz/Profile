"""Tarjetas para compartir (1200x630, la vista previa de WhatsApp, Facebook, X).

Estética de cartel vial: amarillo, borde negro, Overpass (tipografía inspirada en la señalización de rutas).
"""

from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from vecino.categories import CATEGORIES

FONTS = Path(__file__).resolve().parent / "fonts"
YELLOW = "#FFC400"
ASPHALT = "#1F2226"
WHITE = "#FFFFFF"
GREEN = "#1F9D55"
W, H = 1200, 630


def font(weight: int, size: int) -> ImageFont.FreeTypeFont:
    name = "Overpass_900Black.ttf" if weight >= 900 else "Overpass_800ExtraBold.ttf"
    return ImageFont.truetype(str(FONTS / name), size)


def days_open(report: dict, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    end = report.get("resolved_at") if report.get("status") == "resuelto" else now
    created = report["created_at"]
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    return max(0, (end - created).days)


def _wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if f.getlength(test) <= width:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def _mark(d: ImageDraw.ImageDraw, x: float, y: float, size: float, bubble=YELLOW, ink=ASPHALT) -> None:
    """Logo de Che Vecino: globo de diálogo con un pin adentro (mismo dibujo que el ícono de la app)."""
    u = size / 32
    P = lambda px, py: (x + px * u, y + py * u)  # noqa: E731
    d.rounded_rectangle([*P(2, 3), *P(30, 25)], radius=4 * u, fill=bubble)
    d.polygon([P(7, 24), P(5.3, 30), P(13, 24.5)], fill=bubble)
    cx, cy, r = 16, 12, 5.4
    d.ellipse([*P(cx - r, cy - r), *P(cx + r, cy + r)], fill=ink)
    d.polygon([P(cx - 4.6, cy + 2.8), P(cx, 21.2), P(cx + 4.6, cy + 2.8)], fill=ink)
    d.ellipse([*P(cx - 2.2, cy - 2.2), *P(cx + 2.2, cy + 2.2)], fill=bubble)


@lru_cache(maxsize=256)
def _render(key: tuple, photo: bytes | None, host: str) -> bytes:
    r = dict(key)
    cat = CATEGORIES.get(r["category"], CATEGORIES["otro"])
    resolved = r["status"] == "resuelto"
    img = Image.new("RGB", (W, H), ASPHALT)
    d = ImageDraw.Draw(img)

    # Foto a la izquierda (o franja con el color del problema)
    photo_w = 560
    if photo:
        try:
            ph = Image.open(BytesIO(photo)).convert("RGB")
            ph = ImageOps.fit(ph, (photo_w, H), Image.LANCZOS)
            img.paste(ph, (0, 0))
        except Exception:
            photo = None
    if not photo:
        d.rectangle([0, 0, photo_w, H], fill=cat["color"])
        _mark(d, photo_w / 2 - 110, 110, 220, bubble=WHITE, ink=cat["color"])
        d.text((photo_w / 2, 430), "Che, Vecino", font=font(900, 78), fill=WHITE, anchor="mm")
    else:
        # Marca chica sobre la foto, abajo a la izquierda
        d.rounded_rectangle([24, H - 92, 300, H - 24], radius=16, fill=ASPHALT)
        _mark(d, 36, H - 86, 56)
        d.text((104, H - 58), "Che, Vecino", font=font(900, 34), fill=YELLOW, anchor="lm")

    # Cartel
    x0, y0, x1, y1 = photo_w + 40, 40, W - 40, H - 40
    d.rounded_rectangle([x0, y0, x1, y1], radius=28, fill=GREEN if resolved else YELLOW,
                        outline=ASPHALT, width=0)
    d.rounded_rectangle([x0 + 12, y0 + 12, x1 - 12, y1 - 12], radius=20, outline=ASPHALT, width=7)
    ink = WHITE if resolved else ASPHALT
    cx = (x0 + x1) / 2
    d.text((cx, y0 + 78), cat["name"].upper(), font=font(800, 34 if len(cat["name"]) < 18 else 28),
           fill=ink, anchor="mm")
    days = r["days"]
    if resolved:
        d.text((cx, y0 + 215), "RESUELTO", font=font(900, 92), fill=ink, anchor="mm")
        d.text((cx, y0 + 315), f"después de {days} día{'s' if days != 1 else ''}", font=font(800, 40),
               fill=ink, anchor="mm")
    else:
        d.text((cx, y0 + 225), str(days), font=font(900, 190 if days < 1000 else 150), fill=ink, anchor="mm")
        d.text((cx, y0 + 345), f"día{'s' if days != 1 else ''} sin resolver", font=font(800, 44),
               fill=ink, anchor="mm")
    vecinos = r["me_too"]
    verb = ("lo reclamaron" if vecinos != 1 else "lo reclamó") if resolved else (
        "lo reclaman" if vecinos != 1 else "lo reclama")
    line = f"{vecinos} vecino{'s' if vecinos != 1 else ''} {verb}"
    d.text((cx, y0 + 405), line, font=font(800, 32), fill=ink, anchor="mm")
    d.line([(x0 + 50, y1 - 118), (x1 - 50, y1 - 118)], fill=ink, width=3)
    invite = "Reclamar sirve. Reportá en tu barrio" if resolved else "¿A vos también te pasa?"
    d.text((cx, y1 - 82), invite, font=font(800, 28), fill=ink, anchor="mm")
    d.text((cx, y1 - 44), host, font=font(800, 24), fill=ink, anchor="mm")

    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def report_card(report: dict, photo: bytes | None, host: str) -> bytes:
    key = (("id", report["id"]), ("category", report["category"]), ("status", report["status"]),
           ("days", days_open(report)), ("me_too", report["me_too"]))
    return _render(key, photo, host)


@lru_cache(maxsize=128)
def _render_birthday(key: tuple, photo: bytes | None, host: str) -> bytes:
    r = dict(key)
    cat = CATEGORIES.get(r["category"], CATEGORIES["otro"])
    img = Image.new("RGB", (W, H), ASPHALT)
    d = ImageDraw.Draw(img)
    photo_w = 520
    if photo:
        try:
            ph = ImageOps.fit(Image.open(BytesIO(photo)).convert("RGB"), (photo_w, H), Image.LANCZOS)
            img.paste(ph, (0, 0))
        except Exception:
            photo = None
    if not photo:
        d.rectangle([0, 0, photo_w, H], fill=cat["color"])
        _mark(d, photo_w / 2 - 100, 150, 200, bubble=WHITE, ink=cat["color"])

    # Torta: base, cobertura y velas (una por cada 'mes' simbólico, máximo 5)
    cx = photo_w + (W - photo_w) / 2
    top = 70
    d.text((cx, top + 10), "¡FELIZ CUMPLE!", font=font(900, 64), fill=YELLOW, anchor="mm")
    cake_w, cake_h, base_y = 300, 120, top + 290
    x0 = cx - cake_w / 2
    d.rounded_rectangle([x0, base_y - cake_h, x0 + cake_w, base_y], radius=18, fill=YELLOW)
    d.rounded_rectangle([x0 - 10, base_y - cake_h - 14, x0 + cake_w + 10, base_y - cake_h + 22], radius=14, fill=WHITE)
    for i in range(5):
        vx = x0 + 40 + i * 55
        d.rounded_rectangle([vx, base_y - cake_h - 64, vx + 12, base_y - cake_h - 14], radius=4, fill=WHITE)
        d.ellipse([vx - 2, base_y - cake_h - 88, vx + 14, base_y - cake_h - 64], fill="#FF8A00")
    d.text((cx, base_y - cake_h / 2 + 8), str(r["m"]), font=font(900, 86), fill=ASPHALT, anchor="mm")
    d.text((cx, base_y + 48), f"días sin arreglo: {cat['name'].lower()}", font=font(800, 34 if len(cat["name"]) < 16 else 28),
           fill=WHITE, anchor="mm")
    vecinos = r["me_too"]
    d.text((cx, base_y + 100), f"{vecinos} vecino{'s' if vecinos != 1 else ''} lo reclama{'n' if vecinos != 1 else ''}",
           font=font(800, 30), fill="#C9CDD2", anchor="mm")
    d.text((cx, H - 70), "¿A vos también te pasa? Sumate en Che, Vecino", font=font(800, 26), fill=YELLOW, anchor="mm")
    d.text((cx, H - 34), host, font=font(800, 22), fill="#C9CDD2", anchor="mm")
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def birthday_card(report: dict, photo: bytes | None, host: str, milestone: int) -> bytes:
    key = (("id", report["id"]), ("category", report["category"]), ("m", milestone), ("me_too", report["me_too"]))
    return _render_birthday(key, photo, host)
