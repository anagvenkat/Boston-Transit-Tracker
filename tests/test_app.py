from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from feed import NOW, predictions, routes, stop_call

from train_delays.app import app
from train_delays.mbta import BASE_URL, TrainFeed


class FakeMbta:
    """Stands in for the MBTA API, with a clock the test can move."""

    def __init__(self):
        self.now = NOW
        self.up = True
        self.requests = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.up:
            return httpx.Response(503)
        if request.url.path == "/routes":
            return httpx.Response(200, json=routes())
        body = predictions(
            stop_call("red", arr=7, sched_arr=0),
            stop_call(
                "wor", route="CR-Worcester", dep=2, sched_dep=2,
                stop="South Station", headsign="Worcester", name="527",
            ),
        )  # fmt: skip
        return httpx.Response(200, json=body)


@pytest.fixture
def mbta():
    return FakeMbta()


@pytest.fixture
def site(mbta):
    with TestClient(app) as client:
        fake = httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(mbta.handle))
        app.state.feed = TrainFeed(fake, clock=lambda: mbta.now)
        yield client


def test_board_shows_trains_in_boston_time(site):
    page = site.get("/")
    assert page.status_code == 200
    assert "7 min" in page.text
    assert "Updated 5:00 PM" in page.text
    assert "(527)" in page.text


def test_line_filter(site):
    page = site.get("/?line=CR-Worcester").text
    assert "to Worcester" in page
    assert "to Alewife" not in page


def test_predictions_are_requested_for_every_line(site, mbta):
    site.get("/")
    query = mbta.requests[1].url.params
    assert query["filter[route]"] == "Red,CR-Worcester"
    assert query["include"] == "schedule,stop,trip"


def test_visits_within_30_seconds_share_one_fetch(site, mbta):
    site.get("/")
    site.get("/")
    assert len(mbta.requests) == 2
    mbta.now += timedelta(seconds=30)
    site.get("/")
    assert len(mbta.requests) == 4


def test_outage_keeps_the_last_board_and_says_so(site, mbta):
    site.get("/")
    mbta.up = False
    mbta.now += timedelta(minutes=2)
    page = site.get("/")
    assert page.status_code == 200
    assert "These times are from 5:00 PM" in page.text
    assert "to Alewife" in page.text


def test_outage_with_nothing_to_show(site, mbta):
    mbta.up = False
    page = site.get("/")
    assert page.status_code == 503
    assert "no trains to show" in page.text
