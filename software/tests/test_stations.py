import json
import tempfile
import unittest
from pathlib import Path

from tests import _path
from stations import STATIONS_PATH, load_stations, station_id


class TestStations(unittest.TestCase):
    def test_station_id_is_stable(self):
        self.assertEqual(station_id("Office 1"), "recorded:Office 1")

    def test_load_stations_reads_the_recorded_catalog(self):
        catalog = load_stations()
        self.assertEqual(catalog["map"], "corridor_201a_doors_closed.yaml")
        self.assertEqual(catalog["frameId"], "map")
        self.assertEqual(len(catalog["stations"]), 7)
        office = catalog["stations"][0]
        self.assertEqual(office["id"], "recorded:Office 1")
        self.assertEqual(office["name"], "Office 1")
        self.assertEqual(set(office), {"id", "name", "x", "y", "yawRad"})
        self.assertEqual(STATIONS_PATH.name, "stations.json")

    def test_load_stations_accepts_an_explicit_path(self):
        document = {
            "map": "custom.yaml",
            "frame_id": "odom",
            "stations": [
                {
                    "name": "Lab",
                    "position": {"x": 1.5, "y": -2.25},
                    "yaw_rad": 0.5,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stations.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            catalog = load_stations(path)
        self.assertEqual(catalog["map"], "custom.yaml")
        self.assertEqual(catalog["frameId"], "odom")
        self.assertEqual(catalog["stations"][0]["id"], "recorded:Lab")
        self.assertEqual(catalog["stations"][0]["x"], 1.5)
        self.assertEqual(catalog["stations"][0]["yawRad"], 0.5)


if __name__ == "__main__":
    unittest.main()
