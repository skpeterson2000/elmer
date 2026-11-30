"""One file somebody can send when ELMER misbehaves, with nothing in it they
did not agree to send.

A log is only useful to whoever reads it if it says which build it came from,
what the machine is, and what happened just before the trouble. It is only
*sendable* if the person sending it can see what is in it first. Those two
pull in opposite directions, so this does both jobs deliberately: it gathers
the diagnosis, and it takes out the things that identify a station unless the
operator says otherwise.

What comes out by default: every callsign an account on the unit holds, the
names of the places it has looked up or kept, the last two characters of the
grid square, any coordinates, and the addresses of machines on the home
network.
What stays: versions, timings, error text, tracebacks, and the sequence of
requests - which is the part that actually finds a fault.

The station is told exactly what was removed. Nobody should have to take a
program's word for what it is about to send on their behalf.
"""
import json
import logging
import platform
import re
import sqlite3
import time
from pathlib import Path
from . import paths

log = logging.getLogger("elmer")

ROOT = Path(__file__).resolve().parents[1]
LOG = paths.STATE / "elmer.log"

# Where to send one by hand, when the drop cannot take it: the address lives
# in mail.py, and this is the name the report page shows beside the file.
from .mail import CONTACT  # noqa: E402

RE_GRID = re.compile(r"\b([A-R]{2}[0-9]{2})[a-x]{2}\b")
# Not a piece of a dotted version: "Chromium 153.0.7433.47" came out of a
# report as "Chromium 153.[coord].47", and the version is the fact wanted.
RE_LATLON = re.compile(r"(?<![\d.])-?\b\d{1,3}\.\d{4,}\b(?!\.\d)")
RE_PRIVATE_IP = re.compile(
    r"\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b")
# An account name is often somebody's actual name, and a log is full of paths.
# /home/jsmith/ELMER/data/elmer.log says more about a person than the grid
# square that was so carefully cut down two lines above it.
# A name already scrubbed - "[user]" - is left alone: the log scrubs as it
# writes, the report scrubs as it reads, and the second pass used to turn
# [user] into [user]] by matching up to the bracket and putting one back.
RE_HOME = re.compile(r"(/home/|/Users/|\\Users\\)[^/\\ \t\n\"',;:)\]\[]+")
# A service token - RepeaterBook's begin rbuapp_ - is a password by another
# name. Nothing here logs one, and this makes sure of it anyway.
RE_TOKEN = re.compile(r"\b(?:rbuapp|app)_[A-Za-z0-9._-]{6,}")


def _whole(word):
    """A pattern for the word standing alone - "Mora" is not in "Moravian"."""
    return r"(?<![A-Za-z0-9])" + re.escape(word) + r"(?![A-Za-z0-9])"


def redact(text, callsign=None, places=(), callsigns=()):
    """Take the station out of the log, leaving the fault in it.

    Callsigns are taken out by name - the ones the unit's accounts hold -
    and never by their shape. A pattern that finds a callsign finds things
    that are not one, and a question id like T1A01 is the most useful word
    in a report about that question."""
    calls = {str(c).strip() for c in (callsign, *callsigns) if c}
    for call in sorted((c for c in calls if len(c) >= 3), key=len, reverse=True):
        text = re.sub(_whole(call), "[callsign]", text, flags=re.IGNORECASE)
    # The town ELMER named the QTH as is every bit as identifying as the grid
    # square it came from, and no pattern finds it - it is an ordinary string.
    # So the names this install actually holds are removed by name.
    for name in sorted({str(p).strip() for p in places if p and len(str(p).strip()) > 3},
                       key=len, reverse=True):
        text = re.sub(_whole(name), "[place]", text, flags=re.IGNORECASE)
    # A four-character grid is a hundred kilometers across, which is enough to
    # say "this happens in the upper midwest" and not enough to say whose
    # driveway it is.
    text = RE_GRID.sub(r"\1xx", text)
    text = RE_LATLON.sub("[coord]", text)
    text = RE_PRIVATE_IP.sub("[lan-ip]", text)
    text = RE_HOME.sub(lambda m: m.group(1) + "[user]", text)
    text = RE_TOKEN.sub("[token]", text)
    return text


