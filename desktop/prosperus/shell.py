"""Project desktop following the accepted Obsidian visual reference."""
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import itertools
import os
import time
import math
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QEasingCurve, QEvent, QFileSystemWatcher, QParallelAnimationGroup, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSettings, QSize, QSizeF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QInputDialog,
    QLabel, QLayout, QMenu, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSizeGrip, QSplitter, QStackedWidget,
    QTextBrowser, QVBoxLayout, QWidget, QStyle)

from . import __version__
from .appearance import (Palette, Wallpaper, draw_symbol, paint_wallpaper,
                         palette_for, symbol_icon, wallpaper_for, wallpaper_scene, wallpaper_traits)
from .model import Vault
from .corner_menu import HoverMenuButton
from .clock_calendar import ClockButton
from . import hidden_items
from .quick_settings import QuickSettings, scrollable, toggle_builtin
from PySide6.QtWidgets import QWidgetAction
from . import motion
from .charts import insert_charts
from .diagrams import insert_diagrams
from .code_blocks import separate_fences, style_code
from .math_text import math_to_html
from .theme_state import publish as publish_theme
from .file_routing import project_root
from .file_colors import color_for as file_color
from .archives import archive_ext
TINT_ALPHA = 38  # velo del color del tipo sobre el fondo de la tarjeta (0-255)
from .branches import branch, flourish
from .window_frame import attach_frame, paint_frame
from . import branch_style
from .map_layout import link_order, map_metrics, radial_slots, nearest_in_direction, separate
from .projects import ProjectDrawer, ProjectEdge
from .launcher import ApplicationBrowser, ApplicationService
from .window_manager import WindowManager
from .window_controls import HoverControls
from .window_layouts import LayoutOptions, Rect, arrange, nearest_order, screen_profile
from .file_actions import FileActions, file_drag, local_paths
from .desktop_keys import DesktopKeys, SHORTCUT_HELP
from .controls import ControlsDialog, SessionControls
from .layout_settings import LayoutDialog
from .accessibility import Accessibility, AccessibilityDialog
from .hardware import HardwareDialog
from .focus_trap import cycle_focus, focus_first
from .window_switcher import WindowSwitcher
from gi.repository import GLib
from .tray import Tray, argb_to_bgra

STYLE = Palette().css()


ICONS = {
    'Carpetas': 'folders',
    'Explorar': 'search',
    'Nueva nota': 'note-plus',
    'Nuevo proyecto': 'folder-plus',
    'Nueva carpeta': 'folder-plus',
    'Guardar': 'save',
    'Cerrar': 'close',
    'Aplicaciones': 'apps',
    'Papelera': 'trash',
    'Controles': 'sliders',
    'Ayuda · F1': 'help',
    'Actualizar': 'refresh',
    'Apagar': 'power',
    'Reiniciar': 'restart',
}

# Crea botones estilizados con iconos y acciones
def show_dialog(dialog):
    """Abre un diálogo sin bloquear el resto del escritorio. exec() lo haría modal para toda la
    aplicación y, mientras siguiera abierto, Inicio (Super) y las demás ventanas no responderían."""
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.show(); dialog.raise_(); dialog.activateWindow()


def button(text, callback, parent=None):
    widget = QPushButton(text, parent)
    widget.clicked.connect(callback)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    if text in ICONS:
        widget.setIcon(symbol_icon(ICONS[text], '#d4dbc8'))
    return widget


# Crear etiquetas con nombre para widgets
def label(text, name=None):
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


def ask_place(parent, vault, title, folder, ask_name=True):
    """Pide nombre y carpeta de destino; propone la carpeta actual. Devuelve (nombre, carpeta) o None."""
    dialog = QDialog(parent); dialog.setWindowTitle(title)
    form = QFormLayout(dialog)
    name = QLineEdit(dialog)
    if ask_name:
        form.addRow('Nombre:', name)
    places = QComboBox(dialog)
    for path in vault.folders():
        places.addItem('Inicio' if path == vault.root else ' / '.join(path.relative_to(vault.root).parts), path)
    # findData no compara objetos Path (siempre daba -1 y caía en Inicio): se busca a mano.
    places.setCurrentIndex(next((i for i in range(places.count()) if places.itemData(i) == Path(folder)), 0))
    form.addRow('Proyecto o carpeta:', places)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dialog)
    buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    (name if ask_name else places).setFocus()
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return name.text(), places.currentData()


class SafeReader(QTextBrowser):
    def loadResource(self, kind, url):
        return None


class DragTitle(QLabel):
    # Inicializa widget de título de notas con cursor de redimensionamiento
    def __init__(self, text, panel):
        super().__init__(text, panel)
        self.panel = panel
        self.offset = None
        self.setObjectName('noteTitle')
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    # Permite mover el panel al hacer clic izquierdo
    def mousePressEvent(self, event):
        self.panel.raise_()
        if event.button() == Qt.MouseButton.LeftButton:
            self.offset = event.globalPosition().toPoint() - self.panel.pos()

    # Arrastrar panel con ratón izquierdo dentro de límites
    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            pos = event.globalPosition().toPoint() - self.offset
            area = self.panel.parentWidget().rect()
            self.panel.move(max(0, min(pos.x(), area.width() - self.panel.width())),
                            max(0, min(pos.y(), area.height() - self.panel.height())))

    def mouseReleaseEvent(self, event):
        self.offset = None


# Opacidad del fondo de las notas (a petición: 40 % de transparencia).


class NotePanel(QFrame):
    # Inicializa ventana de nota con modo lectura y edición
    def __init__(self, shell, path):
        super().__init__(shell.surface)
        self.shell, self.path, self.project = shell, path, shell.folder
        self.minimized = False
        self.colors = shell.accessibility.palette(palette_for(shell.vault, path.parent))
        self.wallpaper = None if shell.accessibility.high_contrast else wallpaper_for(shell.vault, path)
        self.original = shell.vault.read(path)
        self.setObjectName('note')
        self.setStyleSheet(shell.accessibility.css(self.colors))
        self.setMinimumSize(360, 250)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 8)
        top = QHBoxLayout()
        self.caption = DragTitle(path.stem, self)
        top.addWidget(self.caption, 1)
        self.edit_button = button('Editar', self.toggle_edit)
        top.addWidget(self.edit_button)
        self.save_button = button('Guardar', self.save)
        self.save_button.hide()
        top.addWidget(self.save_button)
        self.normal_geometry = None
        # Puntos de ventana: crecen al pasar el ratón por la nota.
        self.controls = HoverControls(self, watch=self)
        self.controls.triggered.connect(lambda action: {'minimize': self.minimize, 'maximize': self.toggle_maximized,
                                                         'close': self.close_note}[action]())
        top.addWidget(self.controls)
        layout.addLayout(top)
        layout.addSpacing(12)  # sitio para el remate floral bajo el título
        self.pages = QStackedWidget()
        self.reader, self.live = SafeReader(), SafeReader()
        for reader in (self.reader, self.live):
            reader.setOpenLinks(False)
            reader.setOpenExternalLinks(False)
            reader.document().setBaseUrl(QUrl.fromLocalFile(str(path.parent) + '/'))
            reader.document().setDefaultStyleSheet('a { color: ' + self.colors.accent + '; }')
            reader.anchorClicked.connect(lambda url: shell.follow_link(url, path))
        self.render_markdown(shell.vault.markdown(path))
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName('Editar nota Markdown')
        self.editor.setPlainText(self.original)
        self.editor.textChanged.connect(self.changed)
        # Vista previa en vivo junto al editor: se redibuja al dejar de escribir.
        self.live.setAccessibleName('Vista previa en vivo')
        self.live_timer = QTimer(self, singleShot=True, interval=300)
        self.live_timer.timeout.connect(lambda: self.render_markdown(self.editor.toPlainText(), self.live))
        self.editor.textChanged.connect(self.live_timer.start)
        self.pages.addWidget(self.reader); self.pages.addWidget(self.editor)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.pages); split.addWidget(self.live)
        split.setChildrenCollapsible(False)
        self.live.hide()
        layout.addWidget(split, 1)
        footer = QHBoxLayout()
        self.state = label('Lectura · ' + str(path.relative_to(shell.vault.root)), 'muted')
        self.state.setWordWrap(True)
        footer.addWidget(self.state, 1); footer.addWidget(QSizeGrip(self))
        layout.addLayout(footer)
        self.save_shortcut = QShortcut(QKeySequence('Ctrl+S'), self)
        self.save_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.save_shortcut.activated.connect(self.save)

    @property
    def dirty(self):
        return self.editor.toPlainText() != self.original

    # Dibuja las gráficas y colorea los bloques de código de la nota
    def render_markdown(self, markdown, reader=None):
        reader, original = reader or self.reader, markdown
        scroll =reader.verticalScrollBar().value()  # al escribir, la vista previa no salta arriba
        # El nombre ya está en la cabecera del panel: no repetir un primer título igual.
        first, _, rest = markdown.lstrip().partition('\n')
        if first.startswith('# ') and first[2:].strip() == self.path.stem:
            markdown = rest
        reader.setMarkdown(math_to_html(separate_fences(markdown), self.colors.text))
        # ```grafica: tabla de datos → imagen; después, ```python, ```java…: colores por lenguaje.
        room = self.width() - 110 if reader is self.reader else reader.viewport().width() - 30
        insert_charts(reader.document(), self.colors, max(360, min(720, room)))
        # ```mermaid: se dibuja aparte y, al terminar, se repinta la nota si no ha cambiado.
        reader._markdown = original
        insert_diagrams(reader.document(), self.colors, max(360, min(720, room)),
                        lambda: reader._markdown is original and self.render_markdown(original, reader))
        style_code(reader.document(), self.colors)
        block = reader.document().begin()
        anchors = []
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    anchors.append((fragment.position(), fragment.length()))
                it += 1
            block = block.next()
        for position, length in anchors:
            cursor = QTextCursor(reader.document())
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            style = QTextCharFormat(); style.setForeground(QColor(self.colors.accent))
            style.setFontUnderline(True); cursor.mergeCharFormat(style)
        reader.verticalScrollBar().setValue(scroll)

    def changed(self):
        self.caption.setText(self.path.stem + (' *' if self.dirty else ''))
        self.state.setText('Cambios sin guardar · Ctrl+S' if self.dirty else 'Guardado · ' + self.path.name)

    # Alternar entre editar y vista previa de markdown
    def toggle_edit(self):
        editing = self.pages.currentWidget() != self.editor
        if not editing:
            self.render_markdown(self.editor.toPlainText() if self.dirty else self.shell.vault.markdown(self.path))
        self.live.setVisible(editing)
        self.pages.setCurrentWidget(self.editor if editing else self.reader)
        if editing:
            self.render_markdown(self.editor.toPlainText(), self.live)
        self.edit_button.setText('Vista previa' if editing else 'Editar')
        self.save_button.setVisible(editing or self.dirty)
        self.pages.currentWidget().setFocus()
        if not self.dirty:
            self.state.setText('Markdown · Ctrl+S para guardar' if editing else 'Lectura · ' + self.path.name)

    # Guarda la nota sin pisar cambios hechos desde fuera
    def save(self):
        if not self.dirty:
            return True
        try:
            text = self.editor.toPlainText()
            self.shell.vault.save_note(self.path, text, self.original)
            self.original = text
            self.changed()
            self.render_markdown(self.shell.vault.markdown(self.path))
            self.shell.status.setText('Guardado: ' + self.path.name)
            return True
        except (OSError, ValueError) as error:
            self.state.setText(str(error))
            return False

    # Maneja cierre con cambios no guardados
    def focusNextPrevChild(self, next):
        # La nota es un trozo del escritorio, no una ventana: sin esto Tab salta al mapa.
        return cycle_focus(self, next) or super().focusNextPrevChild(next)

    def can_close(self):
        if not self.dirty:
            return True
        self.restore()
        answer = QMessageBox.question(self, 'Cambios sin guardar', '¿Guardar los cambios de «' + self.path.stem + '»?',
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        return self.save() if answer == QMessageBox.StandardButton.Save else answer == QMessageBox.StandardButton.Discard

    def toggle_maximized(self, checked=False, maximized=None):
        """Ocupa todo el escritorio o vuelve al tamaño anterior."""
        maximized = self.normal_geometry is None if maximized is None else maximized
        if maximized:
            if self.normal_geometry is None:
                self.normal_geometry = self.geometry()
            self.setGeometry(self.shell.surface.rect())
        elif self.normal_geometry is not None:
            self.setGeometry(self.normal_geometry); self.normal_geometry = None
        self.controls.set_maximized(self.normal_geometry is not None)
        self.raise_()

    # Ocultar la ventana y actualizar el dock
    def minimize(self):
        self.minimized = True
        self.hide()
        self.shell.update_dock()

    # Hace visible ventana minimizada
    def restore(self):
        self.minimized = False
        self.show(); self.raise_()
        self.pages.currentWidget().setFocus()
        self.shell.update_dock()

    # Cerrar nota y actualizar el dock
    def close_note(self):
        if not self.can_close():
            return
        self.shell.panels.pop(self.path, None)
        self.hide(); self.deleteLater()
        if self.shell.windows.mode == 'fibonacci':
            self.shell.arrange_notes()
        self.shell.update_dock()
        self.shell.surface.setFocus()

    # Fondo de la nota con su marco y filigrana
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath(); clip.addRoundedRect(rect, 12, 12); p.setClipPath(clip)
        # Opaco, en el tono del proyecto: lo translúcido parpadea al copiar entre gráficas (NVIDIA 550).
        p.fillRect(rect, QColor(self.colors.panel))
        if not self.minimized and not self.shell.accessibility.high_contrast:
            # Remate floral bajo el título, en el estilo de las ramas del fondo de la nota.
            vine = QColor(self.colors.text); vine.setAlphaF(.28)
            traits = None
            if self.wallpaper:
                try:
                    traits = wallpaper_traits(self.wallpaper, self.wallpaper.stat().st_mtime_ns)
                except OSError:
                    pass
            flourish(p, rect.left() + 18, rect.right() - 18, self.pages.parentWidget().geometry().top() - 9, vine,
                     len(self.path.stem), traits)
        p.setClipping(False)
        if self.shell.accessibility.high_contrast:
            p.setPen(QPen(QColor(self.colors.border), 1.5)); p.drawRoundedRect(rect, 12, 12)
        else:
            # Borde en el color de resalte del fondo y filigrana en dos esquinas (estilo de sus ramas).
            if not self.minimized:
                paint_frame(p, rect, self.colors, traits, 12, len(self.path.stem))


class MapNode(QPushButton):
    # Tarjeta del mapa: una carpeta o nota, o el centro con la carpeta actual
    def __init__(self, surface, path=None, center=False):
        super().__init__(surface)
        self.surface, self.path, self.center = surface, path, center
        self.title, self.subtitle = '', ''
        self.hidden = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName('Carpeta actual' if center else path.name)
        if not center:
            self.setToolTip(str(path.relative_to(surface.shell.vault.root)))

    def compact(self):
        return not self.center and self.path.is_dir() and not self.surface.expanding

    # Seleccionar ruta con Control al hacer clic izquierdo
    def mousePressEvent(self, event):
        if not self.center and event.button() == Qt.MouseButton.LeftButton:
            self.surface.select(self.path, bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
            self.press = event.position().toPoint()
        super().mousePressEvent(event)

    # Asignar foco al widget al pasar el ratón si no está centrado ni arrastrado
    def enterEvent(self, event):
        # Con el ratón encima, Enter abre esta tarjeta: pasa a ser la seleccionada (si no hay
        # varias elegidas con Ctrl), para que nunca haya dos tarjetas resaltadas a la vez.
        if not self.center and self.surface.dragging is None:
            if len(self.surface.selection) <= 1 and self.surface.selection != [self.path]:
                self.surface.select(self.path)
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().enterEvent(event)

    # Permite arrastrar tarjetas y encajar en hueco más cercano al soltar
    def mouseMoveEvent(self, event):
        press = getattr(self, 'press', None)
        if (press is not None and event.buttons() & Qt.MouseButton.LeftButton
                and (self.surface.dragging is self or (event.position().toPoint() - press).manhattanLength() >= QApplication.startDragDistance())):
            # Arrastre del sistema: soltada en otra aplicación la abre ahí (Okular, Zen…);
            # soltada en el escritorio encaja en el hueco más cercano (Surface.dropEvent).
            selection = self.surface.selection
            paths = list(selection) if self.path in selection else [self.path]
            self.press = None; self.surface.dragging = self; self.surface.drag_hotspot = press
            file_drag(self, paths, press)
            self.surface.dragging = None; self.surface.end_hover(); self.setDown(False)
            return
        super().mouseMoveEvent(event)

    # Volver a carpeta anterior o abrir nodo al doble clic izquierdo
    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event); return
        if self.center:
            # Doble clic en el centro: volver a la carpeta anterior.
            self.surface.close_node()
        elif not self.surface.shell.accessibility.single_click:
            self.surface.open_node(self)
        event.accept()

    # Abrir nodo al soltar botón izquierdo sin arrastrar
    def mouseReleaseEvent(self, event):
        self.press = None
        open_path = (not self.center and event.button() == Qt.MouseButton.LeftButton
                     and self.rect().contains(event.position().toPoint())
                     and event.modifiers() == Qt.KeyboardModifier.NoModifier
                     and self.surface.shell.accessibility.single_click)
        super().mouseReleaseEvent(event)
        if open_path:
            self.surface.open_node(self)

    # Tab y las flechas comparten una sola selección: llegar con Tab también selecciona.
    # Con ratón no, para no deshacer la selección múltiple con Ctrl+clic.
    def focusInEvent(self, event):
        super().focusInEvent(event)
        if (not self.center and self.surface.selection != [self.path]
                and event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)):
            self.surface.select(self.path)

    # Procesa teclas para navegar y seleccionar nodos
    def keyPressEvent(self, event):
        if not self.center and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.surface.open_node(self)
        elif not self.center and event.key() == Qt.Key.Key_Space:
            self.surface.select(self.path, bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            dir_map = {
                Qt.Key.Key_Left: 'left',
                Qt.Key.Key_Right: 'right',
                Qt.Key.Key_Up: 'up',
                Qt.Key.Key_Down: 'down'
            }
            self.surface.focus_direction(self.path, dir_map[event.key()])
        else:
            super().keyPressEvent(event)

    # Selecciona ruta no seleccionada y muestra menú contextual
    def contextMenuEvent(self, event):
        if self.path and self.path not in self.surface.selection:
            self.surface.select(self.path)
        self.surface.show_menu(event.globalPos())

    # Dibujar elementos del escritorio con estilo y estado actual
    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hidden:
            p.setOpacity(.55)  # carpeta oculta vista con «Mostrar ocultos»
        colors = self.surface.shell.colors
        selected = self.path in self.surface.selection
        # Un solo resalte: la tarjeta con el foco (teclado o ratón). Las demás seleccionadas solo
        # se resaltan cuando hay varias (Ctrl+clic); el ratón quieto encima no cuenta.
        if len(self.surface.selection) == 1 and not self.hasFocus() and isinstance(QApplication.focusWidget(), MapNode):
            selected = False
        selected = selected or self.surface.armed is self  # destino del arrastre: entrará dentro al soltar
        fill = QColor(colors.hover if selected or self.hasFocus() else colors.card)
        fill.setAlpha(255 if self.surface.shell.accessibility.high_contrast else (235 if self.center else 220))
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(fill); p.setPen(QPen(QColor(colors.accent if selected or self.hasFocus() else colors.border), 2.5 if selected else 1.2))
        p.drawRoundedRect(rect, 13, 13)
        if self.compact():
            # Carpeta del mapa: solo el nombre; su contenido sale en ramas.
            draw_symbol(p, QRectF(12, self.height() / 2 - 9, 18, 18), 'folder', colors.accent)
            p.setPen(QColor(colors.text))
            p.setFont(QFont(colors.font, self.surface.shell.accessibility.font_size(10), QFont.Weight.Bold))
            text = p.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, self.width() - 46)
            p.drawText(QRectF(36, 0, self.width() - 44, self.height()), Qt.AlignmentFlag.AlignVCenter, text)
            return
        kind = 'folder' if self.center or self.path.is_dir() else 'note'
        tint = None if self.center else file_color(self.path)
        if tint:
            veil = QColor(tint); veil.setAlpha(TINT_ALPHA)  # el fondo toma un poco del color de su tipo
            outline = QColor(colors.accent) if selected or self.hasFocus() else QColor(tint)
            p.setBrush(veil); p.setPen(QPen(outline, 2.5 if selected else 1.2)); p.drawRoundedRect(rect, 13, 13)
        draw_symbol(p, QRectF(self.width() / 2 - 10, 10, 20, 20), kind, tint or colors.accent)
        p.setPen(QColor(colors.text))
        font_size = self.surface.shell.accessibility.font_size
        p.setFont(QFont(colors.font, font_size(13 if self.center else 10), QFont.Weight.Bold if self.center else QFont.Weight.Normal))
        text = p.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, self.width() - 20)
        p.drawText(QRectF(10, 34, self.width() - 20, self.height() - 59), Qt.AlignmentFlag.AlignCenter, text)
        p.setFont(QFont(colors.font, font_size(8))); p.setPen(QColor(colors.muted))
        p.drawText(QRectF(8, self.height() - 22, self.width() - 16, 17), Qt.AlignmentFlag.AlignCenter, self.subtitle)


