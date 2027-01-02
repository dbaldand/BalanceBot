import tempfile
from datetime import datetime, timezone
from pathlib import Path

from tests import _path  # noqa: F401
from store import connect

NOW = datetime(2027, 1, 2, 12, 0, 0, tzinfo=timezone.utc)


def open_database(test_case):
    directory = tempfile.TemporaryDirectory()
    test_case.addCleanup(directory.cleanup)
    connection = connect(Path(directory.name) / "deliveries.sqlite")
    test_case.addCleanup(connection.close)
    return connection


def delivery(**overrides) -> dict:
    record = {
        "pickupId": "recorded:Office 1",
        "pickupName": "Office 1",
        "destinationId": "recorded:Office 2",
        "destinationName": "Office 2",
        "liquid": "Water",
        "quantityMl": 250,
        "priority": "Normal",
        "deadline": "2027-06-01T12:00:00+00:00",
        "requesterId": "user-1",
        "requesterName": "Ada",
    }
    record.update(overrides)
    return record


def station_catalog() -> dict:
    return {
        "map": "corridor_201a_doors_closed.yaml",
        "frameId": "map",
        "stations": [
            {"id": "recorded:Office 1", "name": "Office 1", "x": 1.0, "y": 2.0, "yawRad": 0.1},
            {"id": "recorded:Office 2", "name": "Office 2", "x": 3.0, "y": 4.0, "yawRad": 0.2},
        ],
    }
