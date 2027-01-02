import unittest

from tests import _path
from mission import COMPLETED, QUEUED
from station_edits import (
    deletion_block,
    effective_stations,
    read_station_edits,
    validate_station_edits,
    write_station_edits,
)
from store import insert_delivery
from tests.support import NOW, delivery, open_database

RECORDED = {
    "map": "original.yaml",
    "frameId": "map",
    "stations": [
        {"id": "recorded:Office 1", "name": "Office 1", "x": 1.0, "y": 2.0},
        {"id": "recorded:Office 2", "name": "Office 2", "x": 3.0, "y": 4.0},
    ],
}


def station(station_id="recorded:Office 1", name="Office 1", **overrides):
    item = {
        "id": station_id,
        "name": name,
        "x": 1.25,
        "y": 2.5,
        "yawRad": 0.4,
        "verified": True,
        "provenance": "recorded",
    }
    item.update(overrides)
    return item


class TestValidateStationEdits(unittest.TestCase):
    def test_accepts_a_station_and_fills_the_map_header(self):
        document, error = validate_station_edits({"stations": [station()]})
        self.assertIsNone(error)
        self.assertEqual(document["map"], "corridor_201a_doors_closed.yaml")
        self.assertEqual(document["frameId"], "map")
        self.assertEqual(document["stations"][0]["name"], "Office 1")
        self.assertNotIn("recorded", document["stations"][0])

    def test_keeps_a_recorded_pose_and_strips_the_name(self):
        document, error = validate_station_edits(
            {
                "stations": [
                    station(
                        name="  Lab  ",
                        recorded={"x": 1, "y": 2, "yawRad": 0},
                    )
                ]
            }
        )
        self.assertIsNone(error)
        saved = document["stations"][0]
        self.assertEqual(saved["name"], "Lab")
        self.assertEqual(saved["recorded"], {"x": 1.0, "y": 2.0, "yawRad": 0.0})

    def test_empty_list_is_valid(self):
        document, error = validate_station_edits({"stations": []})
        self.assertIsNone(error)
        self.assertEqual(document["stations"], [])

    def test_rejects_malformed_lists(self):
        for body in (None, {}, {"stations": "nope"}, {"stations": ["office"]}):
            document, error = validate_station_edits(body)
            self.assertIsNone(document)
            self.assertIn("not valid", error)

    def test_rejects_blank_names_duplicate_ids_and_bad_numbers(self):
        document, error = validate_station_edits({"stations": [station(name="   ")]})
        self.assertIsNone(document)
        self.assertIn("80 characters", error)

        document, error = validate_station_edits({"stations": [station(id="   ")]})
        self.assertIsNone(document)
        self.assertIn("not valid", error)

        document, error = validate_station_edits(
            {"stations": [station(), station(name="Office 2")]}
        )
        self.assertIn("unique", error)

        document, error = validate_station_edits(
            {"stations": [station(), station(station_id="other", name="Office 1")]}
        )
        self.assertIn("unique", error)

        for value in (True, float("nan"), "1"):
            document, error = validate_station_edits({"stations": [station(x=value)]})
            self.assertIsNone(document)
            self.assertIn("not valid", error)

    def test_rejects_bad_provenance_and_recorded_pose(self):
        document, error = validate_station_edits({"stations": [station(provenance="guessed")]})
        self.assertIsNone(document)
        document, error = validate_station_edits({"stations": [station(verified="yes")]})
        self.assertIsNone(document)
        document, error = validate_station_edits({"stations": [station(recorded="here")]})
        self.assertIsNone(document)
        document, error = validate_station_edits(
            {"stations": [station(recorded={"x": 1, "y": 2})]}
        )
        self.assertIsNone(document)


class TestStoredStationEdits(unittest.TestCase):
    def setUp(self):
        self.connection = open_database(self)

    def test_missing_edits_fall_back_to_the_recorded_catalog(self):
        self.assertIsNone(read_station_edits(self.connection))
        self.assertIs(effective_stations(self.connection, RECORDED), RECORDED)

    def test_write_replaces_the_single_document(self):
        first, _ = validate_station_edits({"stations": [station()]})
        second, _ = validate_station_edits({"stations": [station(name="Office 9", station_id="added:9")]})
        write_station_edits(self.connection, first)
        write_station_edits(self.connection, second)
        self.assertEqual(read_station_edits(self.connection), second)
        self.assertEqual(effective_stations(self.connection, RECORDED), second)

    def test_deletion_block_names_open_deliveries(self):
        insert_delivery(self.connection, delivery(), NOW)
        message = deletion_block(self.connection, RECORDED, {"recorded:Office 3"})
        self.assertEqual(
            message,
            "Office 1 and Office 2 cannot be deleted while a delivery is still using them.",
        )
        one = deletion_block(self.connection, RECORDED, {"recorded:Office 2"})
        self.assertEqual(one, "Office 1 cannot be deleted while a delivery is still using it.")
        self.assertIsNone(deletion_block(self.connection, RECORDED, {"recorded:Office 1", "recorded:Office 2"}))

    def test_completed_delivery_does_not_block_deletion(self):
        record = insert_delivery(self.connection, delivery(), NOW)
        self.connection.execute(
            "UPDATE deliveries SET status = ? WHERE id = ?",
            (COMPLETED, record["id"]),
        )
        self.connection.commit()
        self.assertIsNone(deletion_block(self.connection, RECORDED, set()))

    def test_unknown_station_id_uses_the_stored_delivery_name(self):
        record = insert_delivery(
            self.connection,
            delivery(pickupId="gone", pickupName="Closet"),
            NOW,
        )
        self.assertEqual(record["status"], QUEUED)
        message = deletion_block(self.connection, RECORDED, {"recorded:Office 2"})
        self.assertEqual(message, "Closet cannot be deleted while a delivery is still using it.")


if __name__ == "__main__":
    unittest.main()
