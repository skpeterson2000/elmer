"""The USGS's volcano lists, replayed: real data kept in tests/data, for the
tests and the guide's figures to stand in for the USGS with.

- volcanoes_elevated.json: the list of US volcanoes above normal as the
  USGS gave it on 2026-12-06: Great Sitkin at WATCH / ORANGE since July
  2021, Kilauea and Ahyi Seamount at ADVISORY / YELLOW.
- volcanoes_elevated_2026-12-08.json: the same list two days later, an
  hour after the USGS raised Kilauea to WATCH / ORANGE for episode 58 of
  the Halemaumau eruption (2026-12-08 23:43 UTC). Great Sitkin is still at
  WATCH / ORANGE from July 2021: the two cases the clock tells apart, a
  raise that is news and a level that has stood for years.

raised(now, ago) is the list of 2026-12-08 with Kilauea's raise moved to
`ago` seconds before `now`, and nothing else changed; stub(volcanoes, now)
has volcanoes._get answer with it. Nothing is asked of the USGS.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
LISTED = (DATA / "volcanoes_elevated.json").read_bytes()
RAISED = (DATA / "volcanoes_elevated_2026-12-08.json").read_bytes()
KILAUEA_RAISED = datetime(2026, 12, 8, 23, 43, 35, tzinfo=timezone.utc).timestamp()


def raised(now, ago=7200):
    """The list of 2026-12-08, Kilauea raised `ago` seconds before `now`."""
    rows = json.loads(RAISED)
    at = datetime.fromtimestamp(now - ago, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    for r in rows:
        if r["vName"] == "Kilauea":
            r["codeChangeDate"] = r["sentUtc"] = at
    return json.dumps(rows).encode()


def stub(volcanoes, now, ago=7200):
    """volcanoes._get answering with raised(now, ago)."""
    body = raised(now, ago)
    volcanoes._get = lambda url: body
