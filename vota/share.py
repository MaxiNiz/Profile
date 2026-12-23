"""Imágenes para compartir resultados en redes.

- "og": 1200x630, la vista previa que muestran WhatsApp, Facebook, X, Telegram y LinkedIn.
- "story": 1080x1920, para historias de Instagram, WhatsApp o Facebook.

El diseño sigue la estética de la web: papel de boleta, tinta azul y un sello rojo con el nivel.
"""

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFont

from vota.data.questions import CATEGORIES

FONTS = Path(__file__).resolve().parent / "static" / "fonts"
PAPER = "#F4F6F8"
INK = "#13294B"
LINE = "#C9D2DC"
STAMP = "#B3261E"
SOL = "#F5C518"
MUTED = "#55657A"

SIZES = {"og": (1200, 630), "story": (1080, 1920)}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    files = {
        "display": "BricolageGrotesque_800ExtraBold.ttf",
        "display-semi": "BricolageGrotesque_600SemiBold.ttf",
        "body": "PublicSans_400Regular.ttf",
        "body-bold": "PublicSans_700Bold.ttf",
    }
    return ImageFont.truetype(str(FONTS / files[name]), size)


def footer(d: ImageDraw.ImageDraw, y: int, left: str, right: str, x0: int, x1: int,
           left_font: tuple[str, int], right_font: tuple[str, int], left_fill, right_fill) -> None:
    """Texto a la izquierda y dirección a la derecha en la misma línea, sin que se pisen:
    si no entran, achica el de la izquierda y, como último recurso, lo corta con '…'."""
    rf = font(*right_font)
    room = (x1 - x0) - rf.getlength(right) - 40
    name, size = left_font
    lf = font(name, size)
    while lf.getlength(left) > room and size > 20:
        size -= 1
        lf = font(name, size)
    while lf.getlength(left) > room and len(left) > 4:
        left = left[:-2].rstrip() + "…"
    d.text((x0, y), left, font=lf, fill=left_fill, anchor="lm")
    d.text((x1, y), right, font=rf, fill=right_fill, anchor="rm")


def level_for(correct: int, total: int) -> str:
    pct = correct * 100 / total if total else 0
    if pct >= 80:
        return "Ciudadano experto"
    if pct >= 50:
        return "En formación"
    return "Recién arranca"


def title_for(r: dict) -> str:
    if r["mode"] == "liga":
        return "Liga semanal: gobiernos y partidos"
    if r["mode"] == "desafio":
        return "Desafío de política"
    if r["mode"] == "decide":
        return "¿Quién decide? Municipio, provincia o Nación"
    if r["mode"] == "diaria":
        return "Pregunta del día"
    cat = CATEGORIES.get(r.get("category") or "", "Todos los temas")
    return f"Trivia: {cat}"


def invite_for(r: dict) -> str:
    if r["mode"] in ("desafio", "liga"):
        return "¿Me superás?"
    if r["mode"] == "decide":
        return "¿Sabés a quién reclamarle cada cosa?"
    return "¿Cuánto sabés vos?"


def share_text(r: dict) -> str:
    if r["mode"] == "liga":
        return (f"Hice {r['points']} puntos ({r['correct']}/{r['total']}) en la Liga semanal de Votá Informado: "
                f"¿quién hizo qué en cada gobierno? ¿Me superás?")
    if r["mode"] == "desafio":
        return (f"Hice {r['points']} puntos ({r['correct']}/{r['total']}) en el desafío de política "
                f"de Votá Informado. ¿Me superás?")
    if r["mode"] == "decide":
        return f"Acerté {r['correct']}/{r['total']} en ¿Quién decide? ¿Sabés a quién reclamarle cada cosa?"
    return f"Saqué {r['correct']}/{r['total']} en la trivia de Votá Informado. ¿Cuánto sabés vos?"


