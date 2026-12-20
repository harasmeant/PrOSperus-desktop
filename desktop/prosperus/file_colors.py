# SPDX-License-Identifier: GPL-3.0-only
"""Color e icono de cada tipo de archivo, leídos de colores-archivos.json (el del sistema y, encima,
el de ~/.config/prosperus). Se carga una vez por sesión."""
import json
from functools import lru_cache
from pathlib import Path

DEFAULTS = Path(__file__).with_name('colores-archivos.json')
USER = Path.home() / '.config/prosperus/colores-archivos.json'


def load(*files):
    """{extensión en minúsculas: color}, el color del resto y {extensión: icono}. Un archivo roto o ausente se salta."""
    colors, rest, icons = {}, None, {}
    for file in files:
        try:
            data = json.loads(Path(file).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for group in data.get('grupos', []):
            for ext in group.get('extensiones', []):
                ext = '.' + str(ext).lower().lstrip('.')
                colors[ext] = group.get('color')
                if group.get('icono'):
                    icons[ext] = group['icono']
        rest = data.get('resto', rest)
    return colors, rest, icons


@lru_cache(maxsize=1)
def _table():
    return load(DEFAULTS, USER)


def color_for(path):
    """Color del tipo de `path` (None para carpetas: siguen con el color del tema)."""
    if path is None or Path(path).is_dir():
        return None
    colors, rest, _ = _table()
    return colors.get(Path(path).suffix.lower(), rest)


def icon_for(path):
    """Símbolo de draw_symbol para `path`: carpeta, el de su tipo o una hoja en blanco."""
    if Path(path).is_dir():
        return 'folder'
    return _table()[2].get(Path(path).suffix.lower(), 'file')
