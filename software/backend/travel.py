import csv
import json
from pathlib import Path
from stations import station_id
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


DATA = Path(__file__).resolve().parents[1] / "experiments"


def _read_routes(filename):
    routes = {}
    with (DATA / filename).open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            if row.get("nav2_status", "SUCCEEDED") != "SUCCEEDED":
                continue
            pair = tuple(station_id(f"Office {int(row[key])}") for key in ("origin_office", "destination_office"))
            seconds = float(row["duration_seconds"])
            if pair in routes or pair[0] == pair[1] or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Invalid route in {filename}: {pair}")
            routes[pair] = seconds
    return routes


ROUTES = _read_routes("office_travel_times.csv")
RUNS = _read_routes("office_times_20261224_192939.csv")
# Keep the superseded 0.15 m/s campaign in SQLite for historical reference.
LEGACY_IDS = {run["measurementId"] for run in json.loads((DATA / "navigation_runs.json").read_text())["runs"]}


class StoredTravelTimes:
    """One snapshot per schedule, shared by all candidate orderings."""

    def __init__(self, connection: sqlite3.Connection, stations: dict):
        self.frame_id = stations["frameId"]
        self.stations = stations["stations"]
        self.times = {}
        if stations.get("map") == "corridor_201a_doors_closed.yaml":
            for pair, seconds in ROUTES.items():
                for payload in PAYLOADS:
                    measured = payload == "empty" and RUNS.get(pair) == seconds
                    self.times[(*pair, payload)] = MeasuredTravelTime(
                        seconds, None, "office_travel_times.csv", "measured" if measured else "estimated"
                    )
        for row in connection.execute("""
            SELECT * FROM travel_measurements WHERE outcome = 'succeeded'
            ORDER BY measured_at, id
        """):
            if row["id"] not in LEGACY_IDS:
                key = (row["origin_id"], row["destination_id"], row["payload_status"])
                self.times[key] = MeasuredTravelTime(
                    row["duration_seconds"], datetime.fromisoformat(row["measured_at"]),
                    f"travel-measurement:{row['id']}",
                )

    def by_id(self, origin, destination, payload):
        if origin == destination:
            return MeasuredTravelTime(0, None, "same office", "same_office")
        return self.times.get((origin, destination, payload), NO_TRAVEL_MEASUREMENTS)

    def lookup(self, origin: MapPose, destination: MapPose, payload: str | None = None) -> MeasuredTravelTime | Unavailable:
        start = _station_id(self.stations, self.frame_id, origin)
        end = _station_id(self.stations, self.frame_id, destination)
        if start is None or end is None or payload not in PAYLOADS:
            return NO_TRAVEL_MEASUREMENTS
        return self.by_id(start, end, payload)


def travel_matrix(connection: sqlite3.Connection, recorded: dict) -> dict:
    offices = [{"id": s["id"], "name": s["name"]} for s in recorded["stations"]]
    times = StoredTravelTimes(connection, recorded)
    cells = []
    for origin in offices:
        for destination in offices:
            for payload in PAYLOADS:
                leg = times.by_id(origin["id"], destination["id"], payload)
                available = isinstance(leg, MeasuredTravelTime)
                cells.append({
                    "originId": origin["id"], "destinationId": destination["id"], "payload": payload,
                    "seconds": leg.seconds if available else None,
                    "status": leg.status if available else "unavailable",
                    "measuredAt": leg.measured_at.isoformat() if available and leg.measured_at else None,
                })
    return {"offices": offices, "cells": cells}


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