class LeafNode(QPushButton):
    """Archivo o subcarpeta que sale de una carpeta del mapa."""
    # Hoja del mapa: nota o carpeta pequeña que cuelga de su rama
    def __init__(self, surface, parent_node, path=None, more=0):
        super().__init__(surface)
        self.surface, self.parent_node, self.path = surface, parent_node, path
        self.total, self.folded = more, False  # total: entradas de la carpeta (solo en «+N más»)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if path is None:
            self.set_more(more)
        else:
            self.text_value = path.name if path.is_dir() or path.suffix.lower() != '.md' else path.stem
            self.setToolTip(str(path.relative_to(surface.shell.vault.root)))
            self.setAccessibleName(self.text_value)
        self.clicked.connect(self.open)

    def set_more(self, count):
        self.text_value = f'+{count} más'
        self.setToolTip(self.text_value); self.setAccessibleName(self.text_value); self.update()

    def mousePressEvent(self, event):
        self.press = event.position().toPoint() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    # Arrastrar la hoja a otra aplicación para abrirla allí (dentro del escritorio no hace nada)
    def mouseMoveEvent(self, event):
        press = getattr(self, 'press', None)
        if (self.path is not None and press is not None and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position().toPoint() - press).manhattanLength() >= QApplication.startDragDistance()):
            self.press = None
            file_drag(self, [self.path], press); self.setDown(False)
            return
        super().mouseMoveEvent(event)

    def open(self):
        # «+N más» entra en la carpeta; el resto abre el archivo o la subcarpeta.
        self.surface.open_node(self.parent_node) if self.path is None else self.surface.shell.activate(self.path)

    # Dibujar elementos visuales del escritorio
    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.surface.shell.colors
        armed = self.surface.armed is self  # destino del arrastre
        fill = QColor(colors.hover if self.underMouse() or armed else colors.card); fill.setAlpha(200)
        tint = file_color(self.path)  # tipo de archivo: icono y borde del color de su grupo
        p.setBrush(fill); p.setPen(QPen(QColor(colors.accent) if armed else QColor(tint or colors.border), 2.5 if armed else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), self.height() / 2, self.height() / 2)
        if tint:
            veil = QColor(tint); veil.setAlpha(TINT_ALPHA)
            p.setBrush(veil); p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), self.height() / 2, self.height() / 2)
        if self.path is not None:
            draw_symbol(p, QRectF(8, self.height() / 2 - 7, 14, 14), 'folder' if self.path.is_dir() else 'note', tint or colors.accent)
        p.setPen(QColor(colors.text if self.path is not None else colors.muted))
        p.setFont(QFont(colors.font, self.surface.shell.accessibility.font_size(8)))
        left = 26 if self.path is not None else 10
        text = p.fontMetrics().elidedText(self.text_value, Qt.TextElideMode.ElideRight, self.width() - left - 8)
        p.drawText(QRectF(left, 0, self.width() - left - 6, self.height()), Qt.AlignmentFlag.AlignVCenter, text)


