# SPDX-License-Identifier: GPL-3.0-only
"""Sistema base sobre el que corre PrOSperus (Arch, Debian o Fedora): gestor de paquetes y nombres.

Todo lo que cambia entre distribuciones está aquí; el resto del escritorio no las distingue."""
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path

# Debian: refresca las listas antes de instalar (las de la ISO envejecen) y no pregunta nada.
APT_INSTALL = 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"'


@dataclass(frozen=True)
class Distro:
    key: str            # 'arch' | 'debian' | 'fedora'
    label: str          # nombre visible: «Arch», «Debian», «Fedora»
    package_suffixes: tuple  # archivos locales que sabe instalar
    gobject: str        # paquete de PyGObject (módulo Aplicaciones)
    ui_packages: str    # paquetes que necesita la interfaz

    def search_command(self, term):
        if self.key == 'arch':
            # Base de datos local: no hace falta red para buscar.
            return ['pacman', '-Ss', term]
        if self.key == 'debian':
            return ['apt-cache', 'search', term]
        return ['dnf5', '-q', '-C', 'repoquery', '--available', '--latest-limit=1',
                '--queryformat=%{name}\t%{summary}\n', f'*{term}*']

    def parse_search(self, output):
        """[{'source': 'system', 'id', 'name', 'summary'}] sin repetir nombres."""
        found, seen = [], set()
        if self.key == 'arch':
            # «extra/nombre versión [instalado]» y debajo la descripción con sangría.
            pairs, current = [], None
            for line in output.splitlines():
                if line[:1].isspace():
                    if current:
                        pairs.append((current, line.strip())); current = None
                elif '/' in line:
                    current = line.split()[0].split('/', 1)[1]
            if current:
                pairs.append((current, ''))
        elif self.key == 'debian':
            # «nombre - descripción»
            pairs = [(n.strip(), s.strip()) for n, _, s in (l.partition(' - ') for l in output.splitlines())]
        else:
            pairs = [(n.strip(), s.strip()) for n, _, s in (l.partition('\t') for l in output.splitlines())]
        for name, summary in pairs:
            if name and name not in seen:
                seen.add(name)
                found.append({'source': 'system', 'id': name, 'name': name, 'summary': summary})
        return found

    def install_command(self, packages):
        # sudo -A: sin contraseña en la imagen Live (NOPASSWD); instalado, la pide con prosperus-askpass.
        if self.key == 'arch':
            # Arch no admite actualizaciones parciales: -Syu actualiza a la vez que instala.
            return ['sudo', '-A', 'pacman', '-Syu', '--noconfirm', '--needed', *packages]
        if self.key == 'debian':
            return ['sudo', '-A', 'sh', '-c', APT_INSTALL, 'sh', *packages]
        return ['sudo', '-A', 'dnf5', 'install', '-y', *packages]

    def install_file_command(self, path):
        if self.key == 'arch':
            return ['sudo', '-A', 'pacman', '-U', '--noconfirm', path]
        if self.key == 'debian':
            # apt solo toma un archivo si la ruta lleva «/»; si no, lo busca en los repositorios.
            return ['sudo', '-A', 'sh', '-c', APT_INSTALL, 'sh', os.path.abspath(path)]
        return ['sudo', '-A', 'dnf5', 'install', '-y', path]

    def installed_command(self):
        if self.key == 'arch':
            return ['pacman', '-Qq']
        if self.key == 'debian':
            return ['dpkg-query', '-W', '-f=${Package}\n']
        return ['rpm', '-qa', '--queryformat', '%{NAME}\n']

    def upgrade_commands(self):
        """Actualizar todo en una consola visible: el gestor enseña la lista y pregunta antes.
        Respeta lo retenido (núcleo y Sway con `apt-mark hold` en Debian). Primero, PrOSperus desde GitHub."""
        system = {'arch': 'sudo pacman -Syu', 'debian': 'sudo apt-get update && sudo apt upgrade'}
        return ['if command -v prosperus-actualizar >/dev/null; then sudo prosperus-actualizar; fi',
                system.get(self.key, 'sudo dnf upgrade'),
                'if command -v flatpak >/dev/null; then sudo flatpak update; fi']

    def shell_install(self, packages):
        """Orden de instalación escrita para mostrarla en una terminal o un mensaje."""
        if self.key == 'arch':
            return 'sudo pacman -Syu --needed ' + packages
        if self.key == 'debian':
            return 'sudo apt install -y ' + packages
        return 'sudo dnf install -y ' + packages


ARCH = Distro('arch', 'Arch', ('.pkg.tar.zst', '.pkg.tar.xz'), 'python-gobject',
              'pyside6 qt6-wayland python-gobject')
DEBIAN = Distro('debian', 'Debian', ('.deb',), 'python3-gi',
                'python3-pyside6.qtwidgets python3-pyside6.qtopenglwidgets qt6-wayland python3-gi')
FEDORA = Distro('fedora', 'Fedora', ('.rpm',), 'python3-gobject',
                'python3-pyside6 qt6-qtwayland python3-gobject')


def detect(os_release=Path('/etc/os-release')):
    """Arch o Debian (o derivadas, como Ubuntu) si /etc/os-release lo dice; si no, Fedora."""
    try:
        fields = dict(line.split('=', 1) for line in os_release.read_text().splitlines() if '=' in line)
    except OSError:
        return FEDORA
    ids = (fields.get('ID', '') + ' ' + fields.get('ID_LIKE', '')).replace('"', '').split()
    if 'arch' in ids:
        return ARCH
    return DEBIAN if 'debian' in ids else FEDORA


@lru_cache(maxsize=1)
def current():
    return detect()
