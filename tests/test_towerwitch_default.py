#!/usr/bin/env python3
"""TowerWitch's placeholders are not a position, and not repeaters.

    python3 tests/test_towerwitch_default.py

Two things TowerWitch leaves on disk before it knows anything, which ELMER
read as knowledge:

- Its state file, holding the Minneapolis default (44.9778, -93.2650) it
  starts from. Make Contact told an operator at EN26uo that "TowerWitch's
  last known position is 198 km from it" - from a place TowerWitch had
  never been.
- radio_cache files of its seed list: seven machines around Brainerd and
  St. Cloud, written under whatever position was asked about. A station
  typed in anywhere would be shown Brainerd's repeaters as found there.

A real position in the state file, the default written as a fix, and a real
cached lookup beside a seed file are all still read. Nothing here touches
the network; the TowerWitch folder is made up in a temporary directory.
"""
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
from elmer import repeaters  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + label + ("" if ok else f"  got {got!r} want {want!r}"))
    if not ok:
        FAILS.append(label)


def folder(tmp, state, caches=()):
    tw = Path(tmp) / "TowerWitch"
    (tw / "radio_cache").mkdir(parents=True, exist_ok=True)
    (tw / "towerwitch_state.json").write_text(json.dumps(state))
    for name, rows in caches:
        (tw / "radio_cache" / name).write_text(json.dumps({"timestamp": "2026-11-30T12:00:00", "data": rows}))
    return tw


NOW = datetime.now().isoformat()
SEED = [{"call": "W0BTO", "frequency": 146.76, "output": 146.76, "lat": 46.3583, "lon": -94.2003},
        {"call": "KC0TZF", "output": 147.3, "lat": 45.9763, "lon": -94.3625},
        {"call": "W0AIH", "output": 444.025, "lat": 46.3583, "lon": -94.2003},
        {"call": "W0RTN", "output": 444.55, "lat": 45.5372, "lon": -94.1653}]
REAL = [{"call": "K7ABC", "output": 146.94, "lat": 45.68, "lon": -111.04},
        {"call": "W0BTO", "output": 146.76, "lat": 46.3583, "lon": -94.2003}]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        print("\n-- the state file --")
        tw = folder(tmp, {"last_lat": 44.9778, "last_lon": -93.265, "timestamp": NOW})
        check("the Minneapolis default is not a last known position", repeaters.last_position(tw), None)
        folder(tmp, {"last_lat": 44.97781, "last_lon": -93.26502, "timestamp": NOW})
        check("  nor is it a hair off, as a float written back", repeaters.last_position(tw), None)
        folder(tmp, {"last_lat": 44.9778, "last_lon": -93.265, "timestamp": NOW,
                     "last_fallback": False, "last_fix_mode": 3})
        check("the same place written as a 3D fix is read",
              (repeaters.last_position(tw) or {}).get("lat"), 44.9778)
        folder(tmp, {"last_lat": 46.5983, "last_lon": -94.3154, "timestamp": NOW})
        check("a real place is read as before",
              (repeaters.last_position(tw) or {}).get("lat"), 46.5983)

        print("\n-- the cached lookups --")
        folder(tmp, {"last_lat": 46.5983, "last_lon": -94.3154, "timestamp": NOW},
               [("repeaters_46.600_-94.300_50.json", SEED)])
        check("a cache of nothing but the seed list is passed over", repeaters.from_towerwitch(tw), [])
        folder(tmp, {"last_lat": 46.5983, "last_lon": -94.3154, "timestamp": NOW},
               [("repeaters_45.680_-111.040_50.json", REAL)])
        check("a real lookup beside it is read, seed calls and all",
              sorted(r["call"] for r in repeaters.from_towerwitch(tw)), ["K7ABC", "W0BTO"])
        check("the seed list is recognized with its outputs written as text",
              repeaters.is_seed([{"call": "k0lfd", "output": "145.350"}]), True)
        check("an empty list is not the seed", repeaters.is_seed([]), False)

    if FAILS:
        print(f"\n{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("\nall passed")


if __name__ == "__main__":
    main()