class Surface(QWidget):
    LEAVES = 4
    HOLD_MS = 1000
    # Inicializa escritorio con nodos y soporte de arrastrar
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.nodes = []
        self.selection = []
        self.setAcceptDrops(True)
        self.setMinimumSize(640, 340)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.leaves = []
        self.expanding = None
        self.dragging = None
        self.manual = {}  # carpeta → {ruta: hueco} elegido arrastrando (solo esta sesión)
        # Arrastrar encima de una carpeta: soltar rápido cambia el hueco; tras HOLD_MS se resalta y entra dentro.
        self.hovered = self.armed = None
        self.hold = QTimer(self, singleShot=True, interval=self.HOLD_MS, timeout=lambda: self.set_armed(self.hovered))
        self.center = MapNode(self, center=True)
        self.center.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def build_leaves(self):
        """Crea las ramas de contenido de cada carpeta visible en el mapa."""
        for leaf in self.leaves:
            leaf.hide(); leaf.deleteLater()
        self.leaves = []
        for node in self.nodes:
            if not node.path.is_dir():
                continue
            try:
                inside = self.shell.desktop_entries(node.path)
            except (OSError, ValueError):
                continue
            for path in inside[:self.LEAVES]:
                self.leaves.append(LeafNode(self, node, path))
            self.leaves.append(LeafNode(self, node, more=len(inside)))  # arrange() decide cuántas caben
        self.fold_leaves(self.LEAVES)
        self.compute_links()

    def fold_leaves(self, shown):
        """Enseña las `shown` primeras hojas de cada carpeta; «+N más» cuenta las demás."""
        index = {}
        for leaf in self.leaves:
            if leaf.path is None:
                leaf.set_more(leaf.total - shown)
                leaf.folded = leaf.total <= shown
            else:
                index[leaf.parent_node] = index.get(leaf.parent_node, -1) + 1
                leaf.folded = index[leaf.parent_node] >= shown
            leaf.setVisible(not leaf.folded)

    # Animar transición al abrir directorio
    def open_node(self, node):
        if not node.path.is_dir():
            self.shell.activate(node.path)
            return
        if getattr(self, 'morph', None) is not None:
            return
        # Geometrías iniciales antes de navegar
        start_center = QRect(node.geometry())
        leaf_starts = {
            leaf.path: leaf.geometry().center()
            for leaf in self.leaves
            if leaf.parent_node is node and leaf.path is not None
        }
        # Navega y reconstruye el mapa
        self.shell.navigate(node.path)
        if self.shell.folder != node.path:
            return
        # Oculta hojas durante la animación
        for leaf in self.leaves:
            leaf.hide()
        # Grupo de animaciones paralelas
        group = QParallelAnimationGroup(self)
        # Animación del centro
        center_anim = QPropertyAnimation(self.center, b'geometry', self)
        center_anim.setDuration(450)
        center_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        center_anim.setStartValue(start_center)
        center_anim.setEndValue(self.center.geometry())
        center_anim.valueChanged.connect(lambda *_: self.update())
        group.addAnimation(center_anim)
        # Animaciones de los nodos
        for n in self.nodes:
            final_geo = n.geometry()
            start_pos = leaf_starts.get(n.path, start_center.center())
            start_rect = QRect(start_pos, final_geo.size())
            start_rect.moveCenter(start_pos)
            anim = QPropertyAnimation(n, b'geometry', self)
            anim.setDuration(450)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(start_rect)
            anim.setEndValue(final_geo)
            anim.valueChanged.connect(lambda *_: self.update())
            group.addAnimation(anim)
        # Limpieza al terminar
        def finished():
            self.morph = None
            for leaf in self.leaves:
                leaf.show()
            self.arrange()
            motion.fade_in(self.leaves, 220, 18, self.update)
            topmost = min(self.nodes, key=lambda n: n.geometry().y()) if self.nodes else None
            self.select_widget(topmost)
            self.update()
        group.finished.connect(finished)
        self.morph = group
        group.start()

    def slide_page(self, direction):
        """Cambio de página: las tarjetas entran desde el lado al que se avanza, con fundido."""
        moving = [w for w in self.nodes + self.leaves if w.isVisible()]
        for widget in moving:
            motion.slide_in(widget, QPoint(90 * direction, 0), 300).valueChanged.connect(lambda *_: self.update())
        motion.fade_in(moving, 240, 14, self.update)

    # Seleccionar elementos para copiar, pegar o abrir
    def select(self, path, toggle=False):
        if toggle:
            if path in self.selection:
                self.selection.remove(path)
            else:
                self.selection.append(path)
        else:
            self.selection = [path] if path else []
        for node in self.nodes:
            node.update()
        self.shell.status.setText(f'{len(self.selection)} seleccionados · Ctrl+C copiar · Ctrl+V pegar · Doble clic para abrir')

    # Selecciona todos los nodos del escritorio
    def select_all(self):
        self.selection = [node.path for node in self.nodes]
        for node in self.nodes:
            node.update()

    # Maneja teclas de dirección y activa elementos seleccionados
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            dir_map = {
                Qt.Key.Key_Left: 'left',
                Qt.Key.Key_Right: 'right',
                Qt.Key.Key_Up: 'up',
                Qt.Key.Key_Down: 'down'
            }
            self.focus_direction(self.selection[-1] if self.selection else None, dir_map[event.key()])
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and len(self.selection) == 1:
            self.shell.activate(self.selection[0])
        else:
            super().keyPressEvent(event)

    # Deselecciona y enfoca al presionar botón izquierdo
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.select(None); self.setFocus()
        super().mousePressEvent(event)

    def show_menu(self, position):
        menu = self.shell.files.menu(self, list(self.selection), self.shell.folder, desktop=True)
        menu.exec(position); menu.deleteLater()

    def contextMenuEvent(self, event):
        self.show_menu(event.globalPos())

    def dragEnterEvent(self, event):
        if isinstance(event.source(), LeafNode):
            event.ignore(); return
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.DropAction.CopyAction); event.accept()

    def dragged_paths(self, widget):
        return list(self.selection) if widget.path in self.selection else [widget.path]

    def folder_under(self, widget, here):
        """Carpeta del mapa bajo el centro de la tarjeta arrastrada; nunca ella misma ni algo de dentro."""
        moving = self.dragged_paths(widget)
        return next((w for w in self.nodes + self.leaves if w is not widget and w.isVisible()
                     and getattr(w, 'path', None) is not None and w.path.is_dir() and w.geometry().contains(here)
                     and not any(w.path.is_relative_to(p) for p in moving)), None)

    def set_armed(self, widget):
        previous, self.armed = self.armed, widget
        for w in (previous, widget):
            if w is not None:
                w.update()

    def end_hover(self):
        self.hold.stop(); self.hovered = None; self.set_armed(None)

    def dragMoveEvent(self, event):
        if event.source() is not None and event.source() is self.dragging:
            here = event.position().toPoint() - self.drag_hotspot + self.dragging.rect().center()
            folder = self.folder_under(self.dragging, here)
            if folder is not self.hovered:
                self.end_hover(); self.hovered = folder
                if folder is not None:
                    self.hold.start()
        event.accept()

    def dragLeaveEvent(self, event):
        self.end_hover()

    # Copiar archivos arrastrados a la carpeta correcta
    def dropEvent(self, event):
        if event.source() is not None and event.source() is self.dragging:
            # Tarjeta propia: no se copia, cambia de hueco o entra en la carpeta de debajo.
            self.dragging.move(event.position().toPoint() - self.drag_hotspot)
            event.setDropAction(Qt.DropAction.CopyAction); event.accept()
            self.drop(self.dragging); return
        try:
            paths = local_paths(event.mimeData())
            if paths:
                node = self.childAt(event.position().toPoint())
                destination = node.path if isinstance(node, MapNode) and node.path and node.path.is_dir() else self.shell.folder
                self.shell.files.transfer(paths, destination)
                event.setDropAction(Qt.DropAction.CopyAction); event.accept()
        except ValueError as error:
            self.shell.status.setText(str(error))

    # Organiza tarjetas y hojas en disposición radial ajustada al espacio
    def arrange(self):
        width, height = self.width(), self.height()
        m = map_metrics(width, height)
        nw, nh, cw, fw, fh, lw, lh = (m[k] for k in ('nw', 'nh', 'cw', 'fw', 'fh', 'lw', 'lh'))
        self.center.setGeometry((width - cw) // 2, (height - nh - 8) // 2, cw, nh + 8)

        def clamp(x, y, w, h):
            return QRect(round(max(4, min(width - w - 4, x - w / 2))), round(max(4, min(height - h - 4, y - h / 2))), w, h)

        # Radios equiespaciados (3, 4, … hasta PAGE_SIZE por página, como en el prototipo).
        # Los enlaces solo deciden el orden: las notas más enlazadas caen en radios vecinos.
        self.slots = radial_slots(len(self.nodes), width / 2, height / 2, m['rx'], m['ry'])
        manual = self.manual.setdefault(self.shell.folder, {})
        self.slot_of, used = {}, set()
        for widget in self.nodes:
            index = manual.get(widget.path)
            if index is not None and index < len(self.slots) and index not in used:
                self.slot_of[widget] = index; used.add(index)
        free = (i for i in range(len(self.slots)) if i not in used)
        for i in link_order(len(self.nodes), getattr(self, 'link_weights', None) or {}):
            if self.nodes[i] not in self.slot_of:
                self.slot_of[self.nodes[i]] = next(free)

        fixed, placed = [(self.center.x(), self.center.y(), self.center.width(), self.center.height())], []
        for widget in self.nodes:
            cx, cy = self.slots[self.slot_of[widget]]
            if widget is self.expanding or widget is self.dragging:
                continue
            w, h = (fw, fh) if widget.path.is_dir() else (nw, nh)
            rect = clamp(cx, cy, w, h); widget.setGeometry(rect)
            fixed.append((rect.x(), rect.y(), rect.width(), rect.height()))
            placed.append((widget, cx, cy))

        def place_leaves():
            for widget, cx, cy in placed:
                # Hojas de la carpeta: hacia fuera, en la dirección de su hueco.
                leaves = [leaf for leaf in self.leaves if leaf.parent_node is widget and not leaf.folded]
                angle = math.atan2(cy - height / 2, cx - width / 2)
                dx, dy = math.cos(angle), math.sin(angle)
                horizontal = abs(dx) > abs(dy)
                outward = cx + dx * (fw / 2 + lw / 2 + 50)
                if horizontal and not lw / 2 + 4 <= outward <= width - lw / 2 - 4:
                    # Sin sitio hacia fuera (pantallas estrechas): las hojas van debajo o encima de la tarjeta.
                    horizontal, dx, dy = False, 0.0, (1.0 if cy >= height / 2 else -1.0)
                gap = lh + 8 if horizontal else lw + 10
                distance = (fw / 2 + lw / 2 + 50) if horizontal else (fh / 2 + lh / 2 + 56)
                for j, leaf in enumerate(leaves):
                    offset = (j - (len(leaves) - 1) / 2) * gap
                    leaf.setGeometry(clamp(cx + dx * distance + (0 if horizontal else offset),
                                           cy + dy * distance + (offset if horizontal else 0), lw, lh))
            # Solo se apartan las hojas: las tarjetas se quedan en su hueco de la rejilla.
            leaves = [leaf for leaf in self.leaves if leaf.isVisible() and leaf.parent_node is not self.expanding]
            rects = [QRect(*r) for r in separate([(l.x(), l.y(), l.width(), l.height()) for l in leaves], fixed=fixed,
                                                  bounds=(4, 4, width - 8, height - 8), gap=10)]
            for leaf, rect in zip(leaves, rects):
                leaf.setGeometry(rect)
            cards = [QRect(*f) for f in fixed]
            return any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:] + cards)

        # Si las hojas no caben sin montarse, cada carpeta enseña menos y «+N más» cuenta el resto.
        # Durante la animación de entrar o salir de una carpeta las hojas siguen ocultas.
        for shown in range(self.LEAVES, -1, -1) if getattr(self, 'morph', None) is None else [None]:
            if shown is not None:
                self.fold_leaves(shown)
            if not place_leaves():
                break

        for panel in self.shell.panels.values():
            panel.resize(min(panel.width(), width), min(panel.height(), height))
            panel.move(max(0, min(panel.x(), width - panel.width())), max(0, min(panel.y(), height - panel.height())))
        self.update()

    # Determina el destino del widget al soltarlo
    def drop(self, widget):
        self.dragging = None
        here = widget.geometry().center()
        # Encima de una carpeta un segundo (resaltada): entra dentro. Soltado rápido: cambia de hueco.
        folder = self.armed if self.armed is not None and self.armed is self.folder_under(widget, here) else None
        self.end_hover()
        if folder:
            self.arrange(); self.shell.move_to(self.dragged_paths(widget), folder.path); return
        target = min(range(len(self.slots)), key=lambda i: (self.slots[i][0] - here.x()) ** 2 + (self.slots[i][1] - here.y()) ** 2)
        manual = self.manual.setdefault(self.shell.folder, {})
        manual.update({w.path: i for w, i in self.slot_of.items()})
        other = next((w for w, i in self.slot_of.items() if i == target and w is not widget), None)
        if other is not None:
            manual[other.path] = self.slot_of[widget]  # intercambian sus huecos
        manual[widget.path] = target
        self.arrange()

    def resizeEvent(self, event):
        self.arrange()

    def branch_traits(self):
        # Estilo procedural: sale del fondo de la carpeta y solo cambia si cambia el archivo.
        source = self.shell.background.wallpaper
        try:
            traits = wallpaper_traits(source, source.stat().st_mtime_ns) if source else None
        except OSError:
            traits = None
        # Ajustes personales de la carpeta (aplicación «Ramas») encima de lo que dice el fondo.
        return branch_style.merge(traits, branch_style.load(self.shell.folder, self.shell.vault.root))

    def animating(self):
        """Hay una transición en marcha: las ramas siguen a las tarjetas fotograma a fotograma."""
        if getattr(self, 'morph', None) is not None:
            return True
        return any(isinstance(w.graphicsEffect(), QGraphicsOpacityEffect)
                   for w in [self.center] + self.nodes + self.leaves)

    # Dibuja el escritorio con estructura de árbol procedimental
    def paintEvent(self, event):
        traits = self.branch_traits()
        if self.animating():
            self.branch_cache = None
            p = QPainter(self)
            self.draw_branches(p, traits)
            return
        # Quietas: se dibujan una vez en una imagen y luego solo se copia la parte que Qt pide.
        visible = [self.center] + self.nodes + [leaf for leaf in self.leaves if leaf.isVisible()]
        ratio = self.devicePixelRatioF()
        key = (self.size().toTuple(), ratio, str(self.shell.colors.text), repr(sorted(traits.items(), key=str)),
               tuple((id(w), w.geometry().getRect()) for w in visible),
               tuple((id(a), id(b)) for a, b in getattr(self, 'link_pairs', [])),
               repr(sorted(getattr(self, 'link_weights', {}).items())))
        cache = getattr(self, 'branch_cache', None)
        if cache is None or cache[0] != key:
            pixmap = QPixmap((QSizeF(self.size()) * ratio).toSize())
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            self.draw_branches(painter, traits)
            painter.end()
            cache = self.branch_cache = (key, pixmap)
        p = QPainter(self)
        p.setClipRegion(event.region())
        p.drawPixmap(0, 0, cache[1])

    def draw_branches(self, p, traits):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Enredadera monocroma (tono nácar): troncos en S que se afinan, zarcillos y hojas.
        origin = QPointF(self.center.geometry().center())
        pearl = QColor(self.shell.colors.text)
        opacity = traits.get('opacity', 1)
        alpha = lambda value: max(0, min(255, round(value * opacity)))
        # Las ramas nacen en el borde de las tarjetas: no se ven a través de ellas.
        visible = QPainterPath(); visible.addRect(QRectF(self.rect()))
        for card in [self.center] + self.nodes + [leaf for leaf in self.leaves if leaf.isVisible()]:
            hole = QPainterPath(); hole.addRoundedRect(QRectF(card.geometry()), 10, 10)
            visible = visible.subtracted(hole)
        p.setClipPath(visible)
        inside = QRectF(self.rect()).adjusted(6, 6, -6, -6)  # las ramas no se salen del mapa (se verían cortadas)

        def faded(widget):
            # Mientras una tarjeta aparece con fundido, su rama la acompaña (no llega antes que ella).
            effect = widget.graphicsEffect()
            return effect.opacity() if isinstance(effect, QGraphicsOpacityEffect) else 1.0
        for k, widget in enumerate(self.nodes):
            pearl.setAlpha(alpha(165 * faded(widget)))
            branch(p, origin, QPointF(widget.geometry().center()), 7.5, 2.2, pearl, k, 5, traits=traits, bounds=inside)
        for k, leaf in enumerate(self.leaves):
            if leaf.isVisible():
                pearl.setAlpha(alpha(120 * faded(leaf)))
                branch(p, QPointF(leaf.parent_node.geometry().center()), QPointF(leaf.geometry().center()), 2.4, .9, pearl, k, 1, .12, traits, inside)
        # Enlaces entre notas: zarcillo fino entre vecinos, más grueso cuanto más enlazadas.
        node_index = {n: i for i, n in enumerate(self.nodes)}
        for k, (wa, wb) in enumerate(getattr(self, 'link_pairs', [])):
            if not wa.isVisible() or not wb.isVisible():
                continue
            width = 1.6
            if wa in node_index and wb in node_index:
                i, j = node_index[wa], node_index[wb]
                width = 1.6 + .7 * min(self.link_weights.get((min(i, j), max(i, j)), 1), 5)
            pearl.setAlpha(alpha(140 * min(faded(wa), faded(wb))))
            branch(p, QPointF(wa.geometry().center()), QPointF(wb.geometry().center()), width, width * .6, pearl, k, 2, .25, traits, inside)

    # Mover foco al siguiente nodo en dirección dada
    def focus_direction(self, path, direction):
        centers = []
        for node in self.nodes:
            rect = node.geometry()
            centers.append((rect.center().x(), rect.center().y()))
        selected = None
        for node in self.nodes:
            if node.path == path:
                selected = node
                break
        if selected is None:
            # Sin selección: partir del centro del Surface para buscar el siguiente nodo
            rect = self.center.geometry()
            origin = (rect.center().x(), rect.center().y())
            idx = nearest_in_direction(centers, origin, direction)
            if idx is not None:
                node = self.nodes[idx]
                self.select(node.path)
                node.setFocus()
            return
        # Las flechas solo mueven la selección; Enter abre y Retroceso vuelve atrás.
        srect = selected.geometry()
        others = [node for node in self.nodes if node is not selected]
        idx = nearest_in_direction([(n.geometry().center().x(), n.geometry().center().y()) for n in others],
                                   (srect.center().x(), srect.center().y()), direction)
        if idx is not None:
            self.select(others[idx].path)
            others[idx].setFocus()

    def close_node(self):
        """Reverso de open_node: el centro vuelve a su sitio y el resto sale del centro."""
        if getattr(self, 'morph', None) is not None:
            return
        folder = self.shell.folder
        if folder == self.shell.vault.root:
            return
        start_center = QRect(self.center.geometry())
        self.shell.go_up()
        if self.shell.folder != folder.parent:
            return
        for leaf in self.leaves:
            leaf.hide()
        group = QParallelAnimationGroup(self)
        middle = self.center.geometry().center()
        for n in self.nodes:
            final = n.geometry()
            if n.path == folder:
                start = QRect(start_center)
            else:
                start = QRect(final); start.moveCenter(middle)
            anim = QPropertyAnimation(n, b'geometry', self)
            anim.setDuration(450); anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(start); anim.setEndValue(final)
            anim.valueChanged.connect(lambda *_: self.update())
            group.addAnimation(anim)

        def finished():
            self.morph = None
            for leaf in self.leaves:
                leaf.show()
            self.arrange()
            motion.fade_in(self.leaves, 220, 18, self.update)
            for n in self.nodes:
                if n.path == folder:
                    self.select_widget(n)
                    break
            self.update()
        group.finished.connect(finished)
        self.morph = group
        group.start()

    def compute_links(self):
        """Construye link_weights y link_pairs a partir de los enlaces de las notas."""
        self.link_weights = {}
        self.link_pairs = []
        seen_pairs = set()
        files = {}
        for i, node in enumerate(self.nodes):
            if node.path.suffix == '.md':
                files[i] = {node.path}
            elif node.path.is_dir():
                try:
                    notes = self.shell.vault.notes_under(node.path)
                except (OSError, ValueError):
                    notes = []
                files[i] = set(notes[:200])
            else:
                files[i] = set()
        shown = {}
        for node in self.nodes:
            shown[node.path] = node
        for leaf in self.leaves:
            if getattr(leaf, 'path', None) is not None:
                shown[leaf.path] = leaf
        node_of = {node.path: i for i, node in enumerate(self.nodes)}
        vault = self.shell.vault

        def nearest(path, table):
            """Lo enlazado o, si no está en pantalla, la tarjeta visible más cercana que lo contiene."""
            for candidate in (path, *path.parents):
                if candidate in table:
                    return table[candidate]
            return None
        for i, node_files in files.items():
            for f in node_files:
                try:
                    targets = vault.links(f)
                except (OSError, ValueError):
                    continue
                for t in targets:
                    j = nearest(t, node_of)
                    if j is not None and j != i:
                        key = (min(i, j), max(i, j))
                        self.link_weights[key] = self.link_weights.get(key, 0) + 1
                    wa, wb = nearest(f, shown), nearest(t, shown)
                    # Un enlace a algo de la propia carpeta sin tarjeta propia no dibuja rama hacia sí misma.
                    if wa is not None and wb is not None and (t in shown or j != i):
                        if wa is not wb:
                            pair_id = (id(wa), id(wb))
                            if pair_id not in seen_pairs and (pair_id[1], pair_id[0]) not in seen_pairs:
                                seen_pairs.add(pair_id)
                                self.link_pairs.append((wa, wb))

    def select_widget(self, node):
        """Selecciona la nota del widget y le da el foco."""
        if node:
            self.select(node.path)
            node.setFocus()

    def focusNextPrevChild(self, next):
        """Empieza el tabulado en el mapa si ningún nodo tiene el foco."""
        map_nodes = [n for n in self.nodes if isinstance(n, MapNode)]
        if map_nodes and not any(n.hasFocus() for n in map_nodes):
            topmost = min(map_nodes, key=lambda n: n.geometry().y())
            self.select_widget(topmost)
            return True
        return super().focusNextPrevChild(next)