def share_targets(url: str, text: str) -> dict:
    u, t = quote(url, safe=""), quote(text, safe="")
    return {
        "whatsapp": f"https://wa.me/?text={quote(text + ' ' + url, safe='')}",
        "x": f"https://x.com/intent/tweet?text={t}&url={u}",
        "facebook": f"https://www.facebook.com/sharer/sharer.php?u={u}",
        "telegram": f"https://t.me/share/url?url={u}&text={t}",
        "linkedin": f"https://www.linkedin.com/sharing/share-offsite/?url={u}",
    }


def _wordmark(d: ImageDraw.ImageDraw, x: int, y: int, scale: float) -> None:
    box = int(44 * scale)
    d.rounded_rectangle([x, y, x + box, y + box], radius=int(6 * scale), outline=INK, width=int(5 * scale))
    # tilde dentro del casillero
    d.line([(x + box * .22, y + box * .52), (x + box * .43, y + box * .74), (x + box * .80, y + box * .27)],
           fill=STAMP, width=int(7 * scale), joint="curve")
    d.text((x + box + int(16 * scale), y + box / 2), "Votá Informado", font=font("display", int(40 * scale)),
           fill=INK, anchor="lm")


def _stamp(text: str, scale: float) -> Image.Image:
    f = font("display", int(46 * scale))
    tw = int(f.getlength(text.upper()))
    pad_x, pad_y = int(34 * scale), int(22 * scale)
    w, h = tw + pad_x * 2, int(46 * scale) + pad_y * 2
    img = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([10, 10, 10 + w, 10 + h], radius=int(12 * scale), outline=STAMP, width=int(7 * scale))
    inset = int(13 * scale)
    d.rounded_rectangle([10 + inset, 10 + inset, 10 + w - inset, 10 + h - inset], radius=int(6 * scale),
                        outline=STAMP, width=max(2, int(2 * scale)))
    d.text((10 + w / 2, 10 + h / 2), text.upper(), font=f, fill=STAMP, anchor="mm")
    return img.rotate(-7, expand=True, resample=Image.BICUBIC)


def _ballot_rows(d: ImageDraw.ImageDraw, x: int, y: int, w: int, correct: int, total: int, scale: float) -> int:
    """Fila de casilleros: uno por pregunta, tildados los aciertos."""
    cell = int(min(56 * scale, (w - (total - 1) * 12 * scale) / total))
    gap = int(12 * scale)
    for i in range(total):
        cx = x + i * (cell + gap)
        d.rounded_rectangle([cx, y, cx + cell, y + cell], radius=int(5 * scale), outline=INK,
                            width=max(3, int(3 * scale)), fill=SOL if i < correct else None)
        if i < correct:
            d.line([(cx + cell * .22, cy := y + cell * .52), (cx + cell * .43, y + cell * .74),
                    (cx + cell * .80, y + cell * .27)], fill=INK, width=max(4, int(5 * scale)), joint="curve")
    return y + cell


