"""The station clock: what ELMER shows when nobody is at it.

A unit with a monitor spends most of its day with nobody at it, and a page
left open from yesterday makes it look broken. The station clock is the
shack at a glance instead - the time, the sun and the moon, the sky, the
bands from here, who is on the air - gathered from what ELMER already holds,
readable from across the room. docs/plans/screen-saver.md is the plan.

Almost all of it is somebody else's module: the sun and the moon are
`celestial`, the sky is the snapshot `propagation` caches, the bands are the
Band Plan's own outlook, the spots are `spotlog`'s sample, the log is
`logbook`. Two things live here because they belong to no other page:

- **The NCDXF/IARU beacons.** Eighteen beacons share five frequencies, ten
  seconds each, in a three-minute cycle: at the end of its ten seconds a
  beacon steps up to the next band and the next beacon takes its place. So
  which one is on which band is a clock and a table, and fetches nothing.
  The order and the frequencies are NCDXF's (ncdxf.org/beacon, read
  2026-11-29). Whether a beacon is on the air is NCDXF's to say, and it
  changes - three were marked off the air that day - so this is the
  schedule, and the page says so.
- **The spots, rated from here.** The reach map is the whole answer, but it
  is a grid computed for one band, and a page left up all day on a Pi must
  cost next to nothing. So each spot is rated by `propagation.path_bands`
  over its distance - the path tool's question, does this band carry this
  far on this sky at a hundred watts - which is the reach map's own model
  asked once rather than over a grid.
"""
import time
from datetime import datetime, timezone

from . import geo, propagation

# The slot order, 1 to 18, as NCDXF lists it: call, and where.
BEACONS = [
    ("4U1UN", "United Nations, New York"), ("VE8AT", "Canada, Inuvik"),
    ("W6WX", "United States, Mt. Umunhum"), ("KH6RS", "Hawaii, Maui"),
    ("ZL6B", "New Zealand, Masterton"), ("VK6RBP", "Australia, Rolystone"),
    ("JA2IGY", "Japan, Mt. Asama"), ("RR9O", "Russia, Novosibirsk"),
    ("VR2B", "Hong Kong"), ("4S7B", "Sri Lanka, Colombo"),
    ("ZS6DN", "South Africa, Pretoria"), ("5Z4B", "Kenya, Kimathi"),
    ("4X6TU", "Israel, Tel Aviv"), ("OH2B", "Finland, Lohja"),
    ("CS3B", "Madeira, Sao Jorge"), ("LU4AA", "Argentina, Buenos Aires"),
    ("OA4B", "Peru, Lima"), ("YV5B", "Venezuela, Caracas"),
]
# The five frequencies, in the order a beacon climbs them.
BEACON_KHZ = [14100, 18110, 21150, 24930, 28200]
SLOT_S = 10
CYCLE_S = SLOT_S * len(BEACONS)          # three minutes, starting on the hour


# --------------------------------------------------------------------------
# coming up by itself: which pages it may cover
# --------------------------------------------------------------------------
#
# On the unit's own screen the clock comes up over the page after a quiet
# spell (REST_MINUTES, the operator's to change) and goes at a touch. It is
# laid over the page in a frame rather than navigated to, so the page under
# it is exactly as it was - its scroll, its half-typed box, its slider.
#
# It never comes up by itself over a page where stillness is the work:
# somebody ten minutes into one question of a mock exam, a net or a party
# table waiting on a round, a CW contact, the log at a park, a book being
# read. A page is covered only when it is named in COVERS; one named in
# NEVER, or in neither, is left alone. The test holds every page route to
# being in one list or the other, so a new page has to be put somewhere.
# Opening the clock by hand - the clocks in the top bar - works on any page:
# the person asked.

REST_MINUTES = 10
REST_CHOICES = (0, 5, 10, 15, 30, 60)          # 0 is off

