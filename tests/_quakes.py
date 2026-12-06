"""The USGS's earthquakes, replayed: real data kept in tests/data, for the
tests and the guide's figures to stand in for the USGS with.

- quakes_feed.json.gz: the whole world's M2.5+ of the last day, as the
  USGS gave it on 2026-12-06 (2.5_day.geojson).
- quake_ridgecrest.json.gz: the details of the 2019 Ridgecrest M7.1
  (ci38457511), PAGER yellow, with its ShakeMaps.
- quake_ridgecrest_mmi.covjson.gz and quake_ridgecrest_cont_mmi.json.gz:
  its preferred ShakeMap's low-resolution intensity grid and its intensity
  contours, as the USGS publishes them.

stub(quakes, now) puts Ridgecrest in the day's feed as though it had
struck `ago` seconds before `now`, and has quakes._get answer every address
from these files - the feed, the details, the grid and the contours - and
anything else as a quake with no products. Nothing is asked of the USGS.
"""
import gzip
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
RIDGECREST = (35.7695, -117.5993333)


def _read(name):
    return gzip.decompress((DATA / name).read_bytes())


def ridgecrest():
    return json.loads(_read("quake_ridgecrest.json.gz"))


def files(now, ago=1800):
    """Every address the module would ask, and what the USGS gave for it."""
    from elmer import quakes
    rc = ridgecrest()
    props = dict(rc["properties"])
    props.update(time=int((now - ago) * 1000), updated=int((now - ago + 600) * 1000),
                 detail="https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/ci38457511.geojson")
    props.pop("products", None)
    feed = json.loads(_read("quakes_feed.json.gz"))
    # The day's feed is the day it was taken; its quakes are moved with Ridgecrest, so they are a day old at most.
    newest = max(f["properties"]["time"] for f in feed["features"])
    for f in feed["features"]:
        f["properties"]["time"] += int(now * 1000) - newest - 60000
        f["properties"]["updated"] = f["properties"]["time"] + 60000
    feed["features"].append({"type": "Feature", "id": "ci38457511", "properties": props, "geometry": rc["geometry"]})
    sm = rc["properties"]["products"]["shakemap"][0]["contents"]
    return {quakes.FEED: json.dumps(feed).encode(), props["detail"]: json.dumps(rc).encode(),
            sm["download/coverage_mmi_low_res.covjson"]["url"]: _read("quake_ridgecrest_mmi.covjson.gz"),
            sm["download/cont_mmi.json"]["url"]: _read("quake_ridgecrest_cont_mmi.json.gz")}


def stub(quakes, now, ago=1800, asked=None):
    """quakes._get answering from the files; the addresses asked go in `asked`."""
    held = files(now, ago)
    nothing = json.dumps({"properties": {"products": {}}}).encode()

    def get(url, modified=None):
        if asked is not None:
            asked.append(url)
        return held.get(url, nothing), "Sun, 06 Dec 2026 16:00:00 GMT"
    quakes._get = get
    return held
