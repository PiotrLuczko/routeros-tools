import random
import string
import unittest

from export_masking import MASK, SENSITIVE_KEYS, mask_export

PROPERTY_SEED = 51
PROPERTY_CASES = 500
SECRET_ALPHABET = string.ascii_letters + string.digits + "-_.!@#"


def wrap_at(line, position):
    """Break a line the way RouterOS does: trailing backslash, indented continuation."""
    return line[:position] + "\\\n    " + line[position:]


class MaskExportTest(unittest.TestCase):
    def test_masks_value_wrapped_right_after_the_key(self):
        export = 'set [ find ] nv2-preshared-key=\\\n    ship-grain-regular nv2-security=enabled\n'
        masked = mask_export(export)
        self.assertNotIn("ship-grain-regular", masked)
        self.assertIn(f"nv2-preshared-key={MASK} nv2-security=enabled", masked)

    def test_masks_quoted_value_with_spaces(self):
        masked = mask_export('add name=x password="two words" comment=ok\n')
        self.assertEqual(masked, f'add name=x password={MASK} comment=ok\n')

    def test_keeps_lookalike_keys_that_are_not_secrets(self):
        export = "set keyboard-layout=us key-size=2048\n"
        self.assertEqual(mask_export(export), export)


class MaskExportPropertyTest(unittest.TestCase):
    def test_no_secret_survives_any_wrap_position(self):
        # given random secrets under every sensitive key, wrapped at a random place
        rng = random.Random(PROPERTY_SEED)
        for _ in range(PROPERTY_CASES):
            key = rng.choice(SENSITIVE_KEYS)
            secret = "".join(rng.choice(SECRET_ALPHABET) for _ in range(rng.randint(8, 40)))
            line = f"set [ find default-name=wlan1 ] mode=bridge {key}={secret} ssid=Test\n"
            wrapped = wrap_at(line, rng.randint(1, len(line) - 2))
            # when
            masked = mask_export(wrapped)
            # then
            with self.subTest(line=wrapped):
                self.assertNotIn(secret, masked)


if __name__ == "__main__":
    unittest.main()
