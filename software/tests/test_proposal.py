import unittest

from tests import _path
from mission import DISPATCHED
from proposal import INSUFFICIENT_TRAVEL_DATA, propose_schedule
from scheduling.interface import MapPose, MeasuredTravelTime
from store import insert_delivery
from tests.support import NOW, delivery, open_database, station_catalog


class AnyTravel:
    def lookup(self, origin, destination, payload=None):
        return MeasuredTravelTime(10.0, None, "test-run")


class TestProposal(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)
        self.stations = station_catalog()

    def test_empty_queue_is_available(self):
        result = propose_schedule(
            self.connection,
            self.stations,
            travel_times=AnyTravel(),
            robot_location=MapPose(1.0, 2.0, 0.1, "map"),
            now=NOW,
        )
        self.assertTrue(result["available"])
        self.assertEqual(result["entries"], [])
        self.assertEqual(result["message"], None)

    def test_one_request_uses_the_supplied_travel_times(self):
        insert_delivery(self.connection, delivery(priority="Urgent"), NOW)
        result = propose_schedule(
            self.connection,
            self.stations,
            travel_times=AnyTravel(),
            robot_location=MapPose(1.0, 2.0, 0.1, "map"),
            now=NOW,
        )
        self.assertTrue(result["available"])
        entry = result["entries"][0]
        self.assertEqual(entry["position"], 1)
        self.assertEqual(entry["requesterName"], "Ada")
        self.assertEqual(entry["pickupName"], "Office 1")
        self.assertEqual(entry["destinationName"], "Office 2")
        self.assertEqual(entry["priority"], "Urgent")
        self.assertEqual(entry["travelSeconds"], 20.0)
        self.assertEqual(entry["pickupSeconds"], 10.0)
        self.assertEqual(entry["deliverySeconds"], 10.0)
        self.assertIsNotNone(entry["estimatedDelivery"])

    def test_missing_measurements_are_reported_as_insufficient_data(self):
        insert_delivery(self.connection, delivery(), NOW)
        result = propose_schedule(
            self.connection,
            self.stations,
            travel_times=AnyTravel(),
            now=NOW,
        )
        self.assertFalse(result["available"])
        self.assertEqual(result["message"], INSUFFICIENT_TRAVEL_DATA)
        self.assertEqual(result["entries"], [])

    def test_plans_from_office_1_when_live_position_is_absent(self):
        insert_delivery(self.connection, delivery(), NOW)
        result = propose_schedule(self.connection, self.stations, now=NOW)
        self.assertTrue(result["available"])
        self.assertTrue(result["reasons"][0].startswith("Planning starts at Office 1"))

    def test_more_than_one_active_mission_is_not_ordered(self):
        first = insert_delivery(self.connection, delivery(), NOW)
        second = insert_delivery(self.connection, delivery(requesterId="user-2"), NOW)
        self.connection.execute(
            "UPDATE deliveries SET status = ? WHERE id IN (?, ?)",
            (DISPATCHED, first["id"], second["id"]),
        )
        self.connection.commit()
        result = propose_schedule(self.connection, self.stations, now=NOW)
        self.assertFalse(result["available"])
        self.assertIn("More than one active mission", result["message"])

    def test_unrecognized_priority_is_passed_through(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        self.connection.execute(
            "UPDATE deliveries SET priority = ? WHERE id = ?",
            ("Critical", record["id"]),
        )
        self.connection.commit()
        result = propose_schedule(
            self.connection,
            self.stations,
            travel_times=AnyTravel(),
            robot_location=MapPose(1.0, 2.0, 0.1, "map"),
            now=NOW,
        )
        self.assertFalse(result["available"])
        self.assertIn("unrecognized priority", result["message"])


if __name__ == "__main__":
    unittest.main()
