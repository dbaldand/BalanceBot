import unittest
from tests import _path
from datetime import datetime, timedelta, timezone

import scheduling.baselines as sched
from scheduling.custom import CUSTOM, EXHAUSTIVE_LIMIT
from scheduling.interface import (
    MapPose,
    MeasuredTravelTime,
    NO_COMPLETION_ESTIMATE,
    NO_ROBOT_LOCATION,
    NO_TRAVEL_MEASUREMENTS,
    QueuedRequest,
    SchedulingContext,
    Unavailable,
)


class FakeTravelTimes:
    """Stub implementing TravelTimeSource.lookup(origin, destination, payload)."""

    def __init__(self, matrix=None):
        # Keys: (origin.x, origin.y, dest.x, dest.y, payload) -> MeasuredTravelTime | Unavailable
        self.matrix = matrix or {}

    def lookup(
        self,
        origin: MapPose,
        destination: MapPose,
        payload: str | None = None,
    ) -> MeasuredTravelTime | Unavailable:
        key = (origin.x, origin.y, destination.x, destination.y, payload)
        return self.matrix.get(key, NO_TRAVEL_MEASUREMENTS)


def _pose(x: float, y: float, frame_id: str = "map", yaw_rad: float | None = 0.0) -> MapPose:
    return MapPose(x=x, y=y, yaw_rad=yaw_rad, frame_id=frame_id)


def _measured(seconds: float, status: str = "measured", source: str = "test-run") -> MeasuredTravelTime:
    return MeasuredTravelTime(
        seconds=seconds,
        measured_at=datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc),
        source=source,
        status=status,
    )


def _request(
    req_id: str,
    created_at: datetime,
    deadline: datetime,
    priority: str = "Normal",
    pickup_pose: MapPose | None = None,
    destination_pose: MapPose | None = None,
) -> QueuedRequest:
    return QueuedRequest(
        id=req_id,
        created_at=created_at,
        requester_name="Ada",
        pickup_id=f"pickup-{req_id}",
        pickup_name=f"Office P-{req_id}",
        pickup_pose=pickup_pose,
        destination_id=f"dest-{req_id}",
        destination_name=f"Office D-{req_id}",
        destination_pose=destination_pose,
        priority=priority,
        deadline=deadline,
        liquid="water",
        quantity_ml=250,
    )


