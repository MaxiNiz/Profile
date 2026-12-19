"""Orquesta el análisis: parseo -> reglas -> scoring por IP -> enriquecimiento -> reporte."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from starlette.concurrency import run_in_threadpool

from . import enrich
from .parsers import NOMBRES_FORMATO, Evento, parsear
from .rules import PESO, SEVERIDADES, Alerta, ejecutar_reglas


@dataclass
class IPResumen:
    ip: str
    eventos: int
    alertas: list[Alerta]
    score: int
    severidad_max: str
    reputacion: Optional[enrich.Reputacion] = None


@dataclass
class Resultado:
    formato: str
    total_lineas: int
    eventos: int
    alertas: list[Alerta]
    por_severidad: dict[str, int]
    ips: list[IPResumen]
    timeline: list[tuple[str, int, int]]   # (etiqueta, eventos totales, eventos en alertas)
    rango: tuple[Optional[datetime], Optional[datetime]]
    fuentes_intel: list[str] = field(default_factory=list)
    reporte_md: str = ""

    @property
    def nombre_formato(self) -> str:
        return NOMBRES_FORMATO.get(self.formato, self.formato)

    @property
    def nivel_riesgo(self) -> str:
        for sev in SEVERIDADES:
            if self.por_severidad.get(sev):
                return sev
        return "ninguno"


def _scoring(eventos: list[Evento], alertas: list[Alerta]) -> list[IPResumen]:
    eventos_por_ip = Counter(e.ip for e in eventos if e.ip)
    alertas_por_ip: dict[str, list[Alerta]] = defaultdict(list)
    for a in alertas:
        if a.ip:
            alertas_por_ip[a.ip].append(a)
    resumen = []
    for ip, als in alertas_por_ip.items():
        score = min(100, sum(PESO[a.severidad] for a in als))
        sev = min(als, key=lambda a: a.orden).severidad
        resumen.append(IPResumen(ip, eventos_por_ip.get(ip, 0), als, score, sev))
    return sorted(resumen, key=lambda r: (-r.score, -r.eventos))


def _timeline(eventos: list[Evento], alertas: list[Alerta]) -> list[tuple[str, int, int]]:
    con_ts = [e for e in eventos if e.timestamp]
    if not con_ts:
        return []
    inicio = min(e.timestamp for e in con_ts)
    fin = max(e.timestamp for e in con_ts)
    span = fin - inicio
    # elegir tamaño de bucket según el rango cubierto por el log (máx ~48 barras)
    if span <= timedelta(hours=2):
        paso, fmt = timedelta(minutes=5), "%H:%M"
    elif span <= timedelta(days=2):
        paso, fmt = timedelta(hours=1), "%d/%m %Hh"
    else:
        paso, fmt = timedelta(days=1), "%d/%m"

    lineas_alerta = {n for a in alertas for n, _ in a.evidencia}
    ips_alerta = {a.ip for a in alertas if a.ip}
    base = inicio.replace(second=0, microsecond=0)
    if paso >= timedelta(hours=1):
        base = base.replace(minute=0)
    if paso >= timedelta(days=1):
        base = base.replace(hour=0)

    total, sosp = Counter(), Counter()
    for e in con_ts:
        idx = int((e.timestamp - base) / paso)
        total[idx] += 1
        if e.ip in ips_alerta or e.linea in lineas_alerta:
            sosp[idx] += 1
    n = min(int((fin - base) / paso) + 1, 200)
    return [((base + paso * i).strftime(fmt), total[i], sosp[i]) for i in range(n)]


def _reporte_markdown(r: Resultado) -> str:
    ini, fin = r.rango
    fmt = lambda d: d.strftime("%Y-%m-%d %H:%M:%S") if d else "s/d"
    out = [
        "# Reporte de análisis de logs",
        "",
        f"- **Generado:** {datetime.now():%Y-%m-%d %H:%M}",
        f"- **Tipo de log:** {NOMBRES_FORMATO.get(r.formato, r.formato)}",
        f"- **Período analizado:** {fmt(ini)} → {fmt(fin)}",
        f"- **Líneas:** {r.total_lineas} ({r.eventos} eventos relevantes)",
        f"- **Nivel de riesgo:** {r.nivel_riesgo.upper()}",
        f"- **Alertas:** " + ", ".join(f"{k}: {v}" for k, v in r.por_severidad.items() if v) if r.alertas else "- **Alertas:** ninguna",
        "",
        "## Resumen ejecutivo",
        "",
    ]
    if not r.alertas:
        out.append("No se detectaron patrones de ataque con las reglas actuales.")
    else:
        top = r.alertas[0]
        out.append(f"Se detectaron {len(r.alertas)} alertas. La más grave es **{top.titulo}** "
                   f"({top.severidad}, MITRE {top.mitre_id})" + (f" desde {top.ip}" if top.ip else "") + ".")
        if r.ips:
            out.append(f"La IP con mayor riesgo es **{r.ips[0].ip}** (score {r.ips[0].score}/100).")
    out += ["", "## Alertas", ""]
    for i, a in enumerate(r.alertas, 1):
        out += [
            f"### {i}. [{a.severidad.upper()}] {a.titulo}",
            "",
            f"- **MITRE ATT&CK:** [{a.mitre_id} – {a.mitre_nombre}]({a.mitre_url})",
            *( [f"- **IP origen:** {a.ip}"] if a.ip else [] ),
            *( [f"- **Usuario:** {a.usuario}"] if a.usuario else [] ),
            f"- **Eventos:** {a.cantidad} ({fmt(a.primera)} → {fmt(a.ultima)})",
            f"- **Detalle:** {a.descripcion}",
            f"- **Acción recomendada:** {a.recomendacion}",
            "",
            "```",
            *(f"L{n}: {linea}" for n, linea in a.evidencia),
            "```",
            "",
        ]
    if r.ips:
        out += ["## IPs involucradas", "", "| IP | Score | Eventos | Reputación |", "|---|---|---|---|"]
        for ip in r.ips:
            rep = ip.reputacion
            detalle = "—"
            if rep:
                partes = [rep.veredicto]
                if rep.abuse_score is not None:
                    partes.append(f"AbuseIPDB {rep.abuse_score}%")
                if rep.vt_maliciosos is not None:
                    partes.append(f"VT {rep.vt_maliciosos}/{rep.vt_total}")
                if rep.pais:
                    partes.append(rep.pais)
                detalle = ", ".join(partes)
            out.append(f"| {ip.ip} | {ip.score} | {ip.eventos} | {detalle} |")
    out += ["", "---", "_Generado con Mini-SOC · reglas heurísticas: validar cada alerta antes de escalar._"]
    return "\n".join(out)


def _procesar(texto: str):
    formato, eventos, total = parsear(texto)
    alertas = ejecutar_reglas(formato, eventos)
    return formato, eventos, total, alertas, _scoring(eventos, alertas)


async def analizar(texto: str, enriquecer_ips: bool = True) -> Resultado:
    # Parseo y reglas son CPU puro: en un hilo aparte para no congelar al resto de los visitantes
    formato, eventos, total, alertas, ips = await run_in_threadpool(_procesar, texto)

    fuentes = enrich.fuentes_configuradas() if enriquecer_ips else []
    if enriquecer_ips and ips:
        reps = await enrich.enriquecer([i.ip for i in ips])
        for i in ips:
            i.reputacion = reps.get(i.ip)
            if i.reputacion and i.reputacion.veredicto == "maliciosa":
                i.score = min(100, i.score + 20)
        ips.sort(key=lambda r: (-r.score, -r.eventos))

    ts = [e.timestamp for e in eventos if e.timestamp]
    resultado = Resultado(
        formato=formato,
        total_lineas=total,
        eventos=len(eventos),
        alertas=alertas,
        por_severidad={s: sum(1 for a in alertas if a.severidad == s) for s in SEVERIDADES},
        ips=ips,
        timeline=_timeline(eventos, alertas),
        rango=(min(ts), max(ts)) if ts else (None, None),
        fuentes_intel=fuentes,
    )
    resultado.reporte_md = _reporte_markdown(resultado)
    return resultado
