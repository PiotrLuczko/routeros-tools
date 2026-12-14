import json
import random
import unittest

from routeros_rest import decode_byte_preserving

PROPERTY_SEED = 20261115
PROPERTY_CASES = 300


def routeros_file_read_body(content):
    """Encode bytes the way RouterOS /file/read does: control bytes as \\u00XX, >= 0x80 raw."""
    escaped = bytearray()
    for byte in content:
        if byte == ord('"'):
            escaped += b'\\"'
        elif byte == ord("\\"):
            escaped += b"\\\\"
        elif byte < 0x20:
            escaped += f"\\u{byte:04x}".encode()
        else:
            escaped.append(byte)
    return b'[{"data":"' + bytes(escaped) + b'"}]'


class BytePreservingDecodingTest(unittest.TestCase):
    def test_real_backup_header_round_trips(self):
        # given the first bytes RouterOS returned for a real .backup file
        raw = b'[{"data":"\x88\xac\xa1\xb1\x97\x85\\u0000\\u0000\\n\\u0000\\u0000\\u0000r5/v"}]'
        data = json.loads(decode_byte_preserving(raw))[0]["data"].encode("latin-1")
        self.assertEqual(data[:4], bytes.fromhex("88aca1b1"))
        self.assertEqual(len(data), 16)

    def test_any_bytes_round_trip(self):
        rng = random.Random(PROPERTY_SEED)
        for _ in range(PROPERTY_CASES):
            content = bytes(rng.randrange(256) for _ in range(rng.randint(0, 64)))
            body = routeros_file_read_body(content)
            with self.subTest(content=content):
                self.assertEqual(json.loads(decode_byte_preserving(body))[0]["data"].encode("latin-1"), content)


if __name__ == "__main__":
    unittest.main()
