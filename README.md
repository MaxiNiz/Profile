# Maximiliano Niz · tres apps en un solo servicio

Este repo sirve tres apps independientes desde **un solo servicio de Render** (`server.py`):

| App | Ruta | Paquete | Qué es |
|---|---|---|---|
| Perfil / portfolio | `/` | `app/` | CV, Mini-SOC, divisor de gastos, match de películas, tokenización |
| Votá Informado | `/vota` | `vota/` | Trivia, desafíos y datos para llegar informado a las elecciones 2027 |
| Che, Vecino | `/vecino` | `vecino/` | Mapa colaborativo de problemas del barrio (PWA instalable) |

Cada app tiene sus plantillas, estilos, cookies, política de seguridad (CSP) y base de datos propias.
Con dominio propio, cada una responde en la raíz de su dominio (`VOTA_HOSTS`, `VECINO_HOSTS`).

```bash
python -m venv .venv && .venv\Scripts\Activate.ps1      # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python run.py        # http://127.0.0.1:8000  ·  /vota  ·  /vecino
pytest               # tests de las tres apps
```

## Che, Vecino

- Reportar sin cuenta: tipo, foto, ubicación (pin en el mapa o GPS), referencia y descripción.
- **Fotos sin metadatos:** el celular las achica y re-codifica (sin EXIF/GPS) y el servidor las vuelve a codificar.
- **"A mí también me pasa"**, **"¿Ya lo arreglaron?"** (3 confirmaciones = resuelto) y **denuncias** (3 = oculto).
- Un voto por dispositivo: cookie aleatoria; en la base solo queda un HMAC, sin datos personales.
- **Duplicados:** si ya hay un reporte igual a menos de 35 m, propone sumarse en vez de repetirlo.
- **Calles anegadas** que se dejan de ver a las 48 h si nadie las confirma.
- Días sin resolver en cada reporte y **tarjeta para compartir** (1200x630) para WhatsApp y redes.
- **PWA:** se instala en Android y iPhone, funciona sin señal y guarda los reportes para enviarlos
  cuando vuelve la conexión (Background Sync en Android, al abrir la app en iPhone).
- Panel de moderación en `/vecino/admin` (ocultar, borrar foto, resolver, reabrir).
- Seguridad: CSP sin scripts en línea, chequeo de origen en los POST, límites por IP real (Cloudflare),
  validación de imágenes (formato, tamaño, "bombas" de descompresión), rutas de archivos protegidas.

### Supabase para Che Vecino

1. SQL Editor: correr `docs/vecino_schema.sql` (tablas `vecino_*`, RLS y bucket público `reportes`).
2. `VECINO_DATABASE_URL`: Connect > **Session pooler** (la conexión directa es IPv6 y Render no la alcanza).
3. `VECINO_SUPABASE_URL` y `VECINO_SUPABASE_KEY` (clave **secreta**): Project Settings > API Keys.
   La clave solo se usa en el servidor para subir y borrar fotos.

Votá Informado usa `docs/vota_schema.sql` y `VOTA_DATABASE_URL`. Pueden compartir el mismo proyecto de Supabase.

---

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
python run.py                                         # o: python -m uvicorn server:app --reload
# http://localhost:8000  ·  /vota/  ·  /vecino/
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


## Actualización: cuentas, comentarios y liga semanal

**Antes de desplegar esta versión**, corré otra vez en Supabase (SQL Editor) los dos archivos, completos:

1. `docs/vecino_schema.sql`: crea usuarios, comentarios y denuncias de comentarios, y suma columnas a los reportes.
2. `docs/vota_schema.sql`: crea `answer_stats` (el "escrutinio" de cada pregunta) y habilita el modo `liga`.

Los dos se pueden correr más de una vez: no borran datos.

