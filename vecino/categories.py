"""Tipos de problema. `color` se usa en el mapa y en las tarjetas; `svg` es el dibujo blanco del marcador (24x24)."""

_W = 'fill="#fff"'
_S = 'fill="none" stroke="#fff" stroke-linecap="round" stroke-linejoin="round"'

CATEGORIES = {
    "bache": {"name": "Bache", "plural": "baches", "color": "#E8A400", "icon": "B",
              # cono de obra
              "svg": f'<path d="M9.6 3h4.8l4.9 15.2H4.7z" {_W}/><rect x="3" y="18.6" width="18" height="2.6" rx="1.1" {_W}/>'},
    "anegada": {"name": "Calle anegada", "plural": "calles anegadas", "color": "#1E6FD9", "icon": "A",
                # olas de agua
                "svg": f'<path d="M2.5 8.5c2.4 0 2.4-2 4.8-2s2.4 2 4.7 2 2.4-2 4.7-2 2.4 2 4.8 2M2.5 13.5c2.4 0 2.4-2 4.8-2s2.4 2 '
                       f'4.7 2 2.4-2 4.7-2 2.4 2 4.8 2M2.5 18.5c2.4 0 2.4-2 4.8-2s2.4 2 4.7 2 2.4-2 4.7-2 2.4 2 4.8 2" '
                       f'{_S} stroke-width="2.3"/>'},
    "luz": {"name": "Sin luz o alumbrado roto", "plural": "problemas de luz", "color": "#7B4FD6", "icon": "L",
            # lamparita
            "svg": f'<path d="M12 2.2a6.8 6.8 0 0 0-3.9 12.4v2.6h7.8v-2.6A6.8 6.8 0 0 0 12 2.2z" {_W}/>'
                   f'<rect x="8.4" y="18.4" width="7.2" height="2.4" rx="1.1" {_W}/>'},
    "agua": {"name": "Sin agua o pérdida", "plural": "problemas de agua", "color": "#0E9AA7", "icon": "H",
             # gota
             "svg": f'<path d="M12 2.4S5.2 10 5.2 14.6a6.8 6.8 0 0 0 13.6 0C18.8 10 12 2.4 12 2.4z" {_W}/>'},
    "basural": {"name": "Basural", "plural": "basurales", "color": "#6D7A2A", "icon": "R",
                # tacho de basura
                "svg": f'<path d="M9 2.8h6l1 2.2h4.2v2.6H3.8V5H8z" {_W}/><path d="M5.6 9h12.8l-1.3 12.2H6.9z" {_W}/>'},
    "cloaca": {"name": "Cloaca desbordada", "plural": "cloacas desbordadas", "color": "#8A5A3C", "icon": "C",
               # tapa de alcantarilla
               "svg": f'<circle cx="12" cy="12" r="8.6" {_S} stroke-width="2.4"/>'
                      f'<path d="M7.2 9.4h9.6M6.6 12h10.8M7.2 14.6h9.6" {_S} stroke-width="2"/>'},
    "otro": {"name": "Otro problema", "plural": "otros problemas", "color": "#5A6270", "icon": "?",
             # signo de atención
             "svg": f'<rect x="10.6" y="3.8" width="2.8" height="11" rx="1.4" {_W}/><circle cx="12" cy="18.8" r="1.9" {_W}/>'},
}


def valid(cat: str) -> bool:
    return cat in CATEGORIES


def icon_html(cat: str, cls: str = "cat-ico") -> str:
    """Ícono en una burbuja del color del tipo de problema (para la web)."""
    c = CATEGORIES.get(cat, CATEGORIES["otro"])
    return (f'<span class="{cls} c-{cat}" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16" '
            f'focusable="false">{c["svg"]}</svg></span>')
