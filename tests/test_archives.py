# SPDX-License-Identifier: GPL-3.0-only
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from prosperus import archives


class ExtractTest(unittest.TestCase):
    def test_zip_goes_inside_its_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            with zipfile.ZipFile(temp / 'Piezas.zip', 'w') as z:
                z.writestr('a.txt', 'hola'); z.writestr('sub/b.txt', 'b'); z.writestr('../fuera.txt', 'no')
            folder = archives.extract(temp / 'Piezas.zip')
            self.assertEqual(folder, temp / 'Piezas')
            self.assertEqual((folder / 'a.txt').read_text(), 'hola')
            self.assertTrue((folder / 'sub/b.txt').exists() and (folder / 'Piezas.zip').exists())
            self.assertFalse((temp / 'fuera.txt').exists() or (temp / 'Piezas.zip').exists())
            self.assertEqual(sorted(p.name for p in temp.iterdir()), ['Piezas'])  # sin temporales

    def test_same_name_folder_not_repeated_and_existing_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp); (temp / 'Foto').mkdir()
            source = temp / 'src' / 'Foto'; source.mkdir(parents=True); (source / 'x.png').write_text('x')
            with tarfile.open(temp / 'Foto.tar.gz', 'w:gz') as t:
                t.add(source, 'Foto')
            folder = archives.extract(temp / 'Foto.tar.gz')
            self.assertEqual(folder, temp / 'Foto (2)')
            self.assertTrue((folder / 'x.png').exists() and (folder / 'Foto.tar.gz').exists())

    def test_broken_archive_left_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp); (temp / 'roto.zip').write_text('no es zip')
            with self.assertRaises(Exception):
                archives.extract(temp / 'roto.zip')
            self.assertEqual([p.name for p in temp.iterdir()], ['roto.zip'])

    def test_bomb_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            with zipfile.ZipFile(temp / 'bomba.zip', 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('ceros.bin', bytes(200_000_000))  # 200 MB de ceros → ~200 KB
            self.assertIn('bomba', archives.inspect(temp / 'bomba.zip')['warning'])
            with self.assertRaisesRegex(ValueError, 'bomba'):  # sin confirmar no se escribe nada
                archives.extract(temp / 'bomba.zip')
            self.assertEqual([p.name for p in temp.iterdir()], ['bomba.zip'])

    def test_no_room(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            with zipfile.ZipFile(temp / 'a.zip', 'w') as z:
                z.writestr('a.txt', 'hola')
            with self.assertRaisesRegex(ValueError, 'no cabe'):
                archives.check(temp / 'a.zip', '.zip', free=archives.MARGIN)
            self.assertIsNone(archives.check(temp / 'a.zip', '.zip', free=archives.MARGIN + 10))
            self.assertIsNone(archives.inspect(temp / 'a.zip')['warning'])  # normal: no pregunta

    def test_only_known_formats(self):
        self.assertEqual(archives.archive_ext('a.TAR.GZ'), '.tar.gz')
        self.assertIsNone(archives.archive_ext('a.7z'))


if __name__ == '__main__':
    unittest.main()
