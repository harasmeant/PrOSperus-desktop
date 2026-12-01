# SPDX-License-Identifier: GPL-3.0-only
"""Ventana para dar y quitar permisos de carpeta a los programas (sandbox.py)."""
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import sandbox
from .applications import catalogue

PROJECTS = Path.home() / 'Proyectos'


def cameras():
    return sorted(str(p) for p in Path('/dev').glob('video*'))


class PermissionsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Permisos de carpetas'); self.resize(720, 460)
        self.names = {app['id']: app['name'] for app in catalogue()}
        layout = QVBoxLayout(self)
        info = QLabel('Un programa con permisos solo ve la carpeta que le das y lo que hay dentro: ni los demás '
                      'proyectos, ni los USB, ni tu carpeta personal. Cuidado: en cuanto tiene un permiso, '
                      'ya no abre nada fuera de sus carpetas. Los programas sin permisos funcionan como siempre.')
        info.setWordWrap(True); layout.addWidget(info)
        self.table = QTreeWidget(); self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels(['Programa', 'Carpeta', 'Internet', 'Cámara'])
        self.table.setAccessibleName('Permisos de carpeta de cada programa')
        self.table.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table)

        add = QHBoxLayout()
        self.app = QComboBox(); self.app.setAccessibleName('Programa')
        for app_id, name in sorted(self.names.items(), key=lambda item: item[1].casefold()):
            self.app.addItem(name, app_id)
        add.addWidget(self.app, 1)
        self.net = QCheckBox('Internet'); add.addWidget(self.net)
        self.cam = QCheckBox('Cámara'); add.addWidget(self.cam)
        give = QPushButton('Dar carpeta…'); give.clicked.connect(self.give); add.addWidget(give)
        auto = QPushButton('Automático'); auto.clicked.connect(self.give_auto); add.addWidget(auto)
        auto.setToolTip('Para visores (PDF, imágenes...): ve solo el proyecto donde abres el archivo')
        layout.addLayout(add)

        row = QHBoxLayout()
        remove = QPushButton('Quitar'); remove.clicked.connect(self.remove); row.addWidget(remove)
        row.addStretch(1)
        close = QPushButton('Cerrar'); close.clicked.connect(self.accept); row.addWidget(close)
        layout.addLayout(row)
        self.fill()

    def fill(self):
        self.table.clear()
        for perm in sandbox.load():
            if not sandbox._valid(perm):
                continue
            where = 'Automático: el proyecto donde se abra' if perm['raiz'] == sandbox.AUTO else perm['raiz']
            item = QTreeWidgetItem([self.names.get(perm['app'], perm['app']), where,
                                    'Sí' if perm.get('red') else 'No', 'Sí' if perm.get('dispositivos') else 'No'])
            item.setData(0, 256, (perm['app'], perm['raiz']))
            self.table.addTopLevelItem(item)

    def give_auto(self):
        self.give(sandbox.AUTO)

    def give(self, folder=None):
        app_id = self.app.currentData()
        if not app_id:
            return
        folder = folder or QFileDialog.getExistingDirectory(self, 'Carpeta para ' + self.app.currentText(), str(PROJECTS))
        if not folder:
            return
        devices = cameras() if self.cam.isChecked() else []
        if self.cam.isChecked() and not devices:
            QMessageBox.information(self, 'Permisos de carpetas', 'No hay ninguna cámara conectada ahora; '
                                    'vuelve a dar el permiso cuando lo esté.')
        sandbox.grant(app_id, folder, red=self.net.isChecked(), dispositivos=devices)
        self.fill()

    def remove(self):
        item = self.table.currentItem()
        if item:
            sandbox.revoke(*item.data(0, 256)); self.fill()