class Explorer(QDialog):
    # Explorar proyectos en el escritorio
    def __init__(self, shell):
        super().__init__(shell)
        self.shell, self.folder = shell, shell.folder
        self.setWindowTitle('Explorar proyectos'); self.resize(660, 510)
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(button('↑ Subir', self.go_up))
        row.addWidget(button('Inicio', lambda: self.go(shell.vault.root)))
        row.addStretch()
        row.addWidget(button('Ver mapa', self.show_map)); layout.addLayout(row)
        self.location = label('', 'muted'); layout.addWidget(self.location)
        self.search = QLineEdit(); self.search.setPlaceholderText('Nombre o contenido de notas…')
        self.search.setAccessibleName('Buscar en el explorador')
        self.search.setToolTip('Busca en nombres, rutas y contenido guardado de notas Markdown; incluye subcarpetas.')
        self.search.textChanged.connect(self.refresh); layout.addWidget(self.search)
        self.items = QListWidget(); self.items.setStyleSheet('QListWidget { border: none; background: transparent; }')
        self.items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.items.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.items.customContextMenuRequested.connect(self.context_menu)
        self.items.itemActivated.connect(self.activate); layout.addWidget(self.items)
        self.items.itemClicked.connect(self.single_click)
        tools = QHBoxLayout()
        tools.addWidget(button('Copiar', lambda: shell.files.copy(self.selected_paths())))
        tools.addWidget(button('Pegar', lambda: shell.files.paste(self.folder)))
        tools.addWidget(button('Importar carpeta', lambda: shell.files.import_folder(self.folder)))
        tools.addWidget(button('Importar notas', lambda: shell.files.import_files(self.folder)))
        layout.addLayout(tools)
        row = QHBoxLayout()
        row.addWidget(button('Nueva nota', self.new_note)); row.addWidget(button('Nueva carpeta', self.new_folder))
        row.addStretch(); row.addWidget(button('Abrir', lambda: self.activate(self.items.currentItem())))
        layout.addLayout(row)
        self.feedback = label('Ctrl+C copiar · Ctrl+V pegar · Ctrl+D duplicar', 'muted')
        self.feedback.setWordWrap(True); layout.addWidget(self.feedback)
        self.refresh()
        shell.files.changed.connect(self.refresh)
        shell.files.message.connect(self.feedback.setText)
        self.finished.connect(lambda: shell.files.changed.disconnect(self.refresh))
        for key, action in [('Alt+Up', self.go_up), ('F5', self.refresh), ('Ctrl+N', self.new_note),
                            ('Ctrl+Shift+N', self.new_folder), ('Ctrl+Alt+N', self.new_project),
                            ('Ctrl+W', self.reject), ('Ctrl+L', self.search.setFocus),
                            ('Ctrl+F', self.search.setFocus), ('Ctrl+R', self.refresh),
                            ('Escape', self.back_or_close)]:
            shortcut = QShortcut(QKeySequence(key), self); shortcut.activated.connect(action)

    def back_or_close(self):
        """Esc sube una carpeta; en Inicio cierra el explorador."""
        if self.folder != self.shell.vault.root:
            self.go_up()
        else:
            self.reject()

    def single_click(self, item):
        if self.shell.accessibility.single_click and QApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier:
            self.activate(item)

    def selected_paths(self):
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.items.selectedItems()]

    # Mostrar menú contextual para operaciones en escritorio
    def context_menu(self, position):
        menu = self.shell.files.menu(self.items, self.selected_paths(), self.folder,
                                    open_path=self.open_path, create_note=self.new_note,
                                    create_folder=self.new_folder, create_project=self.new_project)
        menu.exec(self.items.viewport().mapToGlobal(position)); menu.deleteLater()
        self.refresh()

    def go(self, folder):
        self.folder = folder; self.search.clear(); self.refresh()

    def go_up(self):
        if self.folder != self.shell.vault.root:
            self.go(self.folder.parent)

    # Actualiza la lista de proyectos en el explorador
    def refresh(self):
        while not self.folder.is_dir() and self.folder != self.shell.vault.root:
            self.folder = self.folder.parent
        self.items.clear()
        self.location.setText('Proyectos / ' + str(self.folder.relative_to(self.shell.vault.root)))
        try:
            entries = self.shell.vault.search(self.search.text(), self.folder) if self.search.text().strip() else self.shell.vault.entries(self.folder)
            for path in entries:
                item = QListWidgetItem(str(path.relative_to(self.folder)) if self.search.text().strip() else path.name)
                item.setData(Qt.ItemDataRole.UserRole, path)
                item.setIcon(symbol_icon('folder' if path.is_dir() else 'note', self.shell.colors.accent))
                self.items.addItem(item)
        except (OSError, ValueError) as error:
            self.location.setText(str(error))

    # Abrir ruta asociada al elemento activado
    def activate(self, item):
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        self.open_path(path)

    # Abre rutas en shell, navega y activa elementos
    def open_path(self, path):
        if path.is_dir():
            self.go(path)
        else:
            self.shell.navigate(self.folder); self.shell.activate(path); self.accept()

    def show_map(self):
        self.shell.navigate(self.folder); self.accept()

    # Crear nueva nota en carpeta actual
    def new_note(self):
        if self.shell.new_note(folder=self.folder):
            self.accept()
        else:
            self.refresh()

    def new_folder(self):
        path = self.shell.new_folder(folder=self.folder)
        self.go(path) if path else self.refresh()

    def new_project(self):
        if self.shell.new_project():
            self.accept()


