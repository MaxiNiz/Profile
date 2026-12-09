# Maximiliano Niz · Portfolio

Sitio personal con herramientas web funcionales, construido con **FastAPI + HTMX + Supabase**.

| Módulo | Qué hace | Ruta |
|---|---|---|
| 🛡️ **Mini-SOC** | Analizador de logs con detección de amenazas, MITRE ATT&CK y threat intel | `/soc` |
| 💰 Divisor de gastos | Grupos con link de invitación, balances, transferencias mínimas y registro de pagos | `/gastos` |
| 🎬 Match de películas | Sala con QR, géneros por persona y votación instantánea con películas de TMDB | `/peliculas` |
| 🧱 Tokenización | Simulador educativo: división de un activo en tokens y registro encadenado con SHA-256 | `/tokenizacion` |

## Divisor de gastos

- Invitación por link o WhatsApp con el código precargado.
- Selección de participantes por casillas; validación de montos (acepta `1.500,50`) y de miembros.
- División exacta al centavo (100 / 3 → 33,34 + 33,33 + 33,33).
- Balances automáticos y **transferencias mínimas** (se empareja al que más debe con el que más cobra).
- **"Marcar pagado"**: registra la transferencia y recalcula; muestra el alias de pago de quien cobra.
- Eliminar gastos, resumen de total gastado y quién puso más.
- Agregar personas a mano (quien no usa la app) y quitar duplicados sin gastos.
- Volver a entrar con tu nombre desde otro dispositivo, o tocándolo en la lista al abrir el link.

## Match de películas

- Sala de espera con link y **QR**; cada persona marca sus géneros y se buscan los que coinciden (o los más elegidos).
- Todos reciben la **misma lista en el mismo orden**; la votación es instantánea (el navegador ya tiene las películas
  y envía cada voto en segundo plano, con reintentos). Deslizar en el celular o ← / → en la computadora.
- Hay match cuando **todos** votan que sí; aparece en todos los dispositivos sin recargar.
- Quien crea la sala elige **las plataformas que tienen** (Netflix, Prime Video, Disney+, etc.): la lista y la
  disponibilidad por país salen de TMDB/JustWatch (`TMDB_REGION`, por defecto `AR`). Si hay pocas coincidencias
  se aflojan los géneros, nunca las plataformas.
- Películas de **TMDB** (`TMDB_READ_TOKEN` o `TMDB_API_KEY`) o catálogo de respaldo.
- Supabase: correr `docs/migracion_002_peliculas.sql` (agrega los géneros por persona).

## Tokenización (WW)

Página educativa y comercial de WW: simulador de precio por token y reparto de rentas, registro de titulares
encadenado con SHA-256 (implementado en JS, con demo de alteración detectada), proceso real y marco de la CNV.

## Mini-SOC

Subís un `auth.log` de Linux o un access log de Apache/Nginx y obtenés:

- **Alertas priorizadas** (crítica / alta / media) agrupadas por IP, con evidencia línea por línea.
- **Mapeo a MITRE ATT&CK** con link a cada técnica.
- **Score de riesgo por IP** y reputación en **AbuseIPDB** y **VirusTotal** (opcional, con caché de 24 h y control de cuota).
- **Timeline** de actividad y **reporte de incidente en Markdown** para pegar en un ticket.

### Detecciones

| Log | Detección | MITRE |
|---|---|---|
| auth.log | Fuerza bruta SSH | T1110.001 |
| auth.log | Password spraying / enumeración de usuarios | T1110.003 |
| auth.log | **Login exitoso tras múltiples fallos** (posible compromiso) | T1078 |
| auth.log | Login directo como root | T1078.003 |
| auth.log | sudo: shell de root, creación de cuentas, /etc/shadow, authorized_keys, cron, descargas, reverse shell | T1548.003, T1136.001, T1003.008, T1098.004, T1053.003, T1105, T1059.004 |
| access | SQL injection (incluye doble URL-encoding) | T1190 |
| access | XSS | T1059.007 |
| access | Path traversal | T1083 |
| access | Inyección de comandos | T1059.004 |
| access | Log4Shell (CVE-2021-44228) | T1190 |
| access | Búsqueda de `.env`, `.git`, backups | T1552.001 |
| access | Escáneres (sqlmap, nikto, gobuster, nuclei…) | T1595.002 |
| access | Enumeración de directorios (ráfagas de 404) | T1595.003 |

