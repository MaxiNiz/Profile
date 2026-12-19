"""Nombres de lugares del Chaco para ordenar lo que devuelve el geocodificador.

Los mapas de OpenStreetMap mezclan niveles: a veces la ciudad (Resistencia) viene como "district",
y el departamento (San Fernando) como "county", que el geocodificador ofrece como si fuera la localidad.
Con estas listas se decide qué es localidad, qué es barrio y qué hay que descartar.
"""
from __future__ import annotations

import unicodedata


def norm(text: str | None) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    t = t.replace("'", " ").replace("-", " ").replace(".", " ")
    for prefix in ("departamento ", "municipio de ", "municipio ", "ciudad de "):
        if t.startswith(prefix):
            t = t[len(prefix):]
    return " ".join(t.split())


# Localidades (municipios y pueblos) del Chaco. Clave normalizada -> nombre para mostrar.
_LOCALIDADES = [
    "Resistencia", "Barranqueras", "Fontana", "Puerto Vilelas", "Presidencia Roque Sáenz Peña", "Villa Ángela",
    "Charata", "General San Martín", "Juan José Castelli", "Quitilipi", "Machagai", "Las Breñas", "Villa Berthet",
    "Tres Isletas", "Presidencia de la Plaza", "Margarita Belén", "Puerto Tirol", "La Leonesa", "Las Palmas",
    "General Pinedo", "Hermoso Campo", "Corzuela", "Campo Largo", "Avia Terai", "Pampa del Infierno", "Taco Pozo",
    "Coronel Du Graty", "Santa Sylvina", "San Bernardo", "La Escondida", "Colonia Elisa", "Colonias Unidas",
    "Basail", "Charadai", "Cote Lai", "La Verde", "Lapachito", "Makallé", "Puerto Bermejo", "Puerto Eva Perón",
    "Pampa Almirón", "General Vedia", "Isla del Cerrito", "El Sauzalito", "Miraflores", "Villa Río Bermejito",
    "Fuerte Esperanza", "Comandancia Frías", "Misión Nueva Pompeya", "Ciervo Petiso", "Laguna Limpia",
    "La Clotilde", "La Tigra", "Gancedo", "General Capdevila", "Chorotis", "Samuhú", "Enrique Urien", "Napenay",
    "Concepción del Bermejo", "Pampa del Indio", "Presidencia Roca", "Los Frentones", "Río Muerto",
    "Capitán Solari", "Colonia Benítez", "Laguna Blanca", "Selvas del Río de Oro", "El Espinillo", "Zaparinqui",
    "Las Garcitas", "La Eduvigis", "Colonia Popular", "Puerto Las Palmas", "Villa Río Bermejito", "Tres Isletas",
    "Juan José Castelli", "Haumonía", "Horquilla", "Lapachito", "Ciervo Petiso", "Colonia Aborigen",
    "Presidencia Roque Saenz Peña",
]
LOCALIDADES = {norm(n): n for n in _LOCALIDADES}
# Formas cortas que usa la gente o algunos mapas.
ALIAS = {
    "saenz pena": "Presidencia Roque Sáenz Peña",
    "roque saenz pena": "Presidencia Roque Sáenz Peña",
    "pcia roque saenz pena": "Presidencia Roque Sáenz Peña",
    "castelli": "Juan José Castelli",
    "san martin": "General San Martín",
    "nueva pompeya": "Misión Nueva Pompeya",
    "pinedo": "General Pinedo",
    "vilelas": "Puerto Vilelas",
    "tirol": "Puerto Tirol",
}
LOCALIDADES["presidencia roque saenz pena"] = "Presidencia Roque Sáenz Peña"

# Los 25 departamentos: nunca son ni barrio ni localidad (salvo que la localidad se llame igual).
DEPARTAMENTOS = {norm(n) for n in [
    "Almirante Brown", "Bermejo", "Chacabuco", "Comandante Fernández", "Doce de Octubre", "12 de Octubre",
    "Dos de Abril", "2 de Abril", "Fray Justo Santa María de Oro", "General Belgrano", "General Donovan",
    "General Güemes", "Independencia", "Libertad", "Libertador General San Martín", "Maipú",
    "Mayor Luis Jorge Fontana", "Nueve de Julio", "9 de Julio", "O'Higgins", "Presidencia de la Plaza",
    "Primero de Mayo", "1° de Mayo", "Quitilipi", "San Fernando", "San Lorenzo", "Sargento Cabral", "Tapenagá",
    "Veinticinco de Mayo", "25 de Mayo",
]}
# Lo que no es lugar de nadie: provincia, país, aglomerado.
NO_LUGAR = {norm(n) for n in ["Chaco", "Provincia del Chaco", "Argentina", "Gran Resistencia", "Área Metropolitana del Gran Resistencia"]}


def localidad(name: str | None) -> str | None:
    """El nombre oficial si `name` es una localidad conocida del Chaco."""
    k = norm(name)
    return LOCALIDADES.get(k) or ALIAS.get(k)


def is_departamento(name: str | None) -> bool:
    return norm(name) in DEPARTAMENTOS


def classify(props: dict) -> tuple[str | None, str | None]:
    """(barrio, localidad) a partir de las propiedades de Photon (u otro geocodificador parecido)."""
    small_to_big = [props.get(k) for k in ("locality", "neighbourhood", "suburb", "district", "city", "town", "village")]
    loc = None
    for value in reversed(small_to_big):          # de lo más grande a lo más chico
        loc = localidad(value)
        if loc:
            break
    if not loc:
        # Localidad que no está en la lista: solo si viene como ciudad/pueblo y no es un departamento.
        for value in (props.get("city"), props.get("town"), props.get("village")):
            if value and not is_departamento(value) and norm(value) not in NO_LUGAR:
                loc = value.strip()
                break
    barrio = None
    for value in small_to_big[:4]:                # locality, neighbourhood, suburb, district
        k = norm(value)
        if not k or k in NO_LUGAR or localidad(value) or is_departamento(value) or (loc and k == norm(loc)):
            continue
        barrio = value.strip()
        break
    return (barrio[:60] if barrio else None, loc[:60] if loc else None)


def is_valid(barrio: str | None, loc: str | None) -> bool:
    """Si un par ya guardado es coherente (para corregir los que se guardaron mal)."""
    if barrio and (localidad(barrio) or is_departamento(barrio) or norm(barrio) in NO_LUGAR):
        return False
    if loc and not localidad(loc) and (is_departamento(loc) or norm(loc) in NO_LUGAR):
        return False
    return True
