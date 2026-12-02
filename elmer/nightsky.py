"""The night sky from the QTH, the moon as it looks, and the aurora from Kp.

Three of the station clock's screens, worked out on the unit from a clock, a
place and what ELMER already holds. Nothing here is fetched.

**The stars.** The 57 navigational stars of the Nautical Almanac and Polaris,
and the stars to magnitude 4.5 around them so the chart looks like the sky,
from the Yale Bright Star Catalogue (data/sky/stars.json, built once by
tools/skystars.py). Positions are J2000; each is carried to today by its
proper motion and by precession (Meeus, *Astronomical Algorithms*, 21.2-21.4),
then put in the sky over the QTH with Greenwich sidereal time, the same as
celestial.py does the sun. Nutation and aberration, both under twenty
arcseconds, are left out: this is a chart to find a star by, good to a
small fraction of a degree, not a sight reduction.

**The planets.** Venus, Mars, Jupiter and Saturn - the four the almanac
carries for navigation - from JPL's Keplerian elements for 1800 to 2050
(E. M. Standish, "Approximate Positions of the Planets", Table 1,
ssd.jpl.nasa.gov/planets/approx_pos.html), with one step of light time.
JPL gives their error as a fraction of a degree at worst, which a chart
does not show.

**Which stars for a fix.** Three well up and well spread round the horizon,
because circles of position that cross at wide angles fix a place and
circles that cross at shallow ones smear it along their line. The choice is
the one a navigator makes with a star finder. None is offered until the sun
is six degrees down, the end of civil twilight, when the stars are out: a
bearing to a star nobody can see is no help to anybody.

**The aurora.** NOAA SWPC's rule of thumb (spaceweather.gov, "Tips on
viewing the aurora"): the oval's equatorward edge sits near 66 degrees of
geomagnetic latitude at Kp 0 and comes about 2 degrees toward the equator
for each step of Kp, to 48 at Kp 9. Only that edge is drawn. The same page
says a bright aurora can be seen from as much as 1000 km further, but that
is the best night, not a line for every Kp: drawn at every Kp it put
"aurora on the horizon" over northern Minnesota at Kp 0.7. Geomagnetic latitude is measured
from the dipole pole, which IGRF-14 puts at 80.79 N, 72.76 W for 2025
(geocentric; NOAA NCEI, "Wandering of the geomagnetic poles"). SWPC says
plainly that the relationship is approximate and an average, and the clock
says so with it.
"""
import functools
import itertools
import json
import math
from datetime import datetime, timedelta, timezone

from . import celestial, paths

STARS_FILE = paths.CONTENT / "sky" / "stars.json"
OBLIQUITY_J2000 = 23.43928
LIGHT_AU_PER_DAY = 173.1446327

# JPL Table 1: a (au), e, I, L, long. perihelion, long. node (deg), each
# with its rate per Julian century from J2000.
ELEMENTS = {
    "Venus": ((0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255),
              (0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418)),
    "Earth": ((1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0),
              (0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0)),
    "Mars": ((1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891),
             (0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343)),
    "Jupiter": ((5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909),
                (-0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106)),
    "Saturn": ((9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448),
               (-0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794)),
}
PLANETS = ("Venus", "Mars", "Jupiter", "Saturn")

# Twilight: the sun's altitude at each edge. Star sights are taken between
# civil and nautical twilight, when the stars are out and the horizon is
# still a line.
CIVIL, NAUTICAL = -6.0, -12.0
FIX_LOW, FIX_HIGH = 15.0, 70.0      # below, refraction is unsure; above, the sight is hard

# NOAA's Kp rule and the dipole it is measured from.
KP_EDGE_AT_0 = 66.0
KP_EDGE_STEP = 2.0
DIPOLE_POLE = (80.79, -72.76)


def _utc(when):
    when = when or datetime.now(timezone.utc)
    return when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _centuries(when):
    return (celestial.julian_day(when) - celestial.J2000) / 36525.0


def gmst(when):
    """Greenwich mean sidereal time, degrees - celestial.py's own formula."""
    jd = celestial.julian_day(when)
    t = (jd - celestial.J2000) / 36525.0
    return (280.46061837 + 360.98564736629 * (jd - celestial.J2000)
            + 0.000387933 * t * t - t ** 3 / 38710000.0) % 360.0


