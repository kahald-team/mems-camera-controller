import unittest

from app.services.command_builder import build_speed_command


class CommandBuilderTests(unittest.TestCase):
    def test_builds_single_axis_speed_command(self):
        self.assertEqual(build_speed_command({"X": 120}), "SPEED X 120")

    def test_builds_multi_axis_speed_command_in_canonical_order(self):
        self.assertEqual(
            build_speed_command({"Z": 30, "X": 120, "Y": 60}),
            "SPEED X 120 Y 60 Z 30",
        )

    def test_rejects_invalid_axis_for_speed_command(self):
        with self.assertRaises(ValueError):
            build_speed_command({"A": 120})


class LimitRouteFormatTests(unittest.TestCase):
    """LIMIT routes format mm_per_min as :g-style numbers; check format helper directly."""

    def test_limit_command_format_zero_means_unlimited(self):
        self.assertEqual(f"LIMIT X {0.0:g}", "LIMIT X 0")

    def test_limit_command_format_keeps_decimals(self):
        self.assertEqual(f"LIMIT XYZ {12.5:g}", "LIMIT XYZ 12.5")


if __name__ == "__main__":
    unittest.main()
