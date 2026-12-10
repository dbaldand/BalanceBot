import math
from datetime import timedelta

from scheduling.custom import CUSTOM, custom_schedule
from scheduling.interface import (
    MapPose,
    MeasuredTravelTime,
    NO_COMPLETION_ESTIMATE,
    NO_TRAVEL_MEASUREMENTS,
    QueuedRequest,
    Schedule,
    ScheduleEntry,
    SchedulingContext,
    Unavailable,
)

FIFO = "fifo"
EDF = "edf"
NEAREST_PICKUP = "nearest_pickup"


def schedule(context: SchedulingContext, algorithm: str) -> Schedule:
    if algorithm == CUSTOM:
        return custom_schedule(context)
    ordered = _order(context, algorithm)
    if isinstance(ordered, Unavailable):
        return Schedule(
            algorithm=algorithm,
            available=False,
            reason=ordered.reason,
            robot_location=context.robot_location,
            entries=(),
        )
    return Schedule(
        algorithm=algorithm,
        available=True,
        reason=None,
        robot_location=context.robot_location,
        entries=tuple(_entries(ordered, context)),
    )


def _order(context: SchedulingContext, algorithm: str) -> tuple[QueuedRequest, ...] | Unavailable:
    if algorithm == FIFO:
        return tuple(sorted(context.requests, key=lambda request: (request.created_at, request.id)))
    if algorithm == EDF:
        return tuple(sorted(context.requests, key=lambda request: (request.deadline, request.created_at, request.id)))
    if algorithm == NEAREST_PICKUP:
        return _nearest(context)
    raise ValueError(f"Unknown scheduling algorithm: {algorithm}")


def _nearest(context: SchedulingContext) -> tuple[QueuedRequest, ...] | Unavailable:
    if not context.requests:
        return ()
    location = context.robot_location
    if not isinstance(location, MapPose):
        return Unavailable(
            "robot_location",
            "Nearest pickup cannot be ordered because the robot location has not been supplied.",
        )
    missing = [request.id for request in context.requests if request.pickup_pose is None]
    if missing:
        return Unavailable(
            "pickup_pose",
            "Nearest pickup cannot be ordered because a queued request has no recorded pickup pose.",
        )
    if any(request.pickup_pose.frame_id != location.frame_id for request in context.requests):
        return Unavailable(
            "robot_location",
            "Nearest pickup cannot be ordered because the robot location is not in the station map frame.",
        )
    return tuple(
        sorted(
            context.requests,
            key=lambda request: (_distance(location, request.pickup_pose), request.created_at, request.id),
        )
    )


def _entries(requests: tuple[QueuedRequest, ...], context: SchedulingContext) -> list[ScheduleEntry]:
    entries: list[ScheduleEntry] = []
    cursor: MapPose | Unavailable = context.robot_location
    clock = context.now
    measurements_continue = isinstance(cursor, MapPose)
    for position, request in enumerate(requests, start=1):
        travel_time = _travel_time(cursor, request, context) if measurements_continue else NO_TRAVEL_MEASUREMENTS
        if isinstance(travel_time, MeasuredTravelTime):
            completion = clock + timedelta(seconds=travel_time.seconds)
            clock = completion
            cursor = request.destination_pose if request.destination_pose is not None else NO_TRAVEL_MEASUREMENTS
            measurements_continue = isinstance(cursor, MapPose)
        else:
            completion = NO_COMPLETION_ESTIMATE
            measurements_continue = False
        entries.append(
            ScheduleEntry(
                position=position,
                request_id=request.id,
                priority=request.priority,
                deadline=request.deadline,
                straight_line_pickup_distance_m=_pickup_distance(context.robot_location, request),
                travel_time=travel_time,
                estimated_completion=completion,
            )
        )
    return entries


def _travel_time(origin: MapPose, request: QueuedRequest, context: SchedulingContext):
    if request.pickup_pose is None or request.destination_pose is None:
        return NO_TRAVEL_MEASUREMENTS
    if origin.frame_id != request.pickup_pose.frame_id or request.pickup_pose.frame_id != request.destination_pose.frame_id:
        return NO_TRAVEL_MEASUREMENTS
    to_pickup = context.travel_times.lookup(origin, request.pickup_pose, "empty")
    to_destination = context.travel_times.lookup(request.pickup_pose, request.destination_pose, "loaded")
    if isinstance(to_pickup, Unavailable):
        return to_pickup
    if isinstance(to_destination, Unavailable):
        return to_destination
    return MeasuredTravelTime(
        seconds=to_pickup.seconds + to_destination.seconds,
        measured_at=max(to_pickup.measured_at, to_destination.measured_at),
        source=f"{to_pickup.source}; {to_destination.source}",
    )


def _pickup_distance(location: MapPose | Unavailable, request: QueuedRequest) -> float | None:
    if not isinstance(location, MapPose) or request.pickup_pose is None:
        return None
    if location.frame_id != request.pickup_pose.frame_id:
        return None
    return _distance(location, request.pickup_pose)


def _distance(origin: MapPose, destination: MapPose) -> float:
    return math.hypot(destination.x - origin.x, destination.y - origin.y)
