"""Project colours and inherited wallpapers from the accepted Obsidian demo."""
# SPDX-License-Identifier: GPL-3.0-only
from functools import lru_cache
import hashlib
import math

from PySide6.QtCore import QLibraryInfo, QLocale, QPointF, QRectF, Qt, QTranslator
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget


# Predefinidos para projects con nombre concreto; el resto se calculan por hash
HUES = {'Bienvenida': 92, 'Cuaderno': 34, 'Laboratorio': 207,
        'Permacultivo': 92, 'DND': 30, 'Club social': 38,
        'Escritorio Obsidian': 145, 'Cursos 3D': 207, 'Máster Tienda': 345}


# Genera una paleta de colores a partir de un tono base (HSL)
class Palette:
    def __init__(self, hue=145):
        # Convierte HSL a hex para cada rol de color
        def colour(saturation, lightness):
            return QColor.fromHsl(hue, saturation, lightness).name()
        # Colores suaves: poca saturación y bordes discretos; el acento ya no chilla.
        self.base = colour(34, 20)
        self.panel = colour(30, 31)
        self.card = colour(28, 40)
        self.hover = colour(30, 54)
        self.border = colour(26, 74)
        self.accent = colour(42, 186)
        self.text = colour(22, 228)
        self.muted = colour(18, 160)
        # Velo del prototipo: --pd-shade = hsl(h, s, 5%), teñido, no negro.
        self.shade = colour(45, 13)
        # Letra del escritorio (Fondos → Letra); 'sans-serif' es la del sistema (Accesibilidad → Letra).
        self.font = 'sans-serif'

    # Devuelve hoja de estilos CSS lista para aplicar
    def css(self):
        return f"""
        QWidget {{ background: transparent; color: {self.text}; font-family: '{self.font}'; font-size: 13px; }}
        QMainWindow, QDialog {{ background: {self.base}; }}
        QPushButton {{ background: {self.card}; border: 1px solid {self.border}; border-radius: 12px;
                       padding: 10px 18px; text-align: left; }}
        QPushButton:hover {{ background: {self.hover}; border-color: {self.accent}; }}
        QPushButton:pressed {{ background: {self.panel}; }}
        QPushButton:focus {{ border: 1px solid {self.accent}; }}
        QPushButton:checked {{ background: {self.hover}; border: 1px solid {self.accent}; }}
        QPushButton:disabled {{ color: {self.muted}; border-color: {self.panel}; }}
        QPushButton#minimized {{ background: {self.hover}; border: 1px solid {self.accent}; }}
        QPushButton#tray {{ background: rgba(0, 0, 0, 0.45); border: 1px solid rgba(0, 0, 0, 0.6); border-radius: 10px; padding: 6px 8px; }}
        QPushButton#tray:hover {{ background: rgba(0, 0, 0, 0.7); border-color: {self.accent}; }}
        QPushButton::menu-indicator {{ image: url({arrow('down', self.muted)}); width: 10px; height: 6px;
                       subcontrol-origin: padding; subcontrol-position: right center; right: 12px; }}
        QPushButton#menuButton {{ text-align: center; padding-right: 34px; }}
        QLineEdit, QComboBox, QSpinBox {{ background: {self.panel}; border: 1px solid {self.border}; border-radius: 10px;
                       padding: 9px 12px; min-height: 18px; selection-background-color: {self.hover}; }}
        QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 22px; }}
        QComboBox QAbstractItemView {{ background: {self.panel}; border: 1px solid {self.border}; padding: 6px;
                       selection-background-color: {self.hover}; outline: none; }}
        QCheckBox, QRadioButton {{ spacing: 10px; padding: 4px 0; }}
        QCheckBox::indicator, QRadioButton::indicator {{ width: 18px; height: 18px; border: 1px solid {self.border};
                       border-radius: 6px; background: {self.panel}; }}
        QRadioButton::indicator {{ border-radius: 9px; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {self.accent}; border-color: {self.accent}; }}
        QCheckBox::indicator:checked {{ image: url({arrow('check', self.base)}); }}
        QMenu {{ background: {self.panel}; border: 1px solid {self.border}; border-radius: 14px; padding: 8px; }}
        QMenu::item {{ padding: 10px 26px 10px 14px; border-radius: 9px; margin: 1px 0; }}
        QMenu::item:selected {{ background: {self.hover}; }}
        QMenu::item:disabled {{ color: {self.muted}; }}
        QMenu::icon {{ padding-left: 12px; }}
        QMenu::separator {{ height: 1px; background: {self.border}; margin: 6px 10px; }}
        QListWidget {{ background: {self.panel}; border: 1px solid {self.border}; border-radius: 12px; padding: 6px; outline: none; }}
        QListWidget::item {{ padding: 8px 10px; border-radius: 8px; }}
        QListWidget::item:hover {{ background: {self.card}; }}
        QLabel#title {{ font-size: 30px; font-weight: bold; }}
        QLabel#eyebrow {{ color: {self.accent}; font-size: 11px; letter-spacing: 2px; }}
        QLabel#muted {{ color: {self.muted}; font-size: 11px; }}
        QLabel#section {{ color: {self.accent}; font-size: 11px; letter-spacing: 1.5px; padding-top: 6px; }}
        QFrame#sidebar {{ background: {self.base}; border-right: 1px solid {self.border}; }}
        QFrame#dock {{ background: {self.panel}; border: 1px solid {self.border}; border-radius: 16px; }}
        QFrame#note {{ border: 1px solid {self.border}; border-radius: 16px; }}
        QLabel#noteTitle {{ font-size: 16px; font-weight: bold; }}
        QTextBrowser, QPlainTextEdit {{ border: none; background: transparent; padding: 18px 22px; selection-background-color: {self.hover}; font-size: 15px; }}
        QScrollArea {{ border: none; background: transparent; }}
        QScrollBar:horizontal {{ height: 6px; background: transparent; }}
        QScrollBar:vertical {{ width: 7px; background: transparent; }}
        QScrollBar::handle {{ background: {self.border}; border-radius: 3px; min-width: 24px; min-height: 24px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
        QToolTip {{ background: {self.panel}; color: {self.text}; border: 1px solid {self.border}; border-radius: 8px; padding: 6px 10px; }}
        QDialogButtonBox QPushButton, QMessageBox QPushButton {{ text-align: center; min-width: 76px; }}
        QLabel#qt_msgboxex_icon_label {{ max-width: 0; max-height: 0; margin: 0; padding: 0; }}
        QMessageBox QLabel {{ font-size: 14px; }}
        QComboBox::down-arrow, QSpinBox::down-arrow {{ image: url({arrow('down', self.muted)}); width: 10px; height: 6px; }}
        QSpinBox::up-arrow {{ image: url({arrow('up', self.muted)}); width: 10px; height: 6px; }}
        QComboBox::down-arrow:hover, QSpinBox::down-arrow:hover {{ image: url({arrow('down', self.accent)}); }}
        QSpinBox::up-arrow:hover {{ image: url({arrow('up', self.accent)}); }}
        QSpinBox {{ padding-right: 26px; }}
        QSpinBox::up-button {{ subcontrol-position: top right; margin: 4px 6px 0 0; }}
        QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 6px 4px 0; }}
        QSlider {{ min-height: 24px; }}
        QSlider::groove:horizontal {{ height: 6px; background: {self.card}; border-radius: 3px; }}
        QSlider::sub-page:horizontal {{ background: {self.accent}; border-radius: 3px; }}
        QSlider::handle:horizontal {{ background: {self.text}; width: 18px; margin: -6px 0; border-radius: 9px; }}
        QToolButton {{ background: {self.card}; border: 1px solid {self.border}; border-radius: 10px; padding: 7px 12px; }}
        QToolButton:hover {{ background: {self.hover}; border-color: {self.accent}; }}
        QToolButton:checked {{ background: {self.hover}; border-color: {self.accent}; }}
        QToolButton::menu-indicator {{ width: 0; }}
        """


