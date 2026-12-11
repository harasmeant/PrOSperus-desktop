# SPDX-License-Identifier: GPL-3.0-only
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.pop('SWAYSOCK', None)  # los tests no deben tocar la sesión Sway real
import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from prosperus.accessibility import Accessibility
from prosperus.appearance import Palette
from prosperus.personalization import Look, PersonalizationDialog, clock_format, scale_radii
from prosperus.shell import Desktop


class PureTests(unittest.TestCase):
    def test_clock_formats(self):
        day = 'jue 5 nov'
        self.assertEqual(clock_format(datetime.datetime(2026, 11, 5, 9, 7, 3), day_text=day), '09:07  ·  jue 5 nov')
        self.assertEqual(clock_format(datetime.datetime(2026, 11, 5, 15, 52, 9), False, True, False), '3:52:09 p. m.')
        self.assertEqual(clock_format(datetime.datetime(2026, 11, 5, 0, 5), False, date=False), '12:05 a. m.')
        self.assertEqual(clock_format(datetime.datetime(2026, 11, 5, 12, 0), False, date=False), '12:00 p. m.')

    def test_radii_scale_and_round(self):
        self.assertEqual(scale_radii('a { border-radius: 9px; } b { border-radius: 12px; }', .5),
                         'a { border-radius: 4px; } b { border-radius: 6px; }')
        self.assertEqual(scale_radii('border-radius: 12px;', 0), 'border-radius: 0px;')


class LookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.root / 'config')}); env.start(); self.addCleanup(env.stop)
        self.settings = QSettings(str(self.root / 'preferences.ini'), QSettings.Format.IniFormat)

    def test_persists_and_rejects_bad_values(self):
        look = Look('#ff8800', .5, 60, 32, True, False, False, False, True, False)
        self.assertTrue(Accessibility(look=look).save(self.settings))
        reopened = QSettings(self.settings.fileName(), QSettings.Format.IniFormat)
        self.assertEqual(Accessibility.load(reopened).look, look)
        for key, value in (('accent', 'nada'), ('corners', '7'), ('dock_icons', 'x'), ('dock_opacity', '0')):
            reopened.setValue('look/' + key, value)
        self.assertEqual(Look.load(reopened), Look(dock_opacity=30, dock_autohide=True, show_tray=False,
                                                   show_clock=False, clock_24h=False, clock_seconds=True, clock_date=False))

    def test_accent_wins_but_high_contrast_wins_over_it(self):
        self.assertEqual(Accessibility(look=Look('#ff8800')).palette(Palette()).accent, '#ff8800')
        self.assertEqual(Accessibility(high_contrast=True, look=Look('#ff8800')).palette(Palette()).accent, '#ffff00')

    def test_dialog_applies_to_desktop(self):
        (self.root / 'Proyecto').mkdir()
        window = Desktop(self.root, settings=self.settings); window.show(); self.app.processEvents()
        self.addCleanup(lambda: (window.close(), window.deleteLater(), self.app.processEvents()))
        dialog = PersonalizationDialog(window)
        dialog.set_accent('#123456'); dialog.corners.setCurrentIndex(0); dialog.opacity.setValue(50)
        dialog.checks['show_clock'].setChecked(False); dialog.checks['dock_autohide'].setChecked(True)
        dialog.apply()
        self.assertEqual(window.colors.accent, '#123456')
        self.assertNotIn('border-radius: 12px', window.styleSheet())
        self.assertIn('QFrame#dock { background: rgba(', window.styleSheet())
        self.assertTrue(window.clock.isHidden())
        self.assertTrue(window.dock_peek.isActive())
        self.assertEqual(Accessibility.load(self.settings).look.accent, '#123456')


if __name__ == '__main__':
    unittest.main()
