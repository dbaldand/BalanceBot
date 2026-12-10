from datetime import datetime

from scheduling.baselines import schedule
from scheduling.custom import CUSTOM
from travel import StoredTravelTimes
from scheduling.queue import load_context
from store import SCHEDULABLE, active_request_ids

INSUFFICIENT_TRAVEL_DATA = "Insufficient travel data"


def propose_schedule(
    connection,
    stations: dict,
    travel_times=None,
    robot_location=None,
    now: datetime | None = None,
) -> dict:
    """Reschedule queued requests and the active mission. Travel times are never synthesized."""
    active_ids = active_request_ids(connection)
    if len(active_ids) > 1:
        return _unavailable("More than one active mission is recorded, so no order was proposed.")
    context = load_context(
        connection,
        stations,
        robot_location=robot_location,
        travel_times=travel_times if travel_times is not None else StoredTravelTimes(connection, stations),
        now=now,
        active_request_id=active_ids[0] if active_ids else None,
        statuses=SCHEDULABLE,
    )
    return _present(schedule(context, CUSTOM), {request.id: request for request in context.requests})


def _present(result, requests: dict) -> dict:
    if not result.available:
        if result.reason and result.reason.startswith("Insufficient data"):
            return _unavailable(INSUFFICIENT_TRAVEL_DATA)
        return _unavailable(result.reason or INSUFFICIENT_TRAVEL_DATA)
    entries = []
    for entry in result.entries:
        request = requests[entry.request_id]
        estimated = entry.estimated_completion
        entries.append(
            {
                "position": entry.position,
                "requestId": entry.request_id,
                "requesterName": request.requester_name,
                "pickupName": request.pickup_name,
                "destinationName": request.destination_name,
                "priority": entry.priority,
                "estimatedDelivery": estimated.isoformat(timespec="seconds") if isinstance(estimated, datetime) else None,
                "reason": entry.reason,
            }
        )
    return {
        "available": True,
        "message": None,
        "entries": entries,
        "reasons": list(result.reasons),
    }


def _unavailable(message: str) -> dict:
    return {"available": False, "message": message, "entries": [], "reasons": []}
