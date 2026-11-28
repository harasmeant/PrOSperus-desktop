# SPDX-License-Identifier: GPL-3.0-only
"""F1 sobre un control: bocadillo con lo que hace (su whatsThis). Fuera de ellos, la ayuda general."""
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QWhatsThis


def explain_under_cursor():
    """Muestra el bocadillo del control bajo el ratón (o de su contenedor). False si no hay ninguno."""
    pos = QCursor.pos()
    widget = QApplication.widgetAt(pos)
    while widget and not widget.whatsThis():
        widget = widget.parentWidget()
    if not widget:
        return False
    QWhatsThis.showText(pos, widget.whatsThis(), widget)
    return True
