import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from train_delays.delays import LATE_MINUTES, Line, next_departures, summarize, worst_first
from train_delays.mbta import BASE_URL, Feed
from train_delays.places import Stop, exact, search

HERE = Path(__file__).parent
BOSTON = ZoneInfo("America/New_York")
MAX_RESULTS = 30

templates = Jinja2Templates(directory=HERE / "templates")


def clock(time: datetime) -> str:
    # %-I (no leading zero) does not exist on Windows, so strip the zero instead.
    return time.astimezone(BOSTON).strftime("%I:%M %p").lstrip("0")


templates.env.filters["clock"] = clock
templates.env.globals["late_minutes"] = LATE_MINUTES


@asynccontextmanager
async def lifespan(app: FastAPI):
    key = os.environ.get("MBTA_API_KEY")
    headers = {"x-api-key": key} if key else {}
    async with httpx.AsyncClient(base_url=BASE_URL, headers=headers, timeout=20) as client:
        app.state.feed = Feed(client)
        yield


app = FastAPI(title="Boston transit delays", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def board(request: Request, line: str = ""):
    feed: Feed = request.app.state.feed
    catalog = await feed.catalog()
    if catalog is None:
        return unavailable(request)
    selected = catalog.lines.get(line)
    source = feed.lines([selected] if selected and selected.is_bus else catalog.main_lines)
    snapshot = await source.latest()
    trips = snapshot.trips if snapshot else []
    context = {
        "catalog": catalog,
        "snapshot": snapshot,
        "failing": source.failing,
        "selected": selected,
        "summaries": summarize(catalog.main_lines, trips),
        "trips": worst_first(t for t in trips if selected is None or t.line_id == selected.id),
    }
    return templates.TemplateResponse(
        request, "board.html", context, status_code=200 if snapshot else 503
    )


@app.get("/buses", response_class=HTMLResponse)
async def bus_routes(request: Request):
    catalog = await request.app.state.feed.catalog()
    if catalog is None:
        return unavailable(request)
    buses = [line for line in catalog.lines.values() if line.is_bus]
    groups = {
        "Silver Line": [b for b in buses if b.name.startswith("Silver Line")],
        "Frequent routes": [
            b for b in buses if b.frequent and not b.name.startswith("Silver Line")
        ],
        "Other routes": [b for b in buses if not b.frequent],
    }
    return templates.TemplateResponse(request, "buses.html", {"catalog": catalog, "groups": groups})


@app.get("/stop/{stop_id}", response_class=HTMLResponse)
async def stop_board(request: Request, stop_id: str):
    feed: Feed = request.app.state.feed
    catalog = await feed.catalog()
    if catalog is None:
        return unavailable(request)
    stop = catalog.stops.get(stop_id)
    if stop is None:
        context = {"catalog": catalog, "missing": True}
        return templates.TemplateResponse(request, "search.html", context, status_code=404)
    source = feed.stop(stop)
    snapshot = await source.latest()
    context = {
        "catalog": catalog,
        "snapshot": snapshot,
        "failing": source.failing,
        "stop": stop,
        # The MBTA can add a line before the catalog is next refreshed.
        "trips": next_departures(
            t for t in (snapshot.trips if snapshot else []) if t.line_id in catalog.lines
        ),
    }
    return templates.TemplateResponse(
        request, "stop.html", context, status_code=200 if snapshot else 503
    )


@app.get("/search", response_class=HTMLResponse)
async def search_page(request: Request, q: str = ""):
    catalog = await request.app.state.feed.catalog()
    if catalog is None:
        return unavailable(request)
    everything = [*catalog.stops.values(), *catalog.lines.values()]
    stops = sorted(search(q, catalog.stops.values()), key=lambda stop: stop.bus_only)
    lines = search(q, catalog.lines.values())
    only = [*stops, *lines] if len(stops) + len(lines) == 1 else []
    match exact(q, everything) or next(iter(only), None):
        case Stop(id=id):
            return RedirectResponse(f"/stop/{quote(id)}", status_code=303)
        case Line(id=id):
            return RedirectResponse(f"/?line={quote(id)}", status_code=303)
    context = {
        "catalog": catalog,
        "query": q,
        "lines": lines,
        "stops": stops[:MAX_RESULTS],
        "more": max(0, len(stops) - MAX_RESULTS),
    }
    return templates.TemplateResponse(request, "search.html", context)


def unavailable(request: Request) -> HTMLResponse:
    """The page shown when nothing has been fetched yet and the MBTA isn't answering."""
    return templates.TemplateResponse(request, "board.html", {"failing": True}, status_code=503)
