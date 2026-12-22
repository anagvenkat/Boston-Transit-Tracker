"""The stations riders can look up, and the search that finds them by name."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

MODES = {0: "Subway", 1: "Subway", 2: "Commuter rail"}  # By GTFS route type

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
# Words people add or leave out: "Harvard Sq" and "Harvard station" both mean Harvard.
OPTIONAL = {"station", "stop", "sq", "line", "at", "and", "opp"}


class Named(Protocol):
    @property
    def name(self) -> str: ...


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    town: str
    modes: tuple[str, ...]

    @property
    def summary(self) -> str:
        return ", ".join(filter(None, (self.town, *self.modes)))


def parse_stops(payload: dict) -> list[Stop]:
    """Merge the platforms of each station into one Stop."""
    stations = {item["id"]: item["attributes"] for item in payload.get("included", [])}
    modes: dict[str, set[int]] = {}
    for platform in payload["data"]:
        parent = platform["relationships"]["parent_station"]["data"]
        if parent and parent["id"] in stations:
            modes.setdefault(parent["id"], set()).add(platform["attributes"]["vehicle_type"])
    return [
        Stop(
            id=id,
            name=stations[id]["name"],
            town=stations[id]["municipality"] or "",
            modes=mode_names(types),
        )
        for id, types in modes.items()
    ]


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
            starts = _in(needed[0], words[:1])
            found.append(((missing, not starts, len(words), place.name), place))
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


def _in(wanted: str, words: list[str]) -> bool:
    short = SHORT.get(wanted, wanted)
    if short in SHORT.values():  # "st" means Street, not the start of State.
        return short in _short(words)
    return any(word.startswith(wanted) for word in words)
