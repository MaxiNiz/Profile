"""Reglas de detección mapeadas a MITRE ATT&CK.

Cada regla recibe la lista de eventos y devuelve alertas agrupadas por IP (o usuario),
para que 500 intentos de fuerza bruta generen 1 alerta con evidencia, no 500 alertas.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional
from urllib.parse import unquote_plus

from .parsers import Evento

SEVERIDADES = ["critica", "alta", "media", "baja"]
PESO = {"critica": 40, "alta": 25, "media": 10, "baja": 3}

UMBRAL_FUERZA_BRUTA = 5
UMBRAL_SPRAYING = 5
UMBRAL_404 = 20
MAX_EVIDENCIA = 5


@dataclass
class Alerta:
    regla: str
    titulo: str
    severidad: str
    mitre_id: str
    mitre_nombre: str
    descripcion: str
    recomendacion: str
    ip: Optional[str] = None
    usuario: Optional[str] = None
    cantidad: int = 0
    primera: Optional[datetime] = None
    ultima: Optional[datetime] = None
    evidencia: list[tuple[int, str]] = field(default_factory=list)

    @property
    def mitre_url(self) -> str:
        return "https://attack.mitre.org/techniques/" + self.mitre_id.replace(".", "/") + "/"

    @property
    def orden(self) -> int:
        return SEVERIDADES.index(self.severidad)


def _rango(eventos: list[Evento]) -> tuple[Optional[datetime], Optional[datetime]]:
    ts = [e.timestamp for e in eventos if e.timestamp]
    return (min(ts), max(ts)) if ts else (None, None)


def _evidencia(eventos: list[Evento]) -> list[tuple[int, str]]:
    return [(e.linea, e.raw[:300]) for e in eventos[:MAX_EVIDENCIA]]


def _duracion(primera, ultima) -> str:
    if not primera or not ultima:
        return ""
    seg = int((ultima - primera).total_seconds())
    if seg < 60:
        return f" en {seg} s"
    if seg < 3600:
        return f" en {seg // 60} min"
    return f" en {seg // 3600} h {seg % 3600 // 60} min"


# ============ auth.log ============

def regla_fuerza_bruta(eventos: list[Evento]) -> list[Alerta]:
    por_ip: dict[str, list[Evento]] = defaultdict(list)
    for e in eventos:
        if e.tipo in ("ssh_fallido", "ssh_usuario_invalido") and e.ip:
            por_ip[e.ip].append(e)

    alertas = []
    for ip, evs in por_ip.items():
        usuarios = {e.usuario for e in evs}
        primera, ultima = _rango(evs)
        if len(usuarios) >= UMBRAL_SPRAYING:
            alertas.append(Alerta(
                "password_spraying", "Password spraying / enumeración de usuarios por SSH", "alta",
                "T1110.003", "Brute Force: Password Spraying",
                f"{len(evs)} intentos fallidos contra {len(usuarios)} usuarios distintos{_duracion(primera, ultima)}. "
                f"Usuarios probados: {', '.join(sorted(usuarios)[:8])}{'…' if len(usuarios) > 8 else ''}.",
                "Bloquear la IP (fail2ban / firewall), deshabilitar login por contraseña y revisar si algún usuario probado existe.",
                ip=ip, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
        elif len(evs) >= UMBRAL_FUERZA_BRUTA:
            alertas.append(Alerta(
                "fuerza_bruta_ssh", "Fuerza bruta SSH", "alta" if len(evs) >= 20 else "media",
                "T1110.001", "Brute Force: Password Guessing",
                f"{len(evs)} intentos fallidos contra {', '.join(sorted(usuarios))}{_duracion(primera, ultima)}.",
                "Bloquear la IP, usar autenticación por clave pública y limitar intentos (MaxAuthTries / fail2ban).",
                ip=ip, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
    return alertas


def regla_login_tras_fallos(eventos: list[Evento]) -> list[Alerta]:
    """Login exitoso desde una IP que antes falló varias veces: posible cuenta comprometida."""
    fallos: dict[str, list[Evento]] = defaultdict(list)
    alertas = []
    for e in eventos:
        if e.tipo in ("ssh_fallido", "ssh_usuario_invalido") and e.ip:
            fallos[e.ip].append(e)
        elif e.tipo == "ssh_exitoso" and e.ip and len(fallos[e.ip]) >= 3:
            previos = fallos[e.ip]
            alertas.append(Alerta(
                "login_tras_fallos", "Login exitoso después de múltiples fallos", "critica",
                "T1078", "Valid Accounts",
                f"La IP inició sesión como '{e.usuario}' ({e.datos.get('metodo')}) después de {len(previos)} intentos fallidos. "
                "Patrón típico de fuerza bruta que tuvo éxito.",
                f"Tratar como incidente: bloquear la IP, cerrar sesiones activas de '{e.usuario}', rotar credenciales "
                "y revisar comandos ejecutados después del login (sudo, crontab, ~/.ssh/authorized_keys).",
                ip=e.ip, usuario=e.usuario, cantidad=len(previos) + 1,
                primera=_rango(previos)[0], ultima=e.timestamp,
                evidencia=_evidencia(previos[-(MAX_EVIDENCIA - 1):] + [e])))
            fallos[e.ip] = []  # no repetir la alerta para el mismo episodio
    return alertas


def regla_login_root(eventos: list[Evento]) -> list[Alerta]:
    evs = [e for e in eventos if e.tipo == "ssh_exitoso" and e.usuario == "root"]
    if not evs:
        return []
    primera, ultima = _rango(evs)
    ips = sorted({e.ip for e in evs if e.ip})
    return [Alerta(
        "login_root", "Login directo como root por SSH", "media",
        "T1078.003", "Valid Accounts: Local Accounts",
        f"{len(evs)} inicios de sesión como root desde {', '.join(ips)}.",
        "Configurar PermitRootLogin no y usar un usuario sin privilegios + sudo.",
        ip=ips[0] if len(ips) == 1 else None, usuario="root", cantidad=len(evs),
        primera=primera, ultima=ultima, evidencia=_evidencia(evs))]


# El orden importa: gana la primera coincidencia (ej. "useradd -s /bin/bash" es creación de cuenta, no shell)
SUDO_SOSPECHOSO = [
    (re.compile(r"\b(?:nc|ncat|netcat)\b.*\s-[a-z]*e\b|/dev/tcp/"), "Posible reverse shell", "critica", "T1059.004", "Command and Scripting Interpreter: Unix Shell"),
    (re.compile(r"\b(?:useradd|adduser|usermod)\b"), "Creación/modificación de cuentas", "alta", "T1136.001", "Create Account: Local Account"),
    (re.compile(r"/etc/shadow"), "Acceso a /etc/shadow", "alta", "T1003.008", "OS Credential Dumping: /etc/passwd and /etc/shadow"),
    (re.compile(r"\b(?:wget|curl)\b.*https?://"), "Descarga de archivos con privilegios", "media", "T1105", "Ingress Tool Transfer"),
    (re.compile(r"\bcrontab\b|/etc/cron"), "Modificación de tareas programadas", "media", "T1053.003", "Scheduled Task/Job: Cron"),
    (re.compile(r"authorized_keys"), "Modificación de authorized_keys", "alta", "T1098.004", "Account Manipulation: SSH Authorized Keys"),
    (re.compile(r"/(?:ba|z|da)?sh\b|\bsu\s*$|\bsu\s+-"), "Shell de root vía sudo", "alta", "T1548.003", "Abuse Elevation Control Mechanism: Sudo and Sudo Caching"),
]


def regla_sudo(eventos: list[Evento]) -> list[Alerta]:
    grupos: dict[tuple, list[Evento]] = defaultdict(list)
    meta = {}
    for e in eventos:
        if e.tipo != "sudo":
            continue
        cmd = e.datos.get("comando", "")
        for patron, titulo, sev, mid, mnombre in SUDO_SOSPECHOSO:
            if patron.search(cmd):
                clave = (titulo, e.usuario)
                grupos[clave].append(e)
                meta[clave] = (sev, mid, mnombre)
                break
    alertas = []
    for (titulo, usuario), evs in grupos.items():
        sev, mid, mnombre = meta[(titulo, usuario)]
        primera, ultima = _rango(evs)
        cmds = sorted({e.datos["comando"][:80] for e in evs})
        alertas.append(Alerta(
            "sudo_sospechoso", titulo, sev, mid, mnombre,
            f"El usuario '{usuario}' ejecutó con sudo: {' | '.join(cmds[:3])}{'…' if len(cmds) > 3 else ''}",
            "Confirmar con el dueño de la cuenta si fue una acción legítima; si no, aislar el host y revisar persistencia.",
            usuario=usuario, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
    return alertas


# ============ access log ============

FIRMAS_WEB = [
    ("sqli", "Intento de SQL injection", "alta", "T1190", "Exploit Public-Facing Application",
     re.compile(r"union(?:\s|/\*(?:[^*]|\*(?!/))*\*/)+(?:all\s+)?select|'\s*or\s+'?\d+'?\s*=\s*'?\d|\b(?:or|and)\s+\d+\s*=\s*\d+|sleep\s*\(\s*\d|benchmark\s*\(|information_schema|waitfor\s+delay|'\s*--|\bselect\b.{1,200}?\bfrom\b", re.I),
     "Verificar que la consulta use parámetros preparados; revisar logs de la base de datos en ese horario."),
    ("xss", "Intento de Cross-Site Scripting (XSS)", "media", "T1059.007", "Command and Scripting Interpreter: JavaScript",
     re.compile(r"<\s*script|on(?:error|load|mouseover)\s*=|javascript:|<\s*svg[^>]*on\w+\s*=|alert\s*\(|document\.cookie", re.I),
     "Confirmar que la salida se escapa en el servidor y aplicar Content-Security-Policy."),
    ("path_traversal", "Path traversal / lectura de archivos del sistema", "alta", "T1083", "File and Directory Discovery",
     re.compile(r"\.\./|\.\.\\|/etc/(?:passwd|shadow|hosts)|win\.ini|boot\.ini|/proc/self/", re.I),
     "Validar rutas contra una lista blanca y verificar que la respuesta no haya devuelto el archivo."),
    ("cmd_injection", "Intento de inyección de comandos", "alta", "T1059.004", "Command and Scripting Interpreter: Unix Shell",
     re.compile(r"[;|`]\s*(?:id|whoami|uname|cat|ls|wget|curl|nc|bash|sh)\b|\$\((?:id|whoami|uname)|/bin/(?:ba)?sh", re.I),
     "Revisar si el endpoint pasa parámetros a un shell; buscar procesos hijos del servidor web en ese horario."),
    ("log4shell", "Intento de explotación Log4Shell (CVE-2021-44228)", "critica", "T1190", "Exploit Public-Facing Application",
     re.compile(r"\$\{\s*(?:jndi|\$\{lower|\$\{::-j)", re.I),
     "Verificar versiones de log4j en el stack y buscar conexiones salientes LDAP/RMI desde el servidor."),
    ("archivos_sensibles", "Búsqueda de archivos sensibles expuestos", "media", "T1552.001", "Unsecured Credentials: Credentials In Files",
     re.compile(r"/\.env\b|/\.git/|wp-config\.php|/\.aws/|/\.ssh/|id_rsa|/\.htpasswd|/config\.php\.bak|/backup\.(?:zip|sql|tar)", re.I),
     "Confirmar que ninguno de estos archivos responde 200; si alguno lo hizo, rotar las credenciales que contenga."),
]

ESCANERES = re.compile(r"sqlmap|nikto|nmap|masscan|gobuster|dirbuster|dirb\b|ffuf|wfuzz|wpscan|nuclei|zgrab|acunetix|nessus|openvas|hydra|feroxbuster|whatweb", re.I)


def _decodificar(path: str) -> str:
    # dos pasadas para cubrir doble URL-encoding (%2527 -> %27 -> ')
    return unquote_plus(unquote_plus(path))


def regla_firmas_web(eventos: list[Evento]) -> list[Alerta]:
    grupos: dict[tuple[str, str], list[Evento]] = defaultdict(list)
    for e in eventos:
        if e.tipo != "http":
            continue
        objetivo = _decodificar(e.datos.get("path", "")) + " " + e.datos.get("ua", "")
        for regla, *_resto, patron, _rec in FIRMAS_WEB:
            if patron.search(objetivo):
                grupos[(regla, e.ip)].append(e)

    info = {f[0]: f for f in FIRMAS_WEB}
    alertas = []
    for (regla, ip), evs in grupos.items():
        _, titulo, sev, mid, mnombre, _p, rec = info[regla]
        exitosas = [e for e in evs if 200 <= e.datos["status"] < 300]
        n = len(evs)
        desc = f"{n} {'petición' if n == 1 else 'peticiones'} con payloads de este tipo."
        if exitosas:
            k = len(exitosas)
            desc += (f" {k} {'recibió' if k == 1 else 'recibieron'} respuesta 2xx: "
                     "verificar si el ataque tuvo éxito.")
            if sev == "media":
                sev = "alta"
        primera, ultima = _rango(evs)
        # mostrar primero la evidencia con respuesta exitosa
        evidencia = _evidencia(exitosas + [e for e in evs if e not in exitosas])
        alertas.append(Alerta(regla, titulo, sev, mid, mnombre, desc, rec, ip=ip, cantidad=len(evs),
                              primera=primera, ultima=ultima, evidencia=evidencia))
    return alertas


def regla_escaneres(eventos: list[Evento]) -> list[Alerta]:
    por_ip: dict[str, list[Evento]] = defaultdict(list)
    herramientas: dict[str, set] = defaultdict(set)
    for e in eventos:
        if e.tipo == "http" and (m := ESCANERES.search(e.datos.get("ua", ""))):
            por_ip[e.ip].append(e)
            herramientas[e.ip].add(m.group(0).lower())
    alertas = []
    for ip, evs in por_ip.items():
        primera, ultima = _rango(evs)
        alertas.append(Alerta(
            "escaner", "Escáner de vulnerabilidades detectado", "media",
            "T1595.002", "Active Scanning: Vulnerability Scanning",
            f"{len(evs)} peticiones con User-Agent de {', '.join(sorted(herramientas[ip]))}.",
            "Bloquear la IP en el WAF/firewall. Si no es un pentest autorizado, correlacionar con otras alertas de la misma IP.",
            ip=ip, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
    return alertas


def regla_fuzzing(eventos: list[Evento]) -> list[Alerta]:
    por_ip: dict[str, list[Evento]] = defaultdict(list)
    for e in eventos:
        if e.tipo == "http" and e.datos.get("status") == 404:
            por_ip[e.ip].append(e)
    alertas = []
    for ip, evs in por_ip.items():
        if len(evs) < UMBRAL_404:
            continue
        primera, ultima = _rango(evs)
        alertas.append(Alerta(
            "fuzzing", "Enumeración de directorios (muchos 404)", "media",
            "T1595.003", "Active Scanning: Wordlist Scanning",
            f"{len(evs)} respuestas 404{_duracion(primera, ultima)}: patrón de fuerza bruta de rutas.",
            "Aplicar rate limiting y revisar qué rutas de esa IP sí devolvieron 200.",
            ip=ip, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
    return alertas


def regla_generica(eventos: list[Evento]) -> list[Alerta]:
    """Para logs sin formato conocido: muchas líneas de fallo desde la misma IP."""
    por_ip: dict[str, list[Evento]] = defaultdict(list)
    for e in eventos:
        if e.tipo == "generico" and e.datos.get("fallo"):
            por_ip[e.ip].append(e)
    alertas = []
    for ip, evs in por_ip.items():
        if len(evs) < UMBRAL_FUERZA_BRUTA:
            continue
        de_auth = sum(e.datos.get("auth") for e in evs) >= len(evs) / 2
        primera, ultima = _rango(evs)
        alertas.append(Alerta(
            "fallos_repetidos",
            "Posible fuerza bruta (fallos de autenticación repetidos)" if de_auth else "Fallos repetidos desde una misma IP",
            "alta" if de_auth and len(evs) >= 20 else "media",
            "T1110" if de_auth else "T1595", "Brute Force" if de_auth else "Active Scanning",
            f"{len(evs)} líneas con fallos{_duracion(primera, ultima)}. Formato de log no reconocido: "
            "análisis heurístico, revisar la evidencia.",
            "Identificar el servicio que generó el log, bloquear la IP si no es legítima y revisar si hubo accesos exitosos.",
            ip=ip, cantidad=len(evs), primera=primera, ultima=ultima, evidencia=_evidencia(evs)))
    return alertas


REGLAS: dict[str, list[Callable[[list[Evento]], list[Alerta]]]] = {
    "auth": [regla_fuerza_bruta, regla_login_tras_fallos, regla_login_root, regla_sudo],
    "access": [regla_firmas_web, regla_escaneres, regla_fuzzing],
    "uvicorn": [regla_firmas_web, regla_escaneres, regla_fuzzing],
    "generico": [regla_generica],
}


def ejecutar_reglas(formato: str, eventos: list[Evento]) -> list[Alerta]:
    alertas: list[Alerta] = []
    for regla in REGLAS.get(formato, []):
        alertas.extend(regla(eventos))
    return sorted(alertas, key=lambda a: (a.orden, -a.cantidad))
