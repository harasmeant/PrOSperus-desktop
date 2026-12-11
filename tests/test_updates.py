import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from prosperus import updates

FILES = ['desktop/prosperus/shell.py', 'desktop/prosperus/model.py',
         'image/rootfs/etc/sway/prosperus.conf', 'image/rootfs/etc/sway/otro.conf', 'image/rootfs/etc/hostname', 'image/rootfs/usr/bin/prosperus']


def fake_fetch(branch, installed):
    return {'branches': [updates.PUBLISHED, 'main', 'pruebas'], 'remote': 'b' * 40, 'files': FILES,
            'changed': {'desktop/prosperus/shell.py', 'image/rootfs/etc/sway/prosperus.conf'},
            'commits': ['Mapa: hojas plegadas']}


class UpdatesDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.config = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {'XDG_CONFIG_HOME': self.config.name}); patcher.start()
        self.addCleanup(patcher.stop); self.addCleanup(self.config.cleanup)
        updates.save_config({'origen': 'main', 'excluir': []})  # una rama; la versión publicada, en sus pruebas

    def published(self, has_source=True):
        updates.save_config({'origen': updates.PUBLISHED, 'excluir': []})
        source = Path(self.config.name) / 'prosperus.sources'
        if has_source:
            source.write_text('')
        patcher = mock.patch.object(updates, 'APT_SOURCE', source); patcher.start(); self.addCleanup(patcher.stop)
        return self.open()

    def open(self):
        dialog = updates.UpdatesDialog(fetch=fake_fetch, installed='a' * 40)
        for _ in range(200):  # espera al hilo de consulta
            self.app.processEvents()
            if hasattr(dialog, 'result'):
                return dialog
            time.sleep(0.01)
        self.fail('el diálogo no recibió la consulta')

    def item(self, dialog, path):
        found = [i for i in dialog.tree.findItems('*', Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive)
                 if i.path == path]
        return found[0]

    def test_unchecked_folder_is_one_exclusion_and_is_remembered(self):
        dialog = self.open()
        self.assertEqual(dialog.commits.item(0).text(), 'Mapa: hojas plegadas')
        self.assertTrue(self.item(dialog, 'image/rootfs/usr/bin/prosperus').isHidden())  # solo lo que cambia
        self.item(dialog, 'image/rootfs/etc/sway').setCheckState(0, Qt.CheckState.Unchecked)
        self.item(dialog, 'desktop/prosperus/model.py').setCheckState(0, Qt.CheckState.Unchecked)
        self.assertEqual(sorted(dialog.exclusions()), ['desktop/prosperus/model.py', 'image/rootfs/etc/sway'])
        dialog.config = {'origen': 'main', 'excluir': dialog.exclusions()}; updates.save_config(dialog.config)
        script = dialog.command()[-1]
        self.assertIn('sudo -A prosperus-actualizar --rama main', script)  # contraseña en ventana
        self.assertIn('--excluir image/rootfs/etc/sway', script)
        self.assertIn('flatpak update', script)
        self.assertNotIn('pkill', script)  # cambia Sway: hay que cerrar sesión
        self.assertIn('(cambia)', self.item(dialog, 'desktop/prosperus/shell.py').text(0))

        again = self.open()  # lo desmarcado se recuerda
        self.assertEqual(self.item(again, 'image/rootfs/etc/sway/otro.conf').checkState(0), Qt.CheckState.Unchecked)
        self.assertEqual(self.item(again, 'desktop/prosperus/shell.py').checkState(0), Qt.CheckState.Checked)

    def test_simple_view_hides_technical_options(self):
        dialog = self.open()
        self.assertEqual(dialog.status.text(), 'Hay una versión nueva de PrOSperus.')
        self.assertTrue(dialog.advanced.isHidden())  # rama, archivos y commits, plegados
        dialog.more.setChecked(True)
        self.assertFalse(dialog.advanced.isHidden())
        self.assertIn('aaaaaaa', dialog.version.text())

    def test_desktop_only_changes_restart_the_desktop(self):
        dialog = self.open()
        dialog.result['changed'] = {'desktop/prosperus/shell.py', 'image/rootfs/usr/bin/prosperus'}
        self.assertIn(updates.RESTART_DESKTOP, dialog.command()[-1])
        self.assertNotIn(updates.RESTART_DESKTOP, dialog.command(force=True)[-1])

    def test_undo_reinstalls_the_previous_version(self):
        dialog = self.open()
        self.assertIn('sudo -A prosperus-actualizar --deshacer', dialog.command(undo=True)[-1])

    def test_published_version_updates_with_apt(self):
        dialog = self.published()
        script = dialog.command()[-1]
        self.assertIn('prosperus-uki preparar', script)  # suelta el hold del núcleo antes de apt
        self.assertIn('apt-get install -y prosperus-desktop', script)
        self.assertNotIn('prosperus-actualizar', script)
        self.assertTrue(dialog.tree.isHidden())  # apt instala el paquete entero: nada que desmarcar
        self.assertIn('--reinstall prosperus-desktop', dialog.command(force=True)[-1])
        undo = dialog.command(undo=True)[-1]
        self.assertIn('--allow-downgrades', undo); self.assertNotIn('--deshacer', undo)

    def test_published_version_brings_the_apt_source_first(self):
        script = self.published(has_source=False).command()[-1]
        self.assertLess(script.index('prosperus-actualizar --rama main'), script.index('apt-get install -y prosperus-desktop'))

    def test_notice_once_per_version_and_only_if_newer(self):
        with tempfile.TemporaryDirectory() as state, \
                mock.patch.object(updates, 'state_dir', return_value=Path(state)), \
                mock.patch.object(updates, 'github', return_value={'sha': 'b' * 40}), \
                mock.patch.object(updates.subprocess, 'run', return_value=mock.Mock(stdout='default\n')) as notify:
            notice = updates.UpdateNotice.__new__(updates.UpdateNotice)  # sin hilo ni escritorio
            notice.open = mock.Mock()
            with mock.patch.object(updates.UpdatesDialog, 'read_installed', return_value='b' * 40):
                notice.check(0)
            notify.assert_not_called()  # al día
            with mock.patch.object(updates.UpdatesDialog, 'read_installed', return_value='a' * 40):
                notice.check(0); notice.check(0)
            self.assertEqual(notify.call_count, 1)  # una vez por versión
            notice.open.emit.assert_called_once()  # pulsar el aviso abre el diálogo

    def test_is_excluded_matches_folders_not_prefixes(self):
        self.assertTrue(updates.is_excluded('image/rootfs/etc/sway/a', ['image/rootfs/etc/sway']))
        self.assertFalse(updates.is_excluded('image/rootfs/etc/swayx', ['image/rootfs/etc/sway']))


if __name__ == '__main__':
    unittest.main()
