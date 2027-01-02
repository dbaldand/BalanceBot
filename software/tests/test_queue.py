import unittest
from datetime import datetime, timezone

from tests import _path
from scheduling.interface import NO_ROBOT_LOCATION, MapPose, NoMeasuredTravelTimes
from scheduling.queue import load_context, load_queued_requests
from store import insert_delivery
from tests.support import NOW, delivery, open_database, station_catalog


class TestQueue(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)
        self.stations = station_catalog()

    def test_loads_queued_requests_in_creation_order(self):
        later = insert_delivery(self.connection, delivery(requesterName="Bea"), NOW.replace(minute=30))
        earlier = insert_delivery(self.connection, delivery(), NOW)
        # created_at is stored from the timestamp argument, so reorder by rewriting one row.
        self.connection.execute(
            "UPDATE deliveries SET created_at = ? WHERE id = ?",
            ("2027-01-02T11:00:00+00:00", earlier["id"]),
        )
        self.connection.execute(
            "UPDATE deliveries SET created_at = ? WHERE id = ?",
            ("2027-01-02T11:30:00+00:00", later["id"]),
        )
        self.connection.commit()
        requests = load_queued_requests(self.connection, self.stations)
        self.assertEqual([item.id for item in requests], [earlier["id"], later["id"]])
        self.assertEqual(requests[0].pickup_pose, MapPose(1.0, 2.0, 0.1, "map"))
        self.assertEqual(requests[0].destination_pose, MapPose(3.0, 4.0, 0.2, "map"))
        self.assertEqual(requests[0].quantity_ml, 250)
        self.assertEqual(requests[0].created_at, datetime.fromisoformat("2027-01-02T11:00:00+00:00"))

    def test_unknown_station_has_no_pose(self):
        insert_delivery(self.connection, delivery(pickupId="missing"), NOW)
        request = load_queued_requests(self.connection, self.stations)[0]
        self.assertIsNone(request.pickup_pose)
        self.assertIsNotNone(request.destination_pose)

    def test_unreadable_timestamps_raise(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        self.connection.execute(
            "UPDATE deliveries SET deadline = ? WHERE id = ?",
            ("tomorrow", record["id"]),
        )
        self.connection.commit()
        with self.assertRaises(ValueError) as raised:
            load_queued_requests(self.connection, self.stations)
        self.assertIn("deadline", str(raised.exception))

    def test_context_defaults_and_overrides(self):
        insert_delivery(self.connection, delivery(), NOW)
        context = load_context(self.connection, self.stations, now=NOW, active_request_id="active")
        self.assertEqual(context.robot_location, NO_ROBOT_LOCATION)
        self.assertIsInstance(context.travel_times, NoMeasuredTravelTimes)
        self.assertEqual(context.now, NOW)
        self.assertEqual(context.active_request_id, "active")
        self.assertEqual(len(context.requests), 1)

        pose = MapPose(0.0, 0.0, None, "map")

        class Source:
            def lookup(self, origin, destination, payload=None):
                return NO_ROBOT_LOCATION

        overridden = load_context(
            self.connection,
            self.stations,
            robot_location=pose,
            travel_times=Source(),
            now=NOW,
        )
        self.assertEqual(overridden.robot_location, pose)
        self.assertIsInstance(overridden.travel_times, Source)


if __name__ == "__main__":
    unittest.main()
