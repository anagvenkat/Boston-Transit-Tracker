from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from feed import NOW, predictions, routes, stop_call, stops

from train_delays.app import app
from train_delays.mbta import BASE_URL, Feed


class FakeMbta:
    """Stands in for the MBTA API, with a clock the test can move."""

    def __init__(self):
        self.now = NOW
        self.up = True
        self.requests = []
        self.at_stop = predictions(
            stop_call("north", dep=9, sched_dep=2),
            stop_call("south", arr=3, dep=4, sched_arr=3, headsign="Ashmont"),
        )

    def boards_requested(self) -> list[httpx.QueryParams]:
        return [r.url.params for r in self.requests if r.url.path == "/predictions"]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.up:
            return httpx.Response(503)
        if request.url.path == "/routes":
            return httpx.Response(200, json=routes())
        if request.url.path == "/stops":
            return httpx.Response(200, json=stops())
        if request.url.params.get("filter[stop]"):
            return httpx.Response(200, json=self.at_stop)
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
        app.state.feed = Feed(fake, clock=lambda: mbta.now)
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
    [query] = mbta.boards_requested()
    assert query["filter[route]"] == "Red,CR-Worcester,Boat-F4"
    assert query["include"] == "schedule,stop,trip"


def test_visits_within_30_seconds_share_one_fetch(site, mbta):
    site.get("/")
    site.get("/")
    assert len(mbta.boards_requested()) == 1
    mbta.now += timedelta(seconds=30)
    site.get("/")
    assert len(mbta.boards_requested()) == 2


def test_lines_and_stations_are_fetched_once_a_day(site, mbta):
    site.get("/")
    mbta.now += timedelta(hours=23)
    site.get("/")
    assert [r.url.path for r in mbta.requests].count("/stops") == 1
    mbta.now += timedelta(hours=1)
    site.get("/")
    assert [r.url.path for r in mbta.requests].count("/stops") == 2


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
    assert "nothing to show" in page.text


def test_recovers_within_30_seconds_of_an_outage_at_startup(site, mbta):
    mbta.up = False
    site.get("/")
    mbta.up = True
    mbta.now += timedelta(seconds=30)
    assert "to Alewife" in site.get("/").text


def test_station_page_lists_trains_soonest_first(site, mbta):
    page = site.get("/stop/place-pktrm")
    assert page.status_code == 200
    assert page.text.index("to Ashmont") < page.text.index("to Alewife")
    assert "Boston, Subway" in page.text
    [query] = mbta.boards_requested()
    assert query["filter[stop]"] == "place-pktrm"


def test_station_page_marks_trains_that_end_there(site, mbta):
    mbta.at_stop = predictions(stop_call(arr=3, sched_arr=3))
    assert "(ends here)" in site.get("/stop/place-pktrm").text


def test_station_with_no_trains_links_to_the_timetable(site, mbta):
    mbta.at_stop = predictions()
    page = site.get("/stop/place-sstat")
    assert page.status_code == 200
    assert "https://www.mbta.com/stops/place-sstat" in page.text


def test_unknown_station_is_never_sent_to_the_mbta(site, mbta):
    assert site.get("/stop/nowhere").status_code == 404
    assert mbta.boards_requested() == []


@pytest.mark.parametrize(
    ("query", "url"),
    [
        ("harvard", "/stop/place-harsq"),
        ("umass", "/stop/place-jfk"),
        ("red line", "/?line=Red"),
        ("1", "/?line=1"),
        ("1 bus", "/?line=1"),
        ("sl1", "/?line=741"),
        ("harvard park", "/stop/187"),
    ],
)
def test_search_goes_straight_to_a_clear_match(site, query, url):
    response = site.get("/search", params={"q": query}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == url


def test_search_lists_several_matches(site):
    page = site.get("/search?q=har").text
    assert "/stop/place-harsq" in page
    assert "/stop/place-hvard" in page


@pytest.mark.parametrize("query", ["", "zzz", "<script>alert(1)</script>"])
def test_search_without_matches(site, query):
    page = site.get("/search", params={"q": query})
    assert page.status_code == 200
    assert "No matches" in page.text
    assert "<script>alert" not in page.text


def test_stations_are_listed_before_bus_stops(site):
    page = site.get("/search?q=har").text
    assert page.index("/stop/place-hvard") < page.index("/stop/187")


def test_bus_route_asks_only_for_that_route(site, mbta):
    page = site.get("/?line=1")
    assert page.status_code == 200
    assert "Harvard Square - Nubian Station" in page.text
    [query] = mbta.boards_requested()
    assert query["filter[route]"] == "1"


def test_bus_routes_are_listed(site, mbta):
    page = site.get("/buses").text
    for name in ("Silver Line SL1", "Route 1", "CT3"):
        assert name in page
    assert "Red Line" not in page
    assert mbta.boards_requested() == []


def test_bus_stop_asks_for_both_sides_of_the_street(site, mbta):
    site.get("/stop/62")
    [query] = mbta.boards_requested()
    assert query["filter[stop]"] == "62,63"


def test_headline_counts_late_trips(site):
    page = site.get("/").text
    assert "1 of 2 trips is running late" in page
    assert 'title="1 trip: 7 min"' in page


def test_line_with_nothing_running_says_so(site):
    assert "Nothing is due on the Charlestown Ferry" in site.get("/?line=Boat-F4").text


def test_station_page_counts_down(site):
    page = site.get("/stop/place-pktrm").text
    assert "9 min" in page
    assert "3 min" in page