def arrow(direction, color):
    """Flecha pequeña o marca de casilla (SVG) del color pedido; devuelve su ruta."""
    import os, tempfile
    from pathlib import Path
    folder = Path(os.environ.get('XDG_RUNTIME_DIR') or tempfile.gettempdir()) / 'prosperus' / 'arrows'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{direction}-{color.lstrip('#')}.svg"
    if not path.exists():
        if direction == 'check':
            path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
                            f'<polyline points="3,7.5 6,10.5 11,4" fill="none" stroke="{color}" stroke-width="2" '
                            f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
            return path.as_posix()
        points = '1,1 5,5 9,1' if direction == 'down' else '1,5 5,1 9,5'
        path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">'
                        f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.6" '
                        f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    return path.as_posix()


def speak_spanish(app):
    """Botones estándar de Qt (Sí, No, Cancelar, Guardar…) en español, como el resto del escritorio."""
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    for name in ('qtbase_es', 'qt_es'):
        translator = QTranslator(app)
        if translator.load(name, folder):
            app.installTranslator(translator)
    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Spain))


# Devuelve la Palette adecuada: con un tono elegido, la suya; si no, el tono del fondo; si no, HUES o hash del nombre
def palette_for(vault, folder, minute=None):
    """Colores y letra del escritorio de la carpeta."""
    from .wallpaper_schedule import load
    palette = hue_palette(vault, folder, minute)
    owner, _ = wallpaper_owner(vault, folder)
    letra = load(owner)['letra'] if owner else None
    if letra:
        from .font_finder import ensure_font
        ensure_font(letra); palette.font = letra
    return palette


