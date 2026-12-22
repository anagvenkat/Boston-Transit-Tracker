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

An API key is optional, because the app makes about 4 requests a minute and the MBTA allows 20 without one. To use a key, set `MBTA_API_KEY`.

## How delay is measured

For each train, the app takes the MBTA's predicted time at its next stop and subtracts the scheduled time at that stop. Arrivals are only compared with arrivals, and departures with departures.

- A train is late at 5 minutes or more.
- Trains due in the next 30 minutes are shown, by whichever is earlier of their scheduled and predicted times. A train that should have left by now still appears even if it is running an hour behind.
- Some trains have a prediction but no matching schedule. Their delay is shown as unknown and left out of the typical (median) delay.
- Cancelled means a scheduled trip isn't running. The MBTA may be running extra, unscheduled trains in its place.

## Code

- `train_delays/delays.py` works out each train's next stop and delay. It does no I/O.
- `train_delays/mbta.py` fetches from the MBTA at most once every 30 seconds, and keeps the last good data if the MBTA stops responding.
- `train_delays/app.py` serves the page.

## Test it

```sh
uv run pytest
uv run ruff check
```

The tests use a stand-in for the MBTA API, so they need no network.