# The clock's switches, each with how it comes, as the Station clock page
# (/clock/guide) sets them and the clock reads them. On means shown.
#
# The screens that take the map's place in turn were once one switch,
# clock_cycle, "the moon and the night sky in turn"; it became one a screen
# on 2026-12-02, when the clock's settings moved from a list under the gear
# to a page that explains each thing on the clock beside its switch. A unit
# that had turned the old one off keeps every one of them off, so nothing
# appears on a screen its operator had quieted. The absorption screen has
# been its own switch, off as it comes, since it was added.
#
# The band's reach (2026-12-03) is one of them, on as it comes like the moon:
# where the focal band - the one picked on the Band Plan or on the clock -
# reaches from here now. See focal_name() and reach_band() below.
#
# The quakes (2026-12-06), on as they come like the radar - asked only with
# the pictures from outside on, as the radar is: a far quake a station could
# help with, or one shaking the QTH (quakes.py).
# The volcanoes (2026-12-06) the same, for the same reasons (volcanoes.py).
TURN_SCREENS = ("clock_moon", "clock_sky", "clock_clouds", "clock_radar", "clock_reach", "clock_quakes",
                "clock_volcanoes")
# The log left the clock for the alerts panel (Scott, 2026-12-06); its line
# is on the Station clock page.
PANELS = ("clock_parks", "clock_beacons")
# The alerts panel's own sources, with no screen of their own (2026-12-06):
# on as they come, asked only with the pictures from outside on.
ALERT_SOURCES = ("clock_tsunamis", "clock_cyclones", "clock_gdacs", "clock_notices")
# The radar's last three hours and the cloud's last eight, played before
# the newest (Scott, 2026-12-06): on as it comes, asked only with the
# pictures from outside on, and only for a screen that is itself on.
MOVEMENT = ("clock_movement",)
# Against burn-in (Scott, 2026-12-06): the page drifts a little every two
# minutes and mirrors on the hour, so nothing sits on the same pixels all
# day. On as it comes.
SHIFT = ("clock_shift",)
# Night vision by the hours rather than always (the screen-saver plan's
# section 6): from sunset to sunrise at the QTH, or between two hours of
# the clock's local time, the second the next morning. "" is not by the
# hours: night vision is then its own switch alone.
NIGHT_HOURS = (("", "Not by the hours"), ("sun", "From sunset to sunrise here"),
               ("20-6", "8 PM to 6 AM"), ("21-6", "9 PM to 6 AM"), ("22-6", "10 PM to 6 AM"),
               ("22-7", "10 PM to 7 AM"), ("23-7", "11 PM to 7 AM"), ("0-6", "Midnight to 6 AM"))
OFF_AS_IT_COMES = ("clock_local_first", "clock_night", "clock_fetch", "clock_drap", "clock_band_spots",
                   "clock_eme", "clock_alert_tone")
SWITCHES = OFF_AS_IT_COMES + TURN_SCREENS + PANELS + ALERT_SOURCES + MOVEMENT + SHIFT


def night_hours(settings):
    """The night hours chosen, one of NIGHT_HOURS' keys; "" for none."""
    kept = settings.get("clock_night_hours") or ""
    return kept if kept in dict(NIGHT_HOURS) else ""


def switches(settings):
    """Every one of the clock's switches, on or off, for these settings."""
    cycle = settings.get("clock_cycle", True) is not False
    out = {k: bool(settings.get(k)) for k in OFF_AS_IT_COMES}
    out.update({k: settings.get(k, cycle) is not False for k in TURN_SCREENS})
    out.update({k: settings.get(k, True) is not False for k in PANELS + ALERT_SOURCES + MOVEMENT + SHIFT})
    return out

COVERS = ("/", "/activations", "/bandplan", "/eme", "/lab", "/tools", "/out", "/propagation",
          "/prints", "/prints/", "/progress/", "/browse/", "/library", "/papers/")
NEVER = ("/exam/", "/study/", "/net", "/net/", "/board", "/party", "/party/", "/j/", "/lounge", "/cw",
         "/logbook", "/library/read/", "/away", "/who", "/clock", "/clock/guide")


def named(path, entries):
    """Whether `path` is one of `entries`: an entry ending in a slash names
    the pages under it, any other names the page itself."""
    path = path or "/"
    return any(path.startswith(e) if e.endswith("/") and e != "/" else path == e for e in entries)


def may_cover(path):
    """Whether the clock may come up by itself over the page at `path`.
    NEVER wins over COVERS, so "/library" can be covered and a book being
    read under "/library/read/" cannot."""
    return named(path, COVERS) and not named(path, NEVER)


def rest_minutes(settings):
    """The quiet spell before the clock comes up, in minutes; 0 is never.
    Absent means the default. A test may store a fraction, to see it happen."""
    value = (settings or {}).get("rest_minutes", REST_MINUTES)
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return float(REST_MINUTES)