def hue_palette(vault, folder, minute=None):
    folder = vault.checked(folder)
    previous, current, mix, tone_name = wallpaper_scene(vault, folder, minute)
    from .tones import tone
    chosen = tone(tone_name)
    if chosen is not None:
        return chosen.palette()
    wallpaper = current if mix >= .5 else previous
    if wallpaper:
        try:
            modified = wallpaper.stat().st_mtime_ns
        except OSError:
            modified = None
        hue = wallpaper_hue(wallpaper, modified)
        if hue is not None:
            return Palette(hue)
    relative = folder.relative_to(vault.root)
    name = relative.parts[0] if relative.parts else ''
    hue = HUES.get(name, int(hashlib.sha256(name.encode()).hexdigest()[:4], 16) % 360 if name else 145)
    return Palette(hue)


def minute_now():
    import time
    now = time.localtime()
    return now.tm_hour * 60 + now.tm_min


def wallpaper_owner(vault, folder):
    """(carpeta que manda en el fondo, su wallpaper.*): la más cercana hacia arriba con fondo o con .fondo.json."""
    from .wallpaper_schedule import CONFIG
    current = vault.checked(folder)
    if current.is_file():
        current = current.parent
    while True:
        base = None
        for suffix in ('png', 'jpg', 'jpeg', 'webp', 'avif'):
            candidate = current / ('wallpaper.' + suffix)
            if candidate.is_file():
                try:
                    base = vault.checked(candidate); break
                except (OSError, ValueError):
                    continue
        if base is not None or (current / CONFIG).is_file():
            return current, base
        if current == vault.root:
            return None, None
        current = current.parent


def wallpaper_scene(vault, folder, minute=None):
    """Lo que se ve ahora en la carpeta: (imagen anterior, imagen actual, mezcla 0-1, tono que manda).
    Las imágenes ya vienen recoloreadas con su tono (tones.toned_wallpaper)."""
    from .tones import toned_wallpaper
    from .wallpaper_schedule import scene
    owner, base = wallpaper_owner(vault, folder)
    if owner is None:
        return None, None, 1.0, 'fondo'
    before, before_tone, now, now_tone, mix = scene(owner, base, minute_now() if minute is None else minute)
    return (toned_wallpaper(before, before_tone), toned_wallpaper(now, now_tone), mix,
            now_tone if mix >= .5 else before_tone)


