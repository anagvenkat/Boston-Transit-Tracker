"""Fetch from the MBTA V3 API, asking for each thing at most once per refresh."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from train_delays.delays import HORIZON, Line, Trip, parse_lines, parse_trips
from train_delays.places import Stop, parse_stops

BASE_URL = "https://api-v3.mbta.com"
REFRESH = timedelta(seconds=30)
CATALOG_REFRESH = timedelta(days=1)
STATION_HORIZON = timedelta(hours=2)
FORGET_AFTER = timedelta(minutes=5)
ROUTE_TYPES = "0,1,2,3,4"  # Light rail, subway, commuter rail, bus and ferry

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Catalog:
    """What exists, as opposed to what is running now."""

    lines: dict[str, Line]
    stops: dict[str, Stop]

    @property
    def main_lines(self) -> list[Line]:
        """Everything but buses. Fetching all 150 bus routes at once takes about 18 MB."""
        return [line for line in self.lines.values() if not line.is_bus]

    @property
    def stations(self) -> list[Stop]:
        return [stop for stop in self.stops.values() if not stop.bus_only]


@dataclass(frozen=True)
class Snapshot:
    trips: list[Trip]
    fetched_at: datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


class Cached[T]:
    """Keeps the latest good value, and keeps serving it if the MBTA stops answering."""

    def __init__(
        self,
        fetch: Callable[[datetime], Awaitable[T]],
        max_age: timedelta,
        clock: Callable[[], datetime],
    ):
        self._fetch = fetch
        self._max_age = max_age
        self._clock = clock
        self._lock = asyncio.Lock()
        self._value: T | None = None
        self.attempted_at: datetime | None = None
        self.failing = False

    async def latest(self) -> T | None:
        async with self._lock:  # Simultaneous visitors share one request.
            now = self._clock()
            wait = REFRESH if self.failing else self._max_age
            if self.attempted_at is None or now - self.attempted_at >= wait:
                self.attempted_at = now
                try:
                    self._value = await self._fetch(now)
                    self.failing = False
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    log.exception("Could not refresh from the MBTA")
                    self.failing = True
            return self._value


class Feed:
    def __init__(self, client: httpx.AsyncClient, clock: Callable[[], datetime] = utc_now):
        self._client = client
        self._clock = clock
        self._catalog = Cached(self._fetch_catalog, CATALOG_REFRESH, clock)
        self._boards: dict[tuple[str, str], Cached[Snapshot]] = {}

    async def catalog(self) -> Catalog | None:
        return await self._catalog.latest()

    def lines(self, lines: list[Line]) -> Cached[Snapshot]:
        """Every trip on these lines, at its next stop."""
        return self._board("filter[route]", ",".join(line.id for line in lines), HORIZON)

    def stop(self, stop: Stop) -> Cached[Snapshot]:
        """Every trip due at this stop."""
        return self._board("filter[stop]", ",".join(stop.ids), STATION_HORIZON)

    def _board(self, filter: str, ids: str, horizon: timedelta) -> Cached[Snapshot]:
        self._forget_unwatched_boards()

        async def fetch(now: datetime) -> Snapshot:
            params = {filter: ids, "include": "schedule,stop,trip"}
            predictions = await self._get("/predictions", params)
            return Snapshot(parse_trips(predictions, now, horizon), now)

        return self._boards.setdefault((filter, ids), Cached(fetch, REFRESH, self._clock))

    def _forget_unwatched_boards(self) -> None:
        cutoff = self._clock() - FORGET_AFTER
        for key, board in list(self._boards.items()):
            if board.attempted_at and board.attempted_at < cutoff:
                del self._boards[key]

    async def _fetch_catalog(self, now: datetime) -> Catalog:
        routes, stops = await asyncio.gather(
            self._get("/routes", {"filter[type]": ROUTE_TYPES}),
            self._get(
                "/stops",
                {
                    "filter[route_type]": ROUTE_TYPES,
                    "include": "parent_station",
                    "fields[stop]": "name,municipality,vehicle_type,latitude,longitude",
                },
            ),
        )
        return Catalog(
            lines={line.id: line for line in parse_lines(routes)},
            stops={stop.id: stop for stop in parse_stops(stops)},
        )

    async def _get(self, path: str, params: dict) -> dict:
        response = await self._client.get(path, params=params)
        response.raise_for_status()
        return response.json()
