"""Test doubles shared by several test modules."""


class FakeClock:
    """Stands in for the `time` module: sleeping only advances the monotonic clock."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
