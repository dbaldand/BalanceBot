import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests import _path
import travel
from scheduling.interface import NO_TRAVEL_MEASUREMENTS, MapPose, MeasuredTravelTime
from stations import load_stations
from tests.support import open_database
from travel import (
    OUTCOMES,
    PAYLOADS,
    ROUTES,
    StoredTravelTimes,
    ensure_travel_schema,
    record_measurement,
    travel_matrix,
)


def measurement(**overrides):
    body = {
        "originId": "a",
        "destinationId": "b",
        "durationSeconds": 12.5,
        "distanceM": 3,
        "payloadStatus": "loaded",
        "outcome": "succeeded",
        "measuredAt": "2026-12-10T10:00:00+00:00",
    }
    body.update(overrides)
    return body


STATIONS = [
    {"id": "a", "name": "A", "x": 0.0, "y": 0.0, "yawRad": 0.0},
    {"id": "b", "name": "B", "x": 1.0, "y": 0.0, "yawRad": 0.2},
]
CATALOG = {"map": "other.yaml", "frameId": "map", "stations": STATIONS}


class TestRecordMeasurement(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_stores_a_succeeded_run(self):
        saved, error = record_measurement(self.connection, measurement(), STATIONS)
        self.assertIsNone(error)
        self.assertEqual(saved["originName"], "A")
        self.assertEqual(saved["durationSeconds"], 12.5)
        self.assertEqual(saved["payloadStatus"], "loaded")
        row = self.connection.execute("SELECT COUNT(*) AS count FROM travel_measurements").fetchone()
        self.assertEqual(row["count"], 1)

    def test_rejects_invalid_measurements(self):
        cases = [
            (None, "not valid"),
            (measurement(originId="missing"), "on the map"),
            (measurement(destinationId="a"), "different offices"),
            (measurement(durationSeconds=-1), "duration"),
            (measurement(durationSeconds=True), "duration"),
            (measurement(durationSeconds=float("nan")), "duration"),
            (measurement(distanceM=-0.1), "distance"),
            (measurement(payloadStatus="full"), "empty or loaded"),
            (measurement(outcome="stuck"), "succeeded, failed, or was cancelled"),
            (measurement(measuredAt=12), "when the run finished"),
            (measurement(measuredAt="yesterday"), "when the run finished"),
        ]
        for body, fragment in cases:
            saved, error = record_measurement(self.connection, body, STATIONS)
            self.assertIsNone(saved, body)
            self.assertIn(fragment, error)

    def test_zero_duration_and_known_enumerations_are_accepted(self):
        self.assertEqual(PAYLOADS, ("empty", "loaded"))
        self.assertEqual(OUTCOMES, ("succeeded", "failed", "cancelled"))
        saved, error = record_measurement(
            self.connection, measurement(durationSeconds=0, distanceM=0, outcome="cancelled"), STATIONS
        )
        self.assertIsNone(error)
        self.assertEqual(saved["durationSeconds"], 0.0)


class TestStoredTravelTimes(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_database_rows_override_and_failed_runs_are_ignored(self):
        record_measurement(self.connection, measurement(), STATIONS)
        record_measurement(self.connection, measurement(outcome="failed", durationSeconds=99), STATIONS)
        times = StoredTravelTimes(self.connection, CATALOG)
        leg = times.by_id("a", "b", "loaded")
        self.assertIsInstance(leg, MeasuredTravelTime)
        self.assertEqual(leg.seconds, 12.5)
        self.assertEqual(leg.status, "measured")
        self.assertTrue(leg.source.startswith("travel-measurement:"))
        self.assertEqual(times.by_id("a", "b", "empty"), NO_TRAVEL_MEASUREMENTS)

    def test_same_office_is_zero_and_lookup_matches_a_pose(self):
        record_measurement(self.connection, measurement(payloadStatus="empty"), STATIONS)
        times = StoredTravelTimes(self.connection, CATALOG)
        same = times.by_id("a", "a", "empty")
        self.assertEqual(same.seconds, 0)
        self.assertEqual(same.status, "same_office")
        origin = MapPose(0.0, 0.0, 0.0, "map")
        destination = MapPose(1.0, 0.0, 0.2, "map")
        self.assertEqual(times.lookup(origin, destination, "empty").seconds, 12.5)
        self.assertEqual(times.lookup(origin, destination, "loaded"), NO_TRAVEL_MEASUREMENTS)
        self.assertEqual(times.lookup(origin, destination, None), NO_TRAVEL_MEASUREMENTS)
        self.assertEqual(
            times.lookup(MapPose(0.0, 0.0, 0.0, "odom"), destination, "empty"),
            NO_TRAVEL_MEASUREMENTS,
        )
        self.assertEqual(
            times.lookup(origin, MapPose(5.0, 5.0, 0.0, "map"), "empty"),
            NO_TRAVEL_MEASUREMENTS,
        )

    def test_pose_match_tolerates_a_tenth_of_a_millimetre(self):
        record_measurement(self.connection, measurement(payloadStatus="empty"), STATIONS)
        times = StoredTravelTimes(self.connection, CATALOG)
        near = MapPose(1e-5, -1e-5, None, "map")
        far = MapPose(1e-3, 0.0, None, "map")
        self.assertEqual(times.lookup(near, MapPose(1.0, 0.0, None, "map"), "empty").seconds, 12.5)
        self.assertEqual(times.lookup(far, MapPose(1.0, 0.0, None, "map"), "empty"), NO_TRAVEL_MEASUREMENTS)

    def test_matrix_lists_every_office_pair_and_payload(self):
        record_measurement(self.connection, measurement(), STATIONS)
        matrix = travel_matrix(self.connection, CATALOG)
        self.assertEqual([office["id"] for office in matrix["offices"]], ["a", "b"])
        self.assertEqual(len(matrix["cells"]), 8)
        loaded = next(
            cell
            for cell in matrix["cells"]
            if cell["originId"] == "a" and cell["destinationId"] == "b" and cell["payload"] == "loaded"
        )
        self.assertEqual(loaded["seconds"], 12.5)
        self.assertEqual(loaded["status"], "measured")
        self.assertEqual(loaded["measuredAt"], datetime.fromisoformat("2026-12-10T10:00:00+00:00").isoformat())
        missing = next(cell for cell in matrix["cells"] if cell["payload"] == "empty" and cell["originId"] == "a" and cell["destinationId"] == "b")
        self.assertEqual(missing["status"], "unavailable")
        self.assertIsNone(missing["seconds"])

    def test_recorded_corridor_routes_are_loaded(self):
        self.assertGreater(len(ROUTES), 0)
        origin_id, destination_id = next(iter(ROUTES))
        times = StoredTravelTimes(self.connection, load_stations())
        leg = times.by_id(origin_id, destination_id, "loaded")
        self.assertEqual(leg.seconds, ROUTES[(origin_id, destination_id)])
        self.assertIn(leg.status, {"measured", "estimated"})

    def test_invalid_route_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "skipped.csv").write_text(
                "origin_office,destination_office,duration_seconds,nav2_status\n1,2,5,FAILED\n",
                encoding="utf-8",
            )
            (path / "same.csv").write_text(
                "origin_office,destination_office,duration_seconds\n1,1,5\n",
                encoding="utf-8",
            )
            (path / "duplicate.csv").write_text(
                "origin_office,destination_office,duration_seconds\n1,2,5\n1,2,6\n",
                encoding="utf-8",
            )
            (path / "infinite.csv").write_text(
                "origin_office,destination_office,duration_seconds\n1,2,nan\n",
                encoding="utf-8",
            )
            original = travel.DATA
            travel.DATA = path
            try:
                self.assertEqual(travel._read_routes("skipped.csv"), {})
                for name in ("same.csv", "duplicate.csv", "infinite.csv"):
                    with self.assertRaises(ValueError):
                        travel._read_routes(name)
            finally:
                travel.DATA = original


class TestSchema(unittest.TestCase):
    def test_ensure_travel_schema_is_idempotent(self):
        connection = open_database(self)
        ensure_travel_schema(connection)
        ensure_travel_schema(connection)
        self.assertIsNotNone(
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name = 'travel_measurements'"
            ).fetchone()
        )


if __name__ == "__main__":
    unittest.main()
