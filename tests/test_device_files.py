import unittest

from device_files import temporary_ftp

ALLOWED_ADDRESS = "192.168.88.38/32"
DISABLED = {"disabled": "true", "address": ""}


class FakeServices:
    ENABLED = "false"

    def __init__(self):
        self.ftp = {".id": "*2", "name": "ftp", **DISABLED}

    def find(self, name):
        assert name == "ftp"
        return dict(self.ftp)

    def set(self, service_id, attributes):
        assert service_id == self.ftp[".id"]
        self.ftp.update(attributes)


class TemporaryFtpTest(unittest.TestCase):
    def test_enables_ftp_only_for_the_given_address(self):
        services = FakeServices()
        with temporary_ftp(services, ALLOWED_ADDRESS):
            self.assertEqual(services.ftp["disabled"], FakeServices.ENABLED)
            self.assertEqual(services.ftp["address"], ALLOWED_ADDRESS)

    def test_restores_previous_state_even_when_the_transfer_fails(self):
        services = FakeServices()
        with self.assertRaises(OSError), temporary_ftp(services, ALLOWED_ADDRESS):
            raise OSError("transfer interrupted")
        self.assertEqual({key: services.ftp[key] for key in DISABLED}, DISABLED)


if __name__ == "__main__":
    unittest.main()