def beacons_at(when=None):
    """Which beacon is on each of the five frequencies at `when`, and how
    many seconds it has left: [{"khz", "call", "where", "left"}, ...].

    Slot s of the cycle has beacon s on 14.100, the one before it on 18.110
    (it was on 14.100 ten seconds ago and has stepped up), and so on - the
    beacon on band b is (s - b) mod 18."""
    when = when or datetime.now(timezone.utc)
    t = when.astimezone(timezone.utc)
    into = (t.hour * 3600 + t.minute * 60 + t.second + t.microsecond / 1e6) % CYCLE_S
    slot = int(into // SLOT_S)
    left = SLOT_S - (into - slot * SLOT_S)
    out = []
    for band, khz in enumerate(BEACON_KHZ):
        call, where = BEACONS[(slot - band) % len(BEACONS)]
        out.append({"khz": khz, "call": call, "where": where, "left": round(left, 1)})
    return out


def spots_from_here(spots, lat, lon, snap, limit=None):
    """The live POTA spots, each with its distance and bearing from the QTH
    and how its own band carries that far on this sky: {"score", "label",
    "works"} from `propagation.path_bands`, at a hundred watts in the spot's
    mode where ELMER knows it. Best first: the ones the sky carries, then
    by score, then nearest.

    With no QTH or no sky there is nothing to rate against, and the spots
    come back as they are, freshest first, with `rated` false."""
    rows = []
    sky_ok = bool(snap and snap.get("ok")) and lat is not None and lon is not None
    for spot in spots or []:
        row = dict(spot)
        row["rated"] = False
        if lat is not None and lon is not None and spot.get("lat") is not None:
            km = geo.distance_km(lat, lon, spot["lat"], spot["lon"])
            row["km"] = round(km)
            row["bearing"] = round(geo.bearing_deg(lat, lon, spot["lat"], spot["lon"]))
            if sky_ok and spot.get("band"):
                row.update(_rate(km, spot, snap))
        rows.append(row)
    if sky_ok:
        rows.sort(key=lambda r: (not r.get("works"), -(r.get("score") or 0), r.get("km") or 0))
    else:
        rows.sort(key=lambda r: r.get("spotted") or "", reverse=True)
    return rows[:limit] if limit else rows


HEARD_WINDOW_S = 15 * 60


def per_band(pota_spots, heard, last_packet, now=None):
    """Spots per band, for the station clock's bands panel, worked out on the
    unit from what it already holds - nothing is fetched for it:

    - pota: the POTA activators on each band in the unit's latest sample of
      the feed (spotlog.live), the same sample the parks panel lists from;
    - heard: the stations this unit's own WSJT-X or JTDX decoded on each band
      in the last fifteen minutes, each counted once however often it was
      decoded - only those whose decode carried a grid square, which is all
      wsjtx.Heard keeps;
    - hearing: whether WSJT-X has been heard from at all in that time, so a
      unit with no WSJT-X running shows no boxes rather than a row of noughts.

    Keyed by band_key(), as the page compares bands."""
    now = now or time.time()
    pota, counted = {}, {}
    for spot in pota_spots or []:
        if spot.get("band"):
            key = band_key(spot["band"])
            pota[key] = pota.get(key, 0) + 1
    hearing = bool(last_packet and now - last_packet <= HEARD_WINDOW_S)
    if hearing:
        for entry in heard or []:
            if entry.get("band") and entry.get("at", 0) >= now - HEARD_WINDOW_S:
                key = band_key(entry["band"])
                counted[key] = counted.get(key, 0) + 1
    return {"pota": pota, "heard": counted, "hearing": hearing, "minutes": HEARD_WINDOW_S // 60}


def band_key(name):
    """A band's name as both halves of ELMER can agree on it. The band plan
    writes "20 m" and the propagation model "20m"; the clock asks one about
    the other, and compared as written they never matched - every spot went
    unrated and every band looked like somebody else's."""
    return "".join(str(name or "").split()).lower()


# The focal band (Scott, 2026-12-03). One band an account is looking at,
# kept on the unit rather than in a browser, so a band pressed on the Band
# Plan from a phone moves the clock on the unit's own screen, and a band
# tapped on the clock is what the Band Plan opens on. Only a band pressed
# counts: a link that opens the Band Plan on a band is a visit.
#
# The clock's map of it is the Band Plan's reach map, which there is for the
# HF bands and CB, and for 6 m and 2 m as the spots alone. Above 2 m there is
# none, so a band up there picked on the Band Plan leaves the clock on the
# last band it can draw: `focus_band` is what was picked, `clock_band` the
# last of those the clock can show.
REACH_BANDS = tuple(name for name, _mhz, _group in propagation.BANDS) + ("2m",)
REACH_DEFAULT = "20m"


def focal_name(text):
    """The band plan's own name for a band asked for as "20 m", "20m" or
    "20M", or None for something that is not one of its bands."""
    from . import bandplan
    want = band_key(text)
    return next((b["name"] for b in list(bandplan.BANDS) + list(bandplan.PERSONAL_BANDS)
                 if band_key(b["name"]) == want), None) if want else None


def set_focus(settings, text):
    """Make `text` the account's focal band, and the clock's too where the
    clock can draw it. False, and nothing changed, for a band it does not know."""
    name = focal_name(text)
    if not name:
        return False
    settings["focus_band"] = name
    if band_key(name) in REACH_BANDS:
        settings["clock_band"] = band_key(name)
    return True


# The clock's screens drawn on the whole world, each of which can be
# centered where the operator wants it (Scott, 2026-12-06): until it is
# dragged, on the QTH's longitude; a dragged one stays where it was put.
WORLD_SCREENS = ("map", "drap", "reach", "clouds", "quake", "volcano")


ZOOM_MOST = 8          # the nearest a world screen is drawn: 45 degrees of longitude across (chosen; clock.js too)


def _lat_fits(lat, zoom):
    """The latitude at a screen's middle, kept where the poles stay on the
    map: the equator when it is drawn whole."""
    edge = 90.0 - 90.0 / zoom
    return max(-edge, min(edge, lat))


def _number(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and v == v and abs(v) != float("inf")


def centers(settings):
    """Where the operator has put each world screen, by screen, as {lon,
    lat, zoom}: the longitude and latitude at its middle, in whole degrees,
    and how many times nearer than whole it is drawn. A screen not in it
    follows the QTH, whole. A longitude alone is how one was kept before
    the map could be drawn near (2026-12-06), and reads as whole."""
    held = (settings or {}).get("clock_centers")
    if not isinstance(held, dict):
        return {}
    out = {}
    for k, v in held.items():
        if k not in WORLD_SCREENS:
            continue
        if isinstance(v, dict):
            lon, lat, zoom = v.get("lon"), v.get("lat", 0), v.get("zoom", 1)
        else:
            lon, lat, zoom = v, 0, 1
        if not (_number(lon) and _number(lat) and _number(zoom)) or not -180 <= lon < 180 or not 1 <= zoom <= ZOOM_MOST:
            continue
        out[k] = {"lon": int(lon), "lat": int(round(_lat_fits(lat, zoom))), "zoom": zoom}
    return out


def set_centers(settings, given):
    """Keep where the world screens are: `given` is {screen: view}, a view
    being {lon, lat, zoom} - lat and zoom may be left out, for the equator
    and whole - or a longitude alone, or None to put that screen back on
    the QTH, whole; None for `given` puts every one back. The longitude is
    kept as a whole degree from -180 to 179, the latitude as a whole degree
    where the poles stay on the map, and the nearness from 1 to ZOOM_MOST
    to two places. False, and nothing changed, for a screen it does not
    know or a view that is not numbers."""
    if given is None:
        settings.pop("clock_centers", None)
        return True
    if not isinstance(given, dict):
        return False
    held = centers(settings)
    for screen, view in given.items():
        if screen not in WORLD_SCREENS:
            return False
        if view is None:
            held.pop(screen, None)
            continue
        if not isinstance(view, dict):
            view = {"lon": view}
        lon, lat, zoom = view.get("lon"), view.get("lat", 0), view.get("zoom", 1)
        if not (_number(lon) and _number(lat) and _number(zoom)):
            return False
        zoom = round(max(1.0, min(float(ZOOM_MOST), zoom)), 2)
        held[screen] = {"lon": int(round(lon + 180)) % 360 - 180, "lat": int(round(_lat_fits(lat, zoom))),
                        "zoom": int(zoom) if zoom == int(zoom) else zoom}
    if held:
        settings["clock_centers"] = held
    else:
        settings.pop("clock_centers", None)
    return True


def reach_band(settings):
    """The band the clock's reach screen draws, as a band_key()."""
    got = band_key((settings or {}).get("clock_band"))
    return got if got in REACH_BANDS else REACH_DEFAULT


def permitted(license_class):
    """The bands, as band_key()s, that this class may transmit on - 11 m, CB,
    always, being nobody's to withhold. None for no class on the record, so
    the clock dims nothing for somebody it knows nothing about."""
    from . import bandplan
    if not license_class or license_class == "none":
        return None
    return sorted({band_key(b["name"]) for b in bandplan.BANDS
                   if bandplan.privileges_for(b["name"], license_class)} | {"11m"})


def partner_grid(text):
    """A sked partner's grid square as the clock keeps it - FN31 or FN31pr,
    letters in their usual cases - or None when it is not one."""
    from . import geocode
    g = "".join(str(text or "").split())
    if not geocode.from_grid(g):
        return None
    return g[:2].upper() + g[2:4] + g[4:].lower()


def eme_view(lat, lon, partner=None, when=None):
    """The moon for moonbounce, from the QTH: the EME page's own outlook
    (where it is, the verdict and why, the path loss against the average,
    how far from the sun, its declination, rise and set), the moon's hour
    angle and declination for the footprint on the map, and - with a sked
    partner's grid - the moon's height there and the windows in the next
    day when both ends see it. Nothing fetched; a clock and arithmetic."""
    from . import celestial, geocode
    when = when or datetime.now(timezone.utc)
    eme = celestial.eme_outlook(lat, lon, when)
    out = {k: eme.get(k) for k in ("altitude", "azimuth", "declination", "loss_db", "sun_separation",
                                    "verdict", "reasons", "rise", "set", "up")}
    moon = celestial.moon_position(when)
    out["gha"], out["dec"] = round(moon["gha"], 3), round(moon["dec"], 3)
    grid = partner_grid(partner) if partner else None
    if grid:
        plat, plon = geocode.from_grid(grid)
        spans = celestial.common_window(lat, lon, plat, plon, start=when, hours=24)
        out["partner"] = {
            "grid": grid, "lat": plat, "lon": plon,
            "altitude": round(celestial.moon_altitude_azimuth(plat, plon, when, moon)[0], 1),
            "km": round(geo.distance_km(lat, lon, plat, plon)),
            "windows": [[a.isoformat(timespec="minutes"), b.isoformat(timespec="minutes")] for a, b in spans]}
    return out


# The station clock's pictures from outside: what each asks, of whom, how
# often. Switched on together (clock_fetch, off as it comes), and listed on
# the switch so the operator sees what goes before turning it on; D-RAP also
# waits for a switch of its own (clock_drap, off as it comes). Each is
# asked only while the clock is showing, and only by the page that shows it.
FETCHED = [
    {"key": "drap", "what": "HF absorption (D-RAP), when its own switch is on as well",
     "who": "NOAA SWPC, services.swpc.noaa.gov",
     "every": "every ten minutes"},
    {"key": "ovation", "what": "The aurora forecast (OVATION), in place of the K index's rule of thumb",
     "who": "NOAA SWPC, services.swpc.noaa.gov - the whole world's, about 150 KB",
     "every": "every thirty minutes"},
    {"key": "radar", "what": "Weather radar",
     "who": "NOAA nowCOAST, nowcoast.noaa.gov - the whole region's picture (the lower 48, Alaska, Hawaii, "
            "the Caribbean or Guam), about 250 KB, only when there is a newer one, and the QTH's part "
            "cut out here; with Show movement on, the same picture for each twenty minutes of the last three "
            "hours, about ten the first time (2.5 MB for the lower 48) and three an hour after that",
     "every": "every ten minutes"},
    {"key": "lightning", "what": "Lightning",
     "who": "NOAA nowCOAST, nowcoast.noaa.gov - the Ocean Prediction Center's strike density from Vaisala's "
            "networks, for the radar's region, about 3 KB, only when there is a newer one",
     "every": "every five minutes"},
    {"key": "clouds", "what": "Cloud cover",
     "who": "NOAA nowCOAST, nowcoast.noaa.gov - the whole world's infrared picture, about 160 KB, only when "
            "there is a newer one, which is hourly; with Show movement on, the same picture for each hour NOAA "
            "keeps, about seven the first time (1.1 MB)",
     "every": "every twenty minutes"},
    {"key": "warnings", "what": "Weather warnings",
     "who": "the National Weather Service, api.weather.gov - the state's, matched here to the counties "
            "of the QTH's NOAA Weather Radio transmitter",
     "every": "every two minutes"},
    {"key": "nwr", "what": "NOAA Weather Radio's list of transmitters",
     "who": "the National Weather Service, weather.gov - the whole country's, to keep their status current",
     "every": "once a month"},
    {"key": "quakes", "what": "Earthquakes, with their shaking",
     "who": "the US Geological Survey, earthquake.usgs.gov - the whole world's of the last day, M2.5 and up, "
            "a few KB when there is something new; and for the large ones anywhere, and M4.5 and up in and "
            "round the US (the radar's regions and ten degrees past them), each one's details and the USGS's "
            "map of its shaking. "
            "Which are asked is decided without the QTH",
     "every": "every five minutes"},
    {"key": "volcanoes", "what": "Volcanoes",
     "who": "the US Geological Survey, volcanoes.usgs.gov - the list of US volcanoes above normal, a few KB",
     "every": "every thirty minutes"},
    {"key": "tsunamis", "what": "Tsunami warnings, for the alerts panel",
     "who": "NOAA's two Tsunami Warning Centers, tsunami.gov - their list of recent messages, about 16 KB "
            "when there is a new one; and each new message of the last day once, a few KB",
     "every": "every two minutes"},
    {"key": "cyclones", "what": "Tropical cyclones, for the alerts panel",
     "who": "the National Hurricane Center, nhc.noaa.gov - the storms it is advising on, a few KB when "
            "they change, every five minutes; and the WMO's Severe Weather Information Centre, "
            "severeweather.wmo.int - the storms in force in every other basin, and each one's track when "
            "it changes, a few KB",
     "every": "every five and every thirty minutes"},
    {"key": "gdacs", "what": "Disasters worldwide, orange and red, for the alerts panel",
     "who": "GDACS, the UN's and the European Commission's Global Disaster Alert and Coordination System, "
            "gdacs.org - the whole world's earthquakes, cyclones, floods, eruptions and wildfires it rates orange "
            "or red, of the last week, a few KB",
     "every": "every thirty minutes"},
    {"key": "notices", "what": "Amateur emergency notices, for the alerts panel",
     "who": "IARU Region 1, iaru-r1.org - its emergency communications news, about 27 KB when there is a new "
            "post; and, only while the National Hurricane Center lists an Atlantic storm, the Hurricane Watch "
            "Net's home page, hwn.org, about 37 KB, for whether the net is active",
     "every": "every three hours, and the net's page every thirty minutes"},
]


# The moon's screen comes up when there is a moon to look at or work: above
# the horizon here, rising within the hour, or - with EME on and a sked
# partner - the common window open or opening within the hour.
MOON_SOON_S = 3600


def moon_screen(moon, eme=None, when=None):
    """Why the moon's screen is shown now - "up", "rising" or "sked" - or
    None. `moon` is the clock's moon (eme_outlook's up and rise), `eme` the
    clock's EME view, when it is on."""
    when = when or datetime.now(timezone.utc)
    if (moon or {}).get("up"):
        return "up"

    def soon(iso):
        try:
            at = datetime.fromisoformat(iso)
        except (TypeError, ValueError):
            return False
        return 0 <= (at - when).total_seconds() <= MOON_SOON_S

    if soon((moon or {}).get("rise")):
        return "rising"
    for start, end in ((eme or {}).get("partner") or {}).get("windows") or []:
        try:
            opened = datetime.fromisoformat(start) <= when <= datetime.fromisoformat(end)
        except (TypeError, ValueError):
            continue
        if opened or soon(start):
            return "sked"
    return None


EMISSION = {"CW": "cw", "SSB": "ssb", "USB": "ssb", "LSB": "ssb", "FT8": "ft8", "FT4": "ft8",
            "AM": "am", "FM": "fm"}


def _rate(km, spot, snap):
    got = propagation.path_bands(
        max(km, 1.0), fof2=snap.get("fof2"),
        hmf2=snap.get("hmf2") or propagation.HMF2_DEFAULT,
        elevation=snap.get("elevation_used") or 0.0,
        k_index=snap.get("k_index") or 2.0, muf=snap.get("muf"),
        watts=100.0, emission=EMISSION.get((spot.get("mode") or "").upper(), "ssb"))
    for row in got["bands"]:
        if band_key(row["band"]) == band_key(spot["band"]):
            return {"rated": True, "works": bool(row["works"]),
                    "score": row.get("score"), "label": row.get("label") or ""}
    return {}
