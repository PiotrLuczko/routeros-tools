"""Files on a RouterOS device: list, download, remove, save an encrypted backup.

RestDeviceFiles (v7) and ApiDeviceFiles (v6) share one interface. The v6 API cannot
read binary files and REST cannot upload them, so such transfers go through a
short-lived FTP service restricted to one address (see temporary_ftp).
"""
import contextlib
import dataclasses
import ftplib
import io

FLASH_DIR = "flash/"
BACKUP_ENCRYPTION = "aes-sha256"
FTP_TIMEOUT_SECONDS = 60


@dataclasses.dataclass(frozen=True)
class DeviceFile:
    id: str
    name: str
    type: str
    size: int


def storage_prefix(files):
    """Boards with a flash/ directory keep everything outside it in RAM (lost on reboot)."""
    return FLASH_DIR if any(is_in_flash_dir(device_file.name) for device_file in files) else ""


def is_in_flash_dir(name):
    """True for the flash directory itself (listed without a slash) and for anything inside it."""
    return name == FLASH_DIR.rstrip("/") or name.startswith(FLASH_DIR)


def to_device_file(row):
    return DeviceFile(row[".id"], row["name"], row.get("type", ""), int(row.get("size") or 0))


class RestDeviceFiles:
    def __init__(self, rest):
        self._rest = rest

    def list(self):
        return [to_device_file(row) for row in self._rest.get("/file")]

    def download(self, device_file):
        return self._rest.read_file(device_file.name, device_file.size)

    def remove(self, device_file):
        self._rest.remove("/file", device_file.id)

    def save_backup(self, name, password):
        self._rest.command("/system/backup/save", {
            "name": name, "password": password, "encryption": BACKUP_ENCRYPTION})


class ApiDeviceFiles:
    def __init__(self, api):
        self._api = api

    def list(self):
        return [to_device_file(row) for row in self._api.talk("/file/print")]

    def remove(self, device_file):
        self._api.talk("/file/remove", {".id": device_file.id})

    def save_backup(self, name, password):
        self._api.talk("/system/backup/save", {
            "name": name, "password": password, "encryption": BACKUP_ENCRYPTION})


class RestServices:
    """/ip/service over the REST API (v7)."""
    ENABLED = "false"

    def __init__(self, rest):
        self._rest = rest

    def find(self, name):
        return next(service for service in self._rest.get("/ip/service") if service["name"] == name)

    def set(self, service_id, attributes):
        self._rest.update("/ip/service", service_id, attributes)


class ApiServices:
    """/ip/service over the RouterOS API (v6)."""
    ENABLED = "no"

    def __init__(self, api):
        self._api = api

    def find(self, name):
        return self._api.talk("/ip/service/print", queries=[f"name={name}"])[0]

    def set(self, service_id, attributes):
        self._api.talk("/ip/service/set", {".id": service_id, **attributes})


@contextlib.contextmanager
def temporary_ftp(services, allowed_address):
    """Enable the FTP service only for `allowed_address`; restore its previous state afterwards."""
    ftp = services.find("ftp")
    previous = {"disabled": ftp["disabled"], "address": ftp.get("address", "")}
    services.set(ftp[".id"], {"disabled": services.ENABLED, "address": allowed_address})
    try:
        yield
    finally:
        services.set(ftp[".id"], previous)


def ftp_download(host, credentials, device_file):
    user, password = credentials
    buffer = io.BytesIO()
    with ftplib.FTP(host, timeout=FTP_TIMEOUT_SECONDS) as ftp:
        ftp.login(user, password)
        ftp.retrbinary(f"RETR {device_file.name}", buffer.write)
    return buffer.getvalue()


def ftp_upload(host, credentials, local_path, device_name):
    user, password = credentials
    with ftplib.FTP(host, timeout=FTP_TIMEOUT_SECONDS) as ftp, local_path.open("rb") as source:
        ftp.login(user, password)
        ftp.storbinary(f"STOR {device_name}", source)