Si un payload recibió respuesta **2xx**, la alerta sube de severidad: el ataque pudo haber funcionado.

### Arquitectura

```
app/
├── main.py        # app, cabeceras de seguridad, manejo de errores, portada
├── database.py    # elige Supabase o SQLite según la configuración
├── db_local.py    # SQLite con la misma interfaz que el cliente de Supabase
├── templating.py  # render() compatible con Starlette < 0.29 y >= 1.0, filtro de pesos
├── gastos.py      # divisor de gastos (lógica pura + rutas)
├── peliculas.py   # match de películas + TMDB
└── soc/           # Mini-SOC
```

```
app/soc/
├── parsers.py   # detección de formato y normalización de eventos
├── rules.py     # reglas por umbral y por firma → Alertas con MITRE
├── enrich.py    # AbuseIPDB + VirusTotal, caché, rate limit, IPs privadas excluidas
├── analyzer.py  # scoring por IP, timeline y reporte Markdown
└── routes.py    # endpoints, límites de tamaño y rate limiting
```

Decisiones de seguridad: los logs se procesan **en memoria y no se guardan**; la evidencia se escapa
(un log con `<script>` no se ejecuta en el dashboard); límite de 2 MB y de 15 análisis/min por IP;
los ejemplos se sirven desde una lista blanca (sin path traversal).

## Analítica con privacidad desde el diseño

Medición propia, sin Google Analytics ni scripts de terceros:

- **Sin cookies ni IPs.** Los visitantes únicos se cuentan por día con `sha256(sal diaria + IP + navegador)`;
  la sal vive solo en memoria y cambia cada día, así que el hash no se puede revertir ni cruzar entre días.
- **Respeta "no rastrear"** (`Sec-GPC` / `DNT`), descarta bots y monitores, y no guarda ids ni códigos de
  grupos (son la llave de acceso a esos datos).
- **Retención de 180 días**; panel privado en `/panel` con clave (comparación en tiempo constante, límite de
  intentos, cookie `HttpOnly` + `SameSite=Strict`).
- **Links etiquetados:** `?ref=linkedin`, `?ref=cv-empresa` muestran qué canal trae visitas.
- **"¿Te sirvió?"** anónimo en cada herramienta y contador público de uso en la portada.

## Auditoría de seguridad propia

Revisé el código de los otros módulos y corregí:

- **XSS reflejado y almacenado** en el divisor de gastos y el match de películas: HTML armado con f-strings sin escapar.
- **Suplantación de votos**: el votante se tomaba de un campo del formulario; ahora sale de una cookie `HttpOnly` validada contra la sesión.
- Códigos de invitación generados con `random` → `secrets`.
- Endpoints HTMX que devolvían un string JSON en lugar de HTML.
- División de gastos que perdía centavos (100 / 3).
- Cabeceras `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`.

Cada corrección tiene su test de regresión en `tests/test_seguridad_app.py`.

### Segunda auditoría (diciembre 2026, con la app ya en producción)

Pruebas de ataque reales contra el servidor en modo producción, más `bandit`, `pip-audit` y búsqueda de
secretos en todo el historial de git. Hallazgos corregidos:

