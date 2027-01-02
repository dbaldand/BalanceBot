import math
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scheduling.baselines import EDF, FIFO, NEAREST_PICKUP, schedule
from scheduling.custom import CUSTOM
from scheduling.interface import (
    NO_COMPLETION_ESTIMATE,
    NO_ROBOT_LOCATION,
    NO_TRAVEL_MEASUREMENTS,
    MapPose,
    MeasuredTravelTime,
    NoMeasuredTravelTimes,
    QueuedRequest,
    SchedulingContext,
)
from scheduling.queue import load_context
from stations import STATIONS_PATH, load_stations, station_id
from store import connect, insert_delivery

REQUESTER = "11111111-1111-4111-8111-111111111111"
NOW = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=3)))


def delivery(name, pickup, destination, priority, deadline):
    return {
        "requesterId": REQUESTER,
        "requesterName": name,
        "pickupId": station_id(pickup),
        "pickupName": pickup,
        "destinationId": station_id(destination),
        "destinationName": destination,
        "liquid": "Water",
        "quantityMl": 20,
        "priority": priority,
        "deadline": deadline,
    }


class RecordedLegs:
    def __init__(self, seconds_by_offices):
        self.seconds_by_offices = seconds_by_offices

    def lookup(self, origin, destination, payload=None):
        key = (round(origin.x, 6), round(origin.y, 6), round(destination.x, 6), round(destination.y, 6))
        seconds = self.seconds_by_offices[key]
        return MeasuredTravelTime(seconds=seconds, measured_at=NOW, source="recorded-navigation-run")


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.connection = connect(Path(self.directory.name) / "deliveries.sqlite")
        self.stations = load_stations(STATIONS_PATH)
        self.created = []

    def tearDown(self):
        self.connection.close()
        self.directory.cleanup()

    def save(self, name, pickup, destination, priority, deadline, created_at, status=None):
        record = insert_delivery(
            self.connection,
            delivery(name, pickup, destination, priority, deadline),
            created_at,
        )
        if status is not None:
            self.connection.execute("UPDATE deliveries SET status = ? WHERE id = ?", (status, record["id"]))
            self.connection.commit()
        self.created.append(record["id"])
        return record["id"]

    def test_fifo_uses_queued_rows_in_arrival_order(self):
        first = self.save("Ada", "Office 4", "Office 1", "Urgent", "2099-06-01T09:00", NOW)
        second = self.save("Bea", "Office 1", "Office 6", "Low", "2099-01-01T09:00", NOW + timedelta(minutes=5))
        cancelled = self.save(
            "Ada", "Office 2", "Office 3", "High", "2099-01-02T09:00", NOW + timedelta(minutes=1), status="Cancelled"
        )

        result = schedule(load_context(self.connection, self.stations, now=NOW), FIFO)

        self.assertTrue(result.available)
        self.assertEqual([entry.request_id for entry in result.entries], [first, second])
        self.assertNotIn(cancelled, [entry.request_id for entry in result.entries])
        self.assertEqual([entry.priority for entry in result.entries], ["Urgent", "Low"])
        self.assertEqual(result.robot_location, NO_ROBOT_LOCATION)
        for entry in result.entries:
            self.assertEqual(entry.travel_time, NO_TRAVEL_MEASUREMENTS)
            self.assertEqual(entry.estimated_completion, NO_COMPLETION_ESTIMATE)
            self.assertIsNone(entry.straight_line_pickup_distance_m)

    def test_edf_orders_by_deadline(self):
        later = self.save("Ada", "Office 1", "Office 2", "Urgent", "2099-05-01T09:00", NOW)
        sooner = self.save("Bea", "Office 3", "Office 4", "Low", "2099-02-01T09:00", NOW + timedelta(hours=1))

        result = schedule(load_context(self.connection, self.stations, now=NOW), EDF)

        self.assertEqual([entry.request_id for entry in result.entries], [sooner, later])
        self.assertEqual(result.entries[0].deadline, datetime.fromisoformat("2099-02-01T09:00"))
        self.assertEqual(result.entries[0].travel_time, NO_TRAVEL_MEASUREMENTS)

    def test_nearest_pickup_uses_recorded_station_coordinates(self):
        farther = self.save("Ada", "Office 7", "Office 1", "Normal", "2099-03-01T09:00", NOW)
        nearer = self.save("Bea", "Office 2", "Office 3", "Low", "2099-04-01T09:00", NOW + timedelta(minutes=10))
        office_1 = next(station for station in self.stations["stations"] if station["name"] == "Office 1")
        robot = MapPose(office_1["x"], office_1["y"], office_1["yawRad"], self.stations["frameId"])

        result = schedule(
            load_context(self.connection, self.stations, robot_location=robot, now=NOW),
            NEAREST_PICKUP,
        )

        self.assertTrue(result.available)
        self.assertEqual([entry.request_id for entry in result.entries], [nearer, farther])
        office_2 = next(station for station in self.stations["stations"] if station["name"] == "Office 2")
        expected = math.hypot(office_2["x"] - office_1["x"], office_2["y"] - office_1["y"])
        self.assertAlmostEqual(result.entries[0].straight_line_pickup_distance_m, expected)
        self.assertGreater(result.entries[1].straight_line_pickup_distance_m, expected)
        self.assertEqual(result.entries[0].travel_time, NO_TRAVEL_MEASUREMENTS)
        self.assertEqual(result.entries[0].estimated_completion, NO_COMPLETION_ESTIMATE)

    def test_nearest_pickup_stays_unavailable_without_a_robot_location(self):
        self.save("Ada", "Office 1", "Office 2", "Normal", "2099-03-01T09:00", NOW)

        result = schedule(load_context(self.connection, self.stations, now=NOW), NEAREST_PICKUP)

        self.assertFalse(result.available)
        self.assertEqual(result.entries, ())
        self.assertIn("robot location", result.reason)
        self.assertEqual(result.robot_location, NO_ROBOT_LOCATION)

    def test_completion_uses_supplied_measurements_only(self):
        self.save("Ada", "Office 1", "Office 2", "High", "2099-03-01T09:00", NOW)
        self.save("Bea", "Office 2", "Office 3", "Low", "2099-04-01T09:00", NOW + timedelta(minutes=1))
        poses = {station["name"]: (station["x"], station["y"]) for station in self.stations["stations"]}
        robot = MapPose(0.0, 0.0, None, self.stations["frameId"])
        legs = {
            (0.0, 0.0, *rounded(poses["Office 1"])): 10.0,
            (*rounded(poses["Office 1"]), *rounded(poses["Office 2"])): 15.0,
            (*rounded(poses["Office 2"]), *rounded(poses["Office 2"])): 0.0,
            (*rounded(poses["Office 2"]), *rounded(poses["Office 3"])): 7.0,
        }
        context = load_context(
            self.connection,
            self.stations,
            robot_location=robot,
            travel_times=RecordedLegs(legs),
            now=NOW,
        )

        result = schedule(context, FIFO)

        self.assertEqual(result.entries[0].travel_time.seconds, 25.0)
        self.assertEqual(result.entries[0].travel_time.source, "recorded-navigation-run; recorded-navigation-run")
        self.assertEqual(result.entries[0].estimated_completion, NOW + timedelta(seconds=25))
        self.assertEqual(result.entries[1].estimated_completion, NOW + timedelta(seconds=32))
        self.assertIsInstance(NoMeasuredTravelTimes().lookup(robot, robot), type(NO_TRAVEL_MEASUREMENTS))

    def test_empty_queue_is_an_available_schedule(self):
        result = schedule(load_context(self.connection, self.stations, now=NOW), NEAREST_PICKUP)
        self.assertTrue(result.available)
        self.assertEqual(result.entries, ())