class Desktop(QMainWindow):
    """Coordina mapa, notas y diálogos; Vault concentra el acceso a los archivos."""
    PAGE_SIZE = 8

    # Inicializa el entorno de escritorio con gestión de proyectos y notas
    def __init__(self, root, kiosk=False, system_session=False, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings('PrOSperus', 'Desktop')
        self.accessibility = Accessibility.load(self.settings)
        self.vault = Vault(root)
        self.folder = self.vault.root
        self.kiosk = kiosk
        # Pantalla completa no equivale a controlar el sistema. Los controles
        # de sesión se habilitan únicamente en la imagen preparada para la VM.
        self.system_session = system_session and Path('/etc/prosperus-vm').is_file()
        self.panels = {}
        self.app_browser = None
        self.history = [self.folder]
        self.history_index = 0
        self.desktop_hidden = []
        self.show_hidden = False  # «Mostrar ocultos» del menú del escritorio; solo esta sesión
        self.page = 0
        self.colors = Palette()
        self.apps = ApplicationService(self)
        self.apps.failed.connect(lambda error: self.status.setText(error))
        self.apps.completed.connect(self.apps_completed)
        self.apps.favorites_changed.connect(self.update_dock)
        self.apps.working_directory = str(self.folder)
        # Con Sway, las aplicaciones flotan sobre el mapa: pantalla completa o
        # Fibonacci, y cada proyecto es un espacio propio.
        self.windows = WindowManager(self, self.layout_options)
        self.windows.message.connect(lambda text: self.status.setText(text))
        self.app_windows = []
        self.windows.windows_changed.connect(self.set_app_windows)
        self.project_windows = {}  # {proyecto: [ventanas]}: mini iconos del tarjetero
        self.windows.projects_changed.connect(self.set_project_windows)
        self.windows.project_step.connect(self.project_key)
        self.windows.search_requested.connect(self.toggle_applications)
        self.recent = {}  # ('app', id) o ('note', ruta) → última vez que tuvo el foco
        self.switcher = WindowSwitcher(self)
        try:
            self.tray = Tray(self.update_dock)
        except GLib.Error:  # sin bus de sesión (pruebas, consola): sin bandeja
            self.tray = None
        self.switcher.chosen.connect(self.switch_to)
        self.windows.switch_step.connect(self.switch_windows)
        self.windows.focused.connect(lambda con_id: self.touch(('app', con_id)))
        self.windows.note_command.connect(self.note_command)
        QApplication.instance().focusChanged.connect(self.note_focused)
        # Arrastrar el hueco entre aplicaciones las deforma; doble clic en el fondo las minimiza.
        from .window_gaps import GapControl
        self.gaps = GapControl(self)
        self.project_paths = []
        self.watcher = QFileSystemWatcher(self)
        self.watch_timer = QTimer(self)
        self.watch_timer.setSingleShot(True)
        self.watch_timer.setInterval(300)
        self.watch_timer.timeout.connect(self.files_changed)
        self.watcher.directoryChanged.connect(lambda: self.watch_timer.start())
        self.setWindowTitle('PrOSperus desktop')
        self.resize(1360, 850)
        self.setMinimumSize(860, 650)
        self.background = Wallpaper()
        # Fondos por horas: comprueba cada 15 s (el fundido dura minutos, los pasos no se notan).
        self.scene_timer = QTimer(self); self.scene_timer.setInterval(15000)
        self.scene_timer.timeout.connect(self.tick_scene); self.scene_timer.start()
        self.viewport = QScrollArea(); self.viewport.setWidgetResizable(True)
        # Las barras de desplazamiento no deben quedarse el teclado: las flechas son del mapa.
        self.viewport.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.viewport.setWidget(self.background); self.setCentralWidget(self.viewport)
        layout = QVBoxLayout(self.background)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.setContentsMargins(42, 26, 36, 18)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        icon = lambda kind: symbol_icon(kind, '#d4dbc8')
        self.create_menu = HoverMenuButton('Crear', icon('note-plus'), [
            ('Nueva nota', icon('note-plus'), self.new_note),
            ('Nueva carpeta', icon('folder-plus'), self.new_folder),
            ('Nuevo proyecto', icon('folder-plus'), self.new_project), None,
            ('Importar notas', icon('note'), lambda: self.files.import_files(self.folder)),
            ('Importar carpeta', icon('folder'), lambda: self.files.import_folder(self.folder)),
            ('Pegar', icon('note'), lambda: self.files.paste(self.folder)), None,
            ('Proyectos', icon('folders'), self.toggle_projects),
            ('Explorador', icon('search'), self.open_explorer),
            ('Papelera', icon('trash'), self.open_trash),
            ('Actualizar', icon('refresh'), self.refresh_projects)])
        heading.addWidget(self.create_menu, 0, Qt.AlignmentFlag.AlignTop)
        identity = QVBoxLayout(); identity.setSpacing(5)
        identity.addWidget(label('E S C R I T O R I O   D E   P R O Y E C T O S', 'eyebrow'))
        self.title = label('', 'title'); identity.addWidget(self.title)
        self.breadcrumb = label('', 'muted'); identity.addWidget(self.breadcrumb)
        heading.addLayout(identity, 1)
        actions = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Nombre o contenido…  Ctrl+L')
        self.search.setToolTip('Busca en nombres, rutas y contenido guardado de notas Markdown; incluye subcarpetas.')
        self.search.setAccessibleName('Buscar notas')
        self.search.textChanged.connect(self.search_changed); actions.addWidget(self.search); self.search.hide()
        heading.addLayout(actions)
        # Reloj; al pulsarlo, el calendario con las tareas de las notas.
        self.clock = ClockButton(self)
        heading.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignTop)
        # Esquina derecha: brillo, volumen, wifi, bluetooth y notificaciones.
        self.quick = HoverMenuButton('Sistema', icon('sliders'), [])
        self.quick_panel = QuickSettings(self)
        quick_scroll = scrollable(self.quick_panel, lambda: self.quick.screen().availableGeometry().height() - 120)
        quick_action = QWidgetAction(self.quick.menu); quick_action.setDefaultWidget(quick_scroll)
        self.quick.menu.addAction(quick_action)
        self.quick.menu.aboutToShow.connect(quick_scroll.fit)
        self.quick.menu.aboutToShow.connect(self.quick_panel.refresh)
        # Con teclado, el foco entra en el panel (si no, Tab recorre el menú y no sus controles).
        self.quick.menu.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: focus_first(self.quick_panel)))
        self.quick.menu.setStyleSheet(f'QMenu {{ background: {self.colors.panel}; border: 1px solid {self.colors.border}; padding: 4px; }}')
        heading.addWidget(self.quick, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(heading)
        self.surface = Surface(self); layout.addWidget(self.surface, 1)
        page_row = QHBoxLayout()
        self.up = button('↑ Subir', self.go_up); page_row.addWidget(self.up)
        for text, step, tip in (('← Atrás', -1, 'Carpeta anterior del historial · Alt+←'), ('Adelante →', 1, 'Carpeta siguiente del historial · Alt+→')):
            item = button(text, lambda checked=False, d=step: self.history_step(d)); item.setToolTip(tip); page_row.addWidget(item)
        page_row.addStretch()
        self.previous = button('‹ Anterior', lambda: self.change_page(-1))
        self.next = button('Siguiente ›', lambda: self.change_page(1))
        self.page_label = label('')
        page_row.addWidget(self.previous); page_row.addWidget(self.page_label); page_row.addWidget(self.next)
        page_row.addStretch()
        layout.addLayout(page_row)
        self.dock_frame = QFrame(); self.dock_frame.setObjectName('dock')
        dock_layout = QHBoxLayout(self.dock_frame); dock_layout.setContentsMargins(12, 10, 12, 10)
        self.dock_scroll = QScrollArea(); self.dock_scroll.setWidgetResizable(True)
        self.dock_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.dock_scroll.setFixedHeight(62)
        self.dock_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.dock_content = QWidget(); self.dock = QHBoxLayout(self.dock_content)
        self.dock.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.dock.setContentsMargins(0, 0, 0, 7); self.dock.setSpacing(8)
        self.dock_scroll.setWidget(self.dock_content); dock_layout.addWidget(self.dock_scroll)
        layout.addWidget(self.dock_frame)
        # Oculto sin soltar su sitio: el mapa no se recoloca cada vez que el dock aparece.
        retain = self.dock_frame.sizePolicy(); retain.setRetainSizeWhenHidden(True); self.dock_frame.setSizePolicy(retain)
        self.dock_peek = QTimer(self, interval=250, timeout=self.peek_dock)
        footer = QHBoxLayout()
        self.status = label('Un clic selecciona · Doble clic abre · Clic derecho para más acciones', 'muted'); self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        footer.addWidget(label('PrOSperus · ' + __version__, 'muted'))
        layout.addLayout(footer)
        self.power_box = QWidget(); self.power_row = QHBoxLayout(self.power_box)
        layout.addWidget(self.power_box); self.power_box.hide()
        self.files = FileActions(self)
        self.controls = SessionControls(self)
        self.controls.message.connect(self.status.setText)
        # Descargas: de la carpeta de entrada al proyecto que se ve, en la carpeta de su tipo.
        self.incoming = None
        if self.system_session:
            from .incoming import Incoming
            self.incoming = Incoming(self, self.current_project)
            self.incoming.message.connect(self.status.setText)
            # USB: solo en el proyecto que se ve, y se abre su carpeta.
            from .usb_watch import UsbWatch
            self.usb = UsbWatch(self, self.current_project)
            self.usb.opened.connect(self.navigate)
        self.keys = DesktopKeys(self)
        self.drawer = ProjectDrawer(self)
        self.edge = ProjectEdge(self)
        self.shortcuts = []
        self.shortcut('Escape', self.close_top_note)
        self.shortcut('Ctrl+L', lambda: self.open_applications('files'))
        self.shortcut('Ctrl+F', lambda: self.open_applications('files'))
        self.shortcut('Ctrl+O', self.open_first_note)
        self.shortcut('Ctrl+N', self.new_note)
        self.shortcut('Ctrl+Home', lambda: self.navigate(self.vault.root))
        self.shortcut('Ctrl+B', self.toggle_projects)
        self.shortcut('Ctrl+I', self.show_about)
        for key, action in [('Ctrl+Shift+N', self.new_folder), ('Ctrl+Alt+N', self.new_project),
                            ('Ctrl+Space', self.toggle_applications), ('Meta+E', self.open_explorer),
                            ('Meta+D', self.toggle_desktop), ('Meta+I', self.open_controls),
                            ('Alt+Up', self.go_up), ('Alt+Left', lambda: self.history_step(-1)),
                            ('Alt+Right', lambda: self.history_step(1)), ('Ctrl+W', self.close_top_note),
                            ('F1', self.show_help), ('F5', self.refresh_projects), ('Ctrl+R', self.refresh_projects),
                            ('Alt+F2', self.toggle_applications), ('Ctrl+Tab', self.next_note),
                            ('Ctrl+Shift+Tab', lambda: self.next_note(-1)),
                            ('F11', self.toggle_fullscreen)]:
            self.shortcut(key, action)
        self.refresh_projects()
        for index in range(9):
            self.shortcut(f'Ctrl+{index + 1}', lambda i=index: self.open_project_index(i))
        self.apply_accessibility()
        if self.living_enabled() and not os.environ.get('PROSPERUS_NO_LIVING'):
            self.set_living(True)
        print('PROSPERUS_READY ' + __version__, flush=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position_overlays()

    # Posiciona capas según tamaño pantalla y escalado de texto
    def position_overlays(self):
        if hasattr(self, 'drawer'):
            if not self.drawer.overlay:
                self.drawer.setGeometry(0, 0, min(round(self.drawer.panel_width() * self.accessibility.text_scale / 100), self.width() - 100), self.background.height())
            self.edge.setGeometry(0, self.background.height() // 2 - 45, 25, 90)
            self.drawer.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        # Al arrancar nada tenía el foco y las flechas no movían la selección del mapa.
        if self.focusWidget() is None:
            self.surface.setFocus()

    def shortcut(self, key, callback):
        item = QShortcut(QKeySequence(key), self); item.activated.connect(callback); self.shortcuts.append(item)

    # Aplica el tema del proyecto a la interfaz
    def apply_appearance(self):
        self.colors = self.accessibility.palette(palette_for(self.vault, self.folder))
        self.setStyleSheet(self.accessibility.css(self.colors))
        self.background.palette = self.colors
        # El panel Sistema y su menú se construyen una vez: hay que darles los colores nuevos.
        if hasattr(self, 'quick_panel'):
            self.quick_panel.restyle(self.colors)
            self.quick.menu.setStyleSheet(f'QMenu {{ background: {self.colors.panel}; border: 1px solid {self.colors.border}; padding: 4px; }}')
        if getattr(self, 'quick_window', None) is not None:
            self.quick_window.colors = self.colors
            self.quick_window.panel.restyle(self.colors)
            self.quick_window.setStyleSheet(f'QWidget#sistemaWindow {{ background: {self.colors.panel}; }}')
        if hasattr(self, 'clock'):
            self.clock.restyle()
        self.show_scene()
        self.surface.update()
        # Con dos pantallas, la que no tiene el mapa muestra el fondo del proyecto (no un color liso).
        self.windows.set_wallpaper(self.background.wallpaper, self.colors.base)
        # La consola, las notificaciones y las ventanas aparte toman el tono y la carpeta del proyecto.
        self.last_project = project_root(self.vault.root, self.folder) or getattr(self, 'last_project', None)
        if getattr(self, 'incoming', None):
            self.incoming.timer.start()  # lo que esperaba a que se abriera un proyecto
        if self.system_session:
            publish_theme(self.colors, self.folder, traits=self.frame_traits(),
                          wallpaper=self.background.wallpaper, project=self.current_project())

    def current_project(self):
        """Proyecto que recibe descargas y capturas: el que se ve o, en «Inicio», el último abierto."""
        project = getattr(self, 'last_project', None)
        return project if project is not None and project.is_dir() else None

    def show_scene(self):
        """Fondo de ahora (horario y tono incluidos); durante un cambio de hora funde la imagen anterior y la nueva."""
        if self.accessibility.high_contrast:
            previous, current, mix, tone = None, None, 1.0, 'fondo'
        else:
            previous, current, mix, tone = wallpaper_scene(self.vault, self.folder)
        self.background.previous, self.background.mix = previous, mix
        self.background.wallpaper = current if mix >= .5 else previous
        self.background.current = current
        self.scene_key = (previous, current, tone, mix >= .5)
        self.background.update()
        if self.background.living is not None:
            self.background.living.set_scene(previous, current, mix, self.colors.base, self.colors.shade)

    def living_enabled(self):
        return self.settings.value('fondo/animado', False, type=bool)

    def set_living(self, on):
        """Fondo animado (la tela ondula; lo dibuja la GPU). Opcional: en equipos sin GPU gasta mucho."""
        self.settings.setValue('fondo/animado', bool(on))
        if on and self.background.living is None:
            try:
                from .living_wallpaper import LivingWallpaper
                layer = LivingWallpaper(self.background)
            except ImportError as error:
                print('prosperus: sin fondo animado:', error, file=sys.stderr); return
            layer.setGeometry(self.background.rect()); layer.lower(); layer.show()
            self.background.living = layer
        elif not on and self.background.living is not None:
            self.background.living.hide(); self.background.living.deleteLater(); self.background.living = None
        self.show_scene()

    def tick_scene(self):
        # Cada poco: si cambia la imagen o el tono que manda, se rehace el tema; si solo avanza el fundido, se repinta.
        if self.accessibility.high_contrast:
            return
        try:
            previous, current, mix, tone = wallpaper_scene(self.vault, self.folder)
        except (OSError, ValueError):
            return  # la carpeta acaba de desaparecer: el escritorio se encarga al refrescar
        if (previous, current, tone, mix >= .5) != getattr(self, 'scene_key', None):
            self.apply_appearance()
        elif mix != self.background.mix:
            self.background.mix = mix; self.background.update()
            if self.background.living is not None:
                self.background.living.set_scene(previous, current, mix, self.colors.base, self.colors.shade)

    def frame_traits(self):
        """Estilo de las ramas del proyecto actual (fondo + ajustes de «Ramas»): filigranas de los marcos."""
        source = getattr(self.background, 'current', None) or self.background.wallpaper
        try:
            traits = wallpaper_traits(source, source.stat().st_mtime_ns) if source else None
        except OSError:
            traits = None
        return branch_style.merge(traits, branch_style.load(self.folder, self.vault.root))

    def frame_dialogs(self, watched, event):
        """Todos los diálogos del escritorio (Explorar, Papelera, Atajos, avisos…) llevan el marco del proyecto."""
        if (event.type() == QEvent.Type.Show and isinstance(watched, QDialog) and watched.isWindow()
                and not self.accessibility.high_contrast):
            attach_frame(watched, lambda: self.colors, self.frame_traits)
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog) and watched.isWindow():
            self.add_close_header(watched)

    @staticmethod
    def add_close_header(dialog):
        """Los diálogos sin cabecera propia reciben la de las ventanas del escritorio (título, ampliar y
        cerrar): Sway no les pone barra y, sin ella, solo se cerraban con Esc. Los avisos (QMessageBox,
        con rejilla) y los paneles sin marco (Inicio, Alt+Tab) ya tienen sus botones o se cierran solos."""
        from .window_header import WindowHeader
        layout = dialog.layout()
        if (dialog.windowFlags() & Qt.WindowType.FramelessWindowHint or dialog.findChild(WindowHeader)
                or not isinstance(layout, QVBoxLayout)):
            return
        layout.insertWidget(0, WindowHeader(dialog.windowTitle(), dialog))

    # Ajusta el entorno visual para accesibilidad
    def apply_accessibility(self):
        self.apply_appearance()
        look = self.accessibility.look
        self.dock_scroll.setFixedHeight(max(62, round(62 * self.accessibility.text_scale / 100),
                                            80 if self.accessibility.large_buttons else 62, look.dock_icons + 40))
        self.clock.setVisible(look.show_clock); self.clock.tick()
        if look.dock_autohide:
            self.dock_peek.start()
        else:
            self.dock_peek.stop(); self.dock_frame.show()
        for panel in self.panels.values():
            panel.colors = self.accessibility.palette(palette_for(self.vault, panel.path.parent))
            panel.wallpaper = None if self.accessibility.high_contrast else wallpaper_for(self.vault, panel.path)
            panel.setStyleSheet(self.accessibility.css(panel.colors)); panel.update()
        self.drawer.refresh()
        self.update_dock()
        self.position_overlays()

    def next_note(self, direction=1):
        panels = [p for p in self.panels.values() if p.project == self.folder and not p.minimized]
        if not panels:
            return
        focus = QApplication.focusWidget()
        index = next((i for i, p in enumerate(panels) if focus == p or (focus and p.isAncestorOf(focus))),
                     -1 if direction == 1 else 0)
        panels[(index + direction) % len(panels)].restore()

    def desktop_entries(self, folder):
        """Lo que dibuja el mapa: sin las carpetas ocultas, salvo con «Mostrar ocultos»."""
        entries = self.vault.entries(folder)
        if self.show_hidden:
            return entries
        hidden = hidden_items.hidden_names(folder)
        return [p for p in entries if not (p.is_dir() and p.name in hidden)]

    def hide_from_desktop(self, paths):
        folders = [p for p in paths if p.is_dir()]
        try:
            hidden_items.hide(self.folder, folders)
        except OSError as error:
            self.status.setText('No se ha podido ocultar: ' + str(error)); return
        self.refresh_projects()  # ocultas en Inicio: también fuera del tarjetero
        self.status.setText(f'{len(folders)} carpetas ocultas del escritorio. Clic derecho en el fondo → Mostrar ocultos.')

    def show_on_desktop(self, paths):
        try:
            hidden_items.unhide(self.folder, paths)
        except OSError as error:
            self.status.setText('No se ha podido mostrar: ' + str(error)); return
        self.refresh_projects()
        self.status.setText(f'{len(paths)} carpetas vuelven a verse en el escritorio.')

    def toggle_show_hidden(self):
        self.show_hidden = not self.show_hidden
        self.refresh_projects()
        self.status.setText('Se ven también las carpetas ocultas.' if self.show_hidden
                            else 'Las carpetas ocultas ya no se ven.')

    def refresh_projects(self):
        self.vault.forget_index()  # F5, Actualizar y las órdenes de archivo leen la bóveda de nuevo
        self.project_paths = [p for p in self.desktop_entries(self.vault.root) if p.is_dir()]
        self.render(); self.update_dock()
        if self.drawer.isVisible():
            self.drawer.filter_projects()

    def open_project_index(self, index):
        if index < len(self.project_paths):
            self.navigate(self.project_paths[index])

    def toggle_projects(self):
        self.drawer.hide() if self.drawer.isVisible() else self.drawer.reveal()

    def open_explorer(self):
        dialog = Explorer(self); show_dialog(dialog)

    def open_applications(self, mode='apps'):
        if self.app_browser is not None:
            self.app_browser.set_mode(mode)
        else:
            self.app_browser = ApplicationBrowser(self, mode)
            self.app_browser.finished.connect(self.applications_closed)
            shortcut = QShortcut(QKeySequence('Ctrl+Space'), self.app_browser)
            shortcut.activated.connect(self.app_browser.reject)
        self.app_browser.show(); self.app_browser.raise_(); self.app_browser.activateWindow()
        self.app_browser.search.setFocus()

    def applications_closed(self):
        # finished puede llegar dos veces (Esc y Ctrl+Espacio a la vez): solo se cierra una.
        if self.app_browser is None:
            return
        self.app_browser.deleteLater(); self.app_browser = None
        self.activateWindow(); self.surface.setFocus()

    def toggle_applications(self):
        self.app_browser.reject() if self.app_browser is not None else self.open_applications()

    def open_controls(self):
        dialog = ControlsDialog(self); show_dialog(dialog)

    def open_quick_window(self):
        """El panel Sistema en una ventana propia con marco, que no se cierra al hacer clic fuera."""
        window = getattr(self, 'quick_window', None)
        if window is None:
            from .window_header import WindowHeader
            window = self.quick_window = QWidget()
            window.setWindowTitle('Sistema')
            window.colors = self.colors
            layout = QVBoxLayout(window); layout.setContentsMargins(10, 10, 10, 10)
            layout.addWidget(WindowHeader('Sistema', window))
            window.panel = QuickSettings(self)
            layout.addWidget(scrollable(window.panel, lambda: window.screen().availableGeometry().height() - 120))
            window.panel.btn_window.hide()  # ya está en ventana
            window.setObjectName('sistemaWindow')
            window.setStyleSheet(f'QWidget#sistemaWindow {{ background: {self.colors.panel}; }}')
        window.panel.refresh(); window.show(); window.raise_(); window.activateWindow()

    def open_layout_settings(self):
        dialog = LayoutDialog(self); show_dialog(dialog)

    def open_display_settings(self):
        from .display_settings import DisplayDialog
        dialog = DisplayDialog(self); show_dialog(dialog)

    def open_personalization(self):
        from .personalization import PersonalizationDialog
        dialog = PersonalizationDialog(self); show_dialog(dialog)

    def open_accessibility(self):
        dialog = AccessibilityDialog(self); show_dialog(dialog)

    def offer_drivers(self):
        """Primer arranque: ofrecer controladores si la gráfica lo necesita (una vez por gráfica)."""
        from .driver_assistant import DriverAssistant, detect_gpus, needs_attention, plan_for, secure_boot_enabled
        try:
            plans = [plan_for(gpu, secure_boot_enabled()) for gpu in detect_gpus()]
        except OSError:
            return
        key = 'drivers/asked/' + '-'.join(f'{p.gpu.vendor}:{p.gpu.device:x}' for p in plans)
        if not needs_attention(plans) or self.settings.value(key, False, type=bool):
            return
        self.settings.setValue(key, True); self.settings.sync()
        dialog = DriverAssistant(self, plans); show_dialog(dialog)

    def open_hardware(self):
        dialog = HardwareDialog(self); show_dialog(dialog)

    def show_help(self):
        from .context_help import explain_under_cursor
        if explain_under_cursor():  # F1 sobre un control con explicación: solo su bocadillo
            return
        dialog = QDialog(self); dialog.setWindowTitle('Atajos y manejo del escritorio'); dialog.resize(640, 570)
        layout = QVBoxLayout(dialog)
        text = QTextBrowser(); text.setMarkdown(SHORTCUT_HELP); layout.addWidget(text)
        layout.addWidget(button('Cerrar', dialog.accept))
        show_dialog(dialog)

    def show_about(self):
        dialog = QDialog(self); dialog.setWindowTitle('Acerca de PrOSperus'); dialog.resize(420, 360)
        layout = QVBoxLayout(dialog)
        info = QTextBrowser(); info.setOpenExternalLinks(True)
        info.setMarkdown(f'''
# PrOSperus desktop

**Versión:** {__version__}

**Autor:** Nicolás (harasmeant)

**Licencia:** GNU General Public License v3 exclusivamente (GPL-3.0-only)

**Descripción:** Escritorio orientado a proyectos inspirado en el prototipo de Obsidian.

## Información del sistema

- **Sistema operativo:** {sys.platform}
- **Python:** {sys.version.split()[0]}
- **Qt:** {PySide6.__version__}

## Enlaces

- Repositorio: https://github.com/harasmeant/PrOSperus-desktop
- Issues: https://github.com/harasmeant/PrOSperus-desktop/issues

''')
        layout.addWidget(info)
        layout.addWidget(button('Cerrar', dialog.accept))
        show_dialog(dialog)

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() and not self.kiosk else self.showFullScreen()

    def layout_options(self):
        # Mismo perfil guardado en «Distribución» para la pantalla estándar.
        screen = QApplication.primaryScreen()
        size = screen.availableGeometry() if screen else None
        profile = screen_profile(size.width(), size.height()) if size else 'standard'
        prefix = 'layouts/profiles/' + profile + '/'
        try:
            options = LayoutOptions(str(self.settings.value(prefix + 'mode', 'spiral')),
                                    *[int(self.settings.value(prefix + key, default))
                                      for key, default in [('gap', 12), ('ratio', 50), ('max_width', 0)]])
            options.validate(); return options
        except (TypeError, ValueError):
            return LayoutOptions()

    def toggle_app_mode(self):
        self.windows.set_mode('fullscreen' if self.windows.mode == 'fibonacci' else 'fibonacci')
        if self.windows.mode == 'fibonacci':
            self.arrange_notes(nearest=True)
        self.update_dock()

    def arrange_pattern(self):
        """Botón «Patrón»: notas y aplicaciones al hueco del patrón que tienen más cerca."""
        if self.windows.mode != 'fibonacci':
            self.windows.set_mode('fibonacci')      # ya organiza las aplicaciones
        else:
            self.windows.arrange_nearest()
        self.arrange_notes(nearest=True)
        self.update_dock()

    def touch(self, key):
        self.recent[key] = time.monotonic()

    def note_focused(self, old, new):
        while new is not None and not isinstance(new, NotePanel):
            new = new.parentWidget()
        if new is not None:
            self.touch(('note', new.path))

    def focused_note(self):
        widget = QApplication.focusWidget()
        while widget is not None and not isinstance(widget, NotePanel):
            widget = widget.parentWidget()
        return widget

    def note_command(self, action):
        """Super+↓ / Super+↑ cuando el escritorio está delante: actúan sobre la nota enfocada."""
        panel = self.focused_note() if self.isActiveWindow() else None
        if panel is not None:
            panel.minimize() if action == 'minimize' else panel.toggle_maximized()

    def switch_windows(self, direction):
        """Alt+Tab: aplicaciones y notas del proyecto, minimizadas incluidas; la última usada primero."""
        other = self.windows.other_screen_windows()   # en otra pantalla: solo lo de esa pantalla
        items = [{'kind': 'app', 'id': w['id'], 'name': w['name'], 'hidden': w['hidden']}
                 for w in (self.app_windows if other is None else other)]
        if other is None:
            items += [{'kind': 'note', 'path': p.path, 'name': p.path.stem, 'hidden': p.minimized}
                      for p in self.panels.values() if p.project == self.folder]
        key = lambda item: ('app', item['id']) if item['kind'] == 'app' else ('note', item['path'])
        items.sort(key=lambda item: -self.recent.get(key(item), 0))
        self.switcher.step(items, direction, self.colors)

    def switch_to(self, item):
        if item['kind'] == 'app':
            self.windows.focus(item['id'], item['hidden'])
        else:
            self.windows.focus_desktop(); self.open_note(item['path'])

    def set_project_windows(self, projects):
        if projects != self.project_windows:
            self.project_windows = projects
            if self.drawer.isVisible():
                self.drawer.sync_apps()

    def set_app_windows(self, windows):
        if windows != self.app_windows:
            self.app_windows = windows; self.update_dock()

    def toggle_desktop(self):
        self.windows.show_desktop()
        visible = [panel.path for panel in self.panels.values() if panel.isVisible()]
        if visible:
            self.desktop_hidden = visible
            for path in visible:
                self.panels[path].minimize()
            self.surface.setFocus()
        else:
            for path in self.desktop_hidden:
                if path in self.panels and self.panels[path].project == self.folder:
                    self.panels[path].restore()
            self.desktop_hidden = []

    def file_context(self, target):
        if target == self.surface or isinstance(target, MapNode):
            return self.folder, list(self.surface.selection), self.surface.select_all, self.go_up
        window = target.window()
        if isinstance(window, Explorer) and (target == window.items or window.items.isAncestorOf(target)):
            return window.folder, window.selected_paths(), window.items.selectAll, window.go_up
        return None

    def history_step(self, direction):
        index = self.history_index + direction
        if 0 <= index < len(self.history):
            if self.navigate(self.history[index], record=False):
                self.history_index = index

    def navigate(self, folder, record=True):
        try:
            folder = self.vault.checked(folder)
            if not folder.is_dir():
                raise ValueError('Selecciona una carpeta.')
            if record and folder != self.folder:
                self.history = self.history[:self.history_index + 1] + [folder]
                self.history_index = len(self.history) - 1
            self.folder = folder; self.page = 0
            self.apps.working_directory = str(folder)
            parts = folder.relative_to(self.vault.root).parts
            # Cambio de escritorio (de un proyecto a otro): el tarjetero sale un momento.
            changed = bool(parts) and parts[0] != self.windows.workspace
            self.windows.switch_workspace(parts[0] if parts else 'General')
            self.search.blockSignals(True); self.search.clear(); self.search.blockSignals(False)
            self.apply_appearance(); self.render()
            for panel in self.panels.values():
                panel.setVisible(panel.project == self.folder and not panel.minimized)
                if panel.isVisible():
                    panel.raise_()  # render() acaba de crear tarjetas encima de las notas que estaban ocultas
            self.update_dock()
            if changed and not self.drawer.opening and self.isVisible():
                self.drawer.announce()
            elif self.drawer.isVisible():
                self.drawer.refresh()
            self.surface.setFocus()
            return True
        except (OSError, ValueError) as error:
            self.status.setText(str(error))

    def go_up(self):
        if self.folder != self.vault.root:
            self.navigate(self.folder.parent)

    def search_changed(self):
        self.page = 0; self.render()

    def change_page(self, direction):
        page = self.page
        self.page += direction; self.render()
        if self.page != page:
            self.surface.slide_page(direction)

    def render(self):
        try:
            entries = self.vault.search(self.search.text(), self.folder) if self.search.text().strip() else self.desktop_entries(self.folder)
        except (OSError, ValueError) as error:
            self.status.setText(str(error)); entries = []
        self.title.setText(self.folder.name if self.folder != self.vault.root else 'Inicio')
        relative = self.folder.relative_to(self.vault.root)
        self.breadcrumb.setText(' / '.join(relative.parts) if relative.parts else 'Carpetas, ideas y notas en un mismo lugar')
        self.up.setEnabled(self.folder != self.vault.root)
        self.page = max(0, min(self.page, (len(entries) - 1) // self.PAGE_SIZE))
        for item in self.surface.nodes:
            item.hide(); item.deleteLater()
        self.surface.nodes = []
        self.surface.selection = []
        for path in entries[self.page * self.PAGE_SIZE:(self.page + 1) * self.PAGE_SIZE]:
            item = MapNode(self.surface, path)
            item.title = path.name if path.is_dir() or path.suffix.lower() != '.md' else path.stem
            item.setText(item.title)
            item.subtitle = ('Carpeta · Doble clic' if path.is_dir() else 'Nota · Doble clic'
                             if path.suffix.lower() == '.md' else 'Archivo · Abrir con su aplicación')
            item.hidden = path.is_dir() and hidden_items.is_hidden(path)
            if item.hidden:
                item.subtitle = 'Oculta · ' + item.subtitle
                item.setAccessibleName(path.name + ' (oculta)')
            item.show(); self.surface.nodes.append(item)
        self.surface.center.title = self.title.text()
        self.surface.center.subtitle = f'{len(entries)} archivos y carpetas' if entries else 'Crea tu primera nota'
        self.page_label.setText(f'{self.page + 1} / {max(1, math.ceil(len(entries) / self.PAGE_SIZE))}')
        self.previous.setEnabled(self.page > 0); self.next.setEnabled((self.page + 1) * self.PAGE_SIZE < len(entries))
        self.surface.build_leaves(); self.surface.arrange()
        for panel in self.panels.values():
            if panel.isVisible():
                panel.raise_()

        watch_strings = {str(self.folder)}
        for node in self.surface.nodes:
            node_path = getattr(node, "path", None)
            if node_path is not None and node_path.is_dir():
                watch_strings.add(str(node_path))
        watch_strings.add(str(self.vault.root))

        for directory in list(self.watcher.directories()):
            if directory not in watch_strings:
                self.watcher.removePath(directory)
        for path in watch_strings:
            if path not in self.watcher.directories() and os.path.exists(path):
                self.watcher.addPath(path)

    def project_key(self, direction):
        """Super+Tab desde Sway: el tarjetero sale encima de las aplicaciones y al soltar Super se abre."""
        if self.windows.available:
            self.drawer.cycle(direction)
        else:
            self.step_project(direction)

    def step_project(self, direction):
        if not self.project_paths:
            return
        index = next((i for i, p in enumerate(self.project_paths) if self.folder.is_relative_to(p)), -1 if direction > 0 else 0)
        new_index = (index + direction) % len(self.project_paths)
        path = self.project_paths[new_index]
        self.navigate(path)
        self.status.setText('Proyecto: ' + path.name)

    def files_changed(self):
        if not self.vault.root.is_dir():
            return
        if not self.folder.is_dir():
            # La carpeta abierta se borró desde fuera: volver a la raíz.
            self.navigate(self.vault.root); return
        self.vault.forget_index()
        # Un fondo nuevo en la carpeta cambia también la paleta (refresh_projects ya dibuja el mapa).
        self.apply_appearance(); self.refresh_projects()

    def activate(self, path):
        if path.is_dir():
            self.navigate(path)
        elif path.suffix.lower() == '.md':
            self.open_note(path)
        elif archive_ext(path):
            self.status.setText('Revisando ' + path.name + '…'); self.apps.run('inspect', str(path))
        else:
            self.status.setText('Abriendo ' + path.name + '…'); self.apps.run('open', str(path))

    def apps_completed(self, action, data):
        if action == 'inspect':
            path = Path(data['path'])
            if data.get('warning'):
                answer = QMessageBox.question(self, 'Descomprimir', data['warning'] + '\n\n¿Quieres continuar?')
                if answer != QMessageBox.StandardButton.Yes:
                    self.status.setText(''); return
            self.status.setText('Extrayendo ' + path.name + '…')
            self.apps.run('extract', str(path), 'confirmado' if data.get('warning') else None); return
        if action == 'extract':
            self.status.setText(''); self.vault.forget_index(); self.navigate(Path(data['folder'])); return
        if action in ('open', 'choose') and isinstance(data, dict) and data.get('choose'):
            self.choose_app(data)
        elif action in ('open', 'open_with'):
            self.status.setText('')

    def open_with(self, path):
        """«Abrir con…» del menú: pregunta siempre, aunque el archivo tenga programa predeterminado."""
        self.status.setText('Buscando programas para ' + path.name + '…')
        self.apps.run('choose', str(path))

    def choose_app(self, data):
        """Archivo sin programa predeterminado: pregunta con cuál abrirlo."""
        path = Path(data['path'])
        dialog = QDialog(self); dialog.setWindowTitle('Abrir con')
        layout = QVBoxLayout(dialog)
        kind = data.get('type_name') or data.get('type') or 'desconocido'
        layout.addWidget(QLabel(f'¿Con qué programa abro «{path.name}»?\nTipo: {kind}'))
        apps = QListWidget(); apps.setMinimumSize(360, 300)
        for app in data['choose']:
            item = QListWidgetItem(QIcon.fromTheme(app.get('icon') or ''), app['name'])
            item.setData(Qt.ItemDataRole.UserRole, app['id'])
            if app.get('group') == 'suggested':
                font = item.font(); font.setBold(True); item.setFont(font)
            apps.addItem(item)
        apps.setCurrentRow(0)
        layout.addWidget(apps)
        remember = QCheckBox(f'Usar siempre este programa para archivos de tipo {kind}')
        layout.addWidget(remember)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject)
        apps.itemDoubleClicked.connect(lambda *_: dialog.accept())
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted or apps.currentItem() is None:
            self.status.setText(''); return
        app_id = apps.currentItem().data(Qt.ItemDataRole.UserRole)
        self.status.setText('Abriendo ' + path.name + ' con ' + apps.currentItem().text() + '…')
        self.apps.run('open_with', app_id, str(path), 'remember' if remember.isChecked() else None)

    def open_note(self, path, edit=False):
        try:
            path = self.vault.checked(path)
            if path in self.panels:
                panel = self.panels[path]; panel.project = self.folder
            else:
                panel = NotePanel(self, path); self.panels[path] = panel
                panel.resize(min(660, self.surface.width()), min(470, self.surface.height()))
                panel.move(max(0, self.surface.width() - panel.width() - 24), min(24 * (len(self.panels) % 4), max(0, self.surface.height() - panel.height())))
            panel.restore()
            self.place_note(panel)
            if edit and panel.pages.currentWidget() != panel.editor:
                panel.toggle_edit(); panel.editor.moveCursor(QTextCursor.MoveOperation.End)
            self.status.setText(str(path.relative_to(self.vault.root)))
        except (OSError, ValueError, UnicodeError) as error:
            self.status.setText(str(error))

    def place_note(self, panel):
        """Las notas siguen el modo del dock: Fibonacci las reparte, Pantalla completa amplía la nueva."""
        if self.windows.mode == 'fullscreen':
            panel.toggle_maximized(maximized=True)
        else:
            self.arrange_notes()

    def arrange_notes(self, nearest=False):
        """Reparte las notas abiertas en el patrón; con `nearest`, cada una al hueco que tiene más cerca."""
        panels = [p for p in self.panels.values() if p.project == self.folder and p.isVisible() and not p.minimized]
        if not panels:
            return
        area = self.surface.rect()
        try:
            boxes = arrange(Rect(0, 0, area.width(), area.height()), len(panels), self.layout_options(),
                            (max(p.minimumWidth() for p in panels), max(p.minimumHeight() for p in panels)))
        except ValueError as error:
            # Sin espacio para todas: se deja la posición que tenían.
            self.status.setText(str(error)); return
        if nearest:
            order = nearest_order([(p.x() + p.width() / 2, p.y() + p.height() / 2) for p in panels], boxes)
            panels = [panels[i] for i in order]
        for panel, box in zip(panels, boxes):
            panel.normal_geometry = None
            panel.setGeometry(box.x, box.y, box.width, box.height)

    def new_note(self, checked=False, folder=None):
        place = ask_place(self, self.vault, 'Nueva nota', folder or self.folder)
        if place:
            name, folder = place
            try:
                path = self.vault.create_note(folder, name)
                self.navigate(folder); self.open_note(path, edit=True); self.refresh_projects()
                return path
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'No se pudo crear la nota', str(error))

    def new_folder(self, checked=False, folder=None):
        place = ask_place(self, self.vault, 'Nueva carpeta', folder or self.folder)
        if place:
            name, folder = place
            try:
                path = self.vault.create_folder(folder, name)
                self.navigate(path); self.refresh_projects()
                return path
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'No se pudo crear la carpeta', str(error))

    def sort_into_folders(self, paths):
        """«Mover a Imágenes»/«a su carpeta»: cada archivo a la carpeta de su tipo junto a él."""
        from .incoming import ask_folder, move_files
        busy = [p for p in paths if p in self.panels]
        if busy:
            self.status.setText('Cierra primero las notas abiertas: ' + ', '.join(p.stem for p in busy)); return
        choices = []
        for path in paths:
            folder = ask_folder(self, path)
            if folder is None:
                return
            choices.append((path, folder))
        self.report_sorted(*move_files(self, choices, remember=False))

    def sort_loose(self, folder):
        """«Ordenar archivos sueltos…»: lista con casillas; nada se mueve hasta aceptar."""
        from .incoming import SortDialog, move_files
        dialog = SortDialog(self, folder)
        if not dialog.exec():
            return
        # Lo que tenga notas abiertas (la nota o su carpeta) se queda donde está.
        choices = [(p, f) for p, f in dialog.choices() if not any(q == p or q.is_relative_to(p) for q in self.panels)]
        self.report_sorted(*move_files(self, choices))

    def report_sorted(self, moved, errors):
        if errors:
            self.status.setText('No se pudo mover: ' + '; '.join(errors))
        elif moved:
            self.status.setText(f'Ordenados {len(moved)}: ' + ', '.join(sorted({p.parent.name for p in moved})))
        self.files_changed()

    def _open_under(self, paths):
        return [p for p in self.panels if any(p == q or p.is_relative_to(q) for q in paths)]

    # Renombra archivos o carpetas y actualiza los enlaces que apuntan a ellos
    def rename_path(self, path):
        if self._open_under([path]):
            self.status.setText('Cierra primero la nota abierta para renombrarla.'); return
        # En notas se edita sin «.md» (se añade solo); en el resto, el nombre completo para no perder la extensión.
        current = path.stem if path.is_file() and path.suffix.lower() == '.md' else path.name
        name, ok = QInputDialog.getText(self, 'Renombrar', 'Nuevo nombre:', text=current)
        if not ok or not name.strip() or name.strip() == current:
            return
        try:
            target, updated = self.vault.rename(path, name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'No se pudo renombrar', str(error)); return
        self.surface.selection = []
        self.navigate(target if target.is_dir() and path == self.folder else self.folder if self.folder.exists() else target.parent)
        self.refresh_projects()
        self.status.setText(f'Renombrado a {target.name}' + (f' · enlaces actualizados en {len(updated)} notas' if updated else ''))

    # Propiedades: ubicación, tamaño, fecha y los nombres anteriores del elemento
    def show_properties(self, path):
        from datetime import datetime
        from .model import previous_names
        try:
            info = path.stat()
        except OSError as error:
            QMessageBox.warning(self, 'Propiedades', str(error)); return
        size = info.st_size if path.is_file() else sum(f.stat().st_size for f in path.rglob('*') if f.is_file() and not f.is_symlink())
        shown = f'{size} B'
        for unit in ('KB', 'MB', 'GB', 'TB'):
            if size >= 1024:
                size /= 1024; shown = f'{size:.1f} {unit}'
        history = previous_names(path)
        lines = [f'Nombre: {path.name}', f'Ubicación: {path.parent}', f'Tamaño: {shown}',
                 'Modificado: ' + datetime.fromtimestamp(info.st_mtime).strftime('%d/%m/%Y %H:%M'), '',
                 'Nombres anteriores:' if history else 'Nombres anteriores: ninguno']
        lines += [f'  {n}' for n in reversed(history)]  # el más reciente primero
        QMessageBox.information(self, 'Propiedades', '\n'.join(lines))

    # Mover selección a papelera con validación y estado actualizado
    def trash_paths(self, paths):
        if not paths:
            return
        if self._open_under(paths):
            self.status.setText('Cierra primero las notas abiertas.'); return
        names = ', '.join(p.name for p in paths[:4]) + ('…' if len(paths) > 4 else '')
        if QMessageBox.question(self, 'Mover a la papelera', f'¿Mover a la papelera {names}?\n'
                                'Puedes recuperarlos desde Crear › Papelera.') != QMessageBox.StandardButton.Yes:
            return
        moved = []
        for path in paths:
            try:
                self.vault.trash(path); moved.append(path.name)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'No se pudo mover ' + path.name, str(error))
        if moved:
            self.surface.selection = []
            folder = self.folder
            while not folder.exists():
                folder = folder.parent
            self.navigate(folder); self.refresh_projects()
            self.status.setText('En la papelera: ' + ', '.join(moved))

    def move_to(self, paths, destination=None):
        """Mueve notas o carpetas a otro proyecto; las notas abiertas deben cerrarse antes."""
        if not paths:
            self.status.setText('Selecciona una carpeta o una nota para mover.'); return
        # Un panel abierto guarda en su ruta: moverlo debajo perdería sus cambios.
        busy = [p for p in self.panels if any(p == q or p.is_relative_to(q) for q in paths)]
        if busy:
            self.status.setText('Cierra primero las notas abiertas: ' + ', '.join(p.stem for p in busy)); return
        place = (None, destination) if destination else ask_place(self, self.vault, 'Mover a…', self.folder, ask_name=False)
        if not place:
            return
        moved = []
        for path in paths:
            try:
                moved.append(self.vault.move(path, place[1]).name)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'No se pudo mover ' + path.name, str(error))
        if moved:
            self.surface.selection = []
            self.navigate(self.folder); self.refresh_projects()
            self.status.setText('Movido a ' + place[1].name + ': ' + ', '.join(moved))

    def toggle_builtin_keyboard(self):
        on = toggle_builtin()
        self.status.setText('Este equipo no tiene teclado integrado.' if on is None else
                            'Teclado integrado ' + ('activado.' if on else 'desactivado.'))

    def open_trash(self):
        """Papelera: lo borrado con Supr, con la carpeta de la que salió; Recuperar lo devuelve."""
        dialog = QDialog(self); dialog.setWindowTitle('Papelera'); dialog.resize(560, 440)
        layout = QVBoxLayout(dialog); layout.setContentsMargins(22, 20, 22, 20); layout.setSpacing(12)
        layout.addWidget(label('PAPELERA', 'section'))
        layout.addWidget(label('Lo que mueves a la papelera se guarda aquí. Recupéralo a su carpeta cuando quieras.', 'muted'))
        items = QListWidget(); items.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(items, 1)
        empty = label('La papelera está vacía.', 'muted'); layout.addWidget(empty)

        def fill():
            items.clear()
            for path, origin in self.vault.trashed():
                where = str(Path(origin).parent) if origin else ''
                text = (path.stem if path.is_file() else path.name) + '   ·   ' + ('en ' + where if where not in ('', '.') else 'en Inicio')
                item = QListWidgetItem(symbol_icon('folder' if path.is_dir() else 'note', self.colors.accent), text)
                item.setData(Qt.ItemDataRole.UserRole, path.name); items.addItem(item)
            empty.setVisible(items.count() == 0)
            if items.count():
                items.setCurrentRow(0)

        def restore():
            restored = []
            for item in items.selectedItems():
                try:
                    restored.append(self.vault.restore(item.data(Qt.ItemDataRole.UserRole)))
                except (OSError, ValueError) as error:
                    QMessageBox.warning(dialog, 'No se pudo recuperar', str(error))
            if restored:
                self.navigate(self.folder); self.refresh_projects()
                self.status.setText('Recuperado: ' + ', '.join(p.name for p in restored))
            fill()

        row = QHBoxLayout(); row.addStretch(1)
        row.addWidget(button('Recuperar', restore)); row.addWidget(button('Cerrar', dialog.accept))
        layout.addLayout(row)
        items.itemActivated.connect(lambda _: restore())
        fill(); show_dialog(dialog)

    def new_project(self):
        name, ok = QInputDialog.getText(self, 'Nuevo proyecto', 'Nombre del proyecto:')
        if ok:
            try:
                path = self.vault.create_folder(self.vault.root, name)
                self.navigate(path); self.refresh_projects()
                self.drawer.hide()
                self.status.setText('Proyecto creado. Añade notas o pega carpetas con Ctrl+V.')
                return path
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, 'No se pudo crear el proyecto', str(error))

    def follow_link(self, url, source):
        try:
            path = self.vault.resolve_note(url.toString(), source, any_kind=True)
            if path.suffix.lower() != '.md' or path.is_dir():
                self.activate(path); return  # carpeta/proyecto: navegar; otro archivo: su programa
            self.open_note(path)
            if url.fragment() and path in self.panels:
                self.panels[path].reader.scrollToAnchor(url.fragment())
        except (OSError, ValueError) as error:
            self.status.setText(str(error))

    def open_first_note(self):
        notes = list(self.vault.notes(self.folder))
        if notes:
            self.open_note(notes[0])

    def close_top_note(self):
        if self.drawer.isVisible():
            announcing = self.drawer.announce_timer.isActive()
            self.drawer.hide()
            if not announcing:
                return  # abierto a mano: Esc/Ctrl+W solo lo cierran
            # Solo asomaba por el cambio de escritorio: la tecla sigue con lo suyo.
        visible = [p for p in self.surface.children() if isinstance(p, NotePanel) and p.isVisible()]
        focused = QApplication.focusWidget()
        for panel in visible:
            if focused == panel or (focused is not None and panel.isAncestorOf(focused)):
                panel.close_note(); return
        # Sin nota enfocada, Esc vuelve a la carpeta anterior (como Retroceso, con animación).
        if self.search.text():
            self.search.clear(); self.power_box.hide()
        elif self.folder != self.vault.root:
            self.surface.close_node()
        elif visible:
            visible[-1].close_note()
        else:
            self.power_box.hide()

    def update_dock(self):
        while self.dock.count():
            item = self.dock.takeAt(0)
            if item.widget():
                item.widget().hide(); item.widget().deleteLater()
        size = QSize(self.accessibility.look.dock_icons, self.accessibility.look.dock_icons)
        def add_access(item):
            self.dock.addWidget(item)
            item.setIconSize(size); item.ensurePolished()
            icon_width = item.iconSize().width() + 8 if not item.icon().isNull() else 0
            available = 260 - 34 - icon_width
            full_text = item.text()
            item.setText(item.fontMetrics().elidedText(full_text, Qt.TextElideMode.ElideRight, available))
            item.setAccessibleName(full_text)
            item.setFixedWidth(max(110, item.fontMetrics().horizontalAdvance(item.text()) + 34 + icon_width))
        add_access(button('Aplicaciones', lambda: self.open_applications()))
        add_access(button('Papelera', self.open_trash))
        keyboard = button('Teclado', self.toggle_builtin_keyboard)
        keyboard.setToolTip('Activa o desactiva el teclado y el touchpad integrados del portátil.')
        add_access(keyboard)
        mode = button('Fibonacci' if self.windows.mode == 'fibonacci' else 'Pantalla completa', self.toggle_app_mode)
        mode.setToolTip('Cómo se abren notas y aplicaciones: Fibonacci las reparte, Pantalla completa ocupa todo. Pulsa para cambiar.')
        add_access(mode)
        pattern = button('Patrón', self.arrange_pattern)
        pattern.setToolTip('Coloca notas y aplicaciones en el patrón, cada una en el hueco que tiene más cerca.')
        add_access(pattern)
        if self.windows.available:
            for window in self.app_windows:
                item = button(window['name'], lambda checked=False, w=window: self.windows.toggle(w['id'], w['hidden']))
                item.setIcon(symbol_icon('window', self.colors.accent))
                item.setObjectName('minimized' if window['hidden'] else 'openNote')
                item.setToolTip(('Recuperar: ' if window['hidden'] else 'Enfocar o minimizar: ') + window['name'])
                add_access(item)
        for app in self.apps.favorites:
            item = button('★ ' + app['name'], lambda checked=False, a=app: self.apps.run('launch', a['id']))
            item.setToolTip(app['name']); add_access(item)
        current = [p for p in self.panels.values() if p.project == self.folder]
        for panel in current:
            item = button(panel.path.stem, panel.restore)
            item.setIcon(symbol_icon('window', self.colors.accent)); item.setMaximumWidth(200)
            item.setToolTip(('Recuperar: ' if panel.minimized else 'Enfocar: ') + panel.path.stem)
            item.setObjectName('minimized' if panel.minimized else 'openNote')
            add_access(item)
        self.dock.addStretch()
        tray = getattr(self, 'tray', None) if self.accessibility.look.show_tray else None
        for key, item in (tray.items.items() if tray else []):
            if not item.get('passive'):
                self.dock.addWidget(self.tray_button(key, item))

    def peek_dock(self):
        area = self.dock_frame.geometry().adjusted(0, -24, 0, 24)
        near = area.contains(self.dock_frame.parentWidget().mapFromGlobal(QCursor.pos()))
        self.dock_frame.setVisible(near or self.dock_frame.isAncestorOf(QApplication.focusWidget()))

    def tray_button(self, key, item):
        """Icono de la bandeja en el dock: clic abre la aplicación, clic derecho su menú."""
        widget = QPushButton(); widget.setObjectName('tray')
        widget.setCursor(Qt.CursorShape.PointingHandCursor)
        widget.setToolTip(item['title']); widget.setAccessibleName(item['title'])
        if item['pixmap']:
            width, height, data = item['pixmap']
            icon = QIcon(QPixmap.fromImage(QImage(argb_to_bgra(data), width, height, QImage.Format.Format_ARGB32)))
        elif item['theme_path'] and Path(item['theme_path'], item['icon_name'] + '.png').is_file():
            icon = QIcon(str(Path(item['theme_path'], item['icon_name'] + '.png')))
        else:
            icon = QIcon.fromTheme(item['icon_name'])
        if icon.isNull():
            widget.setText(item['title'][:14])
        else:
            widget.setIcon(icon); widget.setIconSize(QSize(self.accessibility.look.dock_icons, self.accessibility.look.dock_icons))

        def fill(menu, entries):
            for entry_id, text, enabled, separator, children in entries:
                if separator:
                    menu.addSeparator()
                elif children:
                    fill(menu.addMenu(text), children)
                else:
                    action = menu.addAction(text); action.setEnabled(enabled)
                    action.triggered.connect(lambda checked=False, i=entry_id: self.tray.menu_clicked(key, i))

        def show_menu():
            menu = QMenu(self)  # del escritorio: el dock se rehace y borraría el botón con el menú abierto
            fill(menu, self.tray.menu(key))
            if not menu.isEmpty():
                menu.exec(widget.mapToGlobal(QPoint(0, -menu.sizeHint().height())))
            menu.deleteLater()
        widget.clicked.connect(lambda: show_menu() if item['is_menu'] else self.tray.activate(key, 0, 0, show_menu))
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        widget.customContextMenuRequested.connect(lambda pos: show_menu())
        return widget

    def ask_power(self, action):
        if not self.system_session:
            return
        while self.power_row.count():
            item = self.power_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.power_row.addWidget(label({'reboot': '¿Reiniciar el equipo?', 'logout': '¿Cerrar sesión?'}.get(action, '¿Apagar el equipo?')))
        self.power_row.addWidget(button('Cancelar', self.power_box.hide))
        self.power_row.addWidget(button('Confirmar', lambda: self.power(action))); self.power_box.show()

    def power(self, action):
        if not self.system_session or action not in ('reboot', 'poweroff', 'logout'):
            return
        if self.files.busy:
            self.status.setText('Espera a que termine la copia antes de apagar.'); return
        if not all(panel.can_close() for panel in list(self.panels.values())):
            return
        # Cerrar sesión sale de Sway; greetd vuelve a abrir el escritorio solo.
        argv = ['swaymsg', 'exit'] if action == 'logout' else ['systemctl', action]
        result = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        if result.returncode:
            self.status.setText(result.stderr.strip() or 'No se pudo completar la acción.')

    def closeEvent(self, event):
        if self.files.busy:
            event.ignore(); self.status.setText('Espera a que termine la copia antes de cerrar.')
        elif self.kiosk:
            event.ignore(); self.status.setText('Usa los controles de sesión para apagar.')
        elif all(panel.can_close() for panel in list(self.panels.values())):
            event.accept()
        else:
            event.ignore()


