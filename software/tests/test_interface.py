import unittest
from datetime import datetime, timezone

from tests import _path
import scheduling
from scheduling.interface import (
    NO_TRAVEL_MEASUREMENTS,
    MapPose,
    MeasuredTravelTime,
    NoMeasuredTravelTimes,
    Unavailable,
)


class TestMeasuredTravelTime(unittest.TestCase):
    def test_rejects_negative_duration_and_a_blank_source(self):
        with self.assertRaises(ValueError):
            MeasuredTravelTime(-0.1, None, "run")
        with self.assertRaises(ValueError):
            MeasuredTravelTime(1, None, "  ")

    def test_plus_adds_seconds_and_keeps_provenance(self):
        earlier = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        later = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        total = MeasuredTravelTime(10, earlier, "left").plus(MeasuredTravelTime(5, later, "right"))
        self.assertEqual(total.seconds, 15)
        self.assertEqual(total.measured_at, later)
        self.assertEqual(total.source, "left; right")
        self.assertEqual(total.status, "measured")

    def test_plus_marks_an_estimate_and_drops_the_timestamp(self):
        total = MeasuredTravelTime(4, None, "csv", "estimated").plus(MeasuredTravelTime(6, None, "csv"))
        self.assertEqual(total.status, "estimated")
        self.assertIsNone(total.measured_at)
        self.assertEqual(total.seconds, 10)


class TestTravelTimeSource(unittest.TestCase):
    def test_empty_source_is_unavailable(self):
        found = NoMeasuredTravelTimes().lookup(MapPose(0, 0, None, "map"), MapPose(1, 1, None, "map"), "empty")
        self.assertEqual(found, NO_TRAVEL_MEASUREMENTS)
        self.assertIsInstance(found, Unavailable)


class TestSchedulingPackage(unittest.TestCase):
    def test_public_names_are_exported(self):
        for name in (
            "CUSTOM",
            "EDF",
            "FIFO",
            "NEAREST_PICKUP",
            "MapPose",
            "MeasuredTravelTime",
            "NoMeasuredTravelTimes",
            "Schedule",
            "SchedulingContext",
            "Unavailable",
            "load_context",
            "schedule",
        ):
            self.assertTrue(hasattr(scheduling, name), name)
        self.assertEqual(set(scheduling.__all__), {
            "CUSTOM",
            "EDF",
            "FIFO",
            "NEAREST_PICKUP",
            "MapPose",
            "MeasuredTravelTime",
            "NoMeasuredTravelTimes",
            "Schedule",
            "SchedulingContext",
            "Unavailable",
            "load_context",
            "schedule",
        })


if __name__ == "__main__":
    unittest.main()
