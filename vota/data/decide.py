"""Juego ¿Quién decide?: el usuario elige qué nivel de gobierno se ocupa de cada tema.

Enseña a quién reclamarle cada cosa y qué se vota en cada elección.
"""

LEVELS = {"municipio": "Municipio", "provincia": "Provincia", "nacion": "Nación"}

ITEMS = [
    {"id": 1, "text": "La recolección de residuos de tu barrio", "level": "municipio",
     "why": "Es un servicio municipal: lo organiza el intendente y lo controla el Concejo Deliberante."},
    {"id": 2, "text": "El alumbrado público de tu calle", "level": "municipio",
     "why": "Lo presta y mantiene el municipio."},
    {"id": 3, "text": "La habilitación de un comercio", "level": "municipio",
     "why": "Las habilitaciones comerciales las otorga el municipio."},
    {"id": 4, "text": "La tarifa del colectivo urbano de Resistencia", "level": "municipio",
     "why": "El transporte urbano es municipal: la tarifa pasa por el Concejo, aunque los subsidios "
            "provinciales y nacionales influyen."},
    {"id": 5, "text": "El sueldo de los docentes de escuelas provinciales", "level": "provincia",
     "why": "Las escuelas públicas de nivel inicial, primario y secundario dependen de la provincia."},
    {"id": 6, "text": "La Policía que patrulla tu ciudad", "level": "provincia",
     "why": "La Policía del Chaco depende del gobierno provincial."},
    {"id": 7, "text": "El servicio de agua potable de SAMEEP", "level": "provincia",
     "why": "SAMEEP es una empresa provincial."},
    {"id": 8, "text": "El impuesto a los Ingresos Brutos", "level": "provincia",
     "why": "Es el principal impuesto propio de las provincias."},
    {"id": 9, "text": "El valor del dólar y la emisión de pesos", "level": "nacion",
     "why": "La política monetaria la manejan el Banco Central y el Gobierno nacional."},
    {"id": 10, "text": "Las jubilaciones de ANSES", "level": "nacion",
     "why": "ANSES es un organismo nacional."},
    {"id": 11, "text": "El IVA que pagás en el súper", "level": "nacion",
     "why": "El IVA es un impuesto nacional; una parte vuelve a la provincia por coparticipación."},
    {"id": 12, "text": "Las relaciones con otros países", "level": "nacion",
     "why": "La política exterior es facultad exclusiva del Gobierno nacional."},
]

BY_ID = {i["id"]: i for i in ITEMS}