**Che, Vecino**
- Feed tipo red social con fotos grandes, pestañas "Cerca tuyo", "Recientes" y "Más reclamados", y barra inferior en el celular.
- Cuentas con apodo y contraseña (scrypt), sin mail. Hacen falta para comentar, seguir "mi zona" y anotar el reclamo oficial.
- Comentarios con filtro de insultos y de datos personales, denuncias y moderación en `/vecino/admin?ver=comentarios`.
- Novedades: comentarios en tus reportes, tus reportes resueltos y reportes nuevos en tu zona.
- Clima de Open-Meteo con aviso de lluvia fuerte y puntos que se inundaron antes (`/vecino/mapa?tipo=anegada`).
- Puente con la Municipalidad: link a Resistencia Digital y número de reclamo oficial visible para todos.

**Votá Informado**
- Categoría "Gobiernos y partidos" (39 preguntas con fuente, equilibradas entre gobiernos).
- Liga semanal: 10 preguntas iguales para todos de lunes a domingo; cuenta la primera partida de cada alias.
- Escrutinio: después de responder se ve qué porcentaje eligió cada opción.
- Opciones mezcladas en cada partida y racha de la pregunta del día.

## Actualización: apps descargables y reclamos iniciales

1. **SQL:** corré otra vez `docs/vecino_schema.sql` en el proyecto de Supabase de Votá Informado (suma las columnas de fuente de los reclamos).
2. **Reclamos iniciales:** entrá a `/vecino/admin` y tocá "Cargar reclamos de los diarios". Tarda alrededor de un minuto (ubica cada dirección con OpenStreetMap).
   También se puede correr `python -m vecino.seed` (o `python -m vecino.seed --probar` para ver las ubicaciones sin guardar).
   Salen publicados por la cuenta @che_vecino con el medio y el link a la nota. La ubicación es aproximada: revisala en el mapa.
3. **Apps:** las dos webs se instalan como app (Android e iPhone) desde el botón "Descargar app" o con el aviso automático.
   La página `/vota/app` y `/vecino/app` explica los pasos.
4. **Caché:** los CSS y JS llevan `?v=<huella>`: cada versión nueva se descarga sola, sin pedirle a nadie que borre la caché.

## Verificar la configuración

`python verificar_config.py` revisa el `.env` (o las variables de Render) de las tres apps, se conecta a cada base,
confirma que estén las tablas, el bucket de fotos y los reclamos cargados, y dice qué corregir. No muestra claves.

Che Vecino carga solo los reclamos de los diarios la primera vez que arranca contra una base sin ellos
(necesita salida a internet para ubicar las direcciones). También se pueden cargar desde /vecino/admin.

## Diciembre 2026: avisos push y Google

**Avisos al celular (Web Push).** No usan Meta ni Firebase: el navegador entrega una suscripción y el servidor
le manda el aviso firmado con claves VAPID propias (`pushkit.py`).

1. `python generar_claves_push.py` una sola vez; copiá las tres líneas al `.env` y a Render.
2. Corré otra vez `docs/vota_schema.sql` y `docs/vecino_schema.sql` (crean las tablas `*_push_subs` y `*_push_log`).
3. Con eso aparecen los botones "Activar avisos" (Novedades, Perfil, página del reclamo después de sumarte) y
   "Avisame" (portada y Liga de Votá Informado).

Qué se avisa: comentario en tu reclamo; reclamo nuevo en tu zona (máximo uno cada 3 h); "¡lo arreglaron!" a
quien reclamó y a los que se sumaron; cumpleaños del reclamo (30, 60, 100… días); en Votá, inicio de la liga el
lunes y cierre el domingo a la tarde. En iPhone funcionan solo con la app instalada (iOS 16.4 o posterior).

**Google.** `/robots.txt` y `/sitemap.xml` (con cada reclamo visible de Che Vecino) salen de `seo.py`. Las tres
apps llevan URL canónica, `og:url` y datos estructurados (Person en el perfil, WebApplication en las apps).
`GOOGLE_VERIFICACION` agrega la meta etiqueta de Search Console.
