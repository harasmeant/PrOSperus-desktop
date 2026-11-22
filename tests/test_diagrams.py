# SPDX-License-Identifier: GPL-3.0-only
import os as _os; _os.environ.pop('SWAYSOCK', None)  # los tests no deben tocar la sesión Sway real
"""Diagramas ```mermaid de las notas: detección, imagen ya dibujada y aviso si no se puede dibujar."""
import unittest
from unittest import mock

from PySide6.QtGui import QImage, QTextDocument
from PySide6.QtWidgets import QApplication

from prosperus import diagrams, tones
from prosperus.appearance import Palette
from prosperus.code_blocks import separate_fences

NOTE = 'Hola\n\n```mermaid\nflowchart LR\n  A --> B\n```\n\n```python\nprint(1)\n```\n\n```mermaid\ngantt\n  title Plan\n```\n'


def document():
    doc = QTextDocument()
    doc.setMarkdown(separate_fences(NOTE))
    return doc


class DiagramTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        diagrams._cache.clear()

    def test_finds_only_mermaid_blocks(self):
        self.assertEqual([g[2] for g in diagrams.mermaid_groups(document())], ['mermaid', 'mermaid'])

    def test_without_webengine_code_stays_with_spanish_notice(self):
        with mock.patch.object(diagrams, '_renderer', False):
            doc = document()
            self.assertEqual(diagrams.insert_diagrams(doc, Palette(120), 400), 0)
        text = doc.toPlainText()
        self.assertEqual(text.count('⚠ ' + diagrams.MISSING), 2)
        self.assertIn('A --> B', text)

    def test_drawn_image_replaces_block(self):
        doc, colors = document(), Palette(120)
        image = QImage(200, 100, QImage.Format.Format_ARGB32); image.setDevicePixelRatio(2)
        shade = tuple(getattr(colors, r) for r in ('card', 'panel', 'hover', 'accent', 'text', 'muted'))
        diagrams.remember(('flowchart LR\n  A --> B', 400, shade), image)
        diagrams.remember(('gantt\n  title Plan', 400, shade), 'Diagrama Mermaid no válido: Parse error')
        self.assertEqual(diagrams.insert_diagrams(doc, colors, 400), 1)
        text = doc.toPlainText()
        self.assertNotIn('A --> B', text)
        self.assertIn('⚠ Diagrama Mermaid no válido: Parse error\ngantt', text)

    def test_theme_follows_note_colors(self):
        self.assertTrue(diagrams.mermaid_config(Palette(120))['themeVariables']['darkMode'])
        light = diagrams.mermaid_config(tones.light(30, 80, '#3d7a5a'))['themeVariables']
        self.assertFalse(light['darkMode'])
        self.assertEqual(light['background'], tones.light(30, 80, '#3d7a5a').card)


if __name__ == '__main__':
    unittest.main()
