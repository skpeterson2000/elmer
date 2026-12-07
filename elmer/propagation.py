"""Live space-weather snapshot, translated into band-by-band expectations.

Two public sources, both keyless:

* N0NBH's solar XML (hamqsl.com) - the numbers and the day/night band ratings
  that every shack wall chart uses;
* NOAA SWPC JSON - authoritative planetary K index and 10.7 cm flux, used to
  cross-check and to fill in when the XML is stale.

Everything is cached so opening the dashboard repeatedly does not hammer either
service.
"""
import functools
import json
import logging
import math
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import celestial, geo, ionosonde, units

USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
HAMQSL = "https://www.hamqsl.com/solarxml.php"
SWPC_K = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"
SWPC_WIND = "https://services.swpc.noaa.gov/products/summary/solar-wind-speed.json"
CACHE_MINUTES = 15

BANDS = [
    ("160m", 1.8, "80m-40m"), ("80m", 3.5, "80m-40m"), ("60m", 5.3, "80m-40m"),
    ("40m", 7.0, "80m-40m"), ("30m", 10.1, "30m-20m"), ("20m", 14.0, "30m-20m"),
    ("17m", 18.1, "17m-15m"), ("15m", 21.0, "17m-15m"), ("12m", 24.9, "12m-10m"),
    # 11 m is CB - 26.965-27.405, forty channels, no license, 4 W AM or 12 W
    # PEP SSB. It sits between two amateur bands the model already rates and
    # opens with them: when the MUF passes 27 MHz, or sporadic E arrives in
    # summer, "skip" is in and a 4 W call carries hundreds of miles. Nobody
    # forecasts that for the people who use it, and the physics is the same
    # physics, so ELMER does - see PERSONAL below for what marks it apart.
    ("11m", 27.2, "12m-10m"),
    ("10m", 28.0, "12m-10m"), ("6m", 50.0, None),
]
# Bands in the list that are not amateur bands: rated like the others,
# never offered to an amateur as the band that fills a gap or wins a path.
PERSONAL = {"11m": "CB"}
# What a personal-service band may run, by emission - 47 CFR 95.967: 4 W
# carrier on AM or FM, 12 W PEP on SSB, no amplifier ever. The amateur's
# hundred watts is the wrong number on 11 m however it got into the box,
# and CW and data are not CB emissions at all, so an ask for them is
# answered as what most CB radios do, which is AM.
PERSONAL_WATTS = {"11m": {"am": 4.0, "fm": 4.0, "ssb": 12.0}}
PERSONAL_MODE = {"11m": "am"}


# FM over the sky. The HF skywave fades: ITU-R F.1487's model of the channel
# (Watterson's) is one or more paths, each fading with a Rayleigh-distributed
# strength, and it is stated as valid up to 12 kHz - the width FM is copied
# in here. SSB, AM and CW get weaker through a fade and the ear rides it; FM
# has a threshold, and below it the demodulator loses the signal outright.
# So on a sky path FM must stay above its threshold through the fades, not
# on average. For a Rayleigh-fading signal the chance of falling below x
# times its mean power is 1 - exp(-x); staying above for this share of the
# time takes -ln(availability) of the mean, which is this many decibels.
# The number is the formula's, not a choice: 90 percent gives 9.8 dB.
FM_FADE_AVAILABILITY = 0.90
FM_SKY_FADE_DB = round(-10.0 * math.log10(-math.log(FM_FADE_AVAILABILITY)), 1)


def fm_used(band):
    """Whether FM is operated on this band, below 30 MHz: the band plan has
    an FM segment on it (10 m's 29.5-29.7 MHz), or it is CB. Convention,
    not law - whether a station may transmit FM is bandplan.fm_permission,
    from the rules. Narrow FM is legal on 20 m for a General, and nobody
    there is listening for it; the page says both."""
    from . import bandplan
    key = str(band).replace(" ", "")
    if "fm" in (PERSONAL_WATTS.get(key) or {}):
        return True
    segs = next((s for n, s in bandplan.ACTIVITY.items() if n.replace(" ", "") == key), None)
    return any("FM" in str(seg[3]) for seg in segs or [])


def lawful(band, watts, emission="ssb"):
    """The power and the emission the rules allow on this band, given what
    was asked for: (watts, emission, cap) - the cap None where the amateur
    limit is the only one and the asked-for figure stands."""
    key = str(band).replace(" ", "")
    caps = PERSONAL_WATTS.get(key)
    em = str(emission or "ssb").lower()
    if not caps:
        return float(watts), em, None
    if em not in caps:
        em = PERSONAL_MODE[key]
    return min(float(watts), caps[em]), em, caps[em]
RATING_SCORE = {"Poor": 1, "Fair": 2, "Good": 3, "Band Closed": 0}

# Keyed on where as well as when. It always held the sun angle for one QTH;
# now it holds that QTH's ionosonde calibration too, and handing those to a
# second location would put back exactly the disagreement this removes.
# A tenth of a degree is about 11 km - far finer than anything here resolves.
log = logging.getLogger("elmer")

_cache = {"at": None, "data": None, "where": None}
# The cache is read by whoever is serving a page and written by the refresh
# running behind one, so it is taken and set under a lock. `_refreshing` keeps
# it to one refresh at a time: ten pages opening at once on a stale cache
# should send three requests upstream, not thirty.
_cache_lock = threading.Lock()
_refreshing = threading.Event()
# How the fetches have been going, so a page showing an old reading can say
# why it is old. `since` is when they started failing and stays put while
# they go on failing; a fetch that works clears it. A unit that has lost its
# connection overnight is otherwise indistinguishable, on its own screen,
# from one that read the sky a minute ago.
_tries = {"at": None, "ok": None, "error": None, "since": None}
# After a fetch that failed, the next one waits this long. A station clock
# asks every minute, and a Pi with no route out should not spend the night
# starting a three-request fetch with fifteen-second timeouts every minute.
RETRY_AFTER_FAIL_S = 300


def _fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _hamqsl():
    root = ET.fromstring(_fetch(HAMQSL).decode("utf-8", "replace"))
    data = root.find("solardata")
    out = {"conditions": {}, "vhf": {}}
    for child in data:
        if child.tag == "calculatedconditions":
            for band in child:
                out["conditions"][(band.get("name"), band.get("time"))] = \
                    (band.text or "").strip()
        elif child.tag == "calculatedvhfconditions":
            for band in child:
                out["vhf"][f"{band.get('name')}/{band.get('location')}"] = \
                    (band.text or "").strip()
        else:
            out[child.tag] = (child.text or "").strip()
    return out


def _swpc():
    out = {}
    # Its two feeds do not depend on each other, so they go out together.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="swpc") as pool:
        k_job, wind_job = pool.submit(_fetch, SWPC_K), pool.submit(_fetch, SWPC_WIND)
    try:
        rows = json.loads(k_job.result())
        # rows are dicts: {"time_tag", "Kp", "a_running", "station_count"}
        if rows:
            last = rows[-1]
            out["kp"] = float(last["Kp"])
            out["a_running"] = float(last.get("a_running") or 0)
            out["kp_time"] = last["time_tag"]
    except (urllib.error.URLError, ValueError, KeyError, IndexError, TypeError, OSError):
        pass
    try:
        wind = json.loads(wind_job.result())
        out["solar_wind"] = wind[0].get("proton_speed") if isinstance(wind, list) else None
    except (urllib.error.URLError, ValueError, IndexError, TypeError, OSError):
        pass
    return out


def solar_elevation(lat, lon, when=None):
    """The sun's angle above the horizon, in degrees.

    Handed to `celestial`, which computes it properly. This used to carry its
    own low-precision series - Spencer's, good to about 26 arcminutes of
    declination - because a band prediction does not care. Then the sextant
    tool needed a sun accurate enough to navigate by, and having two suns in
    one program, one of them knowingly wrong, is not a thing to keep.

    The swap moves this by at most 0.445 degrees, which moves modelled foF2 by
    0.02 MHz against a model whose own error is 1.11, so the constants fitted
    below still stand. It costs about five microseconds a call.
    """
    alt = celestial.altitude(lat, lon, when or datetime.now(timezone.utc))
    return alt


# --- what the model says the ionosphere is doing -----------------------------
#
#   foF2 = base(flux) x solar(sun angle) x latitude(distance from the tropics)
#
# The shape is Chapman-ish; the constants were fitted to the GIRO/Digisonde
# network - 27 stations spanning 140 degrees of sun angle and 105 of latitude -
# by least squares on log foF2, then checked leave-one-out so they describe the
# ionosphere rather than the evening they were taken from:
#
#   mean absolute error      1.43 -> 1.11 MHz    (out of sample)
#   within 25% of measured   11/27 -> 18/27
#   median bias              0.75x -> 1.00x
#
# What this replaces was flat after dark. The old day term was sin(elevation)
# raised to a power, which is exactly zero at every negative angle, so the
# whole night collapsed to a single number - the same one for every latitude,
# every season and every hour after sunset. It was also a quarter low, and that
# is what put 20m above the MUF at midnight while the wall chart beside it
# still said Fair.
#
# It remains a model of the average ionosphere rather than of yours. What
# closes that gap is `calibration` below, which measures how wrong it is now.

# The layer does not follow the sun, it chases it. Production switches on with
# sunlight and stops with it, but loss at F2 heights is slow - recombination
# there runs in tens of minutes to hours - so electron density goes on building
# after the sun starts down, and foF2 peaks in the early afternoon rather than
# at local noon. Every sonde in the network shows it.
#
# Modelled as what it is: production put through the layer's own inertia. The
# drive is averaged over the hours behind it with an exponential weight, which
# is the first-order form of dN/dt = production - N/tau and is the standard way
# to say "this responds, but not at once".
#
# A causal average of a symmetric bump peaks after the bump does, which is the
# whole effect and is why an earlier draft of this did not work: taking the
# greater of the drive now and the drive two hours ago slows the evening decay
# but leaves the maximum exactly at noon, and the flat top it appears to
# produce is a tenth of a megahertz of rounding rather than the ionosphere.
#
# Two hours is a middle value for the time constant. The real figure varies
# with season, latitude and longitude sector, and one number cannot carry that
# - this is an approximation and is labelled as one. The direction is not in
# doubt: every sonde in the network shows the afternoon maximum.
#
# One honest cost. The constants below were least-squares fitted against the
# *unlagged* drive, so they are no longer the optimum for this shape: the
# smoothed peak comes out about 3% lower than the fitted one, the morning
# perhaps 8% lower and the evening as much higher. That is well inside the
# model's own 1.11 MHz error, and it is systematic rather than random, which
# is worth saying out loud. They want refitting against the network the next
# time that dataset is to hand. Where a sonde is in reach it does not arise:
# `calibration` measures the model against what was actually observed and
# scales it, and it compares like with like because the lag is applied on both
# sides of that comparison.
F2_LAG_HOURS = 2.0
F2_LAG_STEP = 0.5             # how finely the hours behind are sampled
F2_LAG_SPAN = 6.0             # how far back is worth sampling at all

FOF2_FLUX = (7.50, 0.0427)    # foF2 overhead at the equator: floor, and per SFI
FOF2_NIGHT = 0.49             # the share of that which survives the night
FOF2_POWER = 2.57             # how sharply the layer follows the sun by day
FOF2_LATITUDE = 0.72          # how much of it has gone by the poles
FOF2_TROPICS = 20.0           # ...counted from here, not from the equator
ASSUMED_LATITUDE = 45.0       # no QTH: mid-latitudes is the least wrong guess

# foF2 to MUF(3000): the secant of the incidence angle for a 3000 km hop. Every
# sonde reports its own as M(3000)F2, and it is not the 3.2 this used to
# assume - across the network on one evening it ran 2.48 to 3.66, median 2.90.
# When stations are in reach their own figures are used; this is the fallback.
M3000_DEFAULT = 2.9

# What the ionosphere has ever actually been observed doing. The model is a
# fitted curve and the anchor is a multiplier, and neither of them knows that:
# left alone they will assert a critical frequency the earth has never had.
# Stacked up - a high flux, an overhead sun, an equatorial latitude, and a
# sonde correction of two - this could reach 130 MHz, which is not an
# ionospheric prediction, it is arithmetic that got away.
#
# foF2 runs from about 1 MHz on a polar winter night to 15 or 16 at the crests
# of the equatorial anomaly on a solar-maximum afternoon. It does not go
# outside that, so neither does this. At 16 MHz and the highest M factor the
# network reports, the ceiling on MUF(3000) works out near 59 MHz - which
# correctly still allows the rare 6 m F2 opening rather than legislating it
# away, and forbids the rest.
FOF2_OBSERVED = (1.0, 16.0)


def _bounded(fof2):
    """Keep a critical frequency inside what has ever been measured."""
    low, high = FOF2_OBSERVED
    return max(low, min(high, fof2))


def _drive(elevation):
    """The sun's grip on the layer, 0 to 1.

    sin(elevation) mapped onto 0-1, so the term goes on varying after sunset
    instead of clipping to zero the moment the sun touches the horizon.
    """
    return max(0.0, min(1.0, 0.5 * (1.0 + math.sin(math.radians(elevation)))))


# Thirteen sun positions per call, and the outlook asks for the same twenty-five
# hours once per band. Cached, that is 25 computations instead of 275 - which
# on a Pi is the difference between 48 ms and single figures for the strip
# behind the propagation page. Small enough that it costs nothing to hold, and
# the keys age out on their own as the hours move.
@functools.lru_cache(maxsize=512)
def f2_drive(lat, lon, when):
    """How hard the layer is being driven, allowing for its own inertia.

    The sun over the hours behind this one, weighted so that the recent hours
    count for most and six hours ago counts for almost nothing. See the note
    above F2_LAG_HOURS for why it is the hours behind rather than this one.
    """
    total = weight = 0.0
    steps = int(F2_LAG_SPAN / F2_LAG_STEP) + 1
    for step in range(steps):
        hours = step * F2_LAG_STEP
        share = math.exp(-hours / F2_LAG_HOURS)
        total += share * _drive(
            solar_elevation(lat, lon, when - timedelta(hours=hours)))
        weight += share
    return total / weight if weight else 0.0


