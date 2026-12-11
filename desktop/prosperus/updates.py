"""Actualizaciones de PrOSperus: la versión publicada con apt o, en opciones avanzadas, una rama de GitHub.

Lo normal (Debian) es la versión publicada: el paquete prosperus-desktop del repositorio apt firmado
(scripts/publicar-apt.sh), que se actualiza junto con el núcleo y el resto del sistema. Una rama se copia
con prosperus-actualizar, para probar lo que está en desarrollo; lo que se desmarca se recuerda
(~/.config/prosperus/actualizaciones.json) y se pasa con --excluir. Todo va en una consola visible con sudo.
"""
# SPDX-License-Identifier: GPL-3.0-only
import json
import os
import shlex
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import distro
from .driver_assistant import terminal_command
from .installer import ASKPASS
from .theme_state import state_dir

REPO = 'harasmeant/PrOSperus-desktop'
PUBLISHED = 'publicada'  # en el desplegable de ramas: lo que hay en el repositorio apt
APT_URL = 'https://harasmeant.github.io/PrOSperus-desktop/apt'
APT_SOURCE = Path('/etc/apt/sources.list.d/prosperus.sources')
PACKAGE_DOC = Path('/usr/share/doc/prosperus-desktop')  # existe si PrOSperus se instaló con apt
INSTALLED = Path('/usr/share/prosperus/commit')
PREVIOUS = Path('/usr/share/prosperus/commit.anterior')  # lo escribe prosperus-actualizar
PARTS = ('desktop/prosperus/', 'image/rootfs/')  # lo que copia prosperus-actualizar
# Cambios que se usan con solo reiniciar el escritorio; lo demás (Sway, /etc…) pide cerrar sesión.
RESTART_ENOUGH = ('desktop/prosperus/', 'image/rootfs/usr/bin/', 'image/rootfs/usr/libexec/')
RESTART_DESKTOP = "pkill -f 'prosperus --root'"  # prosperus-client lo vuelve a abrir en 3 s


def config_path():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'prosperus' / 'actualizaciones.json'


def load_config():
    try:
        data = json.loads(config_path().read_text())
    except (OSError, ValueError):
        data = {}
    # «origen» sustituye a «rama» (que era siempre main): quien venga de antes pasa a la versión publicada.
    default = PUBLISHED if distro.current().key == 'debian' else 'main'
    return {'origen': data.get('origen') or default, 'excluir': list(data.get('excluir') or [])}


def save_config(config):
    path = config_path(); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2, ensure_ascii=False))


def is_excluded(path, patterns):
    return any(path == p or path.startswith(p.rstrip('/') + '/') for p in patterns)


