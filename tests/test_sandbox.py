import tempfile
import unittest
from pathlib import Path

from prosperus import sandbox

FREECAD = 'org.freecad.FreeCAD.desktop'


class PermissionTest(unittest.TestCase):
    permisos = [{'app': FREECAD, 'raiz': '/p'}, {'app': FREECAD, 'raiz': '/p/Altair'},
                {'app': 'otra.desktop', 'raiz': '/p/Altair/Piezas'}, 'basura', {'app': FREECAD}]

    def test_innermost_root_wins(self):
        self.assertEqual(sandbox.permission_for(self.permisos, FREECAD, Path('/p/Altair/Piezas'))['raiz'], '/p/Altair')

    def test_whole_components_only(self):
        self.assertEqual(sandbox.permission_for(self.permisos, FREECAD, Path('/p/Altairx'))['raiz'], '/p')
        self.assertIsNone(sandbox.permission_for(self.permisos, FREECAD, Path('/otro')))

    def test_grant_and_revoke(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'permisos.json'
            sandbox.grant(FREECAD, temp, red=True, path=path)
            sandbox.grant(FREECAD, temp, path=path)  # sustituye, no duplica
            self.assertEqual([p['red'] for p in sandbox.load(path)], [False])
            sandbox.grant(FREECAD, temp, path=path, dispositivos=('/dev/video0',))
            self.assertEqual(sandbox.load(path)[0]['dispositivos'], ['/dev/video0'])
            sandbox.revoke(FREECAD, temp, path=path)
            self.assertEqual(sandbox.load(path), [])


class ExecTest(unittest.TestCase):
    def test_field_codes(self):
        self.assertEqual(sandbox.expand_exec('freecad %F', ['a', 'b']), ['freecad', 'a', 'b'])
        self.assertEqual(sandbox.expand_exec('"/opt/My App/run" %u %i', []), ['/opt/My App/run'])
        self.assertEqual(sandbox.expand_exec('app --rate=100%% %f', ['x']), ['app', '--rate=100%', 'x'])


class BwrapTest(unittest.TestCase):
    env = {'XDG_RUNTIME_DIR': '/run/user/1000', 'WAYLAND_DISPLAY': 'wayland-1', 'DISPLAY': ':0'}

    def argv(self, **perm):
        return sandbox.bwrap_argv({'app': FREECAD, 'raiz': '/home/u/Proyectos/Altair', **perm},
                                  ['freecad'], Path('/home/u/Proyectos/Altair/Piezas'), self.env, root_links=())

    def test_only_root_is_visible(self):
        argv = self.argv()
        self.assertIn('--unshare-all', argv)
        self.assertNotIn('--share-net', argv)
        self.assertEqual(argv[argv.index('--tmpfs', argv.index('/tmp')) + 1], '/home')
        self.assertIn('/home/u/Proyectos/Altair', argv[argv.index('--bind') + 1])
        self.assertEqual(argv[argv.index('HOME') + 1], '/home/u/Proyectos/Altair/.prosperus/org.freecad.FreeCAD')
        self.assertEqual(argv[-2:], ['--', 'freecad'])

    def test_network_x11_and_devices_only_when_granted(self):
        argv = self.argv(red=True, dispositivos=['/dev/ttyACM0', '/etc/shadow', '/dev/../etc'])
        self.assertIn('--share-net', argv)
        self.assertIn('/dev/ttyACM0', argv)
        self.assertNotIn('/etc/shadow', argv)
        self.assertNotIn('/dev/../etc', argv)
        self.assertNotIn('/tmp/.X11-unix', self.argv())
        self.assertIn('/tmp/.X11-unix', self.argv(x11=True))


class FlatpakTest(unittest.TestCase):
    info = ('[Context]\nshared=network;ipc;\nfilesystems=xdg-download;/run/.kcm;xdg-run/speech:ro;host;~/Docs:ro;!xdg-music;\n'
            '[Session Bus Policy]\nfilesystems=home\n')
    override = '[Context]\nfilesystems=~/Docs;~/.local/share/prosperus/entrantes;xdg-config/gtk-3.0:ro;\n'

    def test_granted_filesystems(self):
        self.assertEqual(sandbox.granted_filesystems([self.info, self.override, '']),
                         ['host', '~/Docs', '~/.local/share/prosperus/entrantes', 'xdg-config/gtk-3.0'])

    def test_folder_permission(self):
        perm = {'app': 'app.zen_browser.zen.desktop', 'raiz': '/home/u/Proyectos/Altair'}
        argv = sandbox.flatpak_argv(perm, 'app.zen_browser.zen', ['/home/u/Proyectos/Altair/a.pdf'], ['host'], general=False)
        for flag in ('--nofilesystem=host', '--filesystem=/home/u/Proyectos/Altair', '--unshare=network',
                     '--no-talk-name=org.freedesktop.Flatpak', '--nodevice=all',
                     '--env=HOME=/home/u/Proyectos/Altair/.prosperus/app.zen_browser.zen'):
            self.assertIn(flag, argv)
        self.assertEqual(argv[-2:], ['app.zen_browser.zen', '/home/u/Proyectos/Altair/a.pdf'])

    def test_general_keeps_config_and_network(self):
        perm = {'app': 'z.desktop', 'raiz': '/home/u/Proyectos', 'red': True, 'dispositivos': ['/dev/video0']}
        argv = sandbox.flatpak_argv(perm, 'z', [], [], general=True)
        self.assertNotIn('--unshare=network', argv)
        self.assertIn('--device=all', argv)
        self.assertFalse(any(a.startswith('--env=HOME') for a in argv))



class AutoRootTest(unittest.TestCase):
    home, projects = Path('/h'), Path('/h/Proyectos')
    permisos = [{'app': 'visor.desktop', 'raiz': sandbox.AUTO}]

    def test_auto_root(self):
        f = lambda d: sandbox.auto_root(Path(d), self.projects, self.home, '/h/.config/prosperus/permisos.json')
        self.assertEqual(f('/h/Proyectos/Altair/Piezas'), Path('/h/Proyectos/Altair'))
        self.assertEqual(f('/media/usb'), Path('/media/usb'))
        for d in ('/h/Proyectos', '/h', '/', '/h/.config'):
            self.assertIsNone(f(d))

    def test_auto_permission_only_without_explicit(self):
        p = sandbox.permission_for(self.permisos, 'visor.desktop', '/h/Proyectos/Altair/x', self.projects, self.home)
        self.assertEqual(p['raiz'], '/h/Proyectos/Altair')
        self.assertIsNone(sandbox.permission_for(self.permisos, 'visor.desktop', '/h', self.projects, self.home))

if __name__ == '__main__':
    unittest.main()


class DialogTest(unittest.TestCase):
    def test_lists_and_removes(self):
        from unittest import mock
        from PySide6.QtWidgets import QApplication
        from prosperus import sandbox_settings
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'permisos.json'
            sandbox.grant(FREECAD, temp, red=True, path=path)
            load, revoke = sandbox.load, sandbox.revoke
            with mock.patch.object(sandbox, 'load', lambda p=path: load(p)), \
                    mock.patch.object(sandbox, 'revoke', lambda a, f: revoke(a, f, path=path)):
                dialog = sandbox_settings.PermissionsDialog(None)
                self.assertEqual(dialog.table.topLevelItemCount(), 1)
                self.assertEqual(dialog.table.topLevelItem(0).text(2), 'Sí')
                dialog.table.setCurrentItem(dialog.table.topLevelItem(0)); dialog.remove()
                self.assertEqual(dialog.table.topLevelItemCount(), 0)