# The season, as the record shows it. A sun-angle model has no idea that the
# F layer over the middle latitudes is denser on a winter noon than a summer
# one - the winter anomaly, a matter of the neutral atmosphere's composition
# rather than its lighting - nor that summer nights hold more than winter
# nights. It was 11 MHz low at noon in December, which is 15 m, 12 m and 10 m
# called shut on days they were open, and nobody saw it because the code was
# written in August, when the sun angle happens to be about right.
#
# So the model carries the season as a factor on foF2 by month and by sky.
# FITTED, not derived: from 12 September 2025 to 12 September 2026 at the
# five Digisondes that reported (Alpena, Idaho, Eglin, Millstone Hill,
# Austin - 30 to 45 N), the median of measured over modelled foF2, one
# reading an hour, at least a day of hours per cell. One year, one phase of
# one cycle, one band of latitude; it is the fallback for a unit that has
# never calibrated, and a unit that has (see forecastlog.calibration)
# learns its own on top of it. "gray" covers twilight too.
SEASONAL_FOF2 = {
    "01": {"dark": 0.78, "gray": 1.16, "lit": 1.59},
    "02": {"dark": 0.95, "gray": 1.15, "lit": 1.62},
    "03": {"dark": 1.04, "gray": 1.38, "lit": 1.49},
    "04": {"dark": 1.11, "gray": 1.09, "lit": 1.23},
    "05": {"dark": 1.19, "gray": 1.13, "lit": 1.05},
    "06": {"dark": 1.28, "gray": 1.23, "lit": 1.01},
    "07": {"dark": 1.13, "gray": 1.07, "lit": 0.97},
    "08": {"dark": 1.17, "gray": 1.14, "lit": 1.08},
    "09": {"dark": 1.10, "gray": 1.09, "lit": 1.26},
    "10": {"dark": 1.05, "gray": 1.39, "lit": 1.63},
    "11": {"dark": 0.88, "gray": 1.14, "lit": 1.65},
    "12": {"dark": 0.75, "gray": 1.13, "lit": 1.57},
}
SEASONAL_FITTED = "2025-09-12 to 2026-09-12, GIRO stations AL945, IF843, EG931, MHJ45, AU930"


def seasonal_factor(when, regime):
    """The season's factor on foF2 for an hour, or 1.0 with no time to go on."""
    if when is None:
        return 1.0
    cell = SEASONAL_FOF2.get(when.strftime("%m"))
    if not cell:
        return 1.0
    return cell.get("gray" if regime == "twilight" else regime, 1.0)


def _fof2(sfi, elevation, lat=None, drive=None, when=None):
    """Critical frequency of the F2 layer, unrounded. See the note above.

    `drive` is the layer's own idea of how sunlit it is, from `f2_drive`, for
    callers that know the time and the place and can work it out. Without it
    the layer follows the sun exactly, which is what this did before and is
    still the right answer when all anybody has is an angle. `when` lets the
    season in (SEASONAL_FOF2); without it there is no season, as before.
    """
    base = FOF2_FLUX[0] + FOF2_FLUX[1] * max(0.0, sfi - 60.0)
    if drive is None:
        drive = _drive(elevation)
    solar = FOF2_NIGHT + (1.0 - FOF2_NIGHT) * drive ** FOF2_POWER
    away = max(0.0, abs(ASSUMED_LATITUDE if lat is None else lat) - FOF2_TROPICS)
    value = base * solar * max(0.25, 1.0 - FOF2_LATITUDE * away / 70.0)
    if when is not None:
        value *= seasonal_factor(when, sun_regime(elevation, lat, when))
    return _bounded(value)


def levels(sfi, elevation, lat=None, m3000=None, anchor=1.0, drive=None, when=None):
    """foF2 and MUF for one place and one moment, as they will be shown.

    The only place these two numbers are made. Everything that displays either
    of them comes through here, which is what stops the propagation page, the
    band plan and the Lab from each arriving at their own answer.

    The MUF is worked out from the *rounded* foF2 rather than the unrounded
    one, so the pair multiplies out. They appear beside each other, and an
    operator who checks them with a calculator should find that they agree; a
    twentieth of a megahertz of precision is a fair price for that, being far
    inside what the model is right to anyway.
    """
    # Bounded again after the anchor: a measurement can sharpen the model, but
    # a multiplier applied to it must not carry it somewhere the ionosphere has
    # never been.
    fof2 = round(_bounded(_fof2(sfi, elevation, lat, drive, when) * anchor), 1)
    return round(fof2 * (m3000 or M3000_DEFAULT), 1), fof2


def estimate_muf(sfi, elevation, lat=None, m3000=None):
    """A teaching-grade MUF(3000) and foF2 from flux, sun angle and latitude.

    Not a substitute for an ionosonde - it exists so the dashboard can show how
    critical frequency tracks the sun, which is the point the pools test. Where
    a sonde is in reach, `calibration` scales this to meet what it measured.
    """
    return levels(sfi, elevation, lat, m3000)


def _band_rows(ham, regime, muf):
    period = "day" if regime == "lit" else "night"
    rows = []
    for name, freq, group in BANDS:
        if group:
            rating = ham["conditions"].get((group, period), "")
        else:
            eskip = ham["vhf"].get("E-Skip/north_america", "")
            rating = "Good" if eskip and "closed" not in eskip.lower() else "Band Closed"
        score = RATING_SCORE.get(rating, 0)
        if freq > muf:
            note = f"above the estimated {muf} MHz MUF - refraction fails, signals escape"
        elif regime == "twilight" and freq <= 7.0:
            note = ("the sun will not clear the D layer tonight - no gray "
                    "line at this latitude in this season, and absorption "
                    "never reaches zero")
        elif regime == "gray" and freq <= 7.0:
            note = ("gray line - the sun is down here but not on the D layer, "
                    "so absorption is collapsing and the low bands are opening")
        elif regime == "dark" and freq >= 21:
            note = "high bands normally close after dark"
        elif regime == "lit" and freq <= 3.5:
            note = "D-layer absorption keeps the low bands short by day"
        else:
            note = ""
        rows.append({"band": name, "mhz": freq, "rating": rating or "No data",
                     "score": score, "note": note})
    return rows


def _sources():
    """hamqsl and SWPC at the same time rather than one after the other.

    Three requests go out per refresh - one to hamqsl, two to SWPC - and not
    one of them needs the answer to any other. Sent one after another they cost
    three DNS lookups and three TLS handshakes end to end, which on a domestic
    link is most of the wall clock and none of the work. Measured on the
    operator's own connection: 419 ms in a row became 141 ms together.
    """
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sky") as pool:
        ham_job, swpc_job = pool.submit(_hamqsl), pool.submit(_swpc)
        # hamqsl is the one that has to answer: SWPC failing costs a couple of
        # numbers, hamqsl failing means there is no reading at all. Asking for
        # its result first lets its exception out while the pool still waits
        # for the other to finish on the way past.
        return ham_job.result(), swpc_job.result()


def _refresh_behind(lat, lon):
    """Fetch a new reading in the background, for a page served a stale one."""
    if _refreshing.is_set():
        return
    failed_at = _tries["at"] if _tries["ok"] is False else None
    if failed_at is not None and (datetime.now(timezone.utc) - failed_at).total_seconds() < RETRY_AFTER_FAIL_S:
        return
    _refreshing.set()

    def work():
        try:
            got = snapshot(lat, lon, force=True)
            if got.get("ok"):
                log.info("space weather: refreshed behind the page")
            else:
                log.warning("space weather: the refresh behind the page got nothing - %s",
                            got.get("error"))
        except Exception:
            # A thread that dies here must not take the stale reading with it:
            # the page already has its answer and the next one will try again.
            log.exception("space weather: the refresh behind the page failed")
        finally:
            _refreshing.clear()

    threading.Thread(target=work, name="sky-refresh", daemon=True).start()


