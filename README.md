# Boston Transit Tracker

**See it live: <https://boston-transit-tracker.vercel.app>**

A web page that shows how late Boston's trains, buses and ferries are running right now, across the subway, Green Line, Mattapan trolley, commuter rail, buses and ferries. Built with Python and FastAPI on the [MBTA V3 API](https://www.mbta.com/developers/v3-api).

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

## Put it online

The app runs on [Vercel](https://vercel.com)'s free plan, which is for non-commercial use.

1. Sign in to Vercel with GitHub, open <https://vercel.com/new> and import this repository.
2. Under **Environment Variables**, add `MBTA_API_KEY` with a free key from <https://api-v3.mbta.com>. The site works without one, but the MBTA's limit without a key is easier to reach online.
3. Select **Deploy**.

Vercel then updates the site each time `main` changes. `[tool.vercel]` in `pyproject.toml` tells it where the app is.

## Find a station, stop or bus route

Type a name or number in the search box: `harvard`, `park st`, `mass ave`, `66` and `sl1` all work. A stop's page shows the next three trains, buses or ferries to each destination on each line, for up to two hours ahead. The MBTA often predicts less far ahead than that.

The main page draws a dot for each delay on every line. Bigger dots are more trips, and the shaded side is late.

## How delay is measured

For each trip, the app takes the MBTA's predicted time at its next stop and subtracts the scheduled time at that stop. Arrivals are only compared with arrivals, and departures with departures.

- A trip is late at 5 minutes or more.
- A stop's page measures delay at that stop instead of at the next stop.
- The main page and bus route pages show trips due in the next 30 minutes, by whichever is earlier of their scheduled and predicted times. A trip that should have left by now still appears even if it is running an hour behind.
- Some trips have a prediction but no matching schedule. Their delay is shown as unknown and left out of the typical (median) delay.
- Cancelled means a scheduled trip isn't running. The MBTA may be running shuttle buses or extra trains instead.

Buses have no all-routes delay table. That would mean downloading about 18 MB of predictions every 30 seconds, so buses are fetched one route or one stop at a time.

## Code

- `train_delays/delays.py` works out each trip's next stop and delay. It does no I/O.
- `train_delays/places.py` lists the stations and stops, and searches by name.
- `train_delays/mbta.py` fetches each page's predictions from the MBTA at most once every 30 seconds, and keeps the last good data if the MBTA stops responding.
- `train_delays/app.py` serves the pages.

The typeface is [Inter](https://rsms.me/inter/), under the SIL Open Font License in `train_delays/static/fonts/`.

## Test it

```sh
uv run pytest
uv run ruff check
```

The tests use a stand-in for the MBTA API, so they need no network.
