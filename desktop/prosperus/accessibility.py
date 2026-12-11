"""User preferences shared by native widgets and the painted desktop."""
# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from xml.sax.saxutils import escape

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout,
                              QLabel, QPushButton, QVBoxLayout)

from .personalization import Look


def installed(family):
    """Exacto: hasFamily da por buena una letra que solo nombra alguna regla de fontconfig.
    Qt añade «[fundición]» cuando hay varias con el mismo nombre."""
    return family in {f.split(' [')[0] for f in QFontDatabase.families()}


# Clase de datos inmutable que almacena preferencias de accesibilidad.
@dataclass(frozen=True)
class Accessibility:
    text_scale: int = 100
    large_buttons: bool = False
    high_contrast: bool = False
    single_click: bool = False
    font: str = 'DejaVu Sans'
    look: Look = field(default_factory=Look)  # Personalización

    # Carga la configuración de accesibilidad desde QSettings, validando valores seguros
    # y aplicando defaults (100) si los valores son inválidos o no están en la lista permitida.
    @classmethod
    def load(cls, settings):
        try:
            scale = int(settings.value('accessibility/text_scale', 100))
        except (ValueError, TypeError):
            scale = 100
        def flag(name):
            return str(settings.value('accessibility/' + name, 'false')).lower() in ('true', '1')
        font = str(settings.value('accessibility/font', 'DejaVu Sans'))
        return cls(scale if scale in (100, 125, 150) else 100,
                   flag('large_buttons'), flag('high_contrast'), flag('single_click'),
                   font if installed(font) else 'DejaVu Sans',  # desinstalada: la de siempre
                   Look.load(settings))

    # Guarda la configuración actual en QSettings y síncroniza con el archivo de configuración.
    # Devuelve True si el estado de escritura es NoError.
    def save(self, settings):
        for key, value in vars(self).items():
            if key != 'look':
                settings.setValue('accessibility/' + key, value)
        self.look.save(settings)
        settings.sync()
        return settings.status() == QSettings.Status.NoError

    # Escala el tamaño de fuente proporcionalmente al factor text_scale, redondeando al entero.
    def font_size(self, points):
        return round(points * self.text_scale / 100)

    # Ajusta los colores del palette a alto contraste si está activado, dejando pasar si no.
    def palette(self, palette):
        palette = self.look.palette(palette)
        if self.high_contrast:
            palette.base = palette.panel = palette.card = '#000000'
            palette.hover = '#242424'
            palette.text = palette.muted = '#ffffff'
            palette.accent = '#ffff00'
            palette.border = '#ffffff'
        return palette

    # Genera CSS personalizado modificando tamaños de fuente y estilos de enfoque/selección
    # según la configuración de accesibilidad (tamaño grande, botones grandes, contraste).
    def css(self, palette):
        css = re.sub(r'font-size: (\d+)px',
                     lambda m: f'font-size: {self.font_size(int(m[1]))}px', palette.css())
        # La letra elegida al momento; lo pintado a mano la toma de fontconfig al reiniciar el escritorio.
        css = css.replace("font-family: 'sans-serif'", f"font-family: '{self.font}'")
        # Foco visible pero suave; en notas y editores basta el cursor (el marco tapaba el texto).
        # Con alto contraste, todo lleva el marco grueso.
        boxes = 'QLineEdit:focus, QListWidget:focus, QComboBox:focus, QSpinBox:focus, QCheckBox:focus'
        if self.high_contrast:
            boxes += ', QPlainTextEdit:focus, QTextBrowser:focus'
        css += '''
        %s {
            border: %s solid %s;
        }
        QListWidget::item:selected { background: %s; color: %s; }
        ''' % (boxes, '2px' if self.high_contrast else '1px', palette.accent, palette.hover, palette.text)
        if self.large_buttons:
            css += 'QPushButton { min-height: 30px; padding: 12px 20px; }'
        return self.look.css(css, palette)


