"""The forecast's own record: what it said, what the sky then did, and
whether its shape moved without the sky moving.

Every outlook ELMER draws is thrown away the moment the page is closed.
That left nobody to notice two things this week: that the model's shape
had changed under the operator (the code moved, the ionosphere did not),
and that the model's night-time level runs under what the sondes measure
at the same hour. An operator noticed both; the program could not have.

So the unit keeps a ledger. Each hour's outlook is written down with the
inputs it was drawn from and the build that drew it; each measured MUF is
written down as it arrives. From those two the unit can answer, on its own
and with numbers rather than impressions:

**Skill.** Yesterday at this hour the forecast said 12.4 MHz; the sondes
read 14.2. Kept by lead time and by sky - lit, gray, dark - so "the model
runs 1.8 MHz low at night" is a measured sentence with an n behind it.

**Adjustment.** Where the record shows a steady bias by sky, the unit
corrects its own model by that amount - only where no fresh reading holds
(the anchor already handles the hours near a reading), only once enough
readings agree, never by more than a cap, and always saying so on the
page and in the ledger. The Pi teaches itself the level; the shape stays
the model's. A correction learned from measurement is the kind of number
this program is allowed to use; the size of it, unit by unit, is exactly
what a field report should carry home.

**Drift.** When a new outlook differs from the last one by more than the
inputs moved, the model changed and the sky did not. With a new build that
is explained and logged as such; without one it is a WARNING, because the
only remaining explanation is that something is wrong.

Nothing here leaves the unit. It is a JSON file a day under data/forecasts,
pruned after KEEP_DAYS, and it carries no person - a location rounded to
a tenth of a degree, for the sun's sake, and numbers.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import paths

log = logging.getLogger("elmer")

LEDGER = paths.STATE / "forecasts"
KEEP_DAYS = 60

# A run that wants a ledger of its own - the hindcast, replaying a year
# into a scratch directory - says so for its thread alone. It used to
# swap the module's LEDGER, and the live unit's hourly logger and the
# dashboard, on their own threads, wrote their hour into the hindcast's
# day files while it ran; on Windows two threads replacing the same file
# is "Access is denied", and the run died a minute in.
_local = threading.local()


def use(ledger=None, keep_days=None):
    """Point this thread at another ledger, or back at the unit's (None)."""
    _local.ledger = Path(ledger) if ledger else None
    _local.keep_days = keep_days


def ledger():
    return getattr(_local, "ledger", None) or LEDGER


def keep_days():
    return getattr(_local, "keep_days", None) or KEEP_DAYS


def _replace(tmp, path):
    """tmp over path, the way a write is made whole. Windows refuses to
    replace a file another thread or a virus scanner has open, for a
    moment; that moment is waited out rather than failed on."""
    delay = 0.05
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 7:
                try:
                    tmp.unlink()
                except OSError:
                    pass
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)


def _tmp(path):
    """A temporary file of this thread's own beside the target, so two
    writers of the same day never share one."""
    return path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")


# Leads at which the anchor has let go and the model is speaking alone -
# the hours whose error says something about the model rather than about
# how well the nearest sonde described this sky.
MODEL_LEADS = range(6, 25)
# How many measured hours of one sky before a bias is believed enough to
# apply - a couple of nights, not a couple of readings.
ADJUST_MIN_N = 12
# The most the unit will correct its own MUF by, in MHz. A bias bigger than
# this is a broken station or a different sky, not a model to be nudged.
ADJUST_CAP_MHZ = 3.0
# Over how many days of record the bias is fitted.
ADJUST_DAYS = 14

