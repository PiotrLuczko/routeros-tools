"""Minimal RouterOS API client (TCP 8728 / TLS 8729), post-6.43 login."""
import socket
import ssl

CONNECT_TIMEOUT_SECONDS = 30
PLAIN_PORT = 8728
TLS_PORT = 8729


class RouterOsApiError(Exception):
    """The router rejected a command (!trap / !fatal)."""


class ApiClient:
    def __init__(self, host, user, password, use_tls=False, port=None):
        self._host = host
        self._port = port or (TLS_PORT if use_tls else PLAIN_PORT)
        self._use_tls = use_tls
        self._user = user
        self._password = password
        self._sock = None

    def __enter__(self):
        self._connect()
        self.talk("/login", {"name": self._user, "password": self._password})
        return self

    def __exit__(self, *exc_info):
        self._sock.close()

    def talk(self, command, attributes=None, queries=()):
        """Send one command; return the list of !re attribute dicts."""
        words = [command] + [f"={key}={value}" for key, value in (attributes or {}).items()]
        words += [f"?{query}" for query in queries]
        self._send_sentence(words)
        return self._read_replies(command)

    def _connect(self):
        raw = socket.create_connection((self._host, self._port), timeout=CONNECT_TIMEOUT_SECONDS)
        if self._use_tls:
            # RouterOS api-ssl uses a self-signed (or anonymous) certificate.
            context = ssl._create_unverified_context()
            raw = context.wrap_socket(raw, server_hostname=self._host)
        self._sock = raw

    def _read_replies(self, command):
        rows = []
        while True:
            reply_type, attributes = self._read_sentence()
            if reply_type == "!re":
                rows.append(attributes)
            elif reply_type == "!done":
                return rows
            elif reply_type in ("!trap", "!fatal"):
                raise RouterOsApiError(f"{command}: {attributes.get('message', attributes)}")

    def _send_sentence(self, words):
        for word in words:
            encoded = word.encode()
            self._sock.sendall(encode_length(len(encoded)) + encoded)
        self._sock.sendall(b"\x00")

    def _read_sentence(self):
        words = []
        while (word := self._read_word()):
            words.append(word)
        attributes = {}
        for word in words[1:]:
            if word.startswith("="):
                key, _, value = word[1:].partition("=")
                attributes[key] = value
        return words[0], attributes

    def _read_word(self):
        length = self._read_length()
        return self._read_exact(length).decode(errors="replace")

    def _read_length(self):
        first = self._read_exact(1)[0]
        if first < 0x80:
            return first
        if first < 0xC0:
            return int.from_bytes(bytes([first & 0x3F]) + self._read_exact(1), "big")
        if first < 0xE0:
            return int.from_bytes(bytes([first & 0x1F]) + self._read_exact(2), "big")
        if first < 0xF0:
            return int.from_bytes(bytes([first & 0x0F]) + self._read_exact(3), "big")
        return int.from_bytes(self._read_exact(4), "big")

    def _read_exact(self, count):
        chunks = bytearray()
        while len(chunks) < count:
            chunk = self._sock.recv(count - len(chunks))
            if not chunk:
                raise ConnectionError("connection closed by router")
            chunks += chunk
        return bytes(chunks)


def encode_length(length):
    if length < 0x80:
        return bytes([length])
    if length < 0x4000:
        return (length | 0x8000).to_bytes(2, "big")
    if length < 0x200000:
        return (length | 0xC00000).to_bytes(3, "big")
    if length < 0x10000000:
        return (length | 0xE0000000).to_bytes(4, "big")
    return b"\xF0" + length.to_bytes(4, "big")
