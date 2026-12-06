#!/usr/bin/env python3
"""Turn the National Weather Service's own forecast zones and counties into
the areas the station clock shades for a weather alert.

    python3 tools/alertareas.py <folder with the unpacked shapefiles>

Sources, public domain, from the NWS (https://www.weather.gov/gis/):
    PublicZones   z_16ap26.shp, .dbf    the public forecast zones
    Counties      c_16ap26.shp, .dbf    the counties as the NWS keeps them

Only a storm-based warning comes from the NWS with an area of its own. The
rest - a dense fog advisory, a winter storm warning, a heat advisory, a
watch - name the zones or counties they are for, by their UGC codes (MNZ037
is a zone of Minnesota's, MNC137 its county with FIPS 137), and leave the
map to whoever draws it. So the map ships with the program: the kiosks have
no network, and asking the NWS for a zone's outline would tell it which
zones a unit is looking at, which is to say where it is.

Zones, not counties, because that is what most alerts are written for, and
a zone is not always a county: on the North Shore the fog advisory is for
the shore and not for the forest behind it in the same county.

Each outline is simplified to what a pixel is on the radar's map (about a
kilometer; Douglas-Peucker, then snapped to a hundredth of a degree), and
written as whole hundredths of a degree, each point the step from the one
before, which is a third of the size of the same points written out. The
file is {"made": source, "z": {UGC: rings}, "c": {UGC: rings}}, every ring
a flat list [x0, y0, dx1, dy1, ...]; the page fills a code's rings with the
even-odd rule, so a hole comes out a hole.
"""
import json
import struct
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "elmer" / "static" / "maps" / "alert-areas.json"
TOLERANCE = 0.008      # degrees, Douglas-Peucker
STEP = 0.01            # degrees, the grid the points are written on


def dbf_rows(path):
    """The records of a dBase III table as dicts of stripped strings."""
    data = path.read_bytes()
    count, header, length = struct.unpack("<IHH", data[4:12])
    fields, at = [], 32
    while data[at] != 0x0D:
        name = data[at:at + 11].split(b"\0")[0].decode("ascii")
        fields.append((name, data[at + 16]))
        at += 32
    rows = []
    for n in range(count):
        rec = data[header + n * length: header + (n + 1) * length]
        if rec[:1] == b"*":                     # deleted
            rows.append(None)
            continue
        row, pos = {}, 1
        for name, size in fields:
            row[name] = rec[pos:pos + size].decode("latin-1").strip()
            pos += size
        rows.append(row)
    return rows


def shp_polygons(path):
    """Each record of a polygon shapefile as a list of rings of (lon, lat)."""
    data = path.read_bytes()
    at, out = 100, []
    while at < len(data):
        _num, words = struct.unpack(">ii", data[at:at + 8])
        body = data[at + 8: at + 8 + words * 2]
        at += 8 + words * 2
        kind = struct.unpack("<i", body[:4])[0]
        if kind == 0:
            out.append([])
            continue
        if kind not in (5, 15, 25):             # polygon, with Z, with M
            raise ValueError("not a polygon shapefile (shape type %d)" % kind)
        nparts, npoints = struct.unpack("<ii", body[36:44])
        parts = list(struct.unpack("<%di" % nparts, body[44:44 + 4 * nparts])) + [npoints]
        base = 44 + 4 * nparts
        flat = struct.unpack("<%dd" % (2 * npoints), body[base:base + 16 * npoints])
        out.append([[(flat[2 * i], flat[2 * i + 1]) for i in range(parts[k], parts[k + 1])]
                    for k in range(nparts)])
    return out


def simplify(points, tol):
    """Douglas-Peucker, without recursion (a coastline ring is long)."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = points[a], points[b]
        dx, dy = bx - ax, by - ay
        norm = (dx * dx + dy * dy) ** 0.5
        worst, at = -1.0, None
        for i in range(a + 1, b):
            px, py = points[i]
            d = (abs(dy * px - dx * py + bx * ay - by * ax) / norm if norm
                 else ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5)
            if d > worst:
                worst, at = d, i
        if at is not None and worst > tol:
            keep[at] = True
            stack += [(a, at), (at, b)]
    return [p for p, k in zip(points, keep) if k]


def encode(ring):
    """A ring as whole steps, each point the difference from the last, or
    None when it simplifies down to a speck."""
    pts, last = [], None
    for x, y in simplify(ring, TOLERANCE):
        p = (round(x / STEP), round(y / STEP))
        if p != last:
            pts.append(p)
        last = p
    if len(pts) < 4:
        return None
    flat, px, py = [pts[0][0], pts[0][1]], pts[0][0], pts[0][1]
    for x, y in pts[1:]:
        flat += [x - px, y - py]
        px, py = x, y
    return flat


def areas(stem, code_of):
    rows, shapes = dbf_rows(stem.with_suffix(".dbf")), shp_polygons(stem.with_suffix(".shp"))
    out = {}
    for row, rings in zip(rows, shapes):
        if not row or not rings:
            continue
        code = code_of(row)
        if not code:
            continue
        out.setdefault(code, []).extend(r for r in (encode(ring) for ring in rings) if r)
    return {k: v for k, v in out.items() if v}


def main(folder):
    folder = Path(folder)
    zones = next(folder.rglob("z_*.shp")).with_suffix("")
    counties = next(folder.rglob("c_*.shp")).with_suffix("")
    z = areas(zones, lambda r: r.get("STATE") and r.get("ZONE") and r["STATE"] + "Z" + r["ZONE"])
    c = areas(counties, lambda r: r.get("STATE") and len(r.get("FIPS", "")) == 5 and r["STATE"] + "C" + r["FIPS"][2:])
    OUT.write_text(json.dumps({"made": [zones.name, counties.name], "z": z, "c": c}, separators=(",", ":")),
                   encoding="utf-8")
    print(f"{OUT.name}: {len(z)} zones, {len(c)} counties, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