# Drift: between two outlooks, at hours both forecast beyond the anchor's
# reach, the MUF moving by DRIFT_MHZ or the score moving by DRIFT_POINTS at
# an unchanged MUF, at DRIFT_HOURS or more of those hours, while the inputs
# sit inside the tolerances below - that is the model moving, not the sky.
# The score near the MUF is steep by design, so a score that moved because
# the MUF moved is not drift; a score that moved with the MUF still is.
DRIFT_MHZ = 1.0
DRIFT_POINTS = 15
DRIFT_SAME_MUF = 0.3
DRIFT_HOURS = 4
DRIFT_SKIP_FIRST = 6          # the anchor's own hours, where change is by design
# The anchor is an input too: the sondes' factor on the model carries into
# the first hours of every outlook, so two outlooks an hour apart legitimately
# differ where the factor did. Ten percent of it is a new reading, not drift.
INPUT_TOLERANCE = {"sfi": 8.0, "k_index": 1.5, "muf_now": 1.0, "anchor": 0.10}


def _day(when):
    return when.strftime("%Y-%m-%d")


def _path(day):
    return ledger() / f"{day}.json"


def _load(day):
    try:
        with open(_path(day), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"day": day, "forecasts": [], "measured": {}}


def _save(day, data):
    ledger().mkdir(parents=True, exist_ok=True)
    tmp = _tmp(_path(day))
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    _replace(tmp, _path(day))


def _hour(iso):
    """An ISO time truncated to its UTC hour, as the ledger keys it."""
    t = datetime.fromisoformat(iso)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0).isoformat()


def _days_back(n, until=None):
    until = until or datetime.now(timezone.utc)
    return [_day(until - timedelta(days=i)) for i in range(n)]


# ------------------------------------------------------------------ writing

def record(bands, inputs, build, now=None, drift_check=True):
    """Write this hour's outlook down. Returns the drift verdict against
    the previous one, or None when there was nothing to compare.

    `bands` is the outlook's own list - name, hours with at/score/muf/regime.
    One entry per UTC hour: a page reloaded three times in an hour
    replaces rather than repeats.

    `drift_check` off skips comparing with the previous outlook, and so its
    log line: a hindcast replays a year an hour at a time, and a note per
    replayed hour - three passes of 8,800 in a calibration run - filled a
    field report's log, 2,719 of its last 3,000 lines, with drift that says
    nothing about this unit's live forecast.
    """
    now = now or datetime.now(timezone.utc)
    if not bands or not bands[0].get("hours"):
        return None
    hours = [_hour(h["at"]) for h in bands[0]["hours"]]
    entry = {
        "at": now.isoformat(),
        "hour": _hour(now.isoformat()),
        "build": build or "unknown",
        "inputs": {k: inputs.get(k) for k in ("sfi", "k_index", "muf_now", "muf_source",
                                              "fof2", "hmf2", "hmf2_measured", "m3000",
                                              "anchor", "lat", "lon", "adjustment")},
        "hours": hours,
        "mufs": [h.get("muf") for h in bands[0]["hours"]],
        # the model before the unit's corrections, hour by hour - see
        # propagation.outlook - so a chart can show what they did
        "mufs_model": [h.get("muf_model") for h in bands[0]["hours"]],
        "regimes": [h.get("regime") for h in bands[0]["hours"]],
        "bands": {b["band"]: [h["score"] for h in b["hours"]] for b in bands if b.get("hours")},
    }
    for key in ("lat", "lon"):
        if entry["inputs"].get(key) is not None:
            entry["inputs"][key] = round(float(entry["inputs"][key]), 1)
    previous = latest(before=entry["hour"], now=now) if drift_check else None
    day = _day(now)
    data = _load(day)
    data["forecasts"] = [e for e in data["forecasts"] if e["hour"] != entry["hour"]]
    data["forecasts"].append(entry)
    _save(day, data)
    _prune(now)
    verdict = drift(previous, entry) if previous else None
    if verdict and verdict["moved"]:
        # INFO, all three. The hindcast showed the model itself is not still
        # from one issue hour to the next - the anchor's reach moves with the
        # sondes' sun - so a WARNING every hour would be noise, and noise is
        # how a real one gets missed. The verdict is on the record and on the
        # page; the hindcast is where "did the code move" is actually asked.
        why = ("with the sky" if verdict["inputs_moved"]
               else "with the build" if verdict["build_changed"]
               else "with neither the sky nor the build")
        log.info("forecast: the outlook moved %s - %s", why, verdict["note"])
    return verdict


