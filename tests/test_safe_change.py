import contextlib
import unittest
from unittest import mock

import safe_change
from routeros_api import RouterOsApiError
from tests.fakes import FakeClock
from wireless_health import has_fresh_registration

CREDENTIALS = ("user", "password")
ROLLBACK_SCRIPT = "/interface wireless set wlan1 frequency=auto"


class FakeRouter:
    """One device: a scheduler table and a registration whose uptime is driven by the clock."""

    def __init__(self, clock, registration_started_at):
        self.clock = clock
        self.registration_started_at = registration_started_at
        self.schedulers = {}
        self.unreachable_between = (None, None)

    def connect(self, *args, **kwargs):
        start, end = self.unreachable_between
        if start is not None and start <= self.clock.now < end:
            raise OSError("No route to host")
        return contextlib.nullcontext(self)

    def talk(self, command, attributes=None, queries=()):
        attributes = attributes or {}
        if command == "/system/clock/print":
            return [{"date": "nov/15/2026", "time": "00:10:00"}]
        if command == "/system/scheduler/add":
            self.schedulers[str(len(self.schedulers))] = attributes
            return []
        if command == "/system/scheduler/print":
            return [{".id": key, **value} for key, value in self.schedulers.items()]
        if command == "/system/scheduler/remove":
            del self.schedulers[attributes[".id"]]
            return []
        if command == "/interface/wireless/registration-table/print":
            if self.clock.now < self.registration_started_at:
                return []
            return [{"uptime": f"{int(self.clock.now - self.registration_started_at)}s"}]
        return []


def run_change(router, clock):
    with mock.patch.object(safe_change, "ApiClient", router.connect), \
            mock.patch.object(safe_change, "time", clock):
        safe_change.apply_with_rollback(
            "192.0.2.1", CREDENTIALS, apply=lambda api: None,
            rollback_script=ROLLBACK_SCRIPT, is_healthy=has_fresh_registration)


class ApplyWithRollbackTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def test_keeps_rollback_while_only_the_pre_change_registration_exists(self):
        # given a registration that never re-establishes after the change
        router = FakeRouter(self.clock, registration_started_at=-600)
        # when / then
        with self.assertRaises(safe_change.ChangeNotConfirmedError):
            run_change(router, self.clock)
        self.assertEqual(len(router.schedulers), 1)

    def test_cancels_rollback_once_fresh_registration_is_stable(self):
        # given the peer re-registers 4 s after the change and stays up
        router = FakeRouter(self.clock, registration_started_at=4)
        # when
        run_change(router, self.clock)
        # then
        self.assertEqual(router.schedulers, {})
        self.assertGreaterEqual(self.clock.now, 4 + safe_change.STABILITY_WINDOW_SECONDS)

    def test_dropout_inside_stability_window_restarts_it(self):
        # given a fresh registration, but the device is unreachable from 15 s to 25 s
        router = FakeRouter(self.clock, registration_started_at=0)
        router.unreachable_between = (15, 25)
        # when
        run_change(router, self.clock)
        # then the window counted again from the first healthy check after 25 s
        self.assertEqual(router.schedulers, {})
        self.assertGreaterEqual(self.clock.now, 25 + safe_change.STABILITY_WINDOW_SECONDS)


class FakeNetwork:
    """Routes ApiClient(ip, ...) to one FakeRouter per IP and records the order of applies."""

    def __init__(self, routers):
        self.routers = routers
        self.applied = []

    def connect(self, ip, *args):
        return self.routers[ip].connect()

    def change(self, ip):
        return safe_change.DeviceChange(
            ip, CREDENTIALS, apply=lambda api: self.applied.append((ip, len(self.routers[ip].schedulers))),
            rollback_script=ROLLBACK_SCRIPT)


def run_change_on_all(network, clock, health_ip):
    with mock.patch.object(safe_change, "ApiClient", network.connect), \
            mock.patch.object(safe_change, "time", clock):
        safe_change.apply_with_rollback_on_all(
            [network.change(ip) for ip in network.routers], health_ip=health_ip,
            is_healthy=has_fresh_registration)


class ApplyWithRollbackOnAllTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def test_plants_every_rollback_before_applying_any_change(self):
        # given two devices linked by radio, the link re-registering after the change
        network = FakeNetwork({"192.0.2.52": FakeRouter(self.clock, registration_started_at=4),
                               "192.0.2.51": FakeRouter(self.clock, registration_started_at=4)})
        # when
        run_change_on_all(network, self.clock, health_ip="192.0.2.52")
        # then each apply already saw its own rollback, and all rollbacks are gone afterwards
        self.assertEqual(network.applied, [("192.0.2.52", 1), ("192.0.2.51", 1)])
        self.assertTrue(all(not router.schedulers for router in network.routers.values()))

    def test_leaves_every_rollback_in_place_when_link_never_returns(self):
        # given the remote device stays unreachable after the change
        remote = FakeRouter(self.clock, registration_started_at=4)
        remote.unreachable_between = (1, 10_000)
        network = FakeNetwork({"192.0.2.52": remote,
                               "192.0.2.51": FakeRouter(self.clock, registration_started_at=4)})
        # when / then
        with self.assertRaises(safe_change.ChangeNotConfirmedError):
            run_change_on_all(network, self.clock, health_ip="192.0.2.52")
        self.assertTrue(all(len(router.schedulers) == 1 for router in network.routers.values()))


class RejectedCommandTest(unittest.TestCase):
    def test_rejected_command_aborts_and_keeps_rollback(self):
        # given a change whose command the router rejects
        clock = FakeClock()
        router = FakeRouter(clock, registration_started_at=0)

        def rejected(api):
            raise RouterOsApiError("unknown parameter")

        # when / then
        with mock.patch.object(safe_change, "ApiClient", router.connect), \
                mock.patch.object(safe_change, "time", clock), \
                self.assertRaises(safe_change.ChangeRejectedError):
            safe_change.apply_with_rollback("192.0.2.1", CREDENTIALS, rejected, ROLLBACK_SCRIPT,
                                            is_healthy=has_fresh_registration)
        self.assertEqual(len(router.schedulers), 1)


class QuoteRouterOsStringTest(unittest.TestCase):
    def test_escapes_characters_special_to_the_console(self):
        self.assertEqual(safe_change.quote_routeros_string('a"b\\c$d'), '"a\\"b\\\\c\\$d"')


if __name__ == "__main__":
    unittest.main()