def github(path):
    request = urllib.request.Request('https://api.github.com/repos/' + REPO + path,
                                     headers={'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def published_commit():
    """Commit de la versión publicada en el repositorio apt (lo escribe scripts/publicar-apt.sh)."""
    with urllib.request.urlopen(APT_URL + '/commit', timeout=20) as response:
        sha = response.read().decode().strip()
    if len(sha) != 40 or any(c not in '0123456789abcdef' for c in sha):
        raise ValueError('respuesta inesperada del repositorio apt')
    return sha


def remote_commit(origin):
    return published_commit() if origin == PUBLISHED else github('/commits/' + origin)['sha']


def fetch(branch, installed):
    """Ramas, commit de la rama, archivos instalables, los que cambian y los mensajes de los commits."""
    branches = sorted(b['name'] for b in github('/branches?per_page=100'))
    if distro.current().key == 'debian':
        branches.insert(0, PUBLISHED)
    remote = remote_commit(branch)
    tree = github(f'/git/trees/{remote}?recursive=1')['tree']
    files = [t['path'] for t in tree if t['type'] == 'blob' and t['path'].startswith(PARTS)]
    changed, commits = set(files), []  # sin versión instalada conocida, todo cuenta como cambio
    if installed and installed != remote:
        try:
            compare = github(f'/compare/{installed}...{remote}')
            changed = {f['filename'] for f in compare.get('files', [])}
            commits = [c['commit']['message'].splitlines()[0] for c in compare.get('commits', [])][::-1]
        except OSError:
            pass  # el commit instalado no está en GitHub (p. ej. una ISO local): se queda «todo»
    elif installed == remote:
        changed = set()
    return {'branches': branches, 'remote': remote, 'files': files, 'changed': changed, 'commits': commits}


class Fetcher(QObject):
    done = Signal(object)


class UpdatesDialog(QDialog):
    def __init__(self, parent=None, fetch=fetch, installed=None):
        super().__init__(parent)
        self.setWindowTitle('Actualizar PrOSperus'); self.resize(680, 620)
        self.fetch = fetch
        self.installed = installed if installed is not None else self.read_installed()
        self.config = load_config()
        layout = QVBoxLayout(self)

        # Vista sencilla: si hay novedades, cuáles, y un botón. Lo técnico va en «Opciones avanzadas».
        self.status = QLabel('Buscando novedades…'); self.status.setWordWrap(True)
        font = self.status.font(); font.setPointSizeF(font.pointSizeF() * 1.3); font.setBold(True)
        self.status.setFont(font); layout.addWidget(self.status)
        self.commits = QListWidget(); self.commits.setAccessibleName('Novedades')
        self.commits.setWordWrap(True); layout.addWidget(self.commits, 1)
        self.system = QCheckBox('Actualizar también el sistema y las aplicaciones (apt, flatpak)')
        self.system.setChecked(True); layout.addWidget(self.system)

        self.advanced = QWidget(); advanced = QVBoxLayout(self.advanced); advanced.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout(); row.addWidget(QLabel('Versión o rama de GitHub:'))
        self.branch = QComboBox(); self.branch.addItem(self.config['origen'])
        self.branch.setAccessibleName('Rama de GitHub que se sigue')
        self.branch.activated.connect(lambda *_: self.refresh())
        row.addWidget(self.branch, 1); advanced.addLayout(row)
        self.version = QLabel(''); self.version.setWordWrap(True); advanced.addWidget(self.version)

        self.note = note = QLabel('Desmarca lo que no quieres que se actualice (se recuerda). Lo que cambia va en negrita y con «(cambia)». '
                      'Excluir archivos sueltos del escritorio puede dejarlo a medias si dependen unos de otros.')
        note.setWordWrap(True); note.setObjectName('muted'); advanced.addWidget(note)
        self.only_changed = QCheckBox('Ver solo lo que cambia'); self.only_changed.setChecked(True)
        self.only_changed.toggled.connect(lambda *_: self.filter_tree()); advanced.addWidget(self.only_changed)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True); self.tree.setAccessibleName('Archivos que se actualizan')
        advanced.addWidget(self.tree, 1)
        self.force = QPushButton('Reinstalar todo'); self.force.setToolTip('Copia la rama entera aunque el commit sea el instalado')
        self.force.clicked.connect(lambda: self.run(force=True))
        self.undo = QPushButton('Volver a la versión anterior')
        self.undo.setToolTip('Reinstala la versión que había antes de la última actualización (hace falta Internet)')
        self.undo.clicked.connect(lambda: self.run(undo=True)); self.undo.setVisible(PREVIOUS.is_file() or PACKAGE_DOC.is_dir())
        tools = QHBoxLayout(); tools.addWidget(self.force); tools.addWidget(self.undo); tools.addStretch()
        advanced.addLayout(tools)
        self.advanced.hide(); layout.addWidget(self.advanced, 2)

        buttons = QHBoxLayout()
        self.more = QPushButton('Opciones avanzadas'); self.more.setCheckable(True)
        self.more.toggled.connect(self.advanced.setVisible); buttons.addWidget(self.more)
        buttons.addStretch()
        close = QPushButton('Cerrar'); close.clicked.connect(self.reject); buttons.addWidget(close)
        self.update_button = QPushButton('Actualizar'); self.update_button.setDefault(True)
        self.update_button.clicked.connect(lambda: self.run()); buttons.addWidget(self.update_button)
        layout.addLayout(buttons)

        self.fetcher = Fetcher(self); self.fetcher.done.connect(self.show_result)
        self.refresh()

    @staticmethod
    def read_installed():
        try:
            return INSTALLED.read_text().strip()
        except OSError:
            return ''

    def say(self, text):
        """Cambia el estado y lo anuncia al lector de pantalla, aunque el foco esté en otro sitio."""
        self.status.setText(text)
        QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self.status, text))

    def refresh(self):
        self.update_button.setEnabled(False); self.force.setEnabled(False)
        self.say('Buscando novedades…')
        branch, installed = self.branch.currentText(), self.installed

        def work():
            try:
                result = self.fetch(branch, installed)
            except (OSError, ValueError, KeyError) as error:
                result = error
            try:
                self.fetcher.done.emit(result)
            except RuntimeError:
                pass  # el diálogo se cerró antes de que respondiera GitHub
        threading.Thread(target=work, daemon=True).start()

    def show_result(self, result):
        if isinstance(result, Exception):
            self.say('No se pudo buscar novedades. ¿Hay conexión a Internet?')
            self.version.setText(f'Error al consultar GitHub: {result}'); return
        self.result = result
        current = self.branch.currentText()
        self.branch.blockSignals(True); self.branch.clear(); self.branch.addItems(result['branches'] or [current])
        self.branch.setCurrentText(current); self.branch.blockSignals(False)
        installed = self.installed[:7] or 'desconocida'
        if not result['changed']:
            self.say('PrOSperus está al día.')
            self.version.setText(f'Instalado {installed} = GitHub {result["remote"][:7]}.')
        else:
            n = len(result['commits'])
            self.say(f'Hay {n} novedades.' if n > 1 else 'Hay una versión nueva de PrOSperus.')
            self.version.setText(f'Instalado {installed} · GitHub {result["remote"][:7]}: {len(result["changed"])} archivos cambian.')
        self.commits.clear(); self.commits.addItems(result['commits'] or (['Versión instalada desconocida: se instala la rama entera.']
                                                                          if not self.installed else []))
        self.build_tree(); self.update_button.setEnabled(True); self.force.setEnabled(True)
        for widget in (self.note, self.only_changed, self.tree):  # apt instala el paquete entero
            widget.setVisible(current != PUBLISHED)

    def build_tree(self):
        self.tree.clear(); folders = {}
        bold = QFont(); bold.setBold(True)
        for path in sorted(self.result['files']):
            parent, prefix = self.tree.invisibleRootItem(), ''
            for part in path.split('/')[:-1]:
                prefix += part + '/'
                if prefix not in folders:
                    item = QTreeWidgetItem(parent, [part]); item.path = prefix.rstrip('/')
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
                    folders[prefix] = item
                parent = folders[prefix]
            leaf = QTreeWidgetItem(parent, [path.rsplit('/', 1)[-1]]); leaf.path = path
            leaf.setFlags(leaf.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            if path in self.result['changed']:
                leaf.setFont(0, bold); leaf.setText(0, leaf.text(0) + ' (cambia)')  # el lector no anuncia la negrita
            leaf.setCheckState(0, Qt.CheckState.Unchecked if is_excluded(path, self.config['excluir'])
                               else Qt.CheckState.Checked)
        self.tree.expandAll(); self.filter_tree()

    def filter_tree(self):
        def walk(item):
            if item.childCount() == 0:
                visible = not self.only_changed.isChecked() or item.path in self.result['changed']
            else:
                visible = any([walk(item.child(i)) for i in range(item.childCount())])
            item.setHidden(not visible); return visible
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            walk(root.child(i))

    def exclusions(self):
        """Lo desmarcado; una carpeta desmarcada entera cuenta como una sola entrada."""
        found = []

        def walk(item):
            state = item.checkState(0)
            if state == Qt.CheckState.Unchecked:
                found.append(item.path)
            elif state == Qt.CheckState.PartiallyChecked:
                for i in range(item.childCount()):
                    walk(item.child(i))
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            walk(root.child(i))
        return found

    def command(self, force=False, undo=False):
        published = self.branch.currentText() == PUBLISHED
        if undo and published:  # la versión publicada justo antes de la instalada (el repositorio guarda las últimas)
            commands = ['cur=$(dpkg-query -W -f=\'${Version}\' prosperus-desktop) && '
                        'prev=$(apt-cache madison prosperus-desktop | awk \'{print $3}\' | '
                        'while read -r v; do dpkg --compare-versions "$v" lt "$cur" && echo "$v"; done | sort -V | tail -1) && '
                        '[ -n "$prev" ] && sudo -A apt-get install -y --allow-downgrades "prosperus-desktop=$prev"']
        elif undo:
            commands = ['sudo -A prosperus-actualizar --deshacer']
        if undo:
            return terminal_command(commands, 'PrOSperus · Volver a la versión anterior',
                                    'Listo. Cierra sesión y vuelve a entrar para usar la versión anterior.')
        if published:  # apt: PrOSperus y, con el sistema, el núcleo (prosperus-uki rehace la imagen de arranque)
            commands = []
            if not APT_SOURCE.is_file():  # instalado antes del repositorio apt: la rama main trae su fuente y su clave
                commands.append('sudo -A prosperus-actualizar --rama main --forzar')
            commands += ['sudo -A /usr/libexec/prosperus-uki preparar',
                         'sudo -A apt-get update && sudo -A apt-get install -y ' + ('--reinstall ' if force else '') + 'prosperus-desktop']
        else:
            # -A: la contraseña en una ventana (prosperus-askpass); los sudo de después la reutilizan.
            argv = ['sudo', '-A', 'prosperus-actualizar', '--rama', self.branch.currentText()]
            argv += [a for path in self.config['excluir'] for a in ('--excluir', path)] + (['--forzar'] if force else [])
            commands = [shlex.join(argv)]
        if self.system.isChecked():
            commands += distro.current().upgrade_commands()
        if force or not all(p.startswith(RESTART_ENOUGH) for p in self.result['changed']):
            return terminal_command(commands, 'PrOSperus · Actualizar',
                                    'Listo. Cierra sesión y vuelve a entrar; si cambió el núcleo o la gráfica, reinicia.')
        return terminal_command(commands, 'PrOSperus · Actualizar',
                                'Listo. Si cambió el núcleo o la gráfica, reinicia el equipo.',
                                then=('reiniciar el escritorio y usar la versión nueva', RESTART_DESKTOP))

    def run(self, force=False, undo=False):
        if not undo:
            self.config = {'origen': self.branch.currentText(), 'excluir': self.exclusions()}
            save_config(self.config)
        try:
            subprocess.Popen(self.command(force, undo), start_new_session=True,
                             env={**os.environ, 'SUDO_ASKPASS': os.environ.get('SUDO_ASKPASS', ASKPASS)})
            self.accept()
        except OSError as error:
            self.say('No se pudo abrir la consola: ' + str(error))


class UpdateNotice(QObject):
    """Al empezar la sesión mira en segundo plano si hay versión nueva y avisa con una notificación,
    una vez por versión y sesión. Pulsar la notificación abre el diálogo."""
    open = Signal()

    def __init__(self, shell, delay=90):
        super().__init__(shell)
        self.open.connect(lambda: self.show(shell))
        threading.Thread(target=self.check, args=(delay,), daemon=True).start()

    @staticmethod
    def show(shell):
        from .shell import show_dialog
        show_dialog(UpdatesDialog(shell))

    def check(self, delay):
        time.sleep(delay)  # que no compita con el arranque del escritorio
        installed = UpdatesDialog.read_installed()
        try:
            remote = remote_commit(load_config()['origen'])
        except (OSError, ValueError, KeyError, TypeError):
            return  # sin red: ya avisará otro día
        directory = state_dir()
        seen = directory / 'novedades-avisadas' if directory else None
        if not installed or remote == installed or (seen and seen.is_file() and seen.read_text().strip() == remote):
            return
        try:
            if seen:
                seen.write_text(remote)  # el escritorio se reinicia al actualizar: no repetir el aviso
        except OSError:
            pass
        try:
            answer = subprocess.run(['notify-send', '--app-name=PrOSperus', '--action=default=Ver novedades', '--wait',
                                     'Hay una versión nueva de PrOSperus', 'Pulsa aquí para ver qué trae y actualizar.'],
                                    capture_output=True, text=True).stdout.strip()
        except OSError:
            return
        if answer == 'default':
            try:
                self.open.emit()
            except RuntimeError:
                pass  # el escritorio se cerró mientras tanto
