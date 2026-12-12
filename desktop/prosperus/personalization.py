# SPDX-License-Identifier: GPL-3.0-only
"""Personalización: color de acento, esquinas, dock y reloj. Se guarda junto a Accesibilidad (QSettings «look/»)."""
from dataclasses import dataclass, fields, replace
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFormLayout, QHBoxLayout,
                               QLabel, QPushButton, QSlider, QVBoxLayout)

CORNERS = ((0.0, 'Rectas'), (0.5, 'Poco redondeadas'), (1.0, 'Normales'), (1.6, 'Muy redondeadas'))
ICON_SIZES = ((16, 'Pequeños'), (22, 'Normales'), (32, 'Grandes'))


def clock_format(now, hour24=True, seconds=False, date=True, day_text=''):
    """«15:52  ·  jue 5 nov», «3:52 p. m.» o solo la hora."""
    if hour24:
        time = now.strftime('%H:%M:%S' if seconds else '%H:%M')
    else:
        time = f'{now.hour % 12 or 12}:{now:%M}' + (f':{now:%S}' if seconds else '')
        time += ' a. m.' if now.hour < 12 else ' p. m.'
    return f'{time}  ·  {day_text}' if date else time


def scale_radii(css, factor):
    return re.sub(r'border-radius: (\d+)px', lambda m: f'border-radius: {max(0, round(int(m[1]) * factor))}px', css)


@dataclass(frozen=True)
class Look:
    accent: str = ''          # vacío: el que sale del fondo o de la carpeta
    corners: float = 1.0
    dock_opacity: int = 100   # %
    dock_icons: int = 22      # px de los iconos de la bandeja y las ventanas del dock
    dock_autohide: bool = False
    show_tray: bool = True
    show_clock: bool = True
    clock_24h: bool = True
    clock_seconds: bool = False
    clock_date: bool = True

    @classmethod
    def load(cls, settings):
        values = {}
        for f in fields(cls):
            raw = settings.value('look/' + f.name)
            if raw is None:
                continue
            try:
                values[f.name] = str(raw).lower() in ('true', '1') if f.type is bool else f.type(raw)
            except (TypeError, ValueError):
                pass  # valor estropeado: el de siempre
        look = cls(**values)
        # Solo valores ofrecidos: un archivo tocado a mano no deja el escritorio sin dock o con esquinas absurdas.
        if look.accent and not QColor.isValidColorName(look.accent):
            look = replace(look, accent='')
        if look.corners not in dict(CORNERS):
            look = replace(look, corners=1.0)
        if look.dock_icons not in dict(ICON_SIZES):
            look = replace(look, dock_icons=22)
        return replace(look, dock_opacity=max(30, min(100, look.dock_opacity)))

    def save(self, settings):
        for key, value in vars(self).items():
            settings.setValue('look/' + key, value)

    def palette(self, palette):
        if self.accent:
            palette.accent = QColor(self.accent).name()
        return palette

    def css(self, css, palette):
        css = scale_radii(css, self.corners)
        if self.dock_opacity < 100:
            c = QColor(palette.panel)
            css += f'QFrame#dock {{ background: rgba({c.red()}, {c.green()}, {c.blue()}, {self.dock_opacity / 100:.2f}); }}'
        return css

    def clock(self, now, day_text):
        return clock_format(now, self.clock_24h, self.clock_seconds, self.clock_date, day_text)


class PersonalizationDialog(QDialog):
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        look = shell.accessibility.look
        self.setWindowTitle('Personalización'); self.resize(520, 520)
        layout = QVBoxLayout(self)
        form = QFormLayout(); layout.addLayout(form)

        self.accent = look.accent
        row = QHBoxLayout()
        self.swatch = QPushButton(); self.swatch.setAccessibleName('Elegir color de acento')
        self.swatch.clicked.connect(self.pick_accent)
        automatic = QPushButton('Automático'); automatic.setToolTip('El color sale del fondo o de la carpeta.')
        automatic.clicked.connect(lambda: self.set_accent(''))
        row.addWidget(self.swatch, 1); row.addWidget(automatic)
        form.addRow('Color de acento', row)
        self.set_accent(look.accent)

        self.corners = QComboBox()
        for value, text in CORNERS:
            self.corners.addItem(text, value)
        self.corners.setCurrentIndex(self.corners.findData(look.corners))
        form.addRow('Esquinas', self.corners)

        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(30, 100); self.opacity.setValue(look.dock_opacity)
        self.opacity.setAccessibleName('Opacidad del dock')
        opacity_value = QLabel(f'{look.dock_opacity} %')
        self.opacity.valueChanged.connect(lambda v: opacity_value.setText(f'{v} %'))
        row = QHBoxLayout(); row.addWidget(self.opacity, 1); row.addWidget(opacity_value)
        form.addRow('Opacidad del dock', row)

        self.icons = QComboBox()
        for value, text in ICON_SIZES:
            self.icons.addItem(text, value)
        self.icons.setCurrentIndex(self.icons.findData(look.dock_icons))
        form.addRow('Iconos del dock', self.icons)

        self.checks = {}
        for name, text in (('dock_autohide', 'Ocultar el dock hasta acercar el ratón'),
                           ('show_tray', 'Iconos de la bandeja (Discord, Steam…) en el dock'),
                           ('show_clock', 'Reloj en la barra'),
                           ('clock_24h', 'Reloj de 24 horas'),
                           ('clock_seconds', 'Reloj con segundos'),
                           ('clock_date', 'Fecha junto a la hora')):
            box = QCheckBox(text); box.setChecked(getattr(look, name)); layout.addWidget(box)
            self.checks[name] = box

        self.status = QLabel(); self.status.setWordWrap(True); layout.addWidget(self.status)
        apply = QPushButton('Aplicar y guardar'); apply.clicked.connect(self.apply); layout.addWidget(apply)
        close = QPushButton('Cerrar'); close.clicked.connect(self.accept); layout.addWidget(close)

    def set_accent(self, name):
        self.accent = name
        self.swatch.setText(name or 'Automático')
        self.swatch.setStyleSheet(f'QPushButton {{ border-left: 18px solid {name}; }}' if name else '')

    def pick_accent(self):
        color = QColorDialog.getColor(QColor(self.accent or self.shell.colors.accent), self, 'Color de acento')
        if color.isValid():
            self.set_accent(color.name())

    def apply(self):
        look = Look(self.accent, self.corners.currentData(), self.opacity.value(), self.icons.currentData(),
                    **{name: box.isChecked() for name, box in self.checks.items()})
        options = replace(self.shell.accessibility, look=look)
        if not options.save(self.shell.settings):
            self.status.setText('No se pudieron guardar los ajustes.'); return
        self.shell.accessibility = options
        self.shell.apply_accessibility()
        self.status.setText('Ajustes aplicados y guardados.')
