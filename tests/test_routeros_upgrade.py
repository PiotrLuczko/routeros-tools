import pathlib
import random
import tempfile
import unittest

from device_files import DeviceFile
from routeros_rest import RouterOsRestError
from routeros_upgrade import (BOOT_TIMEOUT_SECONDS, DeviceUpgrade, PackageName, UpgradeError,
                              parse_package, parse_package_name)
from tests.fakes import FakeClock

OLD_VERSION = "7.24.6"
NEW_VERSION = "7.24.7"
OLD_V6_VERSION = "6.49.23"
NEW_V6_VERSION = "6.49.24"
ARCHITECTURE = "arm"
PACKAGE_SIZE = 1000
PLENTY_OF_SPACE = 100 * PACKAGE_SIZE
TOO_LITTLE_SPACE = PACKAGE_SIZE // 2
POLLS_WHILE_REBOOTING = 3
PROPERTY_SEED = 20261123
PROPERTY_CASES = 300
SECONDS_UP_BEFORE_UPGRADE = 3 * 86400


class FakeRouterOs:
    """A RouterOS device: a reboot installs uploaded packages and any pending firmware.

    For a few requests after each reboot it is unreachable, as a booting device is.
    """

    def __init__(self, free_memory=PLENTY_OF_SPACE, free_hdd_space=PLENTY_OF_SPACE, has_flash_dir=False,
                 boots_new_version=True, applies_firmware=True, version=OLD_VERSION, clock=None):
        self.version = version
        self.current_firmware = version
        self.upgrade_firmware = version
        self.free_memory = free_memory
        self.free_hdd_space = free_hdd_space
        self.stored_files = {"flash": 0} if has_flash_dir else {}
        self.boots_new_version = boots_new_version
        self.applies_firmware = applies_firmware
        self.clock = clock or FakeClock()
        self._booted_at = self.clock.monotonic() - SECONDS_UP_BEFORE_UPGRADE
        self.staged_version = None
        self.is_firmware_upgrade_pending = False
        self.reboots = 0
        self._unreachable_polls = 0

    def resource(self):
        self._fail_while_rebooting()
        uptime = f"{int(self.clock.monotonic() - self._booted_at)}s"
        return {"version": f"{self.version} (long-term)", "architecture-name": ARCHITECTURE, "uptime": uptime,
                "free-memory": str(self.free_memory), "free-hdd-space": str(self.free_hdd_space)}

    def routerboard(self):
        self._fail_while_rebooting()
        return {"routerboard": "true", "current-firmware": self.current_firmware,
                "upgrade-firmware": self.upgrade_firmware}

    def files(self):
        self._fail_while_rebooting()
        return [DeviceFile(f"*{index}", name, "", size) for index, (name, size) in enumerate(self.stored_files.items())]

    def upgrade_routerboard(self):
        self.is_firmware_upgrade_pending = True

    def reboot(self):
        self.reboots += 1
        self._booted_at = self.clock.monotonic()
        self._unreachable_polls = POLLS_WHILE_REBOOTING
        if self.is_firmware_upgrade_pending and self.applies_firmware:
            self.current_firmware = self.upgrade_firmware
            self.is_firmware_upgrade_pending = False
        if self.staged_version and self.boots_new_version:
            self.version = self.upgrade_firmware = self.staged_version
        self.staged_version = None
        self.stored_files = {name: size for name, size in self.stored_files.items() if not name.endswith(".npk")}

    def _fail_while_rebooting(self):
        if self._unreachable_polls:
            self._unreachable_polls -= 1
            raise RouterOsRestError("connection refused")


class FakeUploader:
    def __init__(self, device, bytes_lost=0):
        self._device = device
        self._bytes_lost = bytes_lost
        self.uploaded = []

    def upload(self, packages):
        for package in packages:
            self.uploaded.append(package.path.name)
            self._device.stored_files[package.path.name] = package.size - self._bytes_lost
            if package.is_system_package():
                self._device.staged_version = package.version


class PackageFiles:
    """Real .npk-named files of a known size in a temporary directory."""

    def __init__(self):
        self._directory = tempfile.TemporaryDirectory()

    def make(self, file_name, size=PACKAGE_SIZE):
        path = pathlib.Path(self._directory.name) / file_name
        path.write_bytes(b"\0" * size)
        return parse_package(path)

    def cleanup(self):
        self._directory.cleanup()


def run_upgrade(device, packages, uploader=None):
    uploader = uploader or FakeUploader(device)
    DeviceUpgrade(device, uploader, clock=device.clock, log=lambda message: None).run(packages)
    return uploader


