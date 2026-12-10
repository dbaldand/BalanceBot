"""Custom sequence search over queued requests.

Candidate orders are compared by deadline violations, total lateness, priority,
waiting time, and empty robot travel. Those comparisons use measured travel
times only. An active mission stays first. Queues of up to eight movable
requests are fully permuted; larger queues use bounded insertion search.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import permutations

from scheduling.interface import (
    MapPose,
    MeasuredTravelTime,
    NO_TRAVEL_MEASUREMENTS,
    QueuedRequest,
    Schedule,
    ScheduleEntry,
    SchedulingContext,
    Unavailable,
)

CUSTOM = "custom"
EXHAUSTIVE_LIMIT = 8
MAX_INSERTION_EVALUATIONS = 2000
MAX_POSITIONS_PER_INSERTION = 16
PRIORITY_RANK = {"Urgent": 0, "High": 1, "Normal": 2, "Low": 3}
_CRITERIA = (
    "deadline violations",
    "total lateness",
    "priority",
    "waiting time",
    "empty robot travel",
    "request id",
)


@dataclass(frozen=True)
class _Stop:
    request: QueuedRequest
    empty_travel: MeasuredTravelTime
    loaded_travel: MeasuredTravelTime
    delivered_at: datetime
    waiting_seconds: float
    violation_seconds: float


def custom_schedule(context: SchedulingContext) -> Schedule:
    if context.active_request_id and not any(request.id == context.active_request_id for request in context.requests):
        return _unavailable(
            context,
            "The active mission is not in the queued requests, so it was not rescheduled and no order was proposed.",
        )
    if not context.requests:
        return Schedule(
            algorithm=CUSTOM,
            available=True,
            reason=None,
            robot_location=context.robot_location,
            entries=(),
            reasons=("No queued requests to schedule.",),
        )

    blocked = _measurement_gap(context)
    if blocked is not None:
        return _unavailable(context, blocked)

    pinned, movable = _split(context)
    best, runner_up, evaluated, bounded, hit_bound = _search(pinned, movable, context)
    stops = _timeline(best, context)
    entries = tuple(_entry(stop, index, context.active_request_id) for index, stop in enumerate(stops, start=1))
    reasons = _reasons(entries, best, runner_up, evaluated, bounded, hit_bound, context)
    return Schedule(
        algorithm=CUSTOM,
        available=True,
        reason=reasons[1],
        robot_location=context.robot_location,
        entries=entries,
        reasons=reasons,
    )


def _unavailable(context: SchedulingContext, reason: str) -> Schedule:
    return Schedule(
        algorithm=CUSTOM,
        available=False,
        reason=reason,
        robot_location=context.robot_location,
        entries=(),
        reasons=(reason,),
    )


def _split(context: SchedulingContext) -> tuple[tuple[QueuedRequest, ...], tuple[QueuedRequest, ...]]:
    if context.active_request_id is None:
        return (), tuple(sorted(context.requests, key=lambda request: request.id))
    pinned = next(request for request in context.requests if request.id == context.active_request_id)
    movable = tuple(sorted(
        (request for request in context.requests if request.id != context.active_request_id),
        key=lambda request: request.id,
    ))
    return (pinned,), movable


def _search(pinned, movable, context):
    if len(movable) <= EXHAUSTIVE_LIMIT:
        best = None
        best_key = None
        runner_up = None
        evaluated = 0
        for perm in permutations(movable):
            evaluated += 1
            best, best_key, runner_up = _keep(pinned + perm, _score(pinned + perm, context), best, best_key, runner_up)
        return best, runner_up, evaluated, False, False

    seed = sorted(
        movable,
        key=lambda request: (_rank(request), _clock(request.deadline, context.now), request.created_at, request.id),
    )
    best = None
    best_key = None
    runner_up = None
    evaluated = 0
    hit_bound = False
    built: list[QueuedRequest] = []

    def score_trial(trial: tuple[QueuedRequest, ...], remember: bool):
        nonlocal best, best_key, runner_up, evaluated, hit_bound
        if evaluated >= MAX_INSERTION_EVALUATIONS:
            hit_bound = True
            return None
        evaluated += 1
        sequence = pinned + trial
        key = _score(sequence, context)
        if remember:
            best, best_key, runner_up = _keep(sequence, key, best, best_key, runner_up)
        return key

    for request in seed:
        if not built:
            built = [request]
            continue
        if hit_bound:
            break
        placed = None
        placed_key = None
        for position in _insertion_positions(len(built)):
            trial = tuple(built[:position] + [request] + built[position:])
            key = score_trial(trial, remember=False)
            if key is None:
                break
            if placed_key is None or key < placed_key:
                placed_key = key
                placed = trial
        if placed is not None:
            built = list(placed)

    placed_ids = {request.id for request in built}
    for request in seed:
        if request.id not in placed_ids:
            built.append(request)
    score_trial(tuple(built), remember=True)
    if best is None:
        best = pinned + tuple(built)
        best_key = _score(best, context)

    if not hit_bound:
        current = list(best[len(pinned) :])
        for index in range(len(current)):
            if hit_bound:
                break
            request = current[index]
            remainder = current[:index] + current[index + 1 :]
            for position in _insertion_positions(len(remainder)):
                trial = tuple(remainder[:position] + [request] + remainder[position:])
                if score_trial(trial, remember=True) is None:
                    break
            current = list(best[len(pinned) :])
    return best, runner_up, evaluated, True, hit_bound


def _keep(sequence, key, best, best_key, alternative):
    if best_key is None or key < best_key:
        if best_key is not None and key[:5] != best_key[:5]:
            alternative = best_key if alternative is None or best_key < alternative else alternative
        return sequence, key, alternative
    if key[:5] != best_key[:5] and (alternative is None or key < alternative):
        return best, best_key, key
    return best, best_key, alternative


def _insertion_positions(length: int) -> list[int]:
    count = length + 1
    if count <= MAX_POSITIONS_PER_INSERTION:
        return list(range(count))
    chosen = {0, length}
    stride = length / (MAX_POSITIONS_PER_INSERTION - 1)
    for step in range(MAX_POSITIONS_PER_INSERTION):
        chosen.add(min(length, round(step * stride)))
    return sorted(chosen)


def _measurement_gap(context: SchedulingContext) -> str | None:
    for request in context.requests:
        if request.priority not in PRIORITY_RANK:
            return f"Request {request.id} has an unrecognized priority, so no order was proposed."
        if request.pickup_pose is None or request.destination_pose is None:
            return (
                f"Insufficient data: request {request.id} has no recorded station pose, "
                "so delivery times cannot be estimated."
            )
    if not isinstance(context.robot_location, MapPose):
        return (
            "Insufficient data: the robot location has not been supplied, so delivery times, "
            "deadline violations, waiting time, and empty robot travel cannot be estimated."
        )
    if any(request.pickup_pose.frame_id != context.robot_location.frame_id for request in context.requests):
        return "Insufficient data: the robot location is not in the station map frame, so delivery times cannot be estimated."

    for origin, destination, payload in _required_legs(context):
        found = _lookup(context, origin, destination, payload)
        if isinstance(found, Unavailable):
            if found.reason == NO_TRAVEL_MEASUREMENTS.reason:
                return (
                    "Insufficient data: measured travel times are unavailable, so delivery times, "
                    "deadline violations, waiting time, and empty robot travel cannot be estimated."
                )
            return f"Insufficient data: {found.reason}"
    return None


def _required_legs(context: SchedulingContext) -> list[tuple[MapPose, MapPose, str]]:
    pinned, movable = _split(context)
    first_requests = pinned if pinned else context.requests
    legs = [(context.robot_location, request.pickup_pose, "empty") for request in first_requests]
    legs.extend((request.pickup_pose, request.destination_pose, "loaded") for request in context.requests)
    followers = movable if pinned else context.requests
    for request in context.requests:
        for follower in followers:
            if request.id == follower.id:
                continue
            legs.append((request.destination_pose, follower.pickup_pose, "empty"))
    return legs


def _lookup(
    context: SchedulingContext,
    origin: MapPose,
    destination: MapPose,
    payload: str,
) -> MeasuredTravelTime | Unavailable:
    if origin.frame_id != destination.frame_id:
        return Unavailable("travel_time", "Poses are not in the same map frame.")
    return context.travel_times.lookup(origin, destination, payload)


def _score(sequence: tuple[QueuedRequest, ...], context: SchedulingContext) -> tuple:
    stops = _timeline(sequence, context)
    lateness = sum(stop.violation_seconds for stop in stops)
    violations = sum(1 for stop in stops if stop.violation_seconds > 0)
    return (
        violations,
        lateness,
        tuple(_rank(stop.request) for stop in stops),
        sum(stop.waiting_seconds for stop in stops),
        sum(stop.empty_travel.seconds for stop in stops),
        tuple(stop.request.id for stop in stops),
    )


def _timeline(sequence: tuple[QueuedRequest, ...], context: SchedulingContext) -> list[_Stop]:
    clock = context.now
    cursor = context.robot_location
    stops = []
    for request in sequence:
        empty = _lookup(context, cursor, request.pickup_pose, "empty")
        loaded = _lookup(context, request.pickup_pose, request.destination_pose, "loaded")
        if not isinstance(empty, MeasuredTravelTime) or not isinstance(loaded, MeasuredTravelTime):
            raise RuntimeError("Travel measurements were checked before scoring.")
        pickup_at = clock + timedelta(seconds=empty.seconds)
        delivered_at = pickup_at + timedelta(seconds=loaded.seconds)
        created = _clock(request.created_at, context.now)
        deadline = _clock(request.deadline, context.now)
        stops.append(
            _Stop(
                request=request,
                empty_travel=empty,
                loaded_travel=loaded,
                delivered_at=delivered_at,
                waiting_seconds=(pickup_at - created).total_seconds(),
                violation_seconds=max(0.0, (delivered_at - deadline).total_seconds()),
            )
        )
        clock = delivered_at
        cursor = request.destination_pose
    return stops


def _entry(stop: _Stop, position: int, active_request_id: str | None) -> ScheduleEntry:
    travel = MeasuredTravelTime(
        seconds=stop.empty_travel.seconds + stop.loaded_travel.seconds,
        measured_at=max(stop.empty_travel.measured_at, stop.loaded_travel.measured_at),
        source=f"{stop.empty_travel.source}; {stop.loaded_travel.source}",
    )
    protected = stop.request.id == active_request_id and position == 1
    prefix = "Active mission stays first and is not rescheduled. " if protected else ""
    deadline = (
        f"Misses the deadline by {_fmt(stop.violation_seconds)} seconds."
        if stop.violation_seconds > 0
        else "Meets the deadline."
    )
    reason = (
        f"{prefix}Priority {stop.request.priority}. "
        f"Estimated delivery {stop.delivered_at.isoformat(timespec='seconds')}. "
        f"Waiting time {_fmt(stop.waiting_seconds)} seconds. "
        f"Empty travel {_fmt(stop.empty_travel.seconds)} seconds. "
        f"{deadline}"
    )
    return ScheduleEntry(
        position=position,
        request_id=stop.request.id,
        priority=stop.request.priority,
        deadline=stop.request.deadline,
        straight_line_pickup_distance_m=None,
        travel_time=travel,
        estimated_completion=stop.delivered_at,
        waiting_seconds=stop.waiting_seconds,
        empty_travel_seconds=stop.empty_travel.seconds,
        deadline_violation_seconds=stop.violation_seconds,
        reason=reason,
    )


def _reasons(entries, best, runner_up, evaluated, bounded, hit_bound, context: SchedulingContext) -> tuple[str, ...]:
    if bounded:
        search = f"Bounded insertion search compared {evaluated} sequences"
        search += " and stopped at the evaluation bound." if hit_bound else "."
    else:
        search = f"Exhaustive permutation search compared {evaluated} sequences."
    if runner_up is None and evaluated == 1:
        decision = "Only one candidate order was possible."
    elif runner_up is None:
        decision = (
            "Tied on deadline violations, priority, waiting time, and empty robot travel, "
            "so request id breaks the tie."
        )
    else:
        criterion = next(name for name, left, right in zip(_CRITERIA, _score(best, context), runner_up) if left != right)
        decision = f"Chosen for {criterion}."
    reasons = [
        "Evaluated deadline violations, priority, waiting time, and empty robot travel.",
        decision,
        search,
    ]
    if context.active_request_id is not None:
        reasons.append(f"Active mission {context.active_request_id} stays first and is not rescheduled.")
    reasons.extend(entry.reason for entry in entries)
    return tuple(reasons)


def _clock(moment: datetime, now: datetime) -> datetime:
    if moment.tzinfo is None and now.tzinfo is not None:
        return moment.replace(tzinfo=now.tzinfo)
    if moment.tzinfo is not None and now.tzinfo is None:
        return moment.replace(tzinfo=None)
    return moment


def _rank(request: QueuedRequest) -> int:
    return PRIORITY_RANK[request.priority]


def _fmt(value: float) -> str:
    if value == int(value):
        return str(int(value))
    return f"{value:.3f}"
