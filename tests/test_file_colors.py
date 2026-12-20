import json
import tempfile
import unittest
from pathlib import Path

from prosperus.appearance import FILE_SHAPES
from prosperus.file_colors import DEFAULTS, icon_for, load


class FileColorsTest(unittest.TestCase):
    def test_defaults_and_user_override(self):
        colors, rest, icons = load(DEFAULTS)
        self.assertEqual(colors['.pdf'], '#E5484D')
        self.assertEqual(colors['.fcstd'], '#3E8EF7')
        self.assertNotEqual(colors['.stl'], colors['.blend'])
        with tempfile.TemporaryDirectory() as temp:
            user = Path(temp) / 'colores.json'
            user.write_text(json.dumps({'grupos': [{'color': '#000000', 'extensiones': ['PDF', 'kicad_pcb']}]}))
            colors, rest, icons = load(DEFAULTS, user, Path(temp) / 'no-existe.json')
        self.assertEqual(colors['.pdf'], '#000000')
        self.assertEqual(colors['.kicad_pcb'], '#000000')
        self.assertEqual(rest, '#6B6E78')
        self.assertEqual(icons['.pdf'], 'pdf')  # cambiar solo el color conserva el icono
        self.assertNotIn('.kicad_pcb', icons)

    def test_every_type_has_a_drawn_icon(self):
        colors, _, icons = load(DEFAULTS)
        self.assertEqual(set(colors), set(icons))
        self.assertEqual(icons['.3mf'], 'printer')
        self.assertLessEqual(set(icons.values()) - {'note'}, set(FILE_SHAPES))

    def test_icon_for(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(icon_for(Path(temp)), 'folder')
        self.assertEqual(icon_for(Path('raro.xyz')), 'file')


if __name__ == '__main__':
    unittest.main()
