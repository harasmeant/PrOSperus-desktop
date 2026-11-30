# SPDX-License-Identifier: GPL-3.0-only
"""Comprimidos: al abrirlos se extraen en una carpeta con su nombre, y el comprimido se mete dentro."""
import shutil
import tempfile
from pathlib import Path

try:
    from .file_routing import unique_target
except ImportError:  # también se ejecuta como script suelto (applications.py)
    from file_routing import unique_target

# .zip, .tar, .tar.gz, .tgz, .tar.bz2, .tar.xz… (lo que trae Python; 7z y rar no)
EXTENSIONS = tuple(ext for _, exts, _ in shutil.get_unpack_formats() for ext in exts)


def archive_ext(path):
    name = Path(path).name.lower()
    return max((ext for ext in EXTENSIONS if name.endswith(ext)), key=len, default=None)


def extract(path):
    """Extrae path en <carpeta>/<nombre sin extensión>/ y mete el comprimido ahí. Devuelve la carpeta.
    Se extrae primero en una carpeta oculta: si falla, no queda nada a medias y el comprimido sigue donde estaba."""
    path = Path(path)
    ext = archive_ext(path)
    if ext is None or not path.is_file():
        raise ValueError(path.name + ' no es un comprimido que se pueda extraer.')
    stem = path.name[:-len(ext)] or 'Comprimido'
    temp = Path(tempfile.mkdtemp(prefix='.' + stem + '.extrayendo-', dir=path.parent))
    try:
        # zip ya salta rutas absolutas y con «..»; tar necesita el filtro 'data' para lo mismo.
        # shortcut: sin límite de tamaño (una bomba zip llenaría el disco); poner tope si llegan comprimidos de fuera.
        shutil.unpack_archive(path, temp, **({} if ext == '.zip' else {'filter': 'data'}))
        inside = list(temp.iterdir())
        # «Foto.zip» que trae dentro solo «Foto/»: sin carpeta repetida.
        source = inside[0] if len(inside) == 1 and inside[0].is_dir() and inside[0].name == stem else temp
        target = unique_target(path.parent, stem)
        source.rename(target)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    path.rename(target / path.name)
    return target
