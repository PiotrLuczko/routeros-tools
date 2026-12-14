import unittest

from routeros_versions import has_rest_api, installed_version, version_key


class RouterOsVersionsTest(unittest.TestCase):
    def test_takes_version_from_mndp_announcement(self):
        self.assertEqual(installed_version("7.24.6 (long-term) 2026-10-30 08:24:29"), "7.24.6")

    def test_versions_compare_numerically_not_as_text(self):
        self.assertGreater(version_key("7.24.10"), version_key("7.24.9"))

    def test_only_v7_and_newer_have_rest_api(self):
        self.assertTrue(has_rest_api("7.24.7"))
        self.assertFalse(has_rest_api("6.49.23"))


if __name__ == "__main__":
    unittest.main()
