"""Turn MBTA predictions into one row per train, with its delay at its next stop."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median

LATE_MINUTES = 5
HORIZON = timedelta(minutes=30)
# A train sitting at a platform keeps its prediction for a moment after the predicted time.
JUST_LEFT = timedelta(seconds=30)


@dataclass(frozen=True)
class Line:
    id: str
    name: str
    color: str
    text_color: str


@dataclass(frozen=True)
class Train:
    trip_id: str
    line_id: str
    number: str
    destination: str
    next_stop: str
    scheduled: datetime | None
    expected: datetime | None
    departing: bool
    """True when the time shown is a departure, as at the first stop of a trip."""
    terminates: bool
    """True when next_stop is the end of the trip, so nobody can board there."""
    status: str
    cancelled: bool

    @property
    def delay_minutes(self) -> int | None:
        """Minutes behind schedule (negative when early), or None with nothing to compare."""
        if self.cancelled or self.scheduled is None or self.expected is None:
            return None
        return round((self.expected - self.scheduled).total_seconds() / 60)

    @property
    def is_late(self) -> bool:
        return self.delay_minutes is not None and self.delay_minutes >= LATE_MINUTES


@dataclass(frozen=True)
class LineSummary:
    line: Line
    trains: int
    compared: int
    late: int
    cancelled: int
    median_delay: int | None


def parse_lines(payload: dict) -> list[Line]:
    routes = sorted(payload["data"], key=lambda r: r["attributes"]["sort_order"])
    return [
        Line(
            id=r["id"],
            name=r["attributes"]["long_name"] or r["id"],
            color=f"#{r['attributes']['color']}",
            text_color=f"#{r['attributes']['text_color']}",
        )
        for r in routes
    ]


def parse_trains(payload: dict, now: datetime, horizon: timedelta = HORIZON) -> list[Train]:
    """Build one Train per trip, at the first stop in the payload it has yet to leave.

    Trains not due there within the horizon are left out.
    """
    included = {(item["type"], item["id"]): item for item in payload.get("included", [])}
    by_trip = defaultdict(list)
    for prediction in payload["data"]:
        by_trip[_related_id(prediction, "trip")].append(prediction)

    trains = []
    for trip_id, predictions in by_trip.items():
        predictions.sort(key=lambda p: p["attributes"]["stop_sequence"] or 0)
        for prediction in predictions:
            train = _train_at_stop(trip_id, prediction, included)
            if train and _still_ahead(train, now):
                if _within_horizon(train, now, horizon):
                    trains.append(train)
                break
    return trains


def summarize(lines: Iterable[Line], trains: Iterable[Train]) -> list[LineSummary]:
    """Summarize every line that has at least one train."""
    by_line = defaultdict(list)
    for train in trains:
        by_line[train.line_id].append(train)

    summaries = []
    for line in lines:
        if not (on_line := by_line[line.id]):
            continue
        delays = [t.delay_minutes for t in on_line if t.delay_minutes is not None]
        summaries.append(
            LineSummary(
                line=line,
                trains=sum(not t.cancelled for t in on_line),
                compared=len(delays),
                late=sum(t.is_late for t in on_line),
                cancelled=sum(t.cancelled for t in on_line),
                median_delay=round(median(delays)) if delays else None,
            )
        )
    return summaries


def worst_first(trains: Iterable[Train]) -> list[Train]:
    """Cancelled trains, then the latest, then trains with no delay to report."""

    def key(train: Train):
        delay = train.delay_minutes
        return (not train.cancelled, delay is None, -(delay or 0), train.trip_id)

    return sorted(trains, key=key)


def next_departures(trains: Iterable[Train], per_destination: int = 3) -> list[Train]:
    """The next few trains to each destination on each line, soonest first.

    Cancelled trains are shown but don't use up a place, since nobody can catch them.
    """

    def due(train: Train) -> datetime:
        return train.expected or train.scheduled or datetime.min.replace(tzinfo=UTC)

    shown = []
    counts = defaultdict(int)
    for train in sorted(trains, key=due):
        direction = (train.line_id, train.destination)
        if counts[direction] < per_destination:
            shown.append(train)
            counts[direction] += not train.cancelled
    return shown


def _train_at_stop(trip_id: str, prediction: dict, included: dict) -> Train | None:
    attributes = prediction["attributes"]
    relationship = attributes["schedule_relationship"]
    status = attributes["status"] or ""
    has_time = attributes["arrival_time"] or attributes["departure_time"]
    cancelled = relationship == "CANCELLED"
    if relationship == "SKIPPED" or not (has_time or status or cancelled):
        return None  # The train will not serve this stop.

    schedule = included.get(("schedule", _related_id(prediction, "schedule")))
    planned = schedule["attributes"] if schedule else {}
    trip = included.get(("trip", trip_id), {}).get("attributes", {})
    stop = included.get(("stop", _related_id(prediction, "stop")), {}).get("attributes", {})
    times = attributes if has_time else planned
    departing, scheduled, expected = _comparable_times(attributes, planned)
    return Train(
        trip_id=trip_id,
        line_id=_related_id(prediction, "route"),
        number=trip.get("name") or "",
        destination=trip.get("headsign") or "",
        next_stop=stop.get("name") or "",
        scheduled=scheduled,
        expected=expected,
        departing=departing,
        terminates=bool(times.get("arrival_time")) and not times.get("departure_time"),
        status=status,
        cancelled=cancelled,
    )


def _comparable_times(
    predicted: dict, planned: dict
) -> tuple[bool, datetime | None, datetime | None]:
    """Pick arrival or departure so that like is compared with like."""
    kinds = ("arrival_time", "departure_time")
    for sources in ((predicted, planned), (predicted,), (planned,)):
        for kind in kinds:
            if all(source.get(kind) for source in sources):
                return kind == "departure_time", _time(planned, kind), _time(predicted, kind)
    return False, None, None


def _still_ahead(train: Train, now: datetime) -> bool:
    if train.expected:
        return train.expected >= now - JUST_LEFT
    if train.cancelled:
        return train.scheduled is not None and train.scheduled >= now
    return True  # Only a status such as "Delayed": its scheduled time may already have passed.


def _within_horizon(train: Train, now: datetime, horizon: timedelta) -> bool:
    # The earlier time is used so that a train running an hour late is not hidden.
    times = [t for t in (train.scheduled, train.expected) if t]
    return not times or min(times) <= now + horizon


def _time(attributes: dict, kind: str) -> datetime | None:
    value = attributes.get(kind)
    return datetime.fromisoformat(value) if value else None


def _related_id(item: dict, name: str) -> str | None:
    data = item["relationships"].get(name, {}).get("data")
    return data["id"] if data else None