| Hallazgo | Riesgo | Corrección |
|---|---|---|
| Entrar a una sala de películas con el nombre de otra persona (incluido quien la creó) entregaba su identidad | Alto | Un nombre en uso se rechaza (409); nunca se reasigna una identidad |
| ReDoS: una línea con `union/**/` repetido colgaba el servidor (más de 10 min de CPU) | Alto | Regex sin ambigüedad, tope de 4 KB por línea y análisis fuera del event loop |
| El límite del Mini-SOC se salteaba inventando `X-Forwarded-For` | Medio | IP tomada de `True-Client-IP` (Cloudflare, delante de Render) y tope global |
| Sin límites para crear grupos/salas ni para probar códigos de invitación | Medio | Límites por IP y globales; los códigos inexistentes cuentan como intento fallido |
| Subidas de 20 MB se recibían enteras antes de rechazarse | Medio | Corte a 3 MB por `Content-Length` y también por bytes recibidos (chunked) |
| Links de invitación armados con la cabecera `Host` del pedido | Bajo | Se usa `RENDER_EXTERNAL_URL` / `URL_PUBLICA` |
| Sin CSP; htmx y Bootstrap desde CDNs sin SRI | Bajo | Librerías servidas desde `/static/vendor`, CSP con nonce por respuesta, sin manejadores en línea |
| `/openapi.json` público | Info | Desactivado |

Sin hallazgos: XSS almacenado/reflejado (probado en todos los campos y vistas), SSTI, secretos en el
historial, dependencias con CVEs conocidas. Tests en `tests/test_auditoria.py`.

**Modelo de acceso del divisor de gastos (decisión de diseño):** quien tiene el link del grupo puede verlo y
editarlo, como un documento compartido por link. El identificador es un UUID imposible de adivinar y los
códigos cortos están protegidos por los límites de intentos. No hay cuentas ni contraseñas a propósito.

## Correr localmente

```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # opcional
python -m uvicorn app.main:app --reload               # http://localhost:8000
```

Sin `.env` funciona todo con una **base SQLite local** (`data/local.db`).

### Base de datos

| Configuración | Qué usa |
|---|---|
| Sin `SUPABASE_URL` / `SUPABASE_KEY` (o con valores de ejemplo) | SQLite local |
| Con credenciales de Supabase | Supabase (PostgreSQL) |
| `DB_BACKEND=local` | SQLite aunque haya credenciales |

Para Supabase, crear las tablas con `docs/supabase_schema.sql` (SQL Editor > Run).
Si Supabase no responde (proyecto pausado, URL mal escrita, sin red), la app muestra una página
de error clara en lugar de un error 500. `GET /health` indica qué base está en uso.

### Publicar en Render

1. Subir el proyecto a GitHub (el `.env` no se sube: está en `.gitignore`).
2. En Render: **New + → Blueprint** y elegir el repositorio. Lee `render.yaml`.
3. Cargar en el panel las variables marcadas como secretas: `SUPABASE_URL`, `SUPABASE_KEY` (la **secreta**),
   `TMDB_READ_TOKEN` y, si querés threat intel, `ABUSEIPDB_API_KEY` / `VIRUSTOTAL_API_KEY`.
4. Correr en Supabase `docs/supabase_schema.sql` y `docs/migracion_002_peliculas.sql` si no lo hiciste.

`render.yaml` ya activa `COOKIE_SECURE=true` (cookies solo por HTTPS y cabecera HSTS) y `--proxy-headers`
(IP real de cada visitante para el límite del Mini-SOC y links de invitación con `https://`).
Para revisar la conexión: `python -m app.diagnostico`.

**Mantenerlo despierto (plan gratis):** un monitor HTTP de UptimeRobot cada 5 minutos a `/health/db`.
Evita que Render duerma el servicio (15 min sin tráfico) y que Supabase pause el proyecto (7 días sin actividad),
y avisa por email si la base se cae. `/health` (sin `db`) queda para el health check de Render.

### Tests

```bash
pytest -q
```

Los tests (130) usan la base SQLite en memoria, así que no necesitan red ni credenciales.

## Stack

Python 3.11+, FastAPI, Jinja2, HTMX, Bootstrap 5, Supabase (PostgreSQL) o SQLite, httpx y pytest.
Tipografía: Archivo (SIL Open Font License), servida localmente.
