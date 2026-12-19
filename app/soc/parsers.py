"""Parsers de logs: Linux auth.log (sshd/sudo) y access logs de Apache/Nginx (formato combined).

Cada línea reconocida se convierte en un `Evento` normalizado; las que no se reconocen
se cuentan pero se ignoran, así un archivo mezclado no rompe el análisis.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

MESES = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}


@dataclass
class Evento:
    tipo: str                    # ssh_fallido, ssh_exitoso, ssh_usuario_invalido, sudo, http
    timestamp: Optional[datetime]
    ip: Optional[str] = None
    usuario: Optional[str] = None
    linea: int = 0
    raw: str = ""
    datos: dict = field(default_factory=dict)


# ---------- auth.log ----------

# "Dec  1 12:00:01 host sshd[123]: ..."  (syslog clásico, sin año)
RE_SYSLOG = re.compile(r"^(?P<mes>[A-Z][a-z]{2})\s+(?P<dia>\d{1,2})\s+(?P<hora>\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+(?P<proc>[\w\-/.]+)(?:\[\d+\])?:\s+(?P<msg>.*)$")
# "2026-12-01T12:00:01.123456-03:00 host sshd[123]: ..."  (rsyslog / journald con fecha ISO)
RE_SYSLOG_ISO = re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s+(?P<host>\S+)\s+(?P<proc>[\w\-/.]+)(?:\[\d+\])?:\s+(?P<msg>.*)$")

RE_SSH_FALLIDO = re.compile(r"Failed (?:password|publickey) for (?:invalid user )?(?P<user>\S*) from (?P<ip>[\d.:a-fA-F]+)")
RE_SSH_EXITOSO = re.compile(r"Accepted (?P<metodo>password|publickey|keyboard-interactive/pam) for (?P<user>\S+) from (?P<ip>[\d.:a-fA-F]+)")
RE_SSH_INVALIDO = re.compile(r"Invalid user (?P<user>\S*) from (?P<ip>[\d.:a-fA-F]+)")
RE_SUDO = re.compile(r"^\s*(?P<user>\S+)\s*:.*?USER=(?P<target>\S+)\s*;\s*COMMAND=(?P<cmd>.*)$")


def _ts_syslog(mes: str, dia: str, hora: str, anio: int) -> Optional[datetime]:
    try:
        h, m, s = (int(x) for x in hora.split(":"))
        return datetime(anio, MESES[mes], int(dia), h, m, s)
    except (KeyError, ValueError):
        return None


def parse_auth(linea: str, n: int, anio: int) -> Optional[Evento]:
    m = RE_SYSLOG.match(linea)
    if m:
        ts = _ts_syslog(m["mes"], m["dia"], m["hora"], anio)
    else:
        m = RE_SYSLOG_ISO.match(linea)
        if not m:
            return None
        try:
            ts = datetime.fromisoformat(m["ts"])
        except ValueError:
            ts = None

    proc, msg = m["proc"], m["msg"]

    if proc.startswith("sshd"):
        if r := RE_SSH_EXITOSO.search(msg):
            return Evento("ssh_exitoso", ts, r["ip"], r["user"], n, linea, {"metodo": r["metodo"]})
        if r := RE_SSH_FALLIDO.search(msg):
            return Evento("ssh_fallido", ts, r["ip"], r["user"] or "(vacío)", n, linea)
        if r := RE_SSH_INVALIDO.search(msg):
            return Evento("ssh_usuario_invalido", ts, r["ip"], r["user"] or "(vacío)", n, linea)
    elif proc == "sudo":
        if r := RE_SUDO.match(msg):
            return Evento("sudo", ts, None, r["user"], n, linea,
                          {"target": r["target"], "comando": r["cmd"].strip()})
    return None


# ---------- access log (Apache / Nginx combined) ----------

RE_ACCESS = re.compile(
    r'^(?P<ip>[\d.:a-fA-F]+)\s+\S+\s+\S+\s+\[(?P<ts>[^\]]+)\]\s+'
    r'"(?P<metodo>[A-Z]+|-)\s*(?P<path>[^"]*?)(?:\s+(?P<proto>HTTP/[\d.]+))?"\s+'
    r'(?P<status>\d{3})\s+(?P<size>\d+|-)'
    r'(?:\s+"(?P<ref>[^"]*)"\s+"(?P<ua>[^"]*)")?'
)


def parse_access(linea: str, n: int) -> Optional[Evento]:
    m = RE_ACCESS.match(linea)
    if not m:
        return None
    try:
        ts = datetime.strptime(m["ts"].split()[0], "%d/%b/%Y:%H:%M:%S")
    except ValueError:
        ts = None
    return Evento("http", ts, m["ip"], None, n, linea, {
        "metodo": m["metodo"],
        "path": m["path"],
        "status": int(m["status"]),
        "ua": m["ua"] or "",
    })


# ---------- Uvicorn / Gunicorn (FastAPI, Django, Flask en producción) ----------
# INFO:     127.0.0.1:61978 - "POST /soc/analizar HTTP/1.1" 200 OK
RE_UVICORN = re.compile(
    r'^(?:(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})\S*\s+)?(?:[A-Z]+:\s+)?'
    r'(?P<ip>\d{1,3}(?:\.\d{1,3}){3}|\[?[0-9a-fA-F:]+\]?):\d+\s+-\s+'
    r'"(?P<metodo>[A-Z]+)\s+(?P<path>\S+)\s+HTTP/[\d.]+"\s+(?P<status>\d{3})'
)


def parse_uvicorn(linea: str, n: int) -> Optional[Evento]:
    m = RE_UVICORN.match(linea.strip())
    if not m:
        return None
    ts = None
    if m["ts"]:
        try:
            ts = datetime.fromisoformat(m["ts"].replace(" ", "T"))
        except ValueError:
            ts = None
    return Evento("http", ts, m["ip"].strip("[]"), None, n, linea,
                  {"metodo": m["metodo"], "path": m["path"], "status": int(m["status"]), "ua": ""})


# ---------- genérico: cualquier log con IPs ----------
RE_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
RE_FALLO = re.compile(r"fail|denied|invalid|unauthori[sz]ed|forbidden|refused|rechaz|fall[oó]|incorrect|\b40[13]\b", re.I)
RE_AUTH = re.compile(r"password|passwd|login|logon|auth|contraseñ|credential|user", re.I)
RE_TS_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")


def parse_generico(linea: str, n: int, anio: int) -> Optional[Evento]:
    m = RE_IPV4.search(linea)
    if not m:
        return None
    ts = None
    if t := RE_TS_ISO.search(linea):
        try:
            ts = datetime.fromisoformat(t.group(0).replace(" ", "T"))
        except ValueError:
            ts = None
    elif s := RE_SYSLOG.match(linea):
        ts = _ts_syslog(s["mes"], s["dia"], s["hora"], anio)
    return Evento("generico", ts, m.group(0), None, n, linea,
                  {"fallo": bool(RE_FALLO.search(linea)), "auth": bool(RE_AUTH.search(linea))})


# ---------- detección de formato ----------

NOMBRES_FORMATO = {
    "auth": "Linux auth.log",
    "access": "Access log Apache/Nginx",
    "uvicorn": "Log de Uvicorn/Gunicorn",
    "generico": "Log genérico (IPs y fallos)",
    "desconocido": "Desconocido",
}


def detectar_formato(lineas: list[str]) -> str:
    muestra = [l for l in lineas[:300] if l.strip()]
    conteo = {
        "access": sum(1 for l in muestra if RE_ACCESS.match(l)),
        "auth": sum(1 for l in muestra if RE_SYSLOG.match(l) or RE_SYSLOG_ISO.match(l)),
        "uvicorn": sum(1 for l in muestra if RE_UVICORN.match(l.strip())),
    }
    mejor = max(conteo, key=conteo.get)
    if conteo[mejor]:
        return mejor
    if any(RE_IPV4.search(l) for l in muestra):
        return "generico"
    return "desconocido"


# Ninguna línea real de log pasa de unos pocos KB. Cortar acota el costo de las
# expresiones regulares ante entradas maliciosas (ReDoS).
MAX_LARGO_LINEA = 4096


def parsear(texto: str, anio: Optional[int] = None) -> tuple[str, list[Evento], int]:
    """Devuelve (formato, eventos, total_de_líneas_no_vacías)."""
    anio = anio or datetime.now().year
    lineas = [l[:MAX_LARGO_LINEA] for l in texto.splitlines()]
    formato = detectar_formato(lineas)
    parser = {
        "access": lambda l, i: parse_access(l, i),
        "auth": lambda l, i: parse_auth(l, i, anio),
        "uvicorn": lambda l, i: parse_uvicorn(l, i),
        "generico": lambda l, i: parse_generico(l, i, anio),
    }.get(formato)
    eventos: list[Evento] = []
    total = 0
    for i, linea in enumerate(lineas, start=1):
        if not linea.strip():
            continue
        total += 1
        ev = parser(linea, i) if parser else None
        if ev:
            eventos.append(ev)
    return formato, eventos, total


def iter_ips(eventos: Iterable[Evento]) -> set[str]:
    return {e.ip for e in eventos if e.ip}