def measured(snap, now=None):
    """Write a measured MUF down for this hour, if the snapshot has one.

    Only a reading - a modelled MUF written here would be the model
    grading its own homework.
    """
    now = now or datetime.now(timezone.utc)
    cal = (snap or {}).get("calibration") or {}
    # The voters are written down whenever there were any - measured,
    # regional or bounded - so the week can say how steady the panel of
    # sondes was, which is a different question from how good the model was.
    if cal.get("voters") is not None:
        day = _day(now)
        data = _load(day)
        data.setdefault("voters", {})[_hour(now.isoformat())] = {
            "names": sorted(v["name"] for v in cal["voters"]), "n": len(cal["voters"]),
            "held": cal.get("held", 0), "factor": cal.get("factor"),
            "fragility_pct": cal.get("fragility_pct"), "source": snap.get("muf_source")}
        _save(day, data)
    if not snap or snap.get("muf_source") != "measured" or not snap.get("muf"):
        return False
    day = _day(now)
    data = _load(day)
    data["measured"][_hour(now.isoformat())] = {
        "muf": snap["muf"], "fof2": snap.get("fof2"),
        "hmf2": snap.get("hmf2") if snap.get("hmf2_measured") else None,
        "stations": cal.get("stations"), "nearest_km": cal.get("nearest_km"),
        "regime": snap.get("regime"),
    }
    _save(day, data)
    return True


def voter_stability(days=7, now=None):
    """How steady the panel of sondes was: over the days asked, how many
    readings, how many voters a reading typically had, how often the set
    of voters changed from one reading to the next, and how far the
    correction moved when it did against when it did not - the number that
    says whether a change in the answer was the sky's or the panel's."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for day in _days_back(days, now):
        data = _load(day)
        for hour in sorted((data.get("voters") or {}).keys()):
            rows.append(data["voters"][hour])
    if not rows:
        return {"readings": 0}

    def median(values):
        values = sorted(v for v in values if v is not None)
        return values[len(values) // 2] if values else None
    changed, same, changes = [], [], 0
    for a, b in zip(rows, rows[1:]):
        if not a.get("factor") or not b.get("factor"):
            continue
        swing = abs(b["factor"] - a["factor"]) / a["factor"]
        if a.get("names") != b.get("names"):
            changes += 1
            changed.append(swing)
        else:
            same.append(swing)
    return {"readings": len(rows), "voters_typical": median(r.get("n") for r in rows),
            "held_readings": sum(1 for r in rows if r.get("held")),
            "set_changes": changes,
            "swing_pct_when_changed": round(100.0 * (median(changed) or 0.0), 1) if changed else None,
            "swing_pct_otherwise": round(100.0 * (median(same) or 0.0), 1) if same else None,
            "fragility_pct_typical": median(r.get("fragility_pct") for r in rows)}


def _prune(now):
    """Drop days older than the keep window. Only older: a day the clock
    has not reached is never anybody's to delete, whatever `now` says."""
    if not ledger().is_dir():
        return
    oldest = _day(now - timedelta(days=keep_days() - 1))
    for p in ledger().glob("????-??-??.json"):
        if p.stem < oldest:
            try:
                p.unlink()
            except OSError:
                pass


# ------------------------------------------------------------------ reading

def latest(before=None, days=3, now=None):
    """The most recent forecast entry, optionally strictly before an hour."""
    best = None
    for day in _days_back(days, now):
        for e in _load(day)["forecasts"]:
            if before and e["hour"] >= before:
                continue
            if best is None or e["hour"] > best["hour"]:
                best = e
    return best


def _measured_index(days, now=None):
    out = {}
    for day in _days_back(days + 1, now):
        out.update(_load(day)["measured"])
    return out