@lru_cache(maxsize=512)
def _render_cached(key: tuple, fmt: str, host: str) -> bytes:
    r = dict(key)
    W, H = SIZES[fmt]
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)

    if fmt == "og":
        s, m = 1.0, 70
        d.rectangle([0, 0, W, 14], fill=INK)
        _wordmark(d, m, 62, 1.0)
        d.text((m, 168), title_for(r), font=font("display-semi", 38), fill=INK)
        score = f"{r['correct']}/{r['total']}"
        d.text((m - 6, 205), score, font=font("display", 210), fill=INK)
        row_y = _ballot_rows(d, m, 452, 640, r["correct"], r["total"], 0.85)
        d.line([(m, H - 92), (W - m, H - 92)], fill=LINE, width=2)
        footer(d, H - 50, invite_for(r), host, m, W - m, ("body-bold", 32), ("body", 28), INK, MUTED)
        stamp = _stamp(level_for(r["correct"], r["total"]), 1.0)
        img.paste(stamp, (W - m - stamp.width + 10, 210), stamp)
        if r["mode"] in ("desafio", "liga"):
            d.text((W - m, 470), f"{r['points']} puntos", font=font("display", 52), fill=INK, anchor="rm")
        if r.get("alias"):
            d.text((W - m, 168), r["alias"], font=font("body-bold", 32), fill=MUTED, anchor="ra")
    else:
        s, m = 1.6, 90
        d.rectangle([0, 0, W, 22], fill=INK)
        _wordmark(d, m, 150, 1.6)
        y = 360
        for line in _wrap(title_for(r), font("display-semi", 58), W - 2 * m):
            d.text((m, y), line, font=font("display-semi", 58), fill=INK)
            y += 72
        if r.get("alias"):
            d.text((m, y + 10), r["alias"], font=font("body-bold", 46), fill=MUTED)
            y += 70
        d.text((m - 10, y + 40), f"{r['correct']}/{r['total']}", font=font("display", 330), fill=INK)
        y = _ballot_rows(d, m, y + 470, W - 2 * m, r["correct"], r["total"], 1.4)
        if r["mode"] in ("desafio", "liga"):
            d.text((m, y + 40), f"{r['points']} puntos", font=font("display", 80), fill=INK)
            y += 130
        stamp = _stamp(level_for(r["correct"], r["total"]), 1.5)
        img.paste(stamp, ((W - stamp.width) // 2, y + 120), stamp)
        inv_font = font("display", 72)
        lines = _wrap(invite_for(r), inv_font, W - 2 * m)
        fy = H - 150 - len(lines) * 86
        d.line([(m, fy - 50), (W - m, fy - 50)], fill=LINE, width=3)
        for line in lines:
            d.text((m, fy), line, font=inv_font, fill=INK)
            fy += 86
        d.text((m, H - 120), host, font=font("body", 42), fill=MUTED)

    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def _wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if f.getlength(test) <= width:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render(result: dict, fmt: str, host: str) -> bytes:
    keys = ("id", "mode", "category", "correct", "total", "points", "alias")
    return _render_cached(tuple((k, result.get(k)) for k in keys), fmt, host)


@lru_cache(maxsize=32)
def champion_card(alias: str, points: int, correct: int, total: int, week: str, host: str) -> bytes:
    """Tarjeta del campeón de la liga semanal (1200x630)."""
    W, H = SIZES["og"]
    img = Image.new("RGB", (W, H), INK)
    d = ImageDraw.Draw(img)
    m = 70
    d.text((m, 70), "Votá Informado", font=font("display", 40), fill="#FFFFFF")
    d.text((m, 128), f"Liga semanal · {week}", font=font("body-bold", 30), fill="#9FB4D0")
    d.text((m, 210), "CAMPEÓN", font=font("display", 120), fill=SOL)
    f = font("display", 84)
    name, room = alias, W - 2 * m - 380          # deja lugar al trofeo
    while f.getlength(name) > room and len(name) > 3:
        name = name[:-2] + "…"
    d.text((m, 340), name, font=f, fill="#FFFFFF")
    d.text((m, 455), f"{points} puntos · {correct}/{total} correctas", font=font("display-semi", 44), fill="#DCE6F3")
    d.line([(m, H - 92), (W - m, H - 92)], fill="#2A4A78", width=2)
    footer(d, H - 50, "¿Le ganás? Jugá la liga de esta semana", host, m, W - m, ("body-bold", 30), ("body", 26),
           SOL, "#9FB4D0")
    # trofeo simple
    cx, cy = W - 230, 300
    d.pieslice([cx - 110, cy - 150, cx + 110, cy + 70], 0, 180, fill=SOL)
    d.rectangle([cx - 110, cy - 40, cx + 110, cy - 40 + 2], fill=SOL)
    d.rectangle([cx - 18, cy + 70, cx + 18, cy + 130], fill=SOL)
    d.rounded_rectangle([cx - 80, cy + 128, cx + 80, cy + 160], radius=8, fill=SOL)
    d.arc([cx - 160, cy - 40, cx - 70, cy + 40], 90, 270, fill=SOL, width=14)
    d.arc([cx + 70, cy - 40, cx + 160, cy + 40], 270, 90, fill=SOL, width=14)
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
