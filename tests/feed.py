"""Builders for MBTA-shaped responses."""

from datetime import datetime, timedelta

NOW = datetime.fromisoformat("2026-12-21T17:00:00-05:00")


def at(minutes: float) -> str:
    return (NOW + timedelta(minutes=minutes)).isoformat()


def routes() -> dict:
    def route(id, name, color, order):
        return {
            "id": id,
            "type": "route",
            "attributes": {
                "long_name": name,
                "color": color,
                "text_color": "FFFFFF",
                "sort_order": order,
            },
        }

    return {
        "data": [
            route("CR-Worcester", "Framingham/Worcester Line", "80276C", 20),
            route("Red", "Red Line", "DA291C", 10),
        ]
    }


def stops() -> dict:
    stations = {
        "place-pktrm": ("Park Street", "Boston", [0, 1]),
        "place-sstat": ("South Station", "Boston", [1, 2]),
        "place-harsq": ("Harvard", "Cambridge", [1]),
        "place-hvard": ("Harvard Avenue", "Boston", [0]),
        "place-stndy": ("South Street", "Boston", [0]),
        "place-state": ("State", "Boston", [1]),
        "place-jfk": ("JFK/UMass", "Boston", [1, 2]),
    }
    return {
        "data": [
            {
                "id": f"{id}-{type}",
                "type": "stop",
                "attributes": {"name": name, "municipality": town, "vehicle_type": type},
                "relationships": {"parent_station": {"data": {"type": "stop", "id": id}}},
            }
            for id, (name, town, types) in stations.items()
            for type in types
        ],
        "included": [
            {
                "id": id,
                "type": "stop",
                "attributes": {"name": name, "municipality": town, "vehicle_type": None},
            }
            for id, (name, town, _) in stations.items()
        ],
    }


def stop_call(
    trip="t1", seq=1, route="Red", arr=None, dep=None, sched_arr=None, sched_dep=None,
    relationship=None, status=None, stop="Park Street", headsign="Alewife", name="",
):  # fmt: skip
    """One prediction, plus the resources it refers to. Times are minutes from NOW."""
    iso = lambda m: None if m is None else at(m)  # noqa: E731
    ids = {"trip": trip, "stop": f"stop-{stop}", "route": route}
    included = [
        {"type": "trip", "id": trip, "attributes": {"headsign": headsign, "name": name}},
        {"type": "stop", "id": f"stop-{stop}", "attributes": {"name": stop}},
    ]
    if sched_arr is not None or sched_dep is not None:
        ids["schedule"] = f"schedule-{trip}-{seq}"
        included.append(
            {
                "type": "schedule",
                "id": ids["schedule"],
                "attributes": {"arrival_time": iso(sched_arr), "departure_time": iso(sched_dep)},
            }
        )
    prediction = {
        "type": "prediction",
        "id": f"prediction-{trip}-{seq}",
        "attributes": {
            "arrival_time": iso(arr),
            "departure_time": iso(dep),
            "stop_sequence": seq,
            "schedule_relationship": relationship,
            "status": status,
        },
        "relationships": {
            key: {"data": {"type": key, "id": ids[key]} if key in ids else None}
            for key in ("trip", "stop", "route", "schedule")
        },
    }
    return prediction, included


def predictions(*calls) -> dict:
    return {
        "data": [prediction for prediction, _ in calls],
        "included": [item for _, included in calls for item in included],
    }
