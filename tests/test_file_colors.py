import json
import tempfile
import unittest
from pathlib import Path

from prosperus.file_colors import DEFAULTS, load


class FileColorsTest(unittest.TestCase):
    def test_defaults_and_user_override(self):
        colors, rest = load(DEFAULTS)
        self.assertEqual(colors['.pdf'], '#E5484D')
        self.assertEqual(colors['.fcstd'], '#3E8EF7')
        self.assertNotEqual(colors['.stl'], colors['.blend'])
        with tempfile.TemporaryDirectory() as temp:
            user = Path(temp) / 'colores.json'
            user.write_text(json.dumps({'grupos': [{'color': '#000000', 'extensiones': ['PDF', 'kicad_pcb']}]}))
            colors, rest = load(DEFAULTS, user, Path(temp) / 'no-existe.json')
        self.assertEqual(colors['.pdf'], '#000000')
        self.assertEqual(colors['.kicad_pcb'], '#000000')
        self.assertEqual(rest, '#6B6E78')


if __name__ == '__main__':
    unittest.main()