# Letras que se ofrecen, si están instaladas (paquetes fonts-atkinson-hyperlegible, fonts-opendyslexic, fonts-inter,
# fonts-ebgaramond; P052 y C059 vienen con ghostscript; Literata se baja con Fondos → Buscar en internet).
FONTS = (('DejaVu Sans', 'DejaVu Sans (la de siempre)'),
         ('Atkinson Hyperlegible', 'Atkinson Hyperlegible (letras fáciles de distinguir)'),
         ('OpenDyslexic', 'OpenDyslexic (pensada para la dislexia)'),
         ('Inter', 'Inter (moderna y compacta)'),
         ('Nimbus Sans', 'Nimbus Sans (tipo Helvetica)'),
         ('P052', 'P052 (con serifas, tipo Palatino)'),
         ('C059', 'C059 (con serifas, tipo Century, de libro de texto)'),
         ('EB Garamond', 'EB Garamond (con serifas, clásica)'),
         ('Literata', 'Literata (con serifas, pensada para leer en pantalla)'))


def fontconfig_path():
    return (Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
            / 'fontconfig' / 'conf.d' / '50-prosperus-letra.conf')


def write_fontconfig(family):
    """Hace de la letra elegida la «sans-serif» del usuario: la usan el escritorio, GTK, mako, fuzzel…
    Con la de siempre se borra el archivo y manda la configuración del sistema."""
    path = fontconfig_path()
    if family == 'DejaVu Sans':
        path.unlink(missing_ok=True); return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
                    '<!-- Escrito por PrOSperus (Accesibilidad → Letra). -->\n<fontconfig>\n'
                    f'  <alias binding="strong"><family>sans-serif</family><prefer><family>{escape(family)}</family>'
                    '</prefer></alias>\n</fontconfig>\n')


# Diálogo configurador de accesibilidad con controles de interfaz de usuario,
# vinculado al shell para aplicar cambios en tiempo real.
class AccessibilityDialog(QDialog):
    # Inicializa el diálogo, crea los controles de formulario (combinación, casillas)
    # y los enlaza con la configuración actual del shell.
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.setWindowTitle('Accesibilidad y botones'); self.resize(550, 350)
        layout = QVBoxLayout(self)
        form = QFormLayout(); layout.addLayout(form)
        self.scale = QComboBox()
        for value in (100, 125, 150):
            self.scale.addItem(f'{value} %', value)
        self.scale.setCurrentIndex(self.scale.findData(shell.accessibility.text_scale))
        form.addRow('Tamaño del texto', self.scale)
        self.font = QComboBox()
        for family, label in FONTS:
            if installed(family):
                self.font.addItem(label, family)
                self.font.setItemData(self.font.count() - 1, QFont(family), Qt.ItemDataRole.FontRole)  # muestra
        self.font.setCurrentIndex(max(0, self.font.findData(shell.accessibility.font)))
        form.addRow('Letra', self.font)
        self.large = QCheckBox('Botones grandes')
        self.contrast = QCheckBox('Alto contraste (sin fondos de imagen)')
        self.single = QCheckBox('Abrir notas y carpetas con un clic')
        for control, value in ((self.large, shell.accessibility.large_buttons),
                               (self.contrast, shell.accessibility.high_contrast),
                               (self.single, shell.accessibility.single_click)):
            control.setChecked(value); layout.addWidget(control)
        hint = QLabel('Tab y Mayús+Tab recorren los controles; Espacio activa botones. '
                      'Con clic simple, Ctrl+clic permite seleccionar sin abrir. '
                      'Los ajustes se aplican a PrOSperus y se guardan para este usuario.')
        hint.setWordWrap(True); layout.addWidget(hint)
        self.status = QLabel(); self.status.setWordWrap(True); layout.addWidget(self.status)
        apply = QPushButton('Aplicar y guardar'); apply.clicked.connect(self.apply); layout.addWidget(apply)
        close = QPushButton('Cerrar'); close.clicked.connect(self.accept); layout.addWidget(close)

    # Aplica y guarda la nueva configuración de accesibilidad en el shell,
    # actualiza el atributo de acceso y muestra un mensaje de estado.
    def apply(self):
        before = self.shell.accessibility.font
        options = Accessibility(self.scale.currentData(), self.large.isChecked(),
                                self.contrast.isChecked(), self.single.isChecked(), self.font.currentData(),
                                self.shell.accessibility.look)
        try:
            write_fontconfig(options.font)
        except OSError:
            self.status.setText('No se pudo guardar la letra.'); return
        if not options.save(self.shell.settings):
            self.status.setText('No se pudieron guardar los ajustes.'); return
        self.shell.accessibility = options
        self.shell.apply_accessibility()
        self.status.setText('Ajustes aplicados y guardados.' + (
            ' La letra nueva llega a las demás aplicaciones al abrirlas otra vez, y a todo el escritorio al reiniciarlo.'
            if options.font != before else ''))
