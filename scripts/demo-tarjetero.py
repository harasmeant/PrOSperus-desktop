#!/usr/bin/env python3
"""Demo del tarjetero: sale al cambiar de escritorio y muestra los programas abiertos.

Abre el escritorio en una ventana normal, sobre una copia de demo-system, con
programas «abiertos» de mentira en cada proyecto. No toca tus proyectos, tus
ajustes ni tus ventanas de Sway.

    python3 scripts/demo-tarjetero.py            # cambia de escritorio solo cada 5 s
    python3 scripts/demo-tarjetero.py --manual   # cambias tú con Ctrl+1, Ctrl+2, Ctrl+3

Qué mirar:
- Al cambiar de proyecto, el tarjetero sale por la izquierda y se recoge solo.
  Si pasas el ratón por encima, se queda; al sacarlo, se va.
- En cada tarjeta, una columna de mini iconos a la derecha: uno por programa.
  Atenuado = todas sus ventanas minimizadas. «+n» = no caben más.
- Pasa el ratón por una tarjeta para ver los nombres de las ventanas.
- Botón de vista (cuadrícula/tarjetero): los iconos salen en las dos.
"""
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'desktop'))

# Sin Sway: la demo no mueve espacios de trabajo ni se confunde con el escritorio real.
os.environ.pop('SWAYSOCK', None)

from PySide6.QtCore import QSettings, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from prosperus.shell import STYLE, Desktop  # noqa: E402


def window(con_id, name, app, hidden=False):
    return {'id': con_id, 'name': name, 'app': app, 'hidden': hidden}


# Programas comunes: los que tengas instalados saldrán con su icono; el resto, con uno genérico.
FAKE = {
    'Bienvenida': [window(1, 'Mozilla Firefox', 'firefox'),
                   window(2, 'Archivos', 'org.gnome.Nautilus')],
    'Cuaderno': [window(3, 'Notas.txt — Editor', 'org.gnome.TextEditor'),
                 window(4, 'Otra pestaña — Firefox', 'firefox', hidden=True),
                 window(5, 'Terminal', 'foot')],
    'Laboratorio': [window(6, 'Pieza.FCStd — FreeCAD', 'org.freecad.FreeCAD'),
                    window(7, 'Imagen — GIMP', 'gimp'),
                    window(8, 'Terminal', 'foot'),
                    window(9, 'Calculadora', 'org.gnome.Calculator', hidden=True),
                    window(10, 'Archivos', 'org.gnome.Nautilus'),
                    window(11, 'Visual Studio Code', 'code'),
                    window(12, 'Monitor del sistema', 'org.gnome.SystemMonitor'),
                    window(13, 'Configuración', 'org.gnome.Settings'),
                    window(14, 'Reproductor', 'vlc')],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--manual', action='store_true', help='no cambiar de escritorio automáticamente')
    parser.add_argument('--cada', type=float, default=5, metavar='SEG', help='segundos entre cambios (5)')
    parser.add_argument('--salir-tras', type=float, metavar='SEG', help=argparse.SUPPRESS)  # pruebas
    args = parser.parse_args()

    temp = tempfile.TemporaryDirectory(prefix='prosperus-demo-')
    root = Path(temp.name) / 'proyectos'
    shutil.copytree(REPO / 'demo-system', root)
    settings = QSettings(str(Path(temp.name) / 'ajustes.ini'), QSettings.Format.IniFormat)

    app = QApplication(sys.argv[:1]); app.setApplicationName('PrOSperus demo tarjetero')
    app.setDesktopFileName('org.prosperus.DemoTarjetero')  # no es org.prosperus.Desktop
    app.setStyleSheet(STYLE)
    desktop = Desktop(root, settings=settings)
    desktop.resize(1280, 800); desktop.show()
    desktop.set_project_windows(FAKE)

    # Empieza en el primer proyecto (como si vinieras de Inicio) para que se vea el primer cambio.
    QTimer.singleShot(800, lambda: desktop.navigate(desktop.project_paths[0]))
    if not args.manual:
        timer = QTimer(desktop, interval=round(args.cada * 1000))
        timer.timeout.connect(lambda: desktop.step_project(1))
        QTimer.singleShot(800, timer.start)
    if args.salir_tras:
        def check():
            if not desktop.drawer.isVisible():
                print('El tarjetero no ha salido al cambiar de escritorio.', file=sys.stderr); app.exit(1); return
            if not any(card.apps for card in desktop.drawer.stack.cards):
                print('Ninguna tarjeta tiene iconos.', file=sys.stderr); app.exit(1); return
            for card in desktop.drawer.stack.cards:
                card.grab()
            print('Demo OK: tarjetero visible con iconos.')
            app.quit()
        QTimer.singleShot(round(args.salir_tras * 1000), check)
    print('Demo en marcha. Cierra la ventana para salir.' +
          ('' if args.manual else f' Cambia de escritorio cada {args.cada:g} s; usa --manual para hacerlo tú.'))
    code = app.exec()
    temp.cleanup()
    sys.exit(code)


if __name__ == '__main__':
    main()
