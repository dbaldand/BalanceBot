import json
import math
import sqlite3

from mission import ACTIVE_STATES, QUEUED

MAX_NAME_LENGTH = 80
_PROVENANCE = frozenset({"recorded", "added", "edited"})
_OPEN_STATUSES = (QUEUED, *tuple(sorted(ACTIVE_STATES)))


def read_station_edits(connection: sqlite3.Connection) -> dict | None:
    row = connection.execute("SELECT document FROM station_edits WHERE id = 1").fetchone()
    if row is None:
        return None
    return json.loads(row["document"])


def effective_stations(connection: sqlite3.Connection, recorded: dict) -> dict:
    saved = read_station_edits(connection)
    if saved is None:
        return recorded
    return saved


def deletion_block(connection: sqlite3.Connection, recorded: dict, new_ids: set[str]) -> str | None:
    current = effective_stations(connection, recorded)
    names = {station["id"]: station["name"] for station in current["stations"]}
    placeholders = ", ".join("?" for _ in _OPEN_STATUSES)
    rows = connection.execute(
        f"""
        SELECT pickup_id, pickup_name, destination_id, destination_name
        FROM deliveries
        WHERE status IN ({placeholders})
        """,
        _OPEN_STATUSES,
    ).fetchall()
    blocked: dict[str, str] = {}
    for row in rows:
        for station_id, fallback in (
            (row["pickup_id"], row["pickup_name"]),
            (row["destination_id"], row["destination_name"]),
        ):
            if station_id not in new_ids:
                blocked[station_id] = names.get(station_id) or fallback or station_id
    if not blocked:
        return None
    ordered = [blocked[station_id] for station_id in sorted(blocked)]
    if len(ordered) == 1:
        return f"{ordered[0]} cannot be deleted while a delivery is still using it."
    return f"{', '.join(ordered[:-1])} and {ordered[-1]} cannot be deleted while a delivery is still using them."


def write_station_edits(connection: sqlite3.Connection, document: dict) -> dict:
    connection.execute(
        """
        INSERT INTO station_edits (id, document) VALUES (1, ?)
        ON CONFLICT(id) DO UPDATE SET document = excluded.document
        """,
        (json.dumps(document, separators=(",", ":")),),
    )
    connection.commit()
    return document


def validate_station_edits(body: object) -> tuple[dict | None, str | None]:
    if not isinstance(body, dict) or not isinstance(body.get("stations"), list):
        return None, "The station list is not valid."
    stations = []
    names: set[str] = set()
    ids: set[str] = set()
    for item in body["stations"]:
        station, error = _station(item)
        if error is not None or station is None:
            return None, error or "The station list is not valid."
        if station["name"] in names or station["id"] in ids:
            return None, "Station names and ids need to be unique."
        names.add(station["name"])
        ids.add(station["id"])
        stations.append(station)
    return {"map": "corridor_201a_doors_closed.yaml", "frameId": "map", "stations": stations}, None


def _station(item: object) -> tuple[dict | None, str | None]:
    if not isinstance(item, dict):
        return None, "The station list is not valid."
    station_id = item.get("id")
    name = item.get("name")
    if not isinstance(station_id, str) or not station_id.strip():
        return None, "The station list is not valid."
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_NAME_LENGTH:
        return None, "Every station needs a unique name of 80 characters or fewer."
    x = _number(item.get("x"))
    y = _number(item.get("y"))
    yaw = _number(item.get("yawRad"))
    if x is None or y is None or yaw is None:
        return None, "The station list is not valid."
    if item.get("provenance") not in _PROVENANCE or not isinstance(item.get("verified"), bool):
        return None, "The station list is not valid."
    recorded, error = _recorded(item.get("recorded"))
    if error is not None:
        return None, error
    station = {
        "id": station_id,
        "name": name.strip(),
        "x": x,
        "y": y,
        "yawRad": yaw,
        "verified": item["verified"],
        "provenance": item["provenance"],
    }
    if recorded is not None:
        station["recorded"] = recorded
    return station, None


def _recorded(value: object) -> tuple[dict | None, str | None]:
    if value is None:
        return None, None
    if not isinstance(value, dict):
        return None, "The station list is not valid."
    x = _number(value.get("x"))
    y = _number(value.get("y"))
    yaw = _number(value.get("yawRad"))
    if x is None or y is None or yaw is None:
        return None, "The station list is not valid."
    return {"x": x, "y": y, "yawRad": yaw}, None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return float(value)
