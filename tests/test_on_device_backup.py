import datetime
import itertools
import unittest

from device_files import DeviceFile
from on_device_backup import KEEP_ON_DEVICE, save_and_rotate
from tests.fakes import FakeClock

PASSWORD = "secret"
IDENTITY = "MikroTik-PtP-1"
FIRST_RUN = datetime.datetime(2026, 11, 15, 10, 0)


class FakeDeviceFiles:
    """In-memory device storage; save_backup writes the file the way RouterOS does (adds .backup)."""

    def __init__(self, names):
        self._ids = itertools.count(1)
        self.files = {name: DeviceFile(f"*{next(self._ids)}", name, "backup", 100) for name in names}
        self.saved_with = []

    def list(self):
        return list(self.files.values())

    def remove(self, device_file):
        del self.files[device_file.name]

    def save_backup(self, name, password):
        self.saved_with.append(password)
        self.files[name + ".backup"] = DeviceFile(f"*{next(self._ids)}", name + ".backup", "backup", 100)


def run_backups(files, count):
    for run in range(count):
        save_and_rotate(files, IDENTITY, PASSWORD, FIRST_RUN + datetime.timedelta(hours=run), clock=FakeClock())


class SaveAndRotateTest(unittest.TestCase):
    def test_saves_into_flash_directory_on_boards_that_have_one(self):
        files = FakeDeviceFiles(["flash/auto-before-reset.backup"])
        name = save_and_rotate(files, IDENTITY, PASSWORD, FIRST_RUN, clock=FakeClock())
        self.assertEqual(name, "flash/cb-MikroTik-PtP-1-20261115-1000.backup")
        self.assertEqual(files.saved_with, [PASSWORD])

    def test_recognises_an_empty_flash_directory(self):
        files = FakeDeviceFiles(["flash"])
        name = save_and_rotate(files, IDENTITY, PASSWORD, FIRST_RUN, clock=FakeClock())
        self.assertTrue(name.startswith("flash/"))

    def test_saves_into_root_when_there_is_no_flash_directory(self):
        files = FakeDeviceFiles([])
        name = save_and_rotate(files, IDENTITY, PASSWORD, FIRST_RUN, clock=FakeClock())
        self.assertEqual(name, "cb-MikroTik-PtP-1-20261115-1000.backup")

    def test_keeps_only_the_newest_own_backups(self):
        files = FakeDeviceFiles([])
        run_backups(files, KEEP_ON_DEVICE + 2)
        own = sorted(name for name in files.files if name.startswith("cb-"))
        self.assertEqual(own, [f"cb-{IDENTITY}-20261115-{hour}00.backup" for hour in (12, 13, 14)])

    def test_never_touches_manual_backups(self):
        manual = ["MikroTik-PtP-1-20250514-0048.backup", "auto-before-reset.backup"]
        files = FakeDeviceFiles(manual)
        run_backups(files, KEEP_ON_DEVICE + 2)
        for name in manual:
            self.assertIn(name, files.files)


if __name__ == "__main__":
    unittest.main()