def held_names(conn=None):
    """(callsigns, places): what this unit holds that says whose it is.

    Every callsign any account holds - amateur, GMRS, commercial - and the
    name of every place the unit has looked up or kept: each account's QTH,
    the trip destinations, the spots whose ground was rated, and whatever
    the gazetteer was asked for and answered. Not the bundled gazetteer:
    that is a few hundred towns anybody could name, and some of them are
    words - "a Mobile antenna" is not a place. Never raises; a source that
    cannot be read is logged and left out."""
    calls, places = set(), set()
    if conn is not None:
        try:
            from . import db
            for u in db.users(conn):
                settings = u.get("settings") or {}
                calls.update((u.get("callsign"), settings.get("gmrs_call"),
                              settings.get("commercial_call")))
                spot = settings.get("location") or {}
                places.update((spot.get("short"), spot.get("name"), spot.get("grid")))
        except (sqlite3.Error, AttributeError, TypeError) as exc:
            log.warning("redaction: could not read the accounts' callsigns: %s", exc)
    try:
        from . import trip
        places.update(d.get("name") for d in trip.listing())
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("redaction: could not read the trip destinations: %s", exc)
    try:
        from . import siteground
        places.update(s.get("name") for s in siteground.kept_spots())
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("redaction: could not read the rated ground spots: %s", exc)
    places.update(_looked_up())
    # The town TowerWitch last knew itself at, which the self-check names:
    # "TowerWitch last knew itself at Minneapolis, Minnesota" went out in a
    # report as it stood, beside coordinates that were redacted.
    try:
        from . import repeaters
        tw = repeaters.last_position() or {}
        town = str(tw.get("town") or "")
        places.update((town, town.split(",")[0]))
    except (OSError, ValueError, AttributeError) as exc:
        log.warning("redaction: could not read TowerWitch's last known town: %s", exc)
    return ({str(c).strip() for c in calls if c and str(c).strip()},
            {str(p).strip() for p in places if p and str(p).strip()})


def _looked_up():
    """The names in the gazetteer's own cache: every place it was asked for
    by name, and every point it was asked to name."""
    from . import geocode
    names = set()
    try:
        files = list(geocode.CACHE.glob("*.json")) if geocode.CACHE.is_dir() else []
    except OSError as exc:
        log.warning("redaction: could not list the gazetteer's cache %s: %s", geocode.CACHE, exc)
        return names
    for path in files:
        try:
            got = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("redaction: could not read looked-up place %s: %s", path.name, exc)
            continue
        for row in (got if isinstance(got, list) else [got]):
            if isinstance(row, dict):
                names.update((row.get("short"), row.get("name")))
    return names


def build_stamp():
    """Which build this is - the first question anybody reading a log asks."""
    try:
        from . import update
        state = update.state()
    except Exception:
        state = {}
    return {
        "commit": state.get("head") or "unknown",
        "branch": state.get("branch") or "-",
        "dated": state.get("date") or "-",
        "subject": state.get("subject") or "",
        "modified": bool(state.get("dirty")),
        "checkout": bool(state.get("checkout")),
        # A portable build names the commit it was made from and when.
        "built": state.get("built") or "",
    }


def log_stamp(log):
    """Put the build in the log itself, so any log answers the question."""
    stamp = build_stamp()
    log.info("ELMER %s on %s (%s), python %s, %s %s",
             stamp["commit"], stamp["branch"], stamp["dated"],
             platform.python_version(), platform.system(), platform.machine())
    if stamp["modified"]:
        log.info("this install has local changes to tracked files")


def _tail(path, lines):
    try:
        text = path.read_text(errors="replace").splitlines()
    except OSError:
        return []
    return text[-lines:]


# What the operator typed is the one thing the log cannot say. It is kept
# to a few paragraphs and put first, because whoever reads the report wants
# "the band plan tab went blank when I pressed print" before the load average.
SAID_MOST = 2000


def headline(said):
    """The first line of what was said, short enough for a subject."""
    for line in str(said or "").splitlines():
        line = " ".join(line.split())
        if line:
            return line if len(line) <= 60 else line[:57].rstrip() + "..."
    return ""


# The kinds of thing a person may send. A problem carries the machine's
# own account beside the person's - the self-check, the errors, the tail of
# the log - because that is what finds the fault. A comment, a question or
# a suggestion is the person's words and the build they were looking at,
# and nothing from the log, since none of it is needed and sending less is
# the polite default. The same redaction and the same "nothing leaves until
# you press send" apply to all four.
KINDS = {
    "problem": "problem report",
    "comment": "comment",
    "question": "question",
    "suggestion": "suggestion",
}


def kind_of(value):
    """A kind as the page sent it, or a problem for anything it did not name."""
    value = str(value or "").strip().lower()
    return value if value in KINDS else "problem"


