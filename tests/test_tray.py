# SPDX-License-Identifier: GPL-3.0-only
import unittest

from prosperus.tray import argb_to_bgra, menu_entries, split_address


class TrayTests(unittest.TestCase):
    def test_pixmap_argb_de_red_a_bgra(self):
        self.assertEqual(argb_to_bgra(b'\xff\x10\x20\x30'), b'\x30\x20\x10\xff')

    def test_direccion_por_nombre_o_por_ruta(self):
        self.assertEqual(split_address('org.kde.Foo', ':1.5'), ('org.kde.Foo', '/StatusNotifierItem'))
        self.assertEqual(split_address('/org/ayatana/x', ':1.5'), (':1.5', '/org/ayatana/x'))

    def test_menu_quita_ocultas_y_atajos(self):
        layout = (0, {}, [(1, {'label': '_Abrir Discord'}, []), (2, {'type': 'separator'}, []),
                          (3, {'label': 'Oculta', 'visible': False}, []),
                          (4, {'label': 'Más', 'children-display': 'submenu'}, [(5, {'label': 'Salir', 'enabled': False}, [])])])
        self.assertEqual(menu_entries(layout), [(1, 'Abrir Discord', True, False, []), (2, '', True, True, []),
                                                (4, 'Más', True, False, [(5, 'Salir', False, False, [])])])


if __name__ == '__main__':
    unittest.main()
