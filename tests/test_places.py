import pytest
from feed import route, stops

from train_delays.delays import parse_lines
from train_delays.places import exact, parse_stops, search

STOPS = parse_stops(stops())


def names(query):
    return [stop.name for stop in search(query, STOPS)]


def test_platforms_are_merged_into_one_station():
    [jfk] = [stop for stop in STOPS if stop.id == "place-jfk"]
    assert jfk.modes == ("Subway", "Commuter rail")
    assert jfk.town == "Boston"
    assert jfk.ids == ("place-jfk",)


def test_same_named_bus_stops_are_merged_only_when_close_together():
    corners = [stop.ids for stop in STOPS if stop.name == "Washington St @ Williams St"]
    assert corners == [("62", "63"), ("61187",)]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("park", ["Park Street", "Harvard St @ Park Rd"]),
        ("Park St.", ["Park Street", "Harvard St @ Park Rd"]),
        ("harvard ave", ["Harvard Avenue"]),
        ("umass", ["JFK/UMass"]),
        ("harvard", ["Harvard", "Harvard Avenue", "Harvard St @ Park Rd"]),
        ("south station", ["South Station", "South Street"]),
        ("sta", ["State", "South Station"]),
        ("park harvard st", ["Harvard St @ Park Rd"]),  # St means Street, not State.
        ("  ", []),
        ("park south", []),
    ],
)
def test_search(query, expected):
    assert names(query) == expected


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Harvard", "Harvard"),
        ("harvard sq", "Harvard"),
        ("harvard station", "Harvard"),
        ("south station", "South Station"),
        ("south st", "South Street"),
        ("har", None),
        ("", None),
    ],
)
def test_exact(query, expected):
    match = exact(query, STOPS)
    assert (match and match.name) == expected


def test_whole_words_come_before_words_that_only_start_the_same():
    lines = parse_lines(
        {
            "data": [
                route("CR-Greenbush", "Greenbush Line", "80276C", 1, 2),
                route("Green-B", "Green Line B", "00843D", 2, 0),
            ]
        }
    )
    assert [line.id for line in search("green line", lines)] == ["Green-B", "CR-Greenbush"]
