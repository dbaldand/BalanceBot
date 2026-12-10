import sqlite3

from mission import ACTIVE_STATES


def read_robot_status(connection: sqlite3.Connection) -> dict:
    """Robot telemetry is not connected. Mission state comes from stored deliveries."""
    return {
        "connected": False,
        "batteryPercent": None,
        "position": None,
        "velocity": None,
        "activeMission": _active_mission(connection),
        "updatedAt": None,
    }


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
