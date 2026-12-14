#!/usr/bin/env python3
"""Upgrade one RouterOS device from local packages, then its RouterBOARD firmware.

    ./routeros_upgrade.py 192.168.88.5 LTS/v7/7.24.7/routeros-7.24.7-arm.npk
    ./routeros_upgrade.py 192.168.88.10 LTS/v7/7.24.7/routeros-7.24.7-arm64.npk LTS/v7/7.24.7/wifi-qcom-7.24.7-arm64.npk
    ./routeros_upgrade.py 192.168.88.20 LTS/v6/6.49.24/routeros-mipsbe-6.49.24.npk

v7 is driven over REST, v6 over the RouterOS API; the package version picks which.
Upgrades stay within one major version (v6 to v7 is a separate migration).

The packages are uploaded over FTP, enabled only for this machine's address for the
duration of the upload. The first reboot installs them; `/system routerboard upgrade`
and a second reboot bring the bootloader to the matching firmware.

Packages go to the root directory: on boards with a flash/ directory (16 MB flash,
e.g. CRS328) that is RAM, from which RouterOS still installs them on reboot.
Run update_check.py afterwards; back up first with config_backup.py.
"""
import argparse
import dataclasses
import pathlib
import re
import socket
import sys
import time

from credentials import MissingCredentialsError, credentials_for, load_credentials
from device_files import FLASH_DIR, ftp_upload, storage_prefix, temporary_ftp
from routeros_api import RouterOsApiError
from routeros_device import ApiDevice, RestDevice
from routeros_duration import parse_duration
from routeros_rest import RestClient, RouterOsRestError
from routeros_versions import has_rest_api, installed_version, major_version

PACKAGE_SUFFIX = ".npk"
SYSTEM_PACKAGE_NAME = "routeros"
# x86 packages carry no architecture suffix (routeros-7.24.7.npk).
UNSUFFIXED_ARCHITECTURE = "x86"
VERSION_PART = re.compile(r"^\d+(\.\d+)+$")
BOOT_TIMEOUT_SECONDS = 600
# Uptime is reported in whole seconds and read over the network: boot moments this close are one boot.
BOOT_MOMENT_TOLERANCE_SECONDS = 5
POLL_SECONDS = 10
# Any port works: connecting a UDP socket only picks the route, it sends nothing.
ROUTE_PROBE_PORT = 9
UNREACHABLE_ERRORS = (RouterOsRestError, RouterOsApiError, OSError)


class UpgradeError(Exception):
    pass


def main():
    arguments = parse_arguments()
    try:
        packages = [parse_package(pathlib.Path(path)) for path in arguments.packages]
        credentials = credentials_for(load_credentials(), arguments.ip)
    except (MissingCredentialsError, UpgradeError) as error:
        sys.exit(str(error))
    try:
        device = connect(arguments.ip, credentials, target_version(packages))
        uploader = FtpUploader(arguments.ip, credentials, device, local_address_towards(arguments.ip))
        DeviceUpgrade(device, uploader, clock=time, log=log_with_time).run(packages)
    except UpgradeError as error:
        sys.exit(f"{arguments.ip}: {error}")


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("ip", help="adres urządzenia (RouterOS v6 lub v7)")
    parser.add_argument("packages", nargs="+", help="pakiety .npk, w tym routeros-<wersja>-<arch>.npk")
    return parser.parse_args()


def connect(ip, credentials, version):
    """The transport follows the version being installed: a device stays on its major version."""
    if has_rest_api(version):
        return RestDevice(RestClient(ip, *credentials))
    return ApiDevice(ip, *credentials)


@dataclasses.dataclass(frozen=True)
class PackageName:
    name: str
    version: str
    architecture: str


@dataclasses.dataclass(frozen=True)
class Package:
    path: pathlib.Path
    size: int
    name: str
    version: str
    architecture: str

    def is_system_package(self):
        return self.name == SYSTEM_PACKAGE_NAME


def parse_package(path):
    package_name = parse_package_name(path.name)
    return Package(path, path.stat().st_size, package_name.name, package_name.version, package_name.architecture)


def parse_package_name(file_name):
    """Read name, version and architecture from a MikroTik package file name.

    v7 and split v6 packages: `<name>-<version>[-<arch>].npk` (wifi-qcom-7.24.7-arm64.npk);
    combined v6 package: `routeros-<arch>-<version>.npk` (routeros-mipsbe-6.49.23.npk).
    """
    if not file_name.endswith(PACKAGE_SUFFIX):
        raise UpgradeError(f"{file_name}: to nie jest pakiet {PACKAGE_SUFFIX}")
    parts = file_name[:-len(PACKAGE_SUFFIX)].split("-")
    version_index = next((index for index, part in enumerate(parts) if VERSION_PART.match(part)), None)
    if version_index is None or version_index == 0:
        raise UpgradeError(f"{file_name}: brak nazwy lub wersji w nazwie pakietu")
    name_parts, version, suffix = parts[:version_index], parts[version_index], parts[version_index + 1:]
    if suffix:
        return PackageName("-".join(name_parts), version, "-".join(suffix))
    if name_parts[0] == SYSTEM_PACKAGE_NAME and len(name_parts) == 2:
        return PackageName(SYSTEM_PACKAGE_NAME, version, name_parts[1])
    return PackageName("-".join(name_parts), version, UNSUFFIXED_ARCHITECTURE)


