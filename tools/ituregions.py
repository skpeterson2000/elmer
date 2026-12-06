#!/usr/bin/env python3
"""The countries the ITU's Radio Regulations name in defining the three
Regions, as outlines, for elmer/itu_regions.py.

    python3 tools/ituregions.py <ne_50m_admin_0_countries.geojson>

Source, public domain: Natural Earth's 1:50m countries
(https://github.com/nvkelso/natural-earth-vector, geojson/).

The Regions are mostly lines - A, B and C, meridians, parallels and great
circle arcs (Radio Regulations, 2024, Nos. 5.7 to 5.9) - which the program
works out itself. But No. 5.3 puts "the whole of the territory of Armenia,
Azerbaijan, the Russian Federation, Georgia, Kazakhstan, Mongolia,
Uzbekistan, Türkiye, Kyrgyzstan, Tajikistan, Turkmenistan and Ukraine" in
Region 1 wherever the lines fall, and Nos. 5.3 and 5.5 put the whole of
Iran in Region 3. Those need the countries' outlines, and these are they,
simplified to a twentieth of a degree: the question they answer is which
emergency frequency to listen on for a place, not where a border runs.

The file is {"made", "region1": [rings], "region3": [rings]}, every ring
[[lon, lat], ...] to a hundredth of a degree; the program tests a place
against each list with the even-odd rule.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alertareas import simplify  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "emergency" / "itu-named.json"
TOLERANCE = 0.05
# Natural Earth's names for the countries Nos. 5.3 and 5.5 name.
REGION1 = ("Armenia", "Azerbaijan", "Russia", "Georgia", "Kazakhstan", "Mongolia", "Uzbekistan", "Turkey",
           "Kyrgyzstan", "Tajikistan", "Turkmenistan", "Ukraine")
REGION3 = ("Iran",)


def rings(feature):
    g = feature["geometry"]
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    out = []
    for poly in polys:
        for ring in poly:
            pts = [(round(x, 2), round(y, 2)) for x, y in simplify([tuple(p[:2]) for p in ring], TOLERANCE)]
            if len(pts) >= 4:
                out.append([list(p) for p in pts])
    return out


def main(path):
    features = json.loads(Path(path).read_text(encoding="utf-8"))["features"]
    by = {f["properties"]["ADMIN"]: f for f in features}
    missing = [n for n in REGION1 + REGION3 if n not in by]
    if missing:
        raise SystemExit("not in the file: " + ", ".join(missing))
    out = {"made": Path(path).name,
           "region1": [r for n in REGION1 for r in rings(by[n])],
           "region3": [r for n in REGION3 for r in rings(by[n])]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT.name}: {len(out['region1'])} + {len(out['region3'])} rings, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