# El fondo que se ve ahora en la carpeta (con horario y tono aplicados); None si no hay
def wallpaper_for(vault, folder, minute=None):
    previous, current, mix, _ = wallpaper_scene(vault, folder, minute)
    return current if mix >= .5 else previous


# Cachea Pixmaps para evitar recargas; modificado permite invalidar cuando cambia el archivo
@lru_cache(maxsize=12)
def wallpaper_pixmap(path, modified):
    return QPixmap(str(path))


# Calcula el tono circular promedio del wallpaper, ponderado por saturación y valor; cacheado
@lru_cache(maxsize=32)
def wallpaper_hue(path, modified):
    """Devuelve el tono circular promedio del wallpaper."""
    image = QImage(str(path))
    if image.isNull():
        return None
    image = image.scaled(48, 48, Qt.IgnoreAspectRatio, Qt.FastTransformation)
    total_weight = 0.0
    weighted_x = 0.0
    weighted_y = 0.0
    for y in range(image.height()):
        for x in range(image.width()):
            color = QColor(image.pixel(x, y))
            hue = color.hue()
            if hue == -1:   # píxel inválido
                continue
            saturation = color.saturation()
            value = color.value()
            weight = saturation * value
            if weight <= 0:
                continue
            rad = math.radians(hue)
            weighted_x += weight * math.cos(rad)
            weighted_y += weight * math.sin(rad)
            total_weight += weight
    if total_weight < 1:
        return None
    hue_deg = math.degrees(math.atan2(weighted_y, weighted_x))
    if hue_deg < 0:
        hue_deg += 360
    return int(round(hue_deg))


# Pinta el fondo: base color, wallpaper escalado y sombra superpuesta
# shade puede ser un número (velo uniforme) o (arriba, centro, abajo) para un
# degradado vertical: oscurece solo donde hay texto y deja ver la foto.
def paint_wallpaper(painter, rect, path, base, shade=80, tint='#000000', previous=None, mix=1.0):
    painter.fillRect(rect, QColor(base))
    # Fundido entre la imagen anterior y la actual (fondos por horas).
    layers = [(path, 1.0)] if previous is None or previous == path or mix >= 1 else [(previous, 1.0), (path, mix)]
    for source_path, opacity in layers:
        if not source_path:
            continue
        try:
            pixmap = wallpaper_pixmap(source_path, source_path.stat().st_mtime_ns)
        except OSError:
            pixmap = QPixmap()
        if not pixmap.isNull():
            scale = max(rect.width() / pixmap.width(), rect.height() / pixmap.height())
            w, h = rect.width() / scale, rect.height() / scale
            source = QRectF((pixmap.width() - w) / 2, (pixmap.height() - h) / 2, w, h)
            painter.setOpacity(opacity)
            painter.drawPixmap(QRectF(rect), pixmap, source)
            painter.setOpacity(1.0)
    if isinstance(shade, tuple):
        top, middle, bottom = shade
        veil = QLinearGradient(0, rect.top(), 0, rect.bottom())
        for stop, alpha in ((0, top), (0.22, middle), (0.70, middle), (1, bottom)):
            colour = QColor(tint); colour.setAlpha(alpha)
            veil.setColorAt(stop, colour)
        painter.fillRect(rect, veil)
    else:
        colour = QColor(tint); colour.setAlpha(shade)
        painter.fillRect(rect, colour)


