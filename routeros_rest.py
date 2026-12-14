"""Minimal RouterOS v7 REST client (no third-party dependencies)."""
import base64
import json
import ssl
import urllib.error
import urllib.request

REQUEST_TIMEOUT_SECONDS = 30
FILE_READ_CHUNK_BYTES = 16384


class RouterOsRestError(Exception):
    pass


def decode_text(raw):
    # RouterOS passes through raw bytes (e.g. cp1250 host names), not always UTF-8.
    return raw.decode("utf-8", errors="replace")


def decode_byte_preserving(raw):
    """RouterOS emits file bytes >= 0x80 unescaped and control bytes as \\u00XX.

    Decoding as latin-1 maps every raw byte to the code point of the same value, and the
    escapes already are such code points, so `.encode("latin-1")` restores the file bytes.
    """
    return raw.decode("latin-1")


class RestClient:
    def __init__(self, host, user, password, scheme="http"):
        self._base_url = f"{scheme}://{host}/rest"
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}
        # RouterOS ships a self-signed certificate for www-ssl.
        self._ssl_context = ssl._create_unverified_context()

    def get(self, path):
        return self._request("GET", path)

    def add(self, path, attributes):
        """Create a new entry in a menu (RouterOS `add`)."""
        return self._request("PUT", path, attributes)

    def update(self, path, entry_id, attributes):
        """Change one existing entry (RouterOS `set` on an item)."""
        return self._request("PATCH", f"{path}/{entry_id}", attributes)

    def set_settings(self, path, attributes):
        """Change a singleton settings menu such as /ip/dns (RouterOS `set`)."""
        return self._request("POST", f"{path}/set", attributes)

    def command(self, path, attributes=None):
        """Run a menu command such as /system/backup/save or /ping."""
        return self._request("POST", path, attributes or {})

    def remove(self, path, entry_id):
        return self._request("DELETE", f"{path}/{entry_id}")

    def unset(self, path, value_name, entry_id=None):
        """Return a property to its RouterOS default (console `unset`)."""
        body = {"value-name": value_name}
        if entry_id is not None:
            body["numbers"] = entry_id
        return self._request("POST", f"{path}/unset", body)

    def execute(self, script):
        """Run a console script and return its printed output."""
        reply = self._request("POST", "/execute", {"script": script, "as-string": ""})
        return reply.get("ret", "")

    def read_file(self, name, size):
        """Return the exact bytes of a device file (binary-safe), read in chunks."""
        content = bytearray()
        while len(content) < size:
            reply = self._request("POST", "/file/read", {
                "file": name, "offset": str(len(content)), "chunk-size": str(FILE_READ_CHUNK_BYTES)},
                decode=decode_byte_preserving)
            chunk = reply[0]["data"].encode("latin-1") if reply else b""
            if not chunk:
                raise RouterOsRestError(f"/file/read {name}: pusta odpowiedź przy offsecie {len(content)} z {size}")
            content += chunk
        return bytes(content)

    def _request(self, method, path, body=None, decode=decode_text):
        payload = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            self._base_url + path, data=payload, headers=self._headers, method=method)
        try:
            with urllib.request.urlopen(
                    request, timeout=REQUEST_TIMEOUT_SECONDS, context=self._ssl_context) as response:
                return json.loads(decode(response.read()) or "{}")
        except urllib.error.HTTPError as error:
            raise RouterOsRestError(f"{method} {path}: HTTP {error.code} {error.read().decode(errors='replace')}") from error
