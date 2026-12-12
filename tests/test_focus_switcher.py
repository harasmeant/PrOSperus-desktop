# SPDX-License-Identifier: GPL-3.0-only
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.pop('SWAYSOCK', None)  # los tests no deben tocar la sesión Sway real
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from prosperus.appearance import Palette
from prosperus.focus_trap import cycle_focus
from prosperus.window_switcher import WindowSwitcher

app = QApplication.instance() or QApplication([])


class FocusTrapTests(unittest.TestCase):
    def test_tab_wraps_inside_the_panel_and_skips_the_desktop(self):
        window = QWidget(); layout = QVBoxLayout(window)
        outside = QPushButton('mapa'); layout.addWidget(outside)
        panel = QWidget(); inner = QVBoxLayout(panel); layout.addWidget(panel)
        first, second = QPushButton('Editar'), QPushButton('Guardar')
        inner.addWidget(first); inner.addWidget(second)
        window.show(); window.activateWindow(); app.processEvents()
        second.setFocus(); app.processEvents()
        self.assertTrue(cycle_focus(panel, True))
        self.assertIs(QApplication.focusWidget(), first)
        self.assertTrue(cycle_focus(panel, False))
        self.assertIs(QApplication.focusWidget(), second)
        window.close()


class SwitcherTests(unittest.TestCase):
    def test_alt_tab_starts_on_the_previous_window_and_cycles(self):
        items = [{'name': 'Foot', 'hidden': False}, {'name': 'Nota', 'hidden': True}, {'name': 'Firefox', 'hidden': True}]
        switcher = WindowSwitcher(); chosen = []
        switcher.chosen.connect(chosen.append)
        switcher.step(items, 1, Palette(120))
        self.assertEqual(switcher.index, 1)
        self.assertEqual(switcher.caption.text(), 'Nota')
        self.assertIn('minimizada', switcher.tiles[1].accessibleName())
        switcher.step(items, 1, None); switcher.step(items, 1, None)
        self.assertEqual(switcher.index, 0)
        switcher.step(items, -1, None)
        switcher.pick(switcher.index)
        self.assertEqual(chosen, [items[2]])
        self.assertFalse(switcher.isVisible())


if __name__ == '__main__':
    unittest.main()


class OtherScreenTests(unittest.TestCase):
    def test_alt_tab_on_a_secondary_screen_lists_only_its_apps(self):
        from unittest import mock
        from prosperus import window_manager as wm
        tree = {'nodes': [
            {'type': 'workspace', 'name': 'Casa', 'nodes': [{'type': 'con', 'id': 1, 'app_id': 'firefox', 'name': 'Web'}]},
            {'type': 'workspace', 'name': '2', 'nodes': [{'type': 'con', 'id': 2, 'app_id': 'foot', 'name': 'Consola'}]},
            {'type': 'workspace', 'name': '2 · ocultas', 'nodes': [{'type': 'con', 'id': 3, 'app_id': 'foot', 'name': 'Claude'}]}]}
        manager = wm.WindowManager(); manager.available = True; manager.workspace = 'Casa'
        expected_other = [{'id': 2, 'name': 'Consola', 'hidden': False}, {'id': 3, 'name': 'Claude', 'hidden': True}]
        for focused, expected in (('2', expected_other), ('Casa', None)):
            spaces = [{'name': 'Casa', 'focused': focused == 'Casa'}, {'name': '2', 'focused': focused == '2'}]
            with mock.patch.object(wm, 'request', lambda kind, *a: tree if kind == 4 else spaces):
                self.assertEqual(manager.other_screen_windows(), expected)
        sent = []
        with mock.patch.object(wm, 'request', lambda kind, *a: tree if kind == 4 else sent.append(a[0]) or []), \
                mock.patch.object(manager, 'place'), mock.patch.object(manager, 'refresh'):
            manager.focus(3, True)
        self.assertEqual(sent[0], '[con_id=3] move container to workspace "2"')
