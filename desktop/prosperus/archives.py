# SPDX-License-Identifier: GPL-3.0-only
"""Comprimidos: al abrirlos se extraen en una carpeta con su nombre, y el comprimido se mete dentro."""
import shutil
import tarfile
import tempfile
import zipfile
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


MARGIN = 1 << 30      # deja al menos 1 GiB libre en el disco
MAX_RATIO = 200       # un comprimido normal no pasa de ~20:1; una bomba zip, miles
MAX_ENTRIES = 100_000


def unpacked_size(path, ext):
    """(bytes descomprimidos, número de archivos) leídos del índice, sin extraer nada.
    En zip es un tope fiable: zipfile no escribe más de lo declarado y comprueba el CRC."""
    if ext == '.zip':
        with zipfile.ZipFile(path) as archive:
            files = [i for i in archive.infolist() if not i.is_dir()]
            return sum(i.file_size for i in files), len(files)
    with tarfile.open(path) as archive:  # recorre el tar (descomprime en memoria por partes, no escribe)
        files = [m for m in archive.getmembers() if m.isfile()]
        return sum(m.size for m in files), len(files)


def check(path, ext, free=None):
    """Rechaza bombas zip antes de escribir nada: cabe en el disco, proporción y número de archivos."""
    size, count = unpacked_size(path, ext)
    free = shutil.disk_usage(path.parent).free if free is None else free
    if size > free - MARGIN:
        raise ValueError(f'{path.name} ocuparía {size / 1e9:.1f} GB y no cabe en el disco '
                         f'(quedan {free / 1e9:.1f} GB libres).')
    if size > 100e6 and size > MAX_RATIO * max(path.stat().st_size, 1):
        raise ValueError(f'{path.name} parece una bomba zip: pesa {path.stat().st_size / 1e6:.1f} MB '
                         f'y se convertiría en {size / 1e9:.1f} GB. No se extrae.')
    if count > MAX_ENTRIES:
        raise ValueError(f'{path.name} tiene {count} archivos; demasiados para extraerlo desde el escritorio.')


def extract(path):
    """Extrae path en <carpeta>/<nombre sin extensión>/ y mete el comprimido ahí. Devuelve la carpeta.
    Se extrae primero en una carpeta oculta: si falla, no queda nada a medias y el comprimido sigue donde estaba."""
    path = Path(path)
    ext = archive_ext(path)
    if ext is None or not path.is_file():
        raise ValueError(path.name + ' no es un comprimido que se pueda extraer.')
    stem = path.name[:-len(ext)] or 'Comprimido'
    check(path, ext)
    temp = Path(tempfile.mkdtemp(prefix='.' + stem + '.extrayendo-', dir=path.parent))
    try:
        # zip ya salta rutas absolutas y con «..»; tar necesita el filtro 'data' para lo mismo.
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
