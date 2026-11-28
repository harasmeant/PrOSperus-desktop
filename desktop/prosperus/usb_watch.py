# SPDX-License-Identifier: GPL-3.0-only
"""Al enchufar un USB, prosperus-usb lo monta y lo enlaza solo en el proyecto que se ve; luego se abre."""
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QTimer, Signal

BY_ID = Path('/dev/disk/by-id')


def usb_disks(folder=BY_ID):
    return {p.name for p in folder.glob('usb-*') if '-part' not in p.name}


class UsbWatch(QObject):
    opened = Signal(Path)

    def __init__(self, parent, project):
        super().__init__(parent)
        self.project = project  # función: el proyecto que se ve (o el último abierto)
        self.known = usb_disks()
        self.watcher = QFileSystemWatcher([str(BY_ID)], self)
        # udev crea el disco antes que sus particiones y udisks aún no las conoce: se espera un poco.
        self.timer = QTimer(self, singleShot=True, interval=2500, timeout=self.check)
        self.watcher.directoryChanged.connect(lambda _path: self.timer.start())

    def check(self):
        current = usb_disks()
        new, self.known = current - self.known, current
        project = self.project()
        if not new or project is None:
            return
        before = set(project.glob('USB *'))
        process = QProcess(self)
        process.finished.connect(lambda *_: self.done(project, before))
        process.start('prosperus-usb', ['montar', str(project)])

    def done(self, project, before):
        added = [p for p in project.glob('USB *') if p.is_symlink() and p not in before and p.exists()]
        if added:
            self.opened.emit(added[0])