def precess(ra, dec, t):
    """A J2000 position carried to t Julian centuries later (Meeus 21.2-21.4)."""
    zeta = (2306.2181 * t + 0.30188 * t * t + 0.017998 * t ** 3) / 3600.0
    z = (2306.2181 * t + 1.09468 * t * t + 0.018203 * t ** 3) / 3600.0
    theta = (2004.3109 * t - 0.42665 * t * t - 0.041833 * t ** 3) / 3600.0
    a0, d0, th = math.radians(ra + zeta), math.radians(dec), math.radians(theta)
    A = math.cos(d0) * math.sin(a0)
    B = math.cos(th) * math.cos(d0) * math.cos(a0) - math.sin(th) * math.sin(d0)
    C = math.sin(th) * math.cos(d0) * math.cos(a0) + math.cos(th) * math.sin(d0)
    return (math.degrees(math.atan2(A, B)) + z) % 360.0, math.degrees(math.asin(max(-1.0, min(1.0, C))))


@functools.lru_cache(maxsize=1)
def catalogue():
    return json.loads(STARS_FILE.read_text())


@functools.lru_cache(maxsize=4)
def _stars_of_date(day):
    """Every star's right ascension and declination of this date. Precession
    moves a star a few arcseconds a day, so once a day is plenty."""
    when = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
    t = _centuries(when)
    years = t * 100.0
    cat = catalogue()

    def carry(s):
        dec = s["dec"] + s.get("pmdec", 0.0) * years / 3600.0
        ra = s["ra"] + s.get("pmra", 0.0) * years / 3600.0 / max(1e-6, math.cos(math.radians(s["dec"])))
        return precess(ra, dec, t)

    named = [dict(s, date=carry(s)) for s in cat["nav"] + cat["guides"]]
    field = [(precess(ra, dec, t), mag) for ra, dec, mag in cat["field"]]
    return named, field


def _alt_az(lat, lon, gha, dec):
    return celestial.altitude_azimuth(lat, lon, None, sun={"gha": gha % 360.0, "dec": dec})


def _kepler(m, e):
    """The eccentric anomaly for a mean anomaly, both radians."""
    E = m + e * math.sin(m)
    for _ in range(12):
        dE = (E - e * math.sin(E) - m) / (1 - e * math.cos(E))
        E -= dE
        if abs(dE) < 1e-12:
            break
    return E


def _heliocentric(name, t):
    """A planet's heliocentric position, J2000 ecliptic, au (JPL's recipe)."""
    base, rate = ELEMENTS[name]
    a, e, inc, L, peri, node = (b + r * t for b, r in zip(base, rate))
    omega = math.radians(peri - node)
    M = math.radians(((L - peri) + 180.0) % 360.0 - 180.0)
    E = _kepler(M, e)
    xp, yp = a * (math.cos(E) - e), a * math.sqrt(1 - e * e) * math.sin(E)
    I, N = math.radians(inc), math.radians(node)
    co, so, cn, sn, ci, si = math.cos(omega), math.sin(omega), math.cos(N), math.sin(N), math.cos(I), math.sin(I)
    x = (co * cn - so * sn * ci) * xp + (-so * cn - co * sn * ci) * yp
    y = (co * sn + so * cn * ci) * xp + (-so * sn + co * cn * ci) * yp
    z = (so * si) * xp + (co * si) * yp
    return x, y, z


def planet_radec(name, when):
    """A planet's geocentric right ascension and declination, J2000, degrees,
    as seen - one step of light time - and its distance in au."""
    t = _centuries(_utc(when))
    earth = _heliocentric("Earth", t)
    p = _heliocentric(name, t)
    r = math.dist(p, earth)
    p = _heliocentric(name, t - r / LIGHT_AU_PER_DAY / 36525.0)
    x, y, z = (p[i] - earth[i] for i in range(3))
    eps = math.radians(OBLIQUITY_J2000)
    Y, Z = y * math.cos(eps) - z * math.sin(eps), y * math.sin(eps) + z * math.cos(eps)
    dist = math.sqrt(x * x + Y * Y + Z * Z)
    return math.degrees(math.atan2(Y, x)) % 360.0, math.degrees(math.asin(Z / dist)), dist


def twilight(lat, lon, when):
    """When the sun passes 6 and 12 degrees down, evening and morning, in the
    24 hours from noon today local-ish - the star-sight windows."""
    start = when - timedelta(hours=12)
    out = {}
    for name, alt in (("civil", CIVIL), ("nautical", NAUTICAL)):
        for moment, rising in celestial.crossings(lat, lon, start, hours=36.0, altitude=alt):
            key = ("morning" if rising else "evening")
            # The next of each, or the one under way.
            if moment >= when - timedelta(hours=3):
                out.setdefault(key, {}).setdefault(name, moment.isoformat())
    return out


