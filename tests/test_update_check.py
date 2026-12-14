import unittest

from update_check import DeviceReport, parse_latest_version

LATEST_LONG_TERM = "7.24.7"
CURRENT_FIRMWARE = "7.24.7"


def report(installed=LATEST_LONG_TERM, current_firmware=CURRENT_FIRMWARE, upgrade_firmware=CURRENT_FIRMWARE):
    return DeviceReport("192.168.88.1", "MikroTik-Router", installed, LATEST_LONG_TERM,
                        current_firmware, upgrade_firmware)


class VersionParsingTest(unittest.TestCase):
    def test_takes_version_from_upgrade_server_reply(self):
        self.assertEqual(parse_latest_version("7.24.7 1795077769\n"), "7.24.7")


class DeviceReportTest(unittest.TestCase):
    def test_older_routeros_is_outdated(self):
        self.assertFalse(report(installed="7.24.6").is_routeros_up_to_date())

    def test_firmware_is_checked_independently_of_routeros(self):
        # given RouterOS already on the latest long-term but the bootloader not upgraded
        stale_firmware = report(current_firmware="7.24.6", upgrade_firmware="7.24.7")
        # then the device as a whole still needs attention
        self.assertTrue(stale_firmware.is_routeros_up_to_date())
        self.assertFalse(stale_firmware.is_firmware_up_to_date())
        self.assertFalse(stale_firmware.is_up_to_date())

    def test_device_with_both_current_is_up_to_date(self):
        self.assertTrue(report().is_up_to_date())


if __name__ == "__main__":
    unittest.main()
