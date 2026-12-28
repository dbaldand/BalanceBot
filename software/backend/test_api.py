import hashlib
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from auth import DELIVERY_USER_ID
from main import create_app
from proposal import propose_schedule
from scheduling.interface import MapPose, MeasuredTravelTime
from scheduling.queue import load_context
from station_edits import effective_stations
from stations import STATIONS_PATH, load_stations, station_id
from mission import AWAITING_LOADING, AWAITING_UNLOADING, DISPATCHED, MOVING_TO_PICKUP, PAUSED
from store import (
    RESTART_PAUSE_REASON,
    RESTART_RESUME_REASON,
    connect,
    insert_delivery,
    list_deliveries,
    transition_delivery,
)
from updates import current_version, publish, wait_for_change
from validation import validate_delivery

REQUESTER_A = DELIVERY_USER_ID


def login(client: TestClient, username: str = "delivery", password: str = "delivery") -> TestClient:
    response = client.post("/api/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client
REQUESTER_B = "22222222-2222-4222-8222-222222222222"


def valid_body(**overrides):
    body = {
        "requesterId": REQUESTER_A,
        "requesterName": "Ada",
        "pickupId": station_id("Office 1"),
        "destinationId": station_id("Office 6"),
        "liquid": "Ethanol",
        "quantityMl": 250,
        "priority": "Urgent",
        "deadline": "2099-01-01T09:00",
    }
    body.update(overrides)
    return body


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "deliveries.sqlite"
        self.app = create_app(self.database, STATIONS_PATH)
        self.client = login(TestClient(self.app))
        self.admin = login(TestClient(self.app), "admin", "admin")

    def tearDown(self):
        self.directory.cleanup()

    def test_stations_come_from_the_recorded_file(self):
        response = self.client.get("/api/stations")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["frameId"], "map")
        self.assertEqual(len(payload["stations"]), 7)
        office_1 = payload["stations"][0]
        self.assertEqual(office_1["id"], "recorded:Office 1")
        self.assertEqual(office_1["name"], "Office 1")
        self.assertAlmostEqual(office_1["x"], 1.124423)

    def test_saved_stations_are_shared_and_open_deliveries_block_deletion(self):
        recorded_hash = hashlib.sha1(STATIONS_PATH.read_bytes()).hexdigest()
        recorded = self.client.get("/api/stations").json()["stations"]
        catalog = [self._editor(station) for station in recorded]
        catalog[0] = self._editor(recorded[0], x=1.5, verified=False, provenance="edited")
        catalog.append(
            {
                "id": "added:lab",
                "name": "Lab",
                "x": 0.4,
                "y": 3.2,
                "yawRad": 0.2,
                "verified": False,
                "provenance": "added",
            }
        )
        saved = self.admin.put("/api/station-edits", json={"stations": catalog})
        self.assertEqual(saved.status_code, 200, saved.text)

        restarted = create_app(self.database, STATIONS_PATH)
        delivery = login(TestClient(restarted))
        administrator = login(TestClient(restarted), "admin", "admin")
        shared = delivery.get("/api/stations").json()
        self.assertEqual(administrator.get("/api/stations").json(), shared)
        self.assertEqual(shared["stations"][-1]["id"], "added:lab")
        self.assertAlmostEqual(shared["stations"][0]["x"], 1.5)

        office = self.client.post("/api/deliveries", json=valid_body(liquid="Sample")).json()
        connection = connect(self.database)
        try:
            context = load_context(connection, effective_stations(connection, load_stations(STATIONS_PATH)))
        finally:
            connection.close()
        pose = next(request.pickup_pose for request in context.requests if request.id == office["id"])
        self.assertAlmostEqual(pose.x, 1.5)

        lab = self.client.post(
            "/api/deliveries",
            json=valid_body(pickupId="added:lab", destinationId=station_id("Office 2"), liquid="Water"),
        )
        self.assertEqual(lab.status_code, 201, lab.text)
        self.assertEqual(lab.json()["pickupName"], "Lab")
        self.assertEqual(self.admin.post(f"/api/deliveries/{office['id']}/dispatch").status_code, 200)

        without_office = [station for station in catalog if station["id"] != station_id("Office 1")]
        blocked = administrator.put("/api/station-edits", json={"stations": without_office})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["message"], "Office 1 cannot be deleted while a delivery is still using it.")
        self.assertEqual(delivery.get("/api/station-edits").json()["edits"]["stations"][0]["id"], station_id("Office 1"))

        without_lab = [station for station in catalog if station["id"] != "added:lab"]
        still_blocked = administrator.put("/api/station-edits", json={"stations": without_lab})
        self.assertEqual(still_blocked.status_code, 409)
        self.client.post(f"/api/deliveries/{lab.json()['id']}/cancel", json={})
        removed = administrator.put("/api/station-edits", json={"stations": without_lab})
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertNotIn("added:lab", [station["id"] for station in delivery.get("/api/stations").json()["stations"]])
        self.assertEqual(hashlib.sha1(STATIONS_PATH.read_bytes()).hexdigest(), recorded_hash)

    def _editor(self, station, **overrides):
        body = {
            "id": station["id"],
            "name": station["name"],
            "x": station["x"],
            "y": station["y"],
            "yawRad": station["yawRad"],
            "verified": True,
            "provenance": "recorded",
        }
        body.update(overrides)
        return body

    def test_request_is_stored_with_id_timestamp_and_queued_status(self):
        created = self.client.post("/api/deliveries", json=valid_body())
        self.assertEqual(created.status_code, 201)
        record = created.json()
        self.assertEqual(record["status"], "Queued")
        self.assertEqual(record["requesterName"], "Ada")
        self.assertTrue(record["mine"])
        self.assertNotIn("requesterId", record)
        self.assertEqual(record["pickupName"], "Office 1")
        self.assertEqual(record["destinationName"], "Office 6")
        self.assertEqual(record["quantityMl"], 250)
        datetime.fromisoformat(record["createdAt"])
        self.assertTrue(record["id"])

        listed = self.client.get("/api/deliveries")
        self.assertEqual(listed.status_code, 200)
        saved = listed.json()["requests"][0]
        self.assertEqual(saved["id"], record["id"])
        self.assertTrue(saved["mine"])
        hidden = self.admin.get("/api/deliveries").json()["requests"][0]
        self.assertFalse(hidden["mine"])

    def test_server_rejects_invalid_requests(self):
        same_office = self.client.post(
            "/api/deliveries",
            json=valid_body(destinationId=station_id("Office 1"), quantityMl=0, deadline="2000-01-01T00:00"),
        )
        self.assertEqual(same_office.status_code, 422)
        errors = same_office.json()["errors"]
        self.assertEqual(errors["destinationId"], "Pickup and destination must be different offices.")
        self.assertIn("whole number", errors["quantity"])
        self.assertEqual(errors["deadline"], "Choose a deadline in the future.")

        unknown = self.client.post("/api/deliveries", json=valid_body(pickupId="added:local"))
        self.assertEqual(unknown.status_code, 422)
        self.assertEqual(unknown.json()["errors"]["pickupId"], "Choose a recorded office.")
        self.assertEqual(self.client.get("/api/deliveries").json()["requests"], [])

        anonymous = TestClient(self.app).post("/api/deliveries", json=valid_body())
        self.assertEqual(anonymous.status_code, 401)

    def test_users_can_cancel_only_their_own_queued_requests(self):
        created = self.client.post("/api/deliveries", json=valid_body()).json()
        other = self.admin.post(f"/api/deliveries/{created['id']}/cancel", json={})
        self.assertEqual(other.status_code, 403)
        self.assertEqual(self.client.get("/api/deliveries").json()["requests"][0]["status"], "Queued")

        cancelled = self.client.post(f"/api/deliveries/{created['id']}/cancel", json={})
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "Cancelled")
        self.assertTrue(cancelled.json()["mine"])

        again = self.client.post(f"/api/deliveries/{created['id']}/cancel", json={})
        self.assertEqual(again.status_code, 409)
        missing = self.client.post("/api/deliveries/missing/cancel", json={})
        self.assertEqual(missing.status_code, 404)

    def test_roles_separate_requests_from_administration(self):
        rejected = TestClient(self.app).post("/api/login", json={"username": "delivery", "password": "wrong"})
        self.assertEqual(rejected.status_code, 401)
        created = self.client.post("/api/deliveries", json=valid_body(liquid="Serum")).json()
        self.assertEqual(self.client.post(f"/api/deliveries/{created['id']}/dispatch").status_code, 403)
        self.assertEqual(self.client.put("/api/station-edits", json={"stations": []}).status_code, 403)
        saved = self.admin.put(
            "/api/station-edits",
            json={
                "stations": [
                    {
                        "id": "recorded:Office 1",
                        "name": "Office 1",
                        "x": 1.124423,
                        "y": 2.805858,
                        "yawRad": 0.379186,
                        "verified": True,
                        "provenance": "recorded",
                    },
                    {
                        "id": "recorded:Office 6",
                        "name": "Office 6",
                        "x": -7.923152,
                        "y": 24.216020,
                        "yawRad": 0.417437,
                        "verified": True,
                        "provenance": "recorded",
                    },
                ]
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.client.get("/api/station-edits").json()["edits"]["stations"][0]["name"], "Office 1")
        self.assertEqual(self.admin.post(f"/api/deliveries/{created['id']}/dispatch").status_code, 200)
        late = self.client.post(f"/api/deliveries/{created['id']}/cancel")
        self.assertEqual(late.status_code, 409)
        self.assertEqual(late.json()["message"], "You can only cancel a queued request.")
        self.assertEqual(self.client.post(f"/api/deliveries/{created['id']}/resume").status_code, 403)

    def test_simultaneous_submissions_are_all_stored(self):
        path = Path(self.directory.name) / "concurrent.sqlite"
        connect(path).close()
        barrier = threading.Barrier(6)
        errors: list[BaseException] = []

        def worker(index: int):
            barrier.wait()
            connection = connect(path)
            try:
                insert_delivery(
                    connection,
                    {
                        "requesterId": REQUESTER_A,
                        "requesterName": f"User {index}",
                        "pickupId": station_id("Office 1"),
                        "pickupName": "Office 1",
                        "destinationId": station_id("Office 2"),
                        "destinationName": "Office 2",
                        "liquid": "Water",
                        "quantityMl": 10 + index,
                        "priority": "Low",
                        "deadline": "2099-01-01T09:00",
                    },
                    datetime.now().astimezone(),
                )
            except BaseException as exc:
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        connection = connect(path)
        try:
            self.assertEqual(len(list_deliveries(connection)), 6)
        finally:
            connection.close()

    def test_an_existing_database_keeps_its_rows_when_requester_columns_are_added(self):
        path = Path(self.directory.name) / "legacy.sqlite"
        legacy = sqlite3.connect(path)
        legacy.execute(
            """
            CREATE TABLE deliveries (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                pickup_id TEXT NOT NULL,
                pickup_name TEXT NOT NULL,
                destination_id TEXT NOT NULL,
                destination_name TEXT NOT NULL,
                liquid TEXT NOT NULL,
                quantity_ml INTEGER NOT NULL,
                priority TEXT NOT NULL,
                deadline TEXT NOT NULL
            )
            """
        )
        legacy.execute(
            """
            INSERT INTO deliveries (
                id, created_at, status, pickup_id, pickup_name, destination_id, destination_name,
                liquid, quantity_ml, priority, deadline
            ) VALUES ('old', '2026-12-10T12:00:00+03:00', 'Queued', 'recorded:Office 1', 'Office 1',
                      'recorded:Office 2', 'Office 2', 'Water', 50, 'Low', '2099-01-01T09:00')
            """
        )
        legacy.commit()
        legacy.close()

        connection = connect(path)
        try:
            rows = list_deliveries(connection)
        finally:
            connection.close()
        self.assertEqual(rows[0]["id"], "old")
        self.assertEqual(rows[0]["requesterName"], "")
        self.assertEqual(rows[0]["status"], "Queued")
        self.assertEqual(
            rows[0]["transitions"],
            [{"from": None, "to": "Queued", "at": "2026-12-10T12:00:00+03:00", "reason": None}],
        )

    def test_queue_updates_wake_waiting_sessions(self):
        before = current_version()
        seen: list[int] = []

        def waiter():
            seen.append(wait_for_change(before, timeout=2))

        thread = threading.Thread(target=waiter)
        thread.start()
        publish()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertGreater(seen[0], before)

    def test_deadline_must_be_later_than_the_given_clock(self):
        stations = [{"id": "recorded:Office 1", "name": "Office 1"}, {"id": "recorded:Office 2", "name": "Office 2"}]
        now = datetime.fromisoformat("2026-12-10T18:00:00+03:00")
        delivery, errors = validate_delivery(
            valid_body(destinationId="recorded:Office 2", deadline="2026-12-10T17:00"),
            stations,
            now,
        )
        self.assertIsNone(delivery)
        self.assertEqual(errors["deadline"], "Choose a deadline in the future.")


class ConstantTravel:
    def lookup(self, origin, destination, payload=None):
        measured_at = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=3)))
        return MeasuredTravelTime(seconds=10, measured_at=measured_at, source="recorded-navigation-run")


