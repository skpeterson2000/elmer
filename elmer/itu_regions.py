"""Which of the ITU's three Regions a place is in, for the emergency
frequency to listen on beside an alert (alerts.listen).

The Regions are the Radio Regulations' (Edition of 2024, Article 5, Nos.
5.2 to 5.9), which 47 CFR 2.104(b) repeats word for word for the lines:

- Line A "extends from the North Pole along meridian 40° East of Greenwich
  to parallel 40° North; thence by great circle arc to the intersection of
  meridian 60° East and the Tropic of Cancer; thence along the meridian 60°
  East to the South Pole."
- Line B "extends from the North Pole along meridian 10° West of Greenwich
  to its intersection with parallel 72° North; thence by great circle arc
  to the intersection of meridian 50° West and parallel 40° North; thence
  by great circle arc to the intersection of meridian 20° West and parallel
  10° South; thence along meridian 20° West to the South Pole."
- Line C "extends from the North Pole by great circle arc to the
  intersection of parallel 65° 30′ North with the international boundary
  in Bering Strait; thence by great circle arc to the intersection of
  meridian 165° East of Greenwich and parallel 50° North; thence by great
  circle arc to the intersection of meridian 170° West and parallel 10°
  North; thence along parallel 10° North to its intersection with meridian
  120° West; thence along meridian 120° West to the South Pole."

Region 1 lies between B and A, Region 3 between A and C, Region 2 between
C and B. Then the countries the text names: "the whole of the territory of
Armenia, Azerbaijan, the Russian Federation, Georgia, Kazakhstan, Mongolia,
Uzbekistan, Türkiye, Kyrgyzstan, Tajikistan, Turkmenistan and Ukraine and
the area to the north of Russian Federation which lies between lines A and
C" are Region 1, and the whole of Iran Region 3 - from their outlines
(data/emergency/itu-named.json, tools/ituregions.py).

The boundary in the Bering Strait is the US-Russian one, which passes
between the Diomedes; BERING_LON is its longitude there, which is not in
the Regulations' text. The earth is taken as a sphere, and a place within a
few kilometers of a line may be given either side: the answer chooses a
frequency to listen on, not a border.
"""
import json
import math

from . import paths

TROPIC = 23.44                # the Tropic of Cancer, degrees
BERING_LON = -168.977         # the US-Russian boundary in the Bering Strait, about 168°58′37″ W
# A's, B's and C's great-circle arcs, each between two points (lat, lon).
ARC_A = ((40.0, 40.0), (TROPIC, 60.0))
ARCS_B = (((72.0, -10.0), (40.0, -50.0)), ((40.0, -50.0), (-10.0, -20.0)))
ARCS_C = (((65.5, BERING_LON), (50.0, 165.0)), ((50.0, 165.0), (10.0, -170.0)))

_named = None
_arcs = {}


def _vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return (math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la))


def _arc(p, q, steps=720):
    """Points along the great circle from p to q, as (lat, lon), by
    spherical interpolation."""
    key = (p, q)
    if key not in _arcs:
        a, b = _vec(*p), _vec(*q)
        omega = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)))))
        pts = []
        for i in range(steps + 1):
            t = i / steps
            s1, s2 = math.sin((1 - t) * omega) / math.sin(omega), math.sin(t * omega) / math.sin(omega)
            x, y, z = (s1 * u + s2 * v for u, v in zip(a, b))
            pts.append((math.degrees(math.asin(z)), math.degrees(math.atan2(y, x))))
        _arcs[key] = pts
    return _arcs[key]


def _lon_at(p, q, lat):
    """The longitude where the arc from p to q crosses `lat`; each of the
    Regulations' arcs runs one way in latitude, so there is one."""
    pts = _arc(p, q)
    for (la1, lo1), (la2, lo2) in zip(pts, pts[1:]):
        if min(la1, la2) <= lat <= max(la1, la2):
            t = 0.0 if la1 == la2 else (lat - la1) / (la2 - la1)
            d = (lo2 - lo1 + 540.0) % 360.0 - 180.0          # across 180° the short way
            return (lo1 + t * d + 540.0) % 360.0 - 180.0
    return pts[-1][1]


def line_a(lat):
    if lat >= 40.0:
        return 40.0
    if lat <= TROPIC:
        return 60.0
    return _lon_at(*ARC_A, lat)


def line_b(lat):
    if lat >= 72.0:
        return -10.0
    if lat <= -10.0:
        return -20.0
    return _lon_at(*(ARCS_B[0] if lat >= 40.0 else ARCS_B[1]), lat)


def line_c(lat):
    if lat >= 65.5:
        return BERING_LON
    if lat < 10.0:
        return -120.0
    return _lon_at(*(ARCS_C[0] if lat >= 50.0 else ARCS_C[1]), lat)


def by_lines(lat, lon):
    """The Region by lines A, B and C alone: going east from A, Region 3 as
    far as C, Region 2 as far as B, Region 1 back to A."""
    a = line_a(lat)
    east = lambda x: (x - a) % 360.0  # noqa: E731
    at = east(lon)
    if at < east(line_c(lat)):
        return 3
    if at < east(line_b(lat)):
        return 2
    return 1


def _inside(rings, lat, lon):
    hit = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


# A place this near a named country's outline counts as in it: the outlines
# are simplified to a twentieth of a degree, so a city on the shore -
# Vladivostok, Anadyr - can fall just outside, and the territorial sea is
# the country's as well. Hunchun in China, 0.15 degrees off Russia's, is not.
COAST_DEG = 0.12


def _near(rings, lat, lon, within=COAST_DEG):
    k = math.cos(math.radians(lat))
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if min(y1, y2) - within > lat or max(y1, y2) + within < lat:
                continue
            dx, dy = x2 - x1, y2 - y1
            span = dx * dx + dy * dy
            t = 0.0 if span == 0 else max(0.0, min(1.0, ((lon - x1) * dx + (lat - y1) * dy) / span))
            if math.hypot((lon - x1 - t * dx) * k, lat - y1 - t * dy) <= within:
                return True
    return False


def named():
    global _named
    if _named is None:
        _named = json.loads((paths.CONTENT / "emergency" / "itu-named.json").read_text(encoding="utf-8"))
    return _named


def region(lat, lon):
    """The ITU Region of a place, 1, 2 or 3."""
    lon = (lon + 540.0) % 360.0 - 180.0
    n = named()
    if _inside(n["region3"], lat, lon):
        return 3
    got = by_lines(lat, lon)
    if got != 1 and (_inside(n["region1"], lat, lon) or _near(n["region1"], lat, lon)):
        return 1
    # "the area to the north of Russian Federation which lies between lines
    # A and C": the Arctic Ocean north of Russia's coast.
    if got == 3 and lat >= 66.0:
        return 1
    return got
