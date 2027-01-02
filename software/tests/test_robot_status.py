import json
import os
import time
import unittest
from pathlib import Path

from tests import _path
from mission import DISPATCHED, IN_TRANSIT
from robot_status import read_robot_status
from store import insert_delivery, transition_delivery
from tests.support import NOW, delivery, open_database


def snapshot_path(connection) -> Path:
    database = connection.execute("PRAGMA database_list").fetchone()[2]
    return Path(database).with_name(".telemetry.json")


def write_snapshot(connection, sample: dict, age_seconds: float = 0) -> None:
    path = snapshot_path(connection)
    path.write_text(json.dumps(sample), encoding="utf-8")
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


SAMPLE = {
    "hostname": "turtle",
    "position": {"x": 1.0, "y": 2.0, "yawRad": 0.3, "frameId": "map"},
    "velocity": {"linearMps": 0.1, "angularRadPerSec": 0.0},
    "batteryPercent": 80,
    "docked": False,
    "wheelsEnabled": True,
    "scansLive": True,
}


class TestRobotStatus(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_reports_disconnected_without_a_fresh_snapshot(self):
        status = read_robot_status(self.connection)
        self.assertFalse(status["connected"])
        self.assertIsNone(status["batteryPercent"])
        self.assertIsNone(status["position"])
        self.assertIsNone(status["activeMission"])

        write_snapshot(self.connection, SAMPLE, age_seconds=6)
        self.assertFalse(read_robot_status(self.connection)["connected"])

        path = snapshot_path(connection=self.connection)
        path.write_text("not-json", encoding="utf-8")
        self.assertFalse(read_robot_status(self.connection)["connected"])

        path.write_text(json.dumps({"hostname": "turtle"}), encoding="utf-8")
        self.assertFalse(read_robot_status(self.connection)["connected"])

    def test_reads_a_fresh_snapshot(self):
        write_snapshot(self.connection, SAMPLE)
        status = read_robot_status(self.connection)
        self.assertTrue(status["connected"])
        self.assertEqual(status["hostname"], "turtle")
        self.assertEqual(status["batteryPercent"], 80)
        self.assertEqual(status["position"]["frameId"], "map")
        self.assertTrue(status["scansLive"])
        self.assertIsNotNone(status["updatedAt"])

    def test_a_future_snapshot_is_ignored(self):
        write_snapshot(self.connection, SAMPLE, age_seconds=-30)
        self.assertFalse(read_robot_status(self.connection)["connected"])

    def test_active_mission_requires_exactly_one_row(self):
        first = insert_delivery(self.connection, delivery(), NOW)
        second = insert_delivery(self.connection, delivery(requesterId="user-2"), NOW)
        self.assertIsNone(read_robot_status(self.connection)["activeMission"])
        transition_delivery(self.connection, first["id"], "admin", DISPATCHED, NOW, enforce_owner=False)
        mission = read_robot_status(self.connection)["activeMission"]
        self.assertEqual(mission["id"], first["id"])
        self.assertEqual(mission["pickupName"], "Office 1")
        self.assertEqual(mission["status"], DISPATCHED)
        self.connection.execute(
            "UPDATE deliveries SET status = ? WHERE id = ?",
            (IN_TRANSIT, second["id"]),
        )
        self.connection.commit()
        self.assertIsNone(read_robot_status(self.connection)["activeMission"])

    def test_memory_database_has_no_snapshot_file(self):
        import sqlite3

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute(
            """
            CREATE TABLE deliveries (
                id TEXT, pickup_name TEXT, destination_name TEXT,
                status TEXT, created_at TEXT
            )
            """
        )
        status = read_robot_status(connection)
        self.assertFalse(status["connected"])
        self.assertIsNone(status["activeMission"])


if __name__ == "__main__":
    unittest.main()