class DeviceUpgrade:
    def __init__(self, device, uploader, clock, log):
        self._device = device
        self._uploader = uploader
        self._clock = clock
        self._log = log

    def run(self, packages):
        target = target_version(packages)
        self._check_device_accepts(packages, target)
        self._upload(packages)
        self._log(f"restart, instalacja RouterOS {target}")
        self._reboot()
        self._check_routeros_installed(target)
        self._upgrade_routerboard()
        board = self._device.routerboard()
        self._log(f"GOTOWE: RouterOS {self._installed_version()}, RouterBOARD {board.get('current-firmware', '-')}"
                  f" (aktualny, restart nie jest wymagany)")

    def _check_device_accepts(self, packages, target):
        resource = self._device.resource()
        version = installed_version(resource["version"])
        if major_version(version) != major_version(target):
            raise UpgradeError(f"RouterOS {version} -> {target}: zmiana głównej wersji to osobna migracja")
        architecture = resource["architecture-name"]
        for package in packages:
            if package.architecture != architecture:
                raise UpgradeError(f"{package.path.name} jest dla {package.architecture}, urządzenie to {architecture}")
        required, free = sum(package.size for package in packages), self._free_upload_space(resource)
        if required > free:
            raise UpgradeError(f"za mało miejsca: pakiety {required} B, wolne {free} B")

    def _free_upload_space(self, resource):
        """The root directory is RAM on boards with a flash/ directory, the disk elsewhere."""
        if storage_prefix(self._device.files()) == FLASH_DIR:
            return int(resource["free-memory"])
        return int(resource["free-hdd-space"])

    def _upload(self, packages):
        for package in packages:
            self._log(f"wysyłam {package.path.name} ({package.size} B)")
        self._uploader.upload(packages)
        sizes = {device_file.name: device_file.size for device_file in self._device.files()}
        for package in packages:
            if sizes.get(package.path.name) != package.size:
                raise UpgradeError(f"{package.path.name}: na urządzeniu {sizes.get(package.path.name)} B,"
                                   f" lokalnie {package.size} B")

    def _check_routeros_installed(self, target):
        version = self._installed_version()
        if version != target:
            raise UpgradeError(f"po restarcie nadal RouterOS {version}: pakiet {target} nie został zainstalowany"
                               f" (sprawdź /log na urządzeniu)")
        self._log(f"RouterOS {target} zainstalowany")

    def _upgrade_routerboard(self):
        """Write the firmware that came with the new RouterOS; it only takes over after a reboot."""
        board = self._device.routerboard()
        if is_firmware_current(board):
            self._log(f"RouterBOARD {board.get('current-firmware', '-')} jest aktualny, restart nie jest wymagany")
            return
        self._log(f"RouterBOARD {board['current-firmware']} -> {board['upgrade-firmware']}")
        self._device.upgrade_routerboard()
        self._log("RouterBOARD zapisany, do dokończenia instalacji wymagany restart - restartuję")
        self._reboot()
        board = self._device.routerboard()
        if not is_firmware_current(board):
            raise UpgradeError(f"RouterBOARD nadal {board['current-firmware']}, oczekiwano"
                               f" {board['upgrade-firmware']}: wymagany ponowny restart urządzenia")
        self._log(f"RouterBOARD {board['current-firmware']} zainstalowany")

    def _installed_version(self):
        return installed_version(self._device.resource()["version"])

    def _boot_moment(self):
        """When the device last started, on this machine's monotonic clock."""
        return self._clock.monotonic() - parse_duration(self._device.resource()["uptime"])

    def _reboot(self):
        """Reboot and wait until the device is back; it answers for a moment after the request, so
        "back" means it has booted again, not merely that it responds."""
        booted_before = self._boot_moment()
        try:
            self._device.reboot()
        except UNREACHABLE_ERRORS:
            pass  # the device may drop the connection before it answers the reboot request
        self._wait_until(lambda: self._boot_moment() > booted_before + BOOT_MOMENT_TOLERANCE_SECONDS,
                         "restart urządzenia")

    def _wait_until(self, is_done, description):
        deadline = self._clock.monotonic() + BOOT_TIMEOUT_SECONDS
        while self._clock.monotonic() < deadline:
            try:
                if is_done():
                    self._log(f"osiągnięto: {description}")
                    return
            except UNREACHABLE_ERRORS:
                pass  # still rebooting
            self._clock.sleep(POLL_SECONDS)
        raise UpgradeError(f"brak {description} po {BOOT_TIMEOUT_SECONDS}s")


def target_version(packages):
    """The RouterOS version the packages install; all of them must share it."""
    if not any(package.is_system_package() for package in packages):
        raise UpgradeError(f"brak pakietu {SYSTEM_PACKAGE_NAME}-*{PACKAGE_SUFFIX}")
    versions = {package.version for package in packages}
    if len(versions) != 1:
        raise UpgradeError(f"pakiety mają różne wersje: {', '.join(sorted(versions))}")
    return versions.pop()


def is_firmware_current(board):
    """Devices without a RouterBOARD (CHR, x86) have no firmware to upgrade."""
    return board.get("routerboard") == "false" or board["current-firmware"] == board["upgrade-firmware"]


class FtpUploader:
    def __init__(self, host, credentials, device, local_address):
        self._host = host
        self._credentials = credentials
        self._device = device
        self._local_address = local_address

    def upload(self, packages):
        with self._device.services() as services, temporary_ftp(services, f"{self._local_address}/32"):
            for package in packages:
                ftp_upload(self._host, self._credentials, package.path, package.path.name)


def local_address_towards(host):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((host, ROUTE_PROBE_PORT))
        return probe.getsockname()[0]


def log_with_time(message):
    print(time.strftime("%H:%M:%S"), message, flush=True)


if __name__ == "__main__":
    main()
