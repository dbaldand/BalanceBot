"""Schedulers for queued delivery requests.

Travel times stay unavailable until a caller supplies measurements from real navigation runs.
"""

from scheduling.baselines import EDF, FIFO, NEAREST_PICKUP, schedule
from scheduling.custom import CUSTOM
from scheduling.interface import (
    MapPose,
    MeasuredTravelTime,
    NoMeasuredTravelTimes,
    Schedule,
    SchedulingContext,
    Unavailable,
)

__all__ = [
    "CUSTOM",
    "EDF",
    "FIFO",
    "NEAREST_PICKUP",
    "MapPose",
    "MeasuredTravelTime",
    "NoMeasuredTravelTimes",
    "Schedule",
    "SchedulingContext",
    "Unavailable",
    "load_context",
    "schedule",
]


def __getattr__(name):
    """Load database-backed helpers only when requested.

    Keeping this import lazy prevents scheduling.interface imports from
    pulling in store while store itself is importing travel.
    """
    if name == "load_context":
        from scheduling.queue import load_context
        return load_context
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