def skill(days=7, now=None):
    """How the forecast has done against the sondes: by lead and by sky.

    Errors are forecast minus measured, in MHz, so a negative bias means
    the model ran under the sky. `latest` is the one-line version: what was
    said for this hour a day ago against what the sondes read.
    """
    now = now or datetime.now(timezone.utc)
    seen = _measured_index(days, now)
    by_lead, by_regime, by_month = {}, {}, {}
    for day in _days_back(days, now):
        for e in _load(day)["forecasts"]:
            for lead in range(1, len(e["hours"])):
                target = e["hours"][lead]
                got = seen.get(target)
                if not got or e["mufs"][lead] is None:
                    continue
                err = float(e["mufs"][lead]) - float(got["muf"])
                by_lead.setdefault(lead, []).append(err)
                regime = (e["regimes"][lead] if lead < len(e["regimes"]) else None) or "unknown"
                by_regime.setdefault(regime, []).append(err)
                # By the month of the hour forecast, model leads only: a
                # season shows as a season, and the anchor's hours would
                # otherwise flatter every month alike.
                if lead in MODEL_LEADS:
                    by_month.setdefault(target[:7], {}).setdefault(regime, []).append(err)

    def summary(errs):
        n = len(errs)
        if not n:
            return {"n": 0, "bias": None, "mae": None}
        return {"n": n, "bias": round(sum(errs) / n, 2),
                "mae": round(sum(abs(x) for x in errs) / n, 2)}

    # Persistence - "the same as this hour yesterday" - is the yardstick any
    # forecast has to beat at 24 hours. A model that does not beat it is
    # adding shape and no skill, and the honest thing would be to hand the
    # operator yesterday's measured curve instead.
    persist, persist_month = [], {}
    for target, got in seen.items():
        earlier = seen.get(_hour((datetime.fromisoformat(target) - timedelta(hours=24)).isoformat()))
        if earlier and got.get("muf") and earlier.get("muf"):
            err = float(earlier["muf"]) - float(got["muf"])
            persist.append(err)
            persist_month.setdefault(target[:7], []).append(err)

    this_hour = _hour(now.isoformat())
    yesterday = None
    for day in _days_back(2, now):
        for e in _load(day)["forecasts"]:
            if this_hour in e["hours"]:
                lead = e["hours"].index(this_hour)
                if 20 <= lead <= 24 and (yesterday is None or lead > yesterday["lead"]):
                    yesterday = {"lead": lead, "said": e["mufs"][lead], "at": e["at"]}
    got = seen.get(this_hour)
    latest_line = None
    if yesterday and got:
        latest_line = {"lead_h": yesterday["lead"], "forecast": yesterday["said"],
                       "measured": got["muf"], "at": this_hour}
    return {"days": days,
            "n": sum(len(v) for v in by_lead.values()),
            "by_lead": {str(k): summary(v) for k, v in sorted(by_lead.items())},
            "by_regime": {k: summary(v) for k, v in sorted(by_regime.items())},
            "persistence_24h": summary(persist),
            "by_month": {m: {**{r: summary(v) for r, v in sorted(regs.items())},
                             "all": summary([x for v in regs.values() for x in v]),
                             "persistence": summary(persist_month.get(m, []))}
                         for m, regs in sorted(by_month.items())},
            "latest": latest_line}


