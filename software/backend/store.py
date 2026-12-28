import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

from auth import ensure_auth_schema
from travel import ensure_travel_schema
from mission import (
    ACTIVE_STATES,
    AWAITING_LOADING,
    AWAITING_UNLOADING,
    CANCELLED,
    COMPLETED,
    DISPATCHED,
    FAILED,
    IN_TRANSIT,
    MOVING_TO_PICKUP,
    PAUSED,
    QUEUED,
    allowed_targets,
)

DEFAULT_DATABASE = Path(__file__).resolve().parent / "deliveries.sqlite"
SCHEDULABLE = (QUEUED, *tuple(sorted(ACTIVE_STATES)))
ILLEGAL_TRANSITION = "That status change is not allowed."
MISSION_ALREADY_ACTIVE = "Another mission is already active."
QUEUED_CANCEL_ONLY = "You can only cancel a queued request."
ALREADY_DISPATCHED = "This mission has already been dispatched."
PICKUP_ALREADY_CONFIRMED = "Pickup has already been confirmed."
DELIVERY_ALREADY_CONFIRMED = "Delivery has already been confirmed."
FAILURE_REASON_REQUIRED = "Enter a failure reason."
FAILURE_REASON_TOO_LONG = "Use a failure reason of 200 characters or fewer."
RESTART_PAUSE_REASON = "Backend restarted. Confirm before this mission continues."
RESTART_RESUME_REASON = "Operator confirmed resuming after a backend restart."
MAX_REASON_LENGTH = 200
_RESTART_STATES = (DISPATCHED, MOVING_TO_PICKUP, AWAITING_LOADING, IN_TRANSIT, AWAITING_UNLOADING)
_PICKUP_CONFIRMED = frozenset({IN_TRANSIT, AWAITING_UNLOADING, COMPLETED})


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 5000")
    ensure_travel_schema(connection)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS deliveries (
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
            deadline TEXT NOT NULL,
            requester_id TEXT NOT NULL DEFAULT '',
            requester_name TEXT NOT NULL DEFAULT '',
            resume_confirmation_required INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(deliveries)")}
    if "requester_id" not in columns:
        connection.execute("ALTER TABLE deliveries ADD COLUMN requester_id TEXT NOT NULL DEFAULT ''")
    if "requester_name" not in columns:
        connection.execute("ALTER TABLE deliveries ADD COLUMN requester_name TEXT NOT NULL DEFAULT ''")
    if "resume_confirmation_required" not in columns:
        connection.execute(
            "ALTER TABLE deliveries ADD COLUMN resume_confirmation_required INTEGER NOT NULL DEFAULT 0"
        )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS delivery_transitions (
            id TEXT PRIMARY KEY,
            delivery_id TEXT NOT NULL,
            from_status TEXT,
            to_status TEXT NOT NULL,
            at TEXT NOT NULL,
            reason TEXT
        )
        """
    )
    transition_columns = {row[1] for row in connection.execute("PRAGMA table_info(delivery_transitions)")}
    if "reason" not in transition_columns:
        connection.execute("ALTER TABLE delivery_transitions ADD COLUMN reason TEXT")
    ensure_auth_schema(connection)
    connection.execute("UPDATE deliveries SET status = ? WHERE status = ?", (QUEUED, "Delayed"))
    connection.execute("UPDATE deliveries SET status = ? WHERE status = ?", (DISPATCHED, "Active"))
    missing = connection.execute(
        """
        SELECT id, created_at, status FROM deliveries
        WHERE NOT EXISTS (
            SELECT 1 FROM delivery_transitions WHERE delivery_transitions.delivery_id = deliveries.id
        )
        """
    ).fetchall()
    for row in missing:
        _insert_transition(connection, row["id"], None, row["status"], row["created_at"])
    connection.commit()
    return connection


def insert_delivery(connection: sqlite3.Connection, delivery: dict, created_at: datetime) -> dict:
    record = {
        "id": str(uuid.uuid4()),
        "createdAt": created_at.isoformat(timespec="seconds"),
        "status": QUEUED,
        **delivery,
    }
    connection.execute(
        """
        INSERT INTO deliveries (
            id, created_at, status, pickup_id, pickup_name, destination_id, destination_name,
            liquid, quantity_ml, priority, deadline, requester_id, requester_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record["id"],
            record["createdAt"],
            record["status"],
            record["pickupId"],
            record["pickupName"],
            record["destinationId"],
            record["destinationName"],
            record["liquid"],
            record["quantityMl"],
            record["priority"],
            record["deadline"],
            record["requesterId"],
            record["requesterName"],
        ),
    )
    _insert_transition(connection, record["id"], None, QUEUED, record["createdAt"])
    connection.commit()
    row = connection.execute("SELECT * FROM deliveries WHERE id = ?", (record["id"],)).fetchone()
    return _record(connection, row, record["requesterId"])


