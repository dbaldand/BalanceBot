import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import _path
import store

_ISOLATED = Path(tempfile.mkdtemp()) / "import-deliveries.sqlite"
store.DEFAULT_DATABASE = _ISOLATED

import main  # noqa: E402
from fastapi.testclient import TestClient

from mission import DISPATCHED
from tests.support import NOW


PAYLOAD = {
    "pickupId": "recorded:Office 1",
    "destinationId": "recorded:Office 2",
    "liquid": "Water",
    "quantityMl": "250",
    "priority": "Normal",
    "deadline": "2027-06-01T12:00:00+00:00",
}


def station(station_id="recorded:Office 1", name="Office 1"):
    return {
        "id": station_id,
        "name": name,
        "x": 1.0,
        "y": 2.0,
        "yawRad": 0.1,
        "verified": True,
        "provenance": "recorded",
    }


class TestApi(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        database = Path(self.directory.name) / "deliveries.sqlite"
        self.client = TestClient(main.create_app(database=database, now=NOW))

    def login(self, username="admin"):
        response = self.client.post("/api/login", json={"username": username, "password": username})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["user"]

    def test_login_me_and_logout(self):
        self.assertEqual(self.client.post("/api/login", json={"username": "admin", "password": "nope"}).status_code, 401)
        self.assertEqual(self.client.get("/api/me").status_code, 401)
        user = self.login()
        self.assertEqual(user["username"], "admin")
        self.assertEqual(self.client.get("/api/me").json()["role"], "administrator")
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def test_robot_and_stations_require_a_signed_in_user(self):
        self.assertEqual(self.client.get("/api/robot").status_code, 401)
        self.login("delivery")
        robot = self.client.get("/api/robot")
        self.assertEqual(robot.status_code, 200)
        self.assertFalse(robot.json()["connected"])
        stations = self.client.get("/api/stations")
        self.assertEqual(len(stations.json()["stations"]), 7)
        edits = self.client.get("/api/station-edits")
        self.assertIsNone(edits.json()["edits"])

    def test_event_stream_requires_sign_in(self):
        self.assertEqual(self.client.get("/api/deliveries/events").status_code, 401)

    def test_delivery_user_cannot_edit_stations_or_dispatch(self):
        self.login("delivery")
        denied = self.client.put("/api/station-edits", json={"stations": []})
        self.assertEqual(denied.status_code, 403)
        created = self.client.post("/api/deliveries", json=PAYLOAD)
        self.assertEqual(created.status_code, 201, created.text)
        delivery_id = created.json()["id"]
        self.assertEqual(created.json()["requesterName"], "Ada")
        self.assertEqual(self.client.post(f"/api/deliveries/{delivery_id}/dispatch").status_code, 403)
        cancelled = self.client.post(f"/api/deliveries/{delivery_id}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "Cancelled")

    def test_administrator_mission_and_station_flow(self):
        self.login()
        saved = self.client.put("/api/station-edits", json={"stations": [station(), station("recorded:Office 2", "Office 2")]})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.get("/api/station-edits").json()["edits"]["stations"][0]["name"], "Office 1")
        invalid = self.client.put("/api/station-edits", json={"stations": "nope"})
        self.assertEqual(invalid.status_code, 422)

        created = self.client.post("/api/deliveries", json=PAYLOAD)
        self.assertEqual(created.status_code, 201, created.text)
        delivery_id = created.json()["id"]
        listed = self.client.get("/api/deliveries")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["requests"][0]["id"], delivery_id)
        self.assertIn("available", listed.json()["schedule"])

        blocked = self.client.put("/api/station-edits", json={"stations": [station()]})
        self.assertEqual(blocked.status_code, 409)

        dispatched = self.client.post(f"/api/deliveries/{delivery_id}/dispatch")
        self.assertEqual(dispatched.status_code, 200)
        self.assertEqual(dispatched.json()["status"], DISPATCHED)
        active_delete = self.client.delete(f"/api/deliveries/{delivery_id}")
        self.assertEqual(active_delete.status_code, 409)

        paused = self.client.post(f"/api/deliveries/{delivery_id}/pause", json={"reason": "waiting"})
        self.assertEqual(paused.status_code, 200)
        self.assertEqual(paused.json()["status"], "Paused")
        resumed = self.client.post(f"/api/deliveries/{delivery_id}/resume")
        self.assertEqual(resumed.json()["status"], DISPATCHED)

        missing_reason = self.client.post(f"/api/deliveries/{delivery_id}/fail", json={})
        self.assertEqual(missing_reason.status_code, 422)
        failed = self.client.post(f"/api/deliveries/{delivery_id}/fail", json={"reason": "blocked"})
        self.assertEqual(failed.json()["status"], "Failed")

        self.assertEqual(self.client.delete("/api/deliveries/missing").status_code, 404)
        removed = self.client.delete(f"/api/deliveries/{delivery_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json()["id"], delivery_id)

    def test_invalid_delivery_and_travel_measurement(self):
        self.login()
        rejected = self.client.post("/api/deliveries", json={})
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("pickupId", rejected.json()["errors"])

        early = self.client.post(
            f"/api/deliveries/{'0' * 8}/confirm-pickup"
        )
        self.assertEqual(early.status_code, 404)

        measurement = self.client.post(
            "/api/travel-measurements",
            json={
                "originId": "recorded:Office 1",
                "destinationId": "recorded:Office 2",
                "durationSeconds": 12,
                "distanceM": 3.5,
                "payloadStatus": "empty",
                "outcome": "succeeded",
                "measuredAt": "2026-12-10T10:00:00+00:00",
            },
        )
        self.assertEqual(measurement.status_code, 201, measurement.text)
        matrix = self.client.get("/api/travel-times")
        self.assertEqual(matrix.status_code, 200)
        self.assertGreater(len(matrix.json()["cells"]), 0)
        self.client.post("/api/logout")
        self.login("delivery")
        self.assertEqual(self.client.get("/api/travel-times").status_code, 403)
        self.assertEqual(self.client.post("/api/travel-measurements", json={}).status_code, 403)


class TestTelemetryBridge(unittest.TestCase):
    def test_writes_one_sample_and_stops_the_process(self):
        import telemetry_bridge

        class Process:
            def __init__(self):
                self.stdout = iter(["noise\n", json.dumps({"hostname": "turtle", "batteryPercent": 80}) + "\n"])
                self.terminated = False

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def terminate(self):
                self.terminated = True

        process = Process()
        target = Path(telemetry_bridge.__file__).with_name(".telemetry.json")
        with patch("sys.argv", ["telemetry_bridge.py", "ubuntu@robot", "--host-key-alias", "saved"]), patch(
            "telemetry_bridge.subprocess.Popen", return_value=process
        ) as popen:
            telemetry_bridge.main()
        command = popen.call_args.args[0]
        self.assertIn("ubuntu@robot", command)
        self.assertIn("HostKeyAlias=saved", command)
        self.assertTrue(process.terminated)
        self.assertFalse(target.exists())

    def test_invalid_json_still_terminates(self):
        import telemetry_bridge

        class Process:
            stdout = iter(["{not-json\n"])
            terminated = False

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def terminate(self):
                self.terminated = True

        process = Process()
        with patch("sys.argv", ["telemetry_bridge.py", "ubuntu@robot"]), patch(
            "telemetry_bridge.subprocess.Popen", return_value=process
        ):
            with self.assertRaises(json.JSONDecodeError):
                telemetry_bridge.main()
        self.assertTrue(process.terminated)

    def test_host_argument_is_required(self):
        import telemetry_bridge

        with patch("sys.argv", ["telemetry_bridge.py"]):
            with self.assertRaises(SystemExit):
                telemetry_bridge.main()


class TestScanRestamp(unittest.TestCase):
    def test_stamp_sec_combines_seconds_and_nanoseconds(self):
        import ast

        source = Path(__file__).resolve().parents[1] / "scripts" / "bb_scan_restamp.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "stamp_sec")
        namespace = {}
        exec(compile(ast.Module([function], type_ignores=[]), str(source), "exec"), namespace)

        class Stamp:
            sec = 3
            nanosec = 500_000_000

        self.assertEqual(namespace["stamp_sec"](Stamp()), 3.5)
        self.assertIn("does not command the robot", source.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
