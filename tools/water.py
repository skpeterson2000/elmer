#!/usr/bin/env python3
"""Turn Natural Earth's lakes and rivers into the water the station clock's
radar draws round the QTH.

    python3 tools/water.py <folder with the source files>

Sources, public domain, from Natural Earth
(https://github.com/nvkelso/natural-earth-vector, geojson/):
    ne_10m_lakes.geojson
    ne_10m_rivers_lake_centerlines.geojson

The radar's map is a few hundred miles across, darkened so the rain is what
the eye goes to, and on it a lake was only a faint tint in the relief. People
find their way on a map by its water - Lake Superior, Mille Lacs, the
Mississippi, the Colorado - so the lakes are filled as water and the rivers
drawn. It takes the 1:10,000,000 lakes, not the 1:50,000,000 the reach map
fills, because the coarser set has none of the lakes a Minnesota operator
steers by but Superior, Red and the Lake of the Woods.

The file is {"lakes": rings, "rivers": lines, "major": lines}: the lakes'
rings, holes and all, for the page to fill with the even-odd rule, so an
island comes out land; the rivers Natural Earth ranks 6 to 8 (the St. Croix,
the Minnesota, the Gila); and the rivers it ranks 5 or better (the
Mississippi, the Colorado, the Rio Grande), drawn heavier. Its lines that run
through a lake are left out, because the lake is drawn. Only the water a
radar view can reach is kept: the radar's regions, widened by half a view.
The kiosks have no network, so this ships with the program.
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from borders import lines_of  # noqa: E402
from land import rings_of  # noqa: E402

OUT = ROOT / "elmer" / "static" / "maps" / "water-10m.json"
QUANTUM = 0.02       # degrees; about two pixels on the radar's map
MAJOR_RANK = 5       # Natural Earth's scalerank: this or lower is drawn heavier
LEAST_RANK = 8       # past this a river is a creek at this scale


def boxes():
    """The radar's regions, each widened by half a view, as west, east,
    south, north: the view is VIEW_HALF_LAT each way, and twice as wide in
    miles, which is widest in longitude at the region's poleward edge."""
    from elmer.radar import REGIONS, VIEW_HALF_LAT
    out = []
    for r in REGIONS:
        w, e, s, n = r["box"]
        edge = min(85.0, max(abs(s), abs(n)) + VIEW_HALF_LAT)
        half_lon = VIEW_HALF_LAT * 2 / max(0.2, math.cos(math.radians(edge)))
        out.append((w - half_lon, e + half_lon, s - VIEW_HALF_LAT, n + VIEW_HALF_LAT))
    return out


def reached(line, regions):
    return any(any(w <= x <= e and s <= y <= n for x, y in line) for w, e, s, n in regions)


def main(src):
    src = Path(src)
    regions = boxes()
    lakes_src = json.loads((src / "ne_10m_lakes.geojson").read_text(encoding="utf-8"))
    lakes = [ring for ring in rings_of(lakes_src, QUANTUM) if reached(ring, regions)]
    rivers_src = json.loads((src / "ne_10m_rivers_lake_centerlines.geojson").read_text(encoding="utf-8"))
    rivers, major = [], []
    for feature in rivers_src["features"]:
        props = feature.get("properties") or {}
        rank = props.get("scalerank")
        if props.get("featurecla") != "River" or rank is None or rank > LEAST_RANK:
            continue
        lines = [ln for ln in lines_of({"features": [feature]}, QUANTUM) if reached(ln, regions)]
        (major if rank <= MAJOR_RANK else rivers).extend(lines)
    OUT.write_text(json.dumps({"lakes": lakes, "rivers": rivers, "major": major},
                              separators=(",", ":")), encoding="utf-8")
    points = sum(len(x) for x in lakes + rivers + major)
    print(f"{OUT.name}: {len(lakes)} lake rings, {len(rivers)} rivers, {len(major)} major, "
          f"{points} points, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