def list_deliveries(connection: sqlite3.Connection, requester_id: str | None = None) -> list[dict]:
    rows = connection.execute(
        "SELECT * FROM deliveries ORDER BY created_at DESC, id DESC"
    ).fetchall()
    return [_record(connection, row, requester_id) for row in rows]


def cancel_delivery(
    connection: sqlite3.Connection, delivery_id: str, requester_id: str, at: datetime
) -> tuple[dict | None, int, str | None]:
    return transition_delivery(
        connection,
        delivery_id,
        requester_id,
        CANCELLED,
        at,
        only_from=QUEUED,
        reject_message=QUEUED_CANCEL_ONLY,
    )


def confirm_pickup(
    connection: sqlite3.Connection, delivery_id: str, requester_id: str, at: datetime
) -> tuple[dict | None, int, str | None]:
    return transition_delivery(connection, delivery_id, requester_id, IN_TRANSIT, at)


def confirm_delivery(
    connection: sqlite3.Connection, delivery_id: str, requester_id: str, at: datetime
) -> tuple[dict | None, int, str | None]:
    return transition_delivery(connection, delivery_id, requester_id, COMPLETED, at)


def dispatch_delivery(
    connection: sqlite3.Connection, delivery_id: str, requester_id: str, at: datetime
) -> tuple[dict | None, int, str | None]:
    return transition_delivery(
        connection, delivery_id, requester_id, DISPATCHED, at, enforce_owner=False, as_dispatch=True
    )


def pause_delivery(
    connection: sqlite3.Connection,
    delivery_id: str,
    requester_id: str,
    at: datetime,
    reason: str | None = None,
) -> tuple[dict | None, int, str | None]:
    cleaned, error = _optional_reason(reason)
    if error is not None:
        return None, 422, error
    return transition_delivery(
        connection, delivery_id, requester_id, PAUSED, at, reason=cleaned, enforce_owner=False
    )


def resume_delivery(
    connection: sqlite3.Connection, delivery_id: str, requester_id: str, at: datetime
) -> tuple[dict | None, int, str | None]:
    return transition_delivery(connection, delivery_id, requester_id, None, at, resume=True, enforce_owner=False)


def fail_delivery(
    connection: sqlite3.Connection,
    delivery_id: str,
    requester_id: str,
    at: datetime,
    reason: str | None,
) -> tuple[dict | None, int, str | None]:
    cleaned = "" if reason is None else str(reason).strip()
    if not cleaned:
        return None, 422, FAILURE_REASON_REQUIRED
    if len(cleaned) > MAX_REASON_LENGTH:
        return None, 422, FAILURE_REASON_TOO_LONG
    return transition_delivery(
        connection, delivery_id, requester_id, FAILED, at, reason=cleaned, enforce_owner=False
    )


def recover_interrupted_missions(connection: sqlite3.Connection, at: datetime) -> list[str]:
    stamp = at.isoformat(timespec="seconds")
    placeholders = ", ".join("?" for _ in _RESTART_STATES)
    connection.execute("BEGIN IMMEDIATE")
    try:
        rows = connection.execute(
            f"SELECT id, status FROM deliveries WHERE status IN ({placeholders}) ORDER BY created_at ASC, id ASC",
            _RESTART_STATES,
        ).fetchall()
        recovered: list[str] = []
        for row in rows:
            updated = connection.execute(
                """
                UPDATE deliveries
                SET status = ?, resume_confirmation_required = 1
                WHERE id = ? AND status = ?
                """,
                (PAUSED, row["id"], row["status"]),
            )
            if updated.rowcount != 1:
                continue
            _insert_transition(connection, row["id"], row["status"], PAUSED, stamp, RESTART_PAUSE_REASON)
            recovered.append(row["id"])
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return recovered


def transition_delivery(
    connection: sqlite3.Connection,
    delivery_id: str,
    requester_id: str,
    target: str | None,
    at: datetime,
    reason: str | None = None,
    resume: bool = False,
    enforce_owner: bool = True,
    as_dispatch: bool = False,
    only_from: str | None = None,
    reject_message: str | None = None,
) -> tuple[dict | None, int, str | None]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
        if row is None:
            connection.rollback()
            return None, 404, None
        if enforce_owner and row["requester_id"] != requester_id:
            connection.rollback()
            return None, 403, None
        current = row["status"]
        if only_from is not None and current != only_from:
            connection.rollback()
            return None, 409, reject_message or ILLEGAL_TRANSITION
        resume_to = _resume_target(connection, delivery_id) if current == PAUSED else None
        if resume:
            target = resume_to
            if row["resume_confirmation_required"] and not reason:
                reason = RESTART_RESUME_REASON
        conflict = _duplicate_conflict(connection, delivery_id, current, target, as_dispatch)
        if conflict is not None:
            connection.rollback()
            return None, 409, conflict
        if target not in allowed_targets(current, resume_to):
            connection.rollback()
            return None, 409, ILLEGAL_TRANSITION
        if target in ACTIVE_STATES and current not in ACTIVE_STATES and _other_active_mission(connection, delivery_id):
            connection.rollback()
            return None, 409, MISSION_ALREADY_ACTIVE
        stamp = at.isoformat(timespec="seconds")
        connection.execute(
            "UPDATE deliveries SET status = ?, resume_confirmation_required = 0 WHERE id = ?",
            (target, delivery_id),
        )
        _insert_transition(connection, delivery_id, current, target, stamp, reason)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    saved = connection.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
    return _record(connection, saved, requester_id), 200, None


