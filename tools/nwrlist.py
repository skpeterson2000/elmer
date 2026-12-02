#!/usr/bin/env python3
"""Build data/nwr/ccl.json, NOAA Weather Radio's transmitters and the counties
each one covers, which the station clock's weather warnings are worked out
from (elmer/nwr.py).

    python3 tools/nwrlist.py            # read NOAA's list and write the file
    python3 tools/nwrlist.py CCL.js     # from a copy already taken

The source is NOAA's NWR County Coverage Listing
(weather.gov/nwr/county_coverage), whose data is the script
weather.gov/source/nwr/JS/CCL.js. It is fetched once by whoever runs this,
for each release, never by a unit unasked: a unit carries the file this
writes, and reads NOAA's list again for itself only once a month, only with
the station clock's pictures from outside switched on (nwr.refresh).

A list that comes back short is refused (nwr.MIN_ROWS, nwr.MIN_TX), and
this stops rather than write it.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from elmer import nwr  # noqa: E402

OUT = ROOT / "data" / "nwr" / "ccl.json"


def main(path=None):
    text = Path(path).read_text(encoding="utf-8", errors="replace") if path else nwr._fetch()
    data = nwr.parse(text)
    if data is None:
        sys.exit("Not the whole list: fewer than %d rows or %d transmitters. Nothing written."
                 % (nwr.MIN_ROWS, nwr.MIN_TX))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    states = {row[1] for row in data["cover"]}
    out_of_service = sum(1 for t in data["tx"].values() if t["status"] == "OUT OF SERVICE")
    print("%s: %d rows, %d transmitters (%d out of service), %d states and territories, %d KB"
          % (OUT.relative_to(ROOT), len(data["cover"]), len(data["tx"]), out_of_service, len(states),
             OUT.stat().st_size // 1024))


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit(__doc__)
    main(sys.argv[1] if len(sys.argv) == 2 else None)