def build(conn=None, lines=400, include_station=False, said="", kind="problem"):
    """The report, as text, ready to be read before it is sent.

    `said` is the operator's own account of what happened, if they gave
    one. `include_station` puts the callsign on the report and leaves the
    text unredacted - their choice, made so a reply can reach them; without
    it nothing on the report says whose it is, the operator's words
    included, since a callsign typed into them is still a callsign. `kind`
    is one of KINDS; only a problem carries the log.
    """
    kind = kind_of(kind)
    stamp = build_stamp()
    out = []
    add = out.append

    add(f"ELMER {KINDS[kind]}")
    add("=" * 60)
    add(f"kind       {kind}")
    add(f"written    {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    if include_station and conn is not None:
        try:
            from . import db
            call = (db.get_profile(conn).get("callsign") or "").strip().upper()
        except Exception:
            call = ""
        add(f"from       {call or '(no callsign on this unit)'} - included so a reply can reach them")
    add(f"build      {stamp['commit']} on {stamp['branch']}, dated {stamp['dated']}")
    if stamp["subject"]:
        add(f"           \"{stamp['subject']}\"")
    if not stamp["checkout"] and stamp["built"]:
        add(f"           (a portable build, made {stamp['built']})")
    elif not stamp["checkout"]:
        add("           (a downloaded copy, so there is no commit to name)")
    if stamp["modified"]:
        add("           NOTE: tracked files differ from the repository")
    add(f"python     {platform.python_version()}")
    add(f"system     {platform.system()} {platform.release()} {platform.machine()}")
    try:
        from .diagnostics import host_load, load_words
        words = load_words(host_load())
        if words:
            add(f"load       {words}")
    except Exception:
        pass
    try:
        from . import op25
        procs = op25.running()
        if procs:
            add(f"op25       running ({len(procs)} process) - a heavy neighbour "
                "on this Pi")
    except Exception:
        pass
    try:
        import flask
        add(f"flask      {flask.__version__}")
    except Exception:
        add("flask      not importable")

    # What this install has, without naming anybody.
    if conn is not None:
        try:
            from . import db
            add(f"schema     {conn.execute('PRAGMA user_version').fetchone()[0]}")
            people = conn.execute("SELECT COUNT(*) c FROM profile").fetchone()["c"]
            answers = conn.execute("SELECT COUNT(*) c FROM answer_log").fetchone()["c"]
            add(f"install    {people} profile(s), {answers} answers logged")
        except Exception as exc:
            add(f"install    could not be read ({type(exc).__name__})")

    try:
        from .diagnostics import install_location
        where = install_location()
        add(f"location   {where['kind']}, "
            + ("writable" if where["writable"] else "NOT WRITABLE"))
        for concern in where["concerns"]:
            add(f"           WARNING: {concern}")
    except Exception:
        add("location   could not be determined")

    for name, path in (("repeaters", ROOT / "data" / "repeaters.json"),
                       ("places", ROOT / "data" / "places.json"),
                       ("nifog", paths.STATE / "nifog")):
        add(f"{name:10s} {'present' if path.exists() else 'absent'}")

    # The screen and the browser. A kiosk that comes up in a window instead of
    # filling the screen is decided by things nobody can see from the other end
    # of a conversation - which session type is running, whether the browser is
    # a confined snap, what the launch command actually was - so they travel
    # with the report.
    # The verdict first, in one line, then the facts as they are now and as
    # they were at the last launch - a server started by a service can have
    # no DISPLAY at all while the launch that failed had one.
    add("")
    add("Kiosk")
    add("-" * 60)
    try:
        from . import kiosk as _kiosk
        for line in _kiosk.last_lines():
            add(line)
        add("now:")
        for line in _kiosk.report_lines():
            add(line)
    except Exception as exc:              # one section that cannot be gathered must not cost the report
        log.exception("bug report: the kiosk section could not be gathered")
        add(f"could not be gathered: {exc}")

    # The last run of install.sh, when it stopped: the step, the command,
    # its last lines (elmer/installreport.py). Said only while it is
    # unanswered; a finished install is not news.
    try:
        from . import installreport
        if installreport.failed():
            add("")
            add("The last install")
            add("-" * 60)
            for line in installreport.report_lines():
                add(line)
    except Exception as exc:              # noqa: BLE001 - as above
        log.exception("bug report: the install section could not be gathered")
        add(f"the last install could not be read: {exc}")

    said = str(said or "").strip()[:SAID_MOST]
    if said:
        add("")
        add("what happened, in the operator's words" if kind == "problem"
            else f"the {kind}, in the operator's words")
        add("-" * 60)
        out.extend(said.splitlines())
    elif kind != "problem":
        add("")
        add(f"(a {kind} with nothing written in it)")

    calls, places = held_names(conn) if not include_station else ((), ())

    if kind != "problem":
        # A comment, a question or a suggestion: the words and the build
        # they were looking at. Nothing from the log leaves for these.
        text = "\n".join(out) + "\n"
        if include_station:
            return text, False
        return redact(text, places=places, callsigns=calls), True

    # The self-check, embedded. A report that made somebody read four hundred
    # log lines to find what one line of the doctor already knew was a report
    # that buried its own answer. The doctor speaks in plain sentences and
    # knows the things the log does not say out loud - a hall collapsed to one
    # table, a mail send refused, a bridge offline - so it goes at the top.
    add("")
    add("self-check")
    add("-" * 60)
    try:
        from . import diagnostics
        started = time.perf_counter()
        results = diagnostics.collect()
        took = round((time.perf_counter() - started) * 1000)
        worst = {"FAIL": 0, "warn": 0, "ok": 0}
        for c in results:
            worst[c["state"]] = worst.get(c["state"], 0) + 1
            mark = {"FAIL": "FAIL", "warn": "warn", "ok": " ok "}.get(c["state"], c["state"])
            ms = f" ({c['ms']} ms)" if c.get("ms") is not None else ""
            add(f"  [{mark}] {c['label']}: {c['detail']}{ms}")
        add(f"  -> {worst.get('FAIL', 0)} failing, {worst.get('warn', 0)} warnings, "
            f"{worst.get('ok', 0)} ok")
        # Where the time went, slowest first: a report that takes seconds to
        # write says which check it spent them on.
        slow = sorted({(c["label"], c["ms"]) for c in results if c.get("ms") is not None},
                      key=lambda row: -row[1])[:3]
        add(f"  -> the self-check took {took} ms"
            + (f"; slowest {', '.join(f'{label} {ms} ms' for label, ms in slow)}" if slow else ""))
    except Exception as exc:
        add(f"  (self-check could not run: {type(exc).__name__}: {exc})")

    # The last time this unit tried to mail anything, and how it went - the
    # one fact a report about mail failing most needs, and the one that used
    # to scroll out of the log tail before anyone read it.
    try:
        from . import mail
        last = mail.last_result()
        if last:
            import datetime
            when = datetime.datetime.fromtimestamp(last.get("at", 0)).strftime("%Y-%m-%d %H:%M")
            add("")
            add(f"last send{' (by the drop)' if last.get('via') == 'drop' else ''}: "
                f"{'sent' if last.get('ok') else 'FAILED'} at {when} - "
                f"{last.get('detail', '')}")
    except Exception:
        pass

    body = _tail(LOG, lines)
    errors = [ln for ln in body if " ERROR " in ln or "UNHANDLED" in ln
              or " WARNING " in ln]

    add("")
    add(f"errors and warnings in the last {len(body)} log lines: {len(errors)}")
    add("-" * 60)
    out.extend(errors[-40:] or ["  (none)"])
    add("")
    add(f"last {len(body)} log lines")
    add("-" * 60)
    out.extend(body)

    text = "\n".join(out) + "\n"
    if include_station:
        return text, False
    return redact(text, places=places, callsigns=calls), True


# The name a report file has, and the only names the page may ask for by
# name: what this module writes and what fieldreport.py writes, nothing else
# - the route that serves one is the line between a browser and the disk.
RE_NAME = re.compile(r"(elmer|field)-report-\d{8}-\d{6}\.txt")


def locate(name):
    """The file for a report name, or None if it is not one of ours."""
    if not RE_NAME.fullmatch(str(name or "")):
        return None
    folder = paths.STATE / "reports" if name.startswith("field") else paths.STATE
    path = folder / name
    return path if path.is_file() else None


def write(conn=None, lines=400, include_station=False, said="", kind="problem"):
    """Save the report where somebody can find it. Returns (path, redacted)."""
    text, redacted = build(conn, lines, include_station, said, kind=kind)
    # Beside the log it was cut from: the state directory, which is data/
    # on a unit and somewhere else only when a test moved it.
    folder = paths.STATE
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / time.strftime("elmer-report-%Y%m%d-%H%M%S.txt")
    path.write_text(text)
    return path, redacted, text
