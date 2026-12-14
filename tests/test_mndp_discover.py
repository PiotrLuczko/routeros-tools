import struct
import unittest

from mndp_discover import TLV_NAMES, is_device_announcement, parse_mndp

TLV_TYPES = {name: tlv_type for tlv_type, name in TLV_NAMES.items()}
MNDP_HEADER = b"\x00\x00\x00\x00"


def mndp_packet(**text_fields):
    """Build an MNDP packet with the given text TLVs (mac given as raw bytes)."""
    body = b""
    for name, value in text_fields.items():
        encoded = value if isinstance(value, bytes) else value.encode()
        body += struct.pack(">HH", TLV_TYPES[name], len(encoded)) + encoded
    return MNDP_HEADER + body


ROUTER_MAC = bytes.fromhex("020000c0ffee")


class MndpAnnouncementTest(unittest.TestCase):
    def test_routeros_announcement_is_a_device(self):
        fields = parse_mndp(mndp_packet(mac=ROUTER_MAC, identity="MikroTik-Router", version="7.24.6"))
        self.assertTrue(is_device_announcement(fields))
        self.assertEqual(fields["mac"], "02:00:00:C0:FF:EE")

    def test_packet_without_version_is_not_a_device(self):
        # given a packet like a Winbox client sends: a MAC but no RouterOS identity/version
        fields = parse_mndp(mndp_packet(mac=ROUTER_MAC))
        self.assertFalse(is_device_announcement(fields))


if __name__ == "__main__":
    unittest.main()
