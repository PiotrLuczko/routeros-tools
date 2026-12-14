"""Encrypted /system backup kept on the device itself, rotated to the newest few."""
import time

from device_files import storage_prefix

BACKUP_PREFIX = "cb-"          # marks backups made by config_backup; manual ones are never touched
BACKUP_EXTENSION = ".backup"
KEEP_ON_DEVICE = 3
STAMP_FORMAT = "%Y%m%d-%H%M"
APPEAR_TIMEOUT_SECONDS = 30
APPEAR_POLL_SECONDS = 1


class BackupNotSavedError(Exception):
    pass


def save_and_rotate(files, identity, password, now, clock=time):
    """Save `<prefix>cb-<identity>-<stamp>.backup`, keep the newest KEEP_ON_DEVICE, return its name."""
    name_prefix = f"{storage_prefix(files.list())}{BACKUP_PREFIX}{identity}-"
    name = f"{name_prefix}{now.strftime(STAMP_FORMAT)}"
    files.save_backup(name, password)
    saved = wait_for_file(files, name + BACKUP_EXTENSION, clock)
    prune(files, name_prefix)
    return saved.name


def wait_for_file(files, name, clock):
    deadline = clock.monotonic() + APPEAR_TIMEOUT_SECONDS
    while clock.monotonic() < deadline:
        found = [device_file for device_file in files.list() if device_file.name == name and device_file.size > 0]
        if found:
            return found[0]
        clock.sleep(APPEAR_POLL_SECONDS)
    raise BackupNotSavedError(f"{name} nie pojawił się na urządzeniu w {APPEAR_TIMEOUT_SECONDS}s")


def prune(files, name_prefix):
    """Remove our older backups; the timestamp in the name sorts chronologically."""
    ours = sorted((device_file for device_file in files.list()
                   if device_file.name.startswith(name_prefix) and device_file.name.endswith(BACKUP_EXTENSION)),
                  key=lambda device_file: device_file.name)
    for outdated in ours[:-KEEP_ON_DEVICE]:
        files.remove(outdated)