def choose_fix(stars):
    """Three stars well up and spread round the horizon, brightest first on a
    tie: the widest smallest gap between their bearings."""
    up = sorted((s for s in stars if FIX_LOW <= s["alt"] <= FIX_HIGH), key=lambda s: s["mag"])[:20]
    best, best_key = None, None
    for trio in itertools.combinations(up, 3):
        az = sorted(s["az"] for s in trio)
        gaps = [az[1] - az[0], az[2] - az[1], 360.0 - az[2] + az[0]]
        spread = min(min(g, 360 - g) for g in gaps)
        key = (round(spread / 10), -sum(s["mag"] for s in trio))
        if best_key is None or key > best_key:
            best, best_key = trio, key
    return [s["name"] for s in best] if best else []


def sky(lat, lon, when=None):
    """Everything above the horizon from here now, for the night-sky screen."""
    when = _utc(when)
    named, field = _stars_of_date(when.date())
    g = gmst(when)
    stars, guides = [], {}
    for s in named:
        ra, dec = s["date"]
        alt, az = _alt_az(lat, lon, g - ra, dec)
        row = {"name": s["name"], "n": s.get("n"), "mag": s["mag"], "alt": round(alt, 2), "az": round(az, 2)}
        if "n" in s:
            stars.append(row)
        else:
            guides[s["name"]] = row
    dots = []
    for (ra, dec), mag in field:
        alt, az = _alt_az(lat, lon, g - ra, dec)
        if alt > 0:
            dots.append([round(alt, 2), round(az, 2), mag])
    planets = []
    for name in PLANETS:
        ra, dec, dist = planet_radec(name, when)
        ra, dec = precess(ra, dec, _centuries(when))
        alt, az = _alt_az(lat, lon, g - ra, dec)
        planets.append({"name": name, "alt": round(alt, 2), "az": round(az, 2), "au": round(dist, 3)})
    moon = celestial.moon_position(when)
    malt, maz = celestial.moon_altitude_azimuth(lat, lon, when, moon)
    sun_alt = celestial.altitude(lat, lon, when)
    return {
        "when": when.isoformat(timespec="seconds"), "lat": lat, "lon": lon,
        "sun_alt": round(sun_alt, 1),
        "dark": "night" if sun_alt < NAUTICAL else "twilight" if sun_alt < CIVIL
                else "dusk" if sun_alt < 0 else "day",
        "stars": [s for s in stars if s["alt"] > -1.0],
        "field": dots, "guides": guides, "planets": planets,
        "moon": {"alt": round(malt, 2), "az": round(maz, 2), "lit": celestial.moon_phase(when)["lit"]},
        # Only once the stars are out: in the day and at dusk, none.
        "fix": choose_fix(stars) if sun_alt < CIVIL else [],
        "twilight": twilight(lat, lon, when),
        "source": catalogue()["source"],
    }


# ------------------------------------------------------------------ the moon

def _elongation(when):
    return celestial.moon_phase(when)["elongation"]


def _next_phase(when, target, step_hours=6.0, limit_days=32.0):
    """The next moment the moon's elongation from the sun passes `target`."""
    def off(t):
        return ((_elongation(t) - target + 180.0) % 360.0) - 180.0
    a, fa = when, off(when)
    end = when + timedelta(days=limit_days)
    while a < end:
        b = a + timedelta(hours=step_hours)
        fb = off(b)
        if fa < 0 <= fb and fb - fa < 90:
            for _ in range(30):
                mid = a + (b - a) / 2
                if off(mid) < 0:
                    a = mid
                else:
                    b = mid
            return a + (b - a) / 2
        a, fa = b, fb
    return None


@functools.lru_cache(maxsize=8)
def _phases_after(hour):
    """The next full and new moon, and the last new moon, worked out once an hour."""
    last = _next_phase(hour - timedelta(days=31), 0.0)
    while last:
        later = _next_phase(last + timedelta(days=1), 0.0)
        if not later or later > hour:
            break
        last = later
    return _next_phase(hour, 180.0), _next_phase(hour, 0.0), last


