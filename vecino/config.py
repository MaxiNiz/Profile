"""Configuración de Che Vecino. Todas las variables llevan prefijo VECINO_ para no chocar con las otras apps."""

import os

IS_PROD = os.getenv("ENV", "dev") == "prod" or os.getenv("RENDER", "").lower() == "true"

SECRET_KEY = os.getenv("VECINO_SECRET_KEY") or "dev-solo-local-cambiar"
ADMIN_KEY = os.getenv("VECINO_ADMIN_KEY", "")  # 16+ caracteres; vacío = panel desactivado

# Base de datos: Postgres (Supabase, Session pooler) o SQLite local.
DATABASE_URL = os.getenv("VECINO_DATABASE_URL", "").strip()
DB_PATH = os.getenv("VECINO_DB_PATH", "data/vecino.db")

# Fotos: Supabase Storage si hay URL y clave secreta; si no, disco local.
SUPABASE_URL = os.getenv("VECINO_SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.getenv("VECINO_SUPABASE_KEY", "").strip()  # clave SECRETA, solo en el servidor
BUCKET = os.getenv("VECINO_BUCKET", "reportes")
LOCAL_PHOTOS = os.getenv("VECINO_FOTOS_PATH", "data/vecino_fotos")

PUBLIC_URL = os.getenv("VECINO_PUBLIC_URL", "").strip().rstrip("/")

# Zona habilitada: toda la provincia del Chaco (sur, oeste, norte, este). El mapa arranca en Resistencia.
_bbox = os.getenv("VECINO_BBOX", "-28.05,-63.45,-24.0,-58.25").split(",")
BBOX = tuple(float(x) for x in _bbox)
CENTER = (-27.4513, -58.9867)  # Plaza 25 de Mayo
ZONE_NAME = os.getenv("VECINO_ZONA", "todo el Chaco")

TILES_URL = os.getenv("VECINO_TILES", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
TILES_ATTRIBUTION = os.getenv(
    "VECINO_TILES_ATRIBUCION",
    '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
)

# Reglas
RESOLVE_THRESHOLD = int(os.getenv("VECINO_UMBRAL_RESUELTO", "3"))  # vecinos que confirman el arreglo
FLAG_THRESHOLD = int(os.getenv("VECINO_UMBRAL_DENUNCIA", "3"))  # denuncias que ocultan un reporte
DUPLICATE_METERS = 35
FLOOD_HOURS = 48  # una calle anegada deja de verse si nadie la confirma en 48 h
RESOLVED_VISIBLE_DAYS = 30
MAX_UPLOAD_BYTES = 8 * 1024 * 1024

COMMENT_FLAG_THRESHOLD = int(os.getenv("VECINO_UMBRAL_DENUNCIA_COMENTARIO", "3"))
ZONE_RADII = (500, 1000, 2000, 5000)  # metros para "mi zona"

# Clima (Open-Meteo, gratis y sin clave). VECINO_CLIMA=0 lo apaga (tests o sin salida a internet).
WEATHER_ON = os.getenv("VECINO_CLIMA", "1") != "0"
WEATHER_RAIN_ALERT_MM = float(os.getenv("VECINO_ALERTA_LLUVIA_MM", "20"))

# Reclamo oficial: plataforma de la Municipalidad de Resistencia.
OFFICIAL_CLAIM_URL = os.getenv("VECINO_RECLAMO_OFICIAL_URL", "https://digital.resistencia.gob.ar")
OFFICIAL_CLAIM_NAME = os.getenv("VECINO_RECLAMO_OFICIAL_NOMBRE", "Resistencia Digital")

# Carga automática de los reclamos de los diarios la primera vez que arranca (0 = no).
INITIAL_LOAD = os.getenv("VECINO_CARGA_INICIAL", "1") != "0"

# Firma de desarrollo que se muestra al pie.
DEV_NAME = os.getenv("DESARROLLO_NOMBRE", "William Wilson")
DEV_URL = os.getenv("DESARROLLO_URL") or (os.getenv("SITIO_URL") or "").rstrip("/") + "/"
