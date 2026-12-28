import json
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from mission import ACTIVE_STATES


def read_robot_status(connection: sqlite3.Connection) -> dict:
    status = dict(connected=False, batteryPercent=None, position=None, velocity=None,
                  activeMission=_active_mission(connection), updatedAt=None,
                  hostname=None, docked=None, wheelsEnabled=None, scansLive=None)
    database = connection.execute("PRAGMA database_list").fetchone()[2]
    if not database:
        return status
    snapshot = Path(database).with_name(".telemetry.json")
    try:
        with snapshot.open() as stream:
            stamp = os.fstat(stream.fileno()).st_mtime
            if not 0 <= time.time() - stamp < 5:
                return status
            sample = json.load(stream)
        keys = ("hostname", "position", "velocity", "batteryPercent", "docked", "wheelsEnabled", "scansLive")
        status.update({key: sample[key] for key in keys})
    except (OSError, ValueError, TypeError, KeyError):
        return status
    status.update(connected=True, updatedAt=datetime.fromtimestamp(stamp, timezone.utc).isoformat())
    return status


def _active_mission(connection: sqlite3.Connection) -> dict | None:
    placeholders = ", ".join("?" for _ in ACTIVE_STATES)
    rows = connection.execute(
        f"""
        SELECT id, pickup_name, destination_name, status
        FROM deliveries
        WHERE status IN ({placeholders})
        ORDER BY created_at ASC, id ASC
        """,
        tuple(sorted(ACTIVE_STATES)),
    ).fetchall()
    if len(rows) != 1:
        return None
    row = rows[0]
    return {
        "id": row["id"],
        "pickupName": row["pickup_name"],
        "destinationName": row["destination_name"],
        "status": row["status"],
    }