def active_request_ids(connection: sqlite3.Connection) -> list[str]:
    placeholders = ", ".join("?" for _ in ACTIVE_STATES)
    rows = connection.execute(
        f"SELECT id FROM deliveries WHERE status IN ({placeholders}) ORDER BY created_at ASC, id ASC",
        tuple(sorted(ACTIVE_STATES)),
    ).fetchall()
    return [row["id"] for row in rows]


def _other_active_mission(connection: sqlite3.Connection, delivery_id: str) -> bool:
    return any(active_id != delivery_id for active_id in active_request_ids(connection))


def _resume_target(connection: sqlite3.Connection, delivery_id: str) -> str | None:
    row = connection.execute(
        """
        SELECT from_status FROM delivery_transitions
        WHERE delivery_id = ? AND to_status = ?
        ORDER BY at DESC, id DESC
        LIMIT 1
        """,
        (delivery_id, PAUSED),
    ).fetchone()
    if row is None:
        return None
    return row["from_status"]


def _optional_reason(reason: str | None) -> tuple[str | None, str | None]:
    if reason is None:
        return None, None
    cleaned = str(reason).strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_REASON_LENGTH:
        return None, "Use a pause reason of 200 characters or fewer."
    return cleaned, None


def _duplicate_conflict(
    connection: sqlite3.Connection,
    delivery_id: str,
    current: str,
    target: str | None,
    as_dispatch: bool,
) -> str | None:
    if as_dispatch and current != QUEUED:
        if _seen(connection, delivery_id, DISPATCHED) or current in ACTIVE_STATES or current in {COMPLETED, FAILED}:
            return ALREADY_DISPATCHED
    if target == IN_TRANSIT and current != AWAITING_LOADING:
        if current in _PICKUP_CONFIRMED or _seen(connection, delivery_id, IN_TRANSIT):
            return PICKUP_ALREADY_CONFIRMED
    if target == COMPLETED and current != AWAITING_UNLOADING:
        if current == COMPLETED or _seen(connection, delivery_id, COMPLETED):
            return DELIVERY_ALREADY_CONFIRMED
    return None


def _seen(connection: sqlite3.Connection, delivery_id: str, status: str) -> bool:
    row = connection.execute(
        """
        SELECT 1 FROM delivery_transitions
        WHERE delivery_id = ? AND to_status = ?
        LIMIT 1
        """,
        (delivery_id, status),
    ).fetchone()
    return row is not None


def _insert_transition(
    connection: sqlite3.Connection,
    delivery_id: str,
    from_status: str | None,
    to_status: str,
    at: str,
    reason: str | None = None,
) -> None:
    connection.execute(
        """
        INSERT INTO delivery_transitions (id, delivery_id, from_status, to_status, at, reason)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (str(uuid.uuid4()), delivery_id, from_status, to_status, at, reason),
    )


def _transitions(connection: sqlite3.Connection, delivery_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT from_status, to_status, at, reason
        FROM delivery_transitions
        WHERE delivery_id = ?
        ORDER BY at ASC, id ASC
        """,
        (delivery_id,),
    ).fetchall()
    return [
        {"from": row["from_status"], "to": row["to_status"], "at": row["at"], "reason": row["reason"]}
        for row in rows
    ]


def _record(connection: sqlite3.Connection, row: sqlite3.Row, requester_id: str | None) -> dict:
    return {
        "id": row["id"],
        "createdAt": row["created_at"],
        "status": row["status"],
        "requesterName": row["requester_name"],
        "mine": requester_id is not None and row["requester_id"] == requester_id,
        "pickupId": row["pickup_id"],
        "pickupName": row["pickup_name"],
        "destinationId": row["destination_id"],
        "destinationName": row["destination_name"],
        "liquid": row["liquid"],
        "quantityMl": row["quantity_ml"],
        "priority": row["priority"],
        "deadline": row["deadline"],
        "resumeConfirmationRequired": bool(row["resume_confirmation_required"]),
        "resumesTo": _resume_target(connection, row["id"]) if row["status"] == PAUSED else None,
        "transitions": _transitions(connection, row["id"]),
    }
