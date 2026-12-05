"""Límites de uso en memoria (sin dependencias) y detección de la IP real del visitante.

En Render hay una sola instancia y un solo proceso, así que un contador en memoria alcanza.
Si algún día se escala a varias instancias, esto pasaría a Redis o a la base de datos.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request


def _confiar_cabecera_cdn() -> bool:
    """Render pone Cloudflare delante de todos los servicios. Cloudflare escribe la IP real
    en True-Client-IP / CF-Connecting-IP y pisa lo que mande el cliente, así que ahí se puede
    confiar. X-Forwarded-For NO: Render solo le agrega datos, y el primer valor lo elige el
    visitante (se puede falsificar para saltear los límites)."""
    valor = os.getenv("CONFIAR_IP_CDN")
    if valor is not None:
        return valor.lower() == "true"
    return os.getenv("RENDER", "").lower() == "true"   # Render define RENDER=true en sus servidores


def ip_cliente(request: Request) -> str:
    if _confiar_cabecera_cdn():
        for cabecera in ("true-client-ip", "cf-connecting-ip"):
            valor = request.headers.get(cabecera, "").strip()
            if valor:
                return valor[:64]
    # Sin CDN de confianza (desarrollo local): la conexión directa. Ojo: con --proxy-headers
    # uvicorn la reemplaza por el primer X-Forwarded-For, por eso también hay un tope global.
    return request.client.host if request.client else "desconocido"


class Limitador:
    """Ventana deslizante: como mucho `maximo` acciones cada `ventana` segundos por clave,
    y además un tope global para todo el sitio (protege aunque alguien rote IPs)."""

    def __init__(self, maximo: int, ventana: float, maximo_global: int | None = None):
        self.maximo = maximo
        self.ventana = ventana
        self.maximo_global = maximo_global
        self._colas: dict[str, deque] = defaultdict(deque)
        self._global: deque = deque()
        self._lock = threading.Lock()
        self._ultima_limpieza = time.monotonic()

    def _recortar(self, cola: deque, ahora: float):
        while cola and ahora - cola[0] > self.ventana:
            cola.popleft()

    def permitir(self, clave: str) -> bool:
        ahora = time.monotonic()
        with self._lock:
            if ahora - self._ultima_limpieza > self.ventana:      # que el dict no crezca sin fin
                for k in [k for k, c in self._colas.items() if not c or ahora - c[-1] > self.ventana]:
                    del self._colas[k]
                self._ultima_limpieza = ahora
            cola = self._colas[clave]
            self._recortar(cola, ahora)
            self._recortar(self._global, ahora)
            if len(cola) >= self.maximo:
                return False
            if self.maximo_global is not None and len(self._global) >= self.maximo_global:
                return False
            cola.append(ahora)
            self._global.append(ahora)
            return True

    def bloqueado(self, clave: str) -> bool:
        """Para contar fallos: consulta sin sumar."""
        ahora = time.monotonic()
        with self._lock:
            cola = self._colas.get(clave)
            if cola is None:
                return False
            self._recortar(cola, ahora)
            return len(cola) >= self.maximo

    def registrar(self, clave: str):
        ahora = time.monotonic()
        with self._lock:
            self._colas[clave].append(ahora)

    def reiniciar(self):
        with self._lock:
            self._colas.clear()
            self._global.clear()


# Límites del sitio. Holgados para uso normal (una juntada, un grupo de amigos),
# cortos para un script que quiera llenar la base o adivinar códigos.
CREAR = Limitador(maximo=10, ventana=600, maximo_global=300)          # grupos y salas nuevas
UNIRSE = Limitador(maximo=20, ventana=60, maximo_global=600)          # entrar con código
CODIGO_FALLIDO = Limitador(maximo=20, ventana=300)                    # códigos/salas inexistentes
ESCRITURA = Limitador(maximo=120, ventana=60, maximo_global=3000)     # gastos, miembros, votos, pagos
SOC = Limitador(maximo=15, ventana=60, maximo_global=120)             # análisis del Mini-SOC

TODOS = [CREAR, UNIRSE, CODIGO_FALLIDO, ESCRITURA, SOC]


def url_publica(request: Request) -> str:
    """Base para los links de invitación y los QR. Nunca sale de la cabecera Host del pedido
    (se puede falsificar). Render define RENDER_EXTERNAL_URL; se puede pisar con URL_PUBLICA."""
    for var in ("URL_PUBLICA", "RENDER_EXTERNAL_URL"):
        valor = os.getenv(var, "").strip().rstrip("/")
        if valor.startswith(("https://", "http://")):
            return valor
    return str(request.base_url).rstrip("/")
