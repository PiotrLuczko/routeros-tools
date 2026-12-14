#!/usr/bin/env python3
"""Report, per MikroTik device, whether RouterOS and the RouterBOARD firmware are up to date.

The two are separate: RouterOS is the installed package, the RouterBOARD firmware is the
bootloader. A RouterOS upgrade only brings a newer firmware along (`upgrade-firmware`);
it is applied by `/system routerboard upgrade` and a second reboot.

RouterOS is compared with the newest long-term release of the device's major version,
as published on upgrade.mikrotik.com. Read-only: nothing on the devices is changed.
"""
import sys
import urllib.request

from credentials import MissingCredentialsError, credentials_for, load_credentials
from mndp_discover import discover_devices
from routeros_api import ApiClient, RouterOsApiError
from routeros_rest import RestClient, RouterOsRestError
from routeros_versions import has_rest_api, installed_version, major_version, version_key

DISCOVERY_SECONDS = 10.0
LATEST_LONG_TERM_URLS = {
    6: "https://upgrade.mikrotik.com/routeros/NEWEST6.long-term",
    7: "https://upgrade.mikrotik.com/routeros/NEWESTa7.long-term",
}
REQUEST_TIMEOUT_SECONDS = 15
UP_TO_DATE = "OK"
OUTDATED = "DO AKTUALIZACJI"
DEVICE_ERRORS = (RouterOsRestError, RouterOsApiError, OSError, KeyError, IndexError)


def main():
    try:
        credentials = load_credentials()
    except MissingCredentialsError as error:
        sys.exit(str(error))
    print(f"Szukam urządzeń przez MNDP ({DISCOVERY_SECONDS:.0f}s)...")
    devices = sorted(discover_devices(DISCOVERY_SECONDS).values(), key=lambda device: ip_sort_key(device[0]))
    latest_versions = {}
    outdated_count = 0
    for ip, fields in devices:
        identity = fields.get("identity", ip)
        installed = installed_version(fields["version"])
        major = major_version(installed)
        if major not in latest_versions:
            latest_versions[major] = fetch_latest_long_term(major)
        try:
            firmware = read_firmware(ip, installed, credentials_for(credentials, ip))
        except DEVICE_ERRORS as error:  # report every device, keep going with the rest
            outdated_count += 1
            print(f"  BŁĄD {ip:15} {identity}: {error}")
            continue
        report = DeviceReport(ip, identity, installed, latest_versions[major], *firmware)
        outdated_count += not report.is_up_to_date()
        print(report.describe())
    sys.exit(1 if outdated_count else 0)


class DeviceReport:
    def __init__(self, ip, identity, installed, latest, current_firmware, upgrade_firmware):
        self.ip = ip
        self.identity = identity
        self.installed = installed
        self.latest = latest
        self.current_firmware = current_firmware
        self.upgrade_firmware = upgrade_firmware

    def is_routeros_up_to_date(self):
        return version_key(self.installed) >= version_key(self.latest)

    def is_firmware_up_to_date(self):
        return version_key(self.current_firmware) >= version_key(self.upgrade_firmware)

    def is_up_to_date(self):
        return self.is_routeros_up_to_date() and self.is_firmware_up_to_date()

    def describe(self):
        routeros_status = UP_TO_DATE if self.is_routeros_up_to_date() else OUTDATED
        firmware_status = UP_TO_DATE if self.is_firmware_up_to_date() else OUTDATED
        return (f"  {self.ip:15} {self.identity:22}"
                f" RouterOS {self.installed:>8} / {self.latest:<8} {routeros_status:16}"
                f" firmware {self.current_firmware:>8} / {self.upgrade_firmware:<8} {firmware_status}")


def fetch_latest_long_term(major):
    with urllib.request.urlopen(LATEST_LONG_TERM_URLS[major], timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return parse_latest_version(response.read().decode())


def parse_latest_version(body):
    """upgrade.mikrotik.com answers `<version> <unix build time>`."""
    return body.split()[0]


def read_firmware(ip, version, credentials):
    """Return (current-firmware, upgrade-firmware) from /system/routerboard."""
    user, password = credentials
    if has_rest_api(version):
        routerboard = RestClient(ip, user, password).get("/system/routerboard")
    else:
        with ApiClient(ip, user, password) as api:
            routerboard = api.talk("/system/routerboard/print")[0]
    return routerboard["current-firmware"], routerboard["upgrade-firmware"]


def ip_sort_key(ip):
    return tuple(int(octet) for octet in ip.split("."))


if __name__ == "__main__":
    main()
