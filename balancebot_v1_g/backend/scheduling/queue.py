import sqlite3
from datetime import datetime

from scheduling.interface import MapPose, QueuedRequest, SchedulingContext
from scheduling.interface import NO_ROBOT_LOCATION, NoMeasuredTravelTimes
from store import QUEUED


def load_context(
    connection: sqlite3.Connection,
    stations: dict,
    robot_location: MapPose | None = None,
    travel_times=None,
    now: datetime | None = None,
    active_request_id: str | None = None,
    statuses: tuple[str, ...] = (QUEUED,),
) -> SchedulingContext:
    """Build scheduler input from SQLite rows and the shared station catalog."""
    return SchedulingContext(
        requests=load_queued_requests(connection, stations, statuses),
        robot_location=robot_location if robot_location is not None else NO_ROBOT_LOCATION,
        travel_times=travel_times if travel_times is not None else NoMeasuredTravelTimes(),
        now=now if now is not None else datetime.now().astimezone(),
        active_request_id=active_request_id,
    )


def load_queued_requests(
    connection: sqlite3.Connection,
    stations: dict,
    statuses: tuple[str, ...] = (QUEUED,),
) -> tuple[QueuedRequest, ...]:
    by_id = {station["id"]: station for station in stations["stations"]}
    frame_id = stations["frameId"]
    placeholders = ", ".join("?" for _ in statuses)
    rows = connection.execute(
        f"SELECT * FROM deliveries WHERE status IN ({placeholders}) ORDER BY created_at ASC, id ASC",
        statuses,
    ).fetchall()
    return tuple(_request(row, by_id, frame_id) for row in rows)


def _request(row: sqlite3.Row, stations: dict, frame_id: str) -> QueuedRequest:
    return QueuedRequest(
        id=row["id"],
        created_at=_time(row["created_at"], row["id"], "created_at"),
        requester_name=row["requester_name"],
        pickup_id=row["pickup_id"],
        pickup_name=row["pickup_name"],
        pickup_pose=_pose(stations.get(row["pickup_id"]), frame_id),
        destination_id=row["destination_id"],
        destination_name=row["destination_name"],
        destination_pose=_pose(stations.get(row["destination_id"]), frame_id),
        priority=row["priority"],
        deadline=_time(row["deadline"], row["id"], "deadline"),
        liquid=row["liquid"],
        quantity_ml=row["quantity_ml"],
    )


def _pose(station: dict | None, frame_id: str) -> MapPose | None:
    if station is None:
        return None
    return MapPose(station["x"], station["y"], station["yawRad"], frame_id)


def _time(value: str, request_id: str, field: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Request {request_id} has an unreadable {field}.") from error
