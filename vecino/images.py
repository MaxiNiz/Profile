"""Procesamiento de fotos subidas.

Toda foto se vuelve a codificar desde los píxeles: así se descartan los metadatos EXIF
(incluida la ubicación GPS de la casa de quien la sacó), el nombre del celular y cualquier
contenido extra escondido en el archivo. El navegador ya la comprime, pero no se confía en eso.
"""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # evita "bombas" de descompresión

MAX_SIDE = 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}  # MPO: JPEG de algunas cámaras de celular


class InvalidImage(ValueError):
    pass


def process_upload(data: bytes) -> bytes:
    """Valida la imagen y devuelve un JPEG limpio, orientado y de hasta MAX_SIDE px."""
    try:
        with Image.open(BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise InvalidImage("Formato no soportado. Subí una foto JPG, PNG o WebP.")
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)  # respeta la orientación antes de tirar el EXIF
        img = img.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidImage("No pudimos leer la foto. Probá con otra.") from exc

    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    clean = Image.new("RGB", img.size)
    clean.paste(img)  # imagen nueva: sin info, sin perfil ni metadatos heredados
    out = BytesIO()
    clean.save(out, "JPEG", quality=78, progressive=True)
    return out.getvalue()
