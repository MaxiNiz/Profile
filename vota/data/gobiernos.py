"""Preguntas de "Gobiernos y partidos": qué hizo cada gobierno, qué leyes impulsó y de dónde vienen los partidos.

Criterios (revisarlos con el equipo antes de agregar preguntas):
- Solo hechos verificables, con la norma o el organismo como fuente.
- Equilibrio: cada gobierno aparece con decisiones celebradas y con decisiones discutidas.
- Cuando un tema está en debate (glaciares, tierras, deuda), la explicación da el argumento de cada lado.
- Nada de adjetivos sobre personas. La trivia premia saber qué pasó, no a quién votar.
"""

GOV_QUESTIONS = [
    # ------------------------------------------------------------ Deuda y FMI
    {
        "id": 101, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno le pagó por adelantado toda la deuda al FMI, en enero de 2006?",
        "options": ["Eduardo Duhalde", "Néstor Kirchner", "Fernando de la Rúa", "Carlos Menem"],
        "answer": 1,
        "explanation": "Se pagaron US$ 9.530 millones con reservas del Banco Central. Ojo con el mito de que "
                       "así 'se pagó la deuda externa': lo que se canceló fue la parte con el FMI, que era una "
                       "porción menor de la deuda total. El país siguió debiendo a bonistas y a otros organismos, "
                       "y volvió a pedirle plata al FMI en 2018.",
        "source": "Decreto 1601/2005 y Resolución conjunta 4/2006 y 1/2006",
    },
    {
        "id": 102, "category": "gobiernos", "type": "mc",
        "text": "¿Durante qué gobierno se firmó el préstamo más grande de la historia del FMI, de unos US$ 57.000 millones?",
        "options": ["Cristina Fernández de Kirchner", "Alberto Fernández", "Mauricio Macri", "Javier Milei"],
        "answer": 2,
        "explanation": "En junio de 2018 se firmó un acuerdo stand-by por US$ 50.000 millones, que en septiembre "
                       "se amplió a unos US$ 57.000 millones. Argentina llegó a recibir alrededor de US$ 44.000 "
                       "millones. El gobierno lo defendió como salida a una corrida cambiaria; sus críticos "
                       "sostienen que financió la salida de capitales.",
        "source": "FMI, comunicado de prensa 18/245 (junio de 2018) y revisión de octubre de 2018",
    },
    {
        "id": 103, "category": "gobiernos", "type": "mc",
        "text": "En 2022, ¿qué gobierno firmó un nuevo acuerdo con el FMI para refinanciar el préstamo de 2018?",
        "options": ["Alberto Fernández", "Mauricio Macri", "Javier Milei", "Cristina Fernández de Kirchner"],
        "answer": 0,
        "explanation": "Fue un acuerdo de Facilidades Extendidas por unos US$ 44.000 millones, que el Congreso "
                       "aprobó antes de su firma. Sirvió para pagar los vencimientos del préstamo anterior con "
                       "plazos más largos.",
        "source": "FMI, Acuerdo de Facilidades Extendidas con Argentina (2022)",
    },
    {
        "id": 104, "category": "gobiernos", "type": "mc",
        "text": "En abril de 2025, el gobierno de Javier Milei firmó un acuerdo con el FMI. ¿Por cuánto?",
        "options": ["US$ 9.530 millones", "US$ 57.000 millones", "US$ 20.000 millones", "US$ 3.000 millones"],
        "answer": 2,
        "explanation": "Un programa de Facilidades Extendidas de 48 meses por US$ 20.000 millones, con un primer "
                       "desembolso de US$ 12.000 millones. Ese mismo mes el gobierno levantó buena parte de las "
                       "restricciones para comprar dólares.",
        "source": "FMI, aprobación del Directorio Ejecutivo (11 de abril de 2025)",
    },
    {
        "id": 105, "category": "gobiernos", "type": "mc",
        "text": "¿Qué presidente anunció ante el Congreso la suspensión de pagos de la deuda (el default) a fines de 2001?",
        "options": ["Fernando de la Rúa", "Eduardo Duhalde", "Adolfo Rodríguez Saá", "Ramón Puerta"],
        "answer": 2,
        "explanation": "Lo anunció el 23 de diciembre de 2001, en su semana como presidente interino. Fue uno de los "
                       "cinco presidentes que tuvo el país en pocos días, tras la renuncia de De la Rúa.",
        "source": "Asamblea Legislativa, 23 de diciembre de 2001",
    },
    {
        "id": 106, "category": "gobiernos", "type": "mc",
        "text": "En 2005, ¿qué gobierno hizo el primer canje de la deuda en default, con una quita importante?",
        "options": ["Néstor Kirchner", "Carlos Menem", "Mauricio Macri", "Fernando de la Rúa"],
        "answer": 0,
        "explanation": "El canje, con Roberto Lavagna como ministro de Economía, reestructuró la mayor parte de los "
                       "bonos en default. En 2010 hubo un segundo canje. Los que no entraron (los 'holdouts') "
                       "siguieron litigando.",
        "source": "Ministerio de Economía, canje de deuda 2005",
    },
    {
        "id": 107, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno acordó en 2016 pagarles a los holdouts, los acreedores que no habían entrado a los canjes?",
        "options": ["Cristina Fernández de Kirchner", "Mauricio Macri", "Alberto Fernández", "Néstor Kirchner"],
        "answer": 1,
        "explanation": "El Congreso aprobó el acuerdo con la Ley 27.249. Para sus defensores, permitió volver a los "
                       "mercados de crédito; para sus críticos, premió a quienes habían comprado bonos baratos "
                       "para litigar (los llamados 'fondos buitre').",
        "source": "Ley 27.249 (2016)",
    },
    {
        "id": 138, "category": "gobiernos", "type": "mc",
        "text": "En 2020, ¿qué gobierno reestructuró con los bonistas privados la deuda en dólares?",
        "options": ["Mauricio Macri", "Alberto Fernández", "Javier Milei", "Cristina Fernández de Kirchner"],
        "answer": 1,
        "explanation": "La negociación, con Martín Guzmán como ministro de Economía, abarcó unos US$ 65.000 millones en "
                       "bonos bajo ley extranjera y un canje parecido de bonos bajo ley local. Estiró plazos y bajó "
                       "intereses. Sus críticos señalan que la deuda volvió a crecer después con otros acreedores.",
        "source": "Ministerio de Economía, reestructuración de deuda 2020",
    },
    # ------------------------------------------------------------ Economía
    {
        "id": 108, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ministro de Economía impulsó la Convertibilidad (un peso igual a un dólar) en 1991?",
        "options": ["Roberto Lavagna", "Domingo Cavallo", "Axel Kicillof", "Luis Caputo"],
        "answer": 1,
        "explanation": "Fue durante el gobierno de Carlos Menem, con la Ley 23.928. Terminó con la hiperinflación, "
                       "pero se volvió insostenible y cayó en la crisis de 2001-2002.",
        "source": "Ley 23.928 (1991)",
    },
    {
        "id": 109, "category": "gobiernos", "type": "mc",
        "text": "¿Durante qué gobierno se aplicó el 'corralito', que limitó cuánto efectivo se podía sacar de los bancos?",
        "options": ["Carlos Menem", "Eduardo Duhalde", "Fernando de la Rúa", "Néstor Kirchner"],
        "answer": 2,
        "explanation": "Se aplicó en diciembre de 2001 por decreto (1570/2001), con Domingo Cavallo otra vez como "
                       "ministro. Fue uno de los detonantes del estallido de ese mes.",
        "source": "Decreto 1570/2001",
    },
    {
        "id": 110, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno sacó al país de la Convertibilidad, en enero de 2002?",
        "options": ["Eduardo Duhalde", "Fernando de la Rúa", "Néstor Kirchner", "Adolfo Rodríguez Saá"],
        "answer": 0,
        "explanation": "La Ley 25.561 de Emergencia Pública terminó con el uno a uno y llevó a la pesificación de "
                       "depósitos y deudas.",
        "source": "Ley 25.561 (2002)",
    },
    {
        "id": 111, "category": "gobiernos", "type": "mc",
        "text": "En 1985, el gobierno de Raúl Alfonsín lanzó un plan contra la inflación que cambió la moneda. ¿Cómo se llamó?",
        "options": ["Plan Primavera", "Plan Austral", "Plan Bonex", "Plan Convertibilidad"],
        "answer": 1,
        "explanation": "El Plan Austral, del ministro Juan Sourrouille, reemplazó el peso argentino por el austral. "
                       "Bajó la inflación al principio, pero no logró sostenerlo.",
        "source": "Decreto 1096/1985",
    },
    {
        "id": 112, "category": "gobiernos", "type": "vf",
        "text": "El 'cepo' cambiario que restringió la compra de dólares empezó en 2011, durante el gobierno de Cristina Fernández de Kirchner.",
        "options": ["Verdadero", "Falso"], "answer": 0,
        "explanation": "Verdadero. Macri lo levantó en diciembre de 2015 y volvió a imponer restricciones en "
                       "septiembre de 2019. El gobierno de Milei liberó la compra para personas en abril de 2025.",
        "source": "Comunicaciones del Banco Central (2011, 2015, 2019 y 2025)",
    },
    {
        "id": 139, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ley de 2020 creó un aporte por única vez a los patrimonios más grandes durante la pandemia?",
        "options": ["Ley 27.605 de Aporte Solidario", "Ley 27.742 (Ley Bases)", "Ley 25.561 de Emergencia",
                    "Ley 24.241"],
        "answer": 0,
        "explanation": "La impulsó el oficialismo del gobierno de Alberto Fernández y alcanzó a patrimonios de más de "
                       "$ 200 millones de ese momento. Sus defensores lo plantearon como un esfuerzo extraordinario "
                       "de quienes más tienen; sus críticos, como un impuesto confiscatorio que llevó a juicios.",
        "source": "Ley 27.605 (2020)",
    },
    # ------------------------------------------------------------ Empresas y jubilaciones
    {
        "id": 113, "category": "gobiernos", "type": "mc",
        "text": "¿Durante qué gobierno se privatizó YPF?",
        "options": ["Raúl Alfonsín", "Carlos Menem", "Fernando de la Rúa", "Mauricio Macri"],
        "answer": 1,
        "explanation": "La Ley 24.145 de 1992 abrió la privatización. En 1999 Repsol quedó con el control de la empresa.",
        "source": "Ley 24.145 (1992)",
    },
    {
        "id": 114, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ley de 2012 expropió el 51% de las acciones de YPF que tenía Repsol?",
        "options": ["Ley 26.741", "Ley 24.145", "Ley 26.425", "Ley 27.742"],
        "answer": 0,
        "explanation": "La impulsó el gobierno de Cristina Fernández de Kirchner. En 2014 se le pagó a Repsol con "
                       "bonos por unos US$ 5.000 millones. La forma de la expropiación generó además un juicio en "
                       "Nueva York iniciado por otros accionistas.",
        "source": "Ley 26.741 (2012)",
    },
    {
        "id": 115, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno creó las AFJP, el sistema privado de jubilaciones?",
        "options": ["Carlos Menem", "Raúl Alfonsín", "Néstor Kirchner", "Eduardo Duhalde"],
        "answer": 0,
        "explanation": "La Ley 24.241 de 1993 creó un sistema mixto en el que los aportes podían ir a "
                       "administradoras privadas.",
        "source": "Ley 24.241 (1993)",
    },
    {
        "id": 116, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno eliminó las AFJP y volvió a un sistema estatal de jubilaciones en 2008?",
        "options": ["Néstor Kirchner", "Cristina Fernández de Kirchner", "Mauricio Macri", "Eduardo Duhalde"],
        "answer": 1,
        "explanation": "La Ley 26.425 traspasó los fondos al Estado (el Fondo de Garantía de Sustentabilidad de la "
                       "ANSES). Sus defensores destacaron las comisiones altas de las AFJP; sus críticos, que el "
                       "Estado pasó a usar esos fondos para otros gastos.",
        "source": "Ley 26.425 (2008)",
    },
    {
        "id": 117, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno creó la Asignación Universal por Hijo (AUH)?",
        "options": ["Néstor Kirchner", "Mauricio Macri", "Cristina Fernández de Kirchner", "Alberto Fernández"],
        "answer": 2,
        "explanation": "Se creó en 2009 por el Decreto 1602/2009 para hijos de trabajadores informales o desocupados. "
                       "Todos los gobiernos posteriores la mantuvieron.",
        "source": "Decreto 1602/2009",
    },
    # ------------------------------------------------------------ Ambiente y tierras
    {
        "id": 118, "category": "gobiernos", "type": "mc",
        "text": "¿Qué pasó con la primera Ley de Glaciares, aprobada por unanimidad en el Congreso en 2008?",
        "options": ["Entró en vigencia ese mismo año", "La vetó la presidenta Cristina Fernández de Kirchner",
                    "La declaró inconstitucional la Corte Suprema", "La derogó un decreto en 2010"],
        "answer": 1,
        "explanation": "La vetó con el Decreto 1837/2008. En 2010 el Congreso aprobó una nueva ley (26.639), que "
                       "entró en vigencia sin firma ni veto del Ejecutivo (se 'promulgó de hecho').",
        "source": "Decreto 1837/2008 y Ley 26.639 (2010)",
    },
    {
        "id": 119, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno impulsó la reforma de la Ley de Glaciares que el Congreso aprobó en 2026?",
        "options": ["Alberto Fernández", "Mauricio Macri", "Javier Milei", "Cristina Fernández de Kirchner"],
        "answer": 2,
        "explanation": "Se aprobó en el Senado en febrero (40 a 31) y en Diputados en abril de 2026 (137 votos a "
                       "favor). Protege de forma estricta los glaciares con 'aporte hídrico relevante' y da más peso "
                       "a las provincias. El gobierno y las provincias mineras dicen que trae reglas claras para "
                       "invertir; la oposición y los ambientalistas, que reduce la protección del agua.",
        "source": "Senado (26/2/2026) y Cámara de Diputados (9/4/2026)",
    },
    {
        "id": 120, "category": "gobiernos", "type": "mc",
        "text": "¿Qué limitaba la Ley de Tierras Rurales (26.737) de 2011?",
        "options": ["Cuánta tierra rural podían comprar personas o empresas extranjeras",
                    "El precio de los alquileres de campos", "La exportación de granos",
                    "Los impuestos a los productores"],
        "answer": 0,
        "explanation": "Fijaba un tope del 15% de tierra rural en manos extranjeras y prohibía que extranjeros "
                       "compraran tierras con grandes cuerpos de agua o en zonas de seguridad de frontera. Se "
                       "aprobó durante el gobierno de Cristina Fernández de Kirchner, con unanimidad en el Senado.",
        "source": "Ley 26.737 (2011)",
    },
    {
        "id": 121, "category": "gobiernos", "type": "mc",
        "text": "¿Con qué norma se derogó en 2023 la Ley de Tierras Rurales?",
        "options": ["La Ley Bases", "El DNU 70/2023", "Un fallo de la Corte Suprema", "Una ley del Congreso"],
        "answer": 1,
        "explanation": "El artículo 154 del DNU 70/2023 del gobierno de Milei la derogó. Hubo amparos en contra, pero "
                       "en 2026 la Corte Suprema revocó el fallo que la declaraba inconstitucional porque quien "
                       "demandó no estaba habilitado para hacerlo, sin decidir el fondo. Por eso hoy los topes no rigen.",
        "source": "DNU 70/2023 (art. 154) y Corte Suprema de Justicia (2026)",
    },
    {
        "id": 122, "category": "gobiernos", "type": "mc",
        "text": "¿Cuál es el argumento principal de las leyes que limitan la compra de tierras por extranjeros?",
        "options": ["Que lo exige el FMI",
                    "Proteger recursos estratégicos como el agua, la soberanía en zonas de frontera y evitar que la tierra se concentre",
                    "Cobrarles más impuestos a los extranjeros",
                    "Que la Constitución prohíbe vender tierras a extranjeros"],
        "answer": 1,
        "explanation": "Muchos países ponen límites así, como Brasil o Canadá en algunas provincias. Quienes se "
                       "oponen dicen que espantan inversiones y bajan el valor de los campos, y que alcanza con "
                       "controlar el uso del agua y de la tierra sin importar quién sea el dueño.",
        "source": "Debate parlamentario de la Ley 26.737 y del DNU 70/2023",
    },
    # ------------------------------------------------------------ Derechos humanos y Fuerzas Armadas
    {
        "id": 123, "category": "gobiernos", "type": "mc",
        "text": "¿Durante qué gobierno se hizo el Juicio a las Juntas militares de la última dictadura?",
        "options": ["Carlos Menem", "Raúl Alfonsín", "Néstor Kirchner", "Fernando de la Rúa"],
        "answer": 1,
        "explanation": "Fue en 1985, ante la Cámara Federal porteña, después del informe de la CONADEP. Fue la primera "
                       "vez que un tribunal civil juzgó a los jefes de una dictadura en la región.",
        "source": "Causa 13/84, Cámara Nacional de Apelaciones en lo Criminal y Correccional Federal",
    },
    {
        "id": 124, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno impulsó las leyes de Punto Final (1986) y Obediencia Debida (1987)?",
        "options": ["Raúl Alfonsín", "Carlos Menem", "Néstor Kirchner", "Eduardo Duhalde"],
        "answer": 0,
        "explanation": "Limitaron los juicios por crímenes de la dictadura en medio de levantamientos militares. El "
                       "Congreso las anuló en 2003 (Ley 25.779) y la Corte las declaró inconstitucionales en 2005 "
                       "(fallo Simón), lo que reabrió los juicios.",
        "source": "Leyes 23.492 y 23.521; Ley 25.779; CSJN, fallo Simón (2005)",
    },
    {
        "id": 125, "category": "gobiernos", "type": "mc",
        "text": "¿Qué presidente indultó en 1989 y 1990 a los ex comandantes condenados en el Juicio a las Juntas?",
        "options": ["Raúl Alfonsín", "Carlos Menem", "Fernando de la Rúa", "Eduardo Duhalde"],
        "answer": 1,
        "explanation": "Los indultos alcanzaron también a jefes guerrilleros. Años después, la Justicia declaró "
                       "inconstitucionales varios de esos indultos.",
        "source": "Decretos de indulto de 1989 y 1990",
    },
    {
        "id": 126, "category": "gobiernos", "type": "mc",
        "text": "¿Qué gobierno terminó con el servicio militar obligatorio, después del crimen del soldado Omar Carrasco?",
        "options": ["Raúl Alfonsín", "Carlos Menem", "Fernando de la Rúa", "Néstor Kirchner"],
        "answer": 1,
        "explanation": "Carrasco fue asesinado en el cuartel de Zapala en 1994. Ese año se sancionó la Ley 24.429 "
                       "de Servicio Militar Voluntario.",
        "source": "Ley 24.429 (1994)",
    },
    # ------------------------------------------------------------ Instituciones y elecciones
    {
        "id": 127, "category": "gobiernos", "type": "mc",
        "text": "La reforma de la Constitución de 1994 nació de un acuerdo entre dos líderes. ¿Cuáles?",
        "options": ["Perón y Balbín", "Menem y Alfonsín", "Kirchner y Duhalde", "Macri y Carrió"],
        "answer": 1,
        "explanation": "El Pacto de Olivos (1993) habilitó la reelección presidencial a cambio de reformas como el "
                       "jefe de Gabinete, el tercer senador por provincia y la autonomía de la Ciudad de Buenos Aires.",
        "source": "Ley 24.309 (1993) y Constitución Nacional (1994)",
    },
    {
        "id": 128, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ley creó las PASO, las primarias abiertas, simultáneas y obligatorias?",
        "options": ["Ley 26.571 (2009)", "Ley 8.871 (1912)", "Ley 27.781 (2024)", "Ley 24.309 (1993)"],
        "answer": 0,
        "explanation": "Fue parte de la reforma política del gobierno de Cristina Fernández de Kirchner. Para las "
                       "elecciones de 2025 el Congreso las suspendió.",
        "source": "Ley 26.571 (2009)",
    },
    {
        "id": 129, "category": "gobiernos", "type": "mc",
        "text": "¿En qué elección nacional se votó por primera vez con Boleta Única de Papel?",
        "options": ["Presidenciales 2019", "Legislativas 2021", "Presidenciales 2023", "Legislativas 2025"],
        "answer": 3,
        "explanation": "La Ley 27.781, sancionada en 2024, reemplazó las boletas de cada partido por una sola boleta "
                       "con toda la oferta. Se estrenó el 26 de octubre de 2025.",
        "source": "Ley 27.781 (2024) y Cámara Nacional Electoral",
    },
    {
        "id": 130, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ley de 2024 creó el RIGI, el régimen de incentivos para grandes inversiones?",
        "options": ["La Ley de Medios", "La Ley Bases", "La Ley de Emergencia Pública", "La Ley de Glaciares"],
        "answer": 1,
        "explanation": "La Ley 27.742, impulsada por el gobierno de Milei, también incluyó facultades delegadas, "
                       "privatizaciones y cambios laborales. Sus defensores apuntan a atraer inversiones grandes; "
                       "sus críticos, a los beneficios fiscales por 30 años.",
        "source": "Ley 27.742 (2024)",
    },
    {
        "id": 131, "category": "gobiernos", "type": "vf",
        "text": "Argentina fue el primer país de América Latina en aprobar por ley el matrimonio entre personas del mismo sexo.",
        "options": ["Verdadero", "Falso"], "answer": 0,
        "explanation": "Verdadero. La Ley 26.618 se sancionó en 2010, durante el gobierno de Cristina Fernández de "
                       "Kirchner, con votos de varios bloques.",
        "source": "Ley 26.618 (2010)",
    },
    {
        "id": 132, "category": "gobiernos", "type": "mc",
        "text": "¿Qué ley de 1884 estableció la educación primaria gratuita, obligatoria y laica?",
        "options": ["Ley Sáenz Peña", "Ley 1420", "Ley Avellaneda", "Ley Federal de Educación"],
        "answer": 1,
        "explanation": "Se sancionó durante la presidencia de Julio A. Roca y fue la base de la escuela pública argentina.",
        "source": "Ley 1420 (1884)",
    },
    # ------------------------------------------------------------ Partidos
    {
        "id": 133, "category": "gobiernos", "type": "mc",
        "text": "¿Quién fundó la Unión Cívica Radical en 1891?",
        "options": ["Hipólito Yrigoyen", "Leandro N. Alem", "Marcelo T. de Alvear", "Arturo Illia"],
        "answer": 1,
        "explanation": "Alem la fundó tras la Revolución del Parque (1890). Su sobrino Hipólito Yrigoyen fue el "
                       "primer presidente radical, elegido en 1916 con la Ley Sáenz Peña.",
        "source": "Historia institucional de la UCR",
    },
    {
        "id": 134, "category": "gobiernos", "type": "mc",
        "text": "¿A qué presidente derrocó el golpe de Estado de 1930, el primero del siglo XX?",
        "options": ["Marcelo T. de Alvear", "Hipólito Yrigoyen", "Juan D. Perón", "Arturo Frondizi"],
        "answer": 1,
        "explanation": "El 6 de septiembre de 1930 el general José F. Uriburu derrocó a Yrigoyen, en su segundo "
                       "mandato. Empezó una serie de golpes que terminó en 1983.",
        "source": "Acordada de la Corte Suprema del 10/9/1930",
    },
    {
        "id": 135, "category": "gobiernos", "type": "mc",
        "text": "¿Qué partido fundó Javier Milei para competir en las elecciones de 2021?",
        "options": ["Juntos por el Cambio", "La Libertad Avanza", "Avanza Libertad", "Unión por la Patria"],
        "answer": 1,
        "explanation": "La Libertad Avanza compitió en la Ciudad de Buenos Aires en 2021 y llegó a la presidencia en "
                       "2023. Avanza Libertad era el espacio de José Luis Espert.",
        "source": "Cámara Nacional Electoral, elecciones 2021",
    },
    {
        "id": 136, "category": "gobiernos", "type": "mc",
        "text": "¿Qué partido fundó Mauricio Macri antes de ser jefe de Gobierno porteño en 2007?",
        "options": ["PRO (Propuesta Republicana)", "Coalición Cívica", "Recrear", "UCR"],
        "answer": 0,
        "explanation": "El PRO nació a mediados de los 2000 y en 2015 formó la alianza Cambiemos con la UCR y la "
                       "Coalición Cívica, que llevó a Macri a la presidencia.",
        "source": "Cámara Nacional Electoral, registro de partidos",
    },
    {
        "id": 137, "category": "gobiernos", "type": "mc",
        "text": "El Chaco dejó de ser territorio nacional y pasó a ser provincia en 1951. ¿Bajo qué gobierno?",
        "options": ["Hipólito Yrigoyen", "Juan D. Perón", "Arturo Frondizi", "Marcelo T. de Alvear"],
        "answer": 1,
        "explanation": "La Ley 14.037 provincializó al Chaco y a La Pampa. Su primera Constitución la llamó "
                       "'Provincia Presidente Perón'; el nombre Chaco volvió después del golpe de 1955.",
        "source": "Ley 14.037 (1951)",
    },
]
