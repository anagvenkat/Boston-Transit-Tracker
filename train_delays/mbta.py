"""Fetch train data from the MBTA V3 API, at most once per REFRESH."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx

from train_delays.delays import Line, Train, parse_lines, parse_trains

BASE_URL = "https://api-v3.mbta.com"
REFRESH = timedelta(seconds=30)
TRAIN_ROUTE_TYPES = "0,1,2"  # Light rail, subway and commuter rail

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Snapshot:
    lines: list[Line]
    trains: list[Train]
    fetched_at: datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


class TrainFeed:
    """Keeps the latest snapshot in memory, and keeps serving it if the MBTA stops answering."""

    def __init__(self, client: httpx.AsyncClient, clock: Callable[[], datetime] = utc_now):
        self._client = client
        self._clock = clock
        self._lock = asyncio.Lock()
        self._snapshot: Snapshot | None = None
        self._attempted_at: datetime | None = None
        self.failing = False

    async def latest(self) -> Snapshot | None:
        async with self._lock:  # Simultaneous visitors share one request.
            now = self._clock()
            if self._attempted_at is None or now - self._attempted_at >= REFRESH:
                self._attempted_at = now
                try:
                    self._snapshot = await self._fetch(now)
                    self.failing = False
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    log.exception("Could not refresh train data from the MBTA")
                    self.failing = True
            return self._snapshot

    async def _fetch(self, now: datetime) -> Snapshot:
        routes = await self._get("/routes", {"filter[type]": TRAIN_ROUTE_TYPES})
        lines = parse_lines(routes)
        predictions = await self._get(
            "/predictions",
            {
                "filter[route]": ",".join(line.id for line in lines),
                "include": "schedule,stop,trip",
            },
        )
        return Snapshot(lines, parse_trains(predictions, now), now)

    async def _get(self, path: str, params: dict) -> dict:
        response = await self._client.get(path, params=params)
        response.raise_for_status()
        return response.json()
