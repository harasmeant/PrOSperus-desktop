# SPDX-License-Identifier: GPL-3.0-only
"""Diagramas de las notas: bloques ```mermaid (flowchart, sequenceDiagram, erDiagram, gantt…).

Los dibuja mermaid.js (vendor/mermaid.min.js, 11.4.1, licencia MIT en vendor/mermaid.LICENSE)
dentro de una página de Qt WebEngine invisible, sin red. El dibujo es asíncrono: la nota se
muestra enseguida con el código y, cuando el diagrama está listo, se vuelve a pintar con la imagen.
"""
import itertools
import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QUrl
from PySide6.QtGui import QColor, QImage, QTextBlockFormat, QTextCursor, QTextDocument, QTextImageFormat

from .code_blocks import code_groups

LANGUAGES = ('mermaid',)
VENDOR = Path(__file__).with_name('vendor')
PENDING = 'Dibujando diagrama…'
MISSING = 'Para ver diagramas Mermaid hace falta el paquete python3-pyside6.qtwebenginecore.'
CACHE_SIZE = 64
_cache = {}  # (fuente, ancho, colores) → QImage o mensaje de error
_renderer = None

PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0"><script src="mermaid.min.js"></script>
<script>
async function draw(id, source, width, config, card) {
  try {
    document.body.style.width = width + 'px';
    mermaid.initialize(config);
    const {svg} = await mermaid.render('m' + id, source);
    const box = new DOMParser().parseFromString(svg, 'image/svg+xml').documentElement.viewBox.baseVal;
    const pad = 12, scale = Math.min(1, (width - 2 * pad) / box.width), ratio = 2;
    const w = Math.round(box.width * scale + 2 * pad), h = Math.round(box.height * scale + 2 * pad);
    const image = new Image();
    image.src = 'data:image/svg+xml;base64,' + btoa(unescape(encodeURIComponent(svg)));
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = w * ratio; canvas.height = h * ratio;
    const ctx = canvas.getContext('2d');
    ctx.scale(ratio, ratio);
    ctx.fillStyle = card; ctx.beginPath(); ctx.roundRect(0, 0, w, h, 14); ctx.fill();
    ctx.drawImage(image, pad, pad, w - 2 * pad, h - 2 * pad);
    console.log('mermaid ' + id + ' ok ' + canvas.toDataURL('image/png').split(',')[1]);
  } catch (error) {
    console.log('mermaid ' + id + ' error ' + String(error && error.message || error).split('\\n')[0]);
  }
}
</script>"""


def mermaid_groups(document):
    """Bloques de código ```mermaid del documento, como code_groups."""
    return [g for g in code_groups(document) if g[2].strip().lower() in LANGUAGES]


def mermaid_config(colors):
    """Configuración de mermaid con los colores de la nota (tema «base», claro u oscuro)."""
    dark = QColor(colors.card).lightness() < 128
    return {'startOnLoad': False, 'securityLevel': 'strict', 'theme': 'base', 'htmlLabels': False,
            'flowchart': {'htmlLabels': False}, 'fontFamily': 'DejaVu Sans',
            'themeVariables': {'darkMode': dark, 'background': colors.card, 'fontFamily': 'DejaVu Sans',
                               'primaryColor': colors.hover, 'primaryTextColor': colors.text,
                               'primaryBorderColor': colors.accent, 'secondaryColor': colors.panel,
                               'tertiaryColor': colors.card, 'lineColor': colors.muted, 'textColor': colors.text,
                               'gridColor': colors.border, 'edgeLabelBackground': colors.card,
                               'attributeBackgroundColorOdd': colors.card,
                               'attributeBackgroundColorEven': colors.panel}}


class _Renderer:
    """Una página web oculta que dibuja los diagramas de uno en uno."""

    def __init__(self):
        from PySide6.QtWebEngineCore import QWebEnginePage

        renderer = self

        class Page(QWebEnginePage):
            def javaScriptConsoleMessage(self, level, message, line, source):
                if message.startswith('mermaid '):
                    _, job, status, payload = message.split(' ', 3)
                    renderer.finished(int(job), status, payload)

        self.page = Page()
        self.ready, self.busy, self.queue, self.jobs, self.waiting = False, None, [], {}, {}
        self.ids = itertools.count(1)
        self.page.loadFinished.connect(self.loaded)
        self.page.setHtml(PAGE, QUrl.fromLocalFile(str(VENDOR) + '/'))

    def request(self, key, colors, owner, redraw):
        self.waiting[owner] = redraw  # se avisa una vez a cada nota cuando se vacía la cola
        if key not in self.jobs.values():
            job = next(self.ids)
            self.jobs[job] = key
            self.queue.append((job, key, colors))
            self.next()

    def loaded(self, ok):
        self.ready = True  # si mermaid.min.js faltase, draw() lo cuenta como error de cada diagrama
        self.next()

    def next(self):
        if not self.ready or self.busy or not self.queue:
            if self.ready and not self.busy and not self.queue:
                waiting, self.waiting = self.waiting, {}
                for redraw in waiting.values():
                    try:
                        redraw()
                    except RuntimeError:  # la nota se cerró mientras tanto
                        pass
            return
        job, key, colors = self.busy = self.queue.pop(0)
        arguments = (job, key[0], key[1], mermaid_config(colors), colors.card)
        self.page.runJavaScript('draw(' + ', '.join(json.dumps(a) for a in arguments) + ')')

    def finished(self, job, status, payload):
        if not self.busy or self.busy[0] != job:
            return
        self.busy = None
        key = self.jobs.pop(job)
        if status == 'ok':
            image = QImage()
            image.loadFromData(QByteArray.fromBase64(payload.encode()), 'PNG')
            image.setDevicePixelRatio(2)
            remember(key, image)
        else:
            remember(key, 'Diagrama Mermaid no válido: ' + payload)
        self.next()


def remember(key, value):
    # shortcut: caché en memoria sin persistencia, se pierde al cerrar; guardarla en disco si cuesta al abrir.
    _cache[key] = value
    while len(_cache) > CACHE_SIZE:
        _cache.pop(next(iter(_cache)))


def _render(key, colors, owner, redraw):
    global _renderer
    if _renderer is None:
        try:
            _renderer = _Renderer()
        except ImportError:
            _renderer = False
    if _renderer is False:
        remember(key, MISSING)
        return
    # shortcut: sin tiempo límite; si mermaid.js se colgase, ese diagrama se queda en «Dibujando…».
    _renderer.request(key, colors, owner, redraw)


def insert_diagrams(document, colors, width, redraw=lambda: None):
    """Sustituye cada bloque ```mermaid por su imagen, si ya está dibujada. Si no, deja el código
    con un aviso delante y pide el dibujo; al terminar llama a redraw() para volver a pintar la nota.
    Si el diagrama no es válido, el código se queda con el motivo delante. Devuelve cuántos se pusieron."""
    shade = tuple(getattr(colors, role) for role in ('card', 'panel', 'hover', 'accent', 'text', 'muted'))
    drawn = 0
    for n, (first, last, _) in reversed(list(enumerate(mermaid_groups(document)))):
        cursor = QTextCursor(document)
        cursor.setPosition(first.position())
        cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        source = cursor.selectedText().replace(' ', '\n')
        key = (source, width, shade)
        if key not in _cache:
            _render(key, colors, document, redraw)
        image = _cache.get(key, PENDING)
        if isinstance(image, str):
            cursor.insertText(f'{image}\n{source}' if image == PENDING else f'⚠ {image}\n{source}')
            continue
        name = f'mermaid:{n}'
        document.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
        cursor.removeSelectedText()
        cursor.setBlockFormat(QTextBlockFormat())  # ya no es un bloque de código
        picture = QTextImageFormat(); picture.setName(name)
        size = image.deviceIndependentSize()
        picture.setWidth(size.width()); picture.setHeight(size.height())
        cursor.insertImage(picture)
        drawn += 1
    return drawn
