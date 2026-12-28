QUEUED = "Queued"
DISPATCHED = "Dispatched"
MOVING_TO_PICKUP = "Moving to Pickup"
AWAITING_LOADING = "Awaiting Loading"
IN_TRANSIT = "In Transit"
AWAITING_UNLOADING = "Awaiting Unloading"
COMPLETED = "Completed"
PAUSED = "Paused"
FAILED = "Failed"
CANCELLED = "Cancelled"

ACTIVE_STATES = frozenset(
    {
        DISPATCHED,
        MOVING_TO_PICKUP,
        AWAITING_LOADING,
        IN_TRANSIT,
        AWAITING_UNLOADING,
        PAUSED,
    }
)
TERMINAL_STATES = frozenset({COMPLETED, FAILED, CANCELLED})

_EXECUTION = {
    QUEUED: frozenset({DISPATCHED, CANCELLED}),
    DISPATCHED: frozenset({MOVING_TO_PICKUP, PAUSED, FAILED, CANCELLED}),
    MOVING_TO_PICKUP: frozenset({AWAITING_LOADING, PAUSED, FAILED, CANCELLED}),
    AWAITING_LOADING: frozenset({IN_TRANSIT, PAUSED, FAILED, CANCELLED}),
    IN_TRANSIT: frozenset({AWAITING_UNLOADING, PAUSED, FAILED, CANCELLED}),
    AWAITING_UNLOADING: frozenset({COMPLETED, PAUSED, FAILED, CANCELLED}),
    COMPLETED: frozenset(),
    FAILED: frozenset(),
    CANCELLED: frozenset(),
}


def allowed_targets(status: str, resume_to: str | None = None) -> frozenset[str]:
    if status == PAUSED:
        targets = {FAILED, CANCELLED}
        if resume_to in ACTIVE_STATES and resume_to != PAUSED:
            targets.add(resume_to)
        return frozenset(targets)
    return _EXECUTION.get(status, frozenset())