def adjustment(days=ADJUST_DAYS, now=None):
    """What this unit's record says to add to the model's MUF, by sky.

    Fitted from the model's own hours - leads where the anchor has let go -
    so it measures the model, not the sonde. Applied only where there are
    ADJUST_MIN_N readings for that sky, and never beyond ADJUST_CAP_MHZ. A
    bias past the cap is reported and not applied: that is a broken station
    or a different sky, not a model to be nudged.
    """
    now = now or datetime.now(timezone.utc)
    seen = _measured_index(days, now)
    # Keyed by the measured hour, because that is the independent thing:
    # twenty forecasts made through a day all land on the same twenty-four
    # readings, and counting each landing as evidence would let one night
    # look like a fortnight. One mean per measured hour, then across hours.
    by_regime = {}
    for day in _days_back(days, now):
        for e in _load(day)["forecasts"]:
            for lead in MODEL_LEADS:
                if lead >= len(e["hours"]):
                    break
                target = e["hours"][lead]
                got = seen.get(target)
                if not got or e["mufs"][lead] is None:
                    continue
                regime = (e["regimes"][lead] if lead < len(e["regimes"]) else None) or "unknown"
                # What the model said before any earlier adjustment of its
                # own, so the correction does not compound on itself.
                said = float(e["mufs"][lead])
                prior = (e["inputs"].get("adjustment") or {}).get(regime) or 0.0
                by_regime.setdefault(regime, {}).setdefault(target, []).append(
                    float(got["muf"]) - (said - prior))
    out = {}
    for regime, per_hour in by_regime.items():
        diffs = [sum(v) / len(v) for v in per_hour.values()]
        n = len(diffs)
        raw = sum(diffs) / n
        applied = (max(-ADJUST_CAP_MHZ, min(ADJUST_CAP_MHZ, raw))
                   if n >= ADJUST_MIN_N and abs(raw) <= ADJUST_CAP_MHZ else 0.0)
        out[regime] = {"n": n, "measured_bias": round(raw, 2), "applied": round(applied, 2),
                       "capped": abs(raw) > ADJUST_CAP_MHZ, "enough": n >= ADJUST_MIN_N}
    return out


# --------------------------------------------------------------- persistence
#
# "The same as this hour yesterday" beat the model at 24 hours in every month
# of the year - 2.0 MHz against 2.7 with the season in, 4.6 without. The
# ionosphere over a place changes from day to day by less than any climatology
# knows about that place, and the ledger holds yesterday. So past the anchor's
# reach the forecast leans on the record: the measured MUF at the same hour
# on the last few days, the most recent counting most.

PERSIST_DAYS = 3
PERSIST_WEIGHTS = (0.5, 0.3, 0.2)     # yesterday, the day before, the day before that


def persistence(hours, now=None, days=None):
    """For each hour in `hours` (ISO, UTC), the record's MUF for that hour of
    day over the last `days` days - a weighted mean, most recent first - or
    None where the record has nothing. Also how many days each rests on."""
    now = now or datetime.now(timezone.utc)
    days = days or PERSIST_DAYS
    seen = _measured_index(days + 2, now)
    out = []
    for h in hours:
        t = datetime.fromisoformat(h)
        total, weight, n = 0.0, 0.0, 0
        for k in range(1, days + 1):
            got = seen.get(_hour((t - timedelta(hours=24 * k)).isoformat()))
            if got and got.get("muf"):
                w = PERSIST_WEIGHTS[k - 1] if k - 1 < len(PERSIST_WEIGHTS) else PERSIST_WEIGHTS[-1]
                total += w * float(got["muf"])
                weight += w
                n += 1
        out.append({"muf": round(total / weight, 2), "days": n} if weight else None)
    return out


# ------------------------------------------------------------ the locked strip
#
# A forecast is issued once and held. The outlook used to be redrawn from the
# newest inputs every time the page asked, so the cell for tomorrow 14:00 was
# computed twenty-four times and never the same twice - a rolling nowcast in
# a forecast's clothes, and the reason the strip moved under the operator.
# Here each target hour gets the forecast issued for it a day ahead, and
# keeps it; time carries it leftward. For the hours already past, what the
# sondes then read sits beside it, so the strip grades itself as the day
# goes by - yesterday's word and today's fact, hour by hour.

LOCK_LEAD = 24                 # the issue an hour keeps: the one made a day ahead


