import math
import sqlite3
import uuid
from datetime import datetime

from scheduling.interface import NO_TRAVEL_MEASUREMENTS, MapPose, MeasuredTravelTime, Unavailable

PAYLOADS = ("empty", "loaded")
OUTCOMES = ("succeeded", "failed", "cancelled")
_POSE_TOLERANCE_M = 1e-4


def ensure_travel_schema(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS travel_measurements (
            id TEXT PRIMARY KEY,
            origin_id TEXT NOT NULL,
            origin_name TEXT NOT NULL,
            destination_id TEXT NOT NULL,
            destination_name TEXT NOT NULL,
            duration_seconds REAL NOT NULL,
            distance_m REAL NOT NULL,
            payload_status TEXT NOT NULL,
            measured_at TEXT NOT NULL,
            outcome TEXT NOT NULL
        )
        """
    )


def record_measurement(connection: sqlite3.Connection, body: object, stations: list[dict]) -> tuple[dict | None, str | None]:
    measurement, message = _measurement(body, stations)
    if measurement is None:
        return None, message
    connection.execute(
        """
        INSERT INTO travel_measurements (
            id, origin_id, origin_name, destination_id, destination_name,
            duration_seconds, distance_m, payload_status, measured_at, outcome
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            measurement["id"],
            measurement["originId"],
            measurement["originName"],
            measurement["destinationId"],
            measurement["destinationName"],
            measurement["durationSeconds"],
            measurement["distanceM"],
            measurement["payloadStatus"],
            measurement["measuredAt"],
            measurement["outcome"],
        ),
    )
    connection.commit()
    return measurement, None


def travel_matrix(connection: sqlite3.Connection, recorded: dict) -> dict:
    offices = [{"id": station["id"], "name": station["name"]} for station in recorded["stations"]]
    latest: dict[tuple[str, str, str], sqlite3.Row] = {}
    rows = connection.execute(
        """
        SELECT origin_id, destination_id, payload_status, duration_seconds, measured_at
        FROM travel_measurements
        WHERE outcome = 'succeeded'
        ORDER BY measured_at ASC, id ASC
        """
    ).fetchall()
    for row in rows:
        latest[(row["origin_id"], row["destination_id"], row["payload_status"])] = row
    cells = []
    for origin in offices:
        for destination in offices:
            for payload in PAYLOADS:
                found = latest.get((origin["id"], destination["id"], payload))
                cells.append(
                    {
                        "originId": origin["id"],
                        "destinationId": destination["id"],
                        "payload": payload,
                        "seconds": found["duration_seconds"] if found is not None else None,
                        "measuredAt": found["measured_at"] if found is not None else None,
                    }
                )
    return {"offices": offices, "cells": cells}


class StoredTravelTimes:
    """Successful stored runs, matched by direction and payload. Missing legs stay unavailable."""

    def __init__(self, connection: sqlite3.Connection, stations: dict):
        self.connection = connection
        self.frame_id = stations["frameId"]
        self.stations = stations["stations"]

    def lookup(self, origin: MapPose, destination: MapPose, payload: str | None = None) -> MeasuredTravelTime | Unavailable:
        if payload not in PAYLOADS:
            return NO_TRAVEL_MEASUREMENTS
        origin_id = _station_id(self.stations, self.frame_id, origin)
        destination_id = _station_id(self.stations, self.frame_id, destination)
        if origin_id is None or destination_id is None:
            return NO_TRAVEL_MEASUREMENTS
        row = self.connection.execute(
            """
            SELECT id, duration_seconds, measured_at
            FROM travel_measurements
            WHERE origin_id = ? AND destination_id = ? AND payload_status = ? AND outcome = 'succeeded'
            ORDER BY measured_at DESC, id DESC
            LIMIT 1
            """,
            (origin_id, destination_id, payload),
        ).fetchone()
        if row is None:
            return NO_TRAVEL_MEASUREMENTS
        return MeasuredTravelTime(
            seconds=row["duration_seconds"],
            measured_at=datetime.fromisoformat(row["measured_at"]),
            source=f"travel-measurement:{row['id']}",
        )


def _station_id(stations: list[dict], frame_id: str, pose: MapPose) -> str | None:
    if pose.frame_id != frame_id:
        return None
    matches = [
        station["id"]
        for station in stations
        if abs(station["x"] - pose.x) <= _POSE_TOLERANCE_M and abs(station["y"] - pose.y) <= _POSE_TOLERANCE_M
    ]
    if len(matches) != 1:
        return None
    return matches[0]


def _measurement(body: object, stations: list[dict]) -> tuple[dict | None, str | None]:
    if not isinstance(body, dict):
        return None, "The travel measurement is not valid."
    known = {station["id"]: station for station in stations}
    origin = known.get(body.get("originId")) if isinstance(body.get("originId"), str) else None
    destination = known.get(body.get("destinationId")) if isinstance(body.get("destinationId"), str) else None
    if origin is None or destination is None:
        return None, "Choose an office that is on the map."
    if origin["id"] == destination["id"]:
        return None, "Choose two different offices."
    duration = _nonnegative(body.get("durationSeconds"))
    distance = _nonnegative(body.get("distanceM"))
    if duration is None:
        return None, "Enter a travel duration of zero seconds or more."
    if distance is None:
        return None, "Enter a travelled distance of zero metres or more."
    payload = body.get("payloadStatus")
    if payload not in PAYLOADS:
        return None, "Record whether the robot was empty or loaded."
    outcome = body.get("outcome")
    if outcome not in OUTCOMES:
        return None, "Record whether navigation succeeded, failed, or was cancelled."
    measured_at = body.get("measuredAt")
    if not isinstance(measured_at, str):
        return None, "Record when the run finished."
    try:
        datetime.fromisoformat(measured_at)
    except ValueError:
        return None, "Record when the run finished."
    return {
        "id": str(uuid.uuid4()),
        "originId": origin["id"],
        "originName": origin["name"],
        "destinationId": destination["id"],
        "destinationName": destination["name"],
        "durationSeconds": duration,
        "distanceM": distance,
        "payloadStatus": payload,
        "measuredAt": measured_at,
        "outcome": outcome,
    }, None


def _nonnegative(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return float(value)