def moon_view(lat, lon, when=None):
    """The moon as it looks from here: how much is lit, on which side, tilted
    as the sky tilts it, and the next new and full moon.

    The bright limb's position angle is Meeus 48.5, measured from the north
    point of the disc toward the east; the parallactic angle turns that into
    the moon as it stands in the sky, measured from straight up. Positive is
    toward the east - to the left, for somebody facing the moon from the
    north - so a waxing moon in the evening lies lit on its right, low in
    the west, as it does."""
    when = _utc(when)
    moon, sun = celestial.moon_position(when), celestial.sun_position(when)
    phase = celestial.moon_phase(when)
    a, d = math.radians(moon["ra"]), math.radians(moon["dec"])
    a0, d0 = math.radians(sun["ra"]), math.radians(sun["dec"])
    chi = math.degrees(math.atan2(math.cos(d0) * math.sin(a0 - a),
                                  math.sin(d0) * math.cos(d) - math.cos(d0) * math.sin(d) * math.cos(a0 - a)))
    H = math.radians((moon["gha"] + lon) % 360.0)
    phi = math.radians(lat)
    q = math.degrees(math.atan2(math.sin(H), math.tan(phi) * math.cos(d) - math.sin(d) * math.cos(H)))
    alt, az = celestial.moon_altitude_azimuth(lat, lon, when, moon)
    hour = when.replace(minute=0, second=0, microsecond=0)
    full, new, last_new = _phases_after(hour)
    return {
        "lit": phase["lit"], "name": phase["name"], "elongation": phase["elongation"],
        "waxing": phase["elongation"] < 180.0,
        "limb_angle": round((chi - q) % 360.0, 1), "position_angle": round(chi % 360.0, 1),
        "north_angle": round((moon_face(when)["axis"] - q) % 360.0, 1),
        "alt": round(alt, 1), "az": round(az, 1),
        "distance_km": round(moon["distance_km"]),
        "age_days": round((when - last_new).total_seconds() / 86400.0, 1) if last_new and last_new < when else None,
        "next_full": full.isoformat(timespec="minutes") if full else None,
        "next_new": new.isoformat(timespec="minutes") if new else None,
    }


def moon_face(when=None):
    """Which face of the moon is toward the earth now, where the sun is over
    it, and how its axis leans: Meeus, *Astronomical Algorithms*, chapter 53,
    optical libration only (the physical part is under 0.04 degrees).

    l, b: the selenographic longitude and latitude of the point under the
    earth - east positive, toward Mare Crisium - which is the middle of the
    disc we see. l0, b0: the point with the sun overhead, which decides where
    the terminator falls on the ground. axis: the position angle of the
    moon's north pole from celestial north, toward the east (Meeus's P)."""
    when = _utc(when)
    t = _centuries(when)
    moon = celestial.moon_position(when)
    lam, beta = moon["longitude"], moon["latitude"]
    inc = math.radians(1.54242)
    node = 125.0445479 - 1934.1362891 * t + 0.0020754 * t * t
    F = 93.2720950 + 483202.0175233 * t - 0.0036539 * t * t

    def libration(lam, beta):
        W, b = math.radians(lam - node), math.radians(beta)
        A = math.atan2(math.sin(W) * math.cos(b) * math.cos(inc) - math.sin(b) * math.sin(inc),
                       math.cos(W) * math.cos(b))
        lon = ((math.degrees(A) - F) + 180.0) % 360.0 - 180.0
        lat = math.degrees(math.asin(-math.sin(W) * math.cos(b) * math.sin(inc) - math.sin(b) * math.cos(inc)))
        return lon, lat

    l, b = libration(lam, beta)
    # The sun seen from the moon (Meeus 53, the selenographic position of the sun).
    sun = celestial.sun_position(when)
    lam0 = celestial._sun_longitude(when)
    ratio = moon["distance_km"] / (sun["distance_au"] * 149597870.7)
    lamH = lam0 + 180.0 + ratio * 57.296 * math.cos(math.radians(beta)) * math.sin(math.radians(lam0 - lam))
    l0, b0 = libration(lamH, ratio * beta)
    # The axis.
    eps = math.radians(23.4392911 - 0.0130042 * t)
    V = math.radians(node)
    X = math.sin(inc) * math.sin(V)
    Y = math.sin(inc) * math.cos(V) * math.cos(eps) - math.cos(inc) * math.sin(eps)
    omega = math.atan2(X, Y)
    P = math.degrees(math.asin(max(-1.0, min(1.0, math.hypot(X, Y) * math.cos(math.radians(moon["ra"]) - omega)
                                              / math.cos(math.radians(b))))))
    return {"l": round(l, 3), "b": round(b, 3), "l0": round(l0, 3), "b0": round(b0, 3), "axis": round(P, 3)}


MOON_MAP = paths.CONTENT / "sky" / "moon.jpg"
_moon_tex = {}


