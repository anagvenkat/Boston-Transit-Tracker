"""The stations and stops riders can look up, and the search that finds them by name."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

MODES = {0: "Subway", 1: "Subway", 2: "Commuter rail", 3: "Bus", 4: "Ferry"}  # By GTFS route type

SHORT = {
    "street": "st",
    "saint": "st",
    "avenue": "ave",
    "av": "ave",
    "road": "rd",
    "square": "sq",
    "center": "ctr",
    "centre": "ctr",
}
# Two sides of a street share a name, but so do a few corners miles apart. This is about 300 m.
NEARBY_DEGREES = 0.003

# Words people add or leave out: "Harvard Sq" and "Harvard station" both mean Harvard.
OPTIONAL = {"station", "stop", "sq", "line", "route", "bus", "at", "and", "opp"}


class Named(Protocol):
    @property
    def name(self) -> str: ...


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    town: str
    modes: tuple[str, ...]
    ids: tuple[str, ...]
    """What to ask the MBTA for: a station, or the bus stops on each side of a street."""

    @property
    def bus_only(self) -> bool:
        return self.modes == ("Bus",)

    @property
    def summary(self) -> str:
        return ", ".join(filter(None, (self.town, *self.modes)))


def parse_stops(payload: dict) -> list[Stop]:
    """Merge the platforms of each station, and the same-named bus stops at each corner."""
    stations = {item["id"]: item for item in payload.get("included", [])}
    platforms = defaultdict(list)
    corners = defaultdict(list)
    for item in payload["data"]:
        parent = item["relationships"]["parent_station"]["data"]
        if parent and parent["id"] in stations:
            platforms[parent["id"]].append(item)
        else:
            attributes = item["attributes"]
            groups = corners[attributes["name"], attributes["municipality"]]
            group = next((group for group in groups if _near(group[0], item)), None)
            if group:
                group.append(item)
            else:
                groups.append([item])
    return [
        *(_stop([stations[id]], served_by=items) for id, items in platforms.items()),
        *(_stop(group, served_by=group) for groups in corners.values() for group in groups),
    ]


def _stop(items: list[dict], served_by: list[dict]) -> Stop:
    return Stop(
        id=items[0]["id"],
        name=items[0]["attributes"]["name"],
        town=items[0]["attributes"]["municipality"] or "",
        modes=mode_names(item["attributes"]["vehicle_type"] for item in served_by),
        ids=tuple(item["id"] for item in items),
    )


def _near(a: dict, b: dict) -> bool:
    return all(
        abs(a["attributes"][axis] - b["attributes"][axis]) < NEARBY_DEGREES
        for axis in ("latitude", "longitude")
    )


def mode_names(types: Iterable[int | None]) -> tuple[str, ...]:
    present = set(types)
    return tuple(dict.fromkeys(name for type, name in MODES.items() if type in present))


def search[T: Named](query: str, places: Iterable[T]) -> list[T]:
    """Places whose names contain every word of the query, or words starting with them."""
    wanted = _words(query)
    needed = _essential(wanted)
    if not needed:
        return []
    found = []
    for place in places:
        words = _words(place.name)
        if all(_in(word, words) for word in needed):
            missing = sum(not _in(word, words) for word in wanted)
            partial = sum(not _in(word, words, whole=True) for word in needed)
            starts = _in(needed[0], words[:1])
            found.append(((missing, partial, not starts, len(words), place.name), place))
    return [place for _, place in sorted(found, key=lambda item: item[0])]


def exact[T: Named](query: str, places: Iterable[T]) -> T | None:
    """The one place the query names in full, if there is exactly one."""
    places = list(places)
    for simplify in (_short, lambda words: _essential(_short(words))):
        wanted = simplify(_words(query))
        matches = [place for place in places if wanted and simplify(_words(place.name)) == wanted]
        if matches:
            return matches[0] if len(matches) == 1 else None
    return None


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", text.lower()))


def _short(words: list[str]) -> list[str]:
    return [SHORT.get(word, word) for word in words]


def _essential(words: list[str]) -> list[str]:
    return [word for word in words if SHORT.get(word, word) not in OPTIONAL] or words


def _in(wanted: str, words: list[str], whole: bool = False) -> bool:
    short = SHORT.get(wanted, wanted)
    if short in SHORT.values():  # "st" means Street, not the start of State.
        return short in _short(words)
    return wanted in words or (not whole and any(word.startswith(wanted) for word in words))
