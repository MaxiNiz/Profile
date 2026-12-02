"""Rutas del Mini-SOC. Los logs se procesan en memoria y no se guardan en ningún lado."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, PlainTextResponse

from . import enrich
from .analyzer import analizar
from ..templating import render

router = APIRouter()

MAX_BYTES = 2 * 1024 * 1024        # 2 MB por análisis
RATE_LIMIT = 15                    # análisis por minuto por IP
SAMPLES_DIR = Path(__file__).parent / "samples"
EJEMPLOS = {"auth": "auth.log", "access": "access.log"}

_peticiones: dict[str, deque] = defaultdict(deque)


def _limite_superado(cliente: str) -> bool:
    ahora = time.time()
    cola = _peticiones[cliente]
    while cola and ahora - cola[0] > 60:
        cola.popleft()
    if len(cola) >= RATE_LIMIT:
        return True
    cola.append(ahora)
    return False


def _error(request: Request, mensaje: str, status: int = 400):
    return render(request, "soc/_error.html", {"mensaje": mensaje}, status)


@router.get("/soc", response_class=HTMLResponse)
async def soc_home(request: Request):
    return render(request, "soc/index.html", {"fuentes": enrich.fuentes_configuradas(),
        "max_mb": MAX_BYTES // (1024 * 1024),
    })


@router.get("/soc/ejemplo/{nombre}", response_class=PlainTextResponse)
async def soc_ejemplo(nombre: str):
    archivo = EJEMPLOS.get(nombre)  # lista blanca: nada de rutas armadas con input del usuario
    if not archivo:
        return PlainTextResponse("No existe", status_code=404)
    return PlainTextResponse((SAMPLES_DIR / archivo).read_text(encoding="utf-8"),
                             headers={"Content-Disposition": f'inline; filename="{archivo}"'})


@router.post("/soc/analizar", response_class=HTMLResponse)
async def soc_analizar(
    request: Request,
    archivo: UploadFile | None = File(None),
    texto: str = Form(""),
    ejemplo: str = Form(""),
):
    cliente = request.client.host if request.client else "desconocido"
    if _limite_superado(cliente):
        return _error(request, "Demasiados análisis seguidos. Esperá un minuto y probá de nuevo.", 429)

    if ejemplo:
        if ejemplo not in EJEMPLOS:
            return _error(request, "Ejemplo inválido.")
        contenido = (SAMPLES_DIR / EJEMPLOS[ejemplo]).read_text(encoding="utf-8")
    elif archivo is not None and archivo.filename:
        datos = await archivo.read(MAX_BYTES + 1)
        if len(datos) > MAX_BYTES:
            return _error(request, f"El archivo supera el máximo de {MAX_BYTES // (1024 * 1024)} MB.", 413)
        if b"\x00" in datos[:4096]:
            return _error(request, "El archivo parece binario. Subí un log de texto plano.")
        contenido = datos.decode("utf-8", errors="replace")
    elif texto.strip():
        if len(texto.encode("utf-8")) > MAX_BYTES:
            return _error(request, "El texto pegado es demasiado largo.", 413)
        contenido = texto
    else:
        return _error(request, "Subí un archivo, pegá líneas de log o elegí un ejemplo.")

    resultado = await analizar(contenido)
    if resultado.formato == "desconocido":
        return _error(request, "No encontré eventos analizables: el texto no tiene un formato de log conocido ni "
                               "direcciones IP. Se soportan auth.log de Linux, access logs de Apache/Nginx, "
                               "logs de Uvicorn/Gunicorn y cualquier log con IPs.")

    return render(request, "soc/_resultado.html", {"r": resultado,
        "es_ejemplo": bool(ejemplo),
        "max_barra": max((t[1] for t in resultado.timeline), default=1) or 1,
    })
