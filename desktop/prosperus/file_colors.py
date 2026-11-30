# SPDX-License-Identifier: GPL-3.0-only
"""Color de cada tipo de archivo en el mapa, leído de colores-archivos.json (el del sistema y, encima,
el de ~/.config/prosperus). Se carga una vez por sesión."""
import json
from functools import lru_cache
from pathlib import Path

DEFAULTS = Path(__file__).with_name('colores-archivos.json')
USER = Path.home() / '.config/prosperus/colores-archivos.json'


def load(*files):
    """{extensión en minúsculas: color} y el color del resto. Un archivo roto o ausente se salta."""
    colors, rest = {}, None
    for file in files:
        try:
            data = json.loads(Path(file).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for group in data.get('grupos', []):
            for ext in group.get('extensiones', []):
                colors['.' + str(ext).lower().lstrip('.')] = group.get('color')
        rest = data.get('resto', rest)
    return colors, rest


@lru_cache(maxsize=1)
def _table():
    return load(DEFAULTS, USER)


def color_for(path):
    """Color del tipo de `path` (None para carpetas: siguen con el color del tema)."""
    if path is None or Path(path).is_dir():
        return None
    colors, rest = _table()
    return colors.get(Path(path).suffix.lower(), rest)
