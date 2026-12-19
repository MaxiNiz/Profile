"""Códigos QR en SVG para compartir links de invitación (sin servicios externos)."""
import io
import logging

from fastapi.responses import Response

logger = logging.getLogger("profile.qr")


def qr_svg(texto: str) -> Response:
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        logger.error("Falta la librería qrcode: corré  pip install -r app/requirements.txt")
        return Response(status_code=503)

    img = qrcode.make(texto, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return Response(buf.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})