def locked(hours, band, now=None, days=3):
    """For each target hour, the forecast issued for it LOCK_LEAD hours ahead.

    Falls back to the earliest issue the ledger has for that hour (a unit
    that has been up eleven hours has no day-old issue for anything yet),
    and says which lead it is. None where nothing was ever issued. Past
    hours carry the measured MUF too, where there is one.
    """
    now = now or datetime.now(timezone.utc)
    issues = []
    for day in _days_back(days, now):
        issues.extend(_load(day)["forecasts"])
    seen = _measured_index(days, now)
    this_hour = _hour(now.isoformat())
    out = []
    for h in hours:
        target = _hour(h)
        best = None
        for e in issues:
            if target not in e["hours"]:
                continue
            lead = e["hours"].index(target)
            if lead < 1:
                continue
            scores = (e["bands"] or {}).get(band)
            if not scores or lead >= len(scores) or e["mufs"][lead] is None:
                continue
            # The day-ahead issue if there is one; otherwise the earliest.
            if best is None or abs(lead - LOCK_LEAD) < abs(best["lead"] - LOCK_LEAD):
                best = {"at": target, "lead": lead, "score": scores[lead], "muf": e["mufs"][lead],
                        "regime": e["regimes"][lead] if lead < len(e["regimes"]) else None,
                        "issued": e["hour"], "build": e.get("build")}
        if best is not None and target <= this_hour:
            got = seen.get(target)
            best["measured"] = got["muf"] if got else None
        out.append(best)
    return out


# --------------------------------------------------------------- calibration
#
# A calibration is the adjustment's big sibling: a factor rather than an
# offset, by month as well as by sky, fitted from a year of blind forecasts
# against the sondes nearest this unit. A factor because that is what the
# error is - the model's level is wrong by a ratio that scales with the
# flux, and a December noon 12 MHz under the sondes is a factor of 1.9 that
# no additive cap could reach. By month because the year showed the sign
# itself turning with the season: the model is high on winter nights and
# low on summer nights, and low every winter day by half of itself.

CALIBRATION_FILE = "calibration.json"
CAL_MIN_HOURS = 48            # measured hours of one sky in one month before a factor is believed
CAL_RANGE = (0.5, 2.0)        # the bounds the anchor already lives within
# A factor within this of 1.0 is not applied. With the season already in the
# model, a unit between the stations the season was fitted from measures
# residuals of a few percent - and a half-month's worth of those is noise,
# which applied made a held-out March worse, not better. A real anomaly for
# a place - a different latitude, a different phase of the cycle - shows as
# tens of percent and passes.
CAL_MIN_EFFECT = 0.10