def main():
    # Mantener el punto de entrada pequeño permite usar la misma interfaz
    # como aplicación Fedora, sesión Live y captura de pruebas sin pantalla.
    parser = argparse.ArgumentParser(description='PrOSperus desktop — escritorio de proyectos')
    parser.add_argument('--root', type=Path, default=Path('/usr/share/prosperus/demo'))
    parser.add_argument('--kiosk', action='store_true')
    parser.add_argument('--system-session', action='store_true')
    parser.add_argument('--screenshot', type=Path)
    args = parser.parse_args()
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)  # lo pide Qt WebEngine (diagramas)
    app = QApplication(sys.argv[:1]); app.setApplicationName('PrOSperus desktop')
    app.setDesktopFileName('org.prosperus.Desktop')
    from .appearance import speak_spanish; speak_spanish(app)
    app.setStyleSheet(STYLE)
    try:
        desktop = Desktop(args.root, args.kiosk, args.system_session)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
    # Bajo Sway el escritorio es la ventana de mosaico y ya ocupa la pantalla;
    # en pantalla completa taparía las aplicaciones flotantes.
    desktop.showFullScreen() if args.kiosk and not os.environ.get('SWAYSOCK') else desktop.show()
    desktop.windows.start()
    if desktop.system_session:
        QTimer.singleShot(1500, desktop.offer_drivers)
        from .updates import UpdateNotice
        desktop.update_notice = UpdateNotice(desktop)
    if args.screenshot:
        def capture():
            desktop.grab().save(str(args.screenshot)); app.quit()
        QTimer.singleShot(500, capture)
    sys.exit(app.exec())