def moon_picture(when=None, size=400):
    """The moon's face as it is now, lunar north up and Mare Crisium to the
    right: NASA's LRO map (data/sky/moon.jpg) on a sphere turned to tonight's
    libration, lit from where the sun stands over the moon. PNG bytes, the
    disc on a clear ground. The page turns it by the axis and the sky's own
    tilt (moon_view's north_angle).

    The light is Lommel-Seeliger, not Lambert's: the moon is dust, and it is
    as bright at its limb as in its middle, which is why a full moon looks
    flat. The night side keeps a little of the map, as earthshine does."""
    import io

    import numpy as np
    from PIL import Image

    face = moon_face(when)
    if "map" not in _moon_tex:
        _moon_tex["map"] = np.asarray(Image.open(MOON_MAP).convert("RGB"), dtype=np.float32) / 255.0
    tex = _moon_tex["map"]
    th, tw = tex.shape[:2]
    n = size * 2                                   # drawn at twice the size, then shrunk: a smooth edge
    c = (np.arange(n) + 0.5) / n * 2.0 - 1.0
    x, y = np.meshgrid(c, -c)
    r2 = x * x + y * y
    inside = r2 <= 1.0
    z = np.sqrt(np.clip(1.0 - r2, 0.0, 1.0))
    l, b = math.radians(face["l"]), math.radians(face["b"])
    # The view turned to the sub-earth point: tilted by b, then turned by l.
    y1, z1 = y * math.cos(b) + z * math.sin(b), -y * math.sin(b) + z * math.cos(b)
    X, Y, Z = x * math.cos(l) + z1 * math.sin(l), y1, -x * math.sin(l) + z1 * math.cos(l)
    lat = np.degrees(np.arcsin(np.clip(Y, -1.0, 1.0)))
    lon = np.degrees(np.arctan2(X, Z))
    u = np.clip(((lon + 180.0) / 360.0 * tw).astype(int), 0, tw - 1)
    v = np.clip(((90.0 - lat) / 180.0 * th).astype(int), 0, th - 1)
    ground = tex[v, u]
    l0, b0 = math.radians(face["l0"]), math.radians(face["b0"])
    sun = (math.cos(b0) * math.sin(l0), math.sin(b0), math.cos(b0) * math.cos(l0))
    mu0 = X * sun[0] + Y * sun[1] + Z * sun[2]
    lit = np.where(mu0 > 0, 2.0 * mu0 / np.maximum(mu0 + z, 1e-6), 0.0)
    lit = np.clip(lit, 0.0, 1.0) * np.clip((mu0 + 0.015) / 0.04, 0.0, 1.0)
    light = np.clip(lit, 0.0, 1.0)[..., None] * 1.08 + 0.06
    rgb = np.clip(ground * light, 0.0, 1.0)
    alpha = inside.astype(np.float32)
    image = Image.fromarray((np.dstack([rgb, alpha[..., None]]) * 255).astype(np.uint8), "RGBA")
    image = image.resize((size, size), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------- the aurora

def _from_pole(pole_lat, pole_lon, distance_deg, bearing_deg):
    """The point `distance_deg` of arc from a pole along a bearing."""
    p, lam = math.radians(pole_lat), math.radians(pole_lon)
    dd, b = math.radians(distance_deg), math.radians(bearing_deg)
    lat = math.asin(math.sin(p) * math.cos(dd) + math.cos(p) * math.sin(dd) * math.cos(b))
    lon = lam + math.atan2(math.sin(b) * math.sin(dd) * math.cos(p), math.cos(dd) - math.sin(p) * math.sin(lat))
    return round(math.degrees(lat), 2), round(((math.degrees(lon) + 180.0) % 360.0) - 180.0, 2)


def _ring(mag_lat, south=False, step=4):
    pole = (-DIPOLE_POLE[0], DIPOLE_POLE[1] + 180.0) if south else DIPOLE_POLE
    return [_from_pole(pole[0], pole[1], 90.0 - mag_lat, b)[::-1] for b in range(0, 361, step)]


def aurora(kp):
    """The aurora's equatorward edge for this Kp, both hemispheres, as
    [lon, lat] rings. None when Kp is not a number."""
    try:
        kp = float(kp)
    except (TypeError, ValueError):
        return None
    kp = max(0.0, min(9.0, kp))
    edge = KP_EDGE_AT_0 - KP_EDGE_STEP * kp
    return {"kp": round(kp, 2), "edge_mag_lat": round(edge, 1),
            "overhead": [_ring(edge), _ring(edge, south=True)]}
