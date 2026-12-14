"""Health checks for wireless links, for use as safe_change `is_healthy` callbacks."""
from routeros_duration import parse_duration

DEFAULT_INTERFACE = "wlan1"


def has_registration(api, seconds_since_change, interface=DEFAULT_INTERFACE):
    """True when any peer is registered; for changes that may not force a reconnect."""
    return bool(registrations_on(api, interface))


def has_fresh_registration(api, seconds_since_change, interface=DEFAULT_INTERFACE):
    """True when a peer registered after the change.

    A registration that predates the change can linger until it times out
    (e.g. after a frequency switch), so it must not count as a working link.
    """
    return any(parse_duration(registration["uptime"]) <= seconds_since_change
               for registration in registrations_on(api, interface))


def registrations_on(api, interface):
    return api.talk("/interface/wireless/registration-table/print", queries=[f"interface={interface}"])
