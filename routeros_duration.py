"""Parse RouterOS durations such as `6m12s`, `1w2d3h`, `1d03:04:05` or `4s230ms`."""
import re

UNIT_SECONDS = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
DURATION_PATTERN = re.compile(
    r"^(?:(?P<w>\d+)w)?(?:(?P<d>\d+)d)?"
    r"(?:(?P<clock>\d{1,2}:\d{2}:\d{2})|(?:(?P<h>\d+)h)?(?:(?P<m>\d+)m(?!s))?(?:(?P<s>\d+)s)?)"
    r"(?:(?P<ms>\d+)ms)?$")


def parse_duration(text):
    """Return the duration in seconds; raise ValueError for anything not a RouterOS duration."""
    match = DURATION_PATTERN.match(text)
    if not text or not match:
        raise ValueError(f"not a RouterOS duration: {text!r}")
    parts = match.groupdict()
    seconds = sum(int(parts[unit]) * UNIT_SECONDS[unit] for unit in UNIT_SECONDS if parts[unit])
    if parts["clock"]:
        hours, minutes, secs = (int(part) for part in parts["clock"].split(":"))
        seconds += hours * 3600 + minutes * 60 + secs
    return seconds
