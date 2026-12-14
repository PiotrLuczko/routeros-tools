#!/usr/bin/env python3
"""Find MikroTik devices via MNDP and save each one's `/export` (secrets included) into configs/<date>_<HHMM>/.

RouterOS v7 is read through the REST API, v6 (no REST) through the RouterOS API.
Credentials come from credentials.ini next to this script (see credentials.ini.example).

With --on-device each device also keeps an encrypted /system backup of itself
(password from [backup] in credentials.ini), rotated to the newest few.
"""
import argparse
import contextlib
import datetime
import pathlib
import sys

from credentials import MissingCredentialsError, backup_password, credentials_for, load_credentials
from device_files import ApiDeviceFiles, RestDeviceFiles
from mndp_discover import discover_devices
from on_device_backup import BackupNotSavedError, save_and_rotate
from routeros_api import ApiClient, RouterOsApiError
from routeros_rest import RestClient, RouterOsRestError
from routeros_versions import has_rest_api

PROJECT_DIR = pathlib.Path(__file__).resolve().parent
CONFIGS_DIR = PROJECT_DIR / "configs"
DISCOVERY_SECONDS = 10.0
EXPORT_FILE_NAME = "config-backup-export"
PRIVATE_DIR_MODE = 0o700
OUTPUT_DIR_FORMAT = "%Y-%m-%d_%H%M"
PRIVATE_FILE_MODE = 0o600
EXPORT_ERRORS = (RouterOsRestError, RouterOsApiError, OSError, RuntimeError, KeyError, BackupNotSavedError)


def main():
    arguments = parse_arguments()
    try:
        credentials = load_credentials()
        on_device_password = backup_password(credentials) if arguments.on_device else None
    except MissingCredentialsError as error:
        sys.exit(str(error))
    started_at = datetime.datetime.now()
    print(f"Szukam urządzeń przez MNDP ({DISCOVERY_SECONDS:.0f}s)...")
    devices = sorted(discover_devices(DISCOVERY_SECONDS).values(), key=lambda device: ip_sort_key(device[0]))
    output_dir = prepare_output_dir()
    failures = 0
    for ip, fields in devices:
        identity = fields.get("identity", ip)
        try:
            export = export_configuration(ip, fields["version"], credentials_for(credentials, ip))
            path = save_export(output_dir, identity, export)
            print(f"  OK   {ip:15} {identity} -> {path.relative_to(PROJECT_DIR)}")
            if on_device_password is not None:
                with device_files(ip, fields["version"], credentials_for(credentials, ip)) as files:
                    saved = save_and_rotate(files, identity, on_device_password, started_at)
                print(f"       {'':15} na urządzeniu: {saved}")
        except EXPORT_ERRORS as error:  # report every device, keep going with the rest
            failures += 1
            print(f"  BŁĄD {ip:15} {identity}: {error}")
    print(f"Zapisano {len(devices) - failures}/{len(devices)} konfiguracji w {output_dir.relative_to(PROJECT_DIR)}")
    sys.exit(1 if failures else 0)


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--on-device", action="store_true",
                        help="zapisz też zaszyfrowany /system backup na każdym urządzeniu (3 ostatnie)")
    return parser.parse_args()


@contextlib.contextmanager
def device_files(ip, version, credentials):
    user, password = credentials
    if has_rest_api(version):
        yield RestDeviceFiles(RestClient(ip, user, password))
        return
    with ApiClient(ip, user, password) as api:
        yield ApiDeviceFiles(api)


def export_configuration(ip, version, credentials):
    user, password = credentials
    if has_rest_api(version):
        return export_via_rest(ip, user, password)
    return export_via_api(ip, user, password)


def export_via_rest(ip, user, password):
    return RestClient(ip, user, password).execute("/export show-sensitive")


def export_via_api(ip, user, password):
    """RouterOS v6 API cannot stream `/export`, so export to a file and read it back.

    v6 includes secrets in `/export` by default (v7 needs `show-sensitive`)."""
    with ApiClient(ip, user, password) as api:
        api.talk("/export", {"file": EXPORT_FILE_NAME})
        files = api.talk("/file/print", queries=[f"name={EXPORT_FILE_NAME}.rsc"])
        for exported_file in files:
            api.talk("/file/remove", {".id": exported_file[".id"]})
    if not files or not files[0].get("contents"):
        raise RuntimeError("eksport pusty lub za duży do odczytu przez API v6 (limit ~4 KB)")
    return files[0]["contents"]


def prepare_output_dir():
    CONFIGS_DIR.mkdir(mode=PRIVATE_DIR_MODE, exist_ok=True)
    output_dir = CONFIGS_DIR / datetime.datetime.now().strftime(OUTPUT_DIR_FORMAT)
    output_dir.mkdir(mode=PRIVATE_DIR_MODE, exist_ok=True)
    return output_dir


def save_export(output_dir, identity, export):
    path = output_dir / f"{identity}.rsc"
    path.write_text(export)
    path.chmod(PRIVATE_FILE_MODE)
    return path


def ip_sort_key(ip):
    return tuple(int(octet) for octet in ip.split("."))


if __name__ == "__main__":
    main()
