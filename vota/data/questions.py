"""Banco de preguntas.

type "mc" = opción múltiple; type "vf" = verdadero o falso (opciones fijas).
answer = índice de la opción correcta.
Cada pregunta lleva explicación y fuente: la trivia tiene que enseñar, no solo puntuar.
Revisar los datos con el equipo antes de publicar y mantener las preguntas neutrales
(sobre hechos, reglas e instituciones; nada que premie votar por alguien).
"""

CATEGORIES = {
    "gobiernos": "Gobiernos y partidos",
    "historia": "Historia y democracia",
    "instituciones": "Instituciones",
    "elecciones": "Elecciones 2027",
    "chaco": "Chaco",
    "critico": "Pensamiento crítico",
}

VF = ["Verdadero", "Falso"]

QUESTIONS = [
    # --- Historia y democracia ---
    {
        "id": 1, "category": "historia", "type": "mc",
        "text": "¿Qué estableció la Ley Sáenz Peña de 1912?",
        "options": ["El voto femenino", "El voto secreto, universal y obligatorio para varones",
                    "La elección directa del presidente", "El voto a los 16 años"],
        "answer": 1,
        "explanation": "La Ley 8.871 hizo el voto secreto y obligatorio para los varones ciudadanos. "
                       "Hasta entonces el voto era cantado y el fraude era habitual.",
        "source": "Ley 8.871 (1912)",
    },
    {
        "id": 2, "category": "historia", "type": "mc",
        "text": "¿En qué año se sancionó la ley del voto femenino en Argentina?",
        "options": ["1912", "1947", "1983", "1994"],
        "answer": 1,
        "explanation": "La Ley 13.010 se sancionó en 1947. Las mujeres votaron por primera vez en una "
                       "elección nacional en 1951.",
        "source": "Ley 13.010 (1947)",
    },
    {
        "id": 3, "category": "historia", "type": "mc",
        "text": "¿Qué se recuerda cada 10 de diciembre en Argentina?",
        "options": ["La Revolución de Mayo", "La restauración de la democracia en 1983",
                    "La sanción de la Constitución", "El Día de la Bandera"],
        "answer": 1,
        "explanation": "El 10 de diciembre de 1983 asumió Raúl Alfonsín y terminó la última dictadura. "
                       "Desde entonces hubo gobiernos elegidos sin interrupción.",
        "source": "Efeméride nacional, 10 de diciembre de 1983",
    },
    {
        "id": 4, "category": "historia", "type": "mc",
        "text": "¿Cuándo fue la última reforma de la Constitución Nacional?",
        "options": ["1853", "1949", "1994", "2010"],
        "answer": 2,
        "explanation": "La reforma de 1994 creó, entre otras cosas, el balotaje, el tercer senador por "
                       "provincia y la figura del jefe de Gabinete.",
        "source": "Constitución Nacional, texto 1994",
    },
    {
        "id": 5, "category": "historia", "type": "mc",
        "text": "¿En qué año el Chaco dejó de ser territorio nacional y pasó a ser provincia?",
        "options": ["1884", "1951", "1966", "1983"],
        "answer": 1,
        "explanation": "La Ley 14.037 de 1951 provincializó el Chaco. Primero se llamó Provincia "
                       "Presidente Perón y en 1955 recuperó el nombre de Chaco.",
        "source": "Ley 14.037 (1951)",
    },
    {
        "id": 6, "category": "historia", "type": "mc",
        "text": "¿Qué hecho de 1924 fue declarado crimen de lesa humanidad en un juicio de 2022?",
        "options": ["La Masacre de Napalpí", "La fundación de Sáenz Peña",
                    "La llegada del ferrocarril", "La crecida del Paraná"],
        "answer": 0,
        "explanation": "En 1924 fuerzas policiales asesinaron a cientos de indígenas qom y moqoit en "
                       "Napalpí. En 2022 un Juicio por la Verdad lo declaró crimen de lesa humanidad.",
        "source": "Juzgado Federal de Resistencia, sentencia de 2022",
    },
    # --- Instituciones ---
    {
        "id": 7, "category": "instituciones", "type": "mc",
        "text": "¿Cuántos senadores nacionales elige cada provincia?",
        "options": ["1", "2", "3", "Depende de la población"],
        "answer": 2,
        "explanation": "Cada provincia y la Ciudad de Buenos Aires eligen 3 senadores: 2 para el partido "
                       "más votado y 1 para el segundo. Son 72 en total.",
        "source": "Constitución Nacional, art. 54",
    },
    {
        "id": 8, "category": "instituciones", "type": "mc",
        "text": "¿Cuántos miembros tiene la Cámara de Diputados de la Nación?",
        "options": ["72", "130", "257", "329"],
        "answer": 2,
        "explanation": "Son 257 diputados, repartidos según la población de cada distrito. Se renueva "
                       "la mitad cada dos años.",
        "source": "Ley 22.847 y Constitución Nacional, art. 45",
    },
    {
        "id": 9, "category": "instituciones", "type": "mc",
        "text": "¿Cuánto dura el mandato presidencial?",
        "options": ["4 años, con una reelección consecutiva", "6 años, sin reelección",
                    "4 años, con reelecciones ilimitadas", "5 años, con una reelección"],
        "answer": 0,
        "explanation": "Desde 1994 el mandato es de 4 años y se permite una sola reelección consecutiva.",
        "source": "Constitución Nacional, art. 90",
    },
    {
        "id": 10, "category": "instituciones", "type": "mc",
        "text": "¿Cuándo gana una fórmula presidencial en primera vuelta, sin balotaje?",
        "options": ["Con más del 50% siempre", "Con más del 45%, o con 40% y 10 puntos de ventaja",
                    "Con cualquier diferencia", "Con el 33% de los votos"],
        "answer": 1,
        "explanation": "Gana en primera vuelta con más del 45% de los votos válidos, o con al menos 40% "
                       "y 10 puntos de diferencia con el segundo. Si no, hay segunda vuelta.",
        "source": "Constitución Nacional, arts. 97 y 98",
    },
    {
        "id": 11, "category": "instituciones", "type": "vf",
        "text": "Votar es optativo para quienes tienen 16 y 17 años.",
        "options": VF, "answer": 0,
        "explanation": "Verdadero. La Ley 26.774 (2012) habilitó el voto desde los 16. Es optativo entre "
                       "16 y 17 años y obligatorio de 18 a 70.",
        "source": "Ley 26.774 (2012)",
    },
    {
        "id": 12, "category": "instituciones", "type": "mc",
        "text": "En un municipio, ¿qué órgano sanciona las ordenanzas?",
        "options": ["La Legislatura", "El Concejo Deliberante", "El Tribunal de Cuentas", "El intendente solo"],
        "answer": 1,
        "explanation": "El Concejo Deliberante es el poder legislativo del municipio: sanciona ordenanzas "
                       "y aprueba el presupuesto municipal.",
        "source": "Constitución del Chaco, régimen municipal",
    },
    {
        "id": 13, "category": "instituciones", "type": "mc",
        "text": "¿Qué es la coparticipación federal?",
        "options": ["Un impuesto provincial", "El reparto de impuestos nacionales entre Nación y provincias",
                    "Un préstamo del FMI", "Un subsidio al transporte"],
        "answer": 1,
        "explanation": "La Nación recauda impuestos como IVA y Ganancias, y una parte se reparte a las "
                       "provincias según la Ley 23.548. Es una fuente clave de recursos para el Chaco.",
        "source": "Ley 23.548 (1988)",
    },
    {
        "id": 14, "category": "instituciones", "type": "vf",
        "text": "Un intendente puede fijar el valor del dólar en su ciudad.",
        "options": VF, "answer": 1,
        "explanation": "Falso. La política monetaria y cambiaria es nacional: la manejan el Banco Central "
                       "y el Gobierno nacional.",
        "source": "Constitución Nacional, art. 75 inc. 6 y 11",
    },
    {
        "id": 15, "category": "instituciones", "type": "vf",
        "text": "El presupuesto de la provincia lo aprueba la Legislatura.",
        "options": VF, "answer": 0,
        "explanation": "Verdadero. El Poder Ejecutivo lo envía y la Legislatura lo debate y aprueba por ley. "
                       "Ahí se decide en qué se gasta la plata pública.",
        "source": "Constitución del Chaco",
    },
    # --- Elecciones 2027 ---
    {
        "id": 16, "category": "elecciones", "type": "vf",
        "text": "En 2027, el Chaco votará gobernador el mismo día que se vota presidente.",
        "options": VF, "answer": 1,
        "explanation": "Falso. La Constitución del Chaco (art. 90, inc. 7) obliga a hacer las elecciones "
                       "provinciales y municipales en una fecha separada de las presidenciales.",
        "source": "Constitución del Chaco, art. 90 inc. 7",
    },
    {
        "id": 17, "category": "elecciones", "type": "vf",
        "text": "En 2027 habrá PASO provinciales en el Chaco.",
        "options": VF, "answer": 1,
        "explanation": "Falso. En 2026 la Legislatura suspendió por un año las PASO provinciales, así que "
                       "en 2027 se vota sin primarias.",
        "source": "Legislatura del Chaco, 2026",
    },
    {
        "id": 18, "category": "elecciones", "type": "mc",
        "text": "¿Qué cargos se eligen en el Chaco en 2027?",
        "options": ["Solo presidente", "Gobernador, vice, diputados provinciales, intendentes y concejales",
                    "Solo concejales", "Jueces provinciales"],
        "answer": 1,
        "explanation": "En 2027 se renueva el Ejecutivo provincial, se eligen diputados provinciales y, en "
                       "los municipios, intendentes y concejales.",
        "source": "Gobierno del Chaco / prensa provincial, 2026",
    },
    {
        "id": 19, "category": "elecciones", "type": "mc",
        "text": "¿Qué día se vota presidente en 2027, según el Código Electoral?",
        "options": ["24 de octubre", "10 de diciembre", "25 de mayo", "1 de septiembre"],
        "answer": 0,
        "explanation": "La elección general nacional se hace el cuarto domingo de octubre: en 2027 cae el 24.",
        "source": "Código Electoral Nacional (Ley 19.945)",
    },
    {
        "id": 20, "category": "elecciones", "type": "vf",
        "text": "En las elecciones nacionales de 2025 se usó por primera vez la Boleta Única de Papel.",
        "options": VF, "answer": 0,
        "explanation": "Verdadero. La Ley 27.781 reemplazó las boletas partidarias por una sola boleta con "
                       "todas las opciones, que entrega la autoridad de mesa.",
        "source": "Ley 27.781 (2024)",
    },
    {
        "id": 21, "category": "elecciones", "type": "mc",
        "text": "¿Qué significa que una provincia 'desdobla' sus elecciones?",
        "options": ["Que vota dos veces el mismo cargo", "Que vota sus cargos en una fecha distinta a la nacional",
                    "Que anula una elección", "Que suma votos de dos partidos"],
        "answer": 1,
        "explanation": "Desdoblar es separar la elección provincial de la nacional. Así la discusión local "
                       "no queda tapada por la campaña presidencial.",
        "source": "Glosario electoral",
    },
    # --- Chaco ---
    {
        "id": 22, "category": "chaco", "type": "mc",
        "text": "Según el INDEC, en el primer semestre de 2026, ¿qué lugar ocupó Gran Resistencia en indigencia entre 31 aglomerados?",
        "options": ["El más bajo", "Mitad de tabla", "El más alto del país", "No se mide"],
        "answer": 2,
        "explanation": "Gran Resistencia registró 17,3% de indigencia, la más alta del país, y 48,6% de "
                       "pobreza, contra 32,3% del total urbano.",
        "source": "INDEC, EPH 1.er semestre 2026",
    },
    {
        "id": 23, "category": "chaco", "type": "mc",
        "text": "Además del castellano, ¿qué lenguas son oficiales en el Chaco?",
        "options": ["Guaraní y quechua", "Qom, moqoit y wichí", "Mapuche y aymara", "Ninguna otra"],
        "answer": 1,
        "explanation": "La Ley provincial 6604 (2010) declaró lenguas oficiales al qom, el moqoit y el wichí.",
        "source": "Ley provincial 6604 (2010)",
    },
    {
        "id": 24, "category": "chaco", "type": "vf",
        "text": "Entre noviembre de 2023 y agosto de 2026, el Chaco perdió más del 10% de sus empleadores privados.",
        "options": VF, "answer": 0,
        "explanation": "Verdadero. La caída fue de 13,2%, la mayor del NEA, frente a 6,3% a nivel nacional.",
        "source": "Politikon Chaco con datos de la SRT, 2026",
    },
    {
        "id": 25, "category": "chaco", "type": "mc",
        "text": "SAMEEP, la empresa que da agua potable en gran parte del Chaco, ¿de quién depende?",
        "options": ["Del municipio de Resistencia", "De la provincia", "De la Nación", "Es privada"],
        "answer": 1,
        "explanation": "SAMEEP es una empresa de la provincia. Por eso el servicio de agua es tema de la "
                       "elección provincial, no solo municipal.",
        "source": "SAMEEP",
    },
    # --- Pensamiento crítico ---
    {
        "id": 26, "category": "critico", "type": "mc",
        "text": "¿Qué debería tener una propuesta de gobierno para ser creíble?",
        "options": ["Un buen eslogan", "Costo, de dónde sale la plata, plazo y cómo se mide",
                    "El apoyo de un famoso", "Muchas promesas juntas"],
        "answer": 1,
        "explanation": "Una propuesta sin costo ni financiamiento es una expresión de deseo. Preguntá "
                       "siempre cuánto cuesta, quién paga y cómo sabremos si funcionó.",
        "source": "Criterio de evaluación de políticas públicas",
    },
    {
        "id": 27, "category": "critico", "type": "vf",
        "text": "Si un dato aparece en muchos grupos de WhatsApp, seguro es verdadero.",
        "options": VF, "answer": 1,
        "explanation": "Falso. Que algo circule mucho no lo hace cierto. Buscá la fuente original: "
                       "un organismo oficial, el texto de una ley o un medio que la cite.",
        "source": "Buenas prácticas de verificación",
    },
    {
        "id": 28, "category": "critico", "type": "mc",
        "text": "Un candidato dice 'la pobreza bajó'. ¿Qué conviene preguntar primero?",
        "options": ["Si el candidato es simpático", "Qué fuente usa, en qué período y comparado con qué",
                    "Si lo dijo en televisión", "Nada, si suena bien"],
        "answer": 1,
        "explanation": "Un mismo dato puede subir o bajar según el período que se compare. Fuente, "
                       "período y punto de comparación son lo primero.",
        "source": "Buenas prácticas de verificación",
    },
]

from vota.data.gobiernos import GOV_QUESTIONS  # noqa: E402

QUESTIONS += GOV_QUESTIONS
BY_ID = {q["id"]: q for q in QUESTIONS}


def ids_for(category: str | None) -> list[int]:
    if category and category in CATEGORIES:
        return [q["id"] for q in QUESTIONS if q["category"] == category]
    return [q["id"] for q in QUESTIONS]
