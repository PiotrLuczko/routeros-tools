"""One RouterOS device seen through the few operations an upgrade needs.

RestDevice talks to v7 over REST, ApiDevice to v6 over the RouterOS API; both share
one interface, so the upgrade itself does not care which transport it runs on.
"""
import contextlib

from device_files import ApiDeviceFiles, ApiServices, RestDeviceFiles, RestServices
from routeros_api import ApiClient


class RestDevice:
    def __init__(self, rest):
        self._rest = rest

    def resource(self):
        return self._rest.get("/system/resource")

    def routerboard(self):
        return self._rest.get("/system/routerboard")

    def files(self):
        return RestDeviceFiles(self._rest).list()

    def reboot(self):
        self._rest.command("/system/reboot")

    def upgrade_routerboard(self):
        self._rest.command("/system/routerboard/upgrade")

    @contextlib.contextmanager
    def services(self):
        yield RestServices(self._rest)


class ApiDevice:
    """Opens a fresh API connection for every operation: reboots drop any connection held open."""

    def __init__(self, host, user, password):
        self._host = host
        self._user = user
        self._password = password

    def resource(self):
        return self._talk("/system/resource/print")[0]

    def routerboard(self):
        return self._talk("/system/routerboard/print")[0]

    def files(self):
        with self._connect() as api:
            return ApiDeviceFiles(api).list()

    def reboot(self):
        self._talk("/system/reboot")

    def upgrade_routerboard(self):
        self._talk("/system/routerboard/upgrade")

    @contextlib.contextmanager
    def services(self):
        with self._connect() as api:
            yield ApiServices(api)

    def _talk(self, command):
        with self._connect() as api:
            return api.talk(command)

    def _connect(self):
        return ApiClient(self._host, self._user, self._password)
