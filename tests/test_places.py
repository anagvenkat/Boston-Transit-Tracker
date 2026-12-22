import pytest
from feed import stops

from train_delays.places import exact, parse_stops, search

STOPS = parse_stops(stops())


def names(query):
    return [stop.name for stop in search(query, STOPS)]


def test_platforms_are_merged_into_one_station():
    [jfk] = [stop for stop in STOPS if stop.id == "place-jfk"]
    assert jfk.modes == ("Subway", "Commuter rail")
    assert jfk.town == "Boston"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("park", ["Park Street"]),
        ("Park St.", ["Park Street"]),
        ("harvard ave", ["Harvard Avenue"]),
        ("umass", ["JFK/UMass"]),
        ("harvard", ["Harvard", "Harvard Avenue"]),
        ("south station", ["South Station", "South Street"]),
        ("st", ["Park Street", "South Street"]),  # Street, not State or Station.
        ("  ", []),
        ("park harvard", []),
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