def fit_calibration(days, now, build="", stations=(), acknowledgement="", keep=None):
    """Fit the month x sky factor table from a bare run's ledger.

    Per measured hour: the sondes' MUF over what the bare model said for it
    at a lead where the anchor had let go. Per (month, sky): the median of
    those ratios, bounded, with the number of hours it stands on. A cell
    with too few hours carries its number and a factor of 1.0 - unapplied,
    and said so.
    """
    seen = _measured_index(days, now)
    cells = {}
    for day in _days_back(days, now):
        for e in _load(day)["forecasts"]:
            for lead in MODEL_LEADS:
                if lead >= len(e["hours"]):
                    break
                target = e["hours"][lead]
                got = seen.get(target)
                said = e["mufs"][lead]
                if not got or not said or not got.get("muf"):
                    continue
                if keep is not None and not keep(target):
                    continue           # a held-out hour, for testing the fit on
                regime = (e["regimes"][lead] if lead < len(e["regimes"]) else None) or "unknown"
                month = target[5:7]
                cells.setdefault(month, {}).setdefault(regime, {}).setdefault(target, []).append(
                    float(got["muf"]) / float(said))
    months = {}
    for month, regimes in cells.items():
        months[month] = {}
        for regime, per_hour in regimes.items():
            ratios = sorted(sum(v) / len(v) for v in per_hour.values())
            n = len(ratios)
            median = ratios[n // 2] if n % 2 else (ratios[n // 2 - 1] + ratios[n // 2]) / 2
            enough = n >= CAL_MIN_HOURS
            worth = enough and abs(median - 1.0) >= CAL_MIN_EFFECT
            factor = max(CAL_RANGE[0], min(CAL_RANGE[1], median)) if worth else 1.0
            months[month][regime] = {"factor": round(factor, 3), "measured": round(median, 3),
                                     "n": n, "applied": worth,
                                     "small": enough and not worth,
                                     "bounded": worth and abs(median - factor) > 1e-9}
    return {"made": now.isoformat(), "build": build, "days": days,
            "stations": list(stations), "months": dict(sorted(months.items())),
            "acknowledgement": acknowledgement}


def save_calibration(table, merge=True):
    """Save the table - merged over the one held, month by month.

    A quick run covers a month or two; it must refresh those months and
    leave the others as the last run that saw them left them, or a
    thirty-day alignment in September would throw away the December a year
    run had measured. Every month carries the date and span of the run it
    came from, so the page can say which is which.
    """
    ledger().mkdir(parents=True, exist_ok=True)
    path = ledger() / CALIBRATION_FILE
    fresh = dict(table)
    months = {}
    for m, cells in (table.get("months") or {}).items():
        months[m] = dict(cells, _made=table.get("made"), _days=table.get("days"),
                         _stations=table.get("stations"))
    if merge:
        held = calibration() or {}
        for m, cells in (held.get("months") or {}).items():
            if m not in months:
                months[m] = cells
    fresh["months"] = dict(sorted(months.items()))
    fresh["refreshed"] = sorted(table.get("months") or {})
    tmp = _tmp(path)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(fresh, f, indent=1)
    _replace(tmp, path)
    _cal_cache.clear()
    return path


_cal_cache = {}


# Whether the calibration still stands for here and now, by the guide's own
# rules for when to run it: once for a QTH, again after moving the station
# far enough to matter, and every few months as a quarter run so the current
# season stands on recent sky. Said on the station clock in a line, so a unit
# left up for weeks says when a run would be worth five minutes.
CAL_DUE_DAYS = 120            # "every few months": a third of a year
CAL_MOVED_KM = 500            # "far enough to matter": a different slab of F layer


def standing(table, lat=None, lon=None, now=None):
    """{"state": "none" | "moved" | "month" | "due" | "current", ...} for a
    table and the QTH it is being used at. A table from before runs kept
    their place has no "lat", and is never said to have moved."""
    now = now or datetime.now(timezone.utc)
    if not table:
        return {"state": "none"}
    if lat is not None and lon is not None and table.get("lat") is not None and table.get("lon") is not None:
        from .geo import distance_km
        km = distance_km(float(lat), float(lon), float(table["lat"]), float(table["lon"]))
        if km > CAL_MOVED_KM:
            return {"state": "moved", "km": round(km)}
    entry = (table.get("months") or {}).get(now.strftime("%m"))
    if not entry:
        return {"state": "month", "month": now.strftime("%m")}
    made = entry.get("_made") or table.get("made")
    try:
        when = datetime.fromisoformat(made)
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        days = (now - when).days
    except (TypeError, ValueError):
        return {"state": "current", "made": made}
    return {"state": "due" if days > CAL_DUE_DAYS else "current", "made": made, "days": days}


def calibration():
    """The unit's calibration table, or None if it has never calibrated."""
    path = ledger() / CALIBRATION_FILE
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return None
    had = _cal_cache.get(str(path))
    if had and had[0] == stamp:
        return had[1]
    try:
        with open(path, encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, ValueError):
        return None
    _cal_cache[str(path)] = (stamp, table)
    return table


def month_cells(month_entry):
    """The regime cells of a month, without the provenance keys beside them."""
    return {k: v for k, v in (month_entry or {}).items() if isinstance(v, dict)}


def coverage(table):
    """Which months a table knows, and from which run each came - for the
    line under the button: 'this month from a quick run today, the rest from
    a year run in September'."""
    out = []
    for m, entry in sorted((table or {}).get("months", {}).items()):
        cells = month_cells(entry)
        out.append({"month": m, "made": entry.get("_made") or table.get("made"),
                    "days": entry.get("_days") or table.get("days"),
                    "applied": sum(1 for c in cells.values() if c.get("applied")),
                    "small": sum(1 for c in cells.values() if c.get("small")),
                    "cells": len(cells)})
    return out


def factor_for(table, when, regime):
    """The calibration factor for an hour, or 1.0 where the table is silent."""
    if not table:
        return 1.0
    cell = ((table.get("months") or {}).get(when.strftime("%m")) or {}).get(regime)
    if not isinstance(cell, dict) or not cell.get("applied"):
        return 1.0
    return float(cell["factor"])


def applied_bias(adj):
    """The by-sky offsets to hand the model - only the ones being applied."""
    return {k: v["applied"] for k, v in (adj or {}).items() if v.get("applied")}


def drift(previous, entry):
    """Did the outlook move more than its inputs did, between two entries?"""
    if not previous or not entry:
        return None
    prev_idx = {h: i for i, h in enumerate(previous["hours"])}
    pairs = []                    # (i in entry, j in previous) beyond both anchors
    for i, hour in enumerate(entry["hours"]):
        j = prev_idx.get(hour)
        if i >= DRIFT_SKIP_FIRST and j is not None and j >= DRIFT_SKIP_FIRST:
            pairs.append((i, j))
    moved = {}
    # The level: the model's own MUF at the same hour, drawn an hour apart.
    muf_jumps = [abs(float(entry["mufs"][i]) - float(previous["mufs"][j])) for i, j in pairs
                 if entry["mufs"][i] is not None and j < len(previous["mufs"])
                 and previous["mufs"][j] is not None]
    big = [d for d in muf_jumps if d >= DRIFT_MHZ]
    if len(big) >= DRIFT_HOURS:
        moved["MUF"] = round(max(big), 1)
    # The shape: a score that moved while the MUF under it did not.
    for name, scores in entry["bands"].items():
        before = previous["bands"].get(name)
        if not before:
            continue
        diffs = []
        for i, j in pairs:
            if j >= len(before) or j >= len(previous["mufs"]) or entry["mufs"][i] is None \
                    or previous["mufs"][j] is None:
                continue
            if abs(float(entry["mufs"][i]) - float(previous["mufs"][j])) <= DRIFT_SAME_MUF:
                diffs.append(abs(scores[i] - before[j]))
        big = [d for d in diffs if d >= DRIFT_POINTS]
        if len(big) >= DRIFT_HOURS:
            moved[name] = max(big)
    a, b = previous["inputs"], entry["inputs"]

    def far(key):
        x, y = a.get(key), b.get(key)
        if x is None or y is None:
            return x != y
        return abs(float(x) - float(y)) > INPUT_TOLERANCE[key]

    inputs_moved = any(far(k) for k in INPUT_TOLERANCE) or a.get("muf_source") != b.get("muf_source")
    build_changed = (previous.get("build") or "") != (entry.get("build") or "")
    if moved:
        worst = max(moved, key=moved.get)
        unit = "MHz" if worst == "MUF" else "points"
        note = (f"{worst} moved up to {moved[worst]} {unit} at matching hours "
                f"since {previous['hour'][:16]}Z"
                + (f"; build {previous.get('build')} -> {entry.get('build')}" if build_changed else "")
                + ("; the inputs moved too" if inputs_moved
                   else "; the inputs did not move - the model did"))
    else:
        note = ""
    return {"moved": bool(moved), "bands": moved, "inputs_moved": inputs_moved,
            "build_changed": build_changed, "note": note,
            "since": previous["hour"]}


def latest_drift(days=2):
    """The most recent drift the ledger can show, for the page and the report."""
    entries = []
    for day in _days_back(days):
        entries.extend(_load(day)["forecasts"])
    entries.sort(key=lambda e: e["hour"])
    for prev, cur in zip(entries[-3:-1], entries[-2:]):
        v = drift(prev, cur)
        if v and v["moved"]:
            return v
    return None
