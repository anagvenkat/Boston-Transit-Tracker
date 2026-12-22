# Boston Transit Tracker

A web page that shows how late Boston's trains are running right now, across the subway, Green Line, Mattapan trolley and commuter rail. Built with Python and FastAPI on the [MBTA V3 API](https://www.mbta.com/developers/v3-api).

## Run it

You need [uv](https://docs.astral.sh/uv/), which installs Python and the packages for you. On Windows, install it from PowerShell, then open a new terminal:

```powershell
winget install --id=astral-sh.uv -e
```

Then, in the project folder (in VS Code: **Terminal > New Terminal**):

```sh
uv run uvicorn train_delays.app:app --reload
```

Open <http://127.0.0.1:8000>. The page refreshes itself every 30 seconds.

An API key is optional, because each page you have open makes 2 requests a minute and the MBTA allows 20 without one. To use a key, set `MBTA_API_KEY`.

## Find a station

Type a name in the search box: `harvard`, `park st` and `umass` all work. A station's page shows the next three trains to each destination on each line, for up to two hours ahead. The MBTA often predicts less far ahead than that.

## How delay is measured

For each train, the app takes the MBTA's predicted time at its next stop and subtracts the scheduled time at that stop. Arrivals are only compared with arrivals, and departures with departures.

- A train is late at 5 minutes or more.
- A station's page measures delay at that station instead of at the next stop.
- The main page shows trains due in the next 30 minutes, by whichever is earlier of their scheduled and predicted times. A train that should have left by now still appears even if it is running an hour behind.
- Some trains have a prediction but no matching schedule. Their delay is shown as unknown and left out of the typical (median) delay.
- Cancelled means a scheduled trip isn't running. The MBTA may be running shuttle buses or extra trains instead.

## Code

- `train_delays/delays.py` works out each train's next stop and delay. It does no I/O.
- `train_delays/places.py` lists the stations and searches them by name.
- `train_delays/mbta.py` fetches each page's trains from the MBTA at most once every 30 seconds, and keeps the last good data if the MBTA stops responding.
- `train_delays/app.py` serves the pages.

## Test it

```sh
uv run pytest
uv run ruff check
```

The tests use a stand-in for the MBTA API, so they need no network.