def rounded(point):
    return (round(point[0], 6), round(point[1], 6))


class ConstantTravel:
    def lookup(self, origin, destination, payload=None):
        return MeasuredTravelTime(seconds=10, measured_at=NOW, source="recorded-navigation-run")


class TableTravel:
    def __init__(self, table):
        self.table = table

    def lookup(self, origin, destination, payload=None):
        return MeasuredTravelTime(seconds=self.table[(origin.x, origin.y, destination.x, destination.y)], measured_at=NOW, source="recorded-navigation-run")


def pose(x, y):
    return MapPose(x, y, None, "map")


def queued(request_id, priority, created, deadline, pickup, destination):
    return QueuedRequest(
        id=request_id,
        created_at=created,
        requester_name="Ada",
        pickup_id=f"{request_id}-pickup",
        pickup_name=request_id,
        pickup_pose=pickup,
        destination_id=f"{request_id}-destination",
        destination_name=request_id,
        destination_pose=destination,
        priority=priority,
        deadline=deadline,
        liquid="Water",
        quantity_ml=20,
    )


def context_for(*requests, travel_times, active_request_id=None, robot=pose(0, 0)):
    return SchedulingContext(
        requests=tuple(requests),
        robot_location=robot,
        travel_times=travel_times,
        now=NOW,
        active_request_id=active_request_id,
    )


