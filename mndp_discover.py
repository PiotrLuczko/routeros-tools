#!/usr/bin/env python3
"""MikroTik discovery via MNDP (UDP 5678), the same mechanism Winbox uses."""
import socket
import struct
import sys
import time

MNDP_PORT = 5678
DEFAULT_LISTEN_SECONDS = 30.0
REQUEST_INTERVAL_SECONDS = 5.0
DISCOVERY_REQUEST = b"\x00\x00\x00\x00"
MAX_PACKET_BYTES = 2048
REQUIRED_ANNOUNCEMENT_FIELDS = {"mac", "identity", "version"}

TLV_NAMES = {
    1: "mac", 5: "identity", 7: "version", 8: "platform", 10: "uptime",
    11: "software_id", 12: "board", 14: "unpack", 15: "ipv6",
    16: "interface", 17: "ipv4",
}


def main():
    listen_seconds = float(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_LISTEN_SECONDS
    print(f"Nasłuch MNDP na UDP/{MNDP_PORT} przez {listen_seconds:.0f}s...")
    devices = discover_devices(listen_seconds, on_new_device=print_device)
    print(f"\nZnaleziono urządzeń: {len(devices)}")


def discover_devices(listen_seconds, on_new_device=lambda source_ip, fields: None):
    """Return {mac: (source_ip, fields)} for every MikroTik that answered."""
    sock = open_socket()
    devices = {}
    deadline = time.monotonic() + listen_seconds
    next_request = 0.0
    while time.monotonic() < deadline:
        if time.monotonic() >= next_request:
            sock.sendto(DISCOVERY_REQUEST, ("255.255.255.255", MNDP_PORT))
            next_request = time.monotonic() + REQUEST_INTERVAL_SECONDS
        try:
            packet, (source_ip, _) = sock.recvfrom(MAX_PACKET_BYTES)
        except socket.timeout:
            continue
        if len(packet) <= len(DISCOVERY_REQUEST):
            continue
        fields = parse_mndp(packet)
        if not is_device_announcement(fields):
            continue
        key = fields.get("mac", source_ip)
        if key not in devices:
            on_new_device(source_ip, fields)
        devices[key] = (source_ip, fields)
    sock.close()
    return devices


def is_device_announcement(fields):
    """RouterOS announcements always carry these; Winbox and other MNDP clients on the LAN do not."""
    return REQUIRED_ANNOUNCEMENT_FIELDS <= fields.keys()


def open_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("", MNDP_PORT))
    sock.settimeout(1.0)
    return sock


def parse_mndp(packet):
    fields = {}
    offset = 4
    while offset + 4 <= len(packet):
        tlv_type, length = struct.unpack_from(">HH", packet, offset)
        value = packet[offset + 4: offset + 4 + length]
        offset += 4 + length
        name = TLV_NAMES.get(tlv_type, f"type_{tlv_type}")
        fields[name] = decode_value(name, value)
    return fields


def decode_value(name, value):
    if name == "mac":
        return ":".join(f"{b:02X}" for b in value)
    if name == "uptime" and len(value) == 4:
        return format_uptime(struct.unpack("<I", value)[0])
    if name == "ipv4" and len(value) == 4:
        return socket.inet_ntoa(value)
    if name == "ipv6" and len(value) == 16:
        return socket.inet_ntop(socket.AF_INET6, value)
    return value.decode("utf-8", errors="replace")


def format_uptime(seconds):
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    return f"{days}d {hours}h {rest // 60}m"


def print_device(source_ip, fields):
    print(f"\n== {source_ip} ==")
    for name, value in fields.items():
        print(f"  {name:12} {value}")


if __name__ == "__main__":
    main()
