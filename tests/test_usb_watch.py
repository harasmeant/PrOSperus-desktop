import tempfile
import unittest
from pathlib import Path

from prosperus.usb_watch import usb_disks


class UsbDisksTest(unittest.TestCase):
    def test_only_whole_usb_disks(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ('usb-A-0:0', 'usb-A-0:0-part1', 'nvme-X'):
                (Path(temp) / name).touch()
            self.assertEqual(usb_disks(Path(temp)), {'usb-A-0:0'})


if __name__ == '__main__':
    unittest.main()
