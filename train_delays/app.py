import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from train_delays.delays import LATE_MINUTES, summarize, worst_first
from train_delays.mbta import BASE_URL, TrainFeed

HERE = Path(__file__).parent
BOSTON = ZoneInfo("America/New_York")

templates = Jinja2Templates(directory=HERE / "templates")


def clock(time: datetime) -> str:
    # %-I (no leading zero) does not exist on Windows, so strip the zero instead.
    return time.astimezone(BOSTON).strftime("%I:%M %p").lstrip("0")


templates.env.filters["clock"] = clock


@asynccontextmanager
async def lifespan(app: FastAPI):
    key = os.environ.get("MBTA_API_KEY")
    headers = {"x-api-key": key} if key else {}
    async with httpx.AsyncClient(base_url=BASE_URL, headers=headers, timeout=20) as client:
        app.state.feed = TrainFeed(client)
        yield


app = FastAPI(title="Boston train delays", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def board(request: Request, line: str = ""):
    feed: TrainFeed = request.app.state.feed
    snapshot = await feed.latest()
    context = {"snapshot": snapshot, "failing": feed.failing, "late_minutes": LATE_MINUTES}
    if snapshot:
        lines = {item.id: item for item in snapshot.lines}
        selected = lines.get(line)
        context |= {
            "lines": lines,
            "selected": selected,
            "summaries": summarize(snapshot.lines, snapshot.trains),
            "trains": worst_first(
                t for t in snapshot.trains if selected is None or t.line_id == selected.id
            ),
        }
    return templates.TemplateResponse(
        request, "board.html", context, status_code=200 if snapshot else 503
    )
