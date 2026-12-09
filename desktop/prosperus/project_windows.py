# SPDX-License-Identifier: GPL-3.0-only
"""Qué aplicaciones tiene abiertas cada proyecto y con qué icono se dibujan.

Sin Qt: agrupa el árbol de Sway por espacio de trabajo (un espacio por proyecto)
y busca el icono de cada ventana en los archivos .desktop instalados.
"""
import configparser
import os
from pathlib import Path

from .window_session import DESKTOP_ID, HANDLE_ID, walk

HIDDEN_SUFFIX = ' · ocultas'


def _is_app(node):
    return (node.get('type') in ('con', 'floating_con') and (node.get('app_id') or node.get('window'))
            and node.get('app_id') not in (DESKTOP_ID, HANDLE_ID)
            and (node.get('window_properties') or {}).get('class') != DESKTOP_ID)


def app_key(node):
    """Identificador de la aplicación: app_id en Wayland, clase en X11 (XWayland)."""
    props = node.get('window_properties') or {}
    return node.get('app_id') or props.get('class') or props.get('instance') or ''


def group_by_project(tree):
    """{nombre del proyecto: [ventanas]} a partir del árbol de Sway (GET_TREE).

    Las minimizadas viven en «<proyecto> · ocultas» y cuentan para su proyecto.
    """
    projects = {}
    for ws in walk(tree):
        if ws.get('type') != 'workspace' or not ws.get('name') or ws['name'] == '__i3_scratch':
            continue
        name = ws['name']
        hidden = name.endswith(HIDDEN_SUFFIX)
        project = name[:-len(HIDDEN_SUFFIX)] if hidden else name
        for node in walk(ws):
            if _is_app(node):
                projects.setdefault(project, []).append({
                    'id': node['id'], 'name': node.get('name') or app_key(node) or 'Aplicación',
                    'app': app_key(node), 'hidden': hidden})
    return projects


def _data_dirs():
    home = os.environ.get('XDG_DATA_HOME') or str(Path.home() / '.local/share')
    system = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
    dirs = [home] + system.split(':') + ['/var/lib/flatpak/exports/share',
                                         str(Path.home() / '.local/share/flatpak/exports/share')]
    return [Path(d) / 'applications' for d in dirs if d]


def desktop_icons(dirs=None):
    """{clave en minúsculas: icono} desde los .desktop: nombre del archivo, su último
    segmento con puntos y StartupWMClass. Lo primero que aparece gana (usuario antes que sistema)."""
    icons = {}
    for folder in dirs if dirs is not None else _data_dirs():
        try:
            files = sorted(folder.rglob('*.desktop'))
        except OSError:
            continue
        for file in files:
            parser = configparser.RawConfigParser(interpolation=None, strict=False)
            parser.optionxform = str
            try:
                parser.read(file, encoding='utf-8')
                entry = parser['Desktop Entry']
            except (OSError, KeyError, configparser.Error, UnicodeDecodeError):
                continue
            icon = entry.get('Icon', '').strip()
            if not icon:
                continue
            stem = file.stem.lower()
            keys = [stem, stem.rsplit('.', 1)[-1], entry.get('StartupWMClass', '').strip().lower()]
            for key in keys:
                if key:
                    icons.setdefault(key, icon)
    return icons


def icon_name(app, icons):
    """Nombre de icono (o ruta) para un app_id/clase; si no hay .desktop, el propio id."""
    key = (app or '').lower()
    if not key:
        return ''
    for candidate in (key, key.rsplit('.', 1)[-1]):
        if candidate in icons:
            return icons[candidate]
    return app