class ScheduleApiTests(unittest.TestCase):
    def test_csv_eta_and_dynamic_reordering(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        now = datetime.fromisoformat("2026-12-24T12:00:00+03:00")
        client = login(TestClient(create_app(Path(directory.name) / "deliveries.sqlite", STATIONS_PATH, now=now)))
        first = client.post("/api/deliveries", json=valid_body()).json()
        entry = first["schedule"]["entries"][0]
        self.assertEqual(entry["pickupSeconds"], 0)
        self.assertEqual(entry["travelSeconds"], 371.290)
        self.assertEqual(entry["deliveryStatus"], "estimated")
        self.assertEqual(entry["estimatedDelivery"], (now + timedelta(seconds=371.29)).isoformat(timespec="seconds"))
        second = client.post("/api/deliveries", json=valid_body(destinationId=station_id("Office 2"))).json()
        entries = client.get("/api/deliveries").json()["schedule"]["entries"]
        self.assertEqual([e["requestId"] for e in entries], [second["id"], first["id"]])
        self.assertEqual(entries[1]["pickupSeconds"], 49.409)
        self.assertEqual(entries[1]["pickupStatus"], "estimated")
        self.assertEqual(entries[1]["estimatedDelivery"], (now + timedelta(seconds=470.108)).isoformat(timespec="seconds"))

    def test_submit_cancel_complete_and_delay_reschedule_without_moving_the_active_mission(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = Path(directory.name) / "deliveries.sqlite"
        now = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=3)))
        client = login(
            TestClient(
                create_app(
                    database,
                    STATIONS_PATH,
                    travel_times=ConstantTravel(),
                    robot_location=MapPose(0, 0, None, "map"),
                    now=now,
                )
            )
        )
        low = client.post(
            "/api/deliveries",
            json=valid_body(priority="Low", pickupId=station_id("Office 1"), destinationId=station_id("Office 2")),
        ).json()
        urgent = client.post(
            "/api/deliveries",
            json=valid_body(priority="Urgent", pickupId=station_id("Office 3"), destinationId=station_id("Office 4")),
        ).json()
        self.assertEqual(
            [entry["requestId"] for entry in urgent["schedule"]["entries"]],
            [urgent["id"], low["id"]],
        )
        self.assertEqual(urgent["schedule"]["entries"][0]["estimatedDelivery"], "2026-12-10T18:00:20+03:00")
        self.assertTrue(urgent["schedule"]["reasons"])

        connection = connect(database)
        try:
            moved, status, message = transition_delivery(connection, low["id"], REQUESTER_A, DISPATCHED, now)
            self.assertEqual(status, 200, message)
            blocked, blocked_status, blocked_message = transition_delivery(
                connection, urgent["id"], REQUESTER_A, DISPATCHED, now
            )
        finally:
            connection.close()
        self.assertEqual(moved["status"], DISPATCHED)
        self.assertIsNone(blocked)
        self.assertEqual(blocked_status, 409)
        self.assertEqual(blocked_message, "Another mission is already active.")
        protected = client.get("/api/deliveries").json()["schedule"]
        self.assertEqual([entry["requestId"] for entry in protected["entries"]], [low["id"], urgent["id"]])
        self.assertIn("not rescheduled", " ".join(protected["reasons"]))

        cancelled = client.post(f"/api/deliveries/{urgent['id']}/cancel", json={"requesterId": REQUESTER_A})
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual([entry["requestId"] for entry in cancelled.json()["schedule"]["entries"]], [low["id"]])


class MissionStateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "deliveries.sqlite"
        self.now = datetime(2026, 12, 10, 18, 0, tzinfo=timezone(timedelta(hours=3)))
        self.app = create_app(self.database, STATIONS_PATH, now=self.now)
        self.client = login(TestClient(self.app))
        self.admin = login(TestClient(self.app), "admin", "admin")

    def tearDown(self):
        self.directory.cleanup()

    def create(self):
        response = self.client.post("/api/deliveries", json=valid_body())
        self.assertEqual(response.status_code, 201)
        return response.json()

    def advance(self, delivery_id, target, minutes):
        connection = connect(self.database)
        try:
            return transition_delivery(
                connection,
                delivery_id,
                REQUESTER_A,
                target,
                self.now + timedelta(minutes=minutes),
            )
        finally:
            connection.close()

    def test_creation_records_the_queued_transition(self):
        created = self.create()
        self.assertEqual(created["status"], "Queued")
        self.assertEqual(
            created["transitions"],
            [{"from": None, "to": "Queued", "at": created["createdAt"], "reason": None}],
        )

    def test_confirmations_follow_the_loading_and_unloading_states(self):
        created = self.create()
        self.assertEqual(self.client.post(f"/api/deliveries/{created['id']}/confirm-pickup", json={"requesterId": REQUESTER_A}).status_code, 409)
        for target, minute in (
            (DISPATCHED, 1),
            (MOVING_TO_PICKUP, 2),
            (AWAITING_LOADING, 3),
        ):
            record, status, message = self.advance(created["id"], target, minute)
            self.assertEqual(status, 200, message)
            self.assertEqual(record["status"], target)

        other = self.admin.post(f"/api/deliveries/{created['id']}/confirm-pickup", json={})
        self.assertEqual(other.status_code, 403)
        loaded = self.client.post(
            f"/api/deliveries/{created['id']}/confirm-pickup",
            json={"requesterId": REQUESTER_A},
        )
        self.assertEqual(loaded.status_code, 200)
        self.assertEqual(loaded.json()["status"], "In Transit")
        self.assertIn(
            {"from": "Awaiting Loading", "to": "In Transit", "at": "2026-12-10T18:00:00+03:00", "reason": None},
            loaded.json()["transitions"],
        )

        early = self.client.post(
            f"/api/deliveries/{created['id']}/confirm-delivery",
            json={"requesterId": REQUESTER_A},
        )
        self.assertEqual(early.status_code, 409)
        arrived, status, message = self.advance(created["id"], AWAITING_UNLOADING, 4)
        self.assertEqual(status, 200, message)
        self.assertEqual(arrived["status"], AWAITING_UNLOADING)
        delivered = self.client.post(
            f"/api/deliveries/{created['id']}/confirm-delivery",
            json={"requesterId": REQUESTER_A},
        )
        self.assertEqual(delivered.status_code, 200)
        self.assertEqual(delivered.json()["status"], "Completed")
        self.assertIn(
            {"from": "Awaiting Unloading", "to": "Completed", "at": "2026-12-10T18:00:00+03:00", "reason": None},
            delivered.json()["transitions"],
        )

    def test_pause_resumes_only_to_the_interrupted_state(self):
        created = self.create()
        self.advance(created["id"], DISPATCHED, 1)
        paused, status, message = self.advance(created["id"], PAUSED, 2)
        self.assertEqual(status, 200, message)
        skipped, status, message = self.advance(created["id"], AWAITING_LOADING, 3)
        self.assertEqual(status, 409)
        self.assertEqual(message, "That status change is not allowed.")
        resumed, status, message = self.advance(created["id"], DISPATCHED, 4)
        self.assertEqual(status, 200, message)
        self.assertEqual(resumed["status"], DISPATCHED)
        self.assertEqual(paused["transitions"][-1]["from"], DISPATCHED)

    def test_dispatch_cannot_be_repeated_while_a_mission_is_active(self):
        first = self.create()
        second = self.client.post(
            "/api/deliveries",
            json=valid_body(pickupId=station_id("Office 2"), destinationId=station_id("Office 3"), liquid="Water"),
        ).json()
        dispatched = self.admin.post(f"/api/deliveries/{first['id']}/dispatch", json={})
        self.assertEqual(dispatched.status_code, 200)
        self.assertEqual(dispatched.json()["status"], "Dispatched")
        duplicate = self.admin.post(f"/api/deliveries/{first['id']}/dispatch", json={})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["message"], "This mission has already been dispatched.")
        blocked = self.admin.post(f"/api/deliveries/{second['id']}/dispatch", json={})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["message"], "Another mission is already active.")

    def test_pickup_and_delivery_confirmations_cannot_be_repeated(self):
        created = self.create()
        for target, minute in ((DISPATCHED, 1), (MOVING_TO_PICKUP, 2), (AWAITING_LOADING, 3)):
            self.advance(created["id"], target, minute)
        first = self.client.post(f"/api/deliveries/{created['id']}/confirm-pickup", json={"requesterId": REQUESTER_A})
        self.assertEqual(first.status_code, 200)
        duplicate = self.client.post(f"/api/deliveries/{created['id']}/confirm-pickup", json={"requesterId": REQUESTER_A})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.json()["message"], "Pickup has already been confirmed.")
        self.advance(created["id"], AWAITING_UNLOADING, 4)
        delivered = self.client.post(f"/api/deliveries/{created['id']}/confirm-delivery", json={"requesterId": REQUESTER_A})
        self.assertEqual(delivered.status_code, 200)
        again = self.client.post(f"/api/deliveries/{created['id']}/confirm-delivery", json={"requesterId": REQUESTER_A})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["message"], "Delivery has already been confirmed.")

    def test_failure_keeps_the_reason_and_pause_returns_to_the_same_state(self):
        created = self.create()
        self.admin.post(f"/api/deliveries/{created['id']}/dispatch", json={})
        blank = self.admin.post(f"/api/deliveries/{created['id']}/fail", json={"reason": "  "})
        self.assertEqual(blank.status_code, 422)
        self.assertEqual(blank.json()["errors"]["reason"], "Enter a failure reason.")
        paused = self.admin.post(
            f"/api/deliveries/{created['id']}/pause",
            json={"requesterId": REQUESTER_A, "reason": "Door blocked"},
        )
        self.assertEqual(paused.status_code, 200)
        self.assertEqual(paused.json()["status"], "Paused")
        self.assertEqual(paused.json()["resumesTo"], "Dispatched")
        self.assertFalse(paused.json()["resumeConfirmationRequired"])
        self.assertIn(
            {"from": "Dispatched", "to": "Paused", "at": "2026-12-10T18:00:00+03:00", "reason": "Door blocked"},
            paused.json()["transitions"],
        )
        resumed = self.admin.post(f"/api/deliveries/{created['id']}/resume", json={})
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.json()["status"], "Dispatched")
        failed = self.admin.post(
            f"/api/deliveries/{created['id']}/fail",
            json={"reason": "Spill detected"},
        )
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(failed.json()["status"], "Failed")
        self.assertIn(
            {"from": "Dispatched", "to": "Failed", "at": "2026-12-10T18:00:00+03:00", "reason": "Spill detected"},
            failed.json()["transitions"],
        )
        repeated = self.admin.post(f"/api/deliveries/{created['id']}/fail", json={"reason": "Spill detected"})
        self.assertEqual(repeated.status_code, 409)

    def test_restart_holds_the_interrupted_mission_for_operator_confirmation(self):
        created = self.create()
        waiting = self.client.post(
            "/api/deliveries",
            json=valid_body(pickupId=station_id("Office 2"), destinationId=station_id("Office 4"), liquid="Water"),
        ).json()
        self.advance(created["id"], DISPATCHED, 1)
        self.advance(created["id"], MOVING_TO_PICKUP, 2)
        restarted_at = self.now + timedelta(minutes=5)
        restarted = login(TestClient(create_app(self.database, STATIONS_PATH, now=restarted_at)))
        queue = restarted.get("/api/deliveries", params={"requesterId": REQUESTER_A}).json()["requests"]
        held = next(item for item in queue if item["id"] == created["id"])
        untouched = next(item for item in queue if item["id"] == waiting["id"])
        self.assertEqual(held["status"], "Paused")
        self.assertTrue(held["resumeConfirmationRequired"])
        self.assertEqual(held["resumesTo"], "Moving to Pickup")
        self.assertEqual(
            held["transitions"][-1],
            {
                "from": "Moving to Pickup",
                "to": "Paused",
                "at": "2026-12-10T18:05:00+03:00",
                "reason": RESTART_PAUSE_REASON,
            },
        )
        self.assertEqual(untouched["status"], "Queued")
        again = login(TestClient(create_app(self.database, STATIONS_PATH, now=self.now + timedelta(minutes=6))), "admin", "admin")
        second = next(
            item
            for item in again.get("/api/deliveries").json()["requests"]
            if item["id"] == created["id"]
        )
        self.assertEqual([item["to"] for item in second["transitions"]].count("Paused"), 1)
        resumed = again.post(f"/api/deliveries/{created['id']}/resume", json={"requesterId": REQUESTER_B})
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.json()["status"], "Moving to Pickup")
        self.assertFalse(resumed.json()["resumeConfirmationRequired"])
        self.assertIsNone(resumed.json()["resumesTo"])
        self.assertEqual(resumed.json()["transitions"][-1]["reason"], RESTART_RESUME_REASON)

    def test_robot_snapshot_expires(self):
        import os
        import json
        snapshot = self.database.with_name(".telemetry.json")
        snapshot.write_text(json.dumps(dict(hostname="test", batteryPercent=36, docked=True,
            position={"frameId": "odom"}, velocity=None, wheelsEnabled=True, scansLive=False)))
        live = self.client.get("/api/robot").json()
        self.assertTrue(live["connected"])
        self.assertEqual(live["batteryPercent"], 36)
        os.utime(snapshot, (1, 1))
        stale = self.client.get("/api/robot").json()
        self.assertFalse(stale["connected"])
        self.assertIsNone(stale["position"])

    def test_robot_status_reports_no_telemetry_and_the_real_active_mission(self):
        anonymous = TestClient(self.app).get("/api/robot")
        self.assertEqual(anonymous.status_code, 401)
        status = self.client.get("/api/robot")
        self.assertEqual(status.status_code, 200)
        body = status.json()
        self.assertFalse(body["connected"])
        self.assertIsNone(body["batteryPercent"])
        self.assertIsNone(body["position"])
        self.assertIsNone(body["velocity"])
        self.assertIsNone(body["updatedAt"])
        self.assertIsNone(body["activeMission"])

        created = self.client.post("/api/deliveries", json=valid_body(liquid="Sample")).json()
        self.assertEqual(self.admin.post(f"/api/deliveries/{created['id']}/dispatch").status_code, 200)
        mission = self.client.get("/api/robot").json()
        self.assertFalse(mission["connected"])
        self.assertIsNone(mission["position"])
        self.assertIsNone(mission["batteryPercent"])
        self.assertEqual(mission["activeMission"]["id"], created["id"])
        self.assertEqual(mission["activeMission"]["pickupName"], "Office 1")
        self.assertEqual(mission["activeMission"]["destinationName"], "Office 6")
        self.assertEqual(mission["activeMission"]["status"], "Dispatched")

    def test_admin_delete_protects_active_and_paused_orders(self):
        def create():
            return self.client.post("/api/deliveries", json=valid_body()).json()["id"]

        first, second = create(), create()
        url = f"/api/deliveries/{first}"
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertEqual(self.admin.post(url + "/dispatch").status_code, 200)
        self.assertEqual(self.admin.delete(url).status_code, 409)
        self.assertEqual(self.admin.post(url + "/pause", json={}).status_code, 200)
        self.assertEqual(self.admin.delete(url).status_code, 409)
        self.assertEqual(self.admin.delete(f"/api/deliveries/{second}").status_code, 200)
        self.assertEqual(self.admin.post(url + "/fail", json={"reason": "test"}).status_code, 200)
        self.assertEqual(self.admin.delete(url).json()["schedule"]["entries"], [])
        self.assertEqual(self.admin.delete(url).status_code, 404)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM delivery_transitions").fetchone()[0], 0)

    def test_stored_travel_times_are_directional_and_schedule_successful_runs_only(self):
        recorded_hash = hashlib.sha1(STATIONS_PATH.read_bytes()).hexdigest()
        self.assertEqual(self.client.get("/api/travel-times").status_code, 403)
        self.assertEqual(self.client.post("/api/travel-measurements", json={}).status_code, 403)
        matrix = self.admin.get("/api/travel-times")
        self.assertEqual(matrix.status_code, 200)
        self.assertEqual([office["name"] for office in matrix.json()["offices"]], [f"Office {index}" for index in range(1, 8)])
        data = matrix.json()["cells"]
        self.assertEqual(sum(cell["status"] == "measured" for cell in data), 6)
        self.assertEqual(sum(cell["status"] == "estimated" for cell in data), 78)
        self.assertEqual(sum(cell["seconds"] == 0 for cell in data), 14)

        loaded = self.admin.post(
            "/api/travel-measurements",
            json=self._measurement("Office 1", "Office 6", "loaded", 18.5, "succeeded"),
        )
        self.assertEqual(loaded.status_code, 201, loaded.text)
        self.assertEqual(loaded.json()["distanceM"], 8.0)
        self.admin.post("/api/travel-measurements", json=self._measurement("Office 6", "Office 1", "loaded", 40, "failed"))
        self.admin.post("/api/travel-measurements", json=self._measurement("Office 3", "Office 1", "loaded", 9, "succeeded"))
        self.admin.post(
            "/api/travel-measurements",
            json=self._measurement("Office 3", "Office 1", "empty", 12, "succeeded", "2026-12-10T17:00:00+03:00"),
        )
        self.admin.post(
            "/api/travel-measurements",
            json=self._measurement("Office 3", "Office 1", "empty", 11, "succeeded", "2026-12-10T17:30:00+03:00"),
        )

        cells = {
            (cell["originId"], cell["destinationId"], cell["payload"]): cell
            for cell in self.admin.get("/api/travel-times").json()["cells"]
        }
        self.assertEqual(cells[(station_id("Office 1"), station_id("Office 6"), "loaded")]["seconds"], 18.5)
        self.assertEqual(cells[(station_id("Office 6"), station_id("Office 1"), "loaded")]["seconds"], 371.29)
        self.assertEqual(cells[(station_id("Office 1"), station_id("Office 6"), "empty")]["seconds"], 371.29)
        self.assertEqual(cells[(station_id("Office 3"), station_id("Office 1"), "empty")]["seconds"], 11)
        self.assertEqual(cells[(station_id("Office 3"), station_id("Office 1"), "loaded")]["seconds"], 9)

        stations = load_stations(STATIONS_PATH)
        office_3 = next(station for station in stations["stations"] if station["name"] == "Office 3")
        robot = MapPose(office_3["x"], office_3["y"], office_3["yawRad"], stations["frameId"])
        created = self.client.post("/api/deliveries", json=valid_body(liquid="Sample"))
        self.assertEqual(created.json()["schedule"]["entries"][0]["travelSeconds"], 18.5)
        moment = datetime.fromisoformat("2026-12-10T18:00:00+03:00")
        connection = connect(self.database)
        try:
            scheduled = propose_schedule(connection, stations, robot_location=robot, now=moment)
        finally:
            connection.close()
        self.assertTrue(scheduled["available"], scheduled)
        self.assertEqual(scheduled["entries"][0]["requestId"], created.json()["id"])
        self.assertEqual(
            scheduled["entries"][0]["estimatedDelivery"],
            (moment + timedelta(seconds=29.5)).isoformat(timespec="seconds"),
        )
        self.assertEqual(hashlib.sha1(STATIONS_PATH.read_bytes()).hexdigest(), recorded_hash)

    def _measurement(self, origin, destination, payload, seconds, outcome, measured_at="2026-12-10T18:00:00+03:00"):
        return {
            "originId": station_id(origin),
            "destinationId": station_id(destination),
            "durationSeconds": seconds,
            "distanceM": 8.0,
            "payloadStatus": payload,
            "measuredAt": measured_at,
            "outcome": outcome,
        }


if __name__ == "__main__":
    unittest.main()