class ParsePackageNameTest(unittest.TestCase):
    def test_reads_file_names_mikrotik_publishes(self):
        examples = {
            "routeros-7.24.7-arm.npk": PackageName("routeros", "7.24.7", "arm"),
            "wifi-qcom-7.24.7-arm64.npk": PackageName("wifi-qcom", "7.24.7", "arm64"),
            "routeros-mipsbe-6.49.23.npk": PackageName("routeros", "6.49.23", "mipsbe"),
            "wireless-6.49.23-mipsbe.npk": PackageName("wireless", "6.49.23", "mipsbe"),
            "routeros-7.24.7.npk": PackageName("routeros", "7.24.7", "x86"),
        }
        for file_name, expected in examples.items():
            with self.subTest(file_name=file_name):
                self.assertEqual(parse_package_name(file_name), expected)

    def test_rejects_files_that_are_not_packages(self):
        for file_name in ["routeros-7.24.7-arm.zip", "routeros-arm.npk", "7.24.7-arm.npk", ""]:
            with self.subTest(file_name=file_name), self.assertRaises(UpgradeError):
                parse_package_name(file_name)

    def test_round_trips_any_v7_style_name(self):
        # given a reproducible random stream of <name>-<version>-<arch>.npk names
        rng = random.Random(PROPERTY_SEED)
        for _ in range(PROPERTY_CASES):
            expected = PackageName(
                "-".join(rng.choice(["routeros", "wifi", "qcom", "container", "zerotier"])
                         for _ in range(rng.randint(1, 2))),
                ".".join(str(rng.randint(0, 99)) for _ in range(rng.randint(2, 3))),
                rng.choice(["arm", "arm64", "mipsbe", "mmips", "smips", "tile", "ppc"]))
            file_name = f"{expected.name}-{expected.version}-{expected.architecture}.npk"
            # then parsing recovers every part
            with self.subTest(file_name=file_name):
                self.assertEqual(parse_package_name(file_name), expected)


class DeviceUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.package_files = PackageFiles()
        self.addCleanup(self.package_files.cleanup)
        self.routeros = self.package_files.make(f"routeros-{NEW_VERSION}-{ARCHITECTURE}.npk")

    def test_installs_routeros_then_upgrades_firmware(self):
        device = FakeRouterOs()
        run_upgrade(device, [self.routeros])
        self.assertEqual(device.version, NEW_VERSION)
        self.assertEqual(device.current_firmware, NEW_VERSION)
        self.assertEqual(device.reboots, 2)

    def test_upgrades_a_v6_device_the_same_way(self):
        device = FakeRouterOs(version=OLD_V6_VERSION)
        run_upgrade(device, [self.package_files.make(f"routeros-{ARCHITECTURE}-{NEW_V6_VERSION}.npk")])
        self.assertEqual(device.version, NEW_V6_VERSION)
        self.assertEqual(device.current_firmware, NEW_V6_VERSION)

    def test_refuses_a_major_version_change_before_uploading(self):
        device = FakeRouterOs(version=OLD_V6_VERSION)
        uploader = FakeUploader(device)
        with self.assertRaises(UpgradeError):
            run_upgrade(device, [self.routeros], uploader)
        self.assertEqual(uploader.uploaded, [])

    def test_skips_firmware_reboot_when_firmware_already_matches(self):
        # given a RouterOS reinstall of the version already running
        device = FakeRouterOs()
        reinstall = self.package_files.make(f"routeros-{OLD_VERSION}-{ARCHITECTURE}.npk")
        run_upgrade(device, [reinstall])
        self.assertEqual(device.reboots, 1)

    def test_refuses_package_for_another_architecture_before_uploading(self):
        device = FakeRouterOs()
        uploader = FakeUploader(device)
        wrong = self.package_files.make(f"routeros-{NEW_VERSION}-arm64.npk")
        with self.assertRaises(UpgradeError):
            run_upgrade(device, [wrong], uploader)
        self.assertEqual(uploader.uploaded, [])

    def test_refuses_packages_of_different_versions(self):
        driver = self.package_files.make(f"wifi-qcom-{OLD_VERSION}-{ARCHITECTURE}.npk")
        with self.assertRaises(UpgradeError):
            run_upgrade(FakeRouterOs(), [self.routeros, driver])

    def test_refuses_extra_packages_without_routeros(self):
        driver = self.package_files.make(f"wifi-qcom-{NEW_VERSION}-{ARCHITECTURE}.npk")
        with self.assertRaises(UpgradeError):
            run_upgrade(FakeRouterOs(), [driver])

    def test_refuses_when_disk_is_too_small(self):
        device = FakeRouterOs(free_hdd_space=TOO_LITTLE_SPACE)
        with self.assertRaises(UpgradeError):
            run_upgrade(device, [self.routeros])
        self.assertEqual(device.reboots, 0)

    def test_uploads_into_ram_on_boards_with_a_flash_directory(self):
        # given a 16 MB board: its flash is nearly full, but the root directory is RAM
        device = FakeRouterOs(free_hdd_space=TOO_LITTLE_SPACE, has_flash_dir=True)
        run_upgrade(device, [self.routeros])
        self.assertEqual(device.version, NEW_VERSION)

    def test_does_not_reboot_after_an_incomplete_upload(self):
        device = FakeRouterOs()
        with self.assertRaises(UpgradeError):
            run_upgrade(device, [self.routeros], FakeUploader(device, bytes_lost=1))
        self.assertEqual(device.reboots, 0)

    def test_fails_when_the_device_comes_back_on_the_old_version(self):
        device = FakeRouterOs(boots_new_version=False)
        with self.assertRaisesRegex(UpgradeError, "nie został zainstalowany"):
            run_upgrade(device, [self.routeros])
        self.assertEqual(device.reboots, 1)

    def test_reports_a_routerboard_that_still_needs_a_reboot(self):
        device = FakeRouterOs(applies_firmware=False)
        with self.assertRaisesRegex(UpgradeError, "wymagany ponowny restart"):
            run_upgrade(device, [self.routeros])
        self.assertEqual(device.reboots, 2)

    def test_fails_when_the_device_does_not_come_back_after_a_reboot(self):
        device = FakeRouterOs()
        device.reboot = lambda: None  # the request is accepted but the device never restarts
        with self.assertRaises(UpgradeError):
            run_upgrade(device, [self.routeros])
        self.assertGreaterEqual(device.clock.now, BOOT_TIMEOUT_SECONDS)


if __name__ == "__main__":
    unittest.main()