# Iconos por tipo de archivo (colores-archivos.json): trazos en la cuadrícula 0-24; (x, y, r) suelto = círculo.
PAGE = [[(6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)], [(14, 3), (14, 8), (19, 8)]]
FILE_SHAPES = {
    'file': PAGE,
    'text': [[(4, 5), (20, 5)], [(4, 10), (20, 10)], [(4, 15), (20, 15)], [(4, 20), (13, 20)]],
    'pdf': [[(1.5, 18), (1.5, 6), (5, 6), (6.5, 7.5), (6.5, 11), (5, 12.5), (1.5, 12.5)],
            [(9.5, 6), (12.5, 6), (14.5, 8.5), (14.5, 15.5), (12.5, 18), (9.5, 18), (9.5, 6)],
            [(22.5, 6), (17.5, 6), (17.5, 18)], [(17.5, 12), (21.5, 12)]],
    'document': [[(2, 14), (6.5, 3), (11, 14)], [(3.6, 10), (9.4, 10)], [(14, 6), (22, 6)], [(14, 12), (22, 12)],
                 [(2, 18), (22, 18)], [(2, 22), (14, 22)]],
    'sheet': [[(3, 4), (21, 4), (21, 20), (3, 20), (3, 4)], [(3, 9.3), (21, 9.3)], [(3, 14.6), (21, 14.6)],
              [(9, 4), (9, 20)], [(15, 4), (15, 20)]],
    'slides': [[(2, 4), (22, 4)], [(4, 4), (4, 15), (20, 15), (20, 4)], [(12, 15), (7, 21)], [(12, 15), (17, 21)],
               [(9, 12), (9, 10)], [(12, 12), (12, 8)], [(15, 12), (15, 7)]],
    'vector': [[(4, 17), (4.8, 12), (7.5, 8), (12, 6.5), (16.5, 8), (19.2, 12), (20, 17)], [(4, 6.5), (20, 6.5)],
               (4, 19, 2), (20, 19, 2), (12, 6.5, 2)],
    'image': [[(3, 4), (21, 4), (21, 20), (3, 20), (3, 4)], [(3, 17), (9, 11), (14, 16), (17, 13), (21, 17)],
              (15.5, 8.5, 1.8)],
    'layers': [[(12, 3), (21, 8), (12, 13), (3, 8), (12, 3)], [(3, 12), (12, 17), (21, 12)], [(3, 16), (12, 21), (21, 16)]],
    'blender': [(14, 14, 7), (14, 14, 2.5), [(2, 17), (12, 7.3), (5, 7.3)], [(12, 7.3), (8, 3)]],
    'gear': [(12, 12, 6), (12, 12, 2.2), [(12, 6), (12, 2)], [(12, 18), (12, 22)], [(6, 12), (2, 12)], [(18, 12), (22, 12)],
             [(7.8, 7.8), (5, 5)], [(16.2, 7.8), (19, 5)], [(7.8, 16.2), (5, 19)], [(16.2, 16.2), (19, 19)]],
    'cube': [[(12, 2.5), (20.5, 7), (20.5, 17), (12, 21.5), (3.5, 17), (3.5, 7), (12, 2.5)],
             [(3.5, 7), (12, 11.5), (20.5, 7)], [(12, 11.5), (12, 21.5)]],
    'mesh': [[(12, 3), (21, 19), (3, 19), (12, 3)], [(7.5, 11), (16.5, 11), (12, 19), (7.5, 11)]],
    # Impresora 3D: base, marco abierto, puente con cabezal y pieza por capas.
    'printer': [[(1.5, 19), (22.5, 19), (22.5, 22.5), (1.5, 22.5), (1.5, 19)], [(4, 19), (4, 1.5), (20, 1.5), (20, 19)],
                [(4, 6), (9, 6)], [(15, 6), (20, 6)], [(9, 4), (15, 4), (15, 7.5), (12, 10.5), (9, 7.5), (9, 4)],
                [(8, 16), (16, 16)], [(9.5, 13.2), (14.5, 13.2)]],
    'nozzle': [[(7, 2), (17, 2), (17, 9), (13.5, 13), (10.5, 13), (7, 9), (7, 2)], [(7, 6), (17, 6)],
               [(12, 13), (12, 17), (20, 17), (20, 21), (4, 21)]],
    'video': [[(2, 5), (22, 5), (22, 19), (2, 19), (2, 5)], [(10, 8.5), (15.5, 12), (10, 15.5), (10, 8.5)]],
    'audio': [(6.5, 18, 3), (17.5, 16, 3), [(9.5, 18), (9.5, 5), (20.5, 3), (20.5, 16)], [(9.5, 9), (20.5, 7)]],
    'archive': [[(2, 4), (22, 4), (22, 9), (2, 9), (2, 4)], [(4, 9), (4, 21), (20, 21), (20, 9)], [(9, 13), (15, 13)]],
    'code': [[(7, 6), (1.5, 12), (7, 18)], [(17, 6), (22.5, 12), (17, 18)], [(14, 4), (10, 20)]],
}


