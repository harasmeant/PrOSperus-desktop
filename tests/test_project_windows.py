# SPDX-License-Identifier: GPL-3.0-only
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from prosperus.project_windows import desktop_icons, group_by_project, icon_name
from prosperus.window_session import DESKTOP_ID


def ws(name, *nodes):
    return {'type': 'workspace', 'name': name, 'nodes': [], 'floating_nodes': list(nodes)}


def app(con_id, app_id=None, name='', cls=None):
    return {'type': 'floating_con', 'id': con_id, 'app_id': app_id, 'name': name,
            'window': 1 if cls else None, 'window_properties': {'class': cls} if cls else None}


class ProjectWindowsTests(unittest.TestCase):
    def test_groups_windows_by_project_including_minimized(self):
        tree = {'type': 'root', 'nodes': [{'type': 'output', 'name': 'eDP-1', 'nodes': [
            ws('Altair', app(1, 'org.freecad.FreeCAD', 'Pieza'), app(2, DESKTOP_ID)),
            ws('Altair · ocultas', app(3, 'firefox', 'Web')),
            ws('Clases', app(4, cls='Gimp', name='Imagen')),
            ws('__i3_scratch', app(5, 'x'))]}]}
        groups = group_by_project(tree)
        self.assertEqual(sorted(groups), ['Altair', 'Clases'])
        self.assertEqual([(w['app'], w['hidden']) for w in groups['Altair']],
                         [('org.freecad.FreeCAD', False), ('firefox', True)])
        self.assertEqual(groups['Clases'][0]['app'], 'Gimp')

    def test_icon_from_desktop_files(self):
        with tempfile.TemporaryDirectory() as folder:
            apps = Path(folder)
            (apps / 'org.freecad.FreeCAD.desktop').write_text('[Desktop Entry]\nName=FreeCAD\nIcon=freecad\n')
            (apps / 'gimp.desktop').write_text('[Desktop Entry]\nName=GIMP\nIcon=gimp\nStartupWMClass=Gimp-2.10\n')
            (apps / 'roto.desktop').write_text('esto no es un .desktop')
            icons = desktop_icons([apps, apps / 'no-existe'])
        self.assertEqual(icon_name('org.freecad.FreeCAD', icons), 'freecad')
        self.assertEqual(icon_name('Gimp-2.10', icons), 'gimp')
        self.assertEqual(icon_name('com.example.FreeCAD', icons), 'freecad')  # último segmento
        self.assertEqual(icon_name('desconocida', icons), 'desconocida')
        self.assertEqual(icon_name('', icons), '')


class DemoScriptTests(unittest.TestCase):
    def test_demo_runs_and_shows_drawer_with_icons(self):
        try:
            import PySide6  # noqa: F401
        except ImportError:
            self.skipTest('Sin PySide6')
        script = Path(__file__).resolve().parents[1] / 'scripts/demo-tarjetero.py'
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
        result = subprocess.run([sys.executable, str(script), '--cada', '1.5', '--salir-tras', '2.2'],
                                env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Demo OK', result.stdout)


if __name__ == '__main__':
    unittest.main()
