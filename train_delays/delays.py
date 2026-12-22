"""Turn MBTA predictions into one row per trip, with its delay at its next stop."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median

LATE_MINUTES = 5
BUS = 3  # The GTFS route type
HORIZON = timedelta(minutes=30)
# A vehicle waiting at a stop keeps its prediction for a moment after the predicted time.
JUST_LEFT = timedelta(seconds=30)


@dataclass(frozen=True)
class Line:
    """A subway or rail line, a ferry or a bus route."""

    id: str
    name: str
    route: str
    """Where a bus runs, such as "Harvard Square - Nubian Station". Other names say it already."""
    type: int
    frequent: bool
    color: str
    text_color: str

    @property
    def is_bus(self) -> bool:
        return self.type == BUS


@dataclass(frozen=True)
class Trip:
    id: str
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
    trips: int
    compared: int
    late: int
    cancelled: int
    median_delay: int | None
    delays: dict[int, int]
    """How many trips are running each number of minutes late."""


def parse_lines(payload: dict) -> list[Line]:
    routes = sorted(payload["data"], key=lambda r: r["attributes"]["sort_order"])
    return [
        Line(
            id=r["id"],
            name=_line_name(r),
            route=r["attributes"]["long_name"] if r["attributes"]["type"] == BUS else "",
            type=r["attributes"]["type"],
            frequent=r["attributes"]["description"] == "Frequent Bus",
            color=f"#{r['attributes']['color']}",
            text_color=f"#{r['attributes']['text_color']}",
        )
        for r in routes
    ]


def _line_name(route: dict) -> str:
    number = route["attributes"]["short_name"]
    if route["attributes"]["type"] != BUS or not number:
        return route["attributes"]["long_name"] or route["id"]
    if number.startswith("SL"):
        return f"Silver Line {number}"
    return f"Route {number}" if number[0].isdigit() else number


def parse_trips(payload: dict, now: datetime, horizon: timedelta = HORIZON) -> list[Trip]:
    """Build one Trip per trip id, at the first stop in the payload it has yet to leave.

    Trips not due there within the horizon are left out.
    """
    included = {(item["type"], item["id"]): item for item in payload.get("included", [])}
    by_trip = defaultdict(list)
    for prediction in payload["data"]:
        by_trip[_related_id(prediction, "trip")].append(prediction)

    trips = []
    for trip_id, predictions in by_trip.items():
        predictions.sort(key=lambda p: p["attributes"]["stop_sequence"] or 0)
        for prediction in predictions:
            trip = _trip_at_stop(trip_id, prediction, included)
            if trip and _still_ahead(trip, now):
                if _within_horizon(trip, now, horizon):
                    trips.append(trip)
                break
    return trips


def summarize(lines: Iterable[Line], trips: Iterable[Trip]) -> list[LineSummary]:
    """Summarize every line that has at least one trip."""
    by_line = defaultdict(list)
    for trip in trips:
        by_line[trip.line_id].append(trip)

    summaries = []
    for line in lines:
        if not (on_line := by_line[line.id]):
            continue
        delays = [t.delay_minutes for t in on_line if t.delay_minutes is not None]
        summaries.append(
            LineSummary(
                line=line,
                trips=sum(not t.cancelled for t in on_line),
                compared=len(delays),
                late=sum(t.is_late for t in on_line),
                cancelled=sum(t.cancelled for t in on_line),
                median_delay=round(median(delays)) if delays else None,
                delays=dict(sorted(Counter(delays).items())),
            )
        )
    return summaries


def worst_first(trips: Iterable[Trip]) -> list[Trip]:
    """Cancelled trips, then the latest, then trips with no delay to report."""

    def key(trip: Trip):
        delay = trip.delay_minutes
        return (not trip.cancelled, delay is None, -(delay or 0), trip.id)

    return sorted(trips, key=key)


def next_departures(trips: Iterable[Trip], per_destination: int = 3) -> list[Trip]:
    """The next few trips to each destination on each line, soonest first.

    Cancelled trips are shown but don't use up a place, since nobody can catch them.
    """

    def due(trip: Trip) -> datetime:
        return trip.expected or trip.scheduled or datetime.min.replace(tzinfo=UTC)

    shown = []
    counts = defaultdict(int)
    for trip in sorted(trips, key=due):
        direction = (trip.line_id, trip.destination)
        if counts[direction] < per_destination:
            shown.append(trip)
            counts[direction] += not trip.cancelled
    return shown


def _trip_at_stop(trip_id: str, prediction: dict, included: dict) -> Trip | None:
    attributes = prediction["attributes"]
    relationship = attributes["schedule_relationship"]
    status = attributes["status"] or ""
    has_time = attributes["arrival_time"] or attributes["departure_time"]
    cancelled = relationship == "CANCELLED"
    if relationship == "SKIPPED" or not (has_time or status or cancelled):
        return None  # The trip will not serve this stop.

    schedule = included.get(("schedule", _related_id(prediction, "schedule")))
    planned = schedule["attributes"] if schedule else {}
    trip = included.get(("trip", trip_id), {}).get("attributes", {})
    stop = included.get(("stop", _related_id(prediction, "stop")), {}).get("attributes", {})
    times = attributes if has_time else planned
    departing, scheduled, expected = _comparable_times(attributes, planned)
    return Trip(
        id=trip_id,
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


def _still_ahead(trip: Trip, now: datetime) -> bool:
    if trip.expected:
        return trip.expected >= now - JUST_LEFT
    if trip.cancelled:
        return trip.scheduled is not None and trip.scheduled >= now
    return True  # Only a status such as "Delayed": its scheduled time may already have passed.


def _within_horizon(trip: Trip, now: datetime, horizon: timedelta) -> bool:
    # The earlier time is used so that a trip running an hour late is not hidden.
    times = [t for t in (trip.scheduled, trip.expected) if t]
    return not times or min(times) <= now + horizon


def _time(attributes: dict, kind: str) -> datetime | None:
    value = attributes.get(kind)
    return datetime.fromisoformat(value) if value else None


def _related_id(item: dict, name: str) -> str | None:
    data = item["relationships"].get(name, {}).get("data")
    return data["id"] if data else None