# Dibuja un símbolo vectorial en el rectángulo dado (coordenadas 0-24)
def draw_symbol(painter, rect, kind, color):
    painter.save()
    painter.translate(rect.x(), rect.y())
    # Escala el path de 24x24 al tamaño real del rectángulo
    painter.scale(rect.width() / 24, rect.height() / 24)
    painter.setPen(QPen(QColor(color), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    path = QPainterPath()
    if kind in FILE_SHAPES:
        for shape in FILE_SHAPES[kind]:
            if isinstance(shape, tuple):
                x, y, radius = shape
                painter.drawEllipse(QPointF(x, y), radius, radius)
            else:
                painter.drawPolyline([QPointF(*point) for point in shape])
    elif kind == 'folder':
        path.moveTo(3, 7); path.lineTo(3, 4); path.lineTo(10, 4); path.lineTo(13, 7); path.lineTo(21, 7)
        path.lineTo(21, 19); path.lineTo(3, 19); path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(4, 10, 17, 10)
    elif kind == 'window':
        painter.drawRoundedRect(QRectF(3, 4, 18, 16), 2, 2)
        painter.drawLine(3, 9, 21, 9)
    elif kind == 'folders':
        # Dos carpetas desplazadas
        p1 = QPainterPath()
        p1.moveTo(3, 7); p1.lineTo(3, 4); p1.lineTo(10, 4); p1.lineTo(13, 7); p1.lineTo(21, 7)
        p1.lineTo(21, 19); p1.lineTo(3, 19); p1.closeSubpath()
        painter.drawPath(p1)
        p2 = QPainterPath()
        p2.moveTo(7, 11); p2.lineTo(7, 8); p2.lineTo(14, 8); p2.lineTo(17, 11); p2.lineTo(21, 11)
        p2.lineTo(21, 23); p2.lineTo(7, 23); p2.closeSubpath()
        painter.drawPath(p2)
    elif kind == 'search':
        # Círculo r=6 en (10,10) + mango a (20,20)
        painter.drawEllipse(QPointF(10, 10), 6, 6)
        painter.drawLine(14, 14, 20, 20)
    elif kind == 'note-plus':
        # Nota más pequeña + '+' en esquina inferior derecha
        p = QPainterPath()
        p.moveTo(8, 5); p.lineTo(14, 5); p.lineTo(17, 8); p.lineTo(17, 19)
        p.lineTo(8, 19); p.closeSubpath()
        painter.drawPath(p)
        painter.drawLine(14, 5, 14, 8); painter.drawLine(14, 8, 17, 8)
        # signo +
        painter.drawLine(14, 15, 18, 15)
        painter.drawLine(16, 13, 16, 17)
    elif kind == 'folder-plus':
        # Contorno de carpeta + '+' centrado
        p = QPainterPath()
        p.moveTo(3, 7); p.lineTo(3, 4); p.lineTo(10, 4); p.lineTo(13, 7); p.lineTo(21, 7)
        p.lineTo(21, 19); p.lineTo(3, 19); p.closeSubpath()
        painter.drawPath(p)
        # signo + en centro (12,13)
        painter.drawLine(9, 13, 15, 13)
        painter.drawLine(12, 10, 12, 16)
    elif kind == 'apps':
        # 2x2 cuadrados redondeados 7x7, gap 2, desde (4,4)
        for i in range(2):
            for j in range(2):
                x = 4 + j * 9
                y = 4 + i * 9
                painter.drawRoundedRect(QRectF(x, y, 7, 7), 1, 1)
    elif kind == 'sliders':
        # 3 líneas horizontales con perillas circulares en x distintas
        for i, (y, knob_x) in enumerate([(6, 8), (12, 12), (18, 16)]):
            painter.drawLine(4, y, 20, y)
            painter.drawEllipse(QPointF(knob_x, y), 3, 3)
    elif kind == 'help':
        # Círculo r=9 centrado + '?' (arco y punto)
        painter.drawEllipse(QPointF(12, 12), 9, 9)
        qp = QPainterPath()
        qp.moveTo(12, 7)
        qp.arcTo(QRectF(9, 7, 6, 6), 0, -180)
        qp.lineTo(12, 13)
        qp.lineTo(12, 15)
        painter.drawPath(qp)
        painter.drawEllipse(QPointF(12, 17), 1, 1)
    elif kind == 'refresh':
        # Arco circular abierto ~300° r=7 + flecha
        p = QPainterPath()
        p.arcMoveTo(QRectF(5, 5, 14, 14), 30)
        p.arcTo(QRectF(5, 5, 14, 14), 30, -300)
        painter.drawPath(p)
        painter.drawLine(11, 17, 12, 19)
        painter.drawLine(13, 17, 12, 19)
    elif kind == 'save':
        # Marca de verificación
        painter.drawLine(7, 12, 11, 16)
        painter.drawLine(11, 16, 17, 8)
    elif kind in ('play', 'pause', 'previous', 'next'):
        # Controles de reproducción, rellenos (las letras ⏮ ⏸ ⏭ no vienen en las fuentes del sistema).
        painter.setBrush(QColor(color))
        shapes = {'play': [[(8, 5), (19, 12), (8, 19)]],
                  'pause': [[(7, 6), (10, 6), (10, 18), (7, 18)], [(14, 6), (17, 6), (17, 18), (14, 18)]],
                  'previous': [[(6, 6), (8, 6), (8, 18), (6, 18)], [(18, 6), (9, 12), (18, 18)]],
                  'next': [[(16, 6), (18, 6), (18, 18), (16, 18)], [(6, 6), (15, 12), (6, 18)]]}[kind]
        for points in shapes:
            shape = QPainterPath(); shape.moveTo(*points[0])
            for point in points[1:]:
                shape.lineTo(*point)
            shape.closeSubpath(); painter.drawPath(shape)
    elif kind == 'close':
        # X
        painter.drawLine(7, 7, 17, 17)
        painter.drawLine(17, 7, 7, 17)
    elif kind == 'trash':
        # Cubo con tapa
        painter.drawLine(5, 7, 19, 7)
        painter.drawLine(10, 7, 10, 5); painter.drawLine(10, 5, 14, 5); painter.drawLine(14, 5, 14, 7)
        p = QPainterPath(); p.moveTo(7, 7); p.lineTo(8, 20); p.lineTo(16, 20); p.lineTo(17, 7)
        painter.drawPath(p)
        painter.drawLine(11, 10, 11, 17); painter.drawLine(13, 10, 13, 17)
    elif kind == 'power':
        # Arco abierto arriba + línea vertical
        p = QPainterPath()
        p.arcMoveTo(QRectF(5, 5, 14, 14), 45)
        p.arcTo(QRectF(5, 5, 14, 14), 45, 270)
        painter.drawPath(p)
        painter.drawLine(12, 8, 12, 16)
    elif kind == 'restart':
        # Arco circular + flecha, espejo de refresh
        p = QPainterPath()
        p.arcMoveTo(QRectF(5, 5, 14, 14), 150)
        p.arcTo(QRectF(5, 5, 14, 14), 150, 300)
        painter.drawPath(p)
        painter.drawLine(11, 7, 12, 5)
        painter.drawLine(13, 7, 12, 5)
    else:
        path.moveTo(6, 3); path.lineTo(14, 3); path.lineTo(19, 8); path.lineTo(19, 21)
        path.lineTo(6, 21); path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(14, 3, 14, 8); painter.drawLine(14, 8, 19, 8)
        painter.drawLine(9, 12, 16, 12); painter.drawLine(9, 16, 16, 16)
    painter.restore()


# Crea un QIcon de 24x24 renderizando el símbolo con el color dado
def symbol_icon(kind, color):
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_symbol(painter, QRectF(0, 0, 24, 24), kind, color)
    painter.end()
    return QIcon(pixmap)


# QWidget que pinta el fondo de pantalla heredado
class Wallpaper(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.wallpaper = None
        self.previous, self.mix = None, 1.0
        self.palette = Palette()
        self.living = None  # capa animada (living_wallpaper), si está activada

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.living is not None:
            self.living.setGeometry(self.rect())

    # paintEvent personalizado: usa paint_wallpaper con la palette base
    def paintEvent(self, event):
        if self.living is not None:
            return  # el fondo lo pinta la GPU, debajo
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        paint_wallpaper(painter, self.rect(), self.wallpaper, self.palette.base, (110, 30, 120), self.palette.shade,
                        self.previous, self.mix)
# Iconos minimalistas (referencia estética)
# Referencia: Numix / Papirus / Breeze minimal


# Rasgos del fondo para las ramas procedurales (0..1): rectitud (objetos fabricados),
# detalle (textura) y magia (tono ámbar de fantasía, como los fondos de DND: setas y destellos).
# Se recalculan solo si cambia el archivo.
@lru_cache(maxsize=32)
def wallpaper_traits(path, modified):
    image = QImage(str(path))
    if image.isNull():
        return None
    w, h = 160, 100
    image = image.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    colours = [[QColor(image.pixel(x, y)) for x in range(w)] for y in range(h)]
    grey = [[c.lightness() for c in row] for row in colours]
    # Ámbar: tono 15-50°, saturado y no negro (madera, velas, pergamino, paisajes de fantasía).
    amber = sum(15 <= c.hue() <= 50 and c.saturation() > 70 and c.value() > 40 for row in colours for c in row)
    edges, magnitude_sum = {}, 0.0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            gx = (grey[y-1][x+1] + 2 * grey[y][x+1] + grey[y+1][x+1]) - (grey[y-1][x-1] + 2 * grey[y][x-1] + grey[y+1][x-1])
            gy = (grey[y+1][x-1] + 2 * grey[y+1][x] + grey[y+1][x+1]) - (grey[y-1][x-1] + 2 * grey[y-1][x] + grey[y-1][x+1])
            magnitude = math.hypot(gx, gy); magnitude_sum += magnitude
            if magnitude > 140:
                edges[(x, y)] = math.atan2(gy, gx)
    # Borde recto: 5 px antes y después a lo largo del borde siguen con la misma orientación.
    straight = 0
    for (x, y), angle in edges.items():
        along = (-math.sin(angle), math.cos(angle))
        def same(step):
            other = edges.get((round(x + along[0] * step), round(y + along[1] * step)))
            if other is None:
                return False
            d = abs((angle - other + math.pi) % (2 * math.pi) - math.pi)
            return min(d, math.pi - d) < .14
        straight += same(5) and same(-5)
    clamp = lambda v: max(0.0, min(1.0, v))
    inner = (w - 2) * (h - 2)
    return {'straight': clamp((straight / len(edges) if edges else 0) / .22),
            'detail': clamp((magnitude_sum / inner - 12) / 24),
            'magic': clamp((amber / (w * h) - .15) / .25),
            'seed': int(hashlib.sha256(str(path).encode()).hexdigest()[:6], 16)}
