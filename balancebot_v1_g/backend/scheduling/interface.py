from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Unavailable:
    """A value the scheduler cannot fill because the measurement does not exist."""

    subject: str
    reason: str


NO_TRAVEL_MEASUREMENTS = Unavailable(
    "travel_time",
    "Travel times are unavailable until real navigation measurements are collected.",
)
NO_COMPLETION_ESTIMATE = Unavailable(
    "estimated_completion",
    "Estimated completion time is unavailable because no measured travel time exists.",
)
NO_ROBOT_LOCATION = Unavailable(
    "robot_location",
    "Robot location has not been supplied.",
)


@dataclass(frozen=True)
class MapPose:
    x: float
    y: float
    yaw_rad: float | None
    frame_id: str


@dataclass(frozen=True)
class MeasuredTravelTime:
    """Travel duration with provenance. CSV durations have no timestamp."""

    seconds: float
    measured_at: datetime | None
    source: str
    status: str = "measured"

    def plus(self, other):
        dates = [t for t in (self.measured_at, other.measured_at) if t]
        estimated = "estimated" in (self.status, other.status)
        return MeasuredTravelTime(
            self.seconds + other.seconds, None if estimated else max(dates, default=None),
            f"{self.source}; {other.source}", "estimated" if estimated else "measured",
        )

    def __post_init__(self):
        if self.seconds < 0:
            raise ValueError("A measured travel time cannot be negative.")
        if not str(self.source).strip():
            raise ValueError("A measured travel time needs a source.")


class TravelTimeSource(Protocol):
    def lookup(self, origin: MapPose, destination: MapPose, payload: str | None = None) -> MeasuredTravelTime | Unavailable:
        """Return a collected measurement for this directed leg, or unavailable."""


class NoMeasuredTravelTimes:
    """A source that reports every leg as unmeasured."""

    def lookup(self, origin: MapPose, destination: MapPose, payload: str | None = None) -> Unavailable:
        return NO_TRAVEL_MEASUREMENTS


@dataclass(frozen=True)
class QueuedRequest:
    id: str
    created_at: datetime
    requester_name: str
    pickup_id: str
    pickup_name: str
    pickup_pose: MapPose | None
    destination_id: str
    destination_name: str
    destination_pose: MapPose | None
    priority: str
    deadline: datetime
    liquid: str
    quantity_ml: int


@dataclass(frozen=True)
class SchedulingContext:
    """Shared inputs for every scheduler."""

    requests: tuple[QueuedRequest, ...]
    robot_location: MapPose | Unavailable
    travel_times: TravelTimeSource
    now: datetime
    active_request_id: str | None = None


@dataclass(frozen=True)
class ScheduleEntry:
    position: int
    request_id: str
    priority: str
    deadline: datetime
    straight_line_pickup_distance_m: float | None
    travel_time: MeasuredTravelTime | Unavailable
    estimated_completion: datetime | Unavailable
    waiting_seconds: float | None = None
    empty_travel_seconds: float | None = None
    deadline_violation_seconds: float | None = None
    reason: str = ""
    pickup_status: str = ""
    delivery_status: str = ""


@dataclass(frozen=True)
class Schedule:
    algorithm: str
    available: bool
    reason: str | None
    robot_location: MapPose | Unavailable
    entries: tuple[ScheduleEntry, ...]
    reasons: tuple[str, ...] = ()