class TestScheduling(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        self.robot_pose = _pose(0.0, 0.0)

        self.p1 = _pose(3.0, 4.0)  # distance 5.0 from origin
        self.d1 = _pose(6.0, 8.0)
        self.p2 = _pose(1.0, 0.0)  # distance 1.0 from origin
        self.d2 = _pose(2.0, 0.0)

        self.req1 = _request(
            "req-1",
            created_at=self.now - timedelta(minutes=10),
            deadline=self.now + timedelta(minutes=60),
            priority="Normal",
            pickup_pose=self.p1,
            destination_pose=self.d1,
        )
        self.req2 = _request(
            "req-2",
            created_at=self.now - timedelta(minutes=5),
            deadline=self.now + timedelta(minutes=20),
            priority="High",
            pickup_pose=self.p2,
            destination_pose=self.d2,
        )
        self.req0_tie = _request(
            "req-0",
            created_at=self.req1.created_at,
            deadline=self.req1.deadline,
            priority="Normal",
            pickup_pose=self.p1,
            destination_pose=self.d1,
        )

    def _ctx(
        self,
        requests=(),
        robot_location=None,
        travel_times=None,
        active_request_id: str | None = None,
    ) -> SchedulingContext:
        return SchedulingContext(
            requests=tuple(requests),
            robot_location=self.robot_pose if robot_location is None else robot_location,
            travel_times=travel_times or FakeTravelTimes(),
            now=self.now,
            active_request_id=active_request_id,
        )

    # --- Dispatch & Validation ---

    def test_unknown_algorithm_raises_value_error(self):
        with self.assertRaises(ValueError):
            sched.schedule(self._ctx([self.req1]), "unknown_algo")

    def test_custom_algorithm_is_dispatched(self):
        """The dispatcher should route CUSTOM requests to the custom scheduler."""

        travel_times = FakeTravelTimes({
            (0.0, 0.0, 3.0, 4.0, "empty"): _measured(25.0),
            (3.0, 4.0, 6.0, 8.0, "loaded"): _measured(30.0),
        })

        ctx = self._ctx([self.req1], travel_times=travel_times)

        result = sched.schedule(ctx, CUSTOM)

        self.assertTrue(result.available, msg=result.reason)
        self.assertEqual(result.algorithm, CUSTOM)
        self.assertEqual(
            [entry.request_id for entry in result.entries],
            ["req-1"],
        )

    # --- FIFO, EDF, Nearest Pickup Ordering ---

    def test_fifo_ordering_and_id_tiebreaker(self):
        ctx = self._ctx([self.req2, self.req1, self.req0_tie])
        result = sched.schedule(ctx, sched.FIFO)

        self.assertTrue(result.available)
        self.assertIsNone(result.reason)
        self.assertEqual([e.request_id for e in result.entries], ["req-0", "req-1", "req-2"])
        self.assertEqual([e.position for e in result.entries], [1, 2, 3])

    def test_edf_ordering_and_tiebreakers(self):
        ctx = self._ctx([self.req1, self.req2, self.req0_tie])
        result = sched.schedule(ctx, sched.EDF)

        self.assertTrue(result.available)
        self.assertEqual([e.request_id for e in result.entries], ["req-2", "req-0", "req-1"])

    def test_nearest_pickup_ordering_and_distances(self):
        ctx = self._ctx([self.req1, self.req2, self.req0_tie])
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertTrue(result.available)
        self.assertEqual([e.request_id for e in result.entries], ["req-2", "req-0", "req-1"])
        self.assertAlmostEqual(result.entries[0].straight_line_pickup_distance_m, 1.0)
        self.assertAlmostEqual(result.entries[1].straight_line_pickup_distance_m, 5.0)
        self.assertAlmostEqual(result.entries[2].straight_line_pickup_distance_m, 5.0)

    def test_nearest_pickup_empty_requests_ignores_missing_location(self):
        ctx = self._ctx([], robot_location=NO_ROBOT_LOCATION)
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertTrue(result.available)
        self.assertEqual(result.entries, ())

    def test_nearest_pickup_unavailable_without_robot_location(self):
        ctx = self._ctx([self.req1], robot_location=NO_ROBOT_LOCATION)
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertFalse(result.available)
        self.assertIn("robot location", result.reason.lower())
        self.assertEqual(result.entries, ())

    def test_nearest_pickup_unavailable_when_pickup_pose_missing(self):
        missing_pose_req = _request("req-missing", self.now, self.now + timedelta(minutes=10), pickup_pose=None)
        ctx = self._ctx([self.req1, missing_pose_req])
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertFalse(result.available)
        self.assertIn("no recorded pickup pose", result.reason.lower())

    def test_nearest_pickup_unavailable_when_frame_mismatch(self):
        odom_req = _request(
            "req-odom",
            self.now,
            self.now + timedelta(minutes=10),
            pickup_pose=_pose(1.0, 1.0, frame_id="odom"),
            destination_pose=self.d1,
        )
        ctx = self._ctx([odom_req])
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertFalse(result.available)
        self.assertIn("map frame", result.reason.lower())

    # --- Travel Time Chaining & Provenance ---

    def test_travel_time_chaining_across_multiple_requests(self):
        tt = FakeTravelTimes({
            (0.0, 0.0, 1.0, 0.0, "empty"): _measured(10.0, source="m1"),
            (1.0, 0.0, 2.0, 0.0, "loaded"): _measured(20.0, source="m2"),
            (2.0, 0.0, 3.0, 4.0, "empty"): _measured(15.0, source="m3"),
            (3.0, 4.0, 6.0, 8.0, "loaded"): _measured(25.0, source="m4"),
        })
        ctx = self._ctx([self.req2, self.req1], travel_times=tt)
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertEqual(result.entries[0].travel_time.seconds, 30.0)
        self.assertEqual(result.entries[0].travel_time.source, "m1; m2")
        self.assertEqual(result.entries[0].estimated_completion, self.now + timedelta(seconds=30.0))

        self.assertEqual(result.entries[1].travel_time.seconds, 40.0)
        self.assertEqual(result.entries[1].travel_time.source, "m3; m4")
        self.assertEqual(result.entries[1].estimated_completion, self.now + timedelta(seconds=70.0))

    def test_missing_travel_time_stops_subsequent_estimates(self):
        tt = FakeTravelTimes({
            (0.0, 0.0, 1.0, 0.0, "empty"): _measured(10.0),
            (1.0, 0.0, 2.0, 0.0, "loaded"): _measured(20.0),
        })
        ctx = self._ctx([self.req2, self.req1], travel_times=tt)
        result = sched.schedule(ctx, sched.NEAREST_PICKUP)

        self.assertIsInstance(result.entries[0].travel_time, MeasuredTravelTime)
        self.assertEqual(result.entries[1].travel_time, NO_TRAVEL_MEASUREMENTS)
        self.assertEqual(result.entries[1].estimated_completion, NO_COMPLETION_ESTIMATE)

    def test_frame_mismatch_in_fifo_returns_none_distance_and_no_travel(self):
        odom_req = _request(
            "req-frame",
            self.now,
            self.now + timedelta(minutes=10),
            pickup_pose=_pose(1.0, 1.0, frame_id="odom"),
            destination_pose=self.d1,
        )
        ctx = self._ctx([odom_req])
        result = sched.schedule(ctx, sched.FIFO)

        entry = result.entries[0]
        self.assertIsNone(entry.straight_line_pickup_distance_m)
        self.assertEqual(entry.travel_time, NO_TRAVEL_MEASUREMENTS)
        self.assertEqual(entry.estimated_completion, NO_COMPLETION_ESTIMATE)

    # --- Custom Schedule Integration ---

    def test_custom_schedule_unavailable_when_active_request_missing(self):
        ctx = self._ctx([self.req1], active_request_id="does-not-exist")
        result = sched.schedule(ctx, CUSTOM)

        self.assertFalse(result.available)
        self.assertEqual(result.algorithm, CUSTOM)
        self.assertIn("active mission", result.reason.lower())

    def test_custom_schedule_unavailable_for_unrecognized_priority(self):
        bad_req = _request(
            "req-bad-prio",
            self.now,
            self.now + timedelta(minutes=10),
            priority="Critical",  # not in PRIORITY_RANK
            pickup_pose=self.p1,
            destination_pose=self.d1,
        )
        ctx = self._ctx([bad_req])
        result = sched.schedule(ctx, CUSTOM)

        self.assertFalse(result.available)
        self.assertIn("unrecognized priority", result.reason.lower())

    def test_custom_schedule_pins_active_request_first(self):
        # req1 is active (must stay first even though req2 has higher priority and earlier deadline)
        tt = FakeTravelTimes({
            (0.0, 0.0, 3.0, 4.0, "empty"): _measured(10.0),
            (3.0, 4.0, 6.0, 8.0, "loaded"): _measured(15.0),
            (6.0, 8.0, 1.0, 0.0, "empty"): _measured(12.0),
            (1.0, 0.0, 2.0, 0.0, "loaded"): _measured(8.0),
            (2.0, 0.0, 3.0, 4.0, "empty"): _measured(10.0),
        })
        ctx = self._ctx([self.req2, self.req1], travel_times=tt, active_request_id="req-1")
        result = sched.schedule(ctx, CUSTOM)

        self.assertTrue(result.available)
        self.assertEqual([e.request_id for e in result.entries], ["req-1", "req-2"])
        self.assertIn("Active mission stays first", result.entries[0].reason)
        self.assertEqual(result.entries[0].pickup_status, "measured")
        self.assertEqual(result.entries[0].delivery_status, "measured")

    def test_custom_schedule_bounded_insertion_for_more_than_exhaustive_limit(self):
        count = EXHAUSTIVE_LIMIT + 1  # 9 movable requests triggers bounded insertion
        pose = _pose(1.0, 0.0)
        dest = _pose(2.0, 0.0)
        requests = [
            _request(
                f"req-{i}",
                created_at=self.now - timedelta(minutes=i),
                deadline=self.now + timedelta(minutes=30 + i),
                priority="Normal",
                pickup_pose=pose,
                destination_pose=dest,
            )
            for i in range(count)
        ]
        tt = FakeTravelTimes({
            (0.0, 0.0, 1.0, 0.0, "empty"): _measured(5.0),
            (1.0, 0.0, 2.0, 0.0, "loaded"): _measured(5.0),
            (2.0, 0.0, 1.0, 0.0, "empty"): _measured(5.0),
        })
        ctx = self._ctx(requests, travel_times=tt)
        result = sched.schedule(ctx, CUSTOM)

        self.assertTrue(result.available)
        self.assertEqual(len(result.entries), count)
        self.assertTrue(any("Bounded insertion search" in r for r in result.reasons))

    def test_fifo_and_edf_allow_an_empty_queue_without_a_robot_location(self):
        ctx = self._ctx([], robot_location=NO_ROBOT_LOCATION)
        for algorithm in (sched.FIFO, sched.EDF):
            result = sched.schedule(ctx, algorithm)
            self.assertTrue(result.available)
            self.assertEqual(result.entries, ())

    def test_custom_schedule_empty_queue_explains_itself(self):
        result = sched.schedule(self._ctx([]), CUSTOM)
        self.assertTrue(result.available)
        self.assertIn("No queued requests", result.reasons[0])

    def test_custom_schedule_reports_a_missing_pose_as_insufficient_data(self):
        missing = _request("req-missing", self.now, self.now + timedelta(minutes=10), pickup_pose=None)
        result = sched.schedule(self._ctx([missing]), CUSTOM)
        self.assertFalse(result.available)
        self.assertIn("Insufficient data", result.reason)

    def test_custom_schedule_prefers_the_higher_priority_when_travel_is_equal(self):
        pose = _pose(1.0, 0.0)
        destination = _pose(2.0, 0.0)
        normal = _request(
            "req-normal",
            self.now,
            self.now + timedelta(hours=5),
            priority="Normal",
            pickup_pose=pose,
            destination_pose=destination,
        )
        urgent = _request(
            "req-urgent",
            self.now,
            self.now + timedelta(hours=5),
            priority="Urgent",
            pickup_pose=pose,
            destination_pose=destination,
        )
        travel = FakeTravelTimes({
            (0.0, 0.0, 1.0, 0.0, "empty"): _measured(5.0),
            (1.0, 0.0, 2.0, 0.0, "loaded"): _measured(5.0),
            (2.0, 0.0, 1.0, 0.0, "empty"): _measured(5.0),
        })
        result = sched.schedule(self._ctx([normal, urgent], travel_times=travel), CUSTOM)
        self.assertTrue(result.available)
        self.assertEqual(result.entries[0].request_id, "req-urgent")
        self.assertTrue(any(reason.startswith("Chosen for priority") for reason in result.reasons))


if __name__ == "__main__":
    unittest.main()