def snapshot(lat=None, lon=None, force=False):
    """Current conditions, cached. Returns a dict the dashboard renders directly.

    A reading older than CACHE_MINUTES is still a reading, and it is handed
    over at once while the new one is fetched behind the page. Waiting for the
    fetch was costing the page somebody else's round trip - three of them - and
    on a bad day rather more than that: each request is allowed fifteen
    seconds, so a hamqsl that had gone quiet could hold the band conditions for
    the best part of a minute with a perfectly good reading sitting in memory.
    Nothing here is worth that, and the number on screen is honest about its
    age.

    Two cases still wait, and should. `force` is somebody pressing Refresh and
    asking to be told something new. And a unit with nothing cached at all has
    nothing to serve instead - the start-up prefetch exists so that this is the
    first page of the run and no other.
    """
    now = datetime.now(timezone.utc)
    where = (round(lat, 1), round(lon, 1)) if lat is not None else None
    with _cache_lock:
        held, at, held_where = _cache["data"], _cache["at"], _cache["where"]
    if held is not None and not force and held_where == where and at is not None:
        old = now - at
        if old < timedelta(minutes=CACHE_MINUTES):
            out = dict(held)
            out["cached"] = True
            return out
        _refresh_behind(lat, lon)
        out = dict(held)
        out["cached"] = True
        # Said plainly, so a page showing an old reading can say so rather than
        # presenting it as this minute's.
        out["stale"] = True
        out["refreshing"] = _refreshing.is_set()
        out["age_minutes"] = int(old.total_seconds() // 60)
        tries = dict(_tries)
        if tries["since"] is not None:
            out["failing_since"] = tries["since"].isoformat()
            out["tried"] = tries["at"].isoformat()
            out["try_error"] = tries["error"]
        return out
    return _build(lat, lon, where, now)


def _build(lat, lon, where, now):
    """Fetch and work out a reading, and put it in the cache."""
    try:
        ham, swpc = _sources()
    except Exception as exc:                       # network, DNS, malformed XML
        # The cache is left alone: a reading that is old beats none at all, and
        # the caller above has already handed the old one over.
        log.warning("space weather: could not reach hamqsl.com (%s)", exc)
        _tries.update(at=now, ok=False, error=f"could not reach hamqsl.com ({exc})",
                      since=_tries["since"] or now)
        return {"ok": False, "error": f"could not reach hamqsl.com ({exc})",
                "fetched": now.isoformat()}

    def num(key, default=0.0):
        try:
            return float(ham.get(key, "") or default)
        except ValueError:
            return default

    sfi = num("solarflux", 70)
    a_index = num("aindex")
    k_index = swpc.get("kp", num("kindex"))
    a_index = swpc.get("a_running", a_index) or a_index
    elevation = solar_elevation(lat, lon) if lat is not None else None
    if elevation is not None:
        regime = sun_regime(elevation, lat, now)
    else:
        # No QTH set: the machine's own clock is the best guess we have, and a
        # clock cannot see a terminator. Answering only "lit" or "dark" is
        # honest about that - claiming the middle state with no position would
        # be inventing the one thing this change exists to stop inventing.
        regime = "lit" if 6 <= datetime.now().hour < 18 else "dark"
    # The wall chart has a day column and a night column and always will. Gray
    # reads off the night one: that column is about the absorber, and by then
    # the absorber has gone.
    is_day = regime == "lit"
    # With no QTH there is no sun angle, and this used to take a daytime one
    # for the MUF and a night-time one for everything that read it - a noon MUF
    # scored against midnight absorption, which said 20m was open at 82/100 in
    # the small hours. One assumed angle now, used for both.
    assumed = elevation if elevation is not None else (25.0 if is_day else -25.0)

    # What the ionosonde network makes of the model, if it can see where you
    # are. This is what keeps the three pages agreeing: the propagation page,
    # the band plan and the lab all read the numbers below, so correcting them
    # here corrects them everywhere rather than in one view out of three.
    cal = calibration(sfi, lat, lon)
    # Only where there is a place and therefore a real sun: with no QTH the
    # assumed angle is a stand-in for a sky nobody has, and lagging a stand-in
    # by two hours would be arithmetic on a guess.
    driven = (f2_drive(lat, lon, now)
              if lat is not None and elevation is not None else None)
    muf, fof2 = levels(sfi, assumed, lat, cal and cal["m3000"],
                       cal["factor"] if cal else 1.0, drive=driven,
                       when=now if lat is not None else None)

    data = {
        "ok": True,
        "fetched": now.isoformat(),
        "updated": ham.get("updated", ""),
        "source": ham.get("source", "N0NBH"),
        "sfi": sfi, "a_index": a_index, "k_index": k_index,
        "sunspots": num("sunspots"), "xray": ham.get("xray", ""),
        "solar_wind": swpc.get("solar_wind") or num("solarwind"),
        "aurora": num("aurora"), "aurora_lat": num("latdegree"),
        "geomag": ham.get("geomagfield", ""), "noise": ham.get("signalnoise", ""),
        "muf": muf, "fof2": fof2,
        # The measured layer height, carried here for the same reason foF2 is:
        # the propagation page, the band plan, the hop tool and the path tool
        # all read this, so it is corrected once rather than in four views.
        "hmf2": (cal or {}).get("measured_hmf2") or HMF2_DEFAULT,
        "hmf2_measured": bool((cal or {}).get("measured_hmf2")),
        "muf_source": cal["source"] if cal else "modelled",
        "calibration": cal,
        "elevation": round(elevation, 1) if elevation is not None else None,
        # The angle actually used, which is the assumed one when there is no
        # QTH. Anything deriving its own would drift away from these numbers.
        "elevation_used": round(assumed, 1),
        "regime": regime,
        # Kept because a two-column wall chart still needs one bit, and three
        # pages read this. It is now "lit", not "not dark".
        "is_day": is_day, "located": elevation is not None,
        "bands": _band_rows(ham, regime, muf),
        "vhf": ham["vhf"],
        "verdict": verdict(sfi, k_index, a_index, fof2=fof2,
                           hmf2=(cal or {}).get("measured_hmf2"), m3000=(cal or {}).get("m3000")),
        "cached": False,
    }
    with _cache_lock:
        _cache["at"], _cache["data"], _cache["where"] = now, data, where
    if _tries["since"] is not None:
        log.info("space weather: hamqsl.com answered again, after failing since %s", _tries["since"].isoformat())
    _tries.update(at=now, ok=True, error=None, since=None)
    return data


def nvis_door(fof2, hmf2=None, m3000=None):
    """The highest frequency that comes back to a station a few hundred
    kilometers away: foF2 times the layer's factor for a hop that short -
    the same door the reach map draws its near zone by, so the words and
    the map agree."""
    from . import patterns
    hmf2 = float(hmf2 or HMF2_DEFAULT)
    factor = patterns.muf_factor_table(hmf2, patterns.layer_thickness(hmf2), m3000=m3000)
    return float(fof2) * factor(NVIS_REACH_KM / 2.0)


def nvis_band(door):
    """The highest amateur HF band that comes back from overhead, or None."""
    under = [(n, f) for n, f, _ in BANDS if f <= 30.0 and f <= door and n not in PERSONAL]
    return max(under, key=lambda b: b[1])[0] if under else None


def near_words(fof2, hmf2=None, m3000=None):
    """A sentence for the headline when 40 m cannot reach anybody near, or ''.

    The headline said "expect the action on 40m and below" on a night with
    foF2 at 2.7 MHz, beside a MUF of 8.3: true for a thousand miles out,
    and read as true for the next county, where 40 m goes straight up and
    through. The MUF is for a 3,000 km hop; near is foF2's."""
    if not fof2:
        return ""
    door = nvis_door(fof2, hmf2, m3000)
    if door >= 7.0:
        return ""
    band = nvis_band(door)
    return (f" Near - out to a few hundred miles - "
            + (f"{band} is the band now" if band else "no HF band comes back from overhead now")
            + f": foF2 is {float(fof2):.1f} MHz, so 40m goes straight up and through.")


def verdict(sfi, k, a, fof2=None, hmf2=None, m3000=None):
    """One honest sentence about what tonight looks like - and, when 40 m
    cannot come back from overhead, which band can (see near_words)."""
    return _verdict(sfi, k, a) + near_words(fof2, hmf2, m3000)


def _verdict(sfi, k, a):
    if k >= 6 or a >= 30:
        return ("Geomagnetic storm in progress. Expect absorption and auroral "
                "flutter on the high bands and poor polar paths.")
    if k >= 4:
        return ("Unsettled field. Paths over high latitudes will be degraded; "
                "the low bands may be noisy.")
    if sfi >= 150 and k <= 3:
        return ("Strong flux with a quiet field - the high bands should be open "
                "and 10m/12m are worth checking.")
    if sfi >= 100:
        return ("Moderate flux, quiet field. 20m should be reliable; the higher "
                "bands open in daylight.")
    return ("Low flux. Expect the action on 40m and below, with 20m opening "
            "around daylight hours.")


# --- how good a band is, as a number ----------------------------------------
#
# A wall chart says Poor, Fair or Good for a group of bands, twice a day. That
# is enough to know whether to bother; it is not enough to decide whether to
# call CQ on SSB now or wait two hours and use CW, which is the decision an
# operator is actually making. So ELMER computes a number for one band at one
# moment, out of the three things that decide it and can be known here:
#
#   The band against the MUF. Above the maximum usable frequency a signal
#   goes through the F layer instead of coming back, so the band is shut. Just
#   under it is the sweet spot - the least absorption for the longest hop -
#   and well under it the path still works but every hop costs more.
#
#   D-layer absorption. The D layer exists only in daylight and absorbs in
#   proportion to roughly the inverse square of frequency, which is why 80m is
#   a local band at noon and a continental one at midnight.
#
#   The geomagnetic field. A disturbed field means absorption and flutter,
#   worst on paths near the poles, and a noisier low band.
#
# It is a teaching-grade model and says so wherever it is shown. It is not
# VOACAP: it knows nothing about your antenna, your power, the far end, or the
# path between you. What it is honest about is the shape of the day, and the
# shape of the day is what timing decisions are made on.

# --- where the absorbing layer actually is -----------------------------------
#
# A point 80 km up does not lose the sun when the ground does. It stays lit
# until the sun is acos(R/(R+h)) below the horizon, and for the D layer that is
# about nine degrees; for the F2 peak at 300 km it is about seventeen.
#
#     D layer    70-90 km    lit to about  -8.5 to -9.6 degrees
#     F2 peak       300 km   lit to about      -17.2 degrees
#
# Between those two the D layer is dark and the F2 is still lit: absorption
# gone, ionisation still up. That is the gray line, it is plain geometry, and
# it lasts the half hour or so the effect is known to last.
#
# The term this replaces used max(0, sin(elevation)) - the sun as the *ground*
# sees it - so absorption switched off at the geometric horizon, nine degrees
# early and all at once. The evening went from full daytime absorption to none
# between one sample and the next, and the window collapsed to an instant.
#
# This is the local half of the problem. It gets the shape of your own evening
# right; it still cannot tell you that the path to a station on the far side of
# the terminator is open, because band_score is handed one sun angle - yours -
# and a path has two ends.
EARTH_RADIUS_KM = geo.EARTH_R_KM
D_LAYER_KM = 80.0
D_LAYER_DIP = math.degrees(math.acos(EARTH_RADIUS_KM /
                                     (EARTH_RADIUS_KM + D_LAYER_KM)))

def night_floor(lat, when):
    """The sun's elevation at local solar midnight - the deepest it will get.

    Closed form: at midnight the hour angle is 180 degrees, so cos(lha) is -1
    and the spherical triangle collapses to asin(-cos(lat + dec)). Checked
    against a minute-by-minute scan at Anchorage and Fairbanks on the solstice:
    identical to two decimal places, and it costs one trig call instead of
    1440 solar positions.
    """
    dec = celestial.sun_position(when)["dec"]
    return math.degrees(math.asin(
        max(-1.0, min(1.0, -math.cos(math.radians(lat + dec))))))


def day_ceiling(lat, when):
    """And the highest, at local noon. Below zero means the sun never rises."""
    dec = celestial.sun_position(when)["dec"]
    return 90.0 - abs(lat - dec)


def sun_regime(elevation, lat=None, when=None):
    """Which of four states the sky overhead is in, from the sun's angle.

    "lit"  - the sun is up and the D layer is absorbing.
    "gray" - the sun has set on the ground but not yet on the D layer 80 km up.
             Absorption is collapsing while the F layer stays ionised, and that
             gap is the gray line. It ends at the D layer's own horizon.
    "dark" - the D layer is wholly in shadow. Absorption is already zero and
             has been for some minutes; nothing further happens to it.

    "twilight" - the sun is down and the D layer will not clear tonight, or it
             is up and never rises. There is no gray line here because there is
             no terminator passage: at Anchorage on the solstice the sun bottoms
             out 5.3 degrees down, the layer 80 km up keeps its light all night,
             and 80 m absorption never falls below 8 - a third of its noon
             value. Reported without the two states given lat and `when`, that
             stretch was called "gray line" for five hours, which is the summer
             at high latitude being sold as the best hour of the day.

    The upper edge is the ground terminator and the lower one is the layer
    height, and the interval between them is not a convention - it is exactly
    where `band_score`'s own absorption term falls from a third of its noon
    value to nothing. On 8 September at 46.6 N: 13.3 at sunset, 6.7 a quarter
    of an hour later, 0.0 by the time the sun is nine degrees down.

    What this replaces hung the lower edge on the F2 peak's dip - 17 degrees,
    the angle at which 300 km stops being sunlit - on the reasoning that the
    reflector outlasts the absorber. It does, but not for that reason: F2
    ionisation survives the night by slow recombination, not by staying lit,
    which is why 80 m works at two in the morning with the F layer long dark.
    Hanging the window on illumination put it between 9 and 17 degrees down -
    an hour that began after the absorption had already finished going. It
    named the gray line half an hour after the gray line, and at 50 N in June,
    where the sun never reaches 17 degrees down at all, it named it for five
    hours straight.

    Nothing here is a new model. `_fof2` and `band_score` already ramp
    continuously through all three states; this exists so that the parts which
    have to name a state - a wall chart with two columns, a strip of colored
    hours, a sentence of advice - name the same one, on the same evidence.
    """
    if elevation is None:
        return None
    if elevation >= 0.0:
        return "lit"
    # A gray line is a terminator passage. Where the sun neither sets on the D
    # layer nor rises at all, there is not one to name, and the honest answer
    # is that this is twilight - which is a real state of its own at latitude,
    # and not the same claim. Without a position this cannot be known, so the
    # geometry is reported as it stands.
    crosses = (lat is None or when is None
               or (night_floor(lat, when) <= -D_LAYER_DIP
                   and day_ceiling(lat, when) >= 0.0))
    if elevation >= -D_LAYER_DIP:
        return "gray" if crosses else "twilight"
    return "dark"

# --- how far inside the auroral oval the operator is -------------------------
#
# `band_score` has always printed "worst near the poles" beside its K-index
# penalty and then applied the same number at every latitude. The words were
# right and the arithmetic was not: a K of 5 in Minnesota is an unsettled
# afternoon, and a K of 5 at Fairbanks is the oval overhead and the polar paths
# shut. Nothing in the score could tell those apart.
#
# What decides it is geomagnetic latitude, not geographic, and the two are far
# apart over North America because the pole is over Arctic Canada rather than
# the geographic one. Pequot Lakes is 46.6 N and 55 geomagnetic; Fairbanks is
# 64.8 and 65.7. A dipole is enough here - checked against published corrected
# geomagnetic latitudes, it lands within a degree at both - and the alternative
# is shipping a field model to scale one penalty.
GEOMAG_POLE = (80.7, -72.7)         # IGRF dipole north pole, near enough

# Where the existing constant was fitted. N0NBH's ratings are aimed at
# mid-latitude North America and Europe, which is about 55 geomagnetic, so the
# factor is 1.0 there and this change moves nobody who was already right.
AURORAL_REF = 55.0
# The quiet equatorward edge of the oval. Superseded by the observed boundary
# when the feed reports one, which is the whole point of it being in the feed.
AURORAL_EDGE = 65.0
AURORAL_MAX = 2.5


def geomagnetic_latitude(lat, lon):
    """Latitude measured from the magnetic pole, which is what aurora obeys."""
    pole_lat, pole_lon = GEOMAG_POLE
    phi, phi_p = math.radians(lat), math.radians(pole_lat)
    d_lon = math.radians(lon - pole_lon)
    return math.degrees(math.asin(max(-1.0, min(1.0,
        math.sin(phi) * math.sin(phi_p)
        + math.cos(phi) * math.cos(phi_p) * math.cos(d_lon)))))


def auroral_factor(geomag_lat, boundary=None):
    """How much harder a disturbed field bites here than at mid-latitudes.

    1.0 at the latitude the K-index penalty was fitted for, falling to 0.5 in
    the tropics where a geomagnetic storm is somebody else's problem, and
    doubling at the oval's edge. It scales the disturbance rather than adding
    absorption of its own: at K 2 and below the field is quiet and this
    multiplies nothing, which is the conservative reading and keeps the model
    from inventing an aurora on a calm day.
    """
    if geomag_lat is None:
        return 1.0
    edge = float(boundary) if boundary else AURORAL_EDGE
    edge = max(AURORAL_REF + 5.0, min(75.0, edge))
    g = abs(geomag_lat)
    if g <= 30.0:
        return 0.5
    if g <= AURORAL_REF:
        return 0.5 + 0.5 * (g - 30.0) / (AURORAL_REF - 30.0)
    if g <= edge:
        return 1.0 + (g - AURORAL_REF) / (edge - AURORAL_REF)
    return min(AURORAL_MAX, 2.0 + 0.5 * (g - edge) / 10.0)


# Absorption at the top of the scale, for the lowest band under a noon sun.
#
# It was 41.5, and at 41.5 a 7 MHz signal taking a full hop through the D
# layer at its thickest lost thirteen points and 40 m read Good, 63/100, at
# noon - the same green as midnight. Every operator knows better: 40 m at
# midday is a regional band, and anything further is CW and FT8 work, not
# SSB. 80 m read Poor at noon when for a long hop it is simply shut. The
# frequency law is unchanged - the D layer's bill falls as roughly 1/f^1.6
# here, a shade softer than the textbook square - so the scale is what was
# wrong, by about a factor of two. At 80: 160 m and 80 m are closed for a
# full hop at noon, 60 m is Poor, 40 m is Fair, 30 m is Good, 20 m is
# untouched - which is the day as it is worked.
D_ABSORPTION = 80.0
D_ABSORPTION_CAP = 70.0        # the most any band can be charged

# How much of the "far below the MUF" penalty comes off once the D layer has
# gone. That penalty and `D_ABSORPTION` are two descriptions of the same loss,
# and after dark only one of them correctly falls to nothing - so without this
# the low bands are charged twice for a layer that is not there, and 80 m
# reads "Good" through the hours it is at its best.
#
# Not 1.0. Being well under the MUF still is not the sweet spot: below the LUF
# nothing works at any hour, and the lowest bands stay noisy after dark
# whatever the ionosphere is doing. What this buys 80 m on a quiet night is
# the difference between Good and Excellent, which is where it belongs.
NIGHT_RELIEF = 0.7

# The shape of a band's score against the MUF, as fractions of it. The peak is
# where the optimum working frequency sits - the FOT, about 0.85 of MUF(3000)
# in the textbooks; 0.8 here, where this scale has always put it. At the MUF
# itself a full hop works about half the time, so the score is half its peak
# there rather than either side of a cliff; a third above, nothing works.
MUF_PEAK = 0.8
MUF_AT_LINE = 50.0            # the score at the MUF itself: half the peak
MUF_OVER_LIMIT = 4.0 / 3.0    # ratio past which the band is simply shut

QUALITY = [(80, "Excellent"), (60, "Good"), (35, "Fair"), (15, "Poor"),
           (0, "Closed")]

# What a score is worth in practice. FT8 and CW get through where SSB will not
# - about 10 to 15 dB below it - so the same band is open for one and shut for
# the other, and saying which is the whole point of a number rather than a
# word.
MODES = [
    (60, "SSB, and anything below it"),
    (38, "CW and FT8 comfortably; SSB will be a struggle"),
    (18, "FT8 and CW only"),
    (0, "nothing much - the band is not open"),
]


def _pick(table, score):
    for floor, label in table:
        if score >= floor:
            return label
    return table[-1][1]


# What to assume when nobody has measured it. The F2 layer is nearer 270 km by
# day and 330 at night, so a single figure is a compromise either way - it is
# here to be replaced by a reading, not to be relied on.
HMF2_DEFAULT = 300.0


def skip_km(mhz, fof2, hmf2=HMF2_DEFAULT):
    """The nearest station this band can reach. 0 means it reaches everywhere.

    None means nothing comes back at any angle. Below the critical frequency a
    signal returns even from straight up, so there is no skip zone at all;
    above it the steepest ray that still returns lands some way out, and
    everything inside that is unreachable however loud you are.
    """
    from . import patterns             # imported here: patterns has no need of us
    if not fof2 or mhz <= 0:
        return 0.0
    steepest = patterns._max_takeoff(mhz, fof2, hmf2)
    if steepest is None:
        return None
    if steepest >= 90.0:
        return 0.0
    return geo.hop_km(steepest, hmf2)


# The shallowest ray anybody actually gets away, which sets how far one hop
# reaches. Three degrees is generous for a wire and about right for a beam on a
# hill; below that the ground in front of the antenna is in the way whatever
# the ionosphere is doing.
LOWEST_TAKEOFF_DEG = 3.0

# Past this, a signal that is below the critical frequency is not doing NVIS
# any more - it is taking an ordinary low-angle hop, and calling it "straight
# up and back" at fifteen hundred kilometers would be wrong about the geometry
# even though the band does carry it.
NVIS_REACH_KM = 600.0


def one_hop_limit_km(hmf2=HMF2_DEFAULT):
    """The furthest a single hop reaches off a layer at this height."""
    return geo.hop_km(LOWEST_TAKEOFF_DEG, hmf2)


# The skywave link budget: what power decides.
#
# Whether a band comes back at all is the ionosphere's decision and no amount
# of power changes it - above the MUF a kilowatt goes through to space the
# same as five watts. But whether what comes back can be *copied* at the far
# end is power against loss against noise, and that is where five watts and a
# kilowatt are twenty-five decibels apart. path_bands() used to answer the
# first question and call it the whole answer: 20 m over 1500 km read
# "Excellent 85" at 5 W and at 1500 W alike. Reported, rightly, as not
# considering power. This is the second half.
#
# Free space over the actual ray - two slant legs to the layer per hop - plus
# the D layer by day, a ground reflection for every hop after the first, a
# little at each turn in the layer, and a fixed few dB for the polarisation
# that a wave never quite keeps through the ionosphere. Against it, the same
# noise floor and the same per-mode requirement the ground-wave and VHF
# budgets already use, so a mode hears the same depth on every page.
#
# Absorption: at noon under an overhead sun a single hop costs about 20 dB on
# 80 m, 6 on 40, 1.5 on 20 and next to nothing on 10 - the textbook inverse
# square in the frequency, scaled by how high the sun is over the D layer,
# and gone at night. This is the budget's own figure, in decibels; the
# rating's "absorb" a few hundred lines down is a penalty in points and was
# softened on purpose for being a rating and not this.
D_ABSORB_NOON_DB = 300.0          # per hop, divided by MHz squared, at an overhead sun
GROUND_HOP_LOSS_DB = 3.0          # each touch on the ground between hops
IONO_TURN_LOSS_DB = 1.0           # each turn in the layer
POLARISATION_LOSS_DB = 3.0        # Faraday rotation, taken as a median
SKY_GAIN_DBI = 2.0                # a wire at a useful angle, each end, when no antenna is known
# What the margin means. Fifteen decibels in hand is a signal that stays
# copyable through the fading a skywave path always has; nought is the edge.
SKY_SOLID_DB = 15.0
SKY_WORKABLE_DB = 5.0
LEGAL_WATTS = 1500.0              # the amateur limit; past it "more power" is not advice
REACH_SHORT_DB = 20.0             # on the reach map, this far short is dark; ten short is a long shot, and shows as one


def sky_budget(mhz, km, hops, watts, emission="ssb", elevation=0.0, hmf2=HMF2_DEFAULT,
               site="residential", gain_dbi=SKY_GAIN_DBI, noise_sun_deg=None,
               when=None, lat=None):
    """What arrives at the far end of a skywave path, against what the mode
    needs there. `km` is the ground distance, `hops` how many hops the path
    takes, `elevation` the sun's at the path's midpoint. Everything in dB
    and dBm, and the answer as a margin: positive is in hand, negative is
    short by that much - with the power that would close it."""
    from . import linkbudget
    hops = max(1, int(hops or 1))
    leg = max(1.0, float(km) / hops)
    slant = 2.0 * math.hypot(leg / 2.0, float(hmf2 or HMF2_DEFAULT))
    ray_km = hops * slant
    fspl = 32.45 + 20.0 * math.log10(max(1.0, float(mhz))) + 20.0 * math.log10(ray_km)
    sun = max(0.0, math.sin(math.radians(float(elevation or 0.0) + D_LAYER_DIP))) ** 0.75
    absorb = hops * D_ABSORB_NOON_DB * sun / (max(1.0, float(mhz)) ** 2)
    extra = ((hops - 1) * GROUND_HOP_LOSS_DB + hops * IONO_TURN_LOSS_DB
             + POLARISATION_LOSS_DB)
    tx_dbm = 10.0 * math.log10(max(0.001, float(watts)) * 1000.0)
    arrives = tx_dbm + 2.0 * gain_dbi - fspl - absorb - extra
    # The noise is heard where the signal lands, so the sun that matters to
    # it is the far end's, not the reflection's. Left out, the path's own
    # midpoint stands in - better than assuming noon everywhere, which is
    # what a figure with no sun in it at all amounts to.
    needed = linkbudget.needed_dbm(mhz, emission, site,
                                   sun_deg=elevation if noise_sun_deg is None else noise_sun_deg,
                                   when=when, lat=lat)
    # FM must clear its threshold through the sky's fades, not on average -
    # see FM_SKY_FADE_DB. The other modes degrade through a fade and are
    # rated on the average, as they were.
    fade = FM_SKY_FADE_DB if emission == "fm" else 0.0
    needed += fade
    margin = arrives - needed
    if margin >= SKY_SOLID_DB:
        verdict = "solid"
    elif margin >= SKY_WORKABLE_DB:
        verdict = "workable"
    elif margin >= 0.0:
        verdict = "marginal"
    else:
        verdict = "short"
    # The power that would put the margin at the workable line, for a row
    # that is short: what "get an amplifier" means in a number.
    watts_for = float(watts) * 10.0 ** ((SKY_WORKABLE_DB - margin) / 10.0) if margin < SKY_WORKABLE_DB else None
    # Past the legal limit, "more power" is not the advice. What is short by
    # that much is usually the D layer by day, and the answer is nightfall -
    # or a mode that hears deeper - and the row says so instead of naming a
    # number nobody may run.
    legal = watts_for is None or watts_for <= LEGAL_WATTS
    return {"margin_db": round(margin, 1), "verdict": verdict,
            "arrives_dbm": round(arrives, 1), "needed_dbm": round(needed, 1),
            "fspl_db": round(fspl, 1), "absorb_db": round(absorb, 1), "extra_db": round(extra, 1),
            "ray_km": round(ray_km), "watts": round(float(watts), 1), "emission": emission,
            "fade_db": fade,
            "watts_for": None if watts_for is None else round(watts_for, 0),
            "legal": legal,
            "daylight": absorb >= 6.0}


def path_bands(km, fof2=None, hmf2=HMF2_DEFAULT, elevation=0.0,
               k_index=2.0,
               muf=None, watts=100.0, emission="ssb", site="residential",
               unit=None):
    """Which bands could carry a contact over this distance, right now.

    The line-of-sight tool answers a different question and answers it well:
    whether two antennas can see each other. When they cannot - and past about
    fifty miles they never can - the contact is not off, it has moved to the
    ionosphere, and the operator is owed the second half of the answer rather
    than a verdict of "no".

    Three ways a band can carry a path, and they are not alternatives so much
    as different distances:

    * **Ground wave** hugs the surface and dies off fast, faster the higher the
      frequency. It is the only thing that works inside the skip zone of the
      band you are on.
    * **Straight up and back** - NVIS - covers everything out to a few hundred
      miles with no hole in the middle, and works only below the critical
      frequency.
    * **One hop** off the F2 layer lands somewhere between the near edge of the
      skip zone and the shallowest ray anybody gets away. Inside that near edge
      the band is deaf however loud you are.

    A band is reported as carrying the path when the distance falls between the
    nearest it reaches and the furthest, or when ground wave alone covers it -
    and, for a skywave path, when what arrives at the far end at these watts
    in this mode clears what the mode needs there. See sky_budget(): the sky
    decides whether a band comes back, the watts decide whether it is heard,
    and a row says which of the two it failed on.
    """
    from . import groundwave

    km = max(0.0, float(km or 0.0))
    far = one_hop_limit_km(hmf2)
    out = []
    # No critical frequency in hand is not the same as a sky that is wide
    # open, and skip_km() answers 0 for both - "reaches everywhere". Taken at
    # face value that would have this tool promising an overhead contact on
    # every low band whenever the ionosonde network was unreachable, which is
    # exactly when nobody can check it.
    blind = not fof2
    for name, mhz, _group in BANDS:
        skip = None if blind else skip_km(mhz, fof2, hmf2)
        # the ground wave is the one part of this that power and mode decide,
        # and on 11 m the power is the law's, not the operator's
        row_watts, row_emission, _cap = lawful(name, watts, emission)
        ground = groundwave.describe(mhz, watts=row_watts, mode=row_emission)
        ground_km = ground.get("km") or 0.0
        by_ground = ground_km >= km
        if skip is None:
            # Nothing comes back at any angle: the sky is shut to this band.
            sky, how = False, None
        elif skip <= 0:
            # Below the critical frequency: it returns at every angle, so the
            # only question is how far one hop carries.
            sky = km <= far
            how = ("straight up and back" if km <= NVIS_REACH_KM else "one hop")
        else:
            sky, how = (skip <= km <= far), "one hop"
        # Beyond one hop is not beyond reach. Two hops is ordinary working,
        # and saying "nothing gets there" about a path people make every day
        # would be the tool at its least useful.
        hops = 1
        if not sky and skip is not None and km > far:
            hops = int(math.ceil(km / far))
            leg = km / hops
            if (skip <= 0 and leg <= far) or (skip is not None and skip <= leg <= far):
                sky, how = True, "%d hops" % hops
        # The sky has said whether it comes back; the budget says whether
        # it is heard. Both have to hold for the band to carry the contact.
        budget = None
        heard = True
        if sky and not by_ground:
            budget = sky_budget(mhz, km, hops if hops > 1 else 1, row_watts, row_emission,
                                elevation=elevation, hmf2=hmf2, site=site)
            heard = budget["margin_db"] >= 0.0
        row = {
            "band": name, "mhz": mhz,
            "works": bool((sky and heard) or by_ground),
            "sky": bool(sky),
            "how": ("ground wave" if by_ground and not sky else how),
            "hops": hops if sky and hops > 1 else (1 if sky else None),
            "skip_km": None if skip is None else round(skip),
            "ground_km": round(ground_km),
            "watts": row_watts, "emission": row_emission,
            "one_hop_km": round(far),
            "budget": budget,
        }
        if muf is not None:
            rated = band_score(mhz, muf, elevation, k_index, fof2=fof2,
                               hmf2=hmf2)
            row["score"] = rated.get("score")
            row["label"] = rated.get("label")
            # The rating is the band's - how open the sky is on it. The row
            # is the path's. Where they disagree the path wins the label:
            # 17 m used to read "Excellent" over a distance inside its own
            # skip zone, and "Excellent" at five watts over two hops of 40 m.
            if sky and not heard:
                row["label"] = "Open, short at %g W" % row_watts
                row["score"] = 0
                if budget["legal"]:
                    fix = "about %.0f W would do" % budget["watts_for"]
                elif budget["daylight"]:
                    fix = ("no legal power would - the D layer is taking %.0f dB by day; "
                           "after dark this band is a different band" % budget["absorb_db"])
                else:
                    fix = "no legal power would; a mode that hears deeper - CW, or FT8 - might"
                row["why"] = ("%s comes back on this path, but %g W %s arrives %.0f dB short of what "
                              "the far end needs to copy it; %s"
                              % (name, row_watts, row_emission.upper(), -budget["margin_db"], fix))
            elif not sky and not by_ground and skip is not None and 0 < km < skip:
                row["label"] = "Inside the skip zone"
                row["score"] = 0
                # Skip distance is the distance across the ground to the
                # nearest person who can hear you - "how far is that" - so it
                # is read in the operator's own units. See units.py.
                row["why"] = ("%s comes back no nearer than %s on this sky; %s is inside "
                              "the skip zone, and neither power nor antenna crosses it"
                              % (name, units.say(skip, unit or units.DEFAULT),
                                 units.say(km, unit or units.DEFAULT)))
        if sky and hops > 1:
            # Geometry says yes; the path still has to be paid for. Each
            # reflection puts the signal through the D layer twice more and
            # bounces it off the ground once, and none of that is free - so a
            # band that closes in four hops is a band to call on, not a band
            # to count on.
            row["cost"] = ("%d hops means %d more trips through the absorbing "
                           "layer and %d ground reflections - possible rather "
                           "than easy" % (hops, 2 * (hops - 1), hops - 1))
        # A row the budget already explained - the sky carries it and the
        # watts do not - keeps that explanation; these are the geometry's.
        if not row["works"] and not row.get("why"):
            if blind:
                row["why"] = ("no critical frequency in hand, so ELMER cannot "
                              "say what the sky is doing - fetch an ionosonde "
                              "reading and ask again")
            elif skip is None:
                row["why"] = ("nothing comes back from the ionosphere at this "
                              "frequency just now")
            elif skip > km:
                row["why"] = ("the skip zone reaches %d km and the path is "
                              "%d - too close for this band"
                              % (round(skip), round(km)))
            else:
                row["why"] = ("further than this band reaches, even in hops")
        out.append(row)
    return {"km": round(km), "one_hop_km": round(far),
            "fof2": fof2, "hmf2": hmf2, "blind": blind,
            "bands": out,
            "any": [r for r in out if r["works"]]}


# --- where a band reaches, as a map ------------------------------------------
#
# The path model asked the same question for every cell of a coarse grid
# instead of one far end: for each cell, the sky is read at the midpoint of
# the path to it - the sun's angle there, not here, so 20 m fades where the
# far end is in the dark and 40 m fills in - the geometry says whether the
# distance is inside the skip, one hop, or several, and the band's score at
# that sky is charged for the hops. Ten-degree cells, 648 of them, a few
# tens of milliseconds on a Pi, cached with the reading it was made from.
# The one big assumption is the one the whole model makes: one sonde's
# reading, anchoring a modelled sky, applied everywhere. It is a shape.
REACH_STEP = 5                     # 2592 cells: about a tenth of a second here, a second on a Pi, cached
REACH_HOP_COST = 0.75              # each hop past the first keeps this much of the score
EARTH_CIRCUMFERENCE_KM = 40030.0   # 2 pi times the mean radius, 6371 km
LONG_PATH_MAX_KM = 28000.0         # about seven hops: past it the long way cannot win


def _midpoint(lat1, lon1, lat2, lon2):
    """The point halfway along the great circle, where a hop is reflected."""
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    x = math.cos(p1) * math.cos(l1) + math.cos(p2) * math.cos(l2)
    y = math.cos(p1) * math.sin(l1) + math.cos(p2) * math.sin(l2)
    z = math.sin(p1) + math.sin(p2)
    h = math.hypot(x, y)
    if h < 1e-9 and abs(z) < 1e-9:
        return lat1, lon1
    return math.degrees(math.atan2(z, h)), math.degrees(math.atan2(y, x))


# The edges the geometry draws are cliffs - inside the skip it is nothing,
# a meter outside it is the band's score - and the ionosphere's are not:
# the critical frequency the skip is worked out from is a reading with a
# tenth of itself of uncertainty, and the layer is not a mirror. So each
# edge is softened over a band either side of it, which is what the real
# map looks like and what keeps the picture from reading as a stencil.
REACH_EDGE = 0.12                  # the soft band, as a fraction of the distance at the edge


def _soft(km, edge, inside_below=True):
    """0 to 1 across a band round `edge`: 1 past it (or before it, when the
    open side is below), 0 on the closed side, smooth between."""
    if edge is None or edge <= 0:
        return 1.0
    half = edge * REACH_EDGE
    t = (km - edge + half) / (2 * half) if inside_below else (edge + half - km) / (2 * half)
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def takeoff_weights(kind, height_wl, layer_km, db_floor=18.0, mhz=None, heading=None, ground="average"):
    """How much of the antenna's signal leaves at the angle each hop needs.

    The reach map used to score every cell by the sky alone, and so a low
    inverted V and a dipole half a wavelength up drew the same map, which
    is not what a log book says. The difference between them is the
    takeoff angle: a path 300 km out leaves at about 70 degrees, one 2500
    km out at about 8, and a low horizontal wire radiates almost all of its
    power straight up while a high one has a lobe near 25 degrees and a
    hole overhead. So each cell's score is scaled by the antenna's own
    elevation pattern at the angle its first hop needs, in decibels against
    the antenna's best angle: a loss of `db_floor` dB or more is nothing.

    Returns a function of (ground distance for one hop, bearing) -> 0..1.
    With `mhz` the ground is real earth of the kind named, the image's
    strength and phase from the Fresnel coefficient, which is what lifts a
    vertical's lobe off the horizon over ordinary soil; with `heading` the
    element's own pattern toward each bearing is in it too - a wire's ends,
    a Yagi's front. Real terrain still moves the lobes, and the note says so.
    """
    from . import patterns
    # The level is kept: 1.0 is the element alone in free space, so a wire
    # a fifth of a wave up shows the image's reinforcement overhead as gain
    # and a wire half a wave up shows the cancellation there as a hole - in
    # decibels against one reference, not against each antenna's own peak,
    # so that moving the height on the panel moves the map by the right
    # amount and not only into the right shape.
    curve = patterns.elevation_raw(kind, height_wl, mhz=mhz, ground=ground)
    # a table of hop distance against takeoff angle, so a leg can be turned
    # back into the angle that lands it; hop_km falls as the angle rises
    angles = [p["deg"] for p in curve]
    fields = [p["field"] for p in curve]
    kms = [geo.hop_km(a, layer_km) for a in angles]

    def weight(leg_km, bearing=None):
        # the angle whose hop lands this leg: walk the table (181 rows)
        if leg_km >= kms[0]:
            field, deg = fields[0], angles[0]
        elif leg_km <= kms[-1]:
            field, deg = fields[-1], angles[-1]
        else:
            lo, hi = 0, len(kms) - 1
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if kms[mid] >= leg_km:
                    lo = mid
                else:
                    hi = mid
            t = (kms[lo] - leg_km) / max(1e-9, kms[lo] - kms[hi])
            field = fields[lo] + (fields[hi] - fields[lo]) * t
            deg = angles[lo] + (angles[hi] - angles[lo]) * t
        if heading is not None and bearing is not None:
            field *= patterns.field_toward(kind, deg, bearing, heading)
        if field <= 0.0:
            return 0.0
        db = 20.0 * math.log10(field)
        return max(0.0, min(WEIGHT_CAP, 1.0 + db / db_floor))
    return weight


# The most the ground's reinforcement may lift a cell: the image in phase
# adds 6 dB over the element alone, and a third of the way up an 18 dB floor
# is what 6 dB is worth on that scale.
WEIGHT_CAP = 1.0 + 6.0 / 18.0


def _mode_depth(mhz, emission, watts):
    """How much deeper this mode hears than SSB, and what that is worth.

    The reach map shows the effect and never said where it came from: one
    watt of FT8 draws the picture a hundred watts of SSB draws, which looks
    like a fault until somebody knows that FT8 decodes twenty-eight
    decibels below where SSB is readable. The figure was on the page
    already, in the mode selector's hover text, which is invisible on a
    touchscreen and unread on any.

    SSB is the reference because it is the mode most people start on. The
    difference is the mode's own: the width it is copied in and the signal
    to noise it needs there, and it does not move with the band or with how
    noisy the night is, because both modes are listening to the same sky.
    """
    from . import groundwave, linkbudget
    need = linkbudget.needed_dbm(mhz, emission)
    deeper = linkbudget.needed_dbm(mhz, "ssb") - need
    # The two numbers the difference is made of, so the line can say what a
    # mode actually asks for rather than only how it compares.
    shape = groundwave.mode_of(emission)
    times = 10.0 ** (deeper / 10.0)
    # The other modes too, so an SSB operator can be told what changing to
    # one would buy without changing to it first. The gap is the same on
    # every band - it is the width a mode is copied in and the signal to
    # noise it needs there, and neither moves with frequency - so it can be
    # stated plainly rather than hedged.
    others = {}
    for other in ("cw", "ft8"):
        if other != emission:
            gap = linkbudget.needed_dbm(mhz, "ssb") - linkbudget.needed_dbm(mhz, other)
            others[other] = {"db": round(gap, 1), "times": round(10.0 ** (gap / 10.0))}
    return {"mode": emission, "needed_dbm": round(need, 1),
            "bandwidth_hz": int(shape["bandwidth_hz"]), "snr_db": round(shape["snr"], 1),
            "vs_ssb_db": round(deeper, 1), "times": round(times, 1),
            "as_ssb_watts": round(float(watts) * times),
            "legal_watts": LEGAL_WATTS, "others": others,
            # FM's extra need on a sky path, for the page to say - see FM_SKY_FADE_DB
            "sky_fade_db": FM_SKY_FADE_DB if emission == "fm" else 0.0,
            "fade_availability": FM_FADE_AVAILABILITY}


def _antenna_block(antenna, mhz):
    """What the map says about the antenna it was drawn for.

    The height in feet as well as in wavelengths, because feet is what the
    operator climbed with - the line on the page printed "at 0 ft" for as
    long as this carried only the wavelengths.

    And whether it is an NVIS antenna, which is not a setting anybody
    chooses. An inverted V at 35 feet is an eighth of a wave up on 80 m and
    has its whole lobe overhead; the same wire is a wavelength up on 10 m
    and works DX. The switch on the page can ask for an NVIS antenna but it
    cannot make one stop being one - only height can, and only by this
    much, so the height that would is named here rather than left for
    somebody to find by trial.
    """
    # antenna_advice owns the ideal NVIS height; taking it from there rather
    # than writing 0.2 again is what stops the two drifting apart.
    from . import antenna_advice, patterns
    kind = antenna["kind"]
    height_wl = float(antenna.get("height_wl") or 0.5)
    ground = antenna.get("ground") or "average"
    lam_ft = 983.571 / max(0.001, float(mhz))
    low_wl = patterns.low_angle_height_wl(kind, mhz=mhz, ground=ground)
    # What shape of antenna it is, because the height means different things:
    # over a horizontal wire the ground's reflection makes the lobe, so the
    # height moves it between the zenith and DX; a vertical and a terminated
    # travelling-wave wire send their power low at any height, and no height
    # makes either an NVIS antenna. The page's words were a horizontal
    # wire's for every antenna, and told the owner of a 10 ft terminated vee
    # that it stood at "a DX height" and should "come down" to 28 ft.
    shape = ("travelling" if patterns.is_travelling(kind)
             else patterns.ANTENNA_Q.get(kind, {}).get("shape") or "horizontal")
    # A terminated wire's pattern is its length's as much as its height's,
    # and the band plan has no box for the length: it takes the Lab's, or
    # the handbook's when the Lab has not said. Which one was drawn is said,
    # because 50 ft and 500 ft of the same wire are different antennas - a
    # steep, nearly all-round one and a low one-way one with a null close in.
    wire = None
    if shape == "travelling":
        length_ft = float(getattr(kind, "length_ft", 0.0) or 0.0)
        wire = {"length_ft": round(length_ft), "length_wl": round(length_ft / lam_ft, 2),
                "from": "given" if antenna.get("length_ft") else "handbook"}
    return {"kind": kind, "shape": shape, "wire": wire, "height_wl": round(height_wl, 3),
            "height_ft": round(height_wl * lam_ft, 1),
            "heading": antenna.get("heading"), "ground": ground,
            # true when the page's box was blank and north was taken for it
            "heading_assumed": bool(antenna.get("heading_assumed")),
            "wavelength_ft": round(lam_ft, 1),
            # the height's effect in numbers, since the colors run out at the top
            "gain": patterns.height_gains(kind, height_wl, mhz=mhz, ground=ground),
            "nvis": patterns.is_nvis(kind, height_wl, mhz=mhz, ground=ground),
            "low_angle_wl": low_wl,
            "low_angle_ft": round(low_wl * lam_ft) if low_wl else None,
            "nvis_ft": round(antenna_advice.NVIS_TARGET * lam_ft)}


def reach_map(mhz, lat, lon, snap, step=REACH_STEP, when=None, watts=100.0, window=None, mode="oneway",
              antenna=None, emission="ssb", describe=True):
    """A band's reach from here, as cells of 0-100 - over the globe, or,
    with `window` = (lat_top, lat_bottom, lon_left, lon_span), over that
    window at the step given, which is how a zoomed view gets real detail
    rather than the coarse grid stretched.

    `mode` "oneway" rates the path with the sky read at its midpoint, the
    stand-in the path tool uses. "round" rates the contact: the reflection
    is the midpoint's either way, but the D layer is passed low down near
    each end, so the sun is read at your end and at theirs and the round
    trip is only as good as the worse leg - which, with one end in
    daylight and the other in the dark, is where the two maps differ.

    `antenna` is {"kind", "height_wl"} - the operator's own, as the Lab
    remembers it - and weights every sky path by the takeoff angle it
    needs, see takeoff_weights(); None is the sky alone, every angle
    equally served, which no antenna does.

    `emission` is the mode - ssb, am, fm, cw, ft8 - and, with the watts,
    decides the ground wave's reach and, since the map learned to add up a
    skywave path, how far the sky's reach can actually be heard. The sky
    does not care what is modulated onto what it reflects; the far end's
    receiver does. This map used to say so in the first half of that
    sentence and stop, so 12 W of SSB on 11 m lit the South Atlantic
    exactly as a kilowatt would - and was reported as looking too
    optimistic, which it was. Every sky cell is gated now by the same
    budget Make Contact runs: solid stays as bright as the sky makes it,
    the edge of copy is dim, and twenty decibels short is dark, and ten is the faint long shot it is.

    `describe` False leaves out the antenna's description for the page,
    most of the time a small window takes: the station clock's alerts read
    a few cells of every band and print no antenna (quakes.far_reach)."""
    from . import groundwave, patterns
    from .geo import great_circle
    when = when or datetime.now(timezone.utc)
    sfi = float(snap.get("sfi") or 100.0)
    k = float(snap.get("k_index") or 2.0)
    hmf2 = float(snap.get("hmf2") or HMF2_DEFAULT)
    cal = snap.get("calibration") or {}
    anchor = float(cal.get("factor") or 1.0)
    m3000 = cal.get("m3000")
    far = one_hop_limit_km(hmf2)
    ground_km = float(groundwave.describe(mhz, watts=watts, mode=emission).get("km") or 0.0)

    def heard(path_km, hops, elev_mid, elev_far=None, far_lat=None):
        """How much of the sky's reach these watts can be heard over: one
        at a solid margin, nought at REACH_SHORT_DB short, straight between.

        `elev_far` is the sun where the signal lands, which is what sets the
        atmospheric noise it has to be heard over - a path into the dark on
        80 m arrives at a far noisier receiver than the same path into the
        afternoon."""
        margin = sky_budget(mhz, path_km, hops, watts, emission, elevation=elev_mid,
                            hmf2=hmf2, noise_sun_deg=elev_far, when=when,
                            lat=far_lat)["margin_db"]
        return max(0.0, min(1.0, (margin + REACH_SHORT_DB) / (SKY_SOLID_DB + REACH_SHORT_DB)))

    def heard_both(path_km, hops, elev_mid, elev_far, far_lat):
        """One way, your signal heard over the noise where it lands. The
        round trip is a contact, so the reply has to be heard too: a
        station like yours at the far end - the same watts and mode; your
        antenna's pattern counts on the way back, receiving as it sends -
        heard over the noise here, which at night on the low bands can be
        far worse than theirs (Scott, 2026-12-07: "round-trip
        communications, not just what should work at the volcano")."""
        out = heard(path_km, hops, elev_mid, elev_far, far_lat)
        if mode == "round":
            out = min(out, heard(path_km, hops, elev_mid, elev_here, lat))
        return out
    # The layer's shape, from the sonde's three numbers: the ceiling for a
    # hop of any length is foF2 times this factor - 1 straight up, the
    # station's own M(3000) at 3000 km - and a near-vertical hop crosses
    # the D layer once, straight, and pays that much less absorption.
    ym = patterns.layer_thickness(hmf2)
    factor = patterns.muf_factor_table(hmf2, ym, m3000=m3000)
    long_secant = patterns.absorption_secant(3000.0, hmf2)

    def hop_muf(fof2_mid, leg_km):
        return max(1.0, fof2_mid * factor(leg_km))

    def absorb_scale(leg_km):
        return patterns.absorption_secant(leg_km, hmf2) / long_secant
    weigh = None
    if antenna and antenna.get("kind"):
        weigh = takeoff_weights(antenna["kind"], float(antenna.get("height_wl") or 0.5), hmf2, mhz=mhz,
                                heading=antenna.get("heading"), ground=antenna.get("ground") or "average")
    if window:
        top, bottom, left, span = window
        rows = max(2, int(round((top - bottom) / step)) + 1)
        cols = max(2, int(round(span / step)) + 1)
        lats = [top - i * step for i in range(rows)]
        lons = [((left + j * step + 180) % 360) - 180 for j in range(cols)]
    else:
        lats = [90 - step / 2 - i * step for i in range(int(180 / step))]      # cell centers, pole to pole
        lons = [-180 + step / 2 + j * step for j in range(int(360 / step))]
    cells, night, longs = [], [], []
    elev_here = solar_elevation(lat, lon, when)
    for glat in lats:
        for glon in lons:
            km, bearing = great_circle(lat, lon, glat, glon)
            mlat, mlon = _midpoint(lat, lon, glat, glon)
            elev = solar_elevation(mlat, mlon, when)
            muf, fof2 = levels(sfi, elev, mlat, m3000, anchor, drive=f2_drive(mlat, mlon, when), when=when)
            elev_far = solar_elevation(glat, glon, when)
            score = 0.0
            via_long = False
            if km <= ground_km:
                score = 100.0
            else:
                skip = skip_km(mhz, fof2, hmf2)
                # the ceiling and the absorption are the hop's own, not
                # the 3000 km hop's: a cell 200 km out is rated against
                # foF2 nearly itself, crossing the D layer once and
                # nearly straight, which is the whole of what NVIS is
                def rate(leg_km, f2=fof2, sun_mid=elev):
                    # the midpoint's sky is a parameter so the long way
                    # round can be rated at its own midpoint
                    ceiling = hop_muf(f2, leg_km)
                    scale = absorb_scale(leg_km)
                    if mode == "round":
                        here_leg = float(band_score(mhz, ceiling, elev_here, k, fof2=f2, hmf2=hmf2, absorb_scale=scale).get("score") or 0.0)
                        there_leg = float(band_score(mhz, ceiling, elev_far, k, fof2=f2, hmf2=hmf2, absorb_scale=scale).get("score") or 0.0)
                        return min(here_leg, there_leg)
                    return float(band_score(mhz, ceiling, sun_mid, k, fof2=f2, hmf2=hmf2, absorb_scale=scale).get("score") or 0.0)
                if skip is not None:
                    if km <= far * (1 + REACH_EDGE):
                        # one hop: open past the skip's near edge, closing at the
                        # furthest a hop lands - both edges soft
                        gate = (_soft(km, skip) if skip > 0 else 1.0) * _soft(km, far, inside_below=False)
                        score = rate(km) * gate * (weigh(km, bearing) if weigh else 1.0) * heard_both(km, 1, elev, elev_far, glat)
                    if km > far * (1 - REACH_EDGE):
                        # several hops: each leg has to clear the skip and land
                        # inside a hop; each hop past the first is paid for
                        n = max(2, int(math.ceil(km / far)))
                        leg = km / n
                        gate = (_soft(leg, skip) if skip > 0 else 1.0) * _soft(leg, far, inside_below=False)
                        multi = (rate(leg) * gate * (REACH_HOP_COST ** (n - 1))
                                 * (weigh(leg, bearing) if weigh else 1.0) * heard_both(km, n, elev, elev_far, glat))
                        score = max(score, multi)
                # The long way round. A path does not stop at the edge of
                # the map or at the antipode: past it the signal carries on
                # round the other side, and a place can be reached the long
                # way - off the back of a beam aimed away from it, or across
                # the dark side when the short path is shut. It leaves on the
                # opposite bearing, travels the rest of the circumference,
                # and is rated at its own midpoint, the antipode of the short
                # path's, with every hop paid for. Only tried inside
                # LONG_PATH_MAX_KM: past that the hops cost more than any sky
                # gives back, and the map stays as cheap as it was.
                long_km = EARTH_CIRCUMFERENCE_KM - km
                if long_km <= LONG_PATH_MAX_KM:
                    llat, llon = -mlat, ((mlon + 360.0) % 360.0) - 180.0
                    elev_l = solar_elevation(llat, llon, when)
                    _, fof2_l = levels(sfi, elev_l, llat, m3000, anchor, drive=f2_drive(llat, llon, when), when=when)
                    skip_l = skip_km(mhz, fof2_l, hmf2)
                    if skip_l is not None:
                        n = max(2, int(math.ceil(long_km / far)))
                        leg = long_km / n
                        gate = (_soft(leg, skip_l) if skip_l > 0 else 1.0) * _soft(leg, far, inside_below=False)
                        back = (bearing + 180.0) % 360.0
                        the_long = (rate(leg, fof2_l, elev_l) * gate * (REACH_HOP_COST ** (n - 1))
                                    * (weigh(leg, back) if weigh else 1.0) * heard_both(long_km, n, elev_l, elev_far, glat))
                        if the_long > score:
                            score = the_long
                            via_long = True
                # ground wave fades out rather than stopping at a line
                if ground_km > 0 and km <= ground_km * (1 + REACH_EDGE):
                    score = max(score, 100.0 * _soft(km, ground_km, inside_below=False))
            cells.append(int(round(max(0.0, min(100.0, score)))))
            longs.append(1 if via_long and cells[-1] > 0 else 0)     # marked only where it is lit
            night.append(solar_elevation(glat, glon, when) < 0)
    sun = celestial.sun_position(when)
    # NVIS is decided by one number: the critical frequency straight up over
    # the station. A band above it gets nothing back from overhead whatever
    # the antenna, and the near zone is a hole out to the skip - which is
    # what a low wire on 40 m at three in the morning finds, and what this
    # says in words so the map is not taken for ignoring the antenna. Near
    # vertical, a little over foF2 still returns (the secant of a small
    # angle), so the door is 1.15 times foF2 for paths under a few hundred
    # kilometers. The band to use instead is the highest one under the door.
    fof2_here = snap.get("fof2")
    nvis = None
    if fof2_here:
        # the door is the ceiling for the near zone - a hop of a few hundred
        # kilometers, which a little over foF2 still makes - from the same
        # factor the cells are rated by, so the words and the map agree
        door = float(fof2_here) * factor(NVIS_REACH_KM / 2.0)
        skip_here = skip_km(mhz, float(fof2_here), hmf2)
        below = [(n, f) for n, f, _ in BANDS if f <= 30.0 and f <= door]
        best = max(below, key=lambda b: b[1]) if below else None
        nvis = {"fof2": round(float(fof2_here), 1), "open": mhz <= door,
                "skip_km": round(skip_here) if skip_here else 0,
                "band": best[0] if best else None,
                "words": (f"{fof2_here:.1f} MHz is the critical frequency over you now, so "
                          + (f"this band comes back from overhead - the near zone's ceiling is {door:.1f} MHz - and a low wire covers it with no skip"
                             if mhz <= door else
                             f"this band is above it and nothing comes back from overhead, whatever the antenna - the near zone is a hole out to the skip, about {round(skip_here or 0):,} km"
                             + (f"; for NVIS now, {best[0]}" if best and best[1] < mhz else "; no HF band is under it now"))),
                "door_mhz": round(door, 1), "ym_km": round(ym), "m3000_of_layer": round(factor(3000.0), 2)}
    return {"mhz": mhz, "step": step, "lat0": lats[0], "lon0": lons[0], "rows": len(lats), "cols": len(lons),
            "window": bool(window), "mode": mode, "nvis": nvis,
            "antenna": (_antenna_block(antenna, mhz) if weigh and describe else None),
            "emission_depth": _mode_depth(mhz, emission, watts),
            "cells": cells, "night": night, "one_hop_km": round(far), "ground_km": round(ground_km),
            # 1 where the long way round is the better path, for the page to say so
            "long": longs, "long_cells": sum(longs),
            "watts": round(float(watts), 1), "emission": emission,
            "sun": {"dec": round(sun["dec"], 3), "gha": round(sun["gha"], 3)},
            "muf_here": snap.get("muf"), "fof2_here": snap.get("fof2"), "muf_source": snap.get("muf_source"),
            "at": when.isoformat()}


def band_score(mhz, muf, elevation, k_index=2.0, fof2=None,
               hmf2=HMF2_DEFAULT,
               geomag_lat=None, aurora_lat=None, absorb_scale=1.0):
    """0-100 for one band at one moment, with the reason in words.

    `absorb_scale` is how the path crosses the D layer against the full
    hop this score was written for: a near-vertical ray crosses it once,
    straight, and pays a quarter of what a long hop pays - which is why
    40 m at noon is a county band and not a dead one.

    `elevation` is the sun's angle at the operator's QTH: negative is night,
    which is when the D layer is gone and the MUF is at its lowest.

    The score is against MUF(3000) - a full hop, a long path - because that is
    what a MUF is, and it is the right ceiling for the DX this rating is
    usually read for. It is the wrong one for anybody working across the
    county, and a number with no distance attached invites exactly that
    mistake: on a night with foF2 at 4, 30m rates Good and cannot reach
    anything closer than a thousand miles. So when foF2 is known the nearest
    reachable station comes back with the score, and the words say so.
    """
    # The sun as the D layer sees it, not as the ground does. See the note
    # above: the layer is 80 km up and keeps its daylight about nine degrees
    # longer than you keep yours. Worked out here rather than further down
    # because the shape below needs it too.
    lit = max(-90.0, min(90.0, elevation + D_LAYER_DIP))
    sun = max(0.0, math.sin(math.radians(lit)))

    muf = max(1.0, float(muf or 1.0))
    ratio = mhz / muf
    if ratio <= MUF_OVER_LIMIT:
        # Best just under the MUF, tailing off as the band drops away from it
        # - and, past the peak, falling through the MUF rather than off it.
        #
        # MUF(3000) is a median: at the MUF itself a full hop works about
        # half the time, and the shorter paths, sporadic E and a good day at
        # the far end live just over the line. The score used to say 86 at
        # 0.99 of the MUF and 34 at 1.01 - a fifty-point cliff at a number
        # that is itself uncertain by ten percent - so on a night with the
        # measured MUF sitting at 14 MHz, 20 m read Excellent, Poor,
        # Excellent, Poor from one hour to the next as the model's MUF
        # breathed around it. Now it is one curve: 100 at the peak, a soft
        # knee falling to half that at the MUF, nothing a third above it.
        if ratio <= MUF_PEAK:
            near = max(0.0, 1.0 - (MUF_PEAK - ratio) / MUF_PEAK)
            # What the tail under the peak actually charges for is absorption
            # on the way through, and absorption is the D layer's business -
            # which is why it is also charged for below, in `absorb`. In
            # daylight that is one thing said twice and roughly right. After
            # dark it is a bill for a layer that has gone home: `absorb`
            # correctly falls to nothing while this tail does not, and 80 m
            # sits at "Good" through the hours it is at its best. So the
            # shape relaxes as the D layer goes.
            #
            # By exactly as much as that band was being absorbed, and no
            # more. The frequency term is `absorb`'s own, so the relief is
            # the complement of the bill: 80 m gets nearly all of it back,
            # 40 m a third, and 10 m essentially nothing - which is right,
            # because 10 m sitting well under a 100 MHz MUF is not being held
            # down by the D layer and does not improve at nightfall. It
            # relaxes rather than vanishing because being far under the MUF
            # still is not the sweet spot: below the LUF nothing works at any
            # hour, and the low bands stay noisy after dark whatever the
            # ionosphere is doing.
            d_layers_share = min(1.0, (3.5 / max(mhz, 1.0)) ** 1.6)
            near += ((1.0 - near) * NIGHT_RELIEF * d_layers_share
                     * (1.0 - sun ** 0.6))
            score = 45.0 + 55.0 * near
        elif ratio <= 1.0:
            # A soft knee, not a spike: flat leaving the peak - 30 m at 0.85
            # of the MUF is as good as 30 m gets - and steepening into the
            # MUF, where a full hop becomes a coin toss. The first cut of
            # this was a straight line from the peak and turned the broad
            # plateau every band used to show into a point, taking 30 m
            # before dawn from the nineties to the seventies for no reason
            # the ionosphere knew about.
            frac = (ratio - MUF_PEAK) / (1.0 - MUF_PEAK)
            score = 100.0 - (100.0 - MUF_AT_LINE) * frac * frac
            d_layers_share = 0.0
        else:
            score = MUF_AT_LINE * (1.0 - (ratio - 1.0) / (MUF_OVER_LIMIT - 1.0))
            d_layers_share = 0.0
        if ratio > 1.0:
            why = (f"{mhz:g} MHz is above the {muf:g} MHz MUF - a full hop "
                   "mostly goes through the F layer; shorter paths, sporadic "
                   "E and a good day at the far end are what is left")
        elif ratio > 0.95:
            why = (f"{mhz:g} MHz is at the {muf:g} MHz MUF - a coin toss for a "
                   "full hop, and the shorter paths still work")
        else:
            why = (f"{mhz:g} MHz is {ratio:.2f} of the {muf:g} MHz MUF"
                   + (" - about where the band works best" if 0.6 <= ratio <= 0.95
                      else ""))
        if sun < 0.2 and ratio < 0.6 and d_layers_share > 0.25:
            why += ("; well under it, which costs nothing after dark - the "
                    "absorption that penalises a low band is the D layer's, "
                    "and it is not there")
    else:
        # A third above the MUF and more: it does not fade, it stops.
        score = 0.0
        why = (f"{mhz:g} MHz is well above the {muf:g} MHz MUF - signals go "
               "through the F layer instead of coming back")

    # Absorption is heaviest on the lowest bands and gone by about 10 MHz. The
    # exponent is the textbook inverse-square softened for the fact that this
    # is a rating and not a link budget.
    absorb = D_ABSORPTION * (sun ** 0.6) * (3.5 / max(mhz, 1.0)) ** 1.6
    absorb = min(absorb, D_ABSORPTION_CAP) * max(0.0, float(absorb_scale))
    if absorb > 6:
        if elevation < 0:
            why += ("; the sun has set here but not on the D layer 80 km up, "
                    "which is still absorbing")
        else:
            why += ("; daylight D-layer absorption is what limits it"
                    if mhz <= 10.1 else "; a little daytime absorption")

    # Scaled by where the operator is with respect to the oval, not asserted to
    # be worse near the poles and then applied flat. See the note above.
    polar = auroral_factor(geomag_lat, aurora_lat)
    storm = min(40.0, max(0.0, float(k_index or 0) - 2.0) * 7.0 * polar)
    if storm > 6:
        why += f"; K {k_index:g} means absorption and flutter"
        if geomag_lat is None:
            why += ", worst near the poles"
        elif polar >= 1.6:
            why += (f", and at {abs(geomag_lat):.0f} degrees geomagnetic you are "
                    "under the auroral oval, where it bites hardest")
        elif polar <= 0.7:
            why += ", though this far from the oval a disturbed field costs little"

    score = max(0.0, min(100.0, score - absorb - storm))
    out = {"score": round(score), "label": _pick(QUALITY, score),
           "modes": _pick(MODES, score), "why": why,
           "muf": round(muf, 1), "ratio": round(ratio, 2)}

    # Who the rating is for. A band can be excellent and useless at once.
    #
    # And when it is useless the operator's next thought is the antenna, which
    # is the wrong lever and an expensive one. The antenna decides what you
    # launch; the ionosphere decides what comes back. If it will not return
    # anything steeper than 31 degrees then launching steeper only throws power
    # into space, and launching shallower - which is what a vertical does -
    # pushes the first landfall further out, not nearer. The lever that works
    # is frequency: get under the critical frequency and the signal comes back
    # from straight overhead. So the band that would do it gets named.
    nearest = skip_km(mhz, fof2, hmf2) if fof2 else 0.0
    if fof2:
        out["skip_km"] = None if nearest is None else round(nearest)
        out["reaches_local"] = nearest == 0.0
        if nearest is None:
            out["why"] += ("; nothing returns at any angle, so this is shut "
                           "over every path, not merely long ones")
        elif nearest > 0:
            out["why"] += ("; and nothing closer than %d miles - below the "
                           "critical frequency a signal comes back from "
                           "overhead, above it the near stations are the ones "
                           "that go" % round(nearest / 1.609))
        under = [name for name, freq, _ in BANDS if freq <= fof2 and name not in PERSONAL]
        out["fills_the_gap"] = under[-1] if under and nearest else None
    return out


# --- anchoring the model to what is being measured ---------------------------
#
# A sonde a long way off is not measuring your sky. But it is measuring how
# wrong the model is, and that travels a great deal further than the ionosphere
# does - provided the reading is turned into an error before it is carried
# anywhere.
#
# So each station is compared against what the model would have said at *that
# station's* own sun angle and latitude. What is left over is dimensionless:
# how far out the model is, right now. That is the thing carried to the QTH and
# applied to the model there.
#
# This is what used to be wrong. The old anchor divided a reading taken in
# Idaho by the model evaluated in Minnesota, so "the model is 40% low" and
# "Idaho's sun is eleven degrees higher than mine" came out as one number and
# were applied as though they were the first. That conflation is the reason the
# radius had to be 2000 km - further out, the sun-angle error swamped the
# calibration it was buried in - and with around twenty stations reporting
# worldwide, most operators fell outside it and were given no correction at all.
#
# Corrected for sun angle, distance costs much less. So stations vote out to
# CALIBRATION_KM with a weight that falls away smoothly, rather than being
# accepted or refused at a line, and the vote is a weighted median so that one
# station whose autoscaler lost the trace cannot drag the answer.

CALIBRATION_KM = 5000.0        # past this it is honestly a different ionosphere
CALIBRATION_HALF_KM = 1500.0   # the distance at which a station's vote halves

# How far a measurement is allowed to drag the model. A sonde measuring twice
# what the model expects is telling the truth about the sky; a factor beyond
# this is a broken station or a different planet, and the curve it would
# produce is worse than the plain model.
ANCHOR_RANGE = (0.5, 2.0)
# A reading's vote fades with its age: full at the moment it was taken, half
# at ninety minutes, a fifth at three hours, when it ages out altogether.
AGE_HALF_MINUTES = 90.0


def _weighted_median(pairs):
    """The value with half the weight lying either side of it."""
    if not pairs:
        return None
    pairs = sorted(pairs)
    half = sum(weight for _, weight in pairs) / 2.0
    seen = 0.0
    for value, weight in pairs:
        seen += weight
        if seen >= half:
            return value
    return pairs[-1][0]


def calibration(sfi, lat, lon, when=None, sondes=None):
    """How far out the model is right now, measured where it can be measured.

    Returns None when there is nothing in reach to measure against - which is
    the honest answer. The model then stands on its own, and says so.
    """
    if lat is None:
        return None
    if sondes is None:
        try:
            sondes = ionosonde.stations()
        except Exception:                        # network, cache, malformed
            sondes = None
    if not sondes:
        return None
    when = when or datetime.now(timezone.utc)
    votes, factors, suns, nearest, closest, voters = [], [], [], None, None, []
    for station in sondes:
        km = geo.distance_km(lat, lon, station["lat"], station["lon"])
        if km > CALIBRATION_KM:
            continue
        sun = solar_elevation(station["lat"], station["lon"], when)
        # The same lag the model uses everywhere else. If the measurement were
        # compared against an unlagged model, the factor would quietly absorb
        # the lag as though it were the station's own error - correcting the
        # model here and then correcting it again by the same amount there.
        modelled = _fof2(sfi, sun, station["lat"],
                         f2_drive(station["lat"], station["lon"], when), when)
        if modelled <= 0:
            continue
        age = float(station.get("age_minutes") or 0.0)
        weight = (1.0 / (1.0 + (km / CALIBRATION_HALF_KM) ** 2)
                  * 1.0 / (1.0 + (age / AGE_HALF_MINUTES) ** 2))
        votes.append((station["fof2"] / modelled, weight))
        voters.append({"name": station["name"], "km": round(km), "age_minutes": round(age),
                       "fof2": station["fof2"], "vote": round(station["fof2"] / modelled, 3),
                       "weight": round(weight, 3), "held": bool(station.get("held"))})
        suns.append((sun, weight))
        if station.get("m3000"):
            factors.append((station["m3000"], weight))
        if nearest is None or km < nearest:
            nearest, closest = km, station
    if not votes:
        return None
    low, high = ANCHOR_RANGE
    raw = _weighted_median(votes)
    factor = max(low, min(high, raw))
    # How fragile the answer is: the most it would move if any one voter
    # dropped out. Said on the page and kept in the ledger, because two
    # units side by side once disagreed by a third and nothing on either
    # screen said why.
    fragility = 0.0
    if len(votes) > 1:
        for i in range(len(votes)):
            others = votes[:i] + votes[i + 1:]
            without = max(low, min(high, _weighted_median(others)))
            fragility = max(fragility, abs(without - factor) / factor)
    return {
        "factor": round(factor, 3),
        "voters": sorted(voters, key=lambda v: v["km"]),
        "held": sum(1 for v in voters if v["held"]),
        "fragility_pct": round(100.0 * fragility, 1),
        # The sun angle this was measured under. An anchor is evidence about
        # the ionosphere that was overhead the sondes at the time, and the sun
        # is most of what decides that - so carrying it to an hour with a
        # different sun means carrying it past what it can support.
        "sun_deg": round(sum(e * w for e, w in suns) / sum(w for _, w in suns), 1)
                   if suns else None,
        "m3000": round(_weighted_median(factors) or M3000_DEFAULT, 2),
        "stations": len(votes),
        "nearest_km": round(nearest),
        "nearest": closest["name"],
        "age_minutes": closest["age_minutes"],
        "measured_fof2": closest["fof2"],
        # The height as well as the frequency. foF2 says whether a band comes
        # back at all; hmF2 says how far one hop carries it, and everything
        # downstream was defaulting that to a textbook 300 km while the
        # network sat on the disk reporting 245. Taken from the same station
        # and the same fetch as the frequency, so the two cannot disagree.
        "measured_hmf2": closest.get("hmf2"),
        "source": ("bounded" if abs(raw - factor) > 1e-9
                   else "measured" if nearest <= CALIBRATION_HALF_KM
                   else "regional"),
    }


# How far the anchor may be carried from the sky it was measured under.
#
# A calibration is a measurement of how wrong the model is *now*, and "now"
# includes the sun. Applying tonight's factor to tomorrow's noon assumes the
# model's error is the same fraction in daylight as in darkness, and it is not:
# checked against every sonde reporting at one moment, the ratio of measured to
# modelled foF2 ran about 0.77 at the stations in darkness and about 1.20 at
# the stations in daylight. It does not merely change size, it changes sign.
#
# So an anchor taken at night, carried through the following day, is wrong
# twice over - and it was closing 20 m for twenty-four hours straight on a flux
# of 110, against a wall chart that called the same band Good day and night.
#
# The plateau is the span over which the sky has not really changed and the
# measurement still stands; beyond it the anchor fades out and the model is
# left to speak for itself, which is the honest position when there is no
# measurement for that sun angle. Both are chosen rather than fitted - there is
# not enough of a sonde record here to fit them - and they are deliberately
# wide, because letting go of evidence too early is the smaller error.
ANCHOR_PLATEAU_DEG = 12.0
ANCHOR_FADE_DEG = 40.0

# The same sun angle comes round twice a day, and the sky under it is not the
# same sky. An anchor measured at eleven at night, with the F layer still
# carrying the afternoon, was being applied in full at six the next morning
# because the sun was back at the same angle - after seven hours of
# recombination had taken the layer to its lowest of the day. So the hold is
# also a matter of time.
#
# How much time was measured once the record of the last three days had
# taken over as the anchor let go - before that, the model alone was what a
# released anchor fell back to, and holding the reading long was the smaller
# error. With the record there it is not. Graded over the year to September
# 2026, a season at a time, the forecast as the page runs it: holding the
# reading full for three hours and fading it by nine erred 1.80 MHz over
# every lead, and at 2 to 6 hours ran well past the record alone - 2.09 to
# 2.14 at 2-3 h, and up to +0.64 high at 4-6 h in summer. Fading from the
# reading's own hour to nothing by three erred 1.74, and was as good or better
# in every season at every lead, the reading's hour unchanged: 1 h, 1.35 to
# 1.45 against 1.45 to 1.69; 4-6 h in summer 2.03 -> 1.66. Fades of two to
# five hours all came within 0.005 of it; one hour, the reading used for its
# own hour only, lost the first hour's advantage.
ANCHOR_HOLD_HOURS = 0.0
ANCHOR_FADE_HOURS = 3.0


def anchor_at(anchor, measured_sun, sun, hours_since=None):
    """The anchor's weight at one sun angle, given where it was measured.

    Full strength where the sun is where it was when the sondes were read, so
    the current hour is unchanged; fading to 1.0 - the model alone - as the sky
    moves away from that, or as the hours put the reading behind. Whichever
    has let go further decides.
    """
    if anchor is None:
        return 1.0
    if measured_sun is None:
        return float(anchor)
    gap = abs(float(sun) - float(measured_sun))
    if gap <= ANCHOR_PLATEAU_DEG:
        held = 1.0
    elif gap >= ANCHOR_FADE_DEG:
        held = 0.0
    else:
        held = 1.0 - (gap - ANCHOR_PLATEAU_DEG) / (ANCHOR_FADE_DEG - ANCHOR_PLATEAU_DEG)
    if hours_since is not None:
        age = abs(float(hours_since))
        if age <= ANCHOR_HOLD_HOURS:
            by_time = 1.0
        elif age >= ANCHOR_FADE_HOURS:
            by_time = 0.0
        else:
            by_time = 1.0 - (age - ANCHOR_HOLD_HOURS) / (ANCHOR_FADE_HOURS - ANCHOR_HOLD_HOURS)
        held = min(held, by_time)
    return 1.0 + (float(anchor) - 1.0) * held


def muf_anchor(sfi, lat, lon, measured, when=None, m3000=None):
    """How far the model has to be scaled to meet one measured MUF, bounded.

    The single-station form of `calibration`, for when a MUF has been handed in
    directly rather than looked up. The factor is worked out once and used for
    every hour, so the level comes from the ionosonde and the shape from the
    sun - and so the meter saying how good the band is now and the strip saying
    how the day looks cannot contradict each other.
    """
    if not measured or lat is None:
        return 1.0
    when = when or datetime.now(timezone.utc)
    # Against the same model the hours will be scored with, lag and all. A
    # factor worked out against an unlagged model and applied to a lagged one
    # would miss the measurement it exists to meet, by exactly the amount the
    # lag moves the layer - which is worst in the morning and the evening,
    # where the anchor is least likely to be checked.
    modelled, _ = levels(sfi, solar_elevation(lat, lon, when), lat, m3000,
                         drive=f2_drive(lat, lon, when), when=when)
    if not modelled:
        return 1.0
    low, high = ANCHOR_RANGE
    return max(low, min(high, float(measured) / modelled))


# --- what the wall chart says, and what we say ------------------------------
#
# Two answers to nearly the same question, and they are not the same question.
# N0NBH rates a *group* of bands twice a day from the flux and the field; this
# rates *one* band for *this* hour against a critical frequency measured near
# the operator. They should sometimes differ, and when they do the difference
# is information rather than a fault - on an evening when 30 m is under the MUF
# and 20 m is over it, the group they share can only be right about one of them.
#
# So neither is corrected toward the other and neither is hidden. Ours is shown
# because it is the one that knows where the operator is standing; theirs is
# shown beside it because an independent second opinion from a source every
# operator already reads is worth more than a quiet agreement would be. What is
# added here is the sentence that says which is which, and how far apart they
# are, so a reader is never left to notice a contradiction on their own.
#
# The one honest asymmetry: when a sonde is in reach, ours is anchored to a
# real reading and theirs is not; when there is no sonde, ours is a model and
# theirs is the better-founded of the two. The note says so either way.

WALL_WORDS = {"Good": 2, "Fair": 1, "Poor": 0}


def _as_wall_word(score):
    """Our five words in their three, so the comparison is like for like."""
    if score >= 60:
        return "Good"
    if score >= 35:
        return "Fair"
    return "Poor"


def reconcile(score, rating, muf_source=None, is_group=True):
    """Line our rating up against the wall chart's and say where they part.

    Returns None when there is nothing to compare against, which is the honest
    answer and not an error - the feed does not rate every band.
    """
    rating = (rating or "").strip().title()
    if rating not in WALL_WORDS or score is None:
        return None
    ours = _as_wall_word(score)
    gap = abs(WALL_WORDS[ours] - WALL_WORDS[rating])
    out = {"theirs": rating, "ours": ours, "score": round(score),
           "agree": gap == 0, "gap": gap}
    if gap == 0:
        out["note"] = ""
        return out

    # Why they can differ at all, said once and plainly. Two honest reasons
    # and no confession: geography (their national flux against the sonde
    # nearest this station) and timing (their word is a fair average for the
    # band's day; ours is this hour, which sees the bumps in the day that an
    # average smooths flat). Good against Poor is more than either of those
    # and is said to be - one of the two methods is reading the sky wrong
    # just now, and the page does not get to assume it is the other one.
    #
    # The history behind that last rule belongs here and not on the page: a
    # sonde anchor measured at night was once carried through the following
    # noon, holding 20 m shut all day at a flux of 110 while the wall chart
    # said Good - and the note of the day would have claimed ours was "the
    # better informed" because it had a measurement. Having a measurement did
    # not make the forecast right; misapplying it made it wrong. So a flat
    # contradiction claims nothing for either side, ever.
    why = ("The wall chart rates a group of bands twice a day from the flux "
           "and the field - a fair average for the band's day. This rates "
           "one band for this hour, from the critical frequency measured "
           "nearest you and the sun's angle where you stand, so it sees the "
           "bumps in a band's day that an average smooths out. Two bands in "
           "one group can also sit on opposite sides of the MUF, and then "
           "one word cannot be right about both."
           if is_group else
           "The wall chart is twice a day from the flux and the field - a "
           "day's average. This is this hour, at your latitude.")
    if gap >= 2:
        trust = ("A gap this wide is more than timing and geography: one of "
                 "the two is reading the sky wrong just now, and this page "
                 "does not get to assume it is the other one. Turn the radio "
                 "on. Trust your ears over any computer's picture of a best "
                 "guess.")
    elif muf_source == "measured":
        trust = ("Ours is anchored to a sonde reading taken near you within "
                 "the hour, so it knows something about your sky that a "
                 "national figure cannot - but it is a model wearing a "
                 "measurement, and the wall chart is a real second opinion.")
    elif muf_source in ("regional", "bounded"):
        trust = ("Ours is corrected by sondes, but distant ones, so it is a "
                 "regional figure rather than a local measurement.")
    else:
        trust = ("No sonde was in reach, so ours is the model alone and the "
                 "wall chart is the better founded of the two here. Doubt us "
                 "first.")
    out["note"] = ("%s says %s, we make it %s.%s %s"
                   % ("The wall chart", rating, ours,
                      " That is a flat contradiction, not a shade of one."
                      if gap >= 2 else "", why + " " + trust))
    return out


# How much of the forecast the record carries once the anchor has let go;
# the model carries the rest. Graded against the sondes over a year, season
# by season (autumn 2025 to summer 2026), a day ahead: the record alone
# erred 1.88, 1.77, 2.03 and 1.70 MHz; four-fifths record and a fifth model,
# 1.75, 1.70, 1.97 and 1.66. Fitted in each season on its own the share
# came out 0.80 to 0.85, and each season's fit did as well in the others.
RECORD_SHARE = 0.80

# A geomagnetic storm pulls the F2 layer down, and nothing else in the MUF
# knows it: the model's figure never sees the K index, and the record is of
# the quiet days before. Graded over the same year, every figure ran 1 to 2.6
# MHz high in hours of Kp 5 and up, and what the sondes read against what was
# forecast fell with the K at issue - about 0.96 of it at K 4 and 0.76 to
# 0.84 at K 7 and up, deepest 6 to 17 hours on as the storm's negative phase
# settles in. So past K 4 the forecast comes down by STORM_PER_K for each K,
# at full strength 6 to 17 hours on and half of it nearer and further. Fitted
# on odd months it helped the even ones and the other way round, and it
# helped storm hours in every season: autumn 2.28 -> 2.20 MHz, winter 2.19 ->
# 2.17, spring 3.28 -> 3.05, summer 2.59 -> 2.30. It is the K at issue, held
# - the K is not forecast here any more than the flux is.
STORM_K = 4.0
STORM_PER_K = 0.05
STORM_DEEPEST = (6, 17)


def storm_factor(k_index, hours_on):
    """What a storm at `k_index` now does to the MUF `hours_on` from now."""
    try:
        k = float(k_index or 0.0)
    except (TypeError, ValueError):
        return 1.0
    if hours_on < 1 or k <= STORM_K:
        return 1.0
    weight = 1.0 if STORM_DEEPEST[0] <= hours_on <= STORM_DEEPEST[1] else 0.5
    return max(0.5, 1.0 - STORM_PER_K * (k - STORM_K) * weight)


def outlook(mhz, lat, lon, sfi, k_index=2.0, hours=24, start=None,
            muf_now=None, anchor=None, m3000=None, aurora_lat=None,
            anchor_sun=None, hmf2=HMF2_DEFAULT, bias=None, calibration=None,
            persist=None):
    """The next 24 hours on one band, hour by hour.

    The sun's position is the one thing about tomorrow that is known exactly,
    and on HF it is most of the answer: it sets the MUF, and it switches the D
    layer on and off. So the flux and the field are held where they are now -
    they move slowly, and pretending to forecast them would be inventing
    numbers - and the sun is allowed to do what it is going to do anyway.

    When a measured MUF is passed in, the modelled curve is scaled to meet it
    at this hour, so the shape is the model's and the level is the ionosphere's.

    `calibration` is the unit's month-by-sky factor table, fitted from a year
    of blind forecasts against the sondes nearest it (forecastlog.calibration);
    `bias` is the smaller additive residual the live ledger learns on top.
    Both are applied only where the anchor has let go, because near a reading
    the reading is the level; and both move the critical frequency with the
    MUF, so the skip distance moves with them.

    `persist` is the record's own forecast for each hour - the measured MUF
    at that hour of day over the last few days (forecastlog.persistence) -
    and where it exists it takes over from the model as the anchor lets go,
    because over a year it beat the model at every lead past six hours. It
    takes over as RECORD_SHARE of the figure, not all of it: graded season by
    season, a fifth of the model kept beside the record beat the record alone
    in every season, the share fitted in any one holding in the other three.
    The model keeps the hours the record cannot speak for, and the shape
    between.
    """
    start = (start or datetime.now(timezone.utc)).replace(minute=0, second=0,
                                                          microsecond=0)
    if anchor is None:
        anchor = muf_anchor(sfi, lat, lon, muf_now, start, m3000)
    # An anchor whose sky was not recorded was still measured under a sky, and
    # it is this one: the calibration is the current hour's. Assuming that is
    # strictly better than the alternative, which is treating it as valid
    # under every sky there is - and that is how a noon ionosonde reading ends
    # up describing midnight, holding the MUF up all night and telling
    # somebody 80 m is mediocre at the hour it is at its best.
    if anchor_sun is None:
        anchor_sun = solar_elevation(lat, lon, start)
    # One geomagnetic latitude for the whole run: the operator does not move
    # over the next day, and the oval's own boundary is a fetched number that
    # this deliberately does not try to forecast either.
    geomag = geomagnetic_latitude(lat, lon)
    out = []
    for step in range(hours + 1):
        when = start + timedelta(hours=step)
        elevation = solar_elevation(lat, lon, when)
        # The anchor is worth what it was measured under, and no more. Held at
        # full strength while the sun is near where the sondes saw it, then
        # released - see `anchor_at`.
        weight = anchor_at(anchor, anchor_sun, elevation, hours_since=step)
        muf, fof2 = levels(sfi, elevation, lat, m3000, weight,
                           drive=f2_drive(lat, lon, when), when=when)
        # The model's own figure, after the reading's anchor and before the
        # unit's corrections - calibration, learned bias, the record's blend
        # - so the forecast log can show what those corrections did.
        model_muf = muf
        state = sun_regime(elevation, lat, when)
        if (bias or calibration) and muf:
            # How much of the anchor is still holding at this hour: all of it
            # at the reading, none once it has faded. The unit's calibration
            # and its learned bias fill in as the reading lets go.
            held = 0.0
            if anchor not in (None, 1.0):
                held = max(0.0, min(1.0, (weight - 1.0) / (anchor - 1.0)))
            factor = 1.0
            if calibration:
                from .forecastlog import factor_for
                factor = 1.0 + (factor_for(calibration, when, state) - 1.0) * (1.0 - held)
            add = float((bias or {}).get(state, 0.0) or 0.0) * (1.0 - held)
            adjusted = max(1.0, muf * factor + add)
            if abs(adjusted - muf) > 1e-9:
                if fof2:
                    fof2 = round(fof2 * adjusted / muf, 2)
                muf = round(adjusted, 1)
        if persist and step < len(persist) and persist[step] and muf:
            # The record for this hour of day, weighted in as the reading lets
            # go: at the reading, the reading; a day out, the record.
            held = 0.0
            if anchor not in (None, 1.0):
                held = max(0.0, min(1.0, (weight - 1.0) / (anchor - 1.0)))
            record = RECORD_SHARE * float(persist[step]["muf"]) + (1.0 - RECORD_SHARE) * muf
            blended = held * muf + (1.0 - held) * record
            if abs(blended - muf) > 1e-9:
                if fof2:
                    fof2 = round(fof2 * blended / muf, 2)
                muf = round(blended, 1)
        # The storm, last: it pulls down whatever the figure is, model or
        # record, and the critical frequency with it (see storm_factor).
        storm = storm_factor(k_index, step)
        if storm < 1.0 and muf:
            if fof2:
                fof2 = round(fof2 * storm, 2)
            muf = round(max(1.0, muf * storm), 1)
        got = band_score(mhz, muf, elevation, k_index, fof2, hmf2,
                         geomag_lat=geomag, aurora_lat=aurora_lat)
        got.update({"at": when.isoformat(), "hour": when.hour,
                    "elevation": round(elevation, 1), "fof2": fof2,
                    "regime": state, "day": state == "lit",
                    "muf_model": round(model_muf, 1) if model_muf else model_muf})
        out.append(got)
    return out


# How near the best hour still counts as being at the best. A score is an
# estimate whose own error is far larger than this, so hours within a few
# points of one another are not distinguishable - and a band's peak is nearly
# always a plateau rather than an instant. Naming one hour out of a flat run
# of them sends somebody to the radio at an hour that was never special, and
# implies the rest are worse when they are the same.
PEAK_TOLERANCE = 3


def _apart(a, b):
    """Hours from one hourly sample to another, and never less than one.

    A window one sample wide is an hour of usable band, not nothing: the
    sample stands for the hour it opens.
    """
    gap = datetime.fromisoformat(b["at"]) - datetime.fromisoformat(a["at"])
    return max(1, round(gap.total_seconds() / 3600.0))


def windows(hours, floor=38):
    """When a band is worth using, said as times rather than as a graph.

    The graph shows the shape; this is the sentence somebody reads off it -
    the runs of hours at or above a usable score, in the order they happen,
    each with the plateau at its peak and how wide that plateau is.
    """
    runs, live, good = [], None, None
    for row in hours:
        if row["score"] >= floor:
            live = live or row
            good = row
        elif live:
            # The last hour that was usable, not the first that was not. A
            # window that ends at the hour the band shut is an hour longer
            # than the band was open.
            runs.append((live, good))
            live = None
    if live:
        runs.append((live, good))
    out = []
    for a, b in runs:
        inside = [h for h in hours if a["at"] <= h["at"] <= b["at"]]
        top = max(h["score"] for h in inside)
        at = next(n for n, h in enumerate(inside) if h["score"] == top)
        # Outward from the peak while the hours are as good as it is, and
        # contiguous - an equally good hour on the far side of a dip is a
        # second opportunity, not part of this one.
        low = high = at
        while low and inside[low - 1]["score"] >= top - PEAK_TOLERANCE:
            low -= 1
        while high + 1 < len(inside) \
                and inside[high + 1]["score"] >= top - PEAK_TOLERANCE:
            high += 1
        out.append({"from": a["at"], "to": b["at"], "hours": _apart(a, b),
                    "best": top, "best_at": inside[at]["at"],
                    # The aperture: when the band is at its best, and for how
                    # long, which is the part a single hour could never say.
                    "best_from": inside[low]["at"],
                    "best_to": inside[high]["at"],
                    "best_hours": _apart(inside[low], inside[high])})
    return out


INDICATORS = [
    ("sfi", "Solar Flux Index",
     "10.7 cm radio emission from the sun, a proxy for ionizing UV. Higher flux "
     "means a denser F layer, a higher critical frequency, and higher usable "
     "frequencies.", "Below 70 is quiet; above 150 opens the high bands."),
    ("k_index", "Planetary K Index",
     "A 0-9 log scale of geomagnetic disturbance over three hours. Disturbance "
     "means absorption and auroral flutter, especially on polar paths.",
     "0-2 quiet, 3-4 unsettled, 5+ storm."),
    ("a_index", "A Index",
     "A linear daily average of geomagnetic activity derived from the K values.",
     "Under 10 is quiet; over 30 means a disturbed day."),
    ("sunspots", "Sunspot Number",
     "Count of visible spots. It tracks the 11-year cycle that drives long-term "
     "HF conditions.", "Tracks the solar cycle rather than today's opening."),
    ("muf", "MUF",
     "Maximum usable frequency for a long single-hop path. Above it, signals "
     "penetrate the F layer instead of refracting back to earth. Modelled from "
     "flux, sun angle and latitude, then scaled to meet the ionosondes in "
     "range - so the level is measured even though the shape is modelled.",
     "Work below the MUF; the best band is usually just under it."),
    ("fof2", "foF2",
     "Critical frequency of the F2 layer - the highest frequency reflected "
     "straight up. MUF is foF2 times M(3000)F2, the secant of the incidence "
     "angle for a 3000 km hop, which each sonde measures for itself and which "
     "runs about 2.5 to 3.7.",
     "The vertical-incidence limit that sets the MUF."),
]
