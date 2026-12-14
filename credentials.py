"""Per-device login from credentials.ini ([default] plus optional [<ip>] sections)."""
import configparser
import pathlib

CREDENTIALS_FILE = pathlib.Path(__file__).resolve().parent / "credentials.ini"
BACKUP_SECTION = "backup"
BACKUP_PASSWORD_KEY = "encryption_password"


class MissingCredentialsError(Exception):
    pass


def load_credentials():
    if not CREDENTIALS_FILE.exists():
        raise MissingCredentialsError(
            f"Brak {CREDENTIALS_FILE.name} - skopiuj credentials.ini.example i uzupełnij.")
    parser = configparser.ConfigParser()
    parser.read(CREDENTIALS_FILE)
    return parser


def backup_password(parser):
    """Password that encrypts /system backup files kept on the devices."""
    if not parser.has_option(BACKUP_SECTION, BACKUP_PASSWORD_KEY):
        raise MissingCredentialsError(
            f"Brak [{BACKUP_SECTION}] {BACKUP_PASSWORD_KEY} w {CREDENTIALS_FILE.name}.")
    return parser[BACKUP_SECTION][BACKUP_PASSWORD_KEY]


def credentials_for(parser, ip):
    """Return (user, password) for the device at `ip`."""
    section = parser[ip] if parser.has_section(ip) else parser["default"]
    return section["user"], section["password"]
