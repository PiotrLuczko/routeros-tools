"""RouterOS version strings as announced by devices and the upgrade server."""

FIRST_VERSION_WITH_REST = 7


def installed_version(announced):
    """MNDP and /system/resource announce e.g. `7.24.6 (long-term) 2026-10-30 08:24:29`."""
    return announced.split()[0]


def major_version(version):
    return int(version.split(".")[0])


def has_rest_api(version):
    return major_version(version) >= FIRST_VERSION_WITH_REST


def version_key(version):
    """Sortable form, so that 7.24.10 is newer than 7.24.9."""
    return tuple(int(part) for part in version.split("."))
