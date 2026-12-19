"""QR en SVG (sin servicios externos ni dependencias de imagen) para abrir la app en el celular."""
import io

import qrcode
import qrcode.image.svg


def svg(text: str) -> bytes:
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathFillImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()
