import random
import unittest

from routeros_duration import parse_duration

PROPERTY_SEED = 13
PROPERTY_CASES = 500


class ParseDurationExamplesTest(unittest.TestCase):
    def test_parses_formats_seen_on_routeros(self):
        examples = {
            "28s": 28, "6m12s": 372, "1m": 60, "3h": 10800, "12d8h25m": 12 * 86400 + 8 * 3600 + 25 * 60,
            "1w2d03:04:05": 9 * 86400 + 3 * 3600 + 4 * 60 + 5, "00:00:07": 7, "4s230ms": 4.23, "230ms": 0.23,
        }
        for text, seconds in examples.items():
            with self.subTest(text=text):
                self.assertAlmostEqual(parse_duration(text), seconds)

    def test_rejects_text_that_is_not_a_duration(self):
        for text in ["", "abc", "5x", "1:2", "-3s", "5s1m"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_duration(text)


class ParseDurationPropertyTest(unittest.TestCase):
    def test_round_trips_any_unit_combination(self):
        # given a reproducible random stream of durations in RouterOS unit notation
        rng = random.Random(PROPERTY_SEED)
        for _ in range(PROPERTY_CASES):
            units = {unit: rng.choice([0, rng.randint(1, 99)]) for unit in ("w", "d", "h", "m", "s")}
            text = "".join(f"{value}{unit}" for unit, value in units.items() if value) or "0s"
            expected = (units["w"] * 604800 + units["d"] * 86400 + units["h"] * 3600
                        + units["m"] * 60 + units["s"])
            # when / then
            with self.subTest(text=text):
                self.assertEqual(parse_duration(text), expected)


if __name__ == "__main__":
    unittest.main()