class CustomSchedulingTests(unittest.TestCase):
    def test_missing_travel_times_report_insufficient_data(self):
        self.save_queue()
        robot = pose(0, 0)
        result = schedule(
            load_context(self.connection, self.stations, robot_location=robot, now=NOW),
            CUSTOM,
        )
        self.assertFalse(result.available)
        self.assertEqual(result.entries, ())
        self.assertIn("Insufficient data", result.reason)
        self.assertIn("measured travel times are unavailable", result.reason)

    def test_missing_robot_location_reports_insufficient_data(self):
        self.save_queue()
        result = schedule(
            load_context(self.connection, self.stations, travel_times=ConstantTravel(), now=NOW),
            CUSTOM,
        )
        self.assertFalse(result.available)
        self.assertEqual(result.entries, ())
        self.assertIn("Insufficient data", result.reason)
        self.assertIn("robot location", result.reason)

    def test_priority_deadline_waiting_and_empty_travel_choose_the_order(self):
        low = queued("low", "Low", NOW - timedelta(hours=2), datetime(2099, 1, 1, 9, 0), pose(1, 0), pose(1, 1))
        urgent = queued("urgent", "Urgent", NOW, datetime(2099, 1, 1, 9, 0), pose(2, 0), pose(2, 1))
        priority = schedule(context_for(low, urgent, travel_times=ConstantTravel()), CUSTOM)
        self.assertEqual([entry.request_id for entry in priority.entries], ["urgent", "low"])
        self.assertEqual(priority.reason, "Chosen for priority.")
        self.assertIn("Exhaustive permutation search", " ".join(priority.reasons))

        tight = queued("tight", "Normal", NOW, NOW + timedelta(seconds=25), pose(1, 0), pose(1, 1))
        loose = queued("loose", "Normal", NOW, datetime(2099, 1, 1, 9, 0), pose(2, 0), pose(2, 1))
        deadline = schedule(context_for(tight, loose, travel_times=ConstantTravel()), CUSTOM)
        self.assertEqual([entry.request_id for entry in deadline.entries], ["tight", "loose"])
        self.assertEqual(deadline.reason, "Chosen for deadline violations.")
        self.assertEqual(deadline.entries[0].estimated_completion, NOW + timedelta(seconds=20))
        self.assertEqual(deadline.entries[0].deadline_violation_seconds, 0)

        long = queued("long", "Normal", NOW, datetime(2099, 1, 1, 9, 0), pose(1, 0), pose(1, 1))
        short = queued("short", "Normal", NOW, datetime(2099, 1, 1, 9, 0), pose(2, 0), pose(2, 1))
        waiting = schedule(context_for(long, short, travel_times=TableTravel(self.waiting_legs())), CUSTOM)
        self.assertEqual([entry.request_id for entry in waiting.entries], ["short", "long"])
        self.assertEqual(waiting.reason, "Chosen for waiting time.")

        far = queued("far", "Normal", NOW, datetime(2099, 1, 1, 9, 0), pose(1, 0), pose(1, 1))
        near = queued("near", "Normal", NOW, datetime(2099, 1, 1, 9, 0), pose(2, 0), pose(2, 1))
        empty = schedule(context_for(far, near, travel_times=TableTravel(self.empty_legs())), CUSTOM)
        self.assertEqual([entry.request_id for entry in empty.entries], ["near", "far"])
        self.assertEqual(empty.reason, "Chosen for empty robot travel.")
        self.assertEqual(sum(entry.empty_travel_seconds for entry in empty.entries), 40)
        self.assertIsNone(empty.entries[0].straight_line_pickup_distance_m)

    def test_active_mission_stays_first(self):
        active = queued("active", "Low", NOW, datetime(2099, 1, 1, 9, 0), pose(1, 0), pose(1, 1))
        urgent = queued("urgent", "Urgent", NOW, datetime(2099, 1, 1, 9, 0), pose(2, 0), pose(2, 1))
        high = queued("high", "High", NOW, datetime(2099, 1, 1, 9, 0), pose(3, 0), pose(3, 1))
        result = schedule(
            context_for(active, urgent, high, travel_times=ConstantTravel(), active_request_id="active"),
            CUSTOM,
        )
        self.assertEqual([entry.request_id for entry in result.entries], ["active", "urgent", "high"])
        self.assertIn("not rescheduled", result.entries[0].reason)
        self.assertIn("Active mission active stays first", " ".join(result.reasons))

    def test_large_queue_uses_bounded_insertion_and_protects_the_active_mission(self):
        requests = [
            queued(
                f"urgent-{index}",
                "Urgent",
                NOW + timedelta(minutes=index),
                datetime(2099, 1, 1, 9, 0),
                pose(index + 1, 0),
                pose(index + 1, 1),
            )
            for index in range(8)
        ]
        low = queued("low", "Low", NOW - timedelta(minutes=5), NOW + timedelta(seconds=25), pose(20, 0), pose(20, 1))
        result = schedule(context_for(low, *requests, travel_times=ConstantTravel()), CUSTOM)
        self.assertEqual(result.entries[0].request_id, "low")
        self.assertEqual(result.entries[0].estimated_completion, NOW + timedelta(seconds=20))
        self.assertEqual(result.entries[0].deadline_violation_seconds, 0)
        self.assertEqual(result.reason, "Chosen for deadline violations.")
        self.assertIn("Bounded insertion search", " ".join(result.reasons))
        self.assertEqual({entry.request_id for entry in result.entries}, {request.id for request in requests} | {"low"})

        extra = queued("urgent-extra", "Urgent", NOW + timedelta(minutes=20), datetime(2099, 1, 1, 9, 0), pose(30, 0), pose(30, 1))
        protected = schedule(
            context_for(
                requests[0],
                low,
                extra,
                *requests[1:],
                travel_times=ConstantTravel(),
                active_request_id=requests[0].id,
            ),
            CUSTOM,
        )
        self.assertEqual(protected.entries[0].request_id, requests[0].id)
        self.assertEqual(protected.entries[1].request_id, "low")
        self.assertEqual(protected.entries[1].deadline_violation_seconds, 15)
        self.assertEqual(protected.reason, "Chosen for total lateness.")
        self.assertIn("not rescheduled", " ".join(protected.reasons))

    def test_queued_sqlite_rows_are_scheduled_without_cancelled_requests(self):
        queued_id = self.save_queue()
        cancelled = insert_delivery(
            self.connection,
            delivery("Bea", "Office 3", "Office 4", "Urgent", "2099-01-01T09:00"),
            NOW + timedelta(minutes=1),
        )
        self.connection.execute("UPDATE deliveries SET status = ? WHERE id = ?", ("Cancelled", cancelled["id"]))
        self.connection.commit()
        robot = next(station for station in self.stations["stations"] if station["name"] == "Office 1")
        result = schedule(
            load_context(
                self.connection,
                self.stations,
                robot_location=MapPose(robot["x"], robot["y"], robot["yawRad"], self.stations["frameId"]),
                travel_times=ConstantTravel(),
                now=NOW,
                active_request_id=queued_id,
            ),
            CUSTOM,
        )
        self.assertTrue(result.available)
        self.assertEqual([entry.request_id for entry in result.entries], [queued_id])
        self.assertIn("not rescheduled", result.entries[0].reason)
        self.assertEqual(result.entries[0].estimated_completion, NOW + timedelta(seconds=20))

    def save_queue(self):
        self.directory = tempfile.TemporaryDirectory()
        self.connection = connect(Path(self.directory.name) / "deliveries.sqlite")
        self.stations = load_stations(STATIONS_PATH)
        self.addCleanup(self.connection.close)
        self.addCleanup(self.directory.cleanup)
        return insert_delivery(
            self.connection,
            delivery("Ada", "Office 1", "Office 2", "Normal", "2099-01-01T09:00"),
            NOW,
        )["id"]

    def waiting_legs(self):
        return {
            (0, 0, 1, 0): 10,
            (0, 0, 2, 0): 10,
            (1, 0, 1, 1): 100,
            (2, 0, 2, 1): 10,
            (1, 1, 2, 0): 10,
            (2, 1, 1, 0): 10,
        }

    def empty_legs(self):
        return {
            (0, 0, 1, 0): 10,
            (0, 0, 2, 0): 30,
            (1, 0, 1, 1): 10,
            (2, 0, 2, 1): 10,
            (1, 1, 2, 0): 50,
            (2, 1, 1, 0): 10,
        }


if __name__ == "__main__":
    unittest.main()
