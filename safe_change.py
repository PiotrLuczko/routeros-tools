"""Apply RouterOS changes over the API with on-device dead-man rollbacks.

The API has no safe mode, so before changing anything a one-shot scheduler is
planted on every device involved that undoes its change after ROLLBACK_DELAY.
The schedulers are removed only once fresh connections prove the result stays
healthy for a whole STABILITY_WINDOW; if we lock ourselves out (or a link
between devices does not come back), each device rolls itself back.
"""
import dataclasses
import datetime
import time
from typing import Callable

from routeros_api import ApiClient, RouterOsApiError

ROLLBACK_DELAY = datetime.timedelta(minutes=3)
HEALTH_TIMEOUT_SECONDS = 120
STABILITY_WINDOW_SECONDS = 30
HEALTH_RETRY_SECONDS = 5
ROLLBACK_SCHEDULER_NAME = "claude-safe-change-rollback"
DEVICE_DATE_FORMAT = "%b/%d/%Y"
DEVICE_TIME_FORMAT = "%H:%M:%S"
# OSError covers refused/unreachable/timeouts and ConnectionError from a closed socket.
CONNECTION_ERRORS = (OSError,)
HEALTH_CHECK_ERRORS = (OSError, RouterOsApiError)

# Confirmation must finish (and cancel the rollbacks) before they fire.
assert HEALTH_TIMEOUT_SECONDS + HEALTH_RETRY_SECONDS < ROLLBACK_DELAY.total_seconds()
assert STABILITY_WINDOW_SECONDS < HEALTH_TIMEOUT_SECONDS


class ChangeNotConfirmedError(Exception):
    pass


class ChangeRejectedError(Exception):
    """A command of the change failed; the planted rollbacks stay and will restore the devices."""


@dataclasses.dataclass(frozen=True)
class DeviceChange:
    ip: str
    credentials: tuple
    apply: Callable          # apply(api) makes the change
    rollback_script: str     # RouterOS console code restoring the previous state


def apply_with_rollback(ip, credentials, apply, rollback_script, is_healthy):
    """Single-device change, confirmed on the same device."""
    apply_with_rollback_on_all(
        [DeviceChange(ip, credentials, apply, rollback_script)], health_ip=ip, is_healthy=is_healthy)


def apply_with_rollback_on_all(changes, health_ip, is_healthy):
    """Plant every rollback, apply the changes in order, confirm via `health_ip`.

    is_healthy(api, seconds_since_change) runs on new connections to health_ip and
    must hold for STABILITY_WINDOW_SECONDS. Raises ChangeNotConfirmedError when it
    does not within HEALTH_TIMEOUT_SECONDS; the devices then roll back on their own.
    """
    for change in changes:
        with connect(change.ip, change.credentials) as api:
            schedule_rollback(api, change.rollback_script)
    changed_at = time.monotonic()
    for change in changes:
        apply_change(change)
    health_credentials = next(change.credentials for change in changes if change.ip == health_ip)
    confirm_stable_health(health_ip, health_credentials, is_healthy, changed_at)
    for change in changes:
        cancel_rollback(change.ip, change.credentials)


def apply_change(change):
    try:
        with connect(change.ip, change.credentials) as api:
            change.apply(api)
    except CONNECTION_ERRORS as error:
        # Expected when the change touches the path we are connected through.
        print(f"  {change.ip}: połączenie przerwane podczas zmiany ({error}), sprawdzam...")
    except RouterOsApiError as error:
        raise ChangeRejectedError(
            f"{change.ip}: polecenie odrzucone ({error}); rollback zostaje i przywróci stan po {ROLLBACK_DELAY}") from error


def schedule_rollback(api, rollback_script):
    run_at = device_now(api) + ROLLBACK_DELAY
    api.talk("/system/scheduler/add", {
        "name": ROLLBACK_SCHEDULER_NAME,
        "start-date": run_at.strftime(DEVICE_DATE_FORMAT).lower(),
        "start-time": run_at.strftime(DEVICE_TIME_FORMAT),
        "interval": "0s",
        "on-event": f"{rollback_script}; /system scheduler remove [find name={ROLLBACK_SCHEDULER_NAME}]",
    })


def confirm_stable_health(ip, credentials, is_healthy, changed_at):
    deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
    healthy_since = None
    while time.monotonic() < deadline:
        healthy = check_health(ip, credentials, is_healthy, time.monotonic() - changed_at)
        healthy_since = (healthy_since or time.monotonic()) if healthy else None
        if healthy_since is not None and time.monotonic() - healthy_since >= STABILITY_WINDOW_SECONDS:
            return
        time.sleep(HEALTH_RETRY_SECONDS)
    raise ChangeNotConfirmedError(
        f"{ip}: zmiana niestabilna lub niepotwierdzona w {HEALTH_TIMEOUT_SECONDS}s - "
        f"urządzenia wycofają ją same po {ROLLBACK_DELAY} od zmiany")


def check_health(ip, credentials, is_healthy, seconds_since_change):
    try:
        with connect(ip, credentials) as api:
            return is_healthy(api, seconds_since_change)
    except HEALTH_CHECK_ERRORS:
        return False  # unreachable or failing counts as unhealthy and restarts the stability window


def cancel_rollback(ip, credentials):
    with connect(ip, credentials) as api:
        for scheduler in api.talk("/system/scheduler/print", queries=[f"name={ROLLBACK_SCHEDULER_NAME}"]):
            api.talk("/system/scheduler/remove", {".id": scheduler[".id"]})


def connect(ip, credentials):
    user, password = credentials
    return ApiClient(ip, user, password)


def device_now(api):
    clock = api.talk("/system/clock/print")[0]
    return datetime.datetime.strptime(
        f"{clock['date']} {clock['time']}".title(), f"{DEVICE_DATE_FORMAT} {DEVICE_TIME_FORMAT}")


def quote_routeros_string(value):
    """Quote a value for embedding in RouterOS console code (e.g. a rollback script)."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")
    return f'"{escaped}"'
