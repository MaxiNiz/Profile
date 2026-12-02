"""Enriquecimiento de IPs con threat intelligence gratuita.

- AbuseIPDB (plan gratis: 1.000 consultas/día)  -> variable ABUSEIPDB_API_KEY
- VirusTotal (API pública: 500/día, 4/min)      -> variable VIRUSTOTAL_API_KEY

Las dos son opcionales: sin claves, el análisis funciona igual y solo se omite este paso.
Los resultados se cachean en memoria 24 h para no gastar cuota con IPs repetidas.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import time
from dataclasses import dataclass, field
from typing import Optional

import httpx

CACHE_TTL = 24 * 3600
MAX_IPS_POR_ANALISIS = 10
TIMEOUT = httpx.Timeout(8.0)

_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_vt_lock = asyncio.Lock()
_vt_ultimas: list[float] = []


@dataclass
class Reputacion:
    ip: str
    privada: bool = False
    abuse_score: Optional[int] = None
    abuse_reportes: Optional[int] = None
    pais: Optional[str] = None
    isp: Optional[str] = None
    uso: Optional[str] = None
    vt_maliciosos: Optional[int] = None
    vt_sospechosos: Optional[int] = None
    vt_total: Optional[int] = None
    errores: list[str] = field(default_factory=list)

    @property
    def veredicto(self) -> str:
        if self.privada:
            return "interna/reservada"
        if (self.abuse_score or 0) >= 75 or (self.vt_maliciosos or 0) >= 3:
            return "maliciosa"
        if (self.abuse_score or 0) >= 25 or (self.vt_maliciosos or 0) >= 1 or (self.vt_sospechosos or 0) >= 2:
            return "sospechosa"
        if self.abuse_score is None and self.vt_maliciosos is None:
            return "sin datos"
        return "sin reportes"


def es_privada(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True  # no es una IP válida: no se consulta afuera
    return addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local or addr.is_multicast


def _cache_get(fuente: str, ip: str) -> Optional[dict]:
    item = _cache.get((fuente, ip))
    if item and time.time() - item[0] < CACHE_TTL:
        return item[1]
    return None


def _cache_set(fuente: str, ip: str, data: dict):
    _cache[(fuente, ip)] = (time.time(), data)


async def _abuseipdb(client: httpx.AsyncClient, ip: str, clave: str) -> dict:
    if (c := _cache_get("abuse", ip)) is not None:
        return c
    r = await client.get("https://api.abuseipdb.com/api/v2/check",
                         params={"ipAddress": ip, "maxAgeInDays": 90},
                         headers={"Key": clave, "Accept": "application/json"})
    r.raise_for_status()
    data = r.json().get("data", {})
    _cache_set("abuse", ip, data)
    return data


async def _esperar_cupo_vt():
    """La API pública de VirusTotal permite 4 consultas por minuto."""
    async with _vt_lock:
        ahora = time.time()
        _vt_ultimas[:] = [t for t in _vt_ultimas if ahora - t < 60]
        if len(_vt_ultimas) >= 4:
            raise RuntimeError("límite de 4/min de VirusTotal alcanzado")
        _vt_ultimas.append(ahora)


async def _virustotal(client: httpx.AsyncClient, ip: str, clave: str) -> dict:
    if (c := _cache_get("vt", ip)) is not None:
        return c
    await _esperar_cupo_vt()
    r = await client.get(f"https://www.virustotal.com/api/v3/ip_addresses/{ip}", headers={"x-apikey": clave})
    r.raise_for_status()
    stats = r.json().get("data", {}).get("attributes", {}).get("last_analysis_stats", {})
    _cache_set("vt", ip, stats)
    return stats


async def _enriquecer_ip(client: httpx.AsyncClient, ip: str, abuse_key: str, vt_key: str) -> Reputacion:
    rep = Reputacion(ip=ip, privada=es_privada(ip))
    if rep.privada:
        return rep
    if abuse_key:
        try:
            d = await _abuseipdb(client, ip, abuse_key)
            rep.abuse_score = d.get("abuseConfidenceScore")
            rep.abuse_reportes = d.get("totalReports")
            rep.pais = d.get("countryCode")
            rep.isp = d.get("isp")
            rep.uso = d.get("usageType")
        except Exception as exc:  # una API caída no debe romper el análisis
            rep.errores.append(f"AbuseIPDB: {type(exc).__name__}")
    if vt_key:
        try:
            s = await _virustotal(client, ip, vt_key)
            rep.vt_maliciosos = s.get("malicious", 0)
            rep.vt_sospechosos = s.get("suspicious", 0)
            rep.vt_total = sum(v for v in s.values() if isinstance(v, int))
        except Exception as exc:
            rep.errores.append(f"VirusTotal: {exc}" if isinstance(exc, RuntimeError) else f"VirusTotal: {type(exc).__name__}")
    return rep


def fuentes_configuradas() -> list[str]:
    fuentes = []
    if os.getenv("ABUSEIPDB_API_KEY"):
        fuentes.append("AbuseIPDB")
    if os.getenv("VIRUSTOTAL_API_KEY"):
        fuentes.append("VirusTotal")
    return fuentes


async def enriquecer(ips: list[str]) -> dict[str, Reputacion]:
    """Enriquece hasta MAX_IPS_POR_ANALISIS IPs (en el orden recibido, de mayor a menor riesgo)."""
    abuse_key = os.getenv("ABUSEIPDB_API_KEY", "")
    vt_key = os.getenv("VIRUSTOTAL_API_KEY", "")
    ips = ips[:MAX_IPS_POR_ANALISIS]
    if not ips:
        return {}
    if not abuse_key and not vt_key:
        return {ip: Reputacion(ip=ip, privada=es_privada(ip)) for ip in ips}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resultados = await asyncio.gather(*(_enriquecer_ip(client, ip, abuse_key, vt_key) for ip in ips))
    return {r.ip: r for r in resultados}
