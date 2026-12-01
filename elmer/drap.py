"""HF absorption now: NOAA SWPC's D-Region Absorption Prediction (D-RAP).

When the sun flares, X-rays thicken the D layer on the day side and it
swallows HF from the bottom up: 160 m goes first, then 80, and in a big
flare everything below 20 m or higher. A solar proton event does the same
over the poles, day and night, for days. D-RAP is NOAA's map of it, renewed
as GOES measures the X-rays (each minute) and the protons (each five), as
the highest frequency in each place that loses 1 dB going through.

The station clock shows it when something is being absorbed, and says
"no HF absorption" when nothing is. It is one of the clock's pictures from
outside: asked for only when the operator has switched those on, only while
the clock is showing, and no more often than once in ten minutes.

    services.swpc.noaa.gov/text/drap_global_frequencies.txt

A text grid: a header of '#' lines (when it is valid, the X-ray and proton
messages and warnings, the estimated recovery time), then a row of
longitudes, -178 to 178 by 4 degrees, and a row for each latitude, 89 to
-89 by 2, of MHz. Public domain (weather.gov/disclaimer). Nothing about the
operator goes with the request.
"""
import gzip
import json
import logging
import time
import urllib.request
from datetime import datetime, timezone

from . import paths

log = logging.getLogger("elmer")

URL = "https://services.swpc.noaa.gov/text/drap_global_frequencies.txt"
STORE = paths.STATE / "drap.json"
EVERY_S = 600            # once in ten minutes at most, while the clock shows
RETRY_S = 300            # after a failure; NWS asks for no more than once a minute
TIMEOUT_S = 15
# Nothing an amateur uses is touched below 160 m's bottom edge, 1.8 MHz: a
# map whose worst cell is under that is a quiet sun, and the screen is
# skipped for a line in the sky panel.
QUIET_MHZ = 1.8
HEADER = {"Product Valid At": "valid", "Estimated Recovery Time": "recovery",
          "X-RAY Message": "xray", "X-RAY Warning": "xray_warning",
          "Proton Message": "proton", "Proton Warning": "proton_warning"}

_state = {"data": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None}


def parse(text):
    """The file as {valid, recovery, xray, ..., lats, lons, grid, max}, or
    None if it is not the D-RAP table."""
    out = {v: "" for v in HEADER.values()}
    lons, lats, grid = None, [], []
    for line in text.splitlines():
        if line.startswith("#"):
            key, _, value = line[1:].partition(":")
            name = HEADER.get(key.strip())
            if name:
                out[name] = value.strip()
            continue
        if "|" in line:
            head, _, cells = line.partition("|")
            try:
                lat = float(head)
                row = [float(c) for c in cells.split()]
            except ValueError:
                continue
            lats.append(lat)
            grid.append(row)
        elif line.strip() and set(line.strip()) != {"-"} and lons is None:   # not the dashed rule
            try:
                lons = [float(c) for c in line.split()]
            except ValueError:
                continue
    if not lons or not grid or any(len(row) != len(lons) for row in grid):
        return None
    out.update(lats=lats, lons=lons, grid=grid,
               max=max(max(row) for row in grid))
    if out["valid"]:
        try:
            when = datetime.strptime(out["valid"].replace(" UTC", ""), "%Y-%m-%d %H:%M")
            out["valid"] = when.replace(tzinfo=timezone.utc).isoformat(timespec="minutes")
        except ValueError:
            pass
    return out


def at(data, lat, lon):
    """The value in the cell nearest a place, MHz."""
    i = min(range(len(data["lats"])), key=lambda n: abs(data["lats"][n] - lat))
    j = min(range(len(data["lons"])), key=lambda n: abs(((data["lons"][n] - lon + 180) % 360) - 180))
    return data["grid"][i][j]


def _fetch():
    request = urllib.request.Request(URL, headers={
        "User-Agent": "ELMER/1.0 (personal amateur radio study tool)", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        body = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def _load_store():
    if _state["data"] is None and STORE.exists():
        try:
            kept = json.loads(STORE.read_text(encoding="utf-8"))
            _state.update(data=kept["data"], fetched=kept["fetched"])
        except (OSError, ValueError, KeyError):
            pass


def current(now=None):
    """The latest D-RAP, asking NOAA again when ten minutes have passed (five
    after a failure). A failed fetch keeps the last map, with its age, and
    leaves a line in the log; with none at all, says so."""
    now = now or time.time()
    _load_store()
    wait = RETRY_S if _state["error"] else EVERY_S
    if now - max(_state["fetched"], _state["tried"]) >= wait:
        _state["tried"] = now
        try:
            data = parse(_fetch())
            if data is None:
                raise ValueError("the answer was not the D-RAP table")
            _state.update(data=data, fetched=now, error=None, failing_since=None)
            try:
                STORE.write_text(json.dumps({"data": data, "fetched": now}), encoding="utf-8")
            except OSError as exc:
                log.warning("D-RAP: could not keep the map: %s", exc)
        except Exception as exc:
            _state["error"] = str(exc) or exc.__class__.__name__
            _state["failing_since"] = _state["failing_since"] or now
            log.warning("D-RAP: NOAA SWPC did not answer (%s); %s", _state["error"],
                        "keeping the map from %d minutes ago" % ((now - _state["fetched"]) / 60)
                        if _state["data"] else "there is no map yet")
    data = _state["data"]
    out = {"ok": data is not None, "error": _state["error"],
           "failing_since": datetime.fromtimestamp(_state["failing_since"], timezone.utc).isoformat(timespec="minutes")
           if _state["failing_since"] else None}
    if data:
        out.update(data)
        out["age_minutes"] = round((now - _state["fetched"]) / 60)
        out["quiet"] = data["max"] < QUIET_MHZ
    return out
