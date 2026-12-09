"""ELMER - the program: its screens, and the API behind them.

The browser is how ELMER draws, not what ELMER is.  The program runs on the
machine in front of the operator; nothing is hosted and there is nowhere to
visit.  Pages are server-rendered; the quiz and exam screens talk to a small
JSON API so answering never reloads the page.  The correct answer is never
sent to the browser before the user commits to a choice: the server hands
out a shuffled presentation plus its permutation, and resolves the real
answer on submit.
"""
import hmac
import ipaddress
import json
import logging
import random
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import os
import shutil
import subprocess
import sys
from pathlib import Path

from markupsafe import escape
from urllib.parse import urlsplit

from flask import (Flask, Response, abort, g, has_request_context, jsonify, make_response, redirect,
                   render_template, request, send_from_directory, url_for)

from . import (
    activations, activationspdf, antenna_advice, antennapdf, autoplay, awardpdf, awards, bandpdf,
    bandplan, bench, bugreport, calibrate, callsign, celestial,
    bandsheet, certpdf, clouds, cohort, conductors, coursemap, cw, db, devreset,
    alerts, cyclones, diagnostics, difficulty, discovery, exams, explain, fieldkit,
    fieldreport, forecastlog, game, gating, gdacs, geo, geocode, golf,
    golfmap, gps, groundwave, hall, host, ionosonde,
    landmarks, ledger, library, lightning, logbook, logs, mail, manuals, monitoring, nanovna,
    netcontrol, netwatch, nightsky, notices, nwr, op25, drap, ovation, outing, outingpdf, papers, party, pathto, patterns, pdfcard,
    paths, personal, phonegps, places, pota, prints, programs, provenance, quakes, volcanoes,
    palette, peeking, propagation, qr, radar, ranks, reachout, references, regional,
    repeaters, rfexposure, rfpdf, runladder, show, smith, spotlog,
    shackclock, srs, sweeps, terrain, ticket, touchstone, tournament, towerwitch,
    track, trivia, tsunamis, uls, units, update, upgrade, vna, voice, weather,
    whipbuild, wsjtx, wxalerts,
)
from . import supporter
from . import qso as qso_mod
from . import sked
from .content import get_pool, load_pools, presentation
# The way home - which door a report leaves by. Under its own name here
# because home() is the front page a few thousand lines down.
from . import home as wayhome

log = logging.getLogger("elmer")

app = Flask(__name__)
logs.install_request_logging(app)
app.config["JSON_SORT_KEYS"] = False
MODES = ("drill", "weak", "new", "review", "rapid", "section")
EMPTY_REASON = {
    "new": "you have seen every question in this pool at least once",
    "review": "nothing is waiting - every question you have got wrong, you have since got right",
    "weak": "no questions available in this selection",
}


USER_COOKIE = "elmer_user"
COOKIE_YEARS = 5 * 365 * 24 * 3600


# The pages that are somebody's: they read a person's record, answer as that
# person, and write to their account. None of them may be opened by a browser
# that has not said who it is.
#
# Everything else is deliberately outside this. The table screen, the phone a
# guest joins on, the hall's big board and the net control page are shared
# screens and guest screens - a visitor at a club night is not an account on
# this unit and must never be asked to be one - and the files a signed-in page
# has already opened are fetched by that page.
MINE = frozenset((
    "home", "activations_page", "logbook_page", "bandplan_page", "browse", "cw_page", "eme_page",
    "exam_page", "lab", "library_page", "library_read", "lounge_page",
    "papers_page", "papers_file", "papers_page_image", "prints_page", "progress",
    "propagation_page", "reachout_page", "study", "tools",
))


@app.before_request
def _ask_who():
    """Nobody is assumed. A page of somebody's, opened by a browser that has
    not signed in, asks who is at the controls first.

    ELMER used to fall back to the first account on the unit whenever the
    cookie was missing, so the corner showed a name nobody had chosen - and
    on a unit where that account is sealed, showed it signed out without
    saying so, which is worse than showing nothing at all.
    """
    if request.endpoint not in MINE:
        return None
    # The request's own connection, closed when the request ends. A
    # connection of its own here was never closed: two open files left
    # behind by every page of somebody's, which is most of them.
    connection = conn()
    who = _wanted_user()
    if who is not None and db.user_exists(connection, who):
        return None
    # One person, no password: there is nobody to choose between and nothing
    # to protect, so there is nothing to ask. Somebody alone at home should
    # not have to sign in to their own bench every morning, and a door that
    # asks a question with one answer teaches people to click past doors.
    people = db.users(connection)
    if len(people) == 1 and not db.has_password(connection, people[0]["id"]):
        return None
    return redirect(url_for("who_page", next=request.full_path.rstrip("?")))


@app.route("/who")
def who_page():
    """Who is at the controls. The door, and the only page that assumes
    nothing."""
    connection = conn()
    people = []
    for person in db.users(connection):
        people.append({
            "id": person["id"], "name": person["display_name"],
            "callsign": person["callsign"] or "",
            "locked": bool(db.has_password(connection, person["id"])),
        })
    return render_template("who.html", people=people,
                           where=request.args.get("next") or "/")


@app.route("/api/users/signout", methods=["POST"])
def api_users_signout():
    """Put the unit back to nobody: this browser forgets who it was, and the
    key that opened any sealed data goes with it."""
    response = jsonify({"ok": True})
    response.delete_cookie(USER_COOKIE, samesite="Lax")
    return _open_session(response, None, None)


def _wanted_user():
    """Who this browser said it was this session.  None means nobody yet.

    The current user rides in a cookie rather than on the server, so the unit
    in the shack and a phone on the sofa can be two different people at the
    same time.  It is not a credential and is not treated as one: an unknown
    or missing value simply falls back to the first user on the unit.
    """
    try:
        return int(request.cookies.get(USER_COOKIE, ""))
    except (TypeError, ValueError):
        return None


# The data key of a signed-in person, held in this process's memory against
# a token the browser carries, and nowhere else: a restart forgets every
# one, and the sealed data waits for its owner to sign in again. The token
# is not the user cookie - that one is a name tag, this one is proof the
# password was given, and it is HttpOnly so a script on the page never
# sees it.
KEY_COOKIE = "elmer_key"
_SESSIONS = {}


def _session_key(user_id):
    token = request.cookies.get(KEY_COOKIE)
    entry = _SESSIONS.get(token) if token else None
    return entry[1] if entry and entry[0] == user_id else None


def _open_session(response, user_id, key):
    """Hand this browser a token for the key, or take the token away."""
    import secrets
    old = request.cookies.get(KEY_COOKIE)
    if old:
        _SESSIONS.pop(old, None)
    if key is None:
        response.delete_cookie(KEY_COOKIE)
        return response
    token = secrets.token_urlsafe(24)
    _SESSIONS[token] = (user_id, key)
    response.set_cookie(KEY_COOKIE, token, max_age=COOKIE_YEARS, samesite="Lax", httponly=True)
    return response


def conn():
    if "db" not in g:
        g.db = db.connect(user_id=_wanted_user())
        try:
            g.db.data_key = _session_key(g.db.user_id)
        except Exception:
            g.db.data_key = None
    return g.db


@app.teardown_appcontext
def _close(_exc):
    handle = g.pop("db", None)
    if handle is not None:
        handle.close()


ICON_NAMES = ("icon.png", "icon.svg", "icon.jpg", "icon.webp")


@app.context_processor
def _icon():
    """Use static/icon.* as the favicon if one has been dropped in.

    The URL carries the file's modification time, because browsers cache a
    favicon harder than they cache anything else on the page - Firefox keeps
    one until its profile is cleared.  Without this, replacing the icon leaves
    the old one in the tab and looks like the change simply did not work.
    """
    static = Path(app.static_folder)
    for name in ICON_NAMES:
        icon = static / name
        if icon.exists():
            return {"icon_file": name, "icon_v": int(icon.stat().st_mtime)}
    return {"icon_file": None, "icon_v": 0}


@app.template_global()
def asset(filename):
    """A static URL that changes when the file does.

    Without this an update lands, the server restarts, and a page that has been
    open on a kiosk since before it carries on running the previous
    JavaScript - so a fixed fault stays fixed everywhere except the screen most
    likely to be looking at it. That is not a theoretical worry: the "locate me"
    fix was reported as still broken from a page that had been open since
    before it shipped, and the server log showed the request it should have
    made was never made at all.

    Stamped with the file's own modification time, the way the icon already
    was, so the browser fetches a new URL exactly when there is something new
    at it and keeps its cache the rest of the time.
    """
    url = url_for("static", filename=filename)
    try:
        stamp = int((Path(app.static_folder) / filename).stat().st_mtime)
    except OSError:
        return url
    return f"{url}?v={stamp}"


def _remember_private_names(connection=None):
    """Hand the log the names it must never print: every callsign an account
    holds and every place the unit has looked up or kept - see
    bugreport.held_names. Called on the first request and whenever one of
    them is saved; the log's patterns find the rest on their own."""
    try:
        if connection is None:
            with closing(db.connect()) as own:
                calls, places = bugreport.held_names(own)
        else:
            calls, places = bugreport.held_names(connection)
        logs.remember_callsign(*calls)
        logs.remember_private(*places)
    except (sqlite3.Error, OSError) as exc:
        log.warning("could not hand the log the unit's private names: %s", exc)


def _build():
    """Which build this process is running - a page compares it with the
    server's on every poll and reloads itself when they differ."""
    if not app.config.get("BUILD"):
        try:
            from . import bugreport
            stamp = bugreport.build_stamp().get("commit") or ""
        except Exception:
            stamp = ""
        # A checkout with no git still gets a token that changes per start.
        app.config["BUILD"] = stamp if stamp and stamp != "unknown" else str(int(time.time()))
    return app.config["BUILD"]


@app.context_processor
def _build_for_pages():
    return {"build": _build()}


@app.context_processor
def _clock_sources_for_pages():
    # What the station clock's pictures from outside would ask, for the
    # switch that turns them on to list before it is turned on.
    return {"clock_fetched": shackclock.FETCHED}


# One color a band, everywhere: the page head writes these out as CSS
# custom properties and as window.BAND_PALETTE, from palette.py, so that
# no stylesheet or script carries a copy of its own. Worked out once.
_BAND_PALETTE = bandplan.band_palette()
_ATTENTION = {"color": palette.ATTENTION, "rgb": palette.rgb(palette.ATTENTION)}
_PARK = {"color": palette.PARK, "rgb": palette.rgb(palette.PARK)}


@app.context_processor
def _band_palette_for_pages():
    return {"band_palette": _BAND_PALETTE, "attention": _ATTENTION, "park": _PARK}


@app.after_request
def _no_stale_pages(response):
    """Pages and answers are never to be served from a browser's cache.

    A phone joined a hall from a page Firefox had kept since the day before:
    the QR scanner handed it the address, the browser did not ask this unit
    for the page, and the person sat through an intermission on a screen
    that predated the intermission. The static files are versioned by their
    own change time and may be cached for ever; the pages that name them, and
    every JSON answer, may not be kept at all.
    """
    if request.path.startswith("/static/golf/") or request.path.startswith("/figure/"):
        # The pictures, the clips and the voice: the same bytes until an
        # update, fetched once by every phone and kept.
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response
    if request.path.startswith("/static/"):
        return response
    kind = (response.mimetype or "")
    if kind in ("text/html", "application/json"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# Set by ./elmer.py --kiosk.  Off means /api/quit does not exist at all.
app.config["KIOSK"] = False
app.config["KIOSK_TOKEN"] = None
app.config["WINDOW"] = False          # a window of ELMER's own, on Windows
# Raised by the updater: ./elmer.py reads it on the way out and re-execs
# instead of stopping.
app.config["RESTART"] = False


def _is_local(address):
    """True for a request that came from this machine itself."""
    try:
        return ipaddress.ip_address(address or "").is_loopback
    except ValueError:
        return False


@app.context_processor
def _units():
    """The operator's distance units, for any page that shows a distance."""
    try:
        chosen = db.get_profile(conn())["settings"].get("units")
    except Exception:
        chosen = None
    return {"units": units.system(chosen), "unit_systems": units.SYSTEMS}


@app.context_processor
def _shared():
    """Whether the unit is shared, for the Station dialog."""
    try:
        return {"unit_shared": db.shared(conn())}
    except Exception:
        return {"unit_shared": None}


_private_names_done = False


@app.before_request
def _private_names_once():
    """The first request hands the log the names it must never print."""
    global _private_names_done
    if not _private_names_done:
        _private_names_done = True
        _remember_private_names()


@app.before_request
def _note_activity():
    """A press at the table or in the net is somebody using the unit.

    Every answer, join, play and button at a table or in a hosted net is a
    POST under these two prefixes, and polling for state is a GET, so this
    one hook hears all of the first and none of the second. A table's
    once-a-second check-in with net control is not a person, and its round
    report is weighed in netcontrol, which knows a bot's answer from a
    person's. See activity.py.
    """
    if request.method != "POST":
        return None
    path = request.path
    from . import activity
    if path.startswith("/api/party/"):
        activity.touch("table")
    elif path.startswith("/api/net/") and path not in ("/api/net/checkin", "/api/net/report"):
        activity.touch("net")
    elif path.startswith("/api/cw/sked/"):
        activity.touch("air")
    elif path.startswith("/api/logbook/"):
        activity.touch("log")
    return None


@app.context_processor
def _classes():
    """The license classes, for the settings the gear opens.

    From bandplan rather than written out again in a template: a list that
    exists twice is a list that disagrees with itself eventually.
    """
    return {"license_classes": bandplan.CLASSES}


@app.context_processor
def _kiosk():
    """The Exit button, and only on the screen the server is running on.

    The token is what authorises the shutdown, so it is rendered only for a
    loopback request.  A phone or laptop browsing in over the network gets a
    page with no button and no token in it, and cannot stop the server.
    """
    # The window of ELMER's own on Windows (elmer/window.py) gets the same
    # button: it is the screen the server is running on just as the kiosk
    # is, and closing the window is not a button anybody can find.
    if not (app.config["KIOSK"] or app.config.get("WINDOW")) or not _is_local(request.remote_addr):
        return {"kiosk_token": None, "own_window": False}
    return {"kiosk_token": app.config["KIOSK_TOKEN"],
            "own_window": bool(app.config.get("WINDOW"))}


@app.context_processor
def _rest():
    """How many quiet minutes before the station clock comes up over this
    page by itself: on the unit's own screen only, over the pages it may
    cover (shackclock.may_cover), the operator's setting; 0 everywhere else.
    A phone browsing in never gets it - the clock is for the screen on the
    shelf, and a phone has its own idea of sleep."""
    if not app.config["KIOSK"] or not _is_local(request.remote_addr) \
            or not shackclock.may_cover(request.path):
        return {"rest_minutes": 0}
    try:
        settings = db.get_profile(conn())["settings"]
    except Exception:                              # never at the page's expense
        log.exception("station clock: the rest setting")
        return {"rest_minutes": 0}
    return {"rest_minutes": shackclock.rest_minutes(settings)}


@app.route("/api/clock/rest")
def api_clock_rest():
    """Asked by a page just before the station clock covers it: is the unit
    busy with something that is not this page - a game at a table, a net
    another table is playing? Then the clock waits. A GET, so the asking is
    not itself activity."""
    from . import activity
    # Fresh, not the few-second cache: it is asked once, just before a page
    # is covered, and a game that started a moment ago should stop it.
    return jsonify({"busy": activity.busy(fresh=True)})


@app.route("/api/window", methods=["GET", "POST"])
def api_window():
    """How the window of ELMER's own opens: where it was left, maximized,
    or a size. The person's own preference, kept with the unit's settings
    and read at every launch; local screen only, like the rest of what
    changes this machine."""
    from . import window
    if not _is_local(request.remote_addr):
        abort(403)
    connection = conn()
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        choice = window.start_choice(body.get("start"))
        db.unit_set(connection, window.START_SETTING, choice)
        log.info("window: opens %s from now on", choice)
    return jsonify({"start": db.unit_get(connection, window.START_SETTING, window.START_DEFAULT),
                    "own": bool(app.config.get("WINDOW")),
                    "remembered": window.remembered_bounds()})


@app.route("/favicon.ico")
def favicon():
    """The icon by the name every browser asks for on its own, and the
    Windows icon file the Start Menu shortcut points at."""
    return send_from_directory(app.static_folder, "elmer.ico",
                               mimetype="image/vnd.microsoft.icon", max_age=86400)


# --------------------------------------------------------------------------
# shared computations
# --------------------------------------------------------------------------

def pool_stats(pool, cards, trials=1500):
    per_q, per_sec, per_sub, overall = srs.pool_skills(pool, cards)
    ready = srs.readiness(pool, per_q, per_sec, trials=trials, seed=7)
    seen = sum(1 for c in cards.values() if c["seen"])
    due = len(srs.due_queue(pool, cards, limit=None))
    now = db.utcnow()
    due_now = 0
    for q in pool.questions:
        card = cards.get(q["id"])
        if card and card["seen"] and card["due"]:
            try:
                if datetime.fromisoformat(card["due"]) <= now:
                    due_now += 1
            except ValueError:
                pass
    return {
        "pool": pool, "per_question": per_q, "per_section": per_sec,
        "per_subelement": per_sub, "mastery": overall, "readiness": ready,
        "seen": seen, "unseen": len(pool.questions) - seen,
        "due_now": due_now, "queue_len": due,
        # Worked All Groups: what the screens show instead of a count of
        # what is due. A count of what is due is a pile; this only grows.
        "groups": srs.groups(pool, cards, now),
    }


def _style(connection, pool_id):
    """Keep or learn, for this pool - see gating.study_style."""
    return gating.study_style(pool_id, db.get_profile(connection)["settings"])


def _keeping(connection, pool_id):
    return _style(connection, pool_id)["style"] == "keep"


def _group_news(pool, before, after, section, keeping):
    """What an answer did to its question group, for the verdict: worked
    for the first time, or lit again after fading. None otherwise - a line
    on every answer is wallpaper."""
    now = db.utcnow()
    was = srs.group_state(pool, before, section, now, keeping)
    got = srs.group_state(pool, after, section, now, keeping)
    event = None
    if got["worked"] and not was["worked"]:
        event = "worked"
    elif was["worked"] and was["glow"] < 1.0 and got["glow"] >= 1.0:
        event = "relit"
    if not event:
        return None
    tally = srs.groups(pool, after, now, keeping)
    return {"event": event, "code": section, "title": pool.section_title(section),
            "worked": tally["worked"], "total": tally["total"]}


STANDING_REFRESH_EVERY = 20     # answers, between background recomputes


def standing_for(connection, pool, stats=None):
    """Recompute one pool's rank standing and cache it."""
    if stats is None:
        stats = pool_stats(pool, db.cards_for_pool(connection, pool.pool_id),
                           trials=800)
    answered = connection.execute(
        "SELECT COUNT(*) c FROM answer_log WHERE user_id = ? AND pool_id = ?",
        (connection.user_id, pool.pool_id)
    ).fetchone()["c"]
    figures = {
        "answered": answered,
        "coverage": stats["seen"] / max(1, len(pool.questions)),
        "mastery": stats["mastery"],
        "pass_probability": stats["readiness"]["pass_probability"],
    }
    standing = ranks.standing(
        pool, figures,
        exams.history(connection, pool.pool_id, limit=ranks.ELMER_RECENT),
        window=db.maintenance_window(connection, pool.pool_id,
                                     ranks.MAINTENANCE_WINDOW))
    cache = db.kv_get(connection, "standings", {}) or {}
    previous = cache.get(pool.pool_id, {}).get("step_name")
    cache[pool.pool_id] = standing
    db.kv_set(connection, "standings", cache)
    if previous and previous != standing["step_name"]:
        log.info("rank change: %s %s -> %s", pool.pool_id, previous,
                 standing["step_name"])
    return standing


def all_standings(connection, refresh=False):
    """Cached standings for every pool, in track order."""
    cache = db.kv_get(connection, "standings", {}) or {}
    out = []
    for pool_id, pool in load_pools().items():
        if refresh or pool_id not in cache:
            out.append(standing_for(connection, pool))
        else:
            out.append(cache[pool_id])
    return out


def qth_for(connection, profile):
    """Where the station is, ranked by what each source can vouch for.

    A receiver's fix beats the typed QTH - these Pis travel, and a mobile
    station's typed QTH is the stale one - and the typed QTH beats anything
    nobody vouches for: TowerWitch's broadcast when it says nothing of its
    fix, its last known or fallback position, a coarse browser guess, another
    ELMER relaying one of those (provenance.py). The typed square is not
    wasted when a fix is in: it is what the program runs on in a field with
    no GPS and no network, which is why it is asked for.

    A QTH entered as a bare grid square has no name to show, so the first
    time it is needed the coordinates are reverse-geocoded and the result
    stored. Failure is fine - the grid square still works on its own.

    The place returned carries "position": which source it is, its class
    and accuracy in words, and any other position heard that disagrees with
    it by more than their accuracies allow. TowerWitch falls back to
    Minneapolis when it has no receiver, and a station whose operator had
    set Pequot Lakes was being taken there - by a guard in this function
    that checked for a flag place() never carried, so it never fired.
    """
    saved = _saved_qth(connection, profile)
    if not gps.enabled(connection):
        return saved
    live = gps.place(connection)
    others = [o for o in gps.heard() if not live or (o.get("lat"), o.get("lon")) != (live.get("lat"), live.get("lon"))]
    chosen, account = provenance.choose(saved, live, others)
    if account is None:
        return saved
    from_saved = chosen is saved
    chosen = dict(chosen, position=account)
    # Near home the saved QTH has a name on it and the fix does not, so keep
    # the name and take the coordinates. Away from it, a grid square is the
    # honest label: nothing here can reverse-geocode a lay-by off-grid.
    if not from_saved and chosen.get("lat") is not None and saved.get("lat") is not None:
        km, _ = geo.great_circle(saved["lat"], saved["lon"], chosen["lat"], chosen["lon"])
        if km <= 10 and saved.get("short"):
            chosen.update(short=saved["short"], name=saved.get("name") or saved["short"])
    return chosen


def _qth_note(connection, profile):
    """What to say when there is no place to work from.

    There are two of those and they are not the same thing, and ELMER said
    the first one for both: "does not know where you are yet, set a QTH".
    For a sealed account that already has one, every word of that is wrong -
    the QTH is there, the program can see that it is there, and the advice
    sends the operator to type in again something it is holding. The right
    answer is on the saving side already and was never put on the reading
    side.
    """
    sealed = list(profile["settings"].get("sealed_fields") or [])
    if "location" in sealed and not getattr(connection, "data_key", None):
        return ("Your QTH is sealed with this account's password. Unlock the "
                "account from the menu in the corner and it comes back - "
                "nothing has been lost.")
    return ("ELMER does not know where you are yet. Set a QTH on the "
            "propagation page - a grid square is enough.")


def _unit_qth(connection):
    """The station's QTH, and whose it is when it is not the asker's own.

    A QTH is where the station is, and a station has one. This is asked
    over the LAN by the other programs on the bench - TowerWitch, when the
    laptop has no receiver and the puck is out in the vehicle - and they
    arrive as nobody in particular, so they were being answered from a
    profile that had never typed one in. Whoever on this unit has named the
    place, that is the place.

    Under the unit's own position-sharing switch, because "do not tell
    anything where I am" has to mean this too, and said out loud in
    `qth_from` rather than passed off as the asker's own.
    """
    saved = _saved_qth(connection, db.get_profile(connection))
    if saved.get("lat") is None and db.unit_get(connection, "share_position", "on") != "off":
        for other in db.users(connection):
            where = (other["settings"].get("location") or {})
            if where.get("lat") is not None:
                return where, other["display_name"]
    return saved, None


def _qth_block(saved, borrowed_from):
    """The QTH as the API hands it out, or None when there is not one."""
    if not saved or saved.get("lat") is None:
        return None
    return {"lat": saved["lat"], "lon": saved["lon"], "grid": saved.get("grid"),
            "short": saved.get("short") or saved.get("grid"),
            "qth_from": borrowed_from}


def _saved_qth(connection, profile):
    """The QTH somebody typed in, named once and remembered."""
    place = dict(profile["settings"].get("location") or {})
    if not place.get("lat") or place.get("short"):
        return place
    try:
        named = geocode.reverse(place["lat"], place["lon"])
    except Exception:
        named = None
    if not named:
        return place
    place["short"] = named["short"]
    place["name"] = named["name"]
    place.setdefault("kind", named.get("kind"))
    place.setdefault("grid", named["grid"])
    settings = profile["settings"]
    settings["location"] = place
    db.save_settings(connection, settings)
    logs.remember_private(place.get("short"), place.get("name"))
    log.info("named the saved QTH %s as %s", place.get("grid"), place["short"])
    return place


def _settle_pending_licenses(connection):
    """Read again a license that was asked for before its FCC file arrived.

    Entering a GMRS callsign starts that file downloading and answers at
    once - "the FCC's GMRS file is being fetched, look again in a few
    minutes" - which is sound advice the program could not take. The
    answer was kept as the record, and nothing ever went back for it once
    the file landed. On the machine that found this the file was read
    fifteen seconds later, six hundred thousand licenses of it, with the
    operator's own among them; the page went on saying "being fetched"
    until the call was typed in again.

    So a record still marked pending is looked up again as soon as the
    file it was waiting on is on the unit, and kept. Only then: without
    the file this would ask the FCC on every page load, and the answer
    would be the same one.

    A record that simply failed is settled the same way, and for the same
    reason. The Commission takes its own site down for maintenance in the
    small hours, and a callsign entered during one of those windows was
    written down as "no current FCC record" and left that way for good -
    so an operator holding an Extra went on being offered Technician
    because of a few minutes one night. Nothing here asks the network to
    settle one of those: the retry happens only where the answer can be
    read off the unit's own copy of the FCC file, which costs a local
    query and cannot fail the same way twice.
    """
    settings = db.get_profile(connection)["settings"]
    changed = False
    # A stored "no license" that a record has since contradicted is cleared
    # rather than left to be overridden on every read. It got there by a save
    # from another panel while the callsign was still being looked up - see
    # setup.js - and leaving it would go on showing the operator their own
    # word for something the Commission has on file.
    if str(settings.get("license_class") or "").strip().lower() in ("none", "no license"):
        if callsign.record_class(settings.get("license") or {}):
            settings.pop("license_class", None)
            settings.pop(callsign.SOURCE, None)
            changed = True
            log.info("license: cleared a stored 'no license' that the FCC record contradicts")
    for key in ("gmrs", "license", "commercial_license"):
        record = settings.get(key) or {}
        if record.get("found") or not record.get("callsign"):
            continue
        service = ((record.get("service") or "").lower()
                   or uls.service_of(callsign.normalise(record["callsign"])) or "")
        if record.get("pending"):
            if service and not uls.have(service):
                continue                  # still waiting; nothing to ask yet
        elif not (service and uls.have(service)):
            # A plain failure, and no local file to settle it from. Asking the
            # network here would be asking on every page load for an answer
            # that has already been given.
            continue
        fresh = callsign.lookup(record["callsign"])
        if fresh and fresh.get("found"):
            settings[key] = fresh
            changed = True
            log.info("license %s settled from the %s file: expires %s (%s)",
                     record["callsign"], service or "FCC", fresh.get("expires"),
                     (fresh.get("status") or {}).get("state"))
    if changed:
        db.save_settings(connection, settings)


def profile_block(connection):
    # Before anything is read out of the profile: a license that was still
    # being fetched when it was asked for has its answer by now.
    _settle_pending_licenses(connection)
    prof = db.public_profile(db.get_profile(connection))
    standings = all_standings(connection)
    tracks = ranks.overall(standings)
    answered = connection.execute(
        "SELECT COUNT(*) c FROM answer_log WHERE user_id = ?",
        (connection.user_id,)).fetchone()["c"]
    today_count = connection.execute(
        "SELECT COUNT(*) c FROM answer_log WHERE user_id = ? AND day = ?",
        (connection.user_id, db.today())
    ).fetchone()["c"]
    # The commercial pools - MROP, GROL, Ship Radar - are on the shelf but
    # off the shelf front unless a person asks: most people opening ELMER
    # are here for the amateur exams, and three more cards and a second
    # rank line were three more things to read past. A switch in the
    # Station panel; the pools' own pages answer either way.
    commercial = bool(prof["settings"].get("commercial"))
    if not commercial:
        tracks = {k: v for k, v in tracks.items() if k != "commercial"}
    return {"profile": prof, "standings": standings, "tracks": tracks, "commercial": commercial,
            "uls": uls.state(),
            "renew_url": callsign.RENEW_URL,
            # Handed to every page, because the offer belongs at the start of a
            # session rather than behind the account menu.
            "offer_password": db.should_offer_password(connection,
                                                       connection.user_id),
            "answered": answered, "today": today_count,
            "achievements": game.earned(connection),
            # The wall, not the whole list: a badge that is a joke about
            # somebody who went digging must not be printed as a hollow star
            # telling everybody else where to dig. See game.SECRET.
            "all_achievements": game.wall(game.earned(connection)),
            "rank_rules": {"current_days": ranks.CURRENT_DAYS,
                           "grace_days": ranks.GRACE_DAYS},
            "qth": qth_for(connection, prof),
            # The record, with its standing worked out today. The stored
            # record carries the status it had on the day it was fetched,
            # and a page that read that raw showed "2046 days" for ever and
            # never saw a license run out until somebody looked it up again.
            "license": _license_now(prof),
            # The license's standing, under a name of its own: this block is
            # also splatted into routes with **, and /progress already hands
            # its template a `standing` - the study rank - so the plain name
            # collided and the progress page died with "multiple values for
            # keyword argument 'standing'".
            "license_standing": prof.get("standing"),
            # The opening announcement: whether to key it at all, and the
            # name to key after DE. A supporter who asked to be named has
            # their own callsign read out with the program's, which is the
            # point of it - the room hears who keeps this going. Anybody who
            # would rather not be named is not, here as anywhere else.
            # A license class this unit cleared on an upgrade and has not
            # been given again. Shown until it is, because taking it in
            # silence was the mistake.
            "class_cleared": prof["settings"].get("license_class_cleared") or "",
            # The station's antenna, kept with the account, for every page
            # that draws or designs one (elmer.js stationAntenna).
            "station_antenna": prof["settings"].get("station_antenna"),
            "announce": {"on": prof["settings"].get("announce", True) is not False,
                         "de": cw.keyable(supporter.named_holder(connection))},
            # What class this station holds and whose word that is, handed to
            # every page: one answer, so a class shown on one screen cannot
            # disagree with the same class shown on another.
            "held": callsign.held(prof["settings"]),
            "gmrs": gmrs_license_for(connection, prof["settings"]) or {},
            # This person's own GMRS record, worked out as of today. `gmrs`
            # above may be somebody else's - a licensee on this unit who has
            # marked them as family - and the Station panel is asking about
            # the box it sits under, which is theirs. Read straight off
            # profile.settings it would carry the day count it had when the
            # call was first typed in, which is the thing that was wrong.
            "gmrs_own": callsign.refresh_status(prof["settings"].get("gmrs")) or {},
            "gmrs_covers": prof["settings"].get("gmrs_covers") or [],
            "others_here": [{"id": p["id"], "name": p["display_name"]}
                            for p in db.users(connection) if p["id"] != connection.user_id],
            # Worked out as of today, like the GMRS one: most are for life,
            # but the GMDSS licenses have dates, and a stored day count goes
            # stale the day it is written.
            "commercial_license": callsign.refresh_status(prof["settings"].get("commercial_license")) or {}}


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------

def greeting():
    hour = datetime.now().hour
    return "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"


def warm(log_it=True):
    """Do the dashboard's expensive reading before anybody asks for it.

    On a cold Pi the first page is the slow one: a megabyte of pool JSON comes
    off the card, six tables of cards come out of SQLite, the templates are
    compiled, and only then does anything appear. Every bit of that is cached
    afterwards, which is why the second visit is instant and the first one
    feels broken.

    In kiosk mode there is a gap of a second or two between the server binding
    and the browser asking for a page, and this is work that fits in it. It is
    read-only and it is allowed to fail: a warm-up that raises must never be
    the reason the unit does not start.
    """
    started = time.perf_counter()
    try:
        pools = load_pools()
        for name in ("base.html", "home.html"):
            app.jinja_env.get_template(name)
        connection = db.connect()
        try:
            for pool_id, pool in pools.items():
                cards = db.cards_for_pool(connection, pool_id)
                # One pool's worth of the readiness simulation, to bring the
                # code and the card rows into memory. The other five are the
                # same work on warm caches by the time anybody looks.
                pool_stats(pool, cards, trials=60)
        finally:
            connection.close()
    except Exception as exc:                          # pragma: no cover
        log.debug("warm-up skipped: %s", exc)
        return
    if log_it:
        log.info("warmed up in %.1fs", time.perf_counter() - started)


def prefetch_sky(log_it=True):
    """Fetch the sky once at start, so the first page that asks has it.

    The ionosonde network and the space-weather feed are the two things a
    fresh unit knows nothing about until somebody opens a page that asks,
    and the Lab used to open on a textbook layer - 300 km, foF2 of 8 - with a
    button to fetch the real one. The measurement is the honest starting
    point, so it is fetched at start, in the background, and cached where
    every page reads it. Network is allowed to be absent; a prefetch that
    fails is a debug line, not a fault, and the pages fall back as before.
    """
    started = time.perf_counter()
    try:
        connection = db.connect()
        try:
            loc = (db.get_profile(connection)["settings"].get("location") or {})
        finally:
            connection.close()
        found = ionosonde.stations()
        snap = propagation.snapshot(lat=loc.get("lat"), lon=loc.get("lon"))
        if log_it:
            near = ionosonde.nearest(loc["lat"], loc["lon"]) if found and loc.get("lat") is not None else None
            log.info("sky at start: %s sondes reporting%s; %s in %.1fs",
                     len(found) if found else "no",
                     (f", nearest {near['name']} {near['distance_km']} km - hmF2 {near['hmf2']} km, "
                      f"foF2 {near['fof2']} MHz" if near else ""),
                     (f"MUF {snap.get('muf')} ({snap.get('muf_source')})" if snap.get("ok")
                      else "space weather not reachable"),
                     time.perf_counter() - started)
    except Exception as exc:                          # pragma: no cover
        log.debug("sky prefetch skipped: %s", exc)
    # And the local coordinator's band plan for wherever the QTH is, on
    # the same bargain: fetched now while there is a network, cached for a
    # month, and the band plan page opens on it rather than on a link.
    try:
        state = regional.state_for(loc)
        if state and regional.readable(state):
            plan = regional.plan(state)
            if log_it and plan:
                log.info("regional plan at start: %s for %s, %d segments%s", plan.get("short"), state,
                         plan.get("segments", 0), " (cached)" if plan.get("cached") else "")
    except Exception as exc:                          # pragma: no cover
        log.debug("regional prefetch skipped: %s", exc)


@app.route("/")
def home():
    connection = conn()
    pools = load_pools()
    cards = {pid: db.cards_for_pool(connection, pid) for pid in pools}
    allowed, gate_state = _open_pools(connection)
    summary = []
    for pid, pool in pools.items():
        stats = pool_stats(pool, cards[pid], trials=600)
        standing_for(connection, pool, stats)
        summary.append({
            "pool": pool, "open": pid in allowed,
            # Only the amateur ladder has a tournament difficulty; the
            # commercial pools are not part of the class-versus-class game.
            "tournament": POOL_DIFFICULTY.get(pid),
            "closed_why": gating.why_closed(pid, gate_state),
            "mastery": stats["mastery"],
            "readiness": stats["readiness"], "seen": stats["seen"],
            "due_now": stats["due_now"], "total": len(pool.questions),
            "groups": stats["groups"],
        })
    connection.commit()
    profile = db.get_profile(connection)
    # Somebody with no license on record whose own evidence says they would
    # pass is told so, and told what the day involves. Never raised at the
    # dashboard's expense: a panel that cannot be built is a panel that is
    # not shown. See ticket.py.
    try:
        go_and_sit = ticket.call_to_action(profile["settings"],
                                           all_standings(connection))
    except Exception:
        log.exception("readiness panel")
        go_and_sit = None
    answered = connection.execute(
        "SELECT COUNT(*) c FROM answer_log").fetchone()["c"]
    first_run = {
        "show": answered == 0,
        "callsign": bool(profile["callsign"]),
        "qth": bool((profile["settings"].get("location") or {}).get("lat")),
    }
    return render_template("home.html", summary=summary, greeting=greeting(),
                           first_run=first_run, go_and_sit=go_and_sit,
                           # Whether the Commission's amateur file is still on
                           # its way, so a first run can show the tour rather
                           # than an empty wait. See uls.progress.
                           fcc_file=uls.state().get("amateur") or {},
                           # The button to the other dashboard: grayed when
                           # TowerWitch is not on this unit, or this is not
                           # the unit's own screen - a desktop program is
                           # not started from across the network.
                           towerwitch=towerwitch.status(),
                           local=_is_local(request.remote_addr),
                           **profile_block(connection))


@app.route("/api/towerwitch/open", methods=["POST"])
def api_towerwitch_open():
    """Start TowerWitch on this unit's screen, when pressed there."""
    if not _is_local(request.remote_addr):
        abort(403)
    state = towerwitch.status()
    if not state["installed"]:
        return jsonify({"ok": False, "said": "TowerWitch is not on this unit"}), 404
    if state["running"]:
        return jsonify({"ok": True, "said": "TowerWitch is already running on this unit"})
    ok, said = towerwitch.launch(state["path"])
    log.info("towerwitch: %s - %s", "started" if ok else "not started", said)
    return jsonify({"ok": ok, "said": said})


@app.route("/study/<pool_id>")
def study(pool_id):
    pool = _studyable_or_403(conn(), pool_id)
    mode = request.args.get("mode", "drill")
    if mode not in MODES:
        mode = "drill"
    section = request.args.get("section")
    # How many questions are waiting because they were got wrong. The promise
    # this program is built on is that it knows what you do not and drills you
    # on that, and until now the only way to find out how much of that there
    # was, was to press Lapses and count. A number on the button is the list
    # existing where somebody can see it.
    waiting = sum(1 for c in db.cards_for_pool(conn(), pool.pool_id).values()
                  if srs.missed_last(c))
    return render_template("study.html", pool=pool, mode=mode, section=section,
                           style=_style(conn(), pool.pool_id),
                           section_title=pool.section_title(section) if section else None,
                           needs_review=waiting,
                           # The page opens on the run ladder as it stands,
                           # not on noughts: somebody coming back to a pool
                           # they have taken to eight should see the eight.
                           ladder=runladder.view(conn(), pool.pool_id),
                           **profile_block(conn()))


@app.route("/exam/<pool_id>")
def exam_page(pool_id):
    pool = _pool_or_404(pool_id)
    return render_template("exam.html", pool=pool,
                           pace=exams.PACE_MINUTES.get(pool_id, 60),
                           **profile_block(conn()))


@app.route("/progress/<pool_id>")
def progress(pool_id):
    pool = _pool_or_404(pool_id)
    connection = conn()
    cards = db.cards_for_pool(connection, pool_id)
    stats = pool_stats(pool, cards, trials=4000)
    standing = standing_for(connection, pool, stats)
    connection.commit()

    subs = []
    for sub in pool.subelements:
        code = sub["code"]
        sections = [s for s in pool.sections if s["subelement"] == code]
        subs.append({
            "code": code, "title": sub["title"],
            "exam_questions": sub["exam_questions"],
            "mastery": stats["per_subelement"].get(code, 0.0),
            "sections": [{
                "code": s["code"], "title": s["title"],
                "mastery": stats["per_section"].get(s["code"], 0.0),
                "count": len(pool.by_section.get(s["code"], [])),
                "seen": sum(1 for q in pool.by_section.get(s["code"], [])
                            if cards.get(q["id"], {}).get("seen")),
            } for s in sections],
        })
    weakest = sorted(
        ({"code": s["code"], "title": s["title"],
          "mastery": stats["per_section"].get(s["code"], 0.0),
          "subelement": s["subelement"]} for s in pool.sections),
        key=lambda s: s["mastery"],
    )[:8]

    daily = connection.execute(
        "SELECT day, COUNT(*) n, SUM(correct) AS n_right FROM answer_log "
        "WHERE pool_id = ? GROUP BY day ORDER BY day DESC LIMIT 30", (pool_id,)
    ).fetchall()
    return render_template(
        "progress.html", pool=pool, stats=stats, subs=subs, weakest=weakest,
        exams=exams.history(connection, pool_id), standing=standing,
        daily=[dict(r) for r in reversed(daily)], **profile_block(connection))


@app.route("/browse/<pool_id>")
def browse(pool_id):
    pool = _pool_or_404(pool_id)
    connection = conn()
    cards = db.cards_for_pool(connection, pool_id)
    section = request.args.get("section") or pool.section_order[0]
    questions = []
    for q in pool.by_section.get(section, []):
        card = cards.get(q["id"])
        questions.append({
            "q": q, "card": card,
            "skill": srs.skill(card) if card else None,
            "figure": pool.figure_url(q),
        })
    per_q, per_sec, _, _ = srs.pool_skills(pool, cards)
    return render_template("browse.html", pool=pool, section=section,
                           questions=questions, per_section=per_sec,
                           **profile_block(connection))


@app.route("/propagation")
def propagation_page():
    connection = conn()
    prof = db.get_profile(connection)
    loc = prof["settings"].get("location") or {}
    return render_template("propagation.html", location=loc,
                           indicators=propagation.INDICATORS,
                           **profile_block(connection))


@app.route("/eme")
def eme_page():
    """The moon, for moonbounce: where its window falls on the Earth."""
    connection = conn()
    prof = db.get_profile(connection)
    return render_template("eme.html", location=prof["settings"].get("location") or {},
                           **profile_block(connection))


@app.route("/api/eme")
def api_eme():
    """Everything the EME page paints, worked out from a clock and the QTH:
    the outlook now, the moon's track through the next day (so the map can
    be scrubbed without asking again), and - given a far end - the common
    window with it. Nothing here is fetched; the page works in a shack with
    no network the same as anywhere."""
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    if place.get("lat") is None:
        return jsonify({"located": False, "track": celestial.moon_track(hours=24, step_minutes=15),
                        "meteors": celestial.meteor_outlook()})
    lat, lon = float(place["lat"]), float(place["lon"])
    out = {"located": True, "qth": place.get("short") or place.get("grid") or "",
           "lat": lat, "lon": lon,
           "moon": celestial.eme_outlook(lat, lon),
           "track": celestial.moon_track(hours=24, step_minutes=15),
           "meteors": celestial.meteor_outlook()}
    try:
        lat2, lon2 = float(request.args["lat2"]), float(request.args["lon2"])
    except (KeyError, ValueError):
        lat2 = lon2 = None
    if lat2 is not None and -90 <= lat2 <= 90 and -180 <= lon2 <= 180:
        spans = celestial.common_window(lat, lon, lat2, lon2, hours=24)
        out["far"] = {"lat": lat2, "lon": lon2,
                      "altitude": round(celestial.moon_altitude_azimuth(lat2, lon2, datetime.now(timezone.utc))[0], 1),
                      "windows": [[a.isoformat(timespec="minutes"), b.isoformat(timespec="minutes")]
                                  for a, b in spans]}
    return jsonify(out)


@app.route("/clock")
def clock_page():
    """The station clock: the shack at a glance, for a screen nobody is at.
    Its own page, with no top bar, because it is read from across a room."""
    connection = conn()
    profile = db.get_profile(connection)
    settings = profile["settings"]
    held = _class_held() or "none"
    # The amateur bands this class may transmit on, so the clock can dim the
    # rest. With no class on the record nothing is dimmed: the clock is not
    # the place to tell anybody what is not theirs.
    on = shackclock.switches(settings)
    return render_template("clock.html", clock24=bool(settings.get("clock24")),
                           local_first=on["clock_local_first"], night=on["clock_night"],
                           eme=on["clock_eme"], fetch=on["clock_fetch"], drap=on["clock_drap"],
                           band_spots=on["clock_band_spots"], alert_tone=on["clock_alert_tone"],
                           movement=on["clock_movement"], shift=on["clock_shift"],
                           night_hours=shackclock.night_hours(settings), reach_band=shackclock.reach_band(settings),
                           centers=shackclock.centers(settings),
                           station_antenna=settings.get("station_antenna"),
                           screens={k[6:]: on["clock_" + k[6:]] for k in shackclock.TURN_SCREENS},
                           panels={k[6:]: on["clock_" + k[6:]] for k in shackclock.PANELS},
                           license_class=held, permitted=shackclock.permitted(held),
                           callsign=(profile.get("callsign") or "").strip().upper(),
                           d_layer_dip=round(propagation.D_LAYER_DIP, 3),
                           unit=units.short(settings.get("units")),
                           unit_name=settings.get("units") or units.DEFAULT,
                           beacons=shackclock.BEACONS, beacon_khz=shackclock.BEACON_KHZ)


@app.route("/clock/guide")
def clock_guide_page():
    """The Station clock page: everything on the clock, a topic at a time,
    each with a picture of it, what it shows and why a station cares, its
    switches, and the page in ELMER that goes deeper.

    Scott, 2026-12-02: the settings had grown into a list under the gear that
    meant little to somebody new to the hobby. Each part of the clock has a
    natural home, and a place that explains the screen part by part is where
    its switches belong. The gear keeps only when the clock comes up."""
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    # Part 97's own reason for the earthquakes topic, quoted from the copy ELMER ships.
    rule = explain.part97().get("97.403") or {}
    # The log's line, which was a panel on the clock until the alerts took
    # its place (Scott, 2026-12-06).
    glance = logbook.glance(connection, datetime.now(timezone.utc))
    return render_template("clock_guide.html", on=shackclock.switches(settings),
                           rest=settings.get("rest_minutes", shackclock.REST_MINUTES),
                           rest_choices=shackclock.REST_CHOICES,
                           night_hours=shackclock.night_hours(settings), night_choices=shackclock.NIGHT_HOURS,
                           nwr_mine=settings.get("clock_nwr", ""),
                           partner=settings.get("clock_eme_partner", ""),
                           centered=bool(shackclock.centers(settings)),
                           rule_97_403=rule.get("paragraphs") or [], rule_97_403_title=rule.get("title") or "",
                           quake_far_mag=quakes.FAR_MAG, quake_past_mi=int(round(quakes.PAST_KM / quakes.KM_MI, -1)),
                           quake_unmapped_mi=quakes.UNMAPPED_MI, quake_small_mi=quakes.SMALL_MI,
                           quake_small_hours=quakes.SMALL_HOURS, volcano_near_mi=volcanoes.NEAR_MI,
                           volcano_fresh_days=volcanoes.FRESH_DAYS,
                           log_glance=glance, alert_severe=alerts.SEVERE,
                           **profile_block(connection))


@app.route("/api/clock")
def api_clock():
    """Everything on the station clock but the bands: the sun and the moon,
    the sky, the spots rated from here, the beacons and the log.

    Nothing is fetched to answer it. The sun, the moon and the beacons are a
    clock and arithmetic; the sky is the snapshot every page reads, which
    renews itself behind the page when it is old, as it does for the
    dashboard; the spots are the sample the unit takes anyway. And it awards
    nothing: the Propagation page's medal is for somebody looking at the
    sky, and a screen nobody is at is not that."""
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile) or {}
    now = datetime.now(timezone.utc)
    sun, moon = celestial.sun_position(now), celestial.moon_position(now)

    def east(gha):
        return round(((-gha + 180.0) % 360.0) - 180.0, 2)

    out = {"now": now.isoformat(timespec="seconds"), "located": place.get("lat") is not None,
           "sun": {"lat": round(sun["dec"], 2), "lon": east(sun["gha"])},
           "moon": {"lat": round(moon["dec"], 2), "lon": east(moon["gha"]),
                    "phase": celestial.moon_phase(now)},
           "meteors": celestial.meteor_outlook(now),
           "beacons": shackclock.beacons_at(now),
           # The band the reach screen draws, so one picked on the Band Plan
           # from another screen reaches the clock within the minute.
           "reach_band": shackclock.reach_band(profile["settings"]),
           # and the antenna it is drawn for, which may change elsewhere too
           "station_antenna": profile["settings"].get("station_antenna")}
    lat = lon = None
    if out["located"]:
        lat, lon = float(place["lat"]), float(place["lon"])
        out.update(qth=place.get("short") or place.get("grid") or "", grid=place.get("grid") or "",
                   lat=lat, lon=lon)
        ground = celestial.rise_set(lat, lon, now)
        d_layer = celestial.rise_set(lat, lon, now, altitude=-propagation.D_LAYER_DIP)
        out["sun"].update({
            "rise": ground["rise"].isoformat() if ground["rise"] else None,
            "set": ground["set"].isoformat() if ground["set"] else None,
            "up_all_day": ground["up_all_window"], "down_all_day": ground["down_all_window"],
            "d_layer_rise": d_layer["rise"].isoformat() if d_layer["rise"] else None,
            "d_layer_set": d_layer["set"].isoformat() if d_layer["set"] else None,
            "altitude": round(celestial.altitude(lat, lon, now, sun=sun), 1)})
        try:
            eme = celestial.eme_outlook(lat, lon)
            out["moon"].update({k: eme.get(k) for k in ("altitude", "up", "rise", "set", "verdict")})
        except Exception:                          # never at the clock's expense
            log.exception("station clock: the moon")
    snap = propagation.snapshot(lat=lat, lon=lon)
    out["sky"] = {k: snap.get(k) for k in (
        "ok", "error", "sfi", "sunspots", "k_index", "a_index", "xray", "solar_wind", "aurora",
        "geomag", "noise", "verdict", "fetched", "updated", "stale", "age_minutes", "muf",
        "refreshing", "failing_since", "tried", "try_error",
        "muf_source", "regime")}
    # The aurora's edge for the Kp in hand, NOAA's rule of thumb, for the map.
    out["aurora"] = nightsky.aurora(snap.get("k_index")) if snap.get("ok") else None
    if out["located"]:
        try:
            out["moon_view"] = nightsky.moon_view(lat, lon, now)
            out["moon_view"]["distance"] = round(units.from_km(out["moon_view"]["distance_km"],
                                                               profile["settings"].get("units")))
        except Exception:                          # never at the clock's expense
            log.exception("station clock: the moon as it looks")
    live = spotlog.live()
    settings = profile["settings"]
    rated = shackclock.spots_from_here(live.get("spots"), lat, lon, snap, limit=12)
    for row in rated:
        if row.get("km") is not None:
            row["distance"] = round(units.from_km(row["km"], settings.get("units")))
    out["spots"] = {"as_of": live.get("as_of"), "stale": live.get("stale"), "rows": rated,
                    "count": len(live.get("spots") or [])}
    if settings.get("clock_band_spots"):
        # Spots per band, beside each band: the POTA sample above, and what
        # WSJT-X on this unit has decoded. The listener's own list is asked
        # for its half hour, as the reach map asks, and cut to fifteen
        # minutes in per_band: asking it for less would drop what the map keeps.
        hearer = wsjtx.listener()
        out["per_band"] = shackclock.per_band(live.get("spots"), hearer.heard.recent(),
                                              hearer.state.get("last_packet"))
    if settings.get("clock_eme") and out["located"]:
        try:
            out["eme"] = shackclock.eme_view(lat, lon, settings.get("clock_eme_partner"), now)
            if out["eme"].get("partner"):
                out["eme"]["partner"]["distance"] = round(units.from_km(out["eme"]["partner"]["km"],
                                                                        settings.get("units")))
        except Exception:                          # never at the clock's expense
            log.exception("station clock: the moon for EME")
    if out.get("moon_view"):
        out["moon_view"]["show"] = shackclock.moon_screen(out.get("moon"), out.get("eme"), now)
    return jsonify(out)


@app.route("/api/clock/drap")
def api_clock_drap():
    """HF absorption now, NOAA SWPC's D-RAP, for the station clock - only
    when the operator has switched on both the clock's pictures from outside
    and its HF absorption screen, which is off as it comes: a teaching
    picture, not one for every day. Asked of NOAA at most once in ten
    minutes (drap.current); with either switch off, nothing is asked of
    anybody."""
    connection = conn()
    profile = db.get_profile(connection)
    if not profile["settings"].get("clock_fetch") or not profile["settings"].get("clock_drap"):
        return jsonify({"on": False})
    out = drap.current()
    out["on"] = True
    place = qth_for(connection, profile) or {}
    if out.get("ok") and place.get("lat") is not None:
        out["here"] = drap.at(out, float(place["lat"]), float(place["lon"]))
    return jsonify(out)


def _clock_place(connection, profile):
    """The QTH for the clock's weather, as (lat, lon), or None."""
    place = qth_for(connection, profile) or {}
    if place.get("lat") is None:
        return None
    return float(place["lat"]), float(place["lon"])


@app.route("/api/clock/radar")
def api_clock_radar():
    """Weather radar round the QTH, from NOAA's nowCOAST, for the station
    clock - only when the operator has switched on the clock's pictures from
    outside. The region's whole picture is asked for, never the QTH, at most
    once in ten minutes (radar.current), and the view round the QTH is cut
    here; the picture itself is /api/clock/radar.png. With the movement on
    and the radar screen too, `frames` are the times held to play, oldest
    first, each a picture from /api/clock/radar.png?time=, and `filling`
    while more are on their way."""
    connection = conn()
    profile = db.get_profile(connection)
    if not profile["settings"].get("clock_fetch"):
        return jsonify({"on": False})
    here = _clock_place(connection, profile)
    region = radar.region_for(*here) if here else None
    if region is None:
        return jsonify({"on": True, "covered": False, "located": here is not None})
    on = shackclock.switches(profile["settings"])
    moving = on["clock_movement"] and on["clock_radar"]
    out = radar.current(region, movement=moving)
    out.update(on=True, covered=True, region=region["name"])
    if moving:
        out["frames"], out["filling"] = radar.frames(region), radar.filling(region)
    if out["ok"]:
        try:
            v = radar.view(region, here[0], here[1], out["time"])
        except Exception:
            log.exception("Radar: the view round the QTH could not be cut")
            out["ok"] = False
        else:
            out.update({k: v[k] for k in ("west", "east", "south", "north", "echoes", "nearest")})
            out["wet"] = v["nearest"] is not None
            out["lat"], out["lon"] = here
    return jsonify(out)


@app.route("/api/clock/lightning")
def api_clock_lightning():
    """Lightning round the QTH in the last fifteen minutes, NOAA OPC's
    strike density of Vaisala's networks from nowCOAST, for the station
    clock - only when the operator has switched on the clock's pictures
    from outside. The radar's region is asked for, never the QTH, at most
    every five minutes (lightning.current); the strikes in the radar's view
    and the nearest are found here."""
    connection = conn()
    profile = db.get_profile(connection)
    if not profile["settings"].get("clock_fetch"):
        return jsonify({"on": False})
    here = _clock_place(connection, profile)
    region = radar.region_for(*here) if here else None
    if region is None:
        return jsonify({"on": True, "covered": False, "located": here is not None})
    out = lightning.current(region)
    out.update(on=True, covered=True, near_mi=lightning.LIGHTNING_NEAR_MI)
    if out["ok"]:
        try:
            out.update(lightning.near(region, out["time"], here[0], here[1]))
        except Exception:
            log.exception("Lightning: the strikes round the QTH could not be found")
            out["ok"] = False
    return jsonify(out)


@app.route("/api/clock/radar.png")
def api_clock_radar_png():
    """The radar round the QTH, cut from the region's picture last asked
    for, or with ?time= from a past one held for the movement. Nothing is
    asked of nowCOAST here."""
    connection = conn()
    profile = db.get_profile(connection)
    here = _clock_place(connection, profile)
    region = radar.region_for(*here) if here else None
    if not profile["settings"].get("clock_fetch") or region is None:
        return ("", 404)
    when = request.args.get("time") or radar.held(region)
    if not when or (request.args.get("time") and when not in radar.frames(region)):
        return ("", 404)
    response = app.response_class(radar.view(region, here[0], here[1], when)["png"], mimetype="image/png")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/clock/aurora")
def api_clock_aurora():
    """NOAA SWPC's OVATION aurora forecast for the station clock's map, in
    place of the K index's rule of thumb - only when the operator has
    switched on the clock's pictures from outside. The whole world's is
    asked for, at most every thirty minutes (ovation.current); its layer is
    /api/clock/aurora.png, and the chance at the QTH is read here."""
    connection = conn()
    profile = db.get_profile(connection)
    if not profile["settings"].get("clock_fetch"):
        return jsonify({"on": False})
    out = ovation.current()
    out["on"] = True
    here = _clock_place(connection, profile)
    if out["ok"] and here:
        out["here"] = ovation.at(ovation._load()["data"], *here)
    return jsonify(out)


@app.route("/api/clock/aurora.png")
def api_clock_aurora_png():
    """The held OVATION forecast as a layer for the map. Nothing is asked
    of NOAA here."""
    profile = db.get_profile(conn())
    if not profile["settings"].get("clock_fetch") or not ovation._load()["data"]:
        return ("", 404)
    response = app.response_class(ovation.layer(), mimetype="image/png")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/clock/clouds")
def api_clock_clouds():
    """Cloud cover over the whole world, NOAA's global infrared mosaic from
    nowCOAST, for the station clock - only when the operator has switched
    on the clock's pictures from outside, and not the cloud screen off. The
    whole world is asked for, at most every twenty minutes and the picture
    only when there is a newer one (clouds.current); the layer the clock
    lays on its map is /api/clock/clouds.png. With the movement on, `frames`
    are the times held to play, oldest first, each a layer from
    /api/clock/clouds.png?time=, and `filling` while more are on their way."""
    settings = db.get_profile(conn())["settings"]
    on = shackclock.switches(settings)
    if not settings.get("clock_fetch") or not on["clock_clouds"]:
        return jsonify({"on": False})
    out = clouds.current(movement=on["clock_movement"])
    out["on"] = True
    if on["clock_movement"]:
        out["frames"], out["filling"] = clouds.frames(), clouds.filling()
    return jsonify(out)


@app.route("/api/clock/clouds.png")
def api_clock_clouds_png():
    """The held mosaic as a layer of cloud, made on the unit, or with ?time=
    a past one held for the movement. Nothing is asked of nowCOAST here."""
    profile = db.get_profile(conn())
    when = request.args.get("time") or clouds.held()
    if not profile["settings"].get("clock_fetch") or not when:
        return ("", 404)
    if request.args.get("time") and when not in clouds.frames():
        return ("", 404)
    response = app.response_class(clouds.layer(when), mimetype="image/png")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/api/clock/warnings")
def api_clock_warnings():
    """The weather warnings a NOAA Weather Radio at the QTH would sound, for
    a line in the station clock's sky panel - only when the operator has
    switched on the clock's pictures from outside. The transmitter is chosen
    here from the QTH and NOAA's list (nwr.choose: the operator's own while
    in reach, else the nearest in service); the NWS is asked for the alerts
    of its counties' states only (wxalerts.current), at most every two
    minutes, and they are matched to the transmitter's counties and the QTH
    here. Once a month the transmitter list itself is read again."""
    connection = conn()
    return jsonify(_clock_warnings(connection, db.get_profile(connection)))


def _clock_warnings(connection, profile):
    """The weather warnings for the clock, as /api/clock/warnings gives them
    (and the alerts panel uses them)."""
    settings = profile["settings"]
    if not settings.get("clock_fetch"):
        return {"on": False}
    here = _clock_place(connection, profile)
    tx = nwr.choose(here[0], here[1], settings.get("clock_nwr") or None) if here else None
    if tx is None:
        return {"on": True, "covered": False, "located": here is not None}
    try:
        nwr.refresh()
    except Exception:
        log.exception("NOAA Weather Radio: reading the transmitter list again")
    covers = nwr.counties(tx["call"])
    got = wxalerts.current({c["st"] for c in covers})
    out = {"on": True, "covered": True, "ok": got["ok"], "error": got["error"],
           "failing_since": got["failing_since"], "age_minutes": got.get("age_minutes"),
           "tx": {k: tx[k] for k in ("call", "site", "freq", "mi", "bearing", "status", "chosen")},
           "alerts": [{k: a[k] for k in ("event", "severity", "headline", "what", "onset", "ends", "over", "sender", "polygon",
                                                 "ugc")}
                      for a in wxalerts.watched(got["alerts"], [c["same"] for c in covers], here[0], here[1])]}
    return out


@app.route("/api/clock/quakes")
def api_clock_quakes():
    """Earthquakes for the station clock, from the USGS - only when the
    operator has switched on the clock's pictures from outside and its
    quakes. The whole world's are asked, never the QTH (quakes.current);
    which shake the QTH, by the USGS's own ShakeMap, and which bands carry
    the path to a far one or past the edge of a near one's shaking, are
    worked out here (quakes.view)."""
    connection = conn()
    return jsonify(_clock_quakes(connection, db.get_profile(connection)))


def _clock_snap(here):
    return propagation.snapshot(lat=here[0], lon=here[1]) if here else None


def _clock_quakes(connection, profile, here=False, snap=None):
    """The earthquakes for the clock, as /api/clock/quakes gives them."""
    settings = profile["settings"]
    on = shackclock.switches(settings)
    if not on["clock_fetch"] or not on["clock_quakes"]:
        return {"on": False}
    here = _clock_place(connection, profile) if here is False else here
    got = quakes.current()
    lat, lon = here if here else (None, None)
    snap = snap if snap is not None else _clock_snap(here)
    out = quakes.view(got, lat, lon, snap, unit=settings.get("units"), station=settings.get("station_antenna"))
    out.update(on=True, ok=got["ok"], located=here is not None, error=got["error"],
               failing_since=got["failing_since"], age_minutes=got.get("age_minutes"))
    return out


@app.route("/api/clock/volcanoes")
def api_clock_volcanoes():
    """The US volcanoes the USGS has raised above normal, for the station
    clock - only with its pictures from outside and its volcanoes both
    switched on. The whole list is asked, never the QTH; distances, and
    the band that carries the path to one at WATCH or ORANGE and up, are
    worked out here (volcanoes.view)."""
    connection = conn()
    return jsonify(_clock_volcanoes(connection, db.get_profile(connection)))


def _clock_volcanoes(connection, profile, here=False, snap=None):
    """The volcanoes for the clock, as /api/clock/volcanoes gives them."""
    settings = profile["settings"]
    on = shackclock.switches(settings)
    if not on["clock_fetch"] or not on["clock_volcanoes"]:
        return {"on": False}
    here = _clock_place(connection, profile) if here is False else here
    got = volcanoes.current()
    lat, lon = here if here else (None, None)
    snap = snap if snap is not None else _clock_snap(here)
    out = volcanoes.view(got, lat, lon, snap, unit=settings.get("units"), station=settings.get("station_antenna"))
    out.update(on=True, ok=got["ok"], located=here is not None, error=got["error"],
               failing_since=got["failing_since"], age_minutes=got.get("age_minutes"))
    return out


def _clock_tsunamis(connection, profile, here):
    """The tsunami events standing, for the alerts panel (tsunamis.py)."""
    on = shackclock.switches(profile["settings"])
    if not on["clock_fetch"] or not on["clock_tsunamis"]:
        return {"on": False}
    got = tsunamis.current()
    out = tsunamis.view(got, *(here if here else (None, None)))
    out.update(on=True, ok=got["ok"], error=got["error"], failing_since=got["failing_since"],
               age_minutes=got.get("age_minutes"))
    return out


def _clock_cyclones(connection, profile, here):
    """The named storms, for the alerts panel (cyclones.py)."""
    on = shackclock.switches(profile["settings"])
    if not on["clock_fetch"] or not on["clock_cyclones"]:
        return {"on": False}
    got = cyclones.current()
    out = cyclones.view(got, *(here if here else (None, None)))
    out.update(on=True, ok=got["ok"], nhc=got["nhc"], wmo=got["wmo"])
    return out


def _clock_gdacs(connection, profile, here):
    """GDACS's disasters, orange and red, for the alerts panel (gdacs.py)."""
    on = shackclock.switches(profile["settings"])
    if not on["clock_fetch"] or not on["clock_gdacs"]:
        return {"on": False}
    got = gdacs.current()
    out = gdacs.view(got, *(here if here else (None, None)))
    out.update(on=True, ok=got["ok"], error=got["error"], failing_since=got["failing_since"],
               age_minutes=got.get("age_minutes"))
    return out


def _clock_notices(connection, profile, cyclone_view):
    """The amateur notices, for the alerts panel (notices.py): the
    Hurricane Watch Net's page only while the NHC lists an Atlantic storm."""
    on = shackclock.switches(profile["settings"])
    if not on["clock_fetch"] or not on["clock_notices"]:
        return {"on": False}
    atlantic = any((s.get("id") or "").lower().startswith("al") for s in (cyclone_view or {}).get("storms") or [])
    out = notices.current(atlantic=atlantic)
    out.update(on=True)
    return out


@app.route("/api/clock/alerts")
def api_clock_alerts():
    """The alerts panel: who may need a radio amateur now, ranked in the
    tiers alerts.py prints, each with the band that reaches it from here now
    and where to listen. Nothing is asked here that the clock's own sources
    would not ask: it ranks what the weather warnings, the earthquakes, the
    volcanoes, the tsunami centers, the cyclone centers, GDACS and the
    amateur notices hold (Scott, 2026-12-06; docs/plans/alerts.md)."""
    connection = conn()
    profile = db.get_profile(connection)
    settings = profile["settings"]
    if not settings.get("clock_fetch"):
        return jsonify({"on": False})
    here = _clock_place(connection, profile)
    snap = _clock_snap(here)
    storms = _clock_cyclones(connection, profile, here)
    out = alerts.assemble(_clock_warnings(connection, profile),
                          _clock_quakes(connection, profile, here, snap),
                          _clock_volcanoes(connection, profile, here, snap), snap, unit=settings.get("units"),
                          tsunami_view=_clock_tsunamis(connection, profile, here), cyclone_view=storms,
                          gdacs_view=_clock_gdacs(connection, profile, here),
                          notice_view=_clock_notices(connection, profile, storms),
                          here=here, station=settings.get("station_antenna"))
    out.update(on=True, located=here is not None)
    return jsonify(out)


@app.route("/api/clock/transmitters")
def api_clock_transmitters():
    """The NOAA Weather Radio transmitters nearest the QTH, for the station
    settings to offer as the one the warnings follow, and the one chosen
    now. From the list the program carries; nothing is asked of anybody."""
    connection = conn()
    profile = db.get_profile(connection)
    here = _clock_place(connection, profile)
    if not here:
        return jsonify({"located": False, "near": []})
    mine = profile["settings"].get("clock_nwr") or ""
    keys = ("call", "site", "freq", "mi", "bearing", "status")
    near = [{k: t[k] for k in keys} for t in nwr.nearest(here[0], here[1], n=8) if t["mi"] <= nwr.REACH_MI]
    chosen = nwr.choose(here[0], here[1], mine or None)
    return jsonify({"located": True, "mine": mine, "near": near, "reach_mi": nwr.REACH_MI,
                    "chosen": {k: chosen[k] for k in keys + ("chosen",)} if chosen else None})


_moon_png = {}


@app.route("/api/clock/moon.png")
def api_clock_moon_png():
    """The moon's face as it is now, for the station clock (nightsky.moon_picture):
    drawn here from the bundled LRO map, once in ten minutes, nothing fetched."""
    now = datetime.now(timezone.utc)
    key = now.replace(minute=now.minute - now.minute % 10, second=0, microsecond=0)
    if _moon_png.get("key") != key:
        _moon_png.update(key=key, png=nightsky.moon_picture(key, size=480))
    response = app.response_class(_moon_png["png"], mimetype="image/png")
    response.headers["Cache-Control"] = "max-age=600"
    return response


@app.route("/api/clock/sky")
def api_clock_sky():
    """The night sky over the QTH now, for the station clock's sky screen:
    the navigational stars, the planets and the moon, where each is, the
    three best placed for a fix once the stars are out, and the star-sight
    twilight. Worked out
    here from a clock and a place; nothing is fetched."""
    connection = conn()
    place = qth_for(connection, db.get_profile(connection)) or {}
    if place.get("lat") is None:
        return jsonify({"located": False})
    out = nightsky.sky(float(place["lat"]), float(place["lon"]))
    out["located"] = True
    return jsonify(out)


def _state_for_page(connection, profile):
    """The state the band plan's coordinator should show: the one picked
    by hand if the QTH has not moved since, else the QTH's own."""
    settings = profile["settings"]
    place = qth_for(connection, profile)
    here = geocode.to_grid(place["lat"], place["lon"], 4) if place.get("lat") is not None else ""
    picked = settings.get("state") or ""
    if picked and settings.get("state_for", "") == here:
        return picked
    return regional.state_for(place) or ""


@app.route("/bandplan")
def bandplan_page():
    connection = conn()
    profile = db.get_profile(connection)
    return render_template(
        "bandplan.html", bands=bandplan.BANDS, kinds=bandplan.KINDS,
        kind_colors=palette.KIND_COLOR, class_colors=palette.CLASS_COLOR,
        classes=bandplan.CHOICES, class_labels=bandplan.CLASS_LABELS,
        # The page opens on the class this station holds, every time. Not
        # the class looked at last: the picker is a view and saves nothing,
        # so the license is the only thing left to open on, and one helper
        # answers "what does this station hold?" for the page, the owl and
        # anything printed with a callsign on it.
        #
        # Nothing held opens on No license rather than on Technician, because
        # that is the true answer and because the page has an honest thing to
        # say to it: every amateur band reads no, and under them are the
        # services that are theirs today - FRS, MURS, CB, GMRS for a fee and
        # no exam - and the Technician exam that is thirty-five questions and
        # whose pool is in this program. Opening on Technician showed a
        # newcomer privileges that are not theirs and called it their class.
        license_class=_class_held() or "none",
        coordinators=regional.states(),
        # The QTH decides, including a GPS fix: a state picked by hand on
        # this page stands only while the QTH is the one it was picked
        # under, so that driving to Texas moves the coordinator with you
        # and the pick does not pin Minnesota to the page for good.
        state=_state_for_page(connection, profile),
        # Whether there is a QTH at all, which decides what the empty option in
        # the coordinator list should say. With a location and no match - a
        # station outside the US, say - "none" is the true answer and telling
        # somebody to set a location they have already set would be nonsense.
        # With no location, "none" is a dead end that explains nothing.
        has_location=bool((profile["settings"].get("location") or {}).get("lat")
                          is not None),
        # The single-band sheet's radius, opened at fifty miles in whatever
        # the operator counts in.
        sheet_radius=round(units.from_km(bandsheet.DEFAULT_RADIUS_KM, profile["settings"].get("units"))),
        sheet_unit=units.short(profile["settings"].get("units")),
        # The band this account last pressed, here or on the station clock,
        # which the page opens on when no link asks for another.
        focus_band=profile["settings"].get("focus_band") or "",
        **profile_block(connection))


def _usable(low, high, kind, band_name, license):
    """What this class may do with one activity segment, and why."""
    return bandplan.usable_answer(band_name, license, low, high, kind)


def _bands_for_page(license):
    """The amateur bands with this class's privileges, and 11 m in its
    place between 12 m and 10 m - a band everyone may use, on the page
    where somebody reading the outlook looks for it."""
    out = []
    for band in bandplan.BANDS:
        out.append({
            **band,
            "privileges": bandplan.privileges_for(band["name"], license),
            "gaps": bandplan.gaps_for(band["name"], license),
            "activity": [
                {"low": a, "high": b, "kind": k, "label": l,
                 "you": _usable(a, b, k, band["name"], license)}
                for a, b, k, l in bandplan.activity_for(band["name"])],
            # whether this class may transmit FM here, with the rule - and
            # whether anybody does, which is a different question
            "fm": bandplan.fm_permission(band["name"], license),
            "fm_used": propagation.fm_used(band["name"]),
        })
        for extra in bandplan.PERSONAL_BANDS:
            if extra["after"] == band["name"]:
                out.append({**bandplan.personal_band_view(extra),
                            "fm": bandplan.fm_permission(extra["name"], license),
                            "fm_used": propagation.fm_used(extra["name"])})
    return out


@app.route("/api/bandplan")
def api_bandplan():
    """Privileges and activity for every band, for one license class."""
    license = request.args.get("class", "Technician")
    if license not in bandplan.CHOICES:
        abort(400, "unknown license class")
    # Which class is being read, and which one this station actually holds.
    # The page is free to show any of them - that is how somebody decides
    # whether the upgrade is worth sitting for - but it should say plainly
    # when the two differ, before anything with a callsign on it is printed.
    own = _own_class()
    return jsonify({
        "class": license, "kinds": bandplan.KINDS,
        "own_class": own or "",
        "yours": bool(own) and license.lower() == own.lower(),
        # Only the upward direction is a claim worth a word. An Extra reading
        # the Technician plan is looking at a subset of what they hold; a
        # Technician reading Extra is looking at what they do not, and that is
        # the sheet that must never be mistaken for a license.
        "above_yours": bool(
            own and license != bandplan.RECIPROCAL
            and bandplan.CLASS_RANK.get(license, 0)
            > bandplan.CLASS_RANK.get(own, 0)),
        # A visiting operator under 47 CFR 97.107: what is drawn is the
        # ceiling the rule sets, not a class anybody holds. The page says
        # the rest of it - that their own license binds them too, and how
        # they identify here - because half an answer about the law is the
        # dangerous half.
        "reciprocal": license == bandplan.RECIPROCAL,
        "bands": _bands_for_page(license),
        "channels_60m": bandplan.CHANNELS_60M,
    })


@app.route("/api/difficulty")
def api_difficulty():
    """Where the people on this unit get lost, question by question.

    For the Elmer running a class: the questions this unit's students found
    hardest, each with how many met it, how many missed, and how long it took
    them against their own pace. Honest from small numbers because it is
    this room's numbers, not a national claim - and it says how much of the
    pool it has measured at all.
    """
    pool_id = request.args.get("pool") or "tech2026"
    pool = _pool_or_404(pool_id)
    rows = difficulty.load(conn(), pool_id)
    measured = difficulty.measure(rows)
    try:
        limit = max(1, min(50, int(request.args.get("limit") or 12)))
    except ValueError:
        limit = 12
    hardest_rows = []
    for h in difficulty.hardest(measured, limit):
        q = pool.by_id.get(h["question_id"]) or {}
        hardest_rows.append({**h, "section": q.get("section"),
                             "text": (q.get("text") or "")[:160]})
    return jsonify({
        "pool": pool_id, "pool_name": pool.long_name,
        "questions": len(pool.by_id),
        "met": sum(1 for q in pool.by_id if q in measured),
        "measured": sum(1 for q in pool.by_id if measured.get(q, {}).get("measured")),
        "coverage": round(difficulty.coverage(measured, pool.by_id), 3),
        "min_n": difficulty.MIN_N,
        "sources": difficulty.sources(rows),
        "classes": difficulty.by_license(rows),
        "hardest": hardest_rows,
    })


@app.route("/api/bands")
def api_bands():
    """Every amateur band, its edges, where it opens, and what is in it.

    For the Lab, which has five places to type a frequency and until now no
    way of saying whether the number typed was in a band at all - a slider
    running 1.8 to 30 MHz spends most of its travel between bands, and the
    hop simulator would cheerfully model 12.0 MHz as if anybody could use it.
    Compact on purpose: edges, a calling frequency to open on, and the
    activity segments so the meter can name what is at a frequency ("CW QRP
    calling") rather than only which band it is in. Privileges are not here;
    the band plan page answers that properly, with a class, and the meter
    links to it.
    """
    out = []
    for band in bandplan.BANDS:
        call = bandplan.calling_frequency(band["name"])
        out.append({
            "name": band["name"], "key": band["name"].replace(" ", ""),
            "low": band["low"], "high": band["high"],
            "group": band.get("group"),
            "channelised": bool(band.get("channelised")),
            "calling": call[0] if call else None,
            "calling_label": call[1] if call else None,
            "activity": [[lo, hi, kind, label] for lo, hi, kind, label
                         in bandplan.activity_for(band["name"])],
        })
    return jsonify({"bands": out})


@app.route("/out")
def reachout_page():
    """What to try, from here, with what is on hand."""
    connection = conn()
    profile = db.get_profile(connection)
    settings = profile["settings"]
    shelf = library.shelf_gear(connection)
    return render_template(
        "reachout.html", gear=reachout.GEAR, classes=bandplan.CHOICES,
        class_labels=bandplan.CLASS_LABELS,
        license_class=settings.get("license_class")
                      or (settings.get("license") or {}).get("license_class")
                      or "Technician",
        # The gear list is radios. These are the other two thirds of the
        # inventory - what an antenna can be made of, and what it takes to
        # work that material - and both are deliberately samples rather than
        # catalogues. `conductors.improvised` and `fieldkit` say why.
        made_of=conductors.improvised(), tools=fieldkit.ladder(),
        arc=fieldkit.ARC,
        # What the shelf says this person has: the radios their manuals are
        # for, ticked, and said so they can be unticked. A shelf with no
        # radios on it leaves the old assumption - a handheld - in place.
        assumed=shelf["gear"] or ["ht"], shelf=shelf, **profile_block(connection))


@app.route("/api/path-to")
def api_path_to():
    """Reaching a particular place from here: the path, and the approach.

    The far end is a callsign, a grid, a lat,lon or a place name. The
    ionosphere is read at the path's midpoint - where a hop is reflected -
    and the ground between only when the path is short enough for the
    ground to matter.
    """
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    if place.get("lat") is None:
        return jsonify({"ok": False, "located": False,
                        "note": _qth_note(connection, profile)})
    text = (request.args.get("to") or "").strip()
    if not text:
        abort(400, "where to?")
    there = pathto.resolve_to(text)
    if not there or there.get("lat") is None:
        return jsonify({"ok": False, "located": True, "hold_state": (there or {}).get("hold_state"),
                        "note": (there or {}).get("error")
                        or f"ELMER could not place \"{text}\" - try a callsign, a grid square, or a town and state"})
    gear = [g for g in (request.args.get("gear") or "").split(",") if g in reachout.GEAR]
    license = request.args.get("license") or _class_held() or "Technician"
    try:
        watts = max(1.0, min(1500.0, float(request.args.get("watts") or 100)))
    except ValueError:
        watts = 100.0
    out = pathto.predict(place, there, gear, license, watts,
                         unit=units.system(profile["settings"].get("units"))["key"])
    out["ok"] = True
    out["located"] = True
    return jsonify(out)


@app.route("/api/path-link")
def api_path_link():
    """The path to somewhere, by the numbers on VHF or UHF: a link budget
    along the terrain between, for a radio off the shelf at each end - the
    alternate view of the point-to-point answer, for the radios that are
    considerably weaker than a barefoot base rig, and for the ones that are
    not."""
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    if place.get("lat") is None:
        return jsonify({"ok": False, "located": False,
                        "note": _qth_note(connection, profile)})
    text = (request.args.get("to") or "").strip()
    if not text:
        abort(400, "where to?")
    there = pathto.resolve_to(text)
    if not there or there.get("lat") is None:
        return jsonify({"ok": False, "located": True,
                        "note": (there or {}).get("error") or f"ELMER could not place \"{text}\""})
    band = request.args.get("band") or "2m"
    mode = (request.args.get("mode") or "fm").lower()
    here_r = request.args.get("here") or "ht"
    there_r = request.args.get("there") or here_r
    site = request.args.get("site") or "residential"
    if site not in groundwave.NOISE_SITES:
        site = "residential"
    try:
        watts = max(0.1, min(1500.0, float(request.args.get("watts") or 100)))
    except ValueError:
        watts = 100.0
    out = pathto.link(place, there, band=band, mode=mode, radio_here=here_r, radio_there=there_r,
                      site=site, watts=watts)
    out["ok"] = True
    out["located"] = True
    return jsonify(out)


@app.route("/api/track", methods=["POST"])
def api_track():
    """Mark a step of the first-contact track done, or undo it. The date is
    kept, because the day of a first contact is a date people remember."""
    connection = conn()
    body = request.get_json(silent=True) or {}
    key = str(body.get("step") or "").strip()
    if not key or not re.match(r"^[a-z]{2,20}$", key):
        abort(400, "which step?")
    profile = db.get_profile(connection)
    settings = profile["settings"]
    done = dict(settings.get("track") or {})
    if body.get("done", True):
        done[key] = date.today().isoformat()
    else:
        done.pop(key, None)
    settings["track"] = done
    db.save_settings(connection, settings)
    connection.commit()
    return jsonify({"ok": True, "track": done})


@app.route("/api/ways-out")
def api_ways_out():
    """Every avenue worth trying from where the station is now."""
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    if place.get("lat") is None:
        return jsonify({"ways": [], "coverage": None, "qth": "",
                        "located": False,
                        "note": _qth_note(connection, profile)
                        })
    gear = [g for g in (request.args.get("gear") or "").split(",")
            if g in reachout.GEAR]
    license = request.args.get("license") or \
        _class_held() or "Technician"
    gmrs = gmrs_license_for(connection, profile["settings"])
    answer = reachout.summary(place["lat"], place["lon"], gear, license,
                              conn=connection, gmrs=gmrs)
    answer["qth"] = place.get("short") or place.get("grid") or ""
    answer["qth_source"] = place.get("source") or "saved"
    # Where the position came from in words, and what disagrees with it -
    # every source, not only gpsd (provenance.py).
    answer["qth_position"] = place.get("position")
    answer["located"] = True
    # The track: the steps from a silent radio to a first contact, for the
    # person the list of avenues does nothing for. Progress is theirs,
    # kept in the profile, marked with a press.
    # The avenues assume Technician when no class is set, which is the useful
    # default for reading a band; the track must not, since its first steps
    # are the ones for somebody with no license yet - and an account with no
    # class and no callsign is exactly that person.
    track_class = (profile["settings"].get("license_class")
                   or (license if profile.get("callsign") else "none"))
    answer["track"] = track.build(gear, track_class, answer["ways"], profile.get("callsign") or "",
                                  profile["settings"].get("track") or {}, gmrs=gmrs)
    # What the law says about listening, beside the frequencies rather than
    # on a page of its own - this is where somebody is looking at what they
    # could tune. Driven off the fix, because the statutes that matter are
    # about vehicles and a saved QTH is right until somebody drives.
    try:
        where = monitoring.where_am_i(place["lat"], place["lon"])
        answer["monitoring"] = monitoring.advice(
            where.get("state"),
            # Either is evidence enough. Somebody who has said which class
            # they hold but not typed a callsign is still a licensee, and the
            # condition they need to know about is the licensee's one.
            licensed=bool(profile.get("licensed") or profile.get("callsign")
                          or profile["settings"].get("license_class")))
        answer["monitoring"]["where"] = where
    except Exception:            # never worth losing the page over
        log.exception("could not work out the monitoring advice")
        answer["monitoring"] = None
    return jsonify(answer)


@app.route("/activations")
def activations_page():
    """Parks and summits: what is near, what counts, and what you have.

    The two programs are the reason most people carry a radio somewhere, and
    almost every wasted trip is a planning failure rather than a radio one -
    the wrong kit, or the wrong side of a contour. That is fixable at a table
    days early, which is what this page is for.
    """
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    # The same shelf Make Contact reads: the manuals name the radios. A wire
    # HF station is the classic activation and stays the assumption when the
    # shelf names nothing.
    shelf = library.shelf_gear(connection)
    return render_template("activations.html", gear=reachout.GEAR,
                           assumed=shelf["gear"] or ["hf_wire"], shelf=shelf,
                           # None means nobody has been asked yet, which is a
                           # different state from having said no.
                           pota_asked=settings.get("pota"),
                           **profile_block(connection))


@app.route("/api/activations")
def api_activations():
    """Everything the page needs, without touching the network.

    Held references only. Fetching is a press, because it is thirty-odd
    requests and the better part of a minute, and because a page that reaches
    out the moment it is opened is a page nobody can open quietly.
    """
    connection = conn()
    profile = db.get_profile(connection)
    system = units.system(profile["settings"].get("units"))["key"]
    # The band on the page - between A and B miles of here, or of somewhere
    # typed - is the list's band as well as the sheet's. It used to be the
    # sheet's alone, and the list under a box that said "50" ran to two
    # hundred miles.
    inner_km, outer_km = _print_band(request.args, system)
    asked = (request.args.get("from") or "").strip()
    place = geocode.resolve(asked) if asked else None
    if asked and (not place or place.get("lat") is None):
        place = qth_for(connection, profile)
        from_note = f"could not find \u201c{asked[:60]}\u201d - from here instead"
    else:
        from_note = None
        if not asked:
            place = qth_for(connection, profile)
    lat, lon = place.get("lat"), place.get("lon")
    # Each kind counted and listed on its own. Taking the nearest forty of
    # everything and sorting them afterwards reported "no summits" whenever
    # forty parks were closer than the first hill, which is most places -
    # the wrong answer to "is there anything up there", and it looked
    # authoritative.
    # Only the band is worked out - the outer edge is the radius of the
    # scan, and nothing beyond it is counted, sorted or sent. This runs on
    # a Pi, per keystroke in the band boxes; a nationwide tally is not a
    # thing anybody asked for.
    parks, summits = [], []
    cover = {"known": False, "reason": "nowhere", "areas": 0}
    if lat is not None:
        parks = _in_band(references.nearby(lat, lon, kind="park", limit=None, radius_km=outer_km), inner_km, outer_km)
        summits = _in_band(references.nearby(lat, lon, kind="summit", limit=None, radius_km=outer_km), inner_km, outer_km)
        cover = references.coverage(lat, lon)
    return jsonify({
        "qth": place.get("short") or place.get("grid") or "",
        "located": lat is not None,
        "coverage": cover,
        "radius_km": references.DEFAULT_RADIUS_KM,
        "band": {"inner_km": inner_km, "outer_km": outer_km, "from": asked or "", "note": from_note},
        "parks": parks[:12], "summits": summits[:12],
        "held": {"parks": len(parks), "summits": len(summits)},
        "programs": [activations.POTA, activations.SOTA],
        "gear": activations.GEAR_VERDICTS,
        "land": {"read": activations.LAND_READ, "source": activations.LAND_SOURCE,
                 "rules": activations.LAND},
    })


# As far as anybody sensibly drives to a park, in whatever they count in.
MAX_BAND = 400.0


def _print_band(body, system):
    """The inner and outer edge of the search, in kilometers.

    Typed in the operator's own units and converted once, here, rather than in
    the four places that would otherwise each have to agree about it.
    """
    def asked(key, fallback):
        try:
            value = float(body.get(key, fallback))
        except (TypeError, ValueError):
            abort(400, "%s must be a number of %s"
                       % (key, units.long_name(system)))
        return max(0.0, min(MAX_BAND, value))

    inner = asked("inner", 0)
    outer = asked("outer", 50)
    if outer <= inner:
        abort(400, "the outer distance has to be past the inner one")
    return units.to_km(inner, system), units.to_km(outer, system)


def _in_band(rows, inner_km, outer_km):
    """Only what falls between the two edges, nearest first."""
    return [r for r in rows
            if inner_km <= (r.get("km") or 0) <= outer_km]


@app.route("/api/reference")
def api_reference():
    """One park or summit, picked: where it is from here, what has worked
    for the people who went, and the spots inside it that ELMER holds.

    `ref` is a program reference; `q` is a name or part of one, answered
    from the held and bundled lists and the landmarks without a fetch. The
    record itself is fetched from the program when there is a network
    and read from disk when there is not.
    """
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    ref = (request.args.get("ref") or "").strip().upper()
    if not ref:
        q = (request.args.get("q") or "").strip()
        hits = references.search(q)
        # A spot's place comes first: "Harney" is the summit's park before
        # it is anything held by that name elsewhere.
        for spot in reversed(landmarks.search(q)):
            code = spot.get("pota") or spot.get("sota")
            if not code:
                continue
            hits = [h for h in hits if h["ref"] != code]
            hits.insert(0, references.find(code)
                        or {"ref": code, "name": spot["landmark"],
                            "kind": "park" if spot.get("pota") else "summit"})
        return jsonify({"matches": hits})
    record = programs.lookup(ref, refresh=request.args.get("refresh") == "1")
    held = references.find(ref)
    if held:
        # the list's name is the full one; the park record's is often short
        if len(held["name"]) > len(record.get("name") or ""):
            record["name"] = held["name"]
        for key in ("lat", "lon", "grid", "where", "kind"):
            if record.get(key) in (None, ""):
                record[key] = held.get(key)
    if record.get("lat") is not None and place.get("lat") is not None:
        km, bearing = geo.great_circle(place["lat"], place["lon"], record["lat"], record["lon"])
        record["from_here"] = {"km": round(km), "bearing": round(bearing),
                               "qth": place.get("short") or place.get("grid") or ""}
    record["spots"] = landmarks.group_for(ref=ref)
    record["sentence"] = programs.sentence(record) if record.get("ok") else ""
    # What this unit has seen on the spot feed here - bands, hours, the odd
    # comment about an antenna - which the program's record does not carry.
    record["seen"] = spotlog.story(ref)
    record["seen_sentence"] = spotlog.sentence(record["seen"])
    return jsonify(record)


@app.route("/api/spots")
def api_spots():
    """What is on the air for the reach map: the POTA activators from the
    latest sample of the feed, and the stations this unit's own WSJT-X has
    decoded lately. Nothing is fetched to answer this - the POTA feed is
    the one sampled every twenty minutes anyway, and WSJT-X is local."""
    return jsonify({"pota": spotlog.live(), "heard": wsjtx.listener().snapshot()})


@app.route("/api/spots/wsjtx", methods=["POST"])
def api_spots_wsjtx():
    """Where ELMER listens for WSJT-X. Local only: opening a listening port
    to the network is a decision for somebody at the unit."""
    _local_json_or_403()
    body = request.get_json(silent=True) or {}
    why = wsjtx.listener().configure(body.get("enabled", True), str(body.get("host") or "127.0.0.1").strip(),
                                     body.get("port") or 2237, str(body.get("multicast") or "").strip())
    if why:
        return jsonify({"ok": False, "error": why})
    return jsonify({"ok": True, "heard": wsjtx.listener().snapshot()})


@app.route("/api/activations/print", methods=["POST"])
def api_activations_print():
    """The nearest parks, summits, or both, on a sheet for the vehicle.

    Held references only, like the page. This prints what is already on the
    disk rather than reaching out, because the press that fetches is a
    separate press for a reason - a minute of requests is not something to
    start by accident from a button labelled print.
    """
    body = request.get_json(silent=True) or {}
    want = str(body.get("want") or "both").lower()
    if want not in ("parks", "summits", "both"):
        abort(400, "want must be parks, summits or both")
    connection = conn()
    profile = db.get_profile(connection)
    system = units.system(profile["settings"].get("units"))["key"]
    inner_km, outer_km = _print_band(body, system)

    # From here, or from where you are going. A band around the destination is
    # the question somebody actually has the night before a trip, and the QTH
    # is the wrong center for it.
    asked = str(body.get("from") or "").strip()
    if asked:
        place = geocode.resolve(asked)
        if not place or place.get("lat") is None:
            # Quoted the same way whatever is in it. Python's %r picks its
            # own quotes by content, so Coeur d'Alene and O'Brien - both
            # places somebody would type - come back in double quotes while
            # everything else comes back in single.
            abort(400, "could not find \u201c%s\u201d - try a town, a grid "
                       "square, or coordinates" % asked[:60])
    else:
        place = qth_for(connection, profile)
    lat, lon = place.get("lat"), place.get("lon")
    if lat is None:
        abort(400, _qth_note(connection, profile))

    parks = _in_band(references.nearby(lat, lon, kind="park", limit=None),
                     inner_km, outer_km)
    summits = _in_band(references.nearby(lat, lon, kind="summit", limit=None),
                       inner_km, outer_km)
    wanted = {"parks": parks, "summits": summits,
              "both": parks + summits}[want]
    if not wanted:
        # Three different nothings, and saying the wrong one sends somebody
        # to fetch data they already have, or to widen a band that was never
        # the problem.
        cover = references.coverage(lat, lon)
        where = place.get("short") or place.get("grid") or "there"
        if not cover.get("known"):
            abort(400, "nothing has been fetched for %s yet - fetch what is "
                       "near first, from a position there" % where)
        abort(400, "nothing is held between those distances of %s - widen the "
                   "band" % where)

    # How old the list behind this sheet is. It matters more on paper than on
    # screen: a printout is read days later, in a valley, by somebody with no
    # way to check it.
    cover = references.coverage(lat, lon)
    spare = _spare_card("activations")
    pdf = activationspdf.build(
        parks, summits, want=want, radius_km=references.DEFAULT_RADIUS_KM, spare=spare,
        inner_km=inner_km, outer_km=outer_km, system=system,
        age_days=cover.get("oldest_days"), stale=cover.get("stale", False),
        station={"grid": place.get("grid") or "",
                 "place": place.get("short") or place.get("name") or "",
                 "callsign": profile_callsign() or ""})
    named = {"parks": "parks", "summits": "summits",
             "both": "parks-and-summits"}[want]
    name = f"{named}-near-{place.get('grid') or 'here'}.pdf"
    shown = min(activationspdf.DEFAULT_LIMIT,
                max(len(parks) if want != "summits" else 0,
                    len(summits) if want != "parks" else 0))
    log.info("activations sheet: %s near %s (%d parks, %d summits held)",
             want, place.get("grid"), len(parks), len(summits))
    row = prints.keep(pdf, name, "activations",
                      "%s near %s" % (named.replace("-", " ").capitalize(),
                                      place.get("grid") or "here"),
                      {"want": want, "parks": len(parks),
                       "summits": len(summits), "shown": shown, **_card_meta(spare)})
    return _print_reply(row, _wants_raw(body))


@app.route("/api/references/states")
def api_reference_states():
    """The states whose whole park list is held, for finding a park by name,
    every state and province POTA lists by, and the QTH's own, offered first."""
    connection = conn()
    place = qth_for(connection, db.get_profile(connection)) or {}
    suggest = None
    if place.get("lat") is not None:
        near, _source = places.nearest(place["lat"], place["lon"], limit=1)
        suggest = references.region_code(near[0]["region"]) if near and near[0].get("region") else None
    return jsonify({"held": references.state_counts(), "suggest": suggest,
                    "regions": sorted(references.REGIONS.items(), key=lambda kv: kv[1])})


@app.route("/api/references/state", methods=["POST"])
def api_reference_state():
    """Hold one state's whole park list, or let it go. A press, and local
    only: holding is one request to POTA, the operator's to spend."""
    _local_json_or_403()
    body = request.get_json(silent=True) or {}
    code = references.region_code(str(body.get("code") or ""))
    if not code:
        abort(400, "a state or province, as POTA lists it - US-TX, or Texas")
    if body.get("drop"):
        return jsonify({"ok": references.drop_state(code), "code": code, "held": references.state_counts()})
    got = references.hold_state(code)
    if got is None:
        return jsonify({"ok": False, "code": code, "error": "could not reach POTA just now - is the "
                                                            "unit's internet connection up?"}), 502
    return jsonify({"ok": True, "code": code, "parks": got, "held": references.state_counts()})


@app.route("/api/activations/prepare", methods=["POST"])
def api_activations_prepare():
    """Fetch the parks and summits within a day's drive, and hold them.

    Local only, and a press rather than a page load: this is the one thing
    here that costs somebody else's bandwidth, and it is the operator's
    decision when to spend it.
    """
    _local_json_or_403()
    connection = conn()
    profile = db.get_profile(connection)
    # Around here, or around where you are going: the "of" box on the page
    # is the center of the fetch as well as of the list. Planning a trip to
    # EL16hq from Minnesota means holding what is near EL16hq, not what is
    # near the QTH.
    body = request.get_json(silent=True) or {}
    asked = str(body.get("from") or "").strip()
    if asked:
        place = geocode.resolve(asked)
        if not place or place.get("lat") is None:
            return jsonify({"ok": False,
                            "error": "could not find “%s” - try a town, a grid square, "
                                     "or coordinates" % asked[:60]}), 400
    else:
        place = qth_for(connection, profile)
    if place.get("lat") is None:
        return jsonify({"ok": False,
                        "error": _qth_note(connection, profile)}), 409
    area = references.fetch(place["lat"], place["lon"],
                            label=place.get("short") or place.get("grid") or asked or "here")
    return jsonify({"ok": True, "area": {
        "label": area["label"], "radius_km": area["radius_km"],
        "parks": len(area["parks"] or []),
        "summits": len(area["summits"] or []),
        "missing": area["missing"]}})


# --------------------------------------------------------------------------
# the station log
# --------------------------------------------------------------------------

def _logbook_defaults(connection):
    """What a new activation starts from: the callsign on the account and
    the grid square the station is in now, GPS first."""
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    grid = ""
    if place.get("lat") is not None:
        grid = geocode.to_grid(place["lat"], place["lon"], 6)
    return {"my_call": (profile.get("callsign") or "").upper(), "my_grid": grid,
            "where": place.get("short") or place.get("grid") or ""}


def _logbook_refused(exc):
    return jsonify({"ok": False, "message": str(exc)}), 400


def _logbook_names(refs):
    """The name of each reference, from the held and bundled lists."""
    out = {}
    for ref in refs or []:
        held = references.find(ref)
        if held:
            out[ref] = held.get("name") or ""
    return out


def _logbook_state(connection, activation_id=None):
    act = logbook.get_activation(connection, activation_id) if activation_id else logbook.current(connection)
    rows = logbook.contacts(connection, act["id"] if act else None)
    program = act["program"] if act else "pota"
    listener = wsjtx.listener().snapshot()
    taker = logbook.wsjtx_account(connection)
    # On a summit, where the GPS puts the operator against the top - only
    # for an open activation, and only from a fix that has a height in it.
    where_zone = None
    if act and act["program"] == "sota" and not act["ended"] and gps.enabled(connection):
        try:
            where_zone = logbook.zone(references.find(act["refs"][0]), gps.place(connection))
        except Exception as exc:     # noqa: BLE001 - the log stands without it
            log.warning("station log: the activation zone could not be worked out: %s", exc)
    return {
        "ok": True,
        "activation": act,
        "zone": where_zone,
        "names": _logbook_names(act["refs"] if act else []),
        "tally": logbook.tally(act, rows) if act else None,
        "clock": logbook.clock(),
        "contacts": logbook.marked(rows, program)[::-1],
        "activations": [dict(a, names=_logbook_names(a["refs"])) for a in logbook.activations(connection, 30)],
        "home_count": connection.execute("SELECT COUNT(*) c FROM qso WHERE user_id = ? AND activation_id IS NULL",
                                         (connection.user_id,)).fetchone()["c"],
        "worked": logbook.worked(connection),
        "defaults": _logbook_defaults(connection),
        "wsjtx": {"mine": taker == connection.user_id, "someone": bool(taker) and taker != connection.user_id,
                  "listening": listener["listening"], "where": listener["where"],
                  "dial": listener["dial"], "logged": listener["logged"],
                  "logged_nowhere": listener["logged_nowhere"], "last_logged": listener["last_logged"]},
    }


@app.route("/logbook")
def logbook_page():
    """The station log: the activation being worked, the contacts, how they
    stand with the program, and the files the program takes."""
    connection = conn()
    return render_template("logbook.html", modes=list(logbook.MODE_ORDER), bands=logbook.bands(),
                           band_edges=logbook.band_edges(),
                           rst={m: logbook.default_rst(m) for m in logbook.MODE_ORDER},
                           **profile_block(connection))


@app.route("/api/logbook")
def api_logbook():
    """Everything the log page shows, for the account signed in. Nothing is
    fetched: the park names are the held lists', the spots the last sample's."""
    connection = conn()
    try:
        wanted = int(request.args["activation"]) if request.args.get("activation") else None
    except ValueError:
        abort(400)
    if wanted and not logbook.get_activation(connection, wanted):
        abort(404)
    return jsonify(_logbook_state(connection, wanted))


@app.route("/api/logbook/start", methods=["POST"])
def api_logbook_start():
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        act = logbook.start(connection, body.get("program"), body.get("refs"), body.get("my_call"),
                            body.get("my_grid") or "", body.get("note") or "")
    except logbook.Refused as exc:
        return _logbook_refused(exc)
    if act["program"] == logbook.NONE:
        log.info("station log: a session away begun, with no program")
    else:
        log.info("station log: an activation begun (%s, %d reference%s)", act["program"].upper(),
                 len(act["refs"]), "" if len(act["refs"]) == 1 else "s")
    return jsonify(_logbook_state(connection))


@app.route("/api/logbook/finish", methods=["POST"])
def api_logbook_finish():
    connection = conn()
    body = request.get_json(silent=True) or {}
    logbook.finish(connection, body.get("id"))
    return jsonify(_logbook_state(connection))


@app.route("/api/logbook/resume", methods=["POST"])
def api_logbook_resume():
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        act = logbook.resume(connection, int(body.get("id")))
    except (TypeError, ValueError):
        abort(400)
    if not act:
        abort(404)
    return jsonify(_logbook_state(connection))


@app.route("/api/logbook/activation/<int:activation_id>/delete", methods=["POST"])
def api_logbook_activation_delete(activation_id):
    connection = conn()
    if not logbook.get_activation(connection, activation_id):
        abort(404)
    gone = logbook.remove_activation(connection, activation_id)
    log.info("station log: an activation deleted with %d contact%s", gone, "" if gone == 1 else "s")
    return jsonify(_logbook_state(connection))


@app.route("/api/logbook/check")
def api_logbook_check():
    """While a call is being typed: whether it would be a duplicate here,
    when this account worked it before, and the park it is spotted at in
    the last POTA sample - which is how a park-to-park fills itself in."""
    connection = conn()
    call = logbook.clean_call(request.args.get("call"))
    if not call:
        return jsonify({"ok": True, "call": None})
    act = logbook.current(connection)
    program = act["program"] if act else "pota"
    try:
        theirs = logbook.clean_refs(request.args.get("their") or "")
    except logbook.Refused:
        theirs = []
    probe = {"id": 1 << 62, "call": call, "utc": logbook._stamp(logbook.utc_now()),
             "band": (request.args.get("band") or "").replace(" ", "").lower(),
             "mode": (request.args.get("mode") or "").upper(), "their_refs": theirs}
    key = logbook._dupe_key(probe, program)
    # A session with no program has no duplicates (logbook.duplicate_of).
    dupe = None if program == logbook.NONE else next(
        (r for r in logbook.contacts(connection, act["id"] if act else None)
         if logbook._dupe_key(r, program) == key), None)
    before = [r for r in logbook.worked_before(connection, call) if not dupe or r["id"] != dupe["id"]]
    return jsonify({"ok": True, "call": call, "dupe": dupe, "before": before,
                    "spotted": logbook.spotted(call, spotlog.live().get("spots"))})


@app.route("/api/logbook/qso", methods=["POST"])
def api_logbook_add():
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        row, dupe = logbook.add(connection, body)
    except logbook.Refused as exc:
        return _logbook_refused(exc)
    state = _logbook_state(connection)
    state["dupe"] = dupe
    state["new"] = logbook.firsts(connection, row)
    return jsonify(state)


@app.route("/api/logbook/qso/<int:qso_id>", methods=["POST"])
def api_logbook_edit(qso_id):
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        row = logbook.edit(connection, qso_id, body)
    except logbook.Refused as exc:
        return _logbook_refused(exc)
    if not row:
        abort(404)
    return jsonify(_logbook_state(connection, row["activation_id"]))


@app.route("/api/logbook/qso/<int:qso_id>/delete", methods=["POST"])
def api_logbook_delete(qso_id):
    connection = conn()
    row = logbook.get_contact(connection, qso_id)
    if not row:
        abort(404)
    logbook.remove(connection, qso_id)
    return jsonify(_logbook_state(connection, row["activation_id"]))


@app.route("/api/logbook/spot", methods=["POST"])
def api_logbook_spot():
    """Spot this activation on POTA: the activator's call, the park, the
    frequency and mode, and a comment, sent to POTA's spot list the way its
    own Add Spot form sends them. Only on a press, with the fields shown
    first - `send` false answers with what would go and sends nothing."""
    connection = conn()
    body = request.get_json(silent=True) or {}
    act = logbook.current(connection)
    if not act or act["program"] != "pota":
        return jsonify({"ok": False, "message": "spotting is for an open POTA activation"}), 400
    try:
        khz = float(body.get("freq_khz"))
        if khz < 100:
            khz *= 1000
    except (TypeError, ValueError):
        return jsonify({"ok": False, "message": "the frequency is a number of kHz, like 14285"}), 400
    if not logbook.band_for(khz):
        return jsonify({"ok": False, "message": f"{khz:g} kHz is not in an amateur band"}), 400
    mode = str(body.get("mode") or "").upper()
    if mode not in logbook.MODES:
        return jsonify({"ok": False, "message": "which mode? SSB, CW, FT8 and the rest"}), 400
    comment = re.sub(r"\s+", " ", str(body.get("comment") or "")).strip()[:80]
    if len(act["refs"]) > 1:
        # One spot names one park; the others go in the comment, as the field
        # loggers do it.
        comment = (comment + " " if comment else "") + "n-fer: " + " ".join(act["refs"])
    spot = spotlog.spot_body(act["my_call"], act["refs"][0], khz, mode, comment)
    if not body.get("send"):
        return jsonify({"ok": True, "sent": False, "spot": spot, "to": spotlog.POST_SPOT})
    ok, words = spotlog.post_spot(spot)
    # Not sent is an answer, not a fault: no signal at a park is ordinary.
    return jsonify({"ok": ok, "sent": ok, "spot": spot, "message": words})


@app.route("/api/logbook/wsjtx", methods=["POST"])
def api_logbook_wsjtx():
    """Whether WSJT-X's logged contacts come to this account's log. One
    account at a time, since the listener is the unit's."""
    connection = conn()
    body = request.get_json(silent=True) or {}
    if body.get("on"):
        logbook.set_wsjtx_account(connection, connection.user_id)
    elif logbook.wsjtx_account(connection) == connection.user_id:
        logbook.set_wsjtx_account(connection, None)
    return jsonify(_logbook_state(connection))


def _logbook_file(name, text, kind):
    """A file from the log, handed over for download and kept on the unit
    too: a kiosk's downloads folder is out of reach, and the copy under the
    state directory is one the operator can find again."""
    folder = paths.STATE / "logbook"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="ascii", errors="replace")
    except OSError as exc:
        log.warning("station log: a copy of an export could not be kept on the unit: %s", exc)
    return Response(text, mimetype=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.route("/api/logbook/export/<int:activation_id>")
def api_logbook_export(activation_id):
    """The file the program takes: an ADIF per park for POTA (?ref= picks
    the park of a two-fer), SOTA's CSV for a summit, or ?format=adi for a
    summit's contacts as ADIF. A session with no program is one ADIF."""
    connection = conn()
    act = logbook.get_activation(connection, activation_id)
    if not act:
        abort(404)
    rows = logbook.contacts(connection, act["id"])
    if not rows:
        return jsonify({"ok": False, "message": "there are no contacts in this activation to write"}), 400
    if act["program"] == logbook.NONE:
        name, text = logbook.session_file(act, rows)
        return _logbook_file(name, text, "text/plain")
    if act["program"] == "sota":
        # The SOTA database takes each UTC day's activation as its own file.
        day = request.args.get("day") or logbook.sota_days(rows)[0]
        if day not in logbook.sota_days(rows):
            abort(404)
        if request.args.get("format") != "adi":
            return _logbook_file(logbook.sota_file_name(act, rows, day), logbook.sota_csv(act, rows, day), "text/csv")
        that_day = [r for r in rows if r["utc"][:10] == day]
        name = logbook.sota_file_name(act, rows, day)[:-4] + ".adi"
        return _logbook_file(name, logbook.adif(that_day, act, act["refs"][0]), "text/plain")
    files = dict(logbook.pota_files(act, rows))
    ref = (request.args.get("ref") or act["refs"][0]).upper()
    pick = next((n for n in files if f"@{ref}-" in n), None)
    if not pick:
        abort(404)
    return _logbook_file(pick, files[pick], "text/plain")


@app.route("/api/logbook/export.adi")
def api_logbook_export_all():
    """Every contact this account has logged, as one ADIF file, for a
    general logbook or Logbook of the World's TQSL to read."""
    connection = conn()
    rows = logbook.contacts(connection, everything=True)
    acts = {a["id"]: a for a in logbook.activations(connection, 100000)}
    body = logbook._adif_header("Every contact in this ELMER log")
    for row in rows:
        act = acts.get(row["activation_id"])
        body += logbook._adif_record(row, act, act["refs"][0] if act and len(act["refs"]) == 1 else None)
    call = logbook._file_call(db.get_profile(connection).get("callsign") or "log")
    return _logbook_file(f"{call}-log-{logbook.utc_now():%Y%m%d}.adi", body, "text/plain")


# --------------------------------------------------------------------------
# a day out
# --------------------------------------------------------------------------

_OUTING_PACKING = {}          # user id -> {"running", "lines", "started"}
_OUTING_LOCK = threading.Lock()


def _outing_state(connection):
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    here = None
    if place.get("lat") is not None:
        here = {"lat": place["lat"], "lon": place["lon"],
                "label": place.get("short") or place.get("grid") or "the station"}
    snap = None
    if here:
        try:
            snap = propagation.snapshot(lat=here["lat"], lon=here["lon"])
        except Exception as exc:     # noqa: BLE001 - the plan stands without its bands
            log.warning("outing: no space weather for the bands: %s", exc)
    described = outing.describe(connection, here, snap)
    with _OUTING_LOCK:
        packing = dict(_OUTING_PACKING.get(connection.user_id) or {})
    described.update(ok=True, packing=packing or None, local=_is_local(request.remote_addr),
                     units=units.system(profile["settings"].get("units"))["key"])
    return described


@app.route("/api/outing")
def api_outing():
    """The day out this account has planned, with everything that can be
    said about each stop. Nothing is fetched: the bands are computed, the
    weather and the records are whatever Pack for the day kept."""
    return jsonify(_outing_state(conn()))


@app.route("/api/outing", methods=["POST"])
def api_outing_save():
    connection = conn()
    try:
        outing.save(connection, request.get_json(silent=True) or {})
    except outing.Refused as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    return jsonify(_outing_state(connection))


@app.route("/api/outing/clear", methods=["POST"])
def api_outing_clear():
    connection = conn()
    outing.clear(connection)
    return jsonify(_outing_state(connection))


@app.route("/api/outing/pack", methods=["POST"])
def api_outing_pack():
    """Fetch what the day needs while there is a signal: each stop's record,
    the weather at each stop at its hour, and the area around the first stop.
    A press, and from the unit's own screen, like Fetch what is near: it is
    somebody else's bandwidth and the operator's decision when to spend it.
    It runs behind the page, which asks how it is going."""
    _local_json_or_403()
    connection = conn()
    who = connection.user_id
    with _OUTING_LOCK:
        if (_OUTING_PACKING.get(who) or {}).get("running"):
            return jsonify(_outing_state(connection))
        _OUTING_PACKING[who] = {"running": True, "lines": [], "started": time.time()}

    def run():
        state = _OUTING_PACKING[who]
        try:
            with closing(db.connect(user_id=who)) as own:
                outing.pack(own, say=lambda line: state["lines"].append(str(line)))
        except Exception as exc:     # noqa: BLE001 - said on the page and in the log
            log.exception("outing: packing for the day stopped")
            state["lines"].append(f"packing stopped: {exc}")
        finally:
            state["running"] = False
            state["finished"] = time.time()

    threading.Thread(target=run, name="outing-pack", daemon=True).start()
    log.info("outing: packing for the day")
    return jsonify(_outing_state(connection))


@app.route("/api/outing/print", methods=["POST"])
def api_outing_print():
    """The day on a sheet for the vehicle, onto the Printouts shelf."""
    body = request.get_json(silent=True) or {}
    connection = conn()
    state = _outing_state(connection)
    if not state["stops"]:
        abort(400, "there are no stops in the plan to print")
    profile = db.get_profile(connection)
    spare = _spare_card("activations")
    pdf = outingpdf.build(state, station={"callsign": profile_callsign() or ""},
                          system=state["units"], spare=spare)
    first = state["stops"][0]
    name = "day-out-%s.pdf" % first["at"][:10]
    row = prints.keep(pdf, name, "activations", "A day out, %s" % first["at"][:10],
                      {"stops": [s["ref"] for s in state["stops"]], **_card_meta(spare)})
    return _print_reply(row, _wants_raw(body))


@app.route("/api/pota/<call>")
def api_pota(call):
    """One operator's POTA record, once somebody has asked for it.

    A callsign leaving this unit for somebody else's server is the operator's
    decision and not a detail of how a page is built, so the panel says what
    it would send before it sends anything and this only answers when asked.
    """
    settings = db.get_profile(conn())["settings"]
    if settings.get("pota") is not True:
        return jsonify({"ok": False, "asked": False,
                        "error": "not asked for"}), 403
    return jsonify(pota.lookup(call, refresh=bool(request.args.get("refresh"))))


@app.route("/api/conductors")
def api_conductors():
    """What an element can be made of, and what each choice costs or buys."""
    try:
        mhz = float(request.args.get("mhz", "14.2"))
    except ValueError:
        abort(400)
    if not 0.1 <= mhz <= 3000:
        abort(400)
    kind = request.args.get("kind") or None
    return jsonify({"mhz": mhz, "conductors": conductors.options(mhz, kind),
                    "reference": conductors.REFERENCE["key"]})


@app.route("/api/pattern")
def api_pattern():
    """Where the energy goes, and how much band you get - for one antenna."""
    kind = request.args.get("type", "dipole")
    try:
        mhz = float(request.args.get("mhz", "14.2"))
        height_ft = float(request.args.get("height", "35"))
    except ValueError:
        abort(400)
    if kind not in patterns.ANTENNA_Q or not 0.1 <= mhz <= 3000:
        abort(400)
    lam_ft = 983.571 / mhz
    height_wl = max(0.0, height_ft / lam_ft)
    try:
        heading = float(request.args.get("heading", "0")) % 360
    except ValueError:
        heading = 0.0
    try:
        slope = max(0.0, min(89.0, float(request.args.get("slope", "0"))))
    except ValueError:
        slope = 0.0
    spec = patterns.ANTENNA_Q[kind]
    # A terminated wire's pattern depends on how many wavelengths long it
    # is and how high it is hung, so those travel with its kind.
    try:
        length_ft = float(request.args.get("length") or 0) or None
    except ValueError:
        length_ft = None
    if length_ft is not None and not 20.0 <= length_ft <= 2000.0:
        abort(400)
    # Where a terminated wire's ends are tied off - its posts, a fence, a
    # tree - when the Lab has said; the handbook's 6 ft posts otherwise.
    try:
        end_ft = float(request.args.get("ends")) if request.args.get("ends") else None
    except ValueError:
        end_ft = None
    if end_ft is not None:
        end_ft = max(0.0, min(end_ft, max(0.0, (height_ft or 0.0) - 0.5)))
    kind = patterns.laid(kind, length_ft, height_ft, mhz, end_ft)
    # One SWR for one height: the curve reads the resistance the heights
    # table prints for this height. The Lab sends a V's effective height,
    # below its apex, and its droop.
    try:
        droop = max(0.0, min(60.0, float(request.args.get("droop") or antenna_advice.DEFAULT_DROOP_DEG)))
    except ValueError:
        droop = antenna_advice.DEFAULT_DROOP_DEG
    feed_r = antenna_advice.feed_r_at(str(kind), height_wl, droop, mhz=mhz)
    # A fatter element is a lower-Q element and a lower-Q element holds its
    # SWR across more of the band. The bowtie is left alone: its Q already
    # comes from the width of the triangle, and scaling that by the gauge of
    # the wire round the edge would count the same thing twice.
    conductor = request.args.get("conductor") or conductors.REFERENCE["key"]
    made_of = conductors.describe(conductor, mhz)
    if kind != "bowtie" and made_of["q_scale"] != 1.0:
        spec = dict(spec, q=spec["q"] * made_of["q_scale"])

    # What this antenna can actually work decides who its neighbours are. An
    # NVIS wire does not reach Europe, so putting Europe on its compass would
    # invite somebody to turn an antenna to chase a contact it cannot make.
    nvis = request.args.get("nvis") in ("1", "true", "yes")
    use = request.args.get("use") or antenna_advice.default_use(mhz)

    connection = conn()
    place = qth_for(connection, db.get_profile(connection))
    # The F2 layer sits lower by day than by night, and that changes how far
    # one hop reaches - so the answer depends on the hour where the station
    # is, not on the server's idea of noon.
    # Three states where the operator is, then the one bit the hop geometry
    # actually wants. The F2 peak has a day height and a night height and no
    # third one, and by the gray line it is already rising - so gray counts as
    # night here. That is the only consumer left that a boolean genuinely fits.
    sun = (reachout.sun_state(place["lat"], place["lon"])
           if place.get("lat") is not None and place.get("lon") is not None
           else "lit")
    day = sun == "lit"

    # Near-vertical incidence lives or dies on whether the frequency is under
    # the critical frequency, so it gets the measured one rather than a rule of
    # thumb. Both lookups are cheap and neither is allowed to break the antenna
    # tool: the snapshot is cached for fifteen minutes and the sonde is read
    # from cache only, and if either is missing the model says so and falls
    # back to the 300-mile average.
    fof2 = hmf2 = snap_hmf2 = None
    # Every HF answer, not only NVIS: a lobe that leaves steeper than the
    # sky returns tonight does not land at all, and the Lab said where it
    # would land while the reach map, reading the same sky, drew it dark.
    if nvis or use == "regional" or mhz < 30.0:
        try:
            snap = propagation.snapshot(lat=place.get("lat"), lon=place.get("lon"))
            if snap.get("ok"):
                fof2 = snap.get("fof2")
                snap_hmf2 = snap.get("hmf2")
        except Exception:
            log.info("no space weather for the NVIS footprint", exc_info=False)
        try:
            if place.get("lat") is not None:
                near = ionosonde.nearest(place["lat"], place["lon"], offline=True)
                if near and near["distance_km"] <= propagation.CALIBRATION_KM:
                    hmf2 = near["hmf2"]
        except Exception:
            pass

    # A hop's skip is the reach map's when it is the reach map's question: the
    # layer at the reading's height, or 300 km, as the map takes it - not the
    # day-or-night figure the Lab's own geometry would otherwise use.
    if not (nvis or use == "regional") and fof2 and hmf2 is None:
        hmf2 = float(snap_hmf2 or propagation.HMF2_DEFAULT)
    span = patterns.qualify(
        patterns.reach(kind, use, mhz, height_ft, nvis, slope, day, fof2, hmf2),
        mhz)

    dx = []
    if place.get("lat") is not None and place.get("lon") is not None:
        # With the layer height, so each place is scored at the angle that
        # actually reaches it rather than along the ground.
        dx = patterns.targets(place["lat"], place["lon"], kind, heading, span,
                              hmf2=hmf2)
        # Ask OpenStreetMap what is really around this QTH, once, for next
        # time. In the background: a pattern is not worth waiting on a web
        # service for, and the bundled list answers well enough meanwhile.
        if span.get("radius_km"):
            places.refresh_in_background(place["lat"], place["lon"],
                                         span["radius_km"])

    # On FM above 50 MHz the repeater is what does the reaching, and saying so
    # without naming one was the least useful true sentence in the program.
    reps, reps_from, coverage = [], None, None
    if use in ("local", "digital") and place.get("lat") is not None:
        reps, reps_from = repeaters.nearby(place["lat"], place["lon"], mhz,
                                           height_ft=height_ft, conn=connection)
        coverage = repeaters.coverage(place["lat"], place["lon"])
        for row in reps:
            field = patterns.field_at(kind, row["bearing"], heading)
            row["field"] = round(field, 4)
            row["db"] = patterns.db(field)

    return jsonify({
        "type": kind, "mhz": mhz, "height_ft": height_ft,
        "height_wl": round(height_wl, 3), "heading": heading,
        # The antenna's Q at this frequency, which for a screwdriver is not
        # the table's figure - see patterns.Q_SCALES_WITH_BAND.
        "shape": spec["shape"], "q": round(patterns.base_q(kind, mhz), 1),
        "fed": spec["fed"],
        "elevation": patterns.elevation(kind, height_wl, slope_deg=slope, mhz=mhz),
        # The plot's own curve: the whole vertical plane rather than the
        # quadrant above, so an antenna with two lobes is drawn with two.
        # "elevation" is kept beside it because the quadrant is what the
        # takeoff figures are read from and what the printed sheet uses.
        "elevation_cut": patterns.elevation_slice(
            kind, height_wl, slope_deg=slope, mhz=mhz, heading=heading),
        "front_to_back_db": patterns.front_to_back_db(kind),
        # A terminated wire's gain depends on the band, so it comes from the
        # model here rather than from a figure in the page's table.
        "gain_dbi": (patterns.travelling_gain_dbi(kind, height_wl, mhz)
                     if patterns.is_travelling(kind) else None),
        "length_wl": (round(kind.length_ft / lam_ft, 2)
                      if patterns.is_travelling(kind) else None),
        "ground": "average",
        # Two slices of the same pattern, because one of them on its own
        # has been misleading people. "azimuth" is along the ground, which
        # is where a wire's nulls are deepest and where a low wire radiates
        # least; "azimuth_lobe" is cut at the angle this antenna actually
        # works at. For a low NVIS wire the first is a figure-of-eight and
        # the second is very nearly a circle, and that gap is the answer to
        # "which way should I string it".
        "azimuth": patterns.azimuth(kind, heading),
        # Over the same ground the elevation plot above is drawn on. Asked
        # without the frequency it answered about perfect ground, which put
        # every vertical's takeoff at zero degrees - along the horizon,
        # where real earth leaves nothing at all.
        "main_lobe_deg": patterns.main_lobe(kind, height_wl, slope, mhz=mhz),
        "azimuth_lobe": patterns.azimuth(
            kind, heading,
            elev_deg=patterns.main_lobe(kind, height_wl, slope, mhz=mhz)),
        "slope": slope,
        "swr": patterns.swr_curve(kind, mhz, q=patterns.base_q(kind, mhz), r=feed_r),
        "bandwidth": patterns.usable_bandwidth(
            kind, mhz, q=patterns.base_q(kind, mhz), r=feed_r),
        # The resistance the curve was drawn with, and where it came from:
        # the height, where the heights table knows it, else the type's own.
        "feed_r": round(feed_r, 1) if feed_r is not None else patterns.ANTENNA_Q[kind]["r"],
        "feed_r_from": "height" if feed_r is not None else "type",
        "conductor": made_of,
        "dx": dx, "qth": place.get("grid") or place.get("short") or "",
        "qth_source": place.get("source") or "saved",
        "qth_age_s": place.get("age_s"),
        "qth_position": place.get("position"),
        "reach": span, "use": use,
        "daytime": day, "sun": sun,
        # When the compass comes back empty, an empty compass is not the whole
        # answer - what to do instead is.
        "instead": (patterns.advise_empty(span, mhz, kind, height_ft, use,
                                          bundled=span.get("places_from") == "bundled")
                    if not dx and not reps and span["kind"] != "satellite"
                    else []),
        "repeaters": reps, "repeaters_from": reps_from,
        "repeater_coverage": coverage,
        "repeater_radius_km": round(repeaters.horizon_km(height_ft)),
    })


@app.route("/api/smith")
def api_smith():
    """One antenna on one feedline, as the chart sees it."""
    try:
        r = float(request.args.get("r", "50"))
        x = float(request.args.get("x", "0"))
        mhz = float(request.args.get("mhz", "14.2"))
        feet = float(request.args.get("feet", "100"))
        watts = float(request.args.get("watts", "100"))
    except ValueError:
        abort(400)
    line = request.args.get("line", "rg213")
    if line not in smith.LINES:
        abort(400)
    if not (0.1 <= mhz <= 3000 and 0 <= feet <= 5000 and r >= 0 and watts > 0):
        abort(400)
    return jsonify(smith.analyse(r, x, line, mhz, feet, watts))


@app.route("/api/vna/sweep")
def api_vna_sweep():
    """What an instrument would show, for an antenna nobody has built yet."""
    try:
        f0 = float(request.args.get("f0", "14.2"))
        center = float(request.args.get("center") or f0)
        span = float(request.args.get("span", "0.14"))
        feet = float(request.args.get("feet", "0"))
        points = int(request.args.get("points", vna.DEFAULT_POINTS))
        q = request.args.get("q")
        q = float(q) if q else None
        # The feed resistance at the height it hangs, which the Lab's
        # pattern answer gave, so the trace and the curve read the same.
        r = request.args.get("r")
        r = float(r) if r else None
    except ValueError:
        abort(400)
    kind = request.args.get("kind", "dipole")
    line = request.args.get("line", "rg8x")
    if line not in smith.LINES or not (0.1 <= f0 <= 3000 and 0.1 <= center <= 3000):
        abort(400)
    if r is not None and not 1.0 <= r <= 2000.0:
        abort(400)
    return jsonify(vna.sweep(kind, f0, line, feet, center, span, points, q, r))


@app.route("/api/vna/ports")
def api_vna_ports():
    """Anything on the USB bus that might be an instrument."""
    found, error = nanovna.candidates()
    return jsonify({"ports": found, "error": error})


@app.route("/api/vna/identify")
def api_vna_identify():
    """Open one port and ask it what it is."""
    device = request.args.get("device") or ""
    if not host.is_serial_device(device):
        abort(400)
    info, error = nanovna.identify(device)
    return jsonify({"ok": info is not None, "info": info, "error": error})


@app.route("/api/vna/firmware")
def api_vna_firmware():
    """What ELMER knows about a V2's firmware, and - only when asked with
    online=1, on the operator's press - whether the vendor's page lists
    something newer. Nothing is ever written to the instrument from here."""
    device = request.args.get("device") or ""
    if not host.is_serial_device(device):
        abort(400)
    info, error = nanovna.identify(device)
    if info is None or info.get("family") != "v2" or info.get("bootloader"):
        return jsonify({"ok": False, "error": error or "this is not a V2 running its firmware"})
    out = {"ok": True, "model": info.get("model"), "updates": info.get("updates")}
    if request.args.get("online") == "1":
        page, page_error = nanovna.firmware_page_check(info.get("hardware_revision"))
        out["page"], out["page_error"] = page, page_error
    return jsonify(out)


@app.route("/api/vna/controls")
def api_vna_controls():
    """What may be asked of an instrument, and what each one costs."""
    return jsonify({"controls": nanovna.offered(),
                    "standards": nanovna.CAL_STANDARDS,
                    "slots": nanovna.MAX_SLOT})


@app.route("/api/vna/control", methods=["POST"])
def api_vna_control():
    """Change one thing on the instrument.

    Local only, and for the same reason the update controls are: reading an
    instrument from a phone across the room is harmless, and wiping its
    calibration from one is a decision that belongs to somebody standing in
    front of the bench it is on.
    """
    _local_json_or_403()
    body = request.get_json(silent=True) or {}
    device = body.get("device") or ""
    if not host.is_serial_device(device):
        abort(400)
    result, error = nanovna.control(device, body.get("action") or "",
                                    body.get("value"),
                                    confirmed=bool(body.get("confirmed")))
    return jsonify({"ok": result is not None, "result": result,
                    "error": error})


@app.route("/api/vna/measure")
def api_vna_measure():
    """One real sweep off the instrument. Slow, so it is asked for explicitly."""
    device = request.args.get("device") or ""
    if not host.is_serial_device(device):
        abort(400)
    try:
        start = float(request.args.get("start", "14.0"))
        stop = float(request.args.get("stop", "14.35"))
        points = int(request.args.get("points", "101"))
    except ValueError:
        abort(400)
    got, error = nanovna.measure(device, start, stop, points)
    if error:
        log.info("vna sweep failed: %s", error)
    # Held where another page can find it. The Smith chart is no longer a tab
    # of the same document as the instrument, and a measurement that lived in
    # the page that took it could not cross that.
    if got is not None:
        sweeps.keep(got)
    return jsonify({"ok": got is not None, "sweep": got, "error": error})


@app.route("/api/vna/last")
def api_vna_last():
    """The last sweep the instrument gave this station, if there is one.

    Read by the Smith chart, which lives on a different page from the VNA now
    and so cannot be handed the trace directly. Anyone on the network may look
    at what the antenna measured; only a browser on the machine itself can
    make the instrument do anything, which is the split the control endpoint
    already draws.
    """
    return jsonify({"sweep": sweeps.last()})


@app.route("/api/vna/s1p", methods=["POST"])
def api_vna_s1p():
    """A measured sweep as Touchstone, for every other program that reads it.

    The rows come from the browser, which is the opposite of how the antenna
    sheet works and is right here for the same reason it is wrong there: a
    sheet is computed and can always be recomputed, where a sweep is a
    measurement and exists only where it was taken. Recomputing it would mean
    sweeping the instrument again, which would be a different measurement.
    """
    body = request.get_json(force=True) or {}
    rows = body.get("rows") or []
    if not isinstance(rows, list) or not rows:
        abort(400, "no sweep to export")
    if len(rows) > 5000:
        abort(400, "that is not a sweep")
    try:
        text = touchstone.s1p(rows, z0=float(body.get("z0") or 50.0),
                              device=body.get("device") or None,
                              note=body.get("note") or None)
    except (TypeError, ValueError) as exc:
        abort(400, str(exc))
    low = min(float(r["mhz"]) for r in rows if r.get("mhz") is not None)
    high = max(float(r["mhz"]) for r in rows if r.get("mhz") is not None)
    name = touchstone.filename(low, high)
    log.info("touchstone export: %d points, %.3f-%.3f MHz", len(rows), low, high)
    return Response(text, mimetype="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{name}"'})


# Two eight-foot loaded whips end to end, no ground path between them: the
# measured 10 dB on 40 m (Virginia RACES, 2001-02) works back to about 24 ohms
# of loss in the pair, and the Lab's calculator starts from the same figure.
PAIR_COIL_OHMS = 24.0


def _adapt_for(mhz, kind, cut, height, site, use):
    """adapt.plan for the Lab: where the operator is reaching - a place they
    typed, or the distance their use implies - and the sky over the QTH."""
    from . import adapt
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    km, said = None, None
    text = (request.args.get("to") or "").strip()
    if text:
        try:
            km, said = float(text.replace("mi", "").strip()) * 1.609344, f"{text.strip()}"
            if "km" in text:
                km, said = float(text.replace("km", "").strip()), text.strip()
        except ValueError:
            there = pathto.resolve_to(text)
            if there and there.get("lat") is not None and place.get("lat") is not None:
                km = geo.distance_km(place["lat"], place["lon"], there["lat"], there["lon"])
                said = there.get("short") or there.get("name") or text
    snap = None
    if place.get("lat") is not None:
        try:
            got = propagation.snapshot(lat=place["lat"], lon=place["lon"])
            snap = got if got.get("ok") else None
        except Exception:                       # the sky must never cost the advice
            log.info("adapt: no sky for the path", exc_info=False)
    try:
        watts = float(request.args.get("watts") or 100)
    except ValueError:
        watts = 100.0
    return adapt.plan(mhz, kind, cut, height_ft=height, site=site,
                      license_class=request.args.get("class") or _class_held() or "Technician",
                      watts=watts, km=km, reach_said=said, use=use, snap=snap)


def _have_ft(text):
    """A height typed on the Lab's form, in feet, or None."""
    try:
        v = float(text) if text else None
    except ValueError:
        return None
    return v if v and 0 < v < 2000 else None


@app.route("/api/antenna-advice")
def api_antenna_advice():
    """What to put up here, and why - for a licensee who has not built one yet."""
    try:
        mhz = float(request.args.get("mhz", ""))
    except ValueError:
        abort(400)
    if not 0.1 <= mhz <= 300000:
        abort(400)
    # Which floor a flat's balcony is on: the tenth is not the first.
    try:
        floor = int(request.args.get("floor") or 0) or None
    except ValueError:
        floor = None
    out = antenna_advice.recommend(
        mhz, use=request.args.get("use"), kind=request.args.get("kind"),
        site=request.args.get("site") or None, floor=floor,
        unit=units.system(db.get_profile(conn())["settings"].get("units"))["key"],
        # The height on the operator's form, when they evaluate their own:
        # it outranks what such a site usually allows.
        have_ft=_have_ft(request.args.get("height")))
    # Where the feed matches, for a horizontal wire: the heights the curve
    # does something at, marked reachable or not by what the site allows.
    # Where else this antenna is resonant, and whether that is a band an
    # operator may use. It is the whole case for an end-fed and the usual
    # surprise for a dipole - 40 m gives 15 and not 20 - and neither was
    # anywhere on the page.
    # The operator's own height, when "Evaluate this setup" sends it: judged
    # beside ELMER's and never put in its place.
    if request.args.get("height"):
        out["yours"] = antenna_advice.judge_height(out.get("type"), mhz, out.get("use"),
                                                   request.args.get("height"), out.get("height_ft"))
    # Whether it fits, lengthwise, where they live: a small lot was handed
    # 250 ft of terminated wire on 160 m without a word. The operator's own
    # height and wire length when they have said them, else ELMER's.
    def _num(name):
        try:
            return float(request.args.get(name)) if request.args.get(name) else None
        except ValueError:
            return None
    fit_height = _num("height") or out.get("height_ft")
    fit_droop = _num("droop") if out.get("type") == "invertedv" else None
    out["fit"] = antenna_advice.fit(out.get("type"), mhz, request.args.get("site") or None,
                                    height_ft=fit_height, length_ft=_num("length"), droop_deg=fit_droop,
                                    end_ft=_num("ends"))
    # The manuals' own plans for this antenna, in their words (manuals.py).
    out["plans"] = manuals.plans_for(out.get("type"), mhz)
    # The antenna that is up, when it is cut for another band: how to get it
    # onto this one, which modes then close the path, and the other bands
    # where it already works. Never allowed to cost the advice.
    cut = _num("cut")
    if cut:
        try:
            out["adapt"] = _adapt_for(mhz, out.get("type"), cut, fit_height,
                                      request.args.get("site") or None, out.get("use"))
        except (KeyError, TypeError, ValueError, OSError) as exc:
            log.warning("adapt: %s for %s cut for %s", exc, out.get("type"), cut)
    out["harmonics"] = antenna_advice.harmonics(out.get("type"), mhz)
    out["harmonic_words"] = antenna_advice.harmonic_words(out.get("type"), mhz)
    if out.get("type") in ("dipole", "invertedv", "bowtie", "loop"):
        site = request.args.get("site") or ""
        # The droop, for a V, and nothing for anything else. A V's legs
        # lower its free-space resistance and hang the wire below its own
        # apex, so its table is not a dipole's with a different heading -
        # at 35 degrees the 50 ohm height is a 69 ft apex where a flat
        # wire wants 45, and the 73 ohm landmark does not exist at all.
        # Taken from the Lab's own slider, so somebody can set the angle
        # they will actually tie and read the heights for it.
        try:
            droop = max(0.0, min(60.0, float(request.args.get("droop") or 0.0)))
        except ValueError:
            droop = 0.0
        if out.get("type") != "invertedv":
            droop = 0.0
        elif not request.args.get("droop"):
            droop = antenna_advice.DEFAULT_DROOP_DEG
        # How high this person can actually get a wire. With no site said
        # this used to be no ceiling at all, so the table offered 276 ft on
        # 80 m as an ordinary choice and the graph spent four fifths of its
        # width above anything anybody builds. See reach_for().
        reach = antenna_advice.reach_for(site, floor)
        out["heights"] = antenna_advice.matching_heights(mhz, reach, droop)
        out["height_curve"] = antenna_advice.height_curve(mhz, top_ft=reach,
                                                          droop_deg=droop)
        out["reach_ft"] = reach
        out["droop_deg"] = droop
        out["free_space_ohms"] = round(
            antenna_advice.v_free_space_ohms(droop) if droop
            else antenna_advice.FREE_SPACE_OHMS)
        out["centroid_drop_ft"] = round(
            antenna_advice.v_centroid_drop_wl(droop)
            * antenna_advice.wavelength_ft(mhz), 1) if droop else 0.0
        # Drooped to about 45 degrees a V's free-space resistance is 50 ohms
        # already, so the ground can only move it a few either way and the
        # coax matches at any height at all. The landmark table then has
        # nothing to say, and the absence is the finding rather than a gap:
        # this is the whole reason 45 degrees is the angle people tie.
        out["match_anywhere"] = bool(droop) and abs(out["free_space_ohms"] - 50) <= 4
        out["reach_assumed"] = not site or site == "apartment" and not floor
    # What the power asks of the parts. The conductor's diameter and material
    # come along so the heat in the wire is this wire's, not the default's.
    try:
        watts = float(request.args.get("watts") or 0)
    except ValueError:
        watts = 0.0
    if watts > 0:
        spec = next((c for c in conductors.CONDUCTORS
                     if c["key"] == request.args.get("conductor")), None)
        od = spec["od_mm"] if spec else 1.63
        sigma = spec.get("sigma", 1.0) if spec else 1.0
        coil, rrad = None, None
        if out.get("type") in ("whip", "screwdriver", "whipdipole"):
            try:
                # A pair is two of these in series, and the dipole's
                # radiation resistance is twice the monopole's; the ground
                # loss the single whip carries is not in the pair at all.
                if out["type"] == "whipdipole":
                    plan = whipbuild.plan(mhz, 8.0, loss_ohms=PAIR_COIL_OHMS)
                    coil, rrad = plan["loss_ohms"], 2 * plan["radiation_ohms"]
                else:
                    plan = whipbuild.plan(mhz, float(out.get("height_ft") or 8))
                    coil, rrad = plan.get("loss_ohms"), plan.get("radiation_ohms")
            except Exception:                    # a whip that cannot be planned
                coil = rrad = None
        out["power"] = antenna_advice.power_notes(
            out.get("type"), mhz, watts, od, sigma, coil, rrad,
            material=(spec or {}).get("material", "copper"))
    return jsonify(out)


@app.route("/api/antenna/pdf", methods=["POST"])
def api_antenna_pdf():
    """The antenna sheet: what to cut, how high, and what to expect.

    The browser sends the choices and nothing else - the sheet recomputes every
    figure from the same modules the page drew from, so a printout can never
    quietly disagree with the screen it was made from.
    """
    body = request.get_json(force=True) or {}
    try:
        mhz = float(body.get("mhz", ""))
        height_ft = float(body.get("height", 35))
    except (TypeError, ValueError):
        abort(400, "a frequency and a height are needed")
    kind = body.get("kind") or "dipole"
    if kind not in patterns.ANTENNA_Q:
        abort(400, "unknown antenna")
    if not 0.1 <= mhz <= 300000:
        abort(400, "frequency out of range")
    if not 0.0 <= height_ft <= 2000.0:
        abort(400, "height out of range")
    conductor = body.get("conductor") or "wire14"
    if conductor not in conductors.INDEX:
        conductor = "wire14"
    site = body.get("site") or "house"
    if site not in antenna_advice.SITES:
        site = "house"
    # The license decides what is hatched over on the band bar at the top of
    # the sheet. Taking it from the profile rather than the request keeps the
    # sheet's answer to "may I transmit here" the same one every other page
    # gives, rather than one the browser could ask for.
    settings = db.get_profile(conn())["settings"]
    license_class = (settings.get("license_class")
                     or (settings.get("license") or {}).get("license_class")
                     or "Technician")
    # The station's latitude, for the footprint's typical day and night sky;
    # none set, and the sheet says it drew a mid-latitude one.
    try:
        lat = qth_for(conn(), db.get_profile(conn())).get("lat")
    except Exception:
        log.info("no QTH for the sheet's footprint; drawing a mid-latitude sky", exc_info=False)
        lat = None
    spare = _spare_card("antenna")
    pdf = antennapdf.build(kind, mhz, height_ft, conductor, site,
                           use=body.get("use") or None, spare=spare,
                           callsign=profile_callsign() or "",
                           license_class=license_class,
                           unit=units.system(settings.get("units"))["key"], lat=lat)
    title = (antenna_advice.TYPES.get(kind) or {}).get("title", kind)
    name = f"antenna-{kind}-{mhz:.3f}mhz.pdf".replace(" ", "-")
    log.info("antenna sheet PDF: %s at %.3f MHz, %.0f ft, %s",
             kind, mhz, height_ft, conductor)
    row = prints.keep(pdf, name, "antenna",
                      f"{title} - {mhz:.3f} MHz, {units.say_ft(height_ft, settings.get('units'))}",
                      {"kind": kind, "mhz": mhz, "height": height_ft,
                       "conductor": conductor, "site": site, **_card_meta(spare)})
    return _print_reply(row, _wants_raw(body))


@app.route("/api/personal")
def api_personal():
    """FRS, GMRS, MURS and CB: channels, law and conventions, for the band
    plan page and anything else that meets a frequency it does not own -
    and the GMRS repeaters within reach of the QTH, where ELMER holds any."""
    out = personal.for_bandplan()
    connection = conn()
    place = qth_for(connection, db.get_profile(connection))
    out["gmrs_repeaters"] = []
    if place.get("lat") is not None:
        try:
            rows, _ = repeaters.nearby(place["lat"], place["lon"], None, limit=6, conn=connection, service="gmrs")
            out["gmrs_repeaters"] = [{**{k: r.get(k) for k in ("call", "output", "tone", "where", "miles", "bearing", "approx")},
                                      "reach": repeaters.reach_words(r["km"])}
                                     for r in rows]
            out["gmrs_source"] = _
            out["gmrs_credit"] = repeaters.RB_CREDIT if _ and repeaters.RB_SOURCE in _ else None
        except Exception:                          # never at the page's expense
            log.exception("gmrs repeaters")
    out["gmrs_license"] = gmrs_license_for(connection) or None
    return jsonify(out)


@app.route("/api/nifog")
def api_nifog():
    """The interoperability channels: fetched, or read from the copy that
    came with ELMER. Never fetches on a page load. `book` is the guide in
    the Library, to be read there."""
    from elmer import nifog
    record = nifog.load()
    book = library.shipped_name("nifog")
    if not record:
        return jsonify({"have": False, "page": nifog.SAFECOM_PAGE, "book": book})
    return jsonify({"have": True, "version": record.get("version"),
                    "dated": record.get("dated"), "fetched": record.get("fetched"),
                    "source": record.get("source"), "provenance": nifog.provenance(record),
                    "url": record.get("url"), "count": record.get("count"),
                    "bands": nifog.by_band(record), "page": nifog.SAFECOM_PAGE, "book": book})


@app.route("/api/privileges")
def api_privileges():
    """What may actually be transmitted here, by this class, on this frequency.

    ELMER already holds 97.301 and 97.305 in full; this is what lets the rest
    of the program act on them rather than merely display them. A tool that
    knows a General may not use 14.200 and lets one be entered anyway is not
    neutral - it has quietly endorsed the operation.
    """
    try:
        mhz = float(request.args.get("mhz", ""))
    except ValueError:
        abort(400)
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    license_class = (request.args.get("class") or _class_held() or "")
    result = bandplan.privilege_at(mhz, license_class)

    # What this class may use on this band, whether or not it may use *here*.
    # Saying no without saying what instead leaves somebody to go and look it
    # up, and the thing they came for was the answer. The suggestion is the
    # middle of the widest segment they do have, which is where a calculator
    # can be pointed with one press.
    segments, suggest = [], None
    if result["band"] and license_class:
        for low, high, terms in bandplan.privileges_for(result["band"],
                                                        license_class):
            segments.append({"low": low, "high": high, "terms": terms})
        if segments and not result["allowed"]:
            widest = max(segments, key=lambda seg: seg["high"] - seg["low"])
            suggest = round((widest["low"] + widest["high"]) / 2.0, 3)
    result["band_segments"] = segments
    result["suggest_mhz"] = suggest
    result["classes"] = list(bandplan.CLASSES)
    # Outside the amateur bands the honest answer is still an answer: the
    # frequency is very often somebody else's channel, and saying whose is
    # what stops "not in a US amateur band" reading as "not a frequency".
    result["service"] = (None if result["in_band"]
                         else personal.service_at(mhz))
    # What the profile holds, as well as what this answer was worked out for.
    # A page that has been handed a class - from the band plan, or by somebody
    # choosing one - should be able to say so rather than implying the profile
    # said it.
    result["profile_class"] = _class_held() or ""
    result["asked_class"] = request.args.get("class") or ""


    modes = []
    for key, (label, _duty) in rfexposure.MODE_DUTY.items():
        emission = rfexposure.MODE_EMISSION.get(key)
        if not result["in_band"] or not license_class:
            permitted, why = None, None          # nothing claimed either way
        elif not result["allowed"]:
            permitted, why = False, "not in this class's part of the band"
        elif emission is None:
            permitted, why = True, None          # tuning, wherever you may talk
        elif (emission == "phone" and result["phone_modes"] == ["usb"]
                and key not in ("ssb", "ssb_proc")):
            permitted = False
            why = ("only upper sideband is permitted here - 60 m carries USB "
                   "voice, CW and data and nothing else (47 CFR 97.305(c))")
        elif emission in result["emissions"]:
            permitted, why = True, None
        else:
            permitted = False
            why = (bandplan.EMISSION_LABELS.get(emission, emission)
                   + " is not permitted in this segment")
        caution = None
        # Legal by emission category is not the same as legal by bandwidth.
        if key == "fm" and result["in_band"] and mhz < 29.0:
            caution = ("FM below 29 MHz is outside normal practice and the "
                       "bandwidth rules - check before relying on it")
        modes.append({"key": key, "label": label, "emission": emission,
                      "permitted": permitted, "why": why, "caution": caution})

    result["modes"] = modes
    result["known_class"] = license_class in bandplan.CLASSES
    result["classes"] = bandplan.CLASSES
    return jsonify(result)


def _prefetch_regional(place):
    state = regional.state_for(place)
    if not state or not regional.readable(state):
        return
    import threading

    def run():
        try:
            regional.plan(state)
        except Exception as exc:                   # never at the page's expense
            log.debug("regional prefetch: %s", exc)
    threading.Thread(target=run, name="regional-prefetch", daemon=True).start()


_reach_cache = {}                      # (band, qth, reading) -> (made_at, map)
REACH_CACHE_S = 600


# Bands the reach map draws with no forecast at all: what opens them past
# line of sight - sporadic E, meteor scatter, ducting, aurora - is local,
# short-lived and not in the model, so a forecast would be made up. The map
# is the ground, the night and the QTH, and the spots on it are the evidence.
SPOTS_ONLY_BANDS = {"6m", "2m"}


def _reach_spots_only(name):
    """The reach map's frame for a band with no forecast: an empty grid, the
    sun for the night's shade, and the QTH - what the page needs to draw the
    spots in place, and nothing it would have to make up."""
    connection = conn()
    place = qth_for(connection, db.get_profile(connection))
    if place.get("lat") is None:
        return jsonify({"ok": False, "error": "no QTH - set one and the map has a here"}), 409
    when = datetime.now(timezone.utc)
    sun = celestial.sun_position(when)
    return jsonify({"ok": True, "spots_only": True, "band": name, "step": 90.0, "lat0": 90.0, "lon0": -180.0,
                    "rows": 3, "cols": 4, "window": False, "cells": [0] * 12, "night": [],
                    "sun": {"dec": round(sun["dec"], 3), "gha": round(sun["gha"], 3)}, "at": when.isoformat(),
                    "qth": {"lat": place["lat"], "lon": place["lon"], "short": place.get("short") or place.get("grid")}})


@app.route("/api/bandplan/reach")
def api_bandplan_reach():
    """Where the band reaches from here, now, as a coarse map - a model,
    from the reading the dashboard already has, cached ten minutes."""
    name = (request.args.get("band") or "").replace(" ", "")
    if name in SPOTS_ONLY_BANDS:
        return _reach_spots_only(name)
    mhz = next((f for n, f, _ in propagation.BANDS if n == name), None)
    if mhz is None or mhz > 30.0:
        return jsonify({"ok": False, "error": "no reach map for this band - the ionosphere is not what carries it"}), 404
    connection = conn()
    place = qth_for(connection, db.get_profile(connection))
    if place.get("lat") is None:
        return jsonify({"ok": False, "error": "no QTH - set one and the map has a here"}), 409
    snap = propagation.snapshot(lat=place["lat"], lon=place["lon"])
    if not snap.get("ok"):
        return jsonify({"ok": False, "error": snap.get("error") or "no reading"}), 503
    # From a park or a summit rather than from here, and at the hour of a
    # stop on a day out: `at` is a held reference, `when` a UTC time. The
    # sky is today's reading either way - the sun is the part that moves.
    when = None
    at_ref = (request.args.get("at") or "").strip().upper()
    if at_ref:
        held = references.find(at_ref)
        if not held or held.get("lat") is None:
            return jsonify({"ok": False, "error": f"{at_ref} is not in the held lists, so the map has no there"}), 404
        place = {"lat": held["lat"], "lon": held["lon"], "short": at_ref, "grid": held.get("grid") or ""}
    if request.args.get("when"):
        try:
            when = datetime.fromisoformat(request.args["when"].upper().replace("Z", "+00:00"))
            when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        except ValueError:
            abort(400, "when is a UTC time, like 2026-11-29T15:00:00Z")
    # A zoomed view asks for its window at a finer step: top, bottom, left
    # and span in degrees. Capped at a few thousand cells however it is
    # asked, so a Pi is never asked for more than it can do in a second.
    window, step = None, propagation.REACH_STEP
    if request.args.get("top") is not None:
        try:
            top = max(-90.0, min(90.0, float(request.args.get("top"))))
            bottom = max(-90.0, min(top - 0.5, float(request.args.get("bottom"))))
            left = float(request.args.get("left"))
            span = max(1.0, min(360.0, float(request.args.get("span"))))
            step = float(request.args.get("step") or 1.0)
        except (TypeError, ValueError):
            abort(400, "the window wants top, bottom, left and span in degrees")
        allowed = (5.0, 2.5, 1.0, 0.5, 0.25)
        step = min(allowed, key=lambda s_: abs(s_ - step))
        while ((top - bottom) / step + 1) * (span / step + 1) > 4000 and step < 5.0:
            step = allowed[allowed.index(step) - 1]
        window = (round(top, 2), round(bottom, 2), round(left, 2), round(span, 2))
    mode = "round" if request.args.get("mode") == "round" else "oneway"
    # The operator's own antenna, as the Lab remembers it - its kind and
    # its height in feet, turned into wavelengths here for this band - and
    # the power. None of it is required; without a kind the map is the
    # sky alone, and says so.
    antenna = None
    kind = str(request.args.get("antenna") or "").strip().lower()
    if kind and kind != "none" and kind in patterns.ANTENNA_Q:
        try:
            height_ft = max(0.0, min(500.0, float(request.args.get("height") or 30.0)))
        except (TypeError, ValueError):
            height_ft = 30.0
        heading = None
        if str(request.args.get("heading") or "").strip() != "":
            try:
                heading = float(request.args.get("heading")) % 360.0
            except (TypeError, ValueError):
                heading = None
        ground = str(request.args.get("ground") or "average").lower()
        try:
            length_ft = (max(20.0, min(2000.0, float(request.args.get("length"))))
                         if request.args.get("length") else None)
        except (TypeError, ValueError):
            length_ft = None
        try:
            end_ft = float(request.args.get("ends")) if request.args.get("ends") else None
        except (TypeError, ValueError):
            end_ft = None
        antenna = patterns.reach_antenna(kind, mhz, height_ft=height_ft, heading=heading, ground=ground,
                                         length_ft=length_ft, end_ft=end_ft)
    try:
        watts = max(0.1, min(1500.0, float(request.args.get("watts") or 100.0)))
    except (TypeError, ValueError):
        watts = 100.0
    # The mode sets what the far end needs above the noise, so it sets the
    # ground wave's reach; and on 11 m it sets the lawful power too - 4 W
    # carrier on AM or FM, 12 W PEP on SSB - whatever the box said.
    emission = str(request.args.get("emission") or "ssb").lower()
    if emission not in groundwave.MODES:
        emission = "ssb"
    watts, emission, watts_cap = propagation.lawful(name, watts, emission)
    # FM only where the rules let the class being read transmit it
    # (bandplan.fm_permission, which quotes them). Out of bounds, there is no
    # map to draw: a picture of how far an emission would carry that the
    # station may not transmit is the kind of answer that invites the
    # transmission. The rule comes back instead, for the page's owl.
    if emission == "fm":
        cls = request.args.get("class") or _own_class() or "Extra"
        if cls not in bandplan.CHOICES:
            cls = _own_class() or "Extra"
        shown = next((b["name"] for b in list(bandplan.BANDS) + list(bandplan.PERSONAL_BANDS)
                      if b["name"].replace(" ", "") == name), name)
        permission = bandplan.fm_permission(shown, cls)
        if not permission["permitted"]:
            return jsonify({"ok": False, "out_of_bounds": permission, "band": shown, "class": cls,
                            "error": "FM is out of bounds here - " + permission["why"]})
    # The map weighs an antenna by the angles it sends power at, not by how
    # much of the power it sends at all, which for every other antenna here
    # is most of it. A rubber duck's is not: its measured gap to a
    # quarter-wave whip (antenna_advice.TYPES["duck"]) is charged as power
    # that never leaves the radio, so the map draws a duck, not a vertical.
    antenna_loss_db = antenna_advice.DUCK_LOSS_DB if antenna and kind == "duck" else 0.0
    radiated = watts * 10.0 ** (-antenna_loss_db / 10.0)
    key = (name, round(place["lat"], 1), round(place["lon"], 1), when.isoformat() if when else None,
           snap.get("fetched"), snap.get("muf"), window, step, mode,
           kind if antenna else "", round(antenna["height_ft"]) if antenna else 0, round(watts, 1), emission,
           (round(antenna["heading"]) if antenna and antenna["heading"] is not None else None),
           bool(antenna and antenna.get("heading_assumed")),
           antenna["ground"] if antenna else "",
           round(antenna["length_ft"]) if antenna and antenna.get("length_ft") else 0,
           round(antenna["end_ft"], 1) if antenna and antenna.get("end_ft") is not None else None)
    hit = _reach_cache.get(key)
    if hit and time.time() - hit[0] < REACH_CACHE_S:
        return jsonify({"ok": True, "cached": True, **hit[1]})
    started = time.perf_counter()
    made = propagation.reach_map(mhz, place["lat"], place["lon"], snap, step=step, window=window, mode=mode,
                                 watts=radiated, antenna=antenna, emission=emission, when=when)
    made["watts_cap"] = watts_cap
    # Every figure on the map is at the power radiated, so they agree with
    # each other; the radio's own is kept beside it for the sentence.
    made["antenna_loss_db"] = antenna_loss_db
    made["watts_in"] = round(watts, 1)
    made["far_end"] = bandplan.far_end(next((b["name"] for b in bandplan.BANDS if b["name"].replace(" ", "") == name), name))
    if antenna:
        made["antenna"]["height_ft"] = antenna["height_ft"]
    if len(_reach_cache) > 12:            # the world map and a few windows; not a gallery
        _reach_cache.clear()
    _reach_cache[key] = (time.time(), made)
    log.debug("reach map for %s%s in %.0f ms", name, f" window {window} at {step}" if window else "",
              (time.perf_counter() - started) * 1000)
    return jsonify({"ok": True, "cached": False, "qth": {"lat": place["lat"], "lon": place["lon"],
                                                        "short": place.get("short") or place.get("grid")},
                    "from_ref": at_ref or None, "when": when.isoformat() if when else None, **made})


@app.route("/api/bandplan/allocation")
def api_bandplan_allocation():
    """What each license unlocks, by band group - the chart's numbers."""
    return jsonify(bandplan.allocation())


@app.route("/api/bandplan/regional/<state>")
def api_bandplan_regional(state):
    """The local coordinator's plan. 503 when it cannot be reached."""
    data = regional.plan(state, refresh=request.args.get("refresh") == "1")
    if not data:
        # Not an error, and it used to read like one. Only a handful of the
        # forty-odd coordinators publish a plan this can read, so for the rest
        # the useful answer is who to ask rather than a 503 - the operator
        # wanted their coordinator, and naming them is most of that.
        who = regional.for_state(state)
        return jsonify({
            "ok": False, "state": state.upper(),
            "coordinators": who,
            "error": ("no plan here yet for %s" % state.upper() if who
                      else "no coordinator listed for %s" % state.upper()),
        }), 200
    return jsonify({"ok": True, **data})


# ------------------------------------------------------------- printouts
# A PDF built here used to go straight into the browser's downloads folder,
# which on a Pi running full screen with no tabs and no address bar meant
# leaving ELMER to find a file manager. So the unit keeps what it prints and
# hands back where to look at it, and the looking happens inside the app.

def _spare_card(kind):
    """The card-in-the-spare-space for a sheet of this kind, or None when
    this account has cards on printouts off. See pdfcard.py."""
    settings = db.get_profile(conn())["settings"]
    cards = pdfcard.candidates(settings, kind)
    return None if cards is None else pdfcard.SpareCard(cards)


def _card_meta(spare):
    """What the shelf remembers about the card a sheet went out with."""
    if spare is None or spare.chosen is None:
        return {}
    card = spare.chosen
    log.info("printout card: %s (%s)", card["id"], card["deck"])
    return {"card": {"id": card["id"], "deck": card["deck"], "about": card["about"]}}


def _print_reply(row, raw=False):
    """Where to find a freshly built PDF - or, if asked, the PDF itself.

    The pages want the address, because they show it in the application rather
    than handing it to the desktop. Anything driving ELMER from a script wants
    the bytes, and asking for them with raw=1 still leaves a copy on the shelf.
    """
    if raw:
        pdf = prints.read(row["id"])
        return Response(pdf, mimetype="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{row["name"]}"',
            "Content-Length": str(len(pdf))})
    return jsonify({"ok": True, "id": row["id"], "name": row["name"],
                    "title": row["title"], "bytes": row["bytes"],
                    "view": url_for("print_view", print_id=row["id"]),
                    "file": url_for("print_file", print_id=row["id"])})


def _wants_raw(body):
    return (request.args.get("raw") == "1"
            or str(body.get("raw", "")).lower() in ("1", "true"))


@app.route("/prints")
def prints_page():
    """Everything this unit has printed, and a way to print it again."""
    settings = db.get_profile(conn())["settings"]
    return render_template("prints.html", shelf=prints.shelf(),
                           keep=prints.KEEP,
                           card_mode=settings.get("print_cards") or "off",
                           card_picks=settings.get("print_card_picks") or [],
                           **profile_block(conn()))


# --------------------------------------------------------------------------
# the library: the operator's own manuals, indexed
# --------------------------------------------------------------------------

def _my_awards(connection):
    """The badges this account holds, named and dated, oldest first, and
    how many are still to earn - for the Library's bottom shelf and the
    Lounge."""
    held = game.earned(connection)
    mine = [{"code": code, "name": name, "description": desc, "when": _award_when(held[code])}
            for code, name, desc in game.ACHIEVEMENTS if code in held]
    return {"earned": mine, "more": len(game.ACHIEVEMENTS) - len(mine)}


def _award_when(stamp):
    try:
        d = date.fromisoformat(str(stamp)[:10])
        return f"{d.day} {d:%B %Y}"
    except ValueError:
        return str(stamp or "")


@app.route("/library")
def library_page():
    """The shelf of manuals this operator owns, searchable to the page."""
    connection = conn()
    return render_template("library.html", shelf_path=str(library.SHELF),
                           topics=library.TOPICS, paper_kinds=papers.KINDS,
                           awards=_my_awards(connection),
                           # What this unit has built for somebody: the sheets
                           # lead the page, because a thing you made yourself
                           # is the thing most likely to be wanted again.
                           prints=prints.shelf(), keep=prints.KEEP,
                           **profile_block(connection))


@app.route("/api/awards/mine")
def api_awards_mine():
    """ELMER's own badges this account holds, for the shelf and the lounge."""
    return jsonify(_my_awards(conn()))


@app.route("/api/awards/print", methods=["POST"])
def api_awards_print():
    """One badge as a page for the wall, built on demand and kept on the
    print shelf; the reply says where it is. Only a badge held is printed:
    the page says it was earned, so it is."""
    body = request.get_json(silent=True) or {}
    code = str(body.get("code") or "").strip()
    if code not in game.ACHIEVEMENT_INDEX:
        abort(404, "no such badge")
    connection = conn()
    held = game.earned(connection)
    if code not in held:
        return jsonify({"ok": False, "message": "not earned yet - it is printed when it is"}), 409
    name, desc = game.ACHIEVEMENT_INDEX[code]
    profile = db.get_profile(connection)
    who = (profile.get("display_name") or profile.get("name") or "").strip()
    call = (profile.get("callsign") or "").strip()
    pdf = awardpdf.build(name, desc, who or call or "the operator", callsign=call,
                         when=_award_when(held[code]), code=code)
    row = prints.keep(pdf, f"award-{code}.pdf", "award", f"Award - {name}",
                      {"code": code, "who": who, "callsign": call})
    log.info("award printed: %s for %s", name, who or call or "the operator")
    return jsonify({"ok": True, "id": row["id"], "name": row["name"], "title": row["title"],
                    "view": url_for("print_view", print_id=row["id"]),
                    "pdf": url_for("print_file", print_id=row["id"])})


@app.route("/api/library")
def api_library():
    """What is in the Library, where each book is (the table or the shelf)
    and how current each index is. Reading only: indexing a thousand-page
    manual takes a while and is asked for."""
    tools = library.tools_present()
    return jsonify({"path": str(library.SHELF), "tools": tools,
                    "tools_note": None if tools["pdftotext"] else library.missing_tools_note(),
                    "shelf": library.catalogue(conn().user_id), "topics": library.topic_map(),
                    "mine": library.mine(conn()),
                    "reindex_days": library.REINDEX_DAYS})


@app.route("/api/library/index", methods=["POST"])
def api_library_index():
    """Index what is new or changed - or everything, or one book, if asked.

    Synchronous on purpose: the page that asked shows "indexing" until the
    answer comes, and the answer says what was read, what was kept and what
    could not be read, by name.
    """
    body = request.get_json(silent=True) or {}
    # The page reading stale books by itself, as it opens, is work nobody
    # asked for: it waits while the unit is busy with a game, a net, an exam
    # or somebody studying. The button is somebody asking, and always runs.
    if body.get("auto"):
        from . import activity
        reason = activity.busy()
        if reason:
            log.info("library: reading the stale books waits - the unit is busy with %s", reason)
            return jsonify({"deferred": reason})
    report = library.refresh(force=bool(body.get("force")),
                             only=body.get("only") or None)
    # The same shape as /api/library, tools included: the page repaints the
    # shelf from this answer, and an answer without the tools in it had the
    # page announce "nothing can be read" over three books it had just read.
    tools = library.tools_present()
    return jsonify({"report": report, "shelf": library.catalogue(conn().user_id),
                    "topics": library.topic_map(), "tools": tools,
                    "tools_note": None if tools["pdftotext"] else library.missing_tools_note()})


@app.route("/api/library/search")
def api_library_search():
    """The pages that say it: the table's, then the shelf's beneath."""
    q = (request.args.get("q") or "").strip()[:200]
    try:
        limit = max(1, min(100, int(request.args.get("limit") or 30)))
    except ValueError:
        limit = 30
    return jsonify(library.search(q, limit))


@app.route("/api/library/outline")
def api_library_outline():
    """The publisher's bookmarks for one book, as they are in the file."""
    name = request.args.get("name") or ""
    if library.book(name) is None:
        abort(404, "no such book")
    return jsonify({"name": name, "outline": library.outline(name)})


@app.route("/api/library/pointers")
def api_library_pointers():
    """Where a topic of ELMER's is in the operator's own books."""
    topic = request.args.get("topic") or ""
    if topic not in library.TOPICS:
        abort(400, "unknown topic")
    return jsonify({"topic": topic, "label": library.TOPICS[topic]["label"],
                    "pointers": library.pointers(topic)})


@app.route("/api/library/add", methods=["POST"])
def api_library_add():
    """Put a PDF on the shelf from the browser - a phone on the LAN can hand
    the Pi a manual without anybody finding a USB stick. The name is kept,
    made safe; the file is not read until it is indexed."""
    from werkzeug.utils import secure_filename
    up = request.files.get("file")
    if up is None or not up.filename:
        abort(400, "no file")
    name = secure_filename(up.filename)
    if not name.lower().endswith(".pdf"):
        abort(400, "only PDF manuals go on the shelf")
    head = up.stream.read(library.PDF_HEAD_BYTES)
    up.stream.seek(0)
    if not library.is_pdf(head):
        log.warning("library: refused %s - no PDF header in its first bytes: %r", name, head[:16])
        abort(400, "that is not a PDF")
    if name in library.manifest():
        # It would stand in front of the shipped copy, and the shelf would
        # stop being able to say which of the two it is showing.
        abort(409, "a book of that name ships with ELMER - rename your copy to add it")
    library.SHELF.mkdir(parents=True, exist_ok=True)
    target = library.SHELF / name
    up.save(target)
    if target.stat().st_size > library.MAX_PDF_MB * 1024 * 1024:
        target.unlink()
        abort(400, f"larger than {library.MAX_PDF_MB} MB - not a manual")
    log.info("library: %s added to the Library", name)
    # A book brought in is a book wanted: it goes on the table, even if one
    # of the same name was once returned to the shelf.
    if library.place(name) == "shelf":
        try:
            library.set_shelved(name, False)
        except OSError as exc:
            log.warning("library: %s added, but left on the shelf - the list would not save: %s", name, exc)
    # Whoever added it may take the file back out; everybody else reads it
    # here. A book of somebody's with no name on it is lent to nobody.
    try:
        library.set_added_by(name, conn().user_id)
    except OSError as exc:
        log.warning("library: %s added, but who added it was not saved - it is for reference only: %s", name, exc)
    report = library.refresh(only=name)
    # Whoever brought the manual has the radio, until they say otherwise.
    library.set_mine(conn(), name, True)
    return jsonify({"added": name, "report": report,
                    "shelf": library.catalogue(conn().user_id), "mine": library.mine(conn())})


@app.route("/api/library/mine", methods=["POST"])
def api_library_mine():
    """Mark a book as this person's, or not. The shelf stays shared."""
    body = request.get_json(silent=True) or {}
    pdf = library.book(body.get("name"))
    if pdf is None:
        abort(404, "no such book")
    have = library.set_mine(conn(), pdf.name, bool(body.get("mine", True)))
    return jsonify({"mine": have})


@app.route("/api/library/gear")
def api_library_gear():
    """What the shelf says this person has, for Make Contact."""
    return jsonify(library.shelf_gear(conn()))


@app.route("/api/library/remove", methods=["POST"])
def api_library_remove():
    """Delete a book from the unit, and its index with it. Only one somebody
    added, and only by them (or anybody, when nobody's name is on it). A book
    that came with ELMER and ELMER's own guide are never deleted: they can
    go on the shelf instead."""
    body = request.get_json(silent=True) or {}
    pdf = library.book(body.get("name"))
    if pdf is None:
        abort(404, "no such book")
    if library.is_shipped(pdf):
        # Part of the program: deleting it would dirty the checkout and the
        # next update would put it back. The shelf is what the operator wants.
        return jsonify({"ok": False, "shipped": True,
                        "error": "this book ships with ELMER - it can be returned to the shelf, not deleted"}), 409
    if library.is_guide(pdf):
        return jsonify({"ok": False, "guide": True,
                        "error": "the User's Guide stays in the Library - return it to the shelf if it is in the way"}), 409
    if not library.removable(pdf, conn().user_id):
        return jsonify({"ok": False, "error": "somebody else added this book - only they can remove it"}), 403
    pdf.unlink()
    library.refresh()                    # drops the orphaned index
    log.info("library: %s removed from the Library", pdf.name)
    if library.place(pdf.name) == "shelf":
        try:
            library.set_shelved(pdf.name, False)
        except OSError as exc:
            # Harmless: a name on the list with no book behind it is never shown.
            log.warning("library: %s stays on the shelved list: %s", pdf.name, exc)
    try:
        library.set_added_by(pdf.name, None)
    except OSError as exc:
        # Harmless: a name with no book behind it lends nothing.
        log.warning("library: %s stays on the list of who added what: %s", pdf.name, exc)
    return jsonify({"removed": pdf.name, "shelf": library.catalogue(conn().user_id)})


@app.route("/api/library/claim", methods=["POST"])
def api_library_claim():
    """"This is my copy": a book copied into the folder by hand, with nobody's
    name on it, becomes the presser's - theirs to take and to remove, and for
    reading here to everybody else. Once: a book with a name on it is refused."""
    body = request.get_json(silent=True) or {}
    pdf = library.book(body.get("name"))
    if pdf is None:
        abort(404, "no such book")
    if not library.claimable(pdf):
        return jsonify({"ok": False, "error": "this book already has an owner, or is free to take"}), 409
    try:
        library.set_added_by(pdf.name, conn().user_id)
    except OSError as exc:
        log.error("library: could not save who owns %s: %s", pdf.name, exc)
        return jsonify({"ok": False, "error": "the state directory would not take the change"}), 503
    log.info("library: %s claimed as their copy by user %s", pdf.name, conn().user_id)
    return jsonify({"ok": True, "shelf": library.catalogue(conn().user_id)})


@app.route("/api/library/shelve", methods=["POST"])
def api_library_shelve():
    """Return a book to the shelf, or bring it to the table. Any book, the
    operator's or one that ships with ELMER; for the unit, like the Library
    itself, and kept through updates."""
    body = request.get_json(silent=True) or {}
    pdf = library.book(body.get("name"))
    if pdf is None:
        abort(404, "no such book")
    try:
        library.set_shelved(pdf.name, bool(body.get("shelved", True)))
    except OSError as exc:
        log.error("library: could not save where %s is: %s", pdf.name, exc)
        return jsonify({"ok": False, "error": "the state directory would not take the change"}), 503
    return jsonify({"ok": True, "place": library.place(pdf.name), "shelf": library.catalogue(conn().user_id)})


@app.route("/library/read/<path:name>")
def library_read(name):
    """A manual, inside ELMER: the way back, the chapters, and the page.

    The kiosk's browser has no tab bar, so a PDF opened on its own is a wall
    with no door. This page keeps ELMER's bar above the browser's viewer,
    with Back and Escape, the publisher's chapters down the side, and - when
    it was reached from a search - the hits in this book, each a tap away.
    """
    pdf = library.book(name)
    if pdf is None:
        abort(404, "no such book")
    meta = next((b for b in library.catalogue(conn().user_id) if b["name"] == pdf.name), {})
    lend = library.lending(pdf, conn().user_id)
    try:
        page = max(1, int(request.args.get("page") or 1))
    except ValueError:
        page = 1
    query = (request.args.get("q") or "").strip()[:200]
    hits = []
    if query:
        # This book, wherever it is: one opened from the shelf is searched too.
        hits = library.search(query, limit=40, book_name=pdf.name)["hits"]
    # Where Back goes: the Library unless the caller said otherwise, and
    # only ever a page of this program's own.
    back = request.args.get("back") or "/library"
    if not back.startswith("/") or back.startswith("//"):
        back = "/library"
    return render_template("library_read.html", name=pdf.name,
                           title=meta.get("title") or pdf.stem, pages=meta.get("pages") or 0,
                           page=page, query=query, hits=hits,
                           outline=library.outline(pdf.name), back=back,
                           # The file itself - the browser's viewer, with its
                           # print and save - only where it may be taken.
                           lendable=lend != "reference",
                           # Whether the reader can draw the page itself (poppler
                           # is here) rather than trust the browser's viewer to
                           # open at it, which the Edge window does not.
                           draws=library.can_draw_pages())


# ---- the operator's own license papers: theirs, shown only to them

def _records_for(connection):
    """The FCC records ELMER holds for this person, by call, so a paper can
    be laid beside the record for the same callsign."""
    settings = db.get_profile(connection)["settings"]
    out = {}
    for rec in (settings.get("license"), settings.get("gmrs"), settings.get("commercial_license")):
        if rec and rec.get("callsign"):
            out[rec["callsign"]] = callsign.refresh_status(rec)
    return out


@app.route("/api/papers")
def api_papers():
    connection = conn()
    return jsonify({"kinds": papers.KINDS,
                    "held": papers.held(connection.user_id, _records_for(connection)),
                    "draws": library.can_draw_pages()})


@app.route("/api/papers/add", methods=["POST"])
def api_papers_add():
    """Keep a license PDF for the person signed in - and nobody else."""
    up = request.files.get("file")
    kind = (request.form.get("kind") or "").strip()
    if up is None or not up.filename:
        abort(400, "no file")
    if kind not in papers.KINDS:
        abort(400, "say which license it is")
    connection = conn()
    ok, message = papers.add(connection.user_id, kind, up.stream)
    if not ok:
        abort(400, message)
    return jsonify({"ok": True, "message": message,
                    "held": papers.held(connection.user_id, _records_for(connection))})


@app.route("/api/papers/remove", methods=["POST"])
def api_papers_remove():
    body = request.get_json(silent=True) or {}
    connection = conn()
    if not papers.remove(connection.user_id, body.get("kind") or ""):
        abort(404, "no such paper")
    return jsonify({"ok": True, "held": papers.held(connection.user_id, _records_for(connection))})


@app.route("/papers/<kind>")
def papers_page(kind):
    connection = conn()
    entry = next((e for e in papers.held(connection.user_id, _records_for(connection)) if e["kind"] == kind), None)
    if entry is None:
        abort(404, "no such paper of yours")
    return render_template("papers.html", kind=kind, label=papers.KINDS[kind], entry=entry,
                           draws=library.can_draw_pages(), **profile_block(connection))


@app.route("/papers/file/<kind>")
def papers_file(kind):
    pdf = papers.paper(conn().user_id, kind)
    if pdf is None:
        abort(404, "no such paper of yours")
    return send_from_directory(str(pdf.parent), pdf.name, mimetype="application/pdf", max_age=0,
                               as_attachment=bool(request.args.get("save")),
                               download_name=f"{kind}-license.pdf")


@app.route("/papers/page/<kind>/<int:n>.png")
def papers_page_image(kind, n):
    made = papers.page_image(conn().user_id, kind, n)
    if made is None:
        abort(404, "no such page, or poppler is not on this unit")
    return send_from_directory(str(made.parent), made.name, mimetype="image/png", max_age=0)


@app.route("/library/page/<path:name>/<int:n>.png")
def library_page_image(name, n):
    """One page of a book, drawn by poppler - what the reader shows."""
    made = library.page_image(name, n)
    if made is None:
        abort(404, "no such page, or poppler is not on this unit")
    return send_from_directory(str(made.parent), made.name, mimetype="image/png", max_age=86400)


@app.route("/library/cover/<path:name>.png")
def library_cover(name):
    """A book's first page, small - the cover beside it on the table. Anybody
    who may read the book in the reader may see its cover."""
    made = library.cover_image(name)
    if made is None:
        abort(404, "no such book, or poppler is not on this unit")
    return send_from_directory(str(made.parent), made.name, mimetype="image/png", max_age=86400)


@app.route("/library/book/<path:name>")
def library_book(name):
    """The PDF itself, for the browser's own viewer - `#page=N` on the end
    opens it at the page the search found. Only a book this person may take:
    somebody else's copy is read in the reader, a page at a time."""
    pdf = library.book(name)
    if pdf is None:
        abort(404, "no such book")
    if library.lending(pdf, conn().user_id) == "reference":
        log.info("library: the file of %s not handed out - somebody else's copy, for reading here", pdf.name)
        abort(403, "this book is for reading in the Library - somebody else added it, and it is their copy")
    return send_from_directory(str(pdf.parent), pdf.name,
                               mimetype="application/pdf", max_age=0)


@app.route("/prints/<print_id>")
def print_view(print_id):
    """One printout, shown in the page rather than handed to the desktop."""
    row = prints.one(print_id)
    if row is None:
        abort(404, "no such printout")
    return render_template("print_view.html", row=row,
                           **profile_block(conn()))


@app.route("/prints/<print_id>.pdf")
def print_file(print_id):
    """The bytes, inline: this is what the viewer and the print dialog read."""
    pdf = prints.read(print_id)
    if pdf is None:
        abort(404, "no such printout")
    row = prints.one(print_id) or {"name": "printout.pdf"}
    how = "attachment" if request.args.get("save") == "1" else "inline"
    return Response(pdf, mimetype="application/pdf", headers={
        "Content-Disposition": f'{how}; filename="{row["name"]}"',
        "Content-Length": str(len(pdf))})


@app.route("/api/prints")
def api_prints():
    return jsonify({"prints": prints.shelf(), "keep": prints.KEEP})


@app.route("/api/prints/<print_id>", methods=["DELETE"])
def api_prints_delete(print_id):
    return jsonify({"deleted": prints.forget(print_id)})


def _held():
    """What class this station holds and whose word it rests on - the FCC
    record where there is one. See callsign.held; this is the same answer
    every screen in the program gets."""
    return callsign.held(db.get_profile(conn())["settings"])


def _class_held():
    """The class to open a picker on, and to gate the pools with."""
    return _held()["class"]


def _own_class():
    """The class this station may put its callsign next to on paper.

    Deliberately not the class being *looked at*. The band plan lets anybody
    read any class's privileges, which is worth having and is how somebody
    decides whether the upgrade is worth sitting for - but a printed sheet
    with a callsign on it is read as a claim about that station, and those two
    questions must not be allowed to produce the same document.

    Deliberately not the operator's own word either, where the FCC has a
    record. Answering for yourself opens your own study pools and sets the
    class your screens open on, which costs nobody anything; putting that
    answer on a chart beside a callsign the Commission has on file at another
    class is a different act, and the record governs it.
    """
    holds = _held()
    return holds["record"] or holds["class"]


@app.route("/api/bandplan/pdf", methods=["POST"])
def api_bandplan_pdf():
    body = request.get_json(force=True) or {}
    license = body.get("class", "Technician")
    if license not in bandplan.CLASSES:
        abort(400, "unknown license class")
    bands = body.get("bands") or [b["name"] for b in bandplan.BANDS]
    state = (body.get("state") or "").upper()
    plan = regional.plan(state) if state else None
    # A callsign goes on a chart only when the chart is of that station's own
    # privileges. Anything else is a study sheet, and a study sheet with a
    # callsign on it is a document somebody can wave - which is not what this
    # program is for and reflects on more people than the one waving it.
    own = _own_class()
    mine = bool(own) and license.lower() == own.lower()
    spare = None
    if body.get("layout") == "card":
        pdf = bandpdf.build_card(
            license, {"callsign": profile_callsign()} if mine else None,
            own=mine)
    else:
        # The one-page chart above takes no card: it is one fitted drawing,
        # and the corner it leaves is the colophon's.
        spare = _spare_card("band-chart")
        pdf = bandpdf.build(bands, license, plan,
                            interop=bool(body.get("interop")), own=mine, spare=spare)
    card = body.get("layout") == "card"
    name = f"band-plan-{license.lower()}{'-' + state.lower() if state else ''}.pdf"
    if card:
        name = f"band-card-{license.lower()}.pdf"
    log.info("band chart PDF: %s, %d bands, regional=%s", license, len(bands), state or "none")
    row = prints.keep(pdf, name, "band-card" if card else "band-chart",
                      f"{'One-page chart' if card else 'Full band chart'} "
                      f"- {license}" + (f", {state}" if state else ""),
                      {"class": license, "state": state, **_card_meta(spare)})
    return _print_reply(row, _wants_raw(body))


@app.route("/api/bandplan/band-pdf", methods=["POST"])
def api_bandplan_band_pdf():
    """One band, in one place: the coordinator's plan there, the simplex
    and calling frequencies, and the repeaters near it. See bandsheet.py.

    The place is the QTH in use when it is printed, unless `from` names
    somewhere else - a town, a grid square, coordinates - which is how the
    sheet for a trip out of state is made the night before. The coordinator
    is then that state's, not home's. `radius` is in the operator's units.
    """
    body = request.get_json(silent=True) or {}
    name = str(body.get("band") or "")
    if name not in bandplan.BAND_INDEX:
        abort(400, "unknown band")
    # Every class the page can be looked at under, No license and visiting
    # included: a sheet for a trip is worth having before the license is.
    license = body.get("class", "Technician")
    if license not in bandplan.CHOICES:
        abort(400, "unknown license class")
    connection = conn()
    profile = db.get_profile(connection)
    system = units.system(profile["settings"].get("units"))["key"]
    radius_km = bandsheet.DEFAULT_RADIUS_KM
    if body.get("radius") not in (None, ""):
        try:
            radius_km = units.to_km(float(body["radius"]), system)
        except (TypeError, ValueError):
            abort(400, "radius must be a number of %s" % units.long_name(system))
    radius_km = max(1.0, min(bandsheet.MAX_RADIUS_KM, radius_km))

    asked = str(body.get("from") or "").strip()
    if asked:
        place = geocode.resolve(asked)
        if not place or place.get("lat") is None:
            abort(400, "could not find “%s” - try a town, a grid "
                       "square, or coordinates" % asked[:60])
    else:
        place = qth_for(connection, profile)
    lat, lon = place.get("lat"), place.get("lon")
    if lat is None:
        abort(400, _qth_note(connection, profile))

    state = regional.state_for(place)
    plan = None
    if state:
        try:
            plan = regional.plan(state)
        except (OSError, ValueError) as exc:
            # The coordinator's site is down or changed shape; the sheet still
            # names them and prints the national convention.
            log.warning("band sheet: the %s plan could not be read: %s", state, exc)
    coordinators = regional.for_state(state) if state else []

    rows, source, note = None, None, ""
    if bandsheet.has_repeaters(name):
        band = bandplan.BAND_INDEX[name]
        rows, source = repeaters.nearby(lat, lon, mhz=(band["low"] + band["high"]) / 2,
                                        radius_km=radius_km, limit=None, conn=connection)
        if not rows:
            # Three different nothings, said as what they are.
            cover = repeaters.coverage(lat, lon)
            if cover["reason"] == "none":
                note = ("No repeater list is held on this unit. A RepeaterBook export, "
                        "imported into TowerWitch, gives it one.")
            elif cover["reason"] == "elsewhere":
                note = ("The repeater list on this unit covers somewhere else - its nearest "
                        "machine is %s from here. For a trip, import a RepeaterBook export "
                        "for the destination into TowerWitch before you go, and print this again."
                        % units.say(cover["nearest_km"], system))
            else:
                note = "The list holds no %s repeater within that distance." % name

    own = _own_class()
    mine = bool(own) and license.lower() == own.lower()
    label = place.get("short") or place.get("name") or place.get("grid") or "here"
    spare = _spare_card("band-sheet")
    pdf = bandsheet.build(
        name, license,
        {"label": label, "grid": place.get("grid") or "", "state": state or "",
         "away": bool(asked)},
        regional=plan, coordinators=coordinators, repeaters=rows,
        repeater_note=note, repeater_source=source, radius_km=radius_km,
        system=system, station={"callsign": profile_callsign()} if mine else None,
        own=mine, spare=spare, class_label=bandplan.CLASS_LABELS.get(license, license))
    log.info("band sheet PDF: %s near %s (%s), %s repeaters, plan=%s", name,
             place.get("grid"), state or "no state",
             "no" if rows is None else len(rows), plan["short"] if plan else "none")
    slug = re.sub(r"[^a-z0-9]+", "-", f"{name}-{place.get('grid') or 'here'}".lower()).strip("-")
    row = prints.keep(pdf, f"band-{slug}.pdf", "band-sheet",
                      f"{name} near {label} - {bandplan.CLASS_LABELS.get(license, license)}",
                      {"band": name, "class": license, "place": label,
                       "grid": place.get("grid") or "", "state": state or "",
                       "repeaters": None if rows is None else len(rows),
                       **_card_meta(spare)})
    return _print_reply(row, _wants_raw(body))


@app.route("/cw")
def cw_page():
    connection = conn()
    profile = db.get_profile(connection)
    settings = profile["settings"].get("cw") or {}
    progress = db.cw_progress(connection)
    the_plan = cw.plan(progress, settings.get("lesson"))
    return render_template(
        "cw.html", kinds=cw.KINDS, koch_order=cw.KOCH_ORDER,
        cw_settings=settings, progress=progress, plan=the_plan,
        session=cw.session(the_plan), budget=cw.budget(the_plan),
        cold_gap_ms=cw.COLD_GAP_MS, passes=cw.passes(the_plan),
        speed_ladder=cw.SPEED_LADDER,
        qualify_source=cw.QUALIFY_SOURCE, qualify_source_name=cw.QUALIFY_SOURCE_NAME,
        streak=_cw_streak(connection), voice_have=_voice_have(),
        phonetic={k.upper(): v for k, v in voice.PHONETIC.items()},
        meanings=cw.MEANINGS, chart=cw.chart(), **profile_block(connection))


CW_LOG_KEY = "cw.log"                  # {date: seconds practiced}
# The set of passes in progress - see cw.set_state. Kept beside the seconds
# rather than divided out of them: a pass left half-done is time spent and is
# not a pass, and the whole point of the count is how many times the lesson
# was come back to. A set carries into tomorrow, because a shape that only
# works on a clear day is not the shape being claimed for.
CW_SET_KEY = "cw.set"


def _cw_target(connection):
    """How many passes make a set for this person, from their own record."""
    try:
        settings = db.get_profile(connection)["settings"].get("cw") or {}
        return cw.passes(cw.plan(db.cw_progress(connection), settings.get("lesson")))
    except Exception:                       # never at the page's expense
        log.exception("cw: how many passes make a day")
        return cw.PASSES_FEWEST


def _cw_streak(connection):
    """Days practiced in a row, ending today or yesterday, and today's minutes."""
    logbook = db.kv_get(connection, CW_LOG_KEY, {}) or {}
    today = date.today()
    minutes_today = round((logbook.get(today.isoformat()) or 0) / 60)
    the_set = cw.set_state(db.kv_get(connection, CW_SET_KEY, {}), today,
                           _cw_target(connection))
    streak, day = 0, today
    if not logbook.get(today.isoformat()):
        day = today - timedelta(days=1)          # today not yet: count from yesterday
    while logbook.get(day.isoformat()):
        streak += 1
        day -= timedelta(days=1)
    return {"streak": streak, "minutes_today": minutes_today,
            "passes_today": the_set["passes"], "set": the_set,
            "days": len(logbook), "minutes_all": round(sum(logbook.values()) / 60)}


@app.route("/api/cw/plan")
def api_cw_plan():
    """Where this person is on the code and what today's session is - made
    from their record, not from a slider."""
    connection = conn()
    settings = db.get_profile(connection)["settings"].get("cw") or {}
    progress = db.cw_progress(connection)
    the_plan = cw.plan(progress, settings.get("lesson"))
    # `learn` is the plan with no slider on it: what the record has earned
    # and nothing more. The self-paced lesson draws from this one, because
    # the whole point of that lesson is that the record decides.
    return jsonify({"plan": the_plan, "session": cw.session(the_plan),
                    "budget": cw.budget(the_plan), "cold_gap_ms": cw.COLD_GAP_MS,
                    "passes": cw.passes(the_plan), "day_target": cw.DAY_TARGET,
                    "learn": cw.plan(progress),
                    **_cw_streak(connection), "voice_have": _voice_have()})


@app.route("/api/cw/flash")
def api_cw_flash():
    """The characters for a flash drill - the lesson's, the weak ones and
    the new one weighted up - with their codes."""
    connection = conn()
    settings = db.get_profile(connection)["settings"].get("cw") or {}
    progress = db.cw_progress(connection)
    the_plan = cw.plan(progress, settings.get("lesson"))
    try:
        count = max(5, min(200, int(request.args.get("count", 40))))
    except ValueError:
        count = 40
    # `only` narrows the drill to a named set: the lap a session ends on,
    # which is the characters already known and nothing else. Anything asked
    # for that is not in the lesson is dropped rather than taught early.
    only = [c for c in (request.args.get("only") or "").upper() if c in the_plan["chars"]]
    if only:
        the_plan = dict(the_plan, chars=only, new=[], weak=[])
    seq = cw.flash_sequence(the_plan, count)
    # `print` says whether this character still has its shape drawn while it
    # sounds. Decided here, per character, rather than on the page: it is a
    # fact about the record and the page should not be keeping a second copy
    # of the record to work it out from.
    drawn = {c: not cw.weaned(progress.get(c)) for c in set(seq)}
    return jsonify({"chars": [{"char": c, "code": cw.MORSE.get(c, ""),
                               "print": drawn.get(c, True)} for c in seq],
                    "lesson": the_plan["lesson"], "new": the_plan["new"],
                    "weaned": the_plan["weaned"]})


@app.route("/api/cw/flagging", methods=["POST"])
def api_cw_flagging():
    """Whether this session has gone past its useful end.

    The page keeps the reaction times as they happen and asks at each break.
    The judgment is here rather than there because it is pedagogy, not
    display: see cw.flagging for why a learner who is slowing down is told
    to come back rather than encouraged to push on.
    """
    body = request.get_json(silent=True) or {}
    times = body.get("times")
    if not isinstance(times, list):
        times = []
    clean = []
    for t in times[-400:]:
        try:
            value = float(t)
        except (TypeError, ValueError):
            continue
        if 0 < value < 60000:
            clean.append(value)
    return jsonify({"reading": cw.flagging(clean)})


CW_QGAME_KEY = "cw.qgame"             # {code: {seen, right, run, missed_at}} - see cw.qgame_take


@app.route("/api/cw/qgame")
def api_cw_qgame():
    """A round of the Q-code games: the codes drawn for it, weakest first in
    the drawing, each with four meanings to choose from, and the record."""
    connection = conn()
    record = db.kv_get(connection, CW_QGAME_KEY, {}) or {}
    try:
        count = max(1, min(len(cw.Q_SIGNALS), int(request.args.get("count") or 10)))
    except ValueError:
        count = 10
    rng = random.Random()
    codes = cw.qgame_draw(record, rng, count)
    return jsonify({"signals": cw.Q_SIGNALS, "record": record,
                    "round": [{"code": c, "meaning": cw.Q_SIGNALS[c], "choices": cw.qgame_choices(c, rng)}
                              for c in codes]})


@app.route("/api/cw/qgame", methods=["POST"])
def api_cw_qgame_answer():
    """One answer in a Q-code game, counted into this profile's record."""
    body = request.get_json(silent=True) or {}
    code = str(body.get("code") or "")
    if code not in cw.Q_SIGNALS:
        return jsonify({"ok": False, "error": "not a Q signal ELMER knows"}), 400
    connection = conn()
    record = db.kv_get(connection, CW_QGAME_KEY, {}) or {}
    cw.qgame_take(record, code, bool(body.get("right")))
    db.kv_set(connection, CW_QGAME_KEY, record)
    return jsonify({"ok": True, "stat": record[code]})


@app.route("/api/cw/wins", methods=["POST"])
def api_cw_wins():
    """What moved in this session, for the card at the end of it.

    `was` is the plan as the page had it before the session started, which
    is the only place the before-and-after of one sitting exists. It steers
    the wording and nothing else, so taking the page's word for it costs
    nothing if it is wrong.
    """
    body = request.get_json(silent=True) or {}
    was = body.get("was") if isinstance(body.get("was"), dict) else {}
    connection = conn()
    settings = db.get_profile(connection)["settings"].get("cw") or {}
    progress = db.cw_progress(connection)
    the_plan = cw.plan(progress, settings.get("lesson"))
    # `baseline` is what to say when nothing moved: what the person can name
    # cold so far. A learner on their first day has no before and cannot have
    # one - but they are building one, and that is worth saying instead of
    # "too early to show you anything".
    return jsonify({"wins": cw.wins(progress, the_plan, was),
                    "baseline": cw.baseline_words(the_plan, was),
                    "learned": the_plan.get("learned") or []})


@app.route("/api/cw/qualify")
def api_cw_qualify():
    """The material for a qualifying run, at the speed the operator named."""
    try:
        wpm = float(request.args.get("wpm") or 13)
    except ValueError:
        wpm = 13.0
    wpm = max(cw.QUALIFY_LEAST_WPM, min(cw.QUALIFY_MOST_WPM, wpm))
    text = cw.qualifying_text(wpm, cw.QUALIFY_SECONDS)
    return jsonify({"text": text, "groups": cw.encode(text), "wpm": wpm,
                    "timing": cw.timing(wpm), "seconds": cw.QUALIFY_SECONDS,
                    "clean": cw.QUALIFY_CLEAN})


@app.route("/api/cw/qualify", methods=["POST"])
def api_cw_qualify_result():
    """A qualifying run, scored - and its copy folded into the record.

    The run is practice like any other, so what was copied in it counts. That
    is the whole answer to somebody who already knows the code and is being
    asked to earn forty characters one at a time: a clean minute at speed is
    a great deal of evidence arriving at once, and it is real evidence rather
    than a switch that says "assume they know it".
    """
    body = request.get_json(silent=True) or {}
    try:
        wpm = max(cw.QUALIFY_LEAST_WPM, min(cw.QUALIFY_MOST_WPM, float(body.get("wpm") or 13)))
    except (TypeError, ValueError):
        wpm = 13.0
    # The page sends what went out and what was typed; the scoring is here,
    # where the schedule is known exactly and the alignment can be done
    # properly. See cw.run_marks - a dropped character used to cost the whole
    # run, and a run is five minutes of somebody's attention.
    marks = cw.run_marks(body.get("text") or "", body.get("typed") or "", wpm)
    clean = cw.clean_stretch(marks)
    advice = cw.qualify_advice(wpm, marks, clean["passed"])

    connection = conn()
    per_char, seen = {}, set()
    for mark in marks:
        ch = str(mark.get("ch") or "").upper()[:1]
        if not ch or ch not in cw.MORSE:
            continue
        ok = bool(mark.get("ok"))
        row = per_char.setdefault(ch, {"sent": 0, "copied": 0, "confused": {},
                                       "repeats": 0, "ms": [], "outcomes": ""})
        row["sent"] += 1
        row["outcomes"] += "1" if ok else "0"
        if ok:
            row["copied"] += 1
        else:
            typed = str(mark.get("typed") or "").upper()[:1]
            if typed:
                row["confused"][typed] = row["confused"].get(typed, 0) + 1
        # The first time a character comes round in the run is a cold rep by
        # any reading: the run is one sitting and nothing was warmed up first.
        if ch not in seen:
            seen.add(ch)
            row["cold_hit"] = ok
            if ok and mark.get("ms"):
                try:
                    row["cold_ms"] = float(mark["ms"])
                except (TypeError, ValueError):
                    pass
    # A run is scored several times while it is going - that is how it can stop
    # the moment the clean minute lands rather than sending four more minutes
    # at somebody who has already proved the thing. Only the last of those
    # scorings writes anything down.
    final = body.get("final", True)
    if per_char and final:
        db.cw_record(connection, per_char)
        connection.commit()
    if final:
        log.info("cw qualifying run at %g wpm: %.0f%% copied, longest clean stretch "
                 "%.0fs - %s", wpm, 100 * advice["rate"], clean["seconds"],
                 "passed" if clean["passed"] else "short of it")
    progress = db.cw_progress(connection)
    settings = db.get_profile(connection)["settings"].get("cw") or {}
    return jsonify({"clean": clean, "advice": advice, "final": bool(final),
                    "characters": len(per_char),
                    "plan": cw.plan(progress, settings.get("lesson"))})


@app.route("/api/cw/minutes", methods=["POST"])
def api_cw_minutes():
    """Time practiced, added to today - the streak is made of these."""
    body = request.get_json(silent=True) or {}
    try:
        seconds = max(0.0, min(3600.0, float(body.get("seconds") or 0)))
    except (TypeError, ValueError):
        seconds = 0.0
    connection = conn()
    logbook = db.kv_get(connection, CW_LOG_KEY, {}) or {}
    key = date.today().isoformat()
    logbook[key] = (logbook.get(key) or 0) + seconds
    db.kv_set(connection, CW_LOG_KEY, logbook)
    # A pass is a pass through the lesson, and only a session that reached its
    # end counts as one. Somebody who started and stopped after thirty seconds
    # spent the time and did not come back to the lesson, which is the thing
    # being counted - see cw.passes.
    if body.get("finished"):
        db.kv_set(connection, CW_SET_KEY,
                  cw.add_pass(db.kv_get(connection, CW_SET_KEY, {}), date.today(),
                              _cw_target(connection)))
    out = _cw_streak(connection)
    out["fresh"] = game.check_cw_achievements(connection, {}, streak=out["streak"])
    connection.commit()
    return jsonify(out)


def _voice_have():
    """The recorded shelf's stems, for a page that says letters back."""
    try:
        here = Path(__file__).resolve().parent / "static" / "golf" / "voice"
        return sorted(p.stem for p in here.glob("*.mp3"))
    except OSError:
        return []


@app.route("/api/cw/practice")
def api_cw_practice():
    """A block of practice text, plus the timing to send it with."""
    kind = request.args.get("kind", "koch")
    try:
        count = max(1, min(60, int(request.args.get("count", 5))))
        lesson = max(2, min(len(cw.KOCH_ORDER), int(request.args.get("lesson", 10))))
        wpm = max(3.0, min(60.0, float(request.args.get("wpm", 20))))
        effective = max(3.0, min(wpm, float(request.args.get("effective", wpm))))
    except ValueError:
        abort(400, "check the numbers")
    call = db.get_profile(conn())["callsign"] or None
    text = cw.practice(kind, count, lesson, seed=None, callsign=call)[0]
    return jsonify({
        "kind": kind, "text": text, "groups": cw.encode(text),
        # What is sent is written <AR>; what a student writes down is AR.
        "plain": cw.plain(text),
        "timing": cw.timing(wpm, effective),
        "lesson_chars": cw.koch_set(lesson) if kind == "koch" else None,
        "meanings": {w: cw.MEANINGS[w] for w in set(cw.plain(text).split())
                     if w in cw.MEANINGS},
    })


@app.route("/api/cw/encode")
def api_cw_encode():
    """Any text as sendable code - what the type-and-hear box posts to.

    Characters with no Morse equivalent are reported rather than dropped in
    silence, because somebody who typed a semicolon and heard nothing has been
    told the tool is broken when in fact the code has no semicolon.
    """
    text = request.args.get("text", "")[:2000]
    try:
        wpm = max(3.0, min(60.0, float(request.args.get("wpm", 20))))
        effective = max(3.0, min(wpm, float(request.args.get("effective", wpm))))
    except ValueError:
        abort(400, "check the numbers")
    groups = cw.encode(text)
    sendable = set(cw.MORSE) | {"<", ">"}
    skipped = sorted({c for c in text.upper()
                      if not c.isspace() and c not in sendable})
    return jsonify({"text": text.upper(), "plain": cw.plain(text),
                    "groups": groups, "skipped": skipped,
                    "characters": sum(len(w) for w in groups),
                    "timing": cw.timing(wpm, effective)})


QSO_KEY = "cw_qso"                 # the contact in progress, per account


def _qso_reply(state, text, notes=None, fresh=None):
    """The partner's over as code to send, and what the page shows."""
    return jsonify({"send": text, "plain": qso_mod.cw.plain(text) if text else "",
                    "groups": cw.encode(text) if text else [],
                    "timing": cw.timing(state["wpm"]), "wpm": state["wpm"],
                    "phase": state["phase"], "notes": notes or [],
                    # How the partner sounds: S-units and how deep the path fades.
                    "strength": state["partner"].get("strength"), "fade": state["partner"].get("fade", 0.0),
                    "summary": qso_mod.summary(state), "achievements": fresh or []})


@app.route("/api/cw/qso/start", methods=["POST"])
def api_cw_qso_start():
    """A new contact with the virtual partner. `cq` is who calls: "them"
    (the partner calls CQ for you to answer) or "me"."""
    body = request.get_json(silent=True) or {}
    cq = "me" if body.get("cq") == "me" else "them"
    try:
        wpm = float(body.get("wpm") or 18)
    except (TypeError, ValueError):
        wpm = 18.0
    connection = conn()
    # Where the partner is: somewhere the band reaches from here now, in CW.
    # With no QTH or no sky, a partner from anywhere, and the page says why.
    try:
        band = float(body.get("band") or 7.0)
    except (TypeError, ValueError):
        band = 7.0
    where, notes = None, []
    place = qth_for(connection, db.get_profile(connection))
    snap = None
    if place.get("lat") is not None:
        try:
            got = propagation.snapshot(lat=place["lat"], lon=place["lon"])
            snap = got if got.get("ok") else None
        except Exception:                       # the sky must never cost the contact
            log.info("cw qso: no sky to place the partner", exc_info=False)
    if snap:
        where = qso_mod.place(band, place["lat"], place["lon"], snap)
        if not where:
            # Nobody to work on this band just now: say which bands are open.
            return jsonify({"closed": True, "band": band,
                            "open": qso_mod.open_bands(place["lat"], place["lon"], snap)})
    else:
        notes.append("Set your QTH in the Station panel and the partner will be somewhere "
                     "your band actually reaches, sounding like the path.")
    state, say = qso_mod.start(cq, wpm, where=where)
    state["band"] = band
    db.kv_set(connection, QSO_KEY, state)
    connection.commit()
    log.info("cw qso: started on %g MHz, %s calls, %d wpm, partner %s %s", band, cq, state["wpm"],
             state["partner"]["call"], state["partner"]["qth"])
    return _qso_reply(state, say, notes)


@app.route("/api/cw/qso/turn", methods=["POST"])
def api_cw_qso_turn():
    """One over from the operator: the text their keying decoded to, with
    '*' for what would not decode, and a quality figure for the fist."""
    body = request.get_json(silent=True) or {}
    connection = conn()
    state = db.kv_get(connection, QSO_KEY)
    if not state:
        abort(400, "no contact in progress - start one")
    try:
        quality = None if body.get("quality") is None else max(0.0, min(1.0, float(body["quality"])))
        wpm = float(body["wpm"]) if body.get("wpm") else None
    except (TypeError, ValueError):
        abort(400, "check the numbers")
    was = state.get("phase")
    state, say, notes = qso_mod.turn(state, str(body.get("text") or "")[:600], quality, wpm)
    fresh = []
    if state["phase"] == "done" and was != "done":
        fresh = game.check_cw_achievements(connection, {}, ragchew=True)
        log.info("cw qso: worked %s in %d overs, fist %s", state["partner"]["call"], state["turns"],
                 qso_mod.summary(state)["fist"])
    db.kv_set(connection, QSO_KEY, state)
    connection.commit()
    return _qso_reply(state, say, notes, fresh)


def _sked_me():
    """Who is keying: this account, by callsign and name."""
    connection = conn()
    prof = db.get_profile(connection)
    return connection.user_id, (prof.get("callsign") or "").upper(), prof.get("name") or ""


@app.route("/api/cw/sked/tune", methods=["POST"])
def api_cw_sked_tune():
    """Tune to one of the unit's frequencies, to work another operator."""
    body = request.get_json(silent=True) or {}
    user, call, name = _sked_me()
    try:
        return jsonify(sked.tune(str(body.get("freq") or ""), user, call, name))
    except KeyError:
        abort(400, "no such frequency - one of " + ", ".join(sked.FREQS))


@app.route("/api/cw/sked/send", methods=["POST"])
def api_cw_sked_send():
    """A word keyed on the frequency: its text and its fist."""
    body = request.get_json(silent=True) or {}
    user, _, _ = _sked_me()
    try:
        seq = sked.send(str(body.get("freq") or ""), user, body.get("text"),
                        body.get("elements"), body.get("wpm"))
    except KeyError:
        abort(400, "no such frequency")
    except LookupError:
        abort(409, "tune to the frequency first")
    except (TypeError, ValueError):
        abort(400, "elements are [kind, ms] pairs")
    return jsonify({"seq": seq})


@app.route("/api/cw/sked/poll")
def api_cw_sked_poll():
    """What has been keyed on the frequency since `after`, and who is there."""
    user, _, _ = _sked_me()
    try:
        after = int(request.args.get("after") or 0)
        return jsonify(sked.poll(request.args.get("freq") or "", user, after))
    except KeyError:
        abort(400, "no such frequency")
    except ValueError:
        abort(400, "after is a number")


@app.route("/api/cw/sked/leave", methods=["POST"])
def api_cw_sked_leave():
    user, _, _ = _sked_me()
    sked.leave(user)
    return jsonify({"ok": True})


@app.route("/api/cw/ladder")
def api_cw_ladder():
    """One rung of the rating ladder: a block of mixed characters at a
    plain speed - no Farnsworth, a rating is at the speed it says."""
    try:
        wpm = max(5.0, min(40.0, float(request.args.get("wpm", 10))))
        count = max(3, min(12, int(request.args.get("count", 5))))
    except ValueError:
        abort(400, "check the numbers")
    # Letters and numbers, five to a group, as a rating is taken: no
    # punctuation or prosigns, which are a lesson of their own.
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 3 + "0123456789"
    text = " ".join("".join(random.choices(alphabet, k=5)) for _ in range(count))
    return jsonify({"text": text, "plain": cw.plain(text), "groups": cw.encode(text),
                    "timing": cw.timing(wpm, wpm), "wpm": wpm})


@app.route("/api/cw/rating", methods=["GET", "POST"])
def api_cw_rating():
    """The operator's two numbers: the speed they copy at and the speed
    they send at, each the top rung they passed on the ladder. Kept with
    the profile, shown on the CW page, and what the games set their
    level from."""
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    rating = dict(settings.get("cw_rating") or {})
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        for key in ("copy_wpm", "send_wpm", "send_accuracy"):
            if body.get(key) is not None:
                try:
                    rating[key] = round(float(body[key]), 1)
                except (TypeError, ValueError):
                    abort(400, f"{key} must be a number")
        rating["when"] = datetime.now().isoformat(timespec="minutes")
        settings["cw_rating"] = rating
        db.save_settings(connection, settings)
        log.info("CW rating: %s", ", ".join(f"{k} {v}" for k, v in rating.items()))
        rating = dict(rating, fresh=game.check_cw_achievements(connection, {}, rating=rating))
        connection.commit()
    return jsonify(rating)


@app.route("/api/cw/result", methods=["POST"])
def api_cw_result():
    """Record a copy session, per character."""
    body = request.get_json(force=True) or {}
    per_char = body.get("per_char") or {}
    if not isinstance(per_char, dict):
        abort(400, "per_char must be an object")
    connection = conn()
    db.cw_record(connection, per_char)
    settings = db.get_profile(connection)["settings"]
    if body.get("settings"):
        settings["cw"] = body["settings"]
        db.save_settings(connection, settings)
    total = sum(v.get("sent", 0) for v in per_char.values())
    hit = sum(v.get("copied", 0) for v in per_char.values())
    again = sum(int(v.get("repeats", 0) or 0) for v in per_char.values())
    if total:
        log.info("CW copy session: %d characters, %d%% copied, %d resend%s", total,
                 round(100 * hit / total), again, "" if again == 1 else "s")
    progress = db.cw_progress(connection)
    fresh = game.check_cw_achievements(connection, progress,
                                       session_pct=round(100 * hit / total) if total else None,
                                       resends=again)
    connection.commit()
    # The plan the record has earned, after this, so a lesson that records
    # one pick at a time learns on the spot that a character just went solid.
    # What is getting quicker, with this session folded in. The percentage
    # a learner can feel; "three seconds of thinking then, under one now"
    # they cannot, and it is the sentence that says the work is working.
    return jsonify({"ok": True, "progress": progress, "fresh": fresh,
                    "paces": cw.paces(progress, list(per_char)),
                    "learn": cw.plan(progress)})


@app.route("/lab")
def lab():
    benches = bench.for_page("lab")
    return render_template("lab.html", benches=benches,
                           bench_questions=bench.questions_for(benches, load_pools()),
                           manual_tables=manuals.for_page(),
                           **profile_block(conn()))


@app.route("/tools")
def tools():
    """The bench, as opposed to the syllabus.

    Split out of the Lab because the Lab is the material the exams ask about
    and these are not: no element has ever asked how to drive a NanoVNA or
    take a sun sight. They are worth having and they were worth moving.
    """
    benches = bench.for_page("tools")
    return render_template("tools.html", benches=benches,
                           bench_questions=bench.questions_for(benches, load_pools()),
                           **profile_block(conn()))


# --------------------------------------------------------------------------
# leaving ELMER
# --------------------------------------------------------------------------

def _external_url(raw):
    """An off-site http(s) URL, or None if it is not one we will send anyone to."""
    parts = urlsplit((raw or "").strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return parts.geturl()


def _internal_path(raw):
    """A path back into ELMER, or "/" if it is anything else.

    Only a single leading slash will do.  "//host" and "/\\host" are both read
    by browsers as a protocol-relative address, which would turn the Back
    button into a way off the machine - the exact thing this page exists to
    prevent.
    """
    path = (raw or "").strip()
    if not path.startswith("/") or path[:2] in ("//", "/\\"):
        return "/"
    return path


@app.route("/away")
def away():
    """The step between ELMER and an off-site link.

    In kiosk mode the browser has no back button, so following a link straight
    out to the FCC would strand the operator there with no way back and no way
    to stop the program.  This page stays inside ELMER - Exit button and all -
    says where the link goes, and opens it in a window that can be closed.
    """
    url = _external_url(request.args.get("url"))
    if not url:
        abort(400)
    return render_template("away.html", url=url,
                           host=urlsplit(url).netloc,
                           back=_internal_path(request.args.get("from")),
                           **profile_block(conn()))


@app.route("/api/open-external", methods=["POST"])
def api_open_external():
    """Open an off-site link in an ordinary window beside the kiosk.

    Guarded exactly as /api/quit is: kiosk mode, this machine, and the token
    minted at startup.  Otherwise a page fetched over the LAN could make the
    machine in the shack open arbitrary windows.
    """
    if not (app.config["KIOSK"] or app.config.get("WINDOW")):
        abort(404)
    if not _is_local(request.remote_addr):
        log.warning("open-external refused: request from %s", request.remote_addr)
        abort(403)
    body = request.get_json(silent=True) or {}
    expected = app.config["KIOSK_TOKEN"] or ""
    if not expected or not hmac.compare_digest(str(body.get("token", "")), expected):
        log.warning("open-external refused: bad token")
        abort(403)
    url = _external_url(body.get("url"))
    if not url:
        abort(400)

    from . import kiosk
    return jsonify({"ok": True, "opened": kiosk.open_window(url)})


@app.route("/figure/<pool_id>/<path:name>")
def figure(pool_id, name):
    directory = (db.ROOT / "data" / "figures" / pool_id).resolve()
    if not directory.is_dir() or "/" in name or ".." in name:
        abort(404)
    return send_from_directory(directory, name, max_age=86400)


def _pool_or_404(pool_id):
    try:
        return get_pool(pool_id)
    except KeyError:
        abort(404)


def _open_pools(connection):
    """Which pools this user may study, and the gate state behind that."""
    settings = db.get_profile(connection)["settings"]
    standings = all_standings(connection)
    return gating.open_pools(settings, standings, list(load_pools()))


# How long a wall stands before it takes itself down. Long enough to read the
# sentence on it twice, short enough that nobody is stuck looking at it.
FORBIDDEN_SECONDS = 8


@app.errorhandler(400)
def _bad_request(exc):
    """An API refusal reaches the page that asked, in the language it asked in.

    A 400 carrying a sentence worth reading - "nothing is held for here yet,
    fetch what is near first" - is no use as an HTML error page to something
    that called fetch() and will try to parse it. The pages then report their
    own vaguer guess instead of the reason they were given.
    """
    why = getattr(exc, "description", "") or "That request was not understood."
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"ok": False, "error": why}), 400
    return exc


@app.errorhandler(409)
def _conflict(exc):
    """The same courtesy for a refusal about state - "no round is open",
    "no net is running on this unit". A 409 is always the server declining
    on purpose with a reason, and the reason is the whole point of it.
    """
    why = getattr(exc, "description", "") or "That cannot be done right now."
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"ok": False, "error": why}), 409
    return exc


@app.errorhandler(403)
def _forbidden(exc):
    """A closed door with the way out written on it.

    The framework's own 403 is the word Forbidden and nothing else, which on a
    kiosk is a dead end: a full-screen browser has no back button and nobody
    is standing there to type a URL. So a page, with the reason the gate gave,
    Escape bound to leave, and a clock that leaves on its own.

    An API keeps its JSON. Something fetching /api and handed a page back
    would report a parse error instead of the refusal, which is a worse
    message about a working refusal.
    """
    why = getattr(exc, "description", "") or "That is not open yet."
    if request.path.startswith("/api/") or request.is_json:
        return jsonify({"ok": False, "error": why}), 403
    referrer = request.referrer or ""
    here = request.host_url.rstrip("/")
    back = referrer if referrer.startswith(here) and referrer != request.url \
        else url_for("home")
    # The top bar is part of the way out, so this page is a page like any
    # other and needs what every page is given.  A handler that cannot build
    # that - no database, no user yet - must still answer, because the one
    # thing a dead end must not do is become a second dead end.
    try:
        block = profile_block(conn())
    except Exception:
        log.exception("could not build the page around a 403")
        return (f"<h1>Not open yet</h1><p>{escape(why)}</p>"
                f"<p><a href=\"{escape(back)}\">Back</a></p>"), 403
    return render_template("forbidden.html", why=why, back=back,
                           seconds=FORBIDDEN_SECONDS, **block), 403


def _studyable_or_403(connection, pool_id):
    """A pool the user may actually study. Closed is not the same as missing.

    404 would be a lie - the pool is there and its questions ship with every
    copy. It is closed, which is a different thing, and the reply says which
    pool would open it.
    """
    pool = _pool_or_404(pool_id)
    allowed, state = _open_pools(connection)
    if pool_id not in allowed:
        abort(403, gating.why_closed(pool_id, state) or "not open yet")
    return pool


# --------------------------------------------------------------------------
# study API
# --------------------------------------------------------------------------

@app.route("/api/next")
def api_next():
    pool = _studyable_or_403(conn(), request.args.get("pool", ""))
    mode = request.args.get("mode", "drill")
    section = request.args.get("section")
    exclude = set(filter(None, request.args.get("exclude", "").split(",")))
    connection = conn()
    cards = db.cards_for_pool(connection, pool.pool_id)

    sections = {section} if section else None
    keeping = _keeping(connection, pool.pool_id)
    # Drill is the mode with a day that can be finished; the others are
    # deliberate choices to work on something specific and are not rationed.
    plan = srs.day_plan(connection, pool.pool_id, keeping=keeping) if mode == "drill" else None
    if plan and keeping and not section:
        # Keeping a pool the license already covers: a question from each
        # group that has faded, and closer work only where a miss opened one.
        queue = srs.keeping_queue(pool, cards, left=plan["left"])
        if not queue:
            return jsonify({
                "done": True, "finished_today": plan["done"], "plan": plan,
                "title": "That will do nicely" if plan["done"] else "Everything is holding",
                "reason": (f"That is today's keeping done - {plan['new_done'] + plan['review_done']} "
                           f"questions. Nothing waits on you; it will be here when you are."
                           if plan["done"] else
                           f"Every group of {pool.name} you hold is holding. Nothing needs you "
                           f"today - Brush up or a mock exam are there if you fancy one.")})
    else:
        queue = srs.due_queue(
            pool, cards, limit=None, sections=sections,
            new_left=plan["new_left"] if plan else None,
            review_left=plan["review_left"] if plan else None)
    if plan and not queue:
        return jsonify({
            "done": True, "finished_today": True, "plan": plan,
            "title": "That is the day's study",
            "reason": (f"That is today's study done - {plan['new_done']} new "
                       f"and {plan['review_done']} again. More tomorrow, "
                       f"when it will do the most good.")})

    if mode == "new":
        queue = [q for q in queue if not cards.get(q, {}).get("seen")]
    elif mode == "review":
        # What is still wrong, not everything ever got wrong. The lapse count
        # never goes down, so filtering on it kept a question here after it
        # had been put right, and the list could never be emptied.
        queue = [q for q in queue if srs.missed_last(cards.get(q))]
    elif mode == "weak":
        # Brush up. What has faded comes first - all of it, most faded
        # first, where it used to be ranked on skill alone and a question
        # that had slipped could sit behind one that was merely thin. Then
        # the weakest of what has been answered, and only then the unmet.
        per_q, _, _, _ = srs.pool_skills(pool, cards)
        # Measured weakness first, and only then the unmeasured. A question
        # nobody has answered is not a weak spot; it is an unknown, and
        # srs.pool_skills scores it from its section discounted by how little
        # evidence there is - which lands it *below* a question the learner
        # has actually just got wrong. So this mode, whose documented job is
        # "use it after a mock exam has told you where you are thin", served
        # four hundred questions never seen before and not one of the ten the
        # exam had just caught. The exam's own button pointed here, so from
        # the outside it looked as though a mock exam taught the program
        # nothing at all.
        queue = srs.brush_up_order(pool, cards, per_q, sections=sections, keeping=keeping)
    elif mode == "rapid":
        random.shuffle(queue)

    if not queue:
        return jsonify({"done": True, "reason": EMPTY_REASON.get(
            mode, "there are no questions in this selection")})
    # `exclude` only suppresses repeats within a session; once it has consumed
    # the whole queue the session wraps around. While any of the pool is
    # unseen, a question last answered right is no longer in the queue, so
    # what it wraps onto is misses - which are meant to come back.
    queue = [q for q in queue if q not in exclude] or queue

    pick = queue[0] if mode != "rapid" else random.choice(queue[:60])
    question = pool.by_id[pick]
    # Written down whether or not it is ever answered. See ledger.py.
    ledger.offered(connection, pool.pool_id, pick, question["section"], "study", mode)
    shown = presentation(question)
    card = cards.get(pick)
    return jsonify({
        "done": False,
        "question_id": pick,
        "section": question["section"],
        "section_title": pool.section_title(question["section"]),
        "subelement": question["subelement"],
        "text": question["text"],
        "choices": shown["choices"],
        "order": shown["order"],
        "figure": pool.figure_url(question),
        "highlight": pool.figure_highlight(question),
        "refs": question.get("refs"),
        "remaining": len(queue),
        "card": {"seen": card["seen"], "correct": card["correct"],
                 "lapses": card["lapses"], "interval": card["interval"]}
        if card else None,
    })


@app.route("/api/answer", methods=["POST"])
def api_answer():
    body = request.get_json(force=True)
    pool = _studyable_or_403(conn(), body.get("pool", ""))
    question = pool.by_id.get(body.get("question_id"))
    if not question:
        abort(400, "unknown question")

    order = body.get("order") or list(range(4))
    shown_index = body.get("chosen")
    chosen_original = order[shown_index] if shown_index is not None and \
        0 <= shown_index < len(order) else None
    correct = chosen_original == question["answer"]
    ms = body.get("ms")
    mode = body.get("mode", "drill")

    connection = conn()
    card = db.get_card(connection, pool.pool_id, question["id"])
    now = db.utcnow()
    was_due = bool(card and card["due"] and card["due"] <= now.isoformat())

    keeping = _keeping(connection, pool.pool_id)
    quality = srs.grade(correct, ms)
    fields = srs.schedule(card, quality, now, keeping=keeping)
    fields.update({
        "seen": (card["seen"] if card else 0) + 1,
        "correct": (card["correct"] if card else 0) + int(correct),
        "run": ((card["run"] if card else 0) + 1) if correct else 0,
        "last_ms": ms,
    })
    before = db.cards_for_pool(connection, pool.pool_id)
    db.upsert_card(connection, pool.pool_id, question["id"], **fields)
    db.log_answer(connection, pool.pool_id, question["id"], question["section"],
                  correct, chosen_original, ms, mode)

    points = game.xp_for_answer(correct, ms, card, was_due)
    game.add_xp(connection, points)
    streak_days = game.touch_streak(connection)
    run, best_run = game.bump_run(connection, correct)
    # The run that belongs to this pool, and the bar it is working against.
    # Separate from the global run above: that one feeds the badges, this
    # one is the claim "ten in a row from this pool" that the study page
    # shows and that means something about readiness. See runladder.py.
    ladder = runladder.record(connection, pool.pool_id, correct)
    total = connection.execute(
        "SELECT COUNT(*) c FROM answer_log WHERE user_id = ?",
        (connection.user_id,)).fetchone()["c"]
    fresh = game.check_answer_achievements(
        connection, best_run, total, streak_days, datetime.now().hour)

    # An answer that cannot have been read off the screen: correct, on a
    # question never seen, faster than anybody reads four choices. The drill
    # sends the shuffle and always will - it is about to give the answer
    # away anyway - so this is not defended, it is remarked upon. See
    # peeking.py. The answer still counts, which is the joke: the scheduler
    # believes it and spaces the card out accordingly.
    wire = peeking.note(connection, correct, ms, card)
    if wire:
        fresh = fresh + game.award(connection, [peeking.BADGE])

    # The question's group on the Worked All Groups map: worked for the
    # first time, or lit again. Never allowed to cost the answer.
    group = None
    try:
        after = dict(before)
        after[question["id"]] = dict(before.get(question["id"]) or {}, **fields)
        group = _group_news(pool, before, after, question["section"], keeping)
        if group and group["event"] == "worked":
            fresh = fresh + game.check_group_achievements(
                connection, pool.pool_id, group["worked"], group["total"])
    except (KeyError, TypeError, ValueError) as exc:
        log.warning("worked all groups: %s on %s", exc, question["id"])

    # The lower rungs move with coverage and mastery, so refresh occasionally
    # rather than on every answer - the Monte Carlo is too costly per keystroke.
    cache = db.kv_get(connection, "standings", {}) or {}
    before = (cache.get(pool.pool_id) or {}).get("step_name")
    counter = db.kv_get(connection, "answers_since_standing", 0) + 1
    promoted = None
    if counter >= STANDING_REFRESH_EVERY or pool.pool_id not in cache:
        db.kv_set(connection, "answers_since_standing", 0)
        now_standing = standing_for(connection, pool)
        if before and now_standing["step_name"] != before:
            promoted = now_standing
    else:
        db.kv_set(connection, "answers_since_standing", counter)
    connection.commit()

    prof = db.get_profile(connection)
    return jsonify({
        "correct": correct,
        "answer_shown": order.index(question["answer"]),
        "explain": _explain(pool, question),
        "explanation": explain.for_question(
            pool, question, db.get_note(connection, pool.pool_id, question["id"])),
        "xp": points, "total_xp": prof["xp"], "promoted": promoted,
        "streak_days": streak_days, "run": run, "ladder": ladder,
        "wire": wire, "group": group, "keeping": keeping,
        "interval_days": fields["interval"],
        # Forgetting something you had learned is a different event from
        # missing something new, and only the first is worth remarking on.
        # srs counts a lapse on any miss - a card seen for the first time and
        # got wrong lands there too - so the test is what the card was worth
        # before it slipped: it had graduated past the same-session relearn
        # and was being held at a real spacing.
        "lapsed": bool(not correct and card and card["reps"] > 0
                       and (card["interval"] or 0) >= srs.LEARNED_DAYS),
        "was_interval": round(card["interval"], 1) if card else 0.0,
        "achievements": fresh,
    })


@app.route("/api/study/style", methods=["POST"])
def api_study_style():
    """Keep a pool or learn it in full. "auto" goes back to what the class
    held says - keeping for a pool the license covers, learning otherwise."""
    body = request.get_json(silent=True) or {}
    pool = _pool_or_404(str(body.get("pool") or ""))
    style = str(body.get("style") or "")
    if style not in ("keep", "learn", "auto"):
        abort(400, "style must be keep, learn or auto")
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    chosen = dict(settings.get(gating.STYLE) or {})
    if style == "auto":
        chosen.pop(pool.pool_id, None)
    else:
        chosen[pool.pool_id] = style
    settings[gating.STYLE] = chosen
    db.save_settings(connection, settings)
    connection.commit()
    log.info("study style: %s is now %s", pool.pool_id, style)
    return jsonify(_style(connection, pool.pool_id))


def _explain(pool, question):
    """The context ELMER can honestly give: where this sits in the syllabus."""
    section = question["section"]
    bits = [f"{section} - {pool.section_title(section)}"]
    sub = pool.subelement_meta.get(question["subelement"])
    if sub:
        bits.append(f"{sub['code']} - {sub['title']}")
    if question.get("refs"):
        bits.append(f"FCC rule {question['refs']}")
    return bits


# --------------------------------------------------------------------------
# exam API
# --------------------------------------------------------------------------

@app.route("/api/exam/start", methods=["POST"])
def api_exam_start():
    body = request.get_json(force=True)
    pool = _pool_or_404(body.get("pool", ""))
    connection = conn()
    exam = exams.start(connection, pool.pool_id)
    log.info("exam %s started: %s, %d questions",
             exam["exam_id"], pool.pool_id, exam["total"])
    connection.execute("UPDATE exam SET detail = ? WHERE id = ?",
                       (json.dumps({"exam": exam}), exam["exam_id"]))
    connection.commit()
    for item in exam["items"]:
        ledger.offered(connection, pool.pool_id, item["question_id"],
                       pool.by_id[item["question_id"]]["section"], "exam", "exam")
    client = dict(exam)
    # The answer key, and the shuffle it was derived from. "answer" was
    # already withheld; "order" was not, and it is the same secret written
    # another way - the pool's own answer index is on /browse for anybody to
    # read, and order.index() of it is the key to this paper. The exam page
    # never used it (the server grades against the copy it kept in `detail`),
    # so it was leaking the marking scheme for nothing. See tests/
    # test_exam_silence.py, which holds this.
    client["items"] = [{k: v for k, v in item.items()
                        if k not in ("answer", "order")}
                       for item in exam["items"]]
    from . import activity
    activity.touch("exam")
    return jsonify(client)


@app.route("/api/exam/<int:exam_id>/answering", methods=["POST"])
def api_exam_answering(exam_id):
    """The exam page saying an answer was given - which one, and what, stays
    in the page until it is submitted. It is how the unit knows somebody is
    sitting the paper rather than that a paper was once started, so the
    background work waits for the one and not the other."""
    from . import activity
    activity.touch("exam")
    return "", 204


@app.route("/api/exam/<int:exam_id>/submit", methods=["POST"])
def api_exam_submit(exam_id):
    body = request.get_json(force=True)
    connection = conn()
    row = connection.execute("SELECT * FROM exam WHERE id = ? AND user_id = ?",
                             (exam_id, connection.user_id)).fetchone()
    if not row or not row["detail"]:
        abort(404)
    stored = json.loads(row["detail"])
    if "exam" not in stored:
        # Scored by an earlier build that overwrote the questions. The result is
        # on record, so hand that back rather than failing on a resubmit.
        if row["finished"] and row["score"] is not None:
            log.info("exam %s already scored; returning the recorded result", exam_id)
            return jsonify({
                "score": row["score"], "total": row["total"],
                "pass_mark": get_pool(row["pool_id"]).pass_mark,
                "passed": bool(row["passed"]), "seconds": row["seconds"] or 0,
                "percent": round(100 * row["score"] / row["total"], 1),
                "breakdown": stored.get("breakdown", []),
                "results": stored.get("results", []),
                "perfect": row["score"] == row["total"],
                "already_scored": True, "xp": 0, "achievements": [],
                "total_xp": db.get_profile(connection)["xp"],
            })
        abort(404)
    exam = stored["exam"]
    result = exams.score(connection, exam_id, exam, body.get("responses", {}),
                         body.get("seconds", 0))

    # An exam is also study: fold every answer into the schedule.
    pool = get_pool(exam["pool_id"])
    keeping = _keeping(connection, pool.pool_id)
    for item, res in zip(exam["items"], result["results"]):
        question = pool.by_id[item["question_id"]]
        card = db.get_card(connection, pool.pool_id, question["id"])
        quality = srs.grade(res["correct"], None)
        fields = srs.schedule(card, quality, keeping=keeping)
        fields.update({
            "seen": (card["seen"] if card else 0) + 1,
            "correct": (card["correct"] if card else 0) + int(res["correct"]),
            "run": ((card["run"] if card else 0) + 1) if res["correct"] else 0,
        })
        db.upsert_card(connection, pool.pool_id, question["id"], **fields)
        db.log_answer(connection, pool.pool_id, question["id"], question["section"],
                      res["correct"], res["chosen"], None, "exam")
        # show the user what the right answer was
        res["answer_text"] = item["choices"][item["answer"]]
        res["chosen_text"] = (item["choices"][res["chosen"]]
                              if res["chosen"] is not None else None)
        res["text"] = item["text"]
        res["section_title"] = item["section_title"]

    points = 40 + 3 * result["score"] + (150 if result["passed"] else 0)
    game.add_xp(connection, points)
    game.touch_streak(connection)
    fresh = game.check_exam_achievements(
        connection, exam["pool_id"], result["passed"], result["perfect"],
        missed=result["total"] - result["score"])
    tally = srs.groups(pool, db.cards_for_pool(connection, pool.pool_id))
    fresh = fresh + game.check_group_achievements(
        connection, pool.pool_id, tally["worked"], tally["total"])
    connection.commit()

    log.info("exam %s finished: %s %d/%d %s in %ss", exam_id, exam["pool_id"],
             result["score"], result["total"],
             "PASS" if result["passed"] else "fail", body.get("seconds", 0))
    cache = db.kv_get(connection, "standings", {}) or {}
    before = (cache.get(pool.pool_id) or {}).get("step_name")
    standing = standing_for(connection, pool)
    connection.commit()

    prof = db.get_profile(connection)
    result["xp"] = points
    result["total_xp"] = prof["xp"]
    result["standing"] = standing
    result["promoted"] = standing if before and standing["step_name"] != before else None
    result["achievements"] = fresh
    return jsonify(result)


# --------------------------------------------------------------------------
# misc API
# --------------------------------------------------------------------------

@app.route("/api/ground")
def api_ground():
    """The ground at a spot, rated from the public surveys - see siteground.py.

    `where` is a place, a grid square or lat,lon, resolved the way a trip is;
    or `lat` and `lon`; or neither, for this station's QTH. A spot rated
    before is answered from the unit, which is what makes it work in a field
    with no signal; `refresh=1` asks the surveys again."""
    from . import siteground, trip
    where = (request.args.get("where") or "").strip()
    name = ""
    if where:
        spot = trip.resolve(where)
        if not spot or spot.get("lat") is None:
            return jsonify({"ok": False, "error": f"could not work out where \"{where}\" is - try a town and state, "
                                                  f"a grid square, or lat,lon"}), 404
        lat, lon, name = spot["lat"], spot["lon"], spot.get("short") or spot.get("name") or where
    elif request.args.get("lat") not in (None, "") and request.args.get("lon") not in (None, ""):
        try:
            lat, lon = float(request.args["lat"]), float(request.args["lon"])
        except ValueError:
            abort(400, "lat and lon are numbers")
        name = (request.args.get("name") or "").strip()[:80]
    else:
        loc = (db.get_profile(conn())["settings"].get("location") or {})
        if loc.get("lat") is None or loc.get("lon") is None:
            return jsonify({"ok": False, "error": "no QTH is set - set one on the dashboard, or name a place"}), 404
        lat, lon, name = loc["lat"], loc["lon"], "your QTH"
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        abort(400, "that is not a place on the earth")
    got = siteground.survey(lat, lon, name=name, refresh=request.args.get("refresh") == "1")
    return jsonify(got), (200 if got.get("ok", True) else 503)


@app.route("/api/ground/kept")
def api_ground_kept():
    """Every spot this unit has rated, for picking one offline."""
    from . import siteground
    return jsonify({"spots": siteground.kept_spots()})


@app.route("/api/propagation")
def api_propagation():
    connection = conn()
    profile = db.get_profile(connection)
    settings = profile["settings"]
    # The position ranked as everywhere else (qth_for): a fix before the
    # typed QTH, the typed QTH before anything unvouched. This page used
    # the typed QTH alone, so a mobile station's band conditions were for
    # where it had last been set, while the band plan followed the fix.
    loc = qth_for(connection, profile) or {}
    snap = propagation.snapshot(lat=loc.get("lat"), lon=loc.get("lon"),
                                force=request.args.get("force") == "1")
    snap["where"] = ({"short": loc.get("short") or loc.get("grid"), "grid": loc.get("grid"),
                      "position": loc.get("position")} if loc.get("lat") is not None else None)
    # The moon and the meteor calendar come from a clock and a place, fetched
    # from nowhere - so they are on the page whether the network is or not.
    try:
        if loc.get("lat") is not None and loc.get("lon") is not None:
            snap["moon"] = celestial.eme_outlook(float(loc["lat"]), float(loc["lon"]))
        snap["meteors"] = celestial.meteor_outlook()
    except Exception:                              # never at the page's expense
        log.exception("moon and meteors")
    if not snap.get("ok"):
        log.warning("space weather fetch failed: %s", snap.get("error"))
    else:
        # Earned by actually seeing conditions, not by the page rendering.
        if game.award(connection, ["propagation"]):
            connection.commit()
        # A measured MUF is worth writing down whenever one comes in, not only
        # when somebody opens the band plan: the skill record is built from
        # these, and the dashboard is the page that is always open.
        try:
            if loc.get("lat") is not None:
                forecastlog.measured(snap)
        except Exception:                          # never at the page's expense
            log.exception("forecast ledger")
    return jsonify(snap)


@app.route("/api/path-bands")
def api_path_bands():
    """Which band could carry a contact this far, when line of sight cannot.

    The path tool answers whether two antennas can see each other, and past
    about fifty miles they never can. That is not the end of the contact - it
    has moved to the ionosphere - so this is the other half of the answer,
    over the same distance the path tool just measured.
    """
    try:
        km = float(request.args.get("km", "0"))
    except (TypeError, ValueError):
        abort(400, "km must be a number")
    if not 0 < km <= 20100:
        abort(400, "that is not a distance on this planet")
    connection = conn()
    profile = db.get_profile(connection)
    place = qth_for(connection, profile)
    snap = propagation.snapshot(lat=place.get("lat"), lon=place.get("lon"))
    try:
        watts = max(1.0, min(1500.0, float(request.args.get("watts", "100"))))
    except (TypeError, ValueError):
        watts = 100.0
    emission = str(request.args.get("emission") or "ssb").lower()
    if emission not in groundwave.MODES:
        emission = "ssb"
    # The height comes off the snapshot with everything else. It used to be
    # looked up separately here, which is a second fetch and a second chance
    # for this page to disagree with the band conditions page about what the
    # ionosphere is doing.
    out = propagation.path_bands(
        km, fof2=snap.get("fof2"),
        hmf2=snap.get("hmf2") or propagation.HMF2_DEFAULT,
        elevation=snap.get("elevation") or 0.0,
        k_index=snap.get("k_index") or 2.0, muf=snap.get("muf"), watts=watts, emission=emission)
    out["ok"] = True
    out["muf"] = snap.get("muf")
    out["hmf2_measured"] = bool(snap.get("hmf2_measured"))
    return jsonify(out)


def _standing_here(table, lat, lon, settings):
    """forecastlog.standing, with how far a moved station is in the
    operator's own units, as every distance on a page is."""
    out = forecastlog.standing(table, lat, lon)
    if out.get("km") is not None:
        out["distance"] = round(units.from_km(out["km"], settings.get("units")))
    return out


def _calibration_summary(table):
    """The table as one sentence's worth of facts: when, on what, and this
    month's factors - for the strip under the band, not the whole table."""
    if not table:
        return None
    month = datetime.now(timezone.utc).strftime("%m")
    entry = (table.get("months") or {}).get(month) or {}
    cells = forecastlog.month_cells(entry)
    return {"made": entry.get("_made") or table.get("made"), "days": entry.get("_days") or table.get("days"),
            "stations": entry.get("_stations") or table.get("stations") or [],
            "months_known": len(table.get("months") or {}),
            "coverage": forecastlog.coverage(table),
            "this_month": {k: {"factor": v["factor"], "n": v["n"], "applied": v["applied"]}
                           for k, v in cells.items()}}


# --------------------------------------------------------------------------
# calibrate my forecast
# --------------------------------------------------------------------------

@app.route("/api/calibrate", methods=["POST"])
def api_calibrate_start():
    """Begin the year-long blind run for this unit's QTH - about five
    minutes on a Pi. Local screen only: it is this unit's CPU for five
    minutes and this unit's table at the end of it."""
    if not _is_local(request.remote_addr):
        abort(403)
    settings = db.get_profile(conn())["settings"]
    loc = settings.get("location") or {}
    if loc.get("lat") is None:
        abort(400, "set a QTH first - the forecast is about a place, and so is its calibration")
    body = request.get_json(silent=True) or {}
    try:
        days = max(30, min(400, int(body.get("days") or 365)))
    except ValueError:
        days = 365
    log.info("calibration: started for %s, %d days", loc.get("short") or loc.get("grid"), days)
    return jsonify(calibrate.start(loc["lat"], loc["lon"], days=days,
                                   build=bugreport.build_stamp().get("commit") or "",
                                   place=loc.get("short") or loc.get("grid") or ""))


@app.route("/api/calibrate/status")
def api_calibrate_status():
    return jsonify(calibrate.status())


@app.route("/api/calibrate/charts")
def api_calibrate_charts():
    """What calibration has done: the table in force, every run's scores,
    and the live forecast against the sondes - see calcharts. A run not yet
    summarised is summarised here, once, which on a Pi is some seconds."""
    import secrets
    from . import calcharts
    try:
        return jsonify({"ok": True, **calcharts.charts()})
    except Exception:                                   # noqa: BLE001 - said, with a reference
        ref = "e-" + secrets.token_hex(2)
        log.exception("calibration charts UNHANDLED  ref %s", ref)
        return jsonify({"ok": False, "error": f"The charts could not be worked out (reference {ref})."}), 500


@app.route("/api/cards/all")
def api_cards_all():
    """Every card in every deck, for choosing which go on printouts."""
    return jsonify({"cards": trivia.every_card(), "decks": trivia.DECK_LABEL})


@app.route("/api/cards")
def api_cards():
    """A card for a screen that is waiting: the history deck, the quotes,
    or the hams people have heard of. `avoid` is the last one shown."""
    deck = request.args.get("deck") or "history"
    return jsonify(trivia.draw(avoid=request.args.get("avoid"), deck=deck))


@app.route("/api/calibrate/stop", methods=["POST"])
def api_calibrate_stop():
    if not _is_local(request.remote_addr):
        abort(403)
    return jsonify({"stopped": calibrate.stop()})


@app.route("/api/propagation/outlook")
def api_propagation_outlook():
    """Band by band: how good it is now, and how the next day looks.

    The wall-chart rating says Poor, Fair or Good for a group of bands twice a
    day. This is the same question asked hour by hour for one band, which is
    the form the answer is needed in when the decision is whether to call CQ on
    SSB now or come back at eight and use CW.

    Nothing here fetches: it works from the space-weather snapshot the
    dashboard already caches and from the ionosonde reading if one happens to
    be in hand, so opening the band plan costs no network at all.
    """
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    loc = settings.get("location") or {}
    lat, lon = loc.get("lat"), loc.get("lon")
    snap = propagation.snapshot(lat=lat, lon=lon)
    # The moon and the meteor calendar need no network, so they are answered
    # even when the space weather is not - the one VHF forecast a unit with
    # no route to hamqsl.com can still make.
    sky = {"meteors": celestial.meteor_outlook()}
    try:
        if lat is not None and lon is not None:
            sky["moon"] = celestial.eme_outlook(float(lat), float(lon))
    except Exception:
        log.exception("moon for the band plan")
    if not snap.get("ok"):
        return jsonify({"ok": False, "error": snap.get("error", "no space weather"), **sky})

    # The snapshot has already been anchored to the ionosonde network, so there
    # is nothing to redo here. It used to be redone - a second anchor with a
    # second radius and a different secant factor - and those two answers are
    # what had the band plan and the propagation page quoting different MUFs
    # for the same sky at the same moment.
    cal = snap.get("calibration")
    muf = snap["muf"]
    anchor = cal["factor"] if cal else 1.0
    m3000 = cal["m3000"] if cal else propagation.M3000_DEFAULT
    station = {"name": cal["nearest"], "km": cal["nearest_km"],
               "age_minutes": cal["age_minutes"],
               "measured": cal["measured_fof2"],
               "stations": cal["stations"]} if cal else None

    # What this unit's own record says the model runs over or under the sondes
    # by, by sky - applied where the anchor has let go, and said on the page.
    adj = forecastlog.adjustment()
    bias = forecastlog.applied_bias(adj)
    table = forecastlog.calibration()
    # The record's own forecast for each of the next 25 hours: the measured
    # MUF at that hour of day over the last few days, where the ledger has
    # it. Computed once for every band, since it is about the sky, not the band.
    start_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    record_hours = [(start_hour + timedelta(hours=i)).isoformat() for i in range(25)]
    persist = forecastlog.persistence(record_hours) if lat is not None else None
    persist_days = max((p["days"] for p in (persist or []) if p), default=0)

    # With no QTH there is no sun angle, so the snapshot's assumed one is used
    # - the same one it computed its own MUF from, so the two cannot drift.
    elevation = snap["elevation_used"]
    k_index = snap.get("k_index") or 0
    # Where this station sits relative to the auroral oval, and where the feed
    # says the oval's edge is tonight. Without these the K index costs the same
    # in Miami as at Fairbanks, which it does not.
    geomag = (propagation.geomagnetic_latitude(lat, lon)
              if lat is not None and lon is not None else None)
    aurora_lat = snap.get("aurora_lat") or None
    rated = {row["band"]: row for row in snap.get("bands", [])}

    bands = []
    for name, mhz, _group in propagation.BANDS:
        # The snapshot's height, which is the measured one where a sonde is in
        # reach. This used to read cal["hmf2"] - a key calibration has never
        # had - so it fell through to a textbook 300 km every time while
        # looking for all the world as though it were using the network.
        now = propagation.band_score(mhz, muf, elevation, k_index,
                                     snap.get("fof2"),
                                     snap.get("hmf2") or propagation.HMF2_DEFAULT,
                                     geomag_lat=geomag, aurora_lat=aurora_lat)
        # When there is a hole in the middle, say what covers it. Ground wave
        # is the only thing that reaches into a skip zone, and it is the one
        # kind of propagation the antenna really does decide.
        if now.get("skip_km"):
            # a hundred watts of SSB, which on 11 m the law makes 4 W of AM
            gw_watts, gw_mode, _cap = propagation.lawful(name, 100.0, "ssb")
            now["ground_wave"] = groundwave.describe(mhz, watts=gw_watts, mode=gw_mode)
        hours, when = [], []
        if lat is not None:
            when = propagation.outlook(mhz, lat, lon, snap["sfi"], k_index,
                                       anchor=anchor, m3000=m3000,
                                       aurora_lat=aurora_lat,
                                       # The sky the anchor was measured under.
                                       # Without it a night calibration is
                                       # carried through the following noon.
                                       anchor_sun=(cal or {}).get("sun_deg"),
                                       # Measured where a sonde is in reach, so
                                       # the 24 hours and the hour agree about
                                       # how high the layer is.
                                       hmf2=snap.get("hmf2")
                                       or propagation.HMF2_DEFAULT,
                                       bias=bias, calibration=table,
                                       persist=persist)
            # The outlook starts at the top of this hour, which can be most
            # of an hour gone, and at sunrise or sunset a different sky from
            # this one: at 07:59 the band plan's "now" cell and the station
            # clock's first box were 07:00, before sunrise, beside a word
            # worked out with the sun up. The first row is the now the word
            # is, so the two cannot disagree; the rest are the hours ahead.
            if when:
                when[0] = dict(when[0], at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               score=now["score"], label=now["label"], muf=now["muf"],
                               elevation=elevation, fof2=snap.get("fof2"),
                               regime=snap.get("regime") or when[0]["regime"])
                when[0]["day"] = when[0]["regime"] == "lit"
            hours = [{"at": row["at"], "score": row["score"], "muf": row["muf"],
                      "regime": row["regime"], "day": row["day"]}
                     for row in when]
        # Ours against the wall chart's, with the disagreement said out loud
        # rather than left for the reader to spot. Neither is corrected toward
        # the other; see propagation.reconcile.
        now["wall"] = propagation.reconcile(
            now.get("score"), (rated.get(name) or {}).get("rating", ""),
            snap.get("muf_source"))
        bands.append({"band": name, "mhz": mhz, "now": now,
                      "rating": (rated.get(name) or {}).get("rating", ""),
                      "note": (rated.get(name) or {}).get("note", ""),
                      "hours": hours,
                      "windows": propagation.windows(when) if when else []})
    # The clock times behind the hourly strip. Nothing is fetched for these and
    # nothing is cached: `celestial` already computes the sun's altitude for an
    # instant in order to reduce a sextant sight, and a rise time is that same
    # arithmetic solved the other way round - for the moment rather than for the
    # height. A unit with the network unplugged answers this for any date.
    #
    # Two heights, because they are two different events and the difference is
    # the whole gray-line argument: the sun leaves the ground at -0.833 (upper
    # limb, refraction and semidiameter included, which is what an almanac
    # prints) and leaves the D layer 80 km up at D_LAYER_DIP below that. The
    # gap between them is the window where the absorber is collapsing and the
    # reflector is still lit.
    sun_times = None
    if lat is not None and lon is not None:
        now_utc = datetime.now(timezone.utc)

        def _iso(t):
            return t.isoformat() if t else None

        ground = celestial.rise_set(lat, lon, now_utc)
        d_layer = celestial.rise_set(lat, lon, now_utc,
                                     altitude=-propagation.D_LAYER_DIP)
        sun_times = {
            "rise": _iso(ground["rise"]), "set": _iso(ground["set"]),
            "up_all_day": ground["up_all_window"],
            "down_all_day": ground["down_all_window"],
            # Where the sun stands for the D layer: it rises there first and
            # sets there last, so these bracket the ground times.
            "d_layer_rise": _iso(d_layer["rise"]),
            "d_layer_set": _iso(d_layer["set"]),
            "d_layer_dip": round(propagation.D_LAYER_DIP, 2),
        }

    # The ledger: this hour's outlook written down with what it was drawn
    # from, the measured MUF written down if there is one, and the verdict
    # on whether the outlook moved more than the sky did since last time.
    record = None
    if lat is not None:
        try:
            forecastlog.measured(snap)
            verdict = forecastlog.record(
                bands, {"sfi": snap["sfi"], "k_index": k_index, "muf_now": muf,
                        "muf_source": snap["muf_source"], "fof2": snap.get("fof2"),
                        "hmf2": snap.get("hmf2"), "hmf2_measured": snap.get("hmf2_measured"),
                        "m3000": m3000, "anchor": anchor, "lat": lat, "lon": lon,
                        "adjustment": bias},
                bugreport.build_stamp().get("commit"))
            record = {"adjustment": adj, "skill": forecastlog.skill(),
                      "drift": verdict if (verdict and verdict["moved"]) else forecastlog.latest_drift(),
                      "calibration": _calibration_summary(table),
                      "standing": _standing_here(table, lat, lon, settings),
                      "persistence": {"days": persist_days,
                                      "hours": sum(1 for p in (persist or []) if p)}}
        except Exception:                          # the ledger must never cost the page
            log.exception("forecast ledger")

    return jsonify({"ok": True, "located": lat is not None,
                    "record": record,
                    "muf": muf, "muf_source": snap["muf_source"],
                    "fof2": snap["fof2"], "station": station,
                    "sfi": snap["sfi"], "k_index": k_index,
                    "a_index": snap.get("a_index"),
                    "is_day": snap.get("is_day"),
                    "regime": snap.get("regime"),
                    "elevation": snap.get("elevation"),
                    "verdict": snap.get("verdict", ""),
                    # Above about 30 MHz the model has nothing to say, so what
                    # the network is reporting is passed through instead.
                    "vhf": snap.get("vhf") or {},
                    "aurora": snap.get("aurora"),
                    "geomag_lat": round(geomag, 1) if geomag is not None else None,
                    "aurora_lat": aurora_lat,
                    "sun": sun_times, **sky,
                    "fetched": snap.get("fetched"), "bands": bands})


@app.route("/api/stats/<pool_id>")
def api_stats(pool_id):
    pool = _pool_or_404(pool_id)
    connection = conn()
    cards = db.cards_for_pool(connection, pool_id)
    stats = pool_stats(pool, cards, trials=2500)
    standing = standing_for(connection, pool, stats)
    fresh = game.check_mastery_achievements(
        connection, stats["per_section"], stats["mastery"])
    connection.commit()
    return jsonify({
        "mastery": stats["mastery"], "readiness": stats["readiness"],
        "seen": stats["seen"], "unseen": stats["unseen"],
        "due_now": stats["due_now"], "achievements": fresh,
        "standing": standing,
        "sections": [
            {"code": s["code"], "title": s["title"],
             "mastery": stats["per_section"].get(s["code"], 0.0)}
            for s in pool.sections],
    })


@app.route("/api/explain/<pool_id>/<question_id>")
def api_explain(pool_id, question_id):
    pool = _pool_or_404(pool_id)
    question = pool.by_id.get(question_id)
    if not question:
        abort(404)
    connection = conn()
    return jsonify(explain.for_question(
        pool, question, db.get_note(connection, pool_id, question_id)))


@app.route("/api/explain/<pool_id>")
def api_explain_section(pool_id):
    """Every explanation for one section, so the browser fetches once."""
    pool = _pool_or_404(pool_id)
    section = request.args.get("section")
    questions = pool.by_section.get(section) if section else None
    if not questions:
        abort(404)
    connection = conn()
    notes = db.notes_for_pool(connection, pool_id)
    return jsonify({q["id"]: explain.for_question(pool, q, notes.get(q["id"]))
                    for q in questions})


@app.route("/api/note", methods=["POST"])
def api_note():
    body = request.get_json(force=True)
    pool = _pool_or_404(body.get("pool", ""))
    question_id = body.get("question_id")
    if question_id not in pool.by_id:
        abort(400, "unknown question")
    try:
        saved = db.save_note(conn(), pool.pool_id, question_id, body.get("body", ""))
    except db.Locked:
        return _locked(conn(), saved=False,
                       message="Your password unlocks your notes.")
    return jsonify({"saved": True, "body": saved})


def profile_callsign():
    return db.get_profile(conn())["callsign"] or ""


def _rf_payload(body):
    """Normalise a posted evaluation request into station + cases."""
    connection = conn()
    profile = db.get_profile(connection)
    qth = qth_for(connection, profile)
    station = body.get("station") or {}
    station.setdefault("callsign", profile["callsign"] or "")
    station.setdefault("location", qth.get("short") or qth.get("name") or "")
    station.setdefault("grid", qth.get("grid") or "")
    station.setdefault("date", db.today())
    # The license class comes from the profile, so the evaluation can say when
    # the operation it is evaluating would not be permitted in the first place.
    station.setdefault("license_class",
                       profile["settings"].get("license_class") or "")
    cases = [c for c in (body.get("cases") or []) if c.get("frequency_mhz")]
    return station, cases


@app.route("/api/rf-exposure", methods=["POST"])
def api_rf_exposure():
    """Evaluate a station against the MPE limits."""
    station, cases = _rf_payload(request.get_json(force=True) or {})
    if not cases:
        return jsonify({"error": "no bands to evaluate", "cases": []}), 400
    try:
        return jsonify(rfexposure.evaluate(station, cases))
    except rfexposure.InvalidCase as exc:
        log.info("RF exposure input refused: %s", exc)
        return jsonify({"error": str(exc), "cases": []}), 400
    except (TypeError, ValueError) as exc:
        log.warning("RF exposure evaluation rejected: %s", exc)
        return jsonify({"error": "check the numbers entered", "cases": []}), 400


@app.route("/api/rf-exposure/pdf", methods=["POST"])
def api_rf_exposure_pdf():
    """The same evaluation as a station record to print and post."""
    station, cases = _rf_payload(request.get_json(force=True) or {})
    if not cases:
        abort(400, "no bands to evaluate")
    try:
        evaluation = rfexposure.evaluate(station, cases)
    except rfexposure.InvalidCase as exc:
        log.info("RF exposure PDF refused: %s", exc)
        abort(400, str(exc))
    pdf = rfpdf.build(evaluation, station)
    call = (station.get("callsign") or "station").replace("/", "-")
    name = f"RF-exposure-{call}-{station['date']}.pdf"
    log.info("RF exposure PDF generated for %s: %d bands, compliant=%s",
             call, len(cases), evaluation["compliant"])
    row = prints.keep(pdf, name, "rf-exposure",
                      f"Station RF exposure record - {call}",
                      {"callsign": call, "date": station["date"],
                       "compliant": evaluation["compliant"]})
    return _print_reply(row, _wants_raw(request.get_json(silent=True) or {}))


@app.route("/api/callsign/<call>")
def api_callsign(call):
    """Look up a US amateur license. 503 when the lookup cannot be reached."""
    found = callsign.lookup(call, refresh=request.args.get("refresh") == "1")
    if found is None:
        return jsonify({"ok": False,
                        "error": "license lookup unavailable - check the "
                                 "callsign, or the network"}), 503
    return jsonify({"ok": True, **found})


@app.route("/api/geocode")
def api_geocode():
    """Places matching a name, for the location boxes.

    Accepts a grid square or a lat,lon pair too, so one input can take whatever
    the operator happens to know.
    """
    query = request.args.get("q", "")
    if not query.strip():
        return jsonify({"results": []})
    direct = geocode.resolve(query, allow_lookup=False)
    if direct and direct.get("kind") in ("grid", "coordinates"):
        return jsonify({"results": [direct]})
    # The held spots first - they need no network and a beach has none -
    # and then whatever the geocoder can add.
    results = landmarks.search(query)
    try:
        results += geocode.search(query, limit=int(request.args.get("limit", 6)))
    except ValueError:
        results += geocode.search(query)
    if not results:
        # The geocoder unreachable, or no help with a misspelling: a town or a
        # park the unit holds, by that name or the nearest spelling of it.
        town = geocode.held(query, close=True) or references.by_name(query, close=True)
        if town:
            results.append(town)
    if not results:
        log.info("geocode found nothing for %r", query[:80])
    return jsonify({"results": results})


# ------------------------------------------------------------------- party
# A study party is a room on one unit: cohorts of players racing the same
# question, timed by their own clocks. None of it touches the database while a
# round is running - see elmer/party.py for why.

POOL_DIFFICULTY = {v: k for k, v in party.DIFFICULTIES.items()}


def _class_difficulty():
    """The table difficulty that goes with the class this station holds.

    A picker should open where the operator actually lives. A General running
    a table is running it on General unless they say otherwise, and being
    handed Technician every time is the program asking a question it already
    knows the answer to. Novice and Advanced are not issued any more but are
    still held, and map onto the modern pool they most nearly resemble, the
    same way the gate maps them.
    """
    rung = gating.CLASS_RUNG.get((_class_held() or "").strip().title())
    if rung is None:
        return "technician"
    return ["technician", "general", "extra"][rung]


def _closed_why(connection, difficulty):
    """Why the operator at the controls may not run this table on a class,
    or None if they may. The same gate the dashboard's pool cards keep: a
    newcomer with nothing answered and no callsign gets Technician and
    nothing else, and the next class is a reward for a reason. A table
    joined to somebody else's net takes the net's class and is not asked."""
    pool_id = party.DIFFICULTIES.get(str(difficulty or "").lower())
    if not pool_id:
        return None
    allowed, state = _open_pools(connection)
    if pool_id in allowed:
        return None
    return gating.why_closed(pool_id, state) or "that class is not open here yet"


def _tournament_choices(connection=None):
    """What a tournament can be run on, grouped by track for the pickers:
    (key, label, why closed or None). The commercial pools only when the
    station has switched them on; the amateur classes as the gate has them."""
    order = list(party.DIFFICULTIES)
    show = True
    closed = {}
    if connection is not None:
        show = bool(db.get_profile(connection)["settings"].get("commercial"))
        closed = {k: _closed_why(connection, k) for k in order}
    return ([(k, party.LABELS[k], closed.get(k)) for k in order
             if party.TRACK_OF.get(k) == "amateur"],
            [(k, party.LABELS[k], closed.get(k)) for k in order
             if show and party.TRACK_OF.get(k) == "commercial"])


def _net_name_for(difficulty):
    """What to call a net, so several on one network tell themselves apart.

    A hamfest can easily hold three at once - Technician in one corner,
    General in another, Extra in the next room - and "ELMER Net" three times
    over tells a unit deciding where to report exactly nothing. The material is
    the thing that distinguishes them, so it is the name.
    """
    label = party.LABELS.get(difficulty, "").split("\u2014")[0].strip()
    return f"{label} net" if label else "ELMER Net"


def _party_or_404():
    room = party.room()
    if room is None:
        # Closed on purpose is not the same as never there, or as a network
        # that failed: a screen or a phone that asks after a table its host
        # closed is told so, with when, and can say it in those words.
        note = party.closed_note()
        if note:
            abort(make_response(jsonify({"ok": False, "ended": note,
                                         "error": "the host closed this table"}), 410))
        abort(404, "no party is running on this unit")
    return room


@app.route("/api/party/open", methods=["POST"])
def api_party_open():
    """Start a party on this unit. The host's screen calls this once."""
    body = request.get_json(silent=True) or {}
    party.close_room()
    room = party.room(create=True, cohorts=int(body.get("cohorts", 2) or 2))
    log.info("party opened: %d cohorts, cap %d",
             len(room.cohorts), room.health()["cap"])
    return jsonify(room.state())


@app.route("/api/party/join", methods=["POST"])
def api_party_join():
    """Take a seat, if there is one.

    A refusal is a normal answer here, not an error to be swallowed: the whole
    point of the cap is that somebody is told to use the next unit rather than
    being let in to make the round slow for everybody.
    """
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    # A page from before this build asking to join is a page that will not
    # show what this build shows - and the only thing it can be told is
    # this, in the one place its old script does display a reason. A phone
    # sat through a whole intermission on a page its browser had kept since
    # the day before; the pages now send the build they were served from,
    # and a browser's page that sends none, or another, is asked to reload.
    # Scripts and tests do not carry a browser's User-Agent and are let in.
    page_build = body.get("build")
    from_browser = "Mozilla/" in (request.headers.get("User-Agent") or "")
    if from_browser and page_build != _build():
        log.info("party: a page from build %s asked to join build %s - told to reload",
                 page_build or "(before builds were sent)", _build())
        return jsonify({"joined": False, "stale": True,
                        "reason": "This page is older than ELMER is now - "
                                  "close it and scan the code again, or reload "
                                  "the page, and you will be in."}), 409
    cohort = body.get("cohort")
    player, why = room.join(body.get("name"), int(cohort) if cohort else None,
                            cert_name=body.get("cert_name"),
                            device=body.get("device"),
                            previous=body.get("previous"),
                            license=body.get("license"))
    if player is not None and not player.bot:
        try:
            _note_regular(conn(), player.name)
        except Exception as exc:                           # pragma: no cover
            log.debug("regulars: %s", exc)
        if room.clubhouse is not None and room.people_here() >= party.FOURSOME:
            log.info("party: the group is full - departing the clubhouse")
            _golf_depart(room)
    if player is None:
        return jsonify({"joined": False, "reason": why,
                        "health": room.health()}), 409
    # Somebody is here now, so the table stops waiting to be told. A person
    # who scanned the code and got a screen that says "waiting" with nothing
    # behind it has been handed a broken program, whatever the code does.
    _party_arm_start(room)
    return jsonify({"joined": True, "player": player.as_dict(),
                    "state": room.state(player.id)})


def _with_hall(state, who_name=None):
    """The hall's shootout and show, as this table sees them, on the table's
    own state.

    The pick in a hall shootout is the table's, and the subjects went up on
    the table's screen alone - which is not what anybody at the table was
    looking at. Reported from the second Pi: "the driver said it was my turn
    to choose, and nothing appeared." So every phone at the picking table
    gets the subjects too, and any of them may tap.
    """
    link = cohort.bridge()
    if link is None:
        return state
    if getattr(link, "hall_shootout", None) or getattr(link, "hall_cutthroat", None) \
            or getattr(link, "hall_golf", None):
        state["hall"] = {"shootout": link.hall_shootout,
                         "cutthroat": getattr(link, "hall_cutthroat", None),
                         "golf": getattr(link, "hall_golf", None),
                         "table": link.name, "mode": link.net_mode}
    show_state = getattr(link, "hall_show", None)
    if show_state:
        # Announcements for one seat reach that seat's phone and no other
        # screen: the table screen gets what is for the table and the hall,
        # a phone gets those and its own. Filtered here, on the unit, because
        # net control addressed them by name and only this unit knows which
        # device is asking.
        mine = [a for a in show_state.get("announcements") or []
                if not a.get("seat") or (
                    who_name and a["seat"].lower() == who_name.lower())]
        if not state.get("hall"):            # the room says None, not absent
            state["hall"] = {"table": link.name, "mode": link.net_mode}
        state["hall"]["show"] = dict(show_state, announcements=mine)
        # Where a sponsor's image lives: on net control, at the address this
        # unit already talks to.
        state["hall"]["master"] = link.url
    return state


@app.route("/api/people")
def api_people():
    """How many real people this unit is serving right now, and where.

    For the window that stops the server when it closes (owner.js): the
    people at this unit's own table, and the people at the other tables of a
    net this unit is running. Practice players are not people, and neither -
    for this count - is anybody seated at the screen itself: they are looking
    at the window, and closing it is their own doing. This is what "closing
    this window ends their game" is counted from.
    """
    room = party.room()
    # Only the people the closing would surprise: on phones, not at the
    # screen whose window this is. And none at all during golf: the party
    # is on the scorecard, in the clubhouse and on the course, and the
    # operator can see everyone in it - no warning is wanted there.
    golfing = room is not None and (room.clubhouse is not None or room.golf is not None)
    here = 0 if golfing else (room.people_elsewhere() if room is not None else 0)
    others, tables = 0, 0
    net = netcontrol.net()
    if net is not None:
        mine = cohort.default_unit_id()
        for u in net.board().get("units", []):
            if u.get("present") and u.get("id") != mine and u.get("players"):
                others += int(u["players"])
                tables += 1
    return jsonify({"here": here, "others": others, "tables": tables,
                    "total": here + others})


@app.route("/api/party/state")
def api_party_state():
    """What every device polls. Cheap on purpose: no database, no exam maths."""
    room = _party_or_404()
    started = time.perf_counter()
    try:
        who = int(request.args.get("player", "")) or None
    except ValueError:
        who = None
    player = room.players.get(who) if who is not None else None
    state = _with_hall(room.state(who), player.name if player else None)
    # Golf: while the director is addressing the next stroke the closed round
    # before it is still on the table, and a screen drawing that round would
    # never show the address - with a person's address waiting on their Hit,
    # that was a round that stood still for ever. Said plainly, so the
    # screens draw the address instead.
    driver = autoplay.director()
    state["addressing"] = bool(driver and driver.state == "addressing" and state.get("golf"))
    # Whether a tournament is running here - what /api/party/auto-state
    # says, carried on the poll every table screen makes anyway. The table
    # used to ask for it on a timer of its own, every two seconds: three
    # hundred requests in ten minutes for one line of text.
    state["auto_state"] = {"auto": driver.as_dict() if driver else None, "mode": room.mode}
    # The table screen says what it is showing so the host can see the room;
    # the bridge carries it up with the next check-in.
    showing = request.args.get("showing")
    if showing is not None and who is None:
        link = cohort.bridge()
        if link is not None:
            link.showing = str(showing)[:40]
    # Whether the device polling this may start the game itself. One person
    # alone on an idle table gets the press; in a hall with others already in,
    # the table screen keeps it, so one phone cannot start a round while the
    # instructor is still talking.
    state["may_start"] = bool(room.people_here() == 1
                              and _party_may_begin(room))
    # The page compares this with its own and reloads when the unit has
    # moved on underneath it - see _no_stale_pages.
    state["build"] = _build()
    # Feed the moving cap with what this unit is really delivering.
    room.note_service((time.perf_counter() - started) * 1000.0)
    return jsonify(state)


@app.route("/api/party/round", methods=["POST"])
def api_party_round():
    """Put a question to the room.

    The difficulty is the license class, which is the pool. One shuffle is
    drawn here and shown to everybody, because two people looking at the same
    question in different orders are not racing the same question.
    """
    room = _party_or_404()
    _not_this_tables_part()
    body = request.get_json(silent=True) or {}
    try:
        rnd = _ask_party(body.get("difficulty", "technician"),
                         body.get("section"), body.get("seconds"))
    except ValueError as exc:
        abort(400, str(exc))
    log.info("party round %d: %s %s", rnd.number, rnd.pool_id, rnd.question_id)
    return jsonify(room.state())


@app.route("/api/party/qbingo/call", methods=["POST"])
def api_party_qbingo_call():
    """The table keys the next Q signal. The screen plays it from the state."""
    room = _party_or_404()
    code, why = room.qbingo_call()
    if code is None:
        return jsonify({"ok": False, "error": why}), 409
    return jsonify({"ok": True, "qbingo": room.qbingo_view()})


@app.route("/api/party/qbingo/mark", methods=["POST"])
def api_party_qbingo_mark():
    """A player marks, or unmarks, a square on their card."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        who = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    ok, why = room.qbingo_mark(who, body.get("square"), body.get("on", True) is not False)
    if not ok:
        return jsonify({"ok": False, "error": why}), 409
    return jsonify({"ok": True})


@app.route("/api/party/qbingo/claim", methods=["POST"])
def api_party_qbingo_claim():
    """A player calls bingo; the call is checked against what was keyed."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        who = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    won, words = room.qbingo_claim(who)
    return jsonify({"ok": True, "won": won, "words": words})


@app.route("/api/party/answer", methods=["POST"])
def api_party_answer():
    """One answer, timed by the player's own clock."""
    room = _party_or_404()
    started = time.perf_counter()
    body = request.get_json(silent=True) or {}
    try:
        who = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    chosen = body.get("chosen")
    rnd = room.round
    if body.get("extra"):
        # Answering along with somebody else's stroke: extra credit, golf's
        entry, why = room.submit_extra(who, chosen, body.get("ms"))
        room.note_service((time.perf_counter() - started) * 1000.0)
        if entry is None:
            return jsonify({"accepted": False, "reason": why}), 409
        return jsonify({"accepted": True, "ms": entry["ms"], "extra": True})
    server_ms = (time.monotonic() - rnd.opened_at) * 1000.0 if rnd else None
    # A golfer's swing comes with the answer: where they stopped the meter.
    entry, why = room.submit(who, chosen, body.get("ms"), server_ms, meter=body.get("meter"))
    room.note_service((time.perf_counter() - started) * 1000.0)
    if entry is None:
        return jsonify({"accepted": False, "reason": why}), 409
    # Correctness is deliberately not returned yet: it is revealed when the
    # round closes, so nobody learns the answer by watching a neighbour.
    return jsonify({"accepted": True, "ms": entry["ms"],
                    "everyone_in": room.everyone_answered()})


# How long a table waits after somebody arrives before it starts by itself.
# Long enough for a second and a third person to get in behind the first,
# short enough that one operator with a phone is not left reading a countdown.
AUTO_START_SECONDS = 15.0


def _quiet_op25(reason):
    """Stop OP25 if the operator left it on, so a game has the Pi to itself.

    Called at the discrete moments a unit takes up a game - opening a net,
    starting a tournament, joining one - never on a poll. Cheap and silent
    when OP25 is not running or the setting is off. See elmer.op25.
    """
    try:
        stopped = op25.stop_if_wanted(conn(), reason=reason)
        if stopped:
            log.info("op25: freed the Pi for %s (%d process(es))",
                     reason, len(stopped))
    except Exception:                     # never let this hold up a game
        pass


def _party_under_net():
    """Whether this table takes its rounds from somebody else.

    A table in a hall answers the question net control put up. One that
    started its own would have its players answering something nobody else in
    the room was looking at, so nothing here fires while a net has it.
    """
    return cohort.bridge() is not None


def _not_this_tables_part():
    """Refuse, in a sentence, a press that belongs to net control.

    A table in a hall answers the question the hall put up. Its screen used
    to keep the host's buttons - start a tournament, a shootout, ask one
    question, close the round - and none of them checked, so a press on the
    second Pi started a director asking its own questions underneath the
    hall's, with the bridge still starting the hall's rounds on top: two
    games on one table. The screen no longer offers them while the table is
    a node, and this is the same rule on the server, where it holds against a
    stale page too.

    A node on the person's word, not the machine's. Auto-join checks a table
    in the moment it hears a net, and a table that only checked in has
    nobody at it who chose the hall's game - so it keeps its own buttons,
    and the offer to check in as ready sits beside them. Ready is the press
    that hands the table to the hall. Until then a class at one unit plays
    that unit's own questions, net or no net.
    """
    link = cohort.bridge()
    if link is None or not link.ready:
        return
    whose = link.net_name or "net control"
    abort(409, f"this table takes its rounds from {whose} - "
               "the host runs the game from there")


def _table_yields_to_hall(room):
    """Whatever this table was running on its own stops, because the hall
    has it now.

    Joining is not the end of a game in progress by itself: the director kept
    asking its own questions after the bridge was made, so the table's
    players had two rounds arriving at once. One game per table; the hall's
    is the one, and the round that was open is scored so the people in it
    are not left holding a question nobody will close.
    """
    director = autoplay.director()
    was_running = bool(director and (director.as_dict() or {}).get("running"))
    autoplay.stop()
    room.disarm_start()
    if room.round is not None and not room.round.closed:
        room.close_round()
    room.end_shootout()
    if was_running:
        log.info("party: this table's own game stands down for the hall")


def _party_playing(room):
    """Whether a game is already under way, by whatever route.

    A round whose clock has run out and that nothing is driving is not a game
    in progress, it is the wreckage of one - and counting it as live is how a
    table stopped mid-question stays unstartable for ever, which is the same
    dead end this exists to remove, one step further in.
    """
    director = autoplay.director()
    if director and (director.as_dict() or {}).get("running"):
        return True
    if room.baseball is not None and not room.baseball.over():
        return True                       # CW Baseball keeps its own clock
    rnd = room.round
    return rnd is not None and not rnd.closed and not rnd.expired()


def _party_may_begin(room):
    """Whether this table is free to start a game on its own account."""
    return (not _party_under_net() and not _party_playing(room)
            and room.people_here() > 0)


def _party_class():
    """What to ask when nobody has said: the class the operator is studying.

    Needs a request to read the profile, so it is worked out while one is in
    hand and carried into the timer rather than looked up from inside it.
    """
    settings = db.get_profile(conn())["settings"]
    named = (settings.get("license_class")
             or (settings.get("license") or {}).get("license_class") or "")
    named = str(named).strip().lower()
    return named if named in party.DIFFICULTIES else "technician"


def _party_begin(room, difficulty, armed_only=False):
    """Put the first question up and let the director carry it from there."""
    if armed_only and (not room.waiting_to_start() or party.room() is not room):
        return False                     # somebody started it, all left, or the table closed
    if armed_only and (room.clubhouse is not None or room.golf is not None):
        room.disarm_start()
        return False                     # the group is in the clubhouse, or out on the course
    room.disarm_start()
    if not _party_may_begin(room):
        return False
    room.end_shootout()               # what starts on its own is a tournament
    room.fill_bots(None)
    _quiet_op25("a tournament is starting")
    seconds = party.DEFAULT_ROUND_SECONDS
    autoplay.start(room, lambda: _ask_party(difficulty, None, seconds))
    log.info("party: started on its own (%s)", difficulty)
    return True


def _party_pick_net(nets, mine):
    """Which of the nets out there this table should report to.

    The table chooses, not the player.  A General sitting down at a table in a
    Technician net answers Technician questions, which is material they have
    already passed and are therefore being asked to recall at speed - which is
    practice, and cheap practice at that.  Splitting a table's players onto
    different material would mean four people at one table racing four
    different questions, and that is not a race.

    So: the net studying what this unit studies, if there is one, and the
    busiest net otherwise.  `nets` arrives sorted with the fullest first.
    """
    for net in nets:
        if (net.get("difficulty") or "").lower() == mine:
            return net
    return nets[0] if nets else None


def _party_auto_join(room):
    """Attach this table to a net it can hear, before it starts one of its own.

    This is the difference between a room of Pis playing together and a room
    of Pis each running its own quiz.  Everything needed for the first has
    been here all along - net control serves one question to every table, the
    tables run their own rounds and time on the player's own clock - but the
    only way to wire a table in was for somebody to type an address into it,
    and the auto-start then committed the unit to playing alone fifteen
    seconds after anybody sat down.

    Returns True if this table is now somebody's table.
    """
    if cohort.bridge() is not None:
        return True                       # already reporting to somebody
    if netcontrol.net() is not None:
        # Hosting.  Its own table belongs in its own hall, and never in
        # somebody else's: a host that wandered off into a neighbour's net
        # would be serving one room and answering another.
        return False
    connection = conn()
    if not cohort.auto_join_wanted(connection):
        return False
    chosen = _party_pick_net(_nets_heard(), _party_class())
    if not chosen:
        return False
    # Checked in, not handed over: the table's own game, if one is running,
    # runs on. It stands down when somebody here presses ready.
    party.room(create=True, cohorts=1)
    _quiet_op25("this table is joining a net")
    link = cohort.connect(chosen["url"], None, None, conn=connection,
                          token=chosen.get("token"))
    _seed_from_heard(link, chosen)
    log.info("cohort: heard %s at %s and joined it", chosen["name"], link.url)
    return True


def _seed_from_heard(link, heard):
    """What the air already said about the net, on the bridge before its
    first check-in answers: the name, so the table screen can say which net
    it is in without waiting a poll, and the token, so the first reply is
    checked against the net that was joined rather than taken on trust.
    Nothing here is authoritative - the reply overwrites all of it with what
    the net says of itself, and the name in particular is expected to
    change under us."""
    if not heard:
        return
    if not link.net_name:
        link.net_name = str(heard.get("name") or "")[:60]
        link.net_difficulty = str(heard.get("difficulty") or "")[:20]
    if not link.net_token:
        link.net_token = str(heard.get("token") or "")[:24]


def _locate_net(token):
    """Where the net with this token is heard now - the bridge asks this when
    its address stops answering, and follows the answer."""
    live = discovery.neighbourhood()
    return live.net_by_token(token) if live is not None else None


cohort.locator = _locate_net


def _table_name(table):
    """What this table is called: the course, when golf is the game or
    the standing game - "Pebble Beach", not "Table 1" - and the table
    otherwise. The screens keep it current from the state as the game
    changes."""
    room = party.room()
    if room is not None:
        course = None
        if room.golf is not None:
            course = room.golf.course.get("name")
        elif room.clubhouse is not None:
            course = room.clubhouse["spec"].get("course_name")
        elif room.standing and room.standing.get("mode") == party.GOLF:
            course = room.standing["spec"].get("course_name")
        if course:
            return course.replace(" Golf Links", "").replace(" Golf Club", "").replace(" National", "")
    return f"Table {table}"


def _party_arm_start(room):
    """Join a net if one can be heard, and otherwise start on our own account."""
    if _party_auto_join(room):
        return                            # the hall's rounds arrive by wire
    if room.waiting_to_start() or not _party_may_begin(room):
        return
    if room.clubhouse is not None:
        return                            # a tee time is the start; the group departs on it
    if room.standing and room.standing.get("mode") in party.MODES:
        # The host set a game up beforehand: the first arrival is met by it -
        # golf's clubhouse with the tee time they chose, a CutThroat, a
        # shootout, a ballgame - not by a countdown.
        standing = room.standing
        room.set_standing(None)
        try:
            _apply_mode(room, standing["mode"], dict(standing.get("spec") or {}))
        except Exception as exc:                 # a refusal (409) or a fault: say so, fall back to the countdown
            log.warning("party: the standing %s could not start for the first arrival: %s",
                        standing["mode"], getattr(exc, "description", exc))
        else:
            log.info("party: the standing %s starts for the first arrival", standing["mode"])
            return
    difficulty = _party_class()
    room.arm_start(AUTO_START_SECONDS)
    _later(AUTO_START_SECONDS + 0.25, lambda: _party_begin(room, difficulty, True))


# The people who play at this table, and how they have done at golf: a list
# a seat's name box offers back (nobody should type their own name in twice),
# and a record board - rounds played, best to par, aces - kept with the
# unit's settings, by name, because a name is what a table knows.
REGULARS_KEY = "table_regulars"
RECORDS_KEY = "golf_records"
REGULARS_MOST = 24


def _note_regular(connection, name):
    name = str(name or "").strip()[:24]
    if not name:
        return
    try:
        rows = json.loads(db.unit_get(connection, REGULARS_KEY, "[]") or "[]")
    except ValueError:
        rows = []
    rows = [r for r in rows if r.get("name", "").lower() != name.lower()]
    rows.insert(0, {"name": name, "last": date.today().isoformat()})
    db.unit_set(connection, REGULARS_KEY, json.dumps(rows[:REGULARS_MOST]))


def _note_golf_records(connection, board, course_id, course_name, shots):
    """The round is over: every name on the card gets its round counted, its
    best to-par kept, and any ace this round on its tally."""
    try:
        recs = json.loads(db.unit_get(connection, RECORDS_KEY, "{}") or "{}")
    except ValueError:
        recs = {}
    aces = {}
    for s in shots or []:
        if s.get("ace"):
            aces[s.get("name")] = aces.get(s.get("name"), 0) + 1
    for row in board or []:
        if row.get("bot") or not row.get("name"):
            continue
        r = recs.setdefault(row["name"], {"rounds": 0, "best_to_par": None, "best_course": None, "aces": 0})
        r["rounds"] += 1
        to_par = row.get("to_par")
        if to_par is not None and (r["best_to_par"] is None or to_par < r["best_to_par"]):
            r["best_to_par"], r["best_course"] = to_par, course_name or course_id
        r["aces"] += aces.get(row["name"], 0)
        r["last"] = date.today().isoformat()
    db.unit_set(connection, RECORDS_KEY, json.dumps(recs))
    return recs


@app.route("/api/party/regulars")
def api_party_regulars():
    """Who has played at this table, and the golf record board."""
    connection = conn()
    try:
        regulars = json.loads(db.unit_get(connection, REGULARS_KEY, "[]") or "[]")
    except ValueError:
        regulars = []
    try:
        records = json.loads(db.unit_get(connection, RECORDS_KEY, "{}") or "{}")
    except ValueError:
        records = {}
    board = sorted(({"name": n, **r} for n, r in records.items()),
                   key=lambda r: (-(r.get("aces") or 0), r["best_to_par"] if r.get("best_to_par") is not None else 99, r["name"]))
    return jsonify({"regulars": [r["name"] for r in regulars], "records": board})


@app.route("/api/golf/proshop")
def api_golf_proshop():
    """The pro shop: the unit's record board, and the wall - the certificates
    of whoever is at the table, hung by them from their own account. The
    program carries nobody's wall."""
    connection = conn()
    profile = db.get_profile(connection)
    whose = profile.get("callsign") or profile.get("display_name") or ""
    regs = api_party_regulars().get_json()
    return jsonify({"whose": whose, "wall": awards.wall(connection.user_id), "records": regs.get("records", [])})


# The lounge's frames, as percentages of the picture (elmers_lounge.jpg,
# 1408 x 768), measured off it on a pixel grid: left, top, width, height. The large
# ones take certificates in this order - the two beside the window first,
# the far wall, then the shelves; the small ones take the regulars' names.
LOUNGE_FRAMES = [
    (3.41, 16.67, 3.69, 17.45),
    (9.59, 19.79, 3.05, 15.1),
    (14.77, 21.88, 2.49, 13.54),
    (19.03, 23.7, 2.06, 12.24),
    (3.41, 41.41, 3.69, 15.89),
    (9.59, 41.93, 3.05, 14.06),
    (14.77, 42.45, 2.49, 12.24),
    (19.03, 42.97, 2.06, 11.07),
]
# The regulars' names: the two frames the left edge cuts, and the picture above the screen.
LOUNGE_SMALL = [
    (0.0, 15.36, 1.42, 18.75),
    (0.0, 41.15, 1.07, 16.15),
    (34.52, 29.43, 4.97, 8.07),
]


@app.route("/lounge")
def lounge_page():
    """A room with the operator's own things in it - the wall as decor."""
    connection = conn()
    return render_template("lounge.html", frames=LOUNGE_FRAMES, small=LOUNGE_SMALL,
                           awards=_my_awards(connection), **profile_block(connection))


@app.route("/api/awards")
def api_awards():
    return jsonify({"wall": awards.wall(conn().user_id), "fields": list(awards.FIELDS)})


@app.route("/api/awards/add", methods=["POST"])
def api_awards_add():
    """Hang a certificate on the wall of the person signed in."""
    up = request.files.get("file")
    if up is None or not up.filename:
        abort(400, "no file")
    caption = {k: request.form.get(k, "") for k in awards.FIELDS}
    connection = conn()
    ok, message = awards.add(connection.user_id, up.stream, up.filename, caption)
    if not ok:
        abort(400, message)
    return jsonify({"ok": True, "name": message, "wall": awards.wall(connection.user_id)})


@app.route("/api/awards/caption", methods=["POST"])
def api_awards_caption():
    body = request.get_json(silent=True) or {}
    connection = conn()
    if not awards.recaption(connection.user_id, str(body.get("name") or ""), body):
        abort(404, "no such certificate of yours")
    return jsonify({"ok": True, "wall": awards.wall(connection.user_id)})


@app.route("/api/awards/remove", methods=["POST"])
def api_awards_remove():
    body = request.get_json(silent=True) or {}
    connection = conn()
    if not awards.remove(connection.user_id, str(body.get("name") or "")):
        abort(404, "no such certificate of yours")
    return jsonify({"ok": True, "wall": awards.wall(connection.user_id)})


@app.route("/awards/<int:user_id>/<name>")
def awards_picture(user_id, name):
    """A certificate, for the wall - anyone at the table may look at a wall."""
    if "/" in name or "\\" in name or not name.endswith(".jpg"):
        abort(404)
    here = awards.folder(user_id)
    if not (here / name).is_file():
        abort(404)
    return send_from_directory(str(here), name, mimetype="image/jpeg", max_age=3600)


def _golf_draw(room, pool, to):
    """One question for this stroke, the golf way, and marked asked."""
    by_section = {}
    for q in pool.by_id.values():
        by_section.setdefault(q["section"], []).append(q["id"])
    # The questions this unit has shown anybody, so the unmet come first -
    # on a connection of its own, since the director draws from its thread.
    try:
        _c = db.connect()
        try:
            seen = db.seen_questions(_c, pool.pool_id)
        finally:
            _c.close()
    except Exception:
        seen = set()
    drawn, _ = room.golf.draw(by_section, list(pool.by_id), to, seen)
    room.golf.note_asked(drawn)
    return drawn


def _prepare_next_stroke(room, summary):
    """While the room reads a stroke's result, the next stroke is got
    ready: the question is drawn for whoever is away next, and its figure
    - the one thing a screen has to fetch - is named on the state so the
    screens fetch it now rather than when it goes up. The draw is exact:
    after a stroke the rules already know who is away and where their ball
    lies, which is all the draw depends on."""
    g = room.golf
    if g is None or g.over() or not summary.get("golf"):
        room.golf_next = None
        return
    to = g.away()
    if to is None:
        room.golf_next = None
        return
    pool_id = party.DIFFICULTIES.get(str(summary.get("difficulty") or "").lower()) \
        or party.DIFFICULTIES.get(getattr(room, "golf_difficulty", ""), None)
    pool = get_pool(pool_id) if pool_id else None
    if pool is None:
        room.golf_next = None
        return
    drawn = _golf_draw(room, pool, to)
    q = pool.by_id[drawn]
    room.golf_next = {"to": to, "id": drawn, "figure": pool.figure_url(q)}


def _table_writes_its_rounds(room):
    """A table's own rounds go into the log a hall's do, once per room.

    Every game at a table - the tournament, the shootout, CutThroat, golf -
    is people meeting questions under a clock, which is the measurement the
    difficulty measure is made from and the count the field report gives.
    Only the table's own rounds: a hall's are written by net control, with
    everybody's in them, and a node writing its share again would count
    them twice across the fleet. Nobody's name goes in; see db.hall_who.
    """
    if getattr(room, "_writes_rounds", False):
        return
    room._writes_rounds = True

    def _write(summary):
        rows = [r for r in (summary.get("given") or []) if not r.get("bot")]
        if not rows:
            return
        for r in rows:
            r["unit"] = cohort.default_unit_id()
        connection = db.connect()
        try:
            if summary.get("tag") is None:            # our own round; a hall's is net control's to log
                db.log_hall_round(connection, summary.get("pool") or "",
                                  summary.get("question_id") or "",
                                  summary.get("section") or "", rows,
                                  room.log_key, mode=summary.get("mode") or "tournament")
            _credit_players(connection, summary, rows)
            connection.commit()
        finally:
            connection.close()
    room.on_round_closed.append(_write)

    def _prepare(summary):
        try:
            _prepare_next_stroke(room, summary)
        except Exception as exc:                          # pragma: no cover
            log.debug("golf: could not prepare the next stroke: %s", exc)
    room.on_round_closed.append(_prepare)

    def _records(summary):
        g = summary.get("golf") or {}
        if not g.get("round_over"):
            return
        view = room.golf_view() or {}
        board = [{**r, "bot": (view.get("balls") or {}).get(str(r["player"]), {}).get("bot")
                  or any(p.id == r["player"] and p.bot for p in room.players.values())}
                 for r in view.get("leaderboard") or []]
        shots = [s for r in room.golf.history for s in
                 ({**sh, "name": view["balls"].get(str(p), {}).get("name")} for p, sh in r.get("shots", {}).items())] if room.golf else []
        connection = db.connect()
        try:
            _note_golf_records(connection, board, view.get("course"), view.get("course_name"), shots)
            connection.commit()
        finally:
            connection.close()
    room.on_round_closed.append(_records)


def _accounts_by_name(connection):
    """The unit's accounts by callsign and by name, for crediting a seat:
    {CALL: id}, {name: id}. A name two accounts share names neither."""
    by_call, by_name, dupes = {}, {}, set()
    for prof in db.users(connection):
        call = (prof.get("callsign") or "").strip().upper()
        if call:
            by_call[call] = prof["id"]
        for name in {(prof.get("name") or "").strip().lower(), (prof.get("display_name") or "").strip().lower()}:
            if not name:
                continue
            if name in by_name and by_name[name] != prof["id"]:
                dupes.add(name)
            by_name.setdefault(name, prof["id"])
    for name in dupes:
        by_name.pop(name, None)          # two accounts with one name: neither is credited by it
    return by_call, by_name


def _credit_players(connection, summary, rows):
    """A person who sat down under their callsign gets the answer in their
    own study record, on the machine they sat at.

    KC9SP: the player should get credit for their questions on that
    machine too - towards carrying their questions and awards home. So a
    table's round, or a hall's landing on this table, is also a study
    answer for every player here whose name is an account on this unit:
    the same row study writes, marked with the game. A callsign held by a
    profile here names its person; so does the name of an account, when
    one account here has it - a family's unit seats "Grandkid" as surely
    as it seats KC9SP, and a golf round played under the name on the
    account should count for it. A name that is neither is credited
    nowhere - the record belongs to a person, and only their account says
    who that is.
    """
    by_call, by_name = _accounts_by_name(connection)
    if not by_call and not by_name:
        return
    mode = f"table:{summary.get('mode') or 'tournament'}" if summary.get("tag") is None else "hall"
    pool_id, qid = summary.get("pool") or "", summary.get("question_id") or ""
    for r in rows:
        call = party.callsign_of(r.get("name"))
        user_id = by_call.get(call) if call else None
        if user_id is None:
            user_id = by_name.get(str(r.get("name") or "").strip().lower())
        if user_id is None:
            continue
        connection.user_id = user_id
        ms = int(r["ms"]) if r.get("ms") else None
        db.log_answer(connection, pool_id, qid, summary.get("section") or "",
                      bool(r.get("correct")), r.get("chosen"), ms, mode)
        _credit_card(connection, pool_id, qid, bool(r.get("correct")), ms)


def _credit_card(connection, pool_id, question_id, correct, ms):
    """The rest of what a study answer does, for an answer given at a table:
    the card is graded and rescheduled - a miss lapses it, so it comes up
    in Review with its explanation; a right answer moves it on, which is
    what readiness is measured from - and the XP, the streak and the run
    are the person's. Everything a study answer earns, because it was the
    same question answered by the same person; only the room was different.
    Standings are left to the next study session, which refreshes them."""
    try:
        card = db.get_card(connection, pool_id, question_id)
        now = db.utcnow()
        was_due = bool(card and card["due"] and card["due"] <= now.isoformat())
        keeping = gating.study_style(pool_id, db.get_profile(connection)["settings"])["style"] == "keep"
        fields = srs.schedule(card, srs.grade(correct, ms), now, keeping=keeping)
        fields.update({
            "seen": (card["seen"] if card else 0) + 1,
            "correct": (card["correct"] if card else 0) + int(correct),
            "run": ((card["run"] if card else 0) + 1) if correct else 0,
            "last_ms": ms,
        })
        db.upsert_card(connection, pool_id, question_id, **fields)
        game.add_xp(connection, game.xp_for_answer(correct, ms, card, was_due))
        streak_days = game.touch_streak(connection)
        _, best_run = game.bump_run(connection, correct)
        total = connection.execute("SELECT COUNT(*) c FROM answer_log WHERE user_id = ?",
                                   (connection.user_id,)).fetchone()["c"]
        game.check_answer_achievements(connection, best_run, total, streak_days, datetime.now().hour)
    except Exception as exc:                                 # credit must never break a round
        log.warning("credit: %s: %s", type(exc).__name__, exc)


def _table_class_or_403(difficulty):
    """A class this table may not run on, for the operator at the controls,
    is refused with the gate's own sentence - the same one the dashboard
    shows beside a closed pool. Only from a request: the director's rounds
    were gated when the game began."""
    if not has_request_context():
        return
    why = _closed_why(conn(), difficulty)
    if why:
        abort(403, why)


def _ask_party(difficulty="technician", section=None, seconds=None):
    """Put one question to the table. Shared by the button and the director."""
    pool_id = party.DIFFICULTIES.get(str(difficulty).lower())
    if not pool_id:
        raise ValueError(f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
    _table_class_or_403(difficulty)
    pool = _pool_or_404(pool_id)
    room = _party_or_404()
    _table_writes_its_rounds(room)
    if room.mode == party.SHOOTOUT and not section:
        # In a shootout the subject is the picker's, not the button's. A
        # practice player holding the pick chooses now; a person's choice is
        # waited for, and pressing the button before they have made it is
        # told so rather than handed a question from nowhere.
        if room.shootout_over():
            raise ValueError("the shootout is over")
        room.choose_for_bot()
        section = room.take_pick()
        if not section:
            who = (room.shootout_view() or {}).get("picker_name") or "the picker"
            raise ValueError(f"waiting for {who} to choose the subject")
    ids = [q["id"] for q in pool.by_id.values()
           if not section or q["section"] == section]
    if not ids:
        raise ValueError("no questions in that section")
    # New questions first. A question nobody on this unit has met is the
    # clean measurement of its difficulty - first exposures only, see
    # difficulty.py - and the one a class has not been asked yet, so the
    # draw is from those while there are any, and from all of them after.
    # A connection of its own: the director asks from its own thread,
    # where there is no request to borrow one from.
    try:
        _c = db.connect()
        try:
            seen = db.seen_questions(_c, pool.pool_id)
        finally:
            _c.close()
    except Exception:
        seen = set()
    fresh = [i for i in ids if i not in seen]
    # Golf is played one stroke at a time: the question goes to whoever is
    # away, and it is not timed - the limit here is only for a golfer who
    # has walked off, and no screen shows it. And golf draws its own way:
    # one area a hole, every question once, the misses again, then by
    # hardness against the lie - see golf.Golf.draw.
    to = room.golf_away() if room.mode == party.GOLF else None
    if room.mode == party.GOLF:
        if to is None:
            raise ValueError("nobody is away")
        # Drawn already, while the last stroke's result was being read, if
        # it was drawn for this player - see _prepare_next_stroke; else now.
        ready = getattr(room, "golf_next", None)
        if ready and ready.get("to") == to and ready["id"] in pool.by_id:
            question = pool.by_id[ready["id"]]
            room.golf_next = None
        else:
            question = pool.by_id[_golf_draw(room, pool, to)]
    else:
        question = pool.by_id[random.choice(fresh or ids)]
    shown = presentation(question)
    return room.start_round(
        pool_id, question["id"], shown["answer"],
        seconds=(party.GOLF_SECONDS if to is not None
                 else float(seconds or party.DEFAULT_ROUND_SECONDS)),
        payload={"text": question["text"], "choices": shown["choices"],
                 "section": question["section"],
                 "section_title": pool.section_title(question["section"]),
                 "figure": pool.figure_url(question),
                 "highlight": pool.figure_highlight(question),
                 "difficulty": str(difficulty).lower()},
        to=to)


def _headline(shouted):
    """COMMISSION'S RULES, as a heading: str.title() gives Commission'S."""
    return " ".join(w[:1].upper() + w[1:].lower() for w in str(shouted).split())


def _subject_name(long_title, limit=48):
    """The first clause of a section title, which is what the section is."""
    head = re.split(r"[;:]", str(long_title or ""), 1)[0].strip()
    if len(head) > limit:
        cut = head[:limit].rsplit(" ", 1)[0].rstrip(" ,")
        return cut + "\u2026"
    return head


@app.route("/api/party/mode", methods=["POST"])
def api_party_mode():
    """Which game this table is playing: a tournament, a shootout, a CutThroat, or golf.

    A shootout needs the subjects of the pool being played, with their titles,
    because "T5C" is a filing reference and "Electrical principles" is a thing
    somebody can decide they are good at. The class comes from the body or
    from what this operator is studying, the same way the tournament's does.
    """
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    wanted = str(body.get("mode") or party.TOURNAMENT).lower()
    if wanted not in party.MODES:
        abort(400, f"mode must be one of {list(party.MODES)}")
    if room.round is not None and not room.round.closed:
        abort(409, "a question is still open")
    # A node takes its game from the hall, standing or started: the check
    # used to live inside _apply_mode, and the standing-game branch below
    # returned before reaching it, so a node with nobody seated could set a
    # game of its own underneath the hall's.
    if wanted != party.TOURNAMENT:
        _not_this_tables_part()
    # A game somebody chose beats the countdown a seat armed: left armed, it
    # fired fifteen seconds after the first person sat and put a tournament
    # over the top of the tee time they had just booked.
    if wanted != party.TOURNAMENT:
        room.disarm_start()
    if wanted != party.TOURNAMENT and room.people_here() == 0 and not body.get("watch"):
        # Nobody here yet: the game is the standing game, chosen as often
        # as the host likes until somebody arrives, and started for them
        # the moment they do. The tile stays lit meanwhile.
        spec = dict(body)
        if wanted == party.GOLF:
            difficulty = str(body.get("difficulty") or _party_class()).lower()
            _table_class_or_403(difficulty)
            course = golf.course_for_pool(difficulty) or next(iter(golf.courses().values()))
            weather.prefetch(course)
            spec.update({"course": course["id"], "course_name": course["name"],
                         "holes_word": str(body.get("holes") or "front").lower(), "difficulty": difficulty})
            spec.setdefault("tee_in", DEFAULT_TEE_IN)
            if not float(spec.get("tee_in") or 0):
                spec["tee_in"] = DEFAULT_TEE_IN
        room.set_standing(wanted, spec, spec.get("tee_in") or 0)
        room.end_shootout()
        room.end_cutthroat()
        room.end_golf(how="the host stopped the round")
        room.end_baseball()
        # An earlier booking and its practice players do not outlive the
        # choice: a foursome booked before the seat emptied was still in
        # the clubhouse when "no companions" was chosen, and departed as
        # four. The standing game starts clean, with the count it was set with.
        room.leave_clubhouse()
        room.clear_bots()
        if wanted == party.GOLF and spec.get("companions") not in (None, ""):
            try:
                room.companions = max(0, min(3, int(spec["companions"])))
            except (TypeError, ValueError):
                pass
        log.info("party: %s set as the standing game - it starts for the first arrival (companions: %s)",
                 wanted, room.companions if room.companions is not None else "the foursome rule")
        return jsonify(room.state())
    _apply_mode(room, wanted, body)
    return jsonify(room.state())


def _apply_mode(room, wanted, body):
    """Start the game asked for, with whoever is here. The mode route
    with people at the table; the first arrival's join with a standing
    game set before them."""
    if wanted != party.QBINGO:
        room.end_qbingo()
    if wanted == party.QBINGO:
        # Q-code bingo: a card of meanings on every phone, the table keying
        # the codes. People only - see qbingo.py.
        room.leave_clubhouse()
        room.set_standing(None)
        room.end_shootout()
        room.end_cutthroat()
        room.end_golf(how="the host started Q-code bingo")
        room.end_baseball()
        room.clear_bots()
        try:
            wpm = int(body.get("wpm") or 0) or None
            every = int(body.get("every") or 0) or None
        except (TypeError, ValueError):
            wpm = every = None
        started, why = room.begin_qbingo(wpm, every)
        if started is None:
            abort(409, why)
        log.info("party: Q-code bingo started - %d players at %d wpm", len(started.cards), started.wpm)
        return
    if wanted == party.SHOOTOUT:
        _not_this_tables_part()      # the hall's shootout is the hall's
        difficulty = str(body.get("difficulty") or _party_class()).lower()
        _table_class_or_403(difficulty)
        pool_id = party.DIFFICULTIES.get(difficulty)
        if not pool_id:
            abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
        pool = _pool_or_404(pool_id)
        # The pool's section titles are whole sentences - "Current and
        # voltage: terminology and units, conductors and insulators,
        # alternating and direct current" - and thirty-three of them on a
        # phone with a clock running is a wall. The first clause is the
        # subject; the subelement it sits in is the heading.
        titles = {code: _subject_name(pool.section_title(code))
                  for code in pool.section_order}
        groups = {}
        for code in pool.section_order:
            sub = pool.subelement_of(code)
            meta = pool.subelement_meta.get(sub) or {}
            groups[code] = (sub, _headline(meta.get("title") or sub))
        # Practice players sit down first, because the shootout fixes its
        # seating order the moment it starts: a bot that arrived afterwards
        # would answer every question and never be able to take a letter.
        room.fill_bots(body.get("level"))
        started, why = room.begin_shootout(list(pool.section_order), titles,
                                           groups, body.get("pick_seconds"))
        if started is None:
            abort(409, why)
        # The director carries it from here, waiting on the pick between
        # questions.
        seconds = float(body.get("seconds") or party.DEFAULT_ROUND_SECONDS)
        room.end_cutthroat()
        autoplay.start(room, lambda: _ask_party(difficulty, None, seconds))
        log.info("party: shootout started (%s, %d players)", difficulty,
                 len(room.players))
    elif wanted == party.BASEBALL:
        # CW Baseball: the machine pitches code, the batting side copies it,
        # the fielding side keys it back. No director - the game keeps its
        # own clock and the screens drive it by polling. See cwball.py.
        _not_this_tables_part()
        room.disarm_start()
        room.fill_bots(body.get("level"))
        room.end_shootout()
        room.end_cutthroat()
        room.end_golf(how="the host stopped the round")
        room.leave_clubhouse()
        try:
            innings = max(1, min(9, int(body.get("innings") or 3)))
            base_wpm = max(5.0, min(30.0, float(body.get("wpm") or _cw_base_wpm())))
        except (TypeError, ValueError):
            abort(400, "check the numbers")
        league = str(body.get("league") or "little").lower()
        pitcher = str(body.get("pitcher") or "machine").lower()
        started, why = room.begin_baseball(innings, base_wpm, league, pitcher)
        if started is None:
            abort(409, why)
        _quiet_op25("CW Baseball is starting")
        log.info("party: CW Baseball started - %d innings at %.0f wpm, %d a side, %s league, %s pitching",
                 innings, base_wpm, len(started.lineups["A"]), started.league, started.pitcher_mode)
    elif wanted == party.CUTTHROAT:
        # Musical chairs with questions: drawn like a tournament's, no pick,
        # and the director asks until one player is left. See cutthroat.py.
        _not_this_tables_part()
        difficulty = str(body.get("difficulty") or _party_class()).lower()
        _table_class_or_403(difficulty)
        if difficulty not in party.DIFFICULTIES:
            abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
        room.fill_bots(body.get("level"))
        room.end_shootout()
        started, why = room.begin_cutthroat()
        if started is None:
            abort(409, why)
        seconds = float(body.get("seconds") or party.DEFAULT_ROUND_SECONDS)
        autoplay.start(room, lambda: _ask_party(difficulty, None, seconds))
        log.info("party: CutThroat started (%s, %d players)", difficulty,
                 len(room.players))
    elif wanted == party.GOLF:
        # A round on the course that goes with the pool - Pebble Beach for
        # Technician, the Old Course for General, Augusta for Extra. Front
        # nine unless asked; strokes given only if the handicap switch is
        # on, and then from each player's own study on this unit. With a
        # tee time, the round waits in the clubhouse for friends to join.
        # On an empty table, the round is the standing game: it waits for
        # the first person to scan in, and the clubhouse opens for them.
        _not_this_tables_part()
        difficulty = str(body.get("difficulty") or _party_class()).lower()
        _table_class_or_403(difficulty)
        if difficulty not in party.DIFFICULTIES:
            abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
        which = str(body.get("holes") or "front").lower()
        holes = {"front": list(range(1, 10)), "back": list(range(10, 19)),
                 "all": list(range(1, 19))}.get(which)
        if holes is None:
            try:
                holes = [int(n) for n in str(which).split(",") if 1 <= int(n) <= 18]
            except ValueError:
                holes = list(range(1, 10))
        course = golf.course_for_pool(difficulty) or next(iter(golf.courses().values()))
        weather.prefetch(course)
        spec = {"difficulty": difficulty, "holes": holes, "holes_word": which, "level": body.get("level"),
                "course": course["id"], "course_name": course["name"],
                "handicap": bool(body.get("handicap")),
                "handicaps": _golf_handicaps(room, difficulty, len(holes)) if body.get("handicap") else None,
                "seconds": float(body.get("seconds") or party.DEFAULT_ROUND_SECONDS)}
        room.end_shootout()
        room.end_cutthroat()
        room.end_golf(how="the host stopped the round")
        try:
            tee_in = max(0.0, float(body.get("tee_in") or 0))
        except (TypeError, ValueError):
            tee_in = 0.0
        # How many practice players: the host's count, 0 to 3, or the
        # foursome rule when the page did not say.
        companions = body.get("companions")
        try:
            companions = None if companions in (None, "") else max(0, min(3, int(companions)))
        except (TypeError, ValueError):
            companions = None
        if tee_in > 0 and room.people_here() < party.FOURSOME:
            room.book_clubhouse(spec, tee_in)
            room.fill_bots(body.get("level"), companions)   # after the booking, so it is a foursome
            _later(tee_in + 0.25, lambda: _golf_depart(room, armed_only=True))
            log.info("party: tee time in %.0fs at %s (%s, %d holes) - %d practice player(s) seated, companions %s",
                     tee_in, difficulty, which, len(holes), sum(1 for p in room.players.values() if p.bot),
                     "the foursome rule" if companions is None else companions)
        else:
            room.fill_bots(body.get("level"), companions)
            _start_golf(room, spec)
    else:
        room.leave_clubhouse()
        room.set_standing(None)
        room.end_shootout()
        room.end_cutthroat()
        room.end_golf(how="the host stopped the round")
        room.end_baseball()
        log.info("party: back to a tournament")


# A standing game's tee time, when the host set none: long enough for the
# person who scanned in to read the clubhouse and for friends to follow.
DEFAULT_TEE_IN = 300.0


def _golf_handicaps(room, difficulty, holes):
    """Strokes given, by player, from the study each has done on this unit:
    a callsign that is a profile here has an answer history; anybody else
    plays scratch, and the table is told who was given what."""
    pool_id = party.DIFFICULTIES.get(difficulty)
    connection = conn()
    by_call = {}
    for prof in db.users(connection):
        call = (prof.get("callsign") or "").strip().upper()
        if call:
            by_call[call] = prof["id"]
    given = {}
    for pid, pl in room.players.items():
        call = party.callsign_of(pl.name)
        user_id = by_call.get(call) if call else None
        if user_id is None:
            continue
        row = connection.execute(
            "SELECT COUNT(*) AS attempts, COALESCE(SUM(correct), 0) AS n_right "
            "FROM answer_log WHERE user_id = ? AND pool_id = ?", (user_id, pool_id)).fetchone()
        attempts = row["attempts"] or 0
        if attempts >= 20:
            strokes = golf.handicap_from_accuracy(row["n_right"] / attempts, holes)
            if strokes:
                given[pid] = strokes
    return given


def _start_golf(room, spec):
    """The group departs: the round starts with whoever is at the table.
    Called from the button, from the clubhouse's timer, and from a join that
    fills the group - so it takes no request and opens its own connection."""
    difficulty = spec["difficulty"]
    course = golf.course_for_pool(difficulty) or next(iter(golf.courses().values()))
    weather.prefetch(course)
    room.rebalance_bots()                 # a foursome, with whoever came
    started, why = room.begin_golf(course, spec["holes"], spec.get("handicaps"), spec["seconds"])
    if started is None:
        log.warning("party: golf could not start: %s", why)
        return False
    # How hard the pool's questions have measured on this unit, for the
    # draw to match to the lie once every question has been asked.
    try:
        started.hardness = difficulty_module_measure(party.DIFFICULTIES[difficulty])
    except Exception as exc:                          # pragma: no cover
        log.debug("golf: no hardness to draw by: %s", exc)
    seconds = spec["seconds"]
    room.golf_difficulty = difficulty
    room.golf_next = None
    autoplay.start(room, lambda: _ask_party(difficulty, None, seconds))
    log.info("party: golf started at %s, %d holes, %d players%s", course["id"], len(spec["holes"]),
             len(room.players), " (handicaps)" if spec.get("handicaps") else "")
    return True


def _golf_depart(room, armed_only=False):
    """Leave the clubhouse and tee off - when the time is up, the group is
    full, or somebody says play now. `armed_only` is the timer's word: it
    does nothing if the booking has already gone."""
    if armed_only and room.clubhouse is None:
        return False
    spec = room.leave_clubhouse()
    if spec is None:
        return False
    return _start_golf(room, spec)


@app.route("/golf/map/<course_id>/<int:n>.svg")
def golf_hole_map(course_id, n):
    """The hole as a yardage-book strip, from the card the game plays -
    hazards at their yards, the green, the tee. Static: cached a day."""
    try:
        course = golf.course(course_id)
    except KeyError:
        abort(404)
    h = next((x for x in course["holes"] if x["n"] == n), None)
    if h is None:
        abort(404)
    resp = app.response_class(golfmap.hole_svg(h, h.get("wind"), None, None, course["name"]),
                              mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


def _th(n):
    """1st, 2nd, 3rd, 4th ... the suffix alone."""
    n = int(n)
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


@app.route("/golf/course/<course_id>.svg")
def golf_course_map(course_id):
    """The whole course, drawn from its OpenStreetMap routing, filling the
    width and height asked for (the clubhouse frame's). Static: cached a day."""
    w = max(200, min(2000, int(request.args.get("w", 960) or 960)))
    h = max(120, min(2000, int(request.args.get("h", 420) or 420)))
    try:
        course = golf.course(course_id)
    except KeyError:
        abort(404)
    svg = coursemap.course_svg(course_id, w, h, title=course["name"])
    if svg is None:
        abort(404, "no map for this course")
    resp = app.response_class(svg, mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/golf/course/<course_id>/<int:n>.svg")
def golf_course_hole_map(course_id, n):
    """One hole from the routing, tee at the foot, no balls. Static: cached a day."""
    w = max(120, min(1200, int(request.args.get("w", 300) or 300)))
    h = max(160, min(1600, int(request.args.get("h", 400) or 400)))
    if not coursemap.has_map(course_id):
        abort(404, "no map for this course")
    svg = coursemap.hole_svg(course_id, n, w, h, title=f"the {n}{_th(n)}")
    if svg is None:
        abort(404)
    resp = app.response_class(svg, mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/api/party/golf/hole-map.svg")
def api_party_golf_hole_map():
    """The hole the group is on, from the routing, with every ball where it
    lies: the frame on the clubhouse wall for whoever is waiting on a tee
    time. Not cached; the page keys it by the balls."""
    room = _party_or_404()
    g = room.golf
    if g is None or g.hole() is None:
        abort(404, "no hole is being played")
    course_id = g.course["id"]
    if not coursemap.has_map(course_id):
        abort(404, "no map for this course")
    w = max(120, min(1200, int(request.args.get("w", 300) or 300)))
    h = max(160, min(1600, int(request.args.get("h", 400) or 400)))
    view = room.golf_view(None) or {}
    balls = [{"name": b["name"], "at": b["at"], "off": b.get("off", 0), "lie": b["lie"]}
             for b in (view.get("balls") or {}).values() if not b.get("holed") and not b.get("picked_up")]
    h_ = g.hole()
    svg = coursemap.hole_svg(course_id, h_["n"], w, h, balls=balls, title=f"the {h_['n']}{_th(h_['n'])}, par {h_['par']}")
    if svg is None:
        abort(404)
    resp = app.response_class(svg, mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/party/golf/map.svg")
def api_party_golf_map():
    """The hole the table is on, with every ball where it lies - and the
    asking player's ball ringed when the phone says who it is."""
    room = _party_or_404()
    g = room.golf
    if g is None or g.hole() is None:
        abort(404, "no hole is being played")
    try:
        who = int(request.args.get("player") or 0) or None
    except ValueError:
        who = None
    view = room.golf_view(who) or {}
    balls = [{"name": b["name"], "at": b["at"], "off": b.get("off", 0), "lie": b["lie"], "holed": b["holed"],
              "picked_up": b["picked_up"], "you": (who is not None and str(who) == str(pid))}
             for pid, b in (view.get("balls") or {}).items()]
    h = g.hole()
    # The mark: the phone's own golfer's, or on the table the one who is
    # away - when they set one. The sensible aim is not drawn; the pin is.
    whose = who if who is not None else view.get("away")
    ball = (view.get("balls") or {}).get(str(whose)) or (view.get("balls") or {}).get(whose)
    mark = (ball or {}).get("aim") if ball and (ball.get("aim") or {}).get("set") else None
    h = g.hole()
    if ball and ball.get("lie") in ("green", "fringe") and not ball.get("holed"):
        # On the green, the green: the strip is the whole of it, in feet.
        def feet(pt):
            if not pt or pt.get("at") is None:
                return None
            return {"feet_along": (float(pt["at"]) - h["yards"]) * 3, "feet_across": float(pt.get("off") or 0) * 3}
        on = [{"name": b["name"], "feet_along": (float(b["at"]) - h["yards"]) * 3, "feet_across": float(b.get("off") or 0) * 3,
               "feet": b.get("feet"), "holed": b["holed"], "you": (who is not None and str(who) == str(pid))}
              for pid, b in (view.get("balls") or {}).items() if b.get("lie") in ("green", "fringe")]
        last = (view.get("last") or [{}])[0] if view.get("last") else {}
        aimed = feet(ball.get("last_aim")) if (who is not None and ball.get("strokes") and last.get("putt")) else None
        # Framed on the golfer's ball and the cup, with the first part of
        # the putt's roll at the notch's pace - where it starts to bend.
        try:
            preview = g.putt_preview(int(whose), ball.get("club")) if whose is not None else None
        except (TypeError, ValueError):
            preview = None
        resp = app.response_class(golfmap.green_svg(h, on, feet(mark), aimed, view.get("slope"),
                                                    focus=golfmap.green_focus(h, ball), preview=preview),
                                  mimetype="image/svg+xml")
        resp.headers["Cache-Control"] = "no-store"
        return resp
    # And where the last stroke was aimed - the phone's own golfer's last,
    # or on the table the stroke just played - beside where it went.
    last = (view.get("last") or [{}])[0] if view.get("last") else {}
    aimed = None
    if who is not None:
        aimed = (ball or {}).get("last_aim") if ball and ball.get("strokes") else None
    elif last.get("aim"):
        aimed = last["aim"]
    if ball and ball.get("approaching"):
        # The green is the target: the last hundred yards, a yard a yard.
        resp = app.response_class(golfmap.approach_svg(h, g.wind_words(h, whose), view.get("wind_mph"), balls, mark, aimed,
                                                      (ball or {}).get("reading") if mark else None),
                                  mimetype="image/svg+xml")
        resp.headers["Cache-Control"] = "no-store"
        return resp
    resp = app.response_class(golfmap.hole_svg(h, g.wind_words(h, whose), view.get("wind_mph"), balls, view.get("course_name"), mark, aimed,
                                               (ball or {}).get("reading") if mark else None),
                              mimetype="image/svg+xml")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/party/golf-assets")
def api_party_golf_assets():
    """Everything a round will show or say, as URLs, for a screen to fetch
    while the clubhouse counts down or the first stroke is read - the
    pictures from every tee of the round, the clubhouse, the clips, the
    voice snippets the unit has - so nothing is fetched at the moment it
    is wanted. Only what is on this unit; a screen fetches these one at a
    time, and a Pi hands them out once, since they are cached a day."""
    room = _party_or_404()
    course_id = None
    holes = []
    if room.golf is not None:
        course_id = room.golf.course["id"]
        holes = list(room.golf.holes)
    elif room.clubhouse is not None:
        course_id = room.clubhouse["spec"].get("course")
        holes = list(room.clubhouse["spec"].get("holes") or [])
    if not course_id:
        return jsonify({"urls": []})
    static = Path(__file__).resolve().parent / "static" / "golf"
    urls = []
    if (static / "clubhouse" / f"{course_id}.jpg").is_file():
        urls.append(f"/static/golf/clubhouse/{course_id}.jpg")
    if coursemap.has_map(course_id):
        urls.append(f"/golf/course/{course_id}.svg?w=960&h=420")
        urls += [f"/golf/course/{course_id}/{n}.svg?w=300&h=400" for n in holes]
    for n in holes:
        for kind in party.PIC_KINDS:
            if (static / kind / course_id / f"{n}.jpg").is_file():
                urls.append(f"/static/golf/{kind}/{course_id}/{n}.jpg")
    for p in sorted((static / "clips").glob("*.gif")) if (static / "clips").is_dir() else []:
        urls.append(f"/static/golf/clips/{p.name}")
    for p in sorted((static / "voice").glob("*.mp3")) if (static / "voice").is_dir() else []:
        urls.append(f"/static/golf/voice/{p.name}")
    return jsonify({"urls": urls})


@app.route("/api/party/tee-off", methods=["POST"])
def api_party_tee_off():
    """Play now: the group departs the clubhouse without waiting."""
    room = _party_or_404()
    if room.clubhouse is None:
        return jsonify({"ok": False, "message": "no tee time is booked"}), 409
    ok = _golf_depart(room)
    return jsonify({"ok": bool(ok), **room.state()})


@app.route("/api/party/club", methods=["POST"])
def api_party_club():
    """The club a player will hit the next question with."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player_id = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "which player?")
    ok, said = room.choose_club(player_id, str(body.get("club") or "").lower())
    if not ok:
        return jsonify({"ok": False, "message": said}), 409
    return jsonify({"ok": True, "club": said, "golf": room.golf_view(player_id)})


@app.route("/api/party/pick", methods=["POST"])
def api_party_pick():
    """The picker names the subject of the next question."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        who = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    section = str(body.get("section") or "").strip()
    chosen, why = room.choose(who, section)
    if chosen is None:
        # Refused in words, because "it is not your pick" is the thing the
        # person who pressed the button needs to be told.
        return jsonify({"ok": False, "message": why}), 409
    log.info("party: %s picked %s", who, chosen)
    return jsonify({"ok": True, "section": chosen,
                    "shootout": room.shootout_view(who)})


def _later(seconds, what):
    """Run `what` after `seconds`, on a timer that dies with the process.

    A tee time is a countdown of up to ten minutes. On a timer that is not
    a daemon, the interpreter waits for it before it will exit - so an
    ELMER with a tee time booked took up to ten minutes to shut down, and
    a test that booked one hung for that long after it had printed its
    last line. The party the timer was for does not survive the process
    either way, so there is nothing for the wait to protect.
    """
    t = threading.Timer(seconds, what)
    t.daemon = True
    t.start()
    return t


@app.route("/api/party/bots", methods=["POST"])
def api_party_bots():
    """Switch practice opponents on or off for this table - and, for golf,
    set how many are in the group.

    `companions` is golf's count, 0 to 3, and it takes effect now: the
    table used to read it only when the Golf button was pressed, so a
    count changed after that did nothing, and a person who pressed Golf
    and then chose "the course to yourself" teed off in a foursome. The
    room already knew how to seat or send home practice players wherever
    golf is in its life; the page just never asked it to.
    """
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    companions = body.get("companions")
    try:
        companions = None if companions in (None, "") else max(0, min(3, int(companions)))
    except (TypeError, ValueError):
        companions = None
    if body.get("on", True):
        room.fill_bots(body.get("level"), companions)
        if companions is not None:
            log.info("party: golf group set to %d practice player(s)", companions)
    else:
        room.clear_bots()
    return jsonify(room.state())


@app.route("/api/party/auto", methods=["POST"])
def api_party_auto():
    """Start or stop a match that runs itself.

    Once started, questions follow one another: the round closes when everyone
    has answered or the clock runs out, the result stands for a moment, and the
    next question goes up. The game master starts it and can stop it; nothing
    in between needs a button.
    """
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    if not body.get("on", True):
        autoplay.stop()
        return jsonify({"auto": autoplay.director().as_dict()
                        if autoplay.director() else None, "running": False})
    _not_this_tables_part()
    room.disarm_start()          # a press beats a countdown
    difficulty = str(body.get("difficulty", "technician")).lower()
    seconds = float(body.get("seconds") or party.DEFAULT_ROUND_SECONDS)
    section = body.get("section")
    rounds = body.get("rounds")
    # A tournament is not a shootout. Left in shootout mode after one had
    # finished, the table would take the draw as "the shootout is over" and
    # the tournament button would start a director that stopped at once.
    room.end_shootout()
    if body.get("bots", True):
        room.fill_bots(body.get("level"))
    _quiet_op25("a tournament is starting")
    driver = autoplay.start(
        room, lambda: _ask_party(difficulty, section, seconds),
        rounds=int(rounds) if rounds else None,
        reveal=float(body.get("reveal") or autoplay.REVEAL_SECONDS))
    return jsonify({"running": True, "auto": driver.as_dict(),
                    "state": room.state()})


@app.route("/api/party/end", methods=["POST"])
def api_party_end():
    """Pack the table up: stop the match, dismiss the practice players, close
    the room. Leaving the screen is not the same as finishing, and somebody who
    is done should be able to say so rather than leaving a tournament running
    on a Pi nobody is looking at."""
    autoplay.stop()
    room = party.room()
    if room is not None:
        room.clear_bots()
    # Closed on purpose, and said so to whoever asks after it - see
    # party.closed_note.
    party.close_room(why="the host closed the table")
    log.info("party: table closed")
    return jsonify({"open": False})


@app.route("/api/net/end", methods=["POST"])
def api_net_end():
    """Close the net. Tables will find it gone and carry on by themselves."""
    # Whatever was conducting it stops with it - a conductor ticking a net
    # that is gone would keep asking questions into an empty room - and the
    # host's own table is let go with it, or it would sit reporting to a net
    # that has closed instead of playing for the people in front of it.
    hall.halt()
    hall.release_time()
    cohort.disconnect(conn())
    closing = netcontrol.net()
    netcontrol.close_net()
    # The tables in it are told the host closed it - on their next check-in,
    # as a 410 with this note - rather than finding a net that stopped
    # answering and taking it for the network.
    global _net_closed_note
    _net_closed_note = {"what": "net", "name": getattr(closing, "name", "") or "",
                        "why": "the host closed the net", "at": time.time()}
    log.info("net control: closed")
    return jsonify({"open": False})


@app.route("/api/party/next", methods=["POST"])
def api_party_next():
    """The table has read the result: on to the next stroke. A press from a
    seat or a phone at this table; the reveal after a person's stroke
    otherwise stands until they have read it."""
    _party_or_404()
    driver = autoplay.director()
    hurried = bool(driver and driver.hurry())
    return jsonify({"ok": True, "hurried": hurried})


def _cw_base_wpm():
    """Where the pitching starts: the operator's copy rating, a little
    under it, or ten."""
    try:
        rating = db.get_profile(conn())["settings"].get("cw_rating") or {}
        copy = float(rating.get("copy_wpm") or 0)
    except (TypeError, ValueError):
        copy = 0
    return max(5.0, copy - 2.0) if copy else 10.0


def _credit_cw(connection, name, **what):
    """A CW Baseball moment credited to the account a seat's name belongs
    to, by callsign or by account name, the way a round's answers are - so
    a hit, or the first thing keyed that was answered, goes home with the
    person. A name that is nobody's here earns nothing, and the connection
    is put back on whoever it was on."""
    by_call, by_name = _accounts_by_name(connection)
    call = party.callsign_of(name)
    user_id = by_call.get(call) if call else None
    if user_id is None:
        user_id = by_name.get(str(name or "").strip().lower())
    if user_id is None:
        return []
    was = connection.user_id
    try:
        connection.user_id = user_id
        fresh = game.check_ballgame_achievements(connection, **what)
        connection.commit()
        return fresh
    except Exception as exc:                                 # credit must never break a play
        log.warning("credit: %s: %s", type(exc).__name__, exc)
        return []
    finally:
        connection.user_id = was


@app.route("/api/party/ball/swing", methods=["POST"])
def api_party_ball_swing():
    """The batter's copy of the pitch."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    play = room.baseball_swing(player, str(body.get("typed") or ""))
    if play.get("error"):
        abort(409, play["error"])
    fresh = []
    if play.get("result") == "in play" and room.baseball is not None:
        fresh = _credit_cw(conn(), room.baseball.name(player), hit=True,
                           majors=room.baseball.league == "major")
    return jsonify({"ok": True, "play": play, "baseball": room.baseball_view(player), "fresh": fresh})


@app.route("/api/party/ball/field", methods=["POST"])
def api_party_ball_field():
    """The fielder's throw: what they keyed, and the speed the decoder read."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    play = room.baseball_field(player, str(body.get("keyed") or ""), body.get("wpm"))
    if play.get("error"):
        abort(409, play["error"])
    return jsonify({"ok": True, "play": play, "baseball": room.baseball_view(player)})


@app.route("/api/party/ball/<what>", methods=["POST"])
def api_party_ball_play(what):
    """The rest of the plays, each a press on a device. pick: the pitcher's
    choice of how hard a pitch (difficulty, text for their own). pitch: the
    pitcher's keying (keyed, wpm). take: the batter lets it go by. catch:
    the fielder's held copy of the pitch (typed). tag: the baseman's copy of
    the throw (typed). copy: anybody's copy of a pitch, handed up as
    readiness (n, typed) - never the play, and never refused for being late."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    args = {
        "pick": lambda: {"difficulty": str(body.get("difficulty") or "normal"), "text": body.get("text")},
        "pitch": lambda: {"keyed": str(body.get("keyed") or ""), "wpm": body.get("wpm")},
        "take": lambda: {},
        # again: the batter asks for the pitch once more, by button or keyed
        "again": lambda: {"keyed": bool(body.get("keyed")), "ask": str(body.get("ask") or "again")},
        "catch": lambda: {"typed": str(body.get("typed") or "")},
        # play: the fielder calls it (base: 1B, 2B, 3B, HOME or hold)
        "play": lambda: {"base": str(body.get("base") or "")},
        "tag": lambda: {"typed": str(body.get("typed") or "")},
        # copy_throw: anybody with a play copies the throw in the air
        "copy_throw": lambda: {"typed": str(body.get("typed") or "")},
        # duel: a round answered - a copy typed, or a text keyed
        "duel": lambda: {"answer": str(body.get("typed") or body.get("keyed") or ""), "wpm": body.get("wpm")},
        "copy": lambda: {"n": body.get("n"), "typed": str(body.get("typed") or "")},
    }.get(what)
    if args is None:
        abort(404)
    play = room.baseball_act(what, player, **args())
    if play.get("error"):
        abort(409, play["error"])
    fresh = []
    if what == "again" and play.get("keyed") and room.baseball is not None:
        fresh = _credit_cw(conn(), room.baseball.name(player), keyed_ask=True)
    return jsonify({"ok": True, "play": play, "baseball": room.baseball_view(player), "fresh": fresh})


@app.route("/api/party/aim", methods=["POST"])
def api_party_aim():
    """The golfer's mark: a tap on the strip, in yards along the hole and
    off the line. Their own ball only; the stroke plays at it."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    if player not in room.players:
        abort(404, "not at this table")
    g = room.golf
    if g is None or g.over():
        abort(409, "no round is on")
    if body.get("clear"):
        g.clear_aim(player)
        return jsonify({"ok": True, "aim": g.aim(player)})
    mark = g.set_aim(player, body.get("at"), body.get("off") or 0)
    if mark is None:
        abort(409, "no mark from there - it is a putt, or the ball is down")
    return jsonify({"ok": True, "aim": g.aim(player)})


@app.route("/api/party/golf/view", methods=["POST"])
def api_party_golf_view():
    """The phone's zoom switch: the green or the whole hole, for this
    stroke. Their own ball only."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    if player not in room.players:
        abort(404, "not at this table")
    g = room.golf
    if g is None or g.over():
        abort(409, "no round is on")
    return jsonify({"ok": True, "zoomed": g.set_view(player, str(body.get("view") or ""))})


@app.route("/api/party/shape", methods=["POST"])
def api_party_shape():
    """The shot a golfer sets up before the question: its shape and spin."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player_id = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "which player?")
    ok, said = room.choose_shape(player_id, body.get("shape"), body.get("spin"))
    if not ok:
        return jsonify({"ok": False, "message": said}), 409
    return jsonify({"ok": True, "shape": said})


@app.route("/api/party/hit", methods=["POST"])
def api_party_hit():
    """The golfer who is away has chosen a club and is ready: their
    question comes now. Anybody else's press does nothing - the address is
    the golfer's own time."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    if room.golf_away() != player:
        abort(409, "it is not your stroke")
    driver = autoplay.director()
    return jsonify({"ok": True, "hit": bool(driver and driver.hit())})


@app.route("/api/party/mulligan", methods=["POST"])
def api_party_mulligan():
    """A mulligan: the golfer's foul ball taken back, once a hole, and a
    fresh question from the same spot. The reveal ends with it, so the
    round moves on to their stroke again."""
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        player = int(body.get("player"))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    words = room.golf_mulligan(player)
    if not words:
        abort(409, "no mulligan to be had")
    driver = autoplay.director()
    if driver:
        driver.hurry()
    return jsonify({"ok": True, "words": words})


@app.route("/api/party/auto-state")
def api_party_auto_state():
    """Whether a tournament is running on this table."""
    driver = autoplay.director()
    room = party.room()
    return jsonify({"auto": driver.as_dict() if driver else None,
                    "mode": room.mode if room else None})


@app.route("/api/party/close", methods=["POST"])
def api_party_close():
    """Score the round and say who picks next."""
    room = _party_or_404()
    _not_this_tables_part()          # the hall closes the hall's rounds
    summary = room.close_round()
    if summary is None:
        abort(409, "no round is open")
    return jsonify({"summary": summary, "state": room.state()})


@app.route("/api/party/start-now", methods=["POST"])
def api_party_start_now():
    """Begin, at the request of the one person sitting here.

    The rule is checked here rather than trusted from the screen that offered
    it: a phone may start a game it is alone in, and may not start one in a
    room that has other people in it or that is taking its rounds from a net.
    """
    room = _party_or_404()
    if room.people_here() != 1 or not _party_may_begin(room):
        return jsonify({"started": False,
                        "reason": "this table is not yours to start"}), 409
    started = _party_begin(room, _party_class())
    return jsonify({"started": started, "state": room.state()})


@app.route("/api/party/leave", methods=["POST"])
def api_party_leave():
    room = _party_or_404()
    body = request.get_json(silent=True) or {}
    try:
        room.leave(int(body.get("player")))
    except (TypeError, ValueError):
        abort(400, "need a player id")
    # A countdown for an empty room is a Pi talking to itself.
    if room.people_here() == 0:
        room.disarm_start()
    return jsonify(room.state())


def _join_url(table):
    """The address a phone should be sent to, as seen from the hall.

    Not request.host_url: the table screen is very often the kiosk browser on
    the Pi itself, which would bake in "localhost" and hand every phone in the
    room an address that means their own handset.
    """
    return f"{_here()}/j/{table}"


@app.route("/party")
@app.route("/party/<table>")
def party_table(table="1"):
    """The screen that sits on the table: the join code, and round control."""
    running = party.room()
    if running is None:
        running = party.room(create=True, cohorts=1)
    url = _join_url(table)
    wanted = str(request.args.get("difficulty", "")).lower()
    if wanted not in party.DIFFICULTIES:
        # Nothing asked for: the class this station holds, which the FCC
        # record fills in where there is one. The gate has the last word -
        # a class not open here falls back to Technician, so the two rules
        # cannot disagree about what the picker shows.
        wanted = _class_difficulty()
    connection = conn()
    if _closed_why(connection, wanted):
        wanted = "technician"
    amateur, commercial = _tournament_choices(connection)
    # The first seat at this screen defaults to whoever is signed in to
    # ELMER, by callsign where they hold one: it is theirs, it is what a
    # game credits them under, and the new ones should see their own call
    # often. The box stays a box - anyone may sit there as anyone.
    me = db.get_profile(connection)
    seat_name = (me.get("callsign") or me.get("display_name") or "").strip()
    seat_class = (me["settings"].get("license_class") or "").strip()
    return render_template(
        "party_table.html", table=table, name=_table_name(table),
        difficulty=wanted, join_url=url, amateur=amateur, commercial=commercial,
        seat_name=seat_name, seat_class=seat_class if seat_class in ("Technician", "General", "Extra") else "",
        thanks=supporter.words(_thanks_names(connection)),
        qr_svg=qr.as_svg(url, module=7, quiet=3))


@app.route("/j/<table>")
def party_join(table):
    """Where the QR code lands: a phone, at one table."""
    if party.room() is None:
        abort(404, "no party is running on this unit")
    return render_template("party_player.html", table=table,
                           name=_table_name(table))


# --------------------------------------------------------------- net control
# One master unit running a competition across many cohort units. The traffic
# here is one conversation per unit, not one per player - see netcontrol.py.

_net_closed_note = None      # {"what": "net", "name", "why", "at"}: the net the host last closed


def _net_or_404():
    running = netcontrol.net()
    if running is None:
        # A net its host closed, recently: say so, so a table does not
        # read it as net control having gone quiet.
        note = _net_closed_note
        if note and time.time() - note["at"] <= party.CLOSED_NOTE_FOR:
            abort(make_response(jsonify({"ok": False, "ended": dict(note),
                                         "error": "the host closed this net"}), 410))
        abort(404, "no net is running on this unit")
    return running


# The run-up the host has chosen on this unit: how many seconds every screen
# counts before a question, after Playing is pressed or an intermission's
# clock runs out. Kept with the unit's other settings; the hall is told.
LEAD_IN_KEY = "lead_in"


def _lead_in_from(body, connection=None):
    """Take a run-up off a request if one is on it, remember it, and answer
    the run-up in force either way."""
    if body and body.get("lead_in") not in (None, ""):
        try:
            seconds = hall.set_default_lead_in(float(body["lead_in"]))
        except (TypeError, ValueError):
            abort(400, "lead_in must be seconds")
        connection = connection or conn()
        db.unit_set(connection, LEAD_IN_KEY, str(seconds))
        return seconds
    return hall.default_lead_in()


def _lead_in_restore(connection):
    """At net open: the unit's remembered run-up, if it has one."""
    try:
        kept = db.unit_get(connection, LEAD_IN_KEY, "")
        if kept:
            hall.set_default_lead_in(float(kept))
    except (TypeError, ValueError):
        pass


def _open_net(wanted, name=None, section=None, seconds=None):
    """Open a net here, whichever way somebody asked for one.

    There are two ways in - the button, and simply arriving at the host screen
    - and they used to build different nets.  Arriving at /net made one
    straight out of netcontrol with no conductor, no table for the people at
    this machine, and nothing said in the log, so a hall opened that way sat
    at nought tables until somebody pressed for every question by hand.  A
    second way of doing a thing is a second thing to keep working; there is
    one now.
    """
    connection = conn()
    # A hall wants the Pi to itself; OP25 is the loudest neighbour on it.
    _quiet_op25("net control is opening")
    hall.halt()                       # the old net's conductor goes with it
    hall.release_time()               # and its timekeeper
    netcontrol.close_net()
    # A unit cannot be its own net and somebody else's table at once - it
    # would be taking questions from one hall while serving another.  Opening
    # a net says which of the two this machine is.
    cohort.disconnect(connection)
    running = netcontrol.net(create=True, difficulty=wanted,
                             name=str(name or _net_name_for(wanted))[:60])
    running.host_supporter = supporter.named_holder(connection)
    log.info("net control opened: %s", running.name)
    # Every round the hall closes is written to this unit's hall log: each
    # person's answer with its question and its time, which is the difficulty
    # measure's raw material - twenty tables' worth in an evening, where one
    # person studying alone contributes one line at a time. Opened here
    # rather than borrowed from a request, because the conductor closes rounds
    # from its own thread.
    def _write_round(summary):
        rows = summary.get("given") or []
        if not rows:
            return
        connection = db.connect()
        try:
            db.log_hall_round(connection, summary.get("pool") or "",
                              summary.get("question_id") or "",
                              summary.get("section") or "", rows,
                              running.log_key)
            connection.commit()
        finally:
            connection.close()
    if not running.on_round_closed:
        running.on_round_closed.append(_write_round)

    # The people sitting at the host are in the hall like anybody else.  It
    # goes through the same bridge every other table uses rather than a short
    # cut, because a host that runs its own players down a private path is a
    # host whose own table is the one case never exercised - and it is the
    # table the instructor is sitting at.
    cohort.set_auto_join(connection, True)
    party.room(create=True, cohorts=1)
    link = cohort.connect(f"http://127.0.0.1:{app.config.get('PORT', 5000)}",
                          None, None, conn=connection)
    log.info("cohort: the host takes a table in its own net as %s", link.unit_id)

    # And it conducts.  A net that needs a second press before it will do
    # anything is a net that sits at nought tables all evening, which is what
    # was on the board.  Rounds still wait for somebody to be seated - see
    # hall.py - so opening one early costs nothing.
    _lead_in_restore(conn())
    hall.start(running, lambda: _ask_net(running, wanted, section, seconds))
    # And the program keeps time: a timed step moves on when its clock is
    # up, a game step when its rounds are played. Nothing happens until the
    # host has put a program in and started it.
    hall.keep_time(running, lambda index: _program_advance(running, index))
    return running


def _program_advance(running, index):
    """The timekeeper's Next: from step `index`, if the program is still
    on it, on to the next and make it happen. Called from the timekeeper's
    thread, so no request is in hand; the step's own actions open what they
    need."""
    step = running.show.advance_from(index)
    if step is None:
        if running.show.step >= len(running.show.program):
            # Past the end: the same landing the host's Next gives.
            running.show.set_mode(show.INTERMISSION)
        return
    _act_on_step(running, step)


@app.route("/api/net/open", methods=["POST"])
def api_net_open():
    body = request.get_json(silent=True) or {}
    wanted = str(body.get("difficulty", "technician")).lower()
    if wanted not in party.DIFFICULTIES:
        wanted = "technician"
    running = _open_net(wanted, body.get("name"), body.get("section"),
                        body.get("seconds"))
    return jsonify(running.board())


# ------------------------------------------------------------- ready
# The splash (static/splash.html) used to hand over the moment the server
# could serve a static file, which it can almost as soon as the socket is
# bound - and then the dashboard was built, and fetched its panels, in front
# of the operator: a cold start outlasting the splash that was meant to cover
# it. So the splash asks here instead, and this answers only once the
# program has done the first start's work - the dashboard built, the
# propagation and update panels fetched - so what it hands over to is ready.
# The first ask starts that work if nobody has; a kiosk's own warm-up
# (kiosk.fetch_home) running beside it costs nothing extra.
READY_PATHS = ("/", "/api/propagation", "/api/update")
_ready = threading.Event()
_warming = threading.Lock()
_warm_started = [False]


def _warm_up():
    began = time.monotonic()
    try:
        with app.test_client() as client:
            for path in READY_PATHS:
                try:
                    client.get(path, headers={"User-Agent": "ELMER/warm-up"})
                except Exception:                 # one panel failing must not hold the splash
                    log.exception("ready: warming %s failed", path)
    finally:
        _ready.set()
        log.info("ready: warmed the first page and its panels in %.1fs", time.monotonic() - began)


@app.route("/ready.png")
def ready_png():
    """The icon once ELMER is ready to be looked at, 503 until then - an
    image, because the splash is a file:// page and can only ask by loading
    one."""
    # A kiosk still settling its window counts as not ready: the splash is
    # what should be on screen while it goes full screen, not the program in
    # the small window the browser opened with (kiosk.settled).
    from . import kiosk as _kiosk
    if not _ready.is_set() or not _kiosk.settled():
        with _warming:
            if not _warm_started[0]:
                _warm_started[0] = True
                threading.Thread(target=_warm_up, name="ready-warm", daemon=True).start()
        response = app.response_class("warming", status=503, mimetype="text/plain")
        response.headers["Cache-Control"] = "no-store"
        return response
    response = send_from_directory(app.static_folder, "icon.png", mimetype="image/png")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/ping")
def api_ping():
    """The cheapest possible answer, for measuring the wire and nothing else.

    Every other timing in ELMER is the *processing* time on a unit - what the
    server did after the request arrived. That never sees the part of the
    evening that actually breaks: the wifi between a phone and its Pi, and
    between a Pi and net control. A caller that records the clock before and
    after a call to this learns the round trip, which is the latency nobody
    was measuring. No lock, no database, no work - so what it times is the
    network, not ELMER. `t0` is echoed back untouched so the caller can pair
    the reply with its own stopwatch.
    """
    return jsonify({"pong": True, "t0": request.args.get("t0", ""),
                    "at": round(time.time() * 1000)})


@app.route("/api/net/checkin", methods=["POST"])
def api_net_checkin():
    """A cohort unit reports for duty, and learns what to put on its screens."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    unit_id = str(body.get("unit", "")).strip()[:40]
    if not unit_id:
        abort(400, "need a unit id")
    started = time.perf_counter()
    unit, why = running.check_in(unit_id, body.get("name"),
                                 body.get("players", 0),
                                 ready=body.get("ready"),
                                 instance=body.get("instance"),
                                 address=request.remote_addr,
                                 rtt=body.get("rtt"), room=body.get("room"),
                                 host=body.get("host"))
    running.note_service((time.perf_counter() - started) * 1000.0)
    if unit is None:
        return jsonify({"checked_in": False, "reason": why,
                        "health": running.health()}), 409
    # The key travels to the unit: it scores its own cohort locally, which is
    # what keeps eight players' worth of traffic off this machine.
    # What the table is showing travels up with the check-in, so the host
    # can see the room without walking it - see Net.Unit.showing.
    unit.showing = str(body.get("showing") or "")[:40]
    unit.names = [str(n)[:60] for n in (body.get("names") or [])
                  if isinstance(n, str)][:16]
    # The supporter whose unit it is, if they chose to be named.
    unit.supporter = str(body.get("supporter") or "").strip()[:supporter.MAX_HOLDER]
    return jsonify({"checked_in": True, "unit": unit.as_dict(),
                    # The name is what the net is called tonight; the token
                    # is which net it is - see Net.token and Bridge.net_token.
                    "net": {"name": running.name, "token": running.token,
                            "difficulty": running.difficulty,
                            "mode": running.mode},
                    # The host's hand on this table's screens: announcements
                    # for it, the card between rounds, the hall's mode.
                    "show": running.show_for(unit.id),
                    "round": running.current(include_key=True),
                    # The hall's shootout as this table sees it - whether the
                    # pick is this table's, what is left to pick, the clock.
                    "shootout": (running.shootout_view(unit.id)
                                 if running.shootout is not None else None),
                    # And the hall's other table games, as this table stands
                    # in them: its chair, its ball.
                    "cutthroat": (running.cutthroat_view(unit.id)
                                  if running.cutthroat is not None else None),
                    "golf": (running.golf_view(unit.id)
                             if running.golf is not None else None)})


def _ask_net(running, level="technician", section=None, seconds=None):
    """Put one question to the whole hall.  Shared by the button and the hall.

    Lifted out of the route it used to live in so that something other than a
    person pressing a key can call it - see :mod:`elmer.hall`.  It raises the
    way a route does, because that is what the route still wants; the
    conductor calls it from a thread where an exception is caught, logged and
    turned into a fault the board can show.
    """
    # `level`, not `difficulty`: the parameter used to be called that and
    # shadowed the difficulty module, so the first tournament round of a net
    # on a fresh plan died with "'str' object has no attribute 'measure'".
    wanted = str(level or "technician").lower()
    pool_id = party.DIFFICULTIES.get(wanted)
    if not pool_id:
        abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
    pool = _pool_or_404(pool_id)

    if not section and running.mode == netcontrol.SHOOTOUT:
        # In a shootout the subject is the picking table's. A practice table
        # holding the pick chooses now; a real table's choice is waited for.
        if running.shootout_over():
            return None
        running.choose_for_simulated()
        section = running.take_pick()
        if not section:
            return None
    if not section and running.mode == netcontrol.GOLF and running.golf is not None:
        # The hall's golf draws the way a table's does: one area a hole,
        # every question once, the misses again, then by hardness - see
        # golf.Golf.draw. Nobody is away in a scramble, so the lie has no say.
        if running.golf_over():
            return None
        by_section = {}
        for q in pool.by_id.values():
            by_section.setdefault(q["section"], []).append(q["id"])
        drawn, _ = running.golf.draw(by_section, list(pool.by_id), None)
        running.golf.note_asked(drawn)
        question = pool.by_id[drawn]
    elif section:
        # A section asked for by name is somebody drilling one subject on
        # purpose - an instructor working a room through antennas - and it is
        # not a tournament, so it does not spend the tournament's draw.
        ids = [q["id"] for q in pool.by_id.values()
               if q["section"] == section]
        if not ids:
            abort(400, "no questions in that section")
        question = pool.by_id[random.choice(ids)]
    else:
        if running.mode == netcontrol.CUTTHROAT and running.cutthroat_over():
            return None
        # The tournament is drawn once, in the proportions of the examination
        # for this license class, and walked one question at a time. It used
        # to be random.choice over the whole pool every round: every section
        # equally likely whatever its weight on the paper, the same question
        # possible twice in an evening, and no end to it.
        state = running.plan_state()
        if state is None or state.get("difficulty") != wanted:
            # Easiest first, where this unit has measured enough to say so;
            # blueprint order, said plainly, where it has not. The conductor
            # calls this from its own thread, so the database is opened here
            # rather than taken from the request that is not there.
            with closing(db.connect()) as own:
                measured = difficulty.measure(difficulty.load(own, pool_id))
            running.set_plan(tournament.plan(
                pool_id, wanted, difficulty_of=difficulty.ranker(measured)))
            log.info("net: tournament drawn, %d%% of the pool measured, %s",
                     round(100 * difficulty.coverage(measured, pool.by_id)),
                     "easiest first" if running.plan_state().get("ramped")
                     else "blueprint order")
        question = running.next_question()
        if question is None:
            # Played out. The caller decides what that means: a route says so
            # to whoever pressed the button, the conductor stops the hall.
            log.info("net: tournament played out after %d rounds",
                     running.round_number)
            return None
    shown = presentation(question)
    # A net that moves from Technician to General is a General net now, and
    # the hall's screens say so - unless somebody named it by hand, in which
    # case the name they chose is theirs and stays.
    if running.name == _net_name_for(running.difficulty):
        running.name = _net_name_for(wanted)
    running.start_round(
        pool_id, question["id"], shown["answer"],
        {"text": question["text"], "choices": shown["choices"],
         "section": question["section"],
         "section_title": pool.section_title(question["section"]),
         "figure": pool.figure_url(question), "highlight": pool.figure_highlight(question),
         "difficulty": wanted},
        seconds=float(seconds or party.DEFAULT_ROUND_SECONDS))
    log.info("net round %d: %s %s across %d units",
             running.round_number, pool_id, question["id"],
             len(running.present_units()))
    return running


@app.route("/api/net/round", methods=["POST"])
def api_net_round():
    """Put one question to the whole hall."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    asked = _ask_net(running, body.get("difficulty", "technician"),
                     body.get("section"), body.get("seconds"))
    if asked is None:
        # A finished tournament is an answer, not a fault, and it is said in
        # a sentence so the screen shows the reason rather than a number.
        return jsonify({"ok": False,
                        "message": "this tournament is played out - "
                                   "start another to keep going",
                        "board": running.board()}), 409
    return jsonify(running.board())


@app.route("/api/net/simulate", methods=["POST"])
def api_net_simulate():
    """Fill the hall with tables that are not there, or send them home.

    For an instructor setting an evening up, a demonstration on a bench, or a
    club screen with two Pis in front of it.  They play, they are flagged
    simulated the whole way to the board, and a real unit checking in takes
    one of their places - see netcontrol.add_simulated.
    """
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    try:
        count = int(body.get("count", 4))
    except (TypeError, ValueError):
        abort(400, "count must be a number")
    if count > 0:
        made = running.add_simulated(min(count, len(netcontrol.SIMULATED_NAMES)))
        added = [u.name for u in made]
    else:
        added = []
        for _ in range(-count):
            gone = running.retire_simulated()
            if gone is None:
                break
            added.append(gone.name)
    return jsonify({"added" if count > 0 else "retired": added,
                    "simulated": len(running.simulated_units()),
                    "board": running.board()})


@app.route("/api/net/conduct", methods=["POST"])
def api_net_conduct():
    """Let the hall run itself: start when a table reports it has people.

    The trigger is a report rather than a clock.  A table says how many are
    sitting at it every time it checks in, so the host knows when there is a
    game to start without guessing at it, and a table that fills up late
    joins the next round rather than being waited for.
    """
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    if str(body.get("run", True)).lower() in ("false", "0"):
        return jsonify({"conducting": False, "stopped": hall.halt()})
    wanted = str(body.get("difficulty") or running.difficulty).lower()
    if wanted not in party.DIFFICULTIES:
        abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
    section = body.get("section")
    seconds = body.get("seconds")
    rounds = body.get("rounds")
    lead_in = _lead_in_from(body)
    conductor = hall.start(
        running,
        lambda: _ask_net(running, wanted, section, seconds),
        ready_tables=max(1, int(body.get("tables", hall.READY_TABLES))),
        lead_in=lead_in,
        # Left unsaid, a hall runs the tournament's own length - three blocks
        # of twelve, or four for Extra - rather than until somebody stops it.
        rounds=int(rounds) if rounds else tournament.length_for(wanted))
    return jsonify({"conducting": True, "hall": conductor.as_dict(),
                    "board": running.board()})


@app.route("/api/net/mode", methods=["POST"])
def api_net_mode():
    """Which game the hall is playing: a tournament, or a shootout.

    A shootout across a hall is a shootout between tables: the picking table
    chooses the subject on its own screen, everybody's phones answer, and a
    table takes a letter when nobody at it got what the picker's table made.
    Starting one starts the hall conducting, waiting on the first pick.
    """
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    wanted = str(body.get("mode") or netcontrol.TOURNAMENT).lower()
    if wanted not in netcontrol.MODES:
        abort(400, f"mode must be one of {', '.join(netcontrol.MODES)}")
    if running.round is not None:
        abort(409, "a question is still open")
    if wanted == netcontrol.SHOOTOUT:
        _begin_hall_shootout(running, body.get("difficulty"),
                             body.get("pick_seconds"), body.get("seconds"),
                             body.get("tables"))
    elif wanted in (netcontrol.CUTTHROAT, netcontrol.GOLF):
        _begin_hall_game(running, wanted, body.get("difficulty"), body.get("seconds"),
                         body.get("tables"), body.get("holes"))
    else:
        hall.halt()
        running.end_shootout()
        running.end_cutthroat()
        running.end_golf()
        log.info("net: back to a tournament")
    return jsonify(running.board())


def _begin_hall_game(running, wanted, difficulty=None, seconds=None, tables=None, holes=None):
    """A CutThroat or a round of golf across the hall, tables for players.
    Shared by the button and the program."""
    difficulty = str(difficulty or running.difficulty).lower()
    if difficulty not in party.DIFFICULTIES:
        abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
    hall.halt()
    running.end_shootout()
    running.end_cutthroat()
    running.end_golf()
    if wanted == netcontrol.CUTTHROAT:
        started, why = running.begin_cutthroat()
    else:
        course = golf.course_for_pool(difficulty) or next(iter(golf.courses().values()))
        weather.prefetch(course)
        which = str(holes or "front").lower()
        played = {"front": list(range(1, 10)), "back": list(range(10, 19)),
                  "all": list(range(1, 19))}.get(which, list(range(1, 10)))
        started, why = running.begin_golf(course, played)
        if started is not None:
            try:
                measured = difficulty_module_measure(party.DIFFICULTIES[difficulty])
                started.hardness = measured
            except Exception as exc:                          # pragma: no cover
                log.debug("net golf: no hardness to draw by: %s", exc)
    if started is None:
        abort(409, why)
    hall.start(running, lambda: _ask_net(running, difficulty, None, seconds),
               ready_tables=max(1, int(tables or hall.READY_TABLES)),
               rounds=None)
    log.info("net: %s started (%s, %d tables)", wanted, difficulty, len(running.units))


def difficulty_module_measure(pool_id):
    """How hard the pool's questions have measured on this unit, for a
    draw to go by - opened on a connection of its own, since the hall's
    conductor and the mode button both come here."""
    with closing(db.connect()) as own:
        measured = difficulty.measure(difficulty.load(own, pool_id))
    return {q: m["hardness"] for q, m in measured.items() if m.get("measured")}


def _begin_hall_shootout(running, difficulty=None, pick_seconds=None,
                         seconds=None, tables=None):
    """Start a shootout across the hall. Shared by the button and the program."""
    difficulty = str(difficulty or running.difficulty).lower()
    pool_id = party.DIFFICULTIES.get(difficulty)
    if not pool_id:
        abort(400, f"difficulty must be one of {sorted(party.DIFFICULTIES)}")
    pool = _pool_or_404(pool_id)
    titles = {code: _subject_name(pool.section_title(code))
              for code in pool.section_order}
    groups = {}
    for code in pool.section_order:
        sub = pool.subelement_of(code)
        meta = pool.subelement_meta.get(sub) or {}
        groups[code] = (sub, _headline(meta.get("title") or sub))
    hall.halt()
    started, why = running.begin_shootout(list(pool.section_order), titles,
                                          groups, pick_seconds)
    if started is None:
        abort(409, why)
    hall.start(running, lambda: _ask_net(running, difficulty, None, seconds),
               ready_tables=max(1, int(tables or hall.READY_TABLES)),
               rounds=None)
    log.info("net: shootout started (%s, %d tables)", difficulty,
             len(running.units))


# ------------------------------------------------------------- the show
# The host's hand on every screen: announcements, the deck between rounds,
# the hall's mode and focus, the program. See elmer.show.

@app.route("/api/net/show")
def api_net_show():
    """Everything the host page needs to run the show."""
    running = _net_or_404()
    view = running.show.host_view()
    view["units"] = [{"id": u["id"], "name": u["name"], "players": u["players"],
                      "present": u["present"], "showing": u["showing"],
                      "simulated": u["simulated"]}
                     for u in running.board()["units"]]
    # The seats the host can address by name: every player the tables have
    # reported, by table. Names only - that is all a board ever carried.
    seats = {}
    for u in running.units.values():
        for name in u.names:
            seats.setdefault(u.id, []).append(name)
    for row in running.people.values():
        if not row.get("bot") and row["name"] not in seats.get(row["unit"], []):
            seats.setdefault(row["unit"], []).append(row["name"])
    view["seats"] = seats
    view["lead_in"] = running.lead_in_view()
    # Where tonight's room is missing, for the study focus: the hall log's
    # answers since this net opened, by section, ranked by the share missed.
    pool_id = party.DIFFICULTIES.get(running.difficulty)
    weak = difficulty.weak_sections(conn(), pool_id, running.since) if pool_id else []
    if weak:
        pool = _pool_or_404(pool_id)
        for w in weak:
            w["title"] = pool.section_title(w["section"]) or ""
    view["weak"] = weak
    view["difficulty"] = running.difficulty
    view["since"] = running.since
    view["conducting"] = _conducting()
    view["round_open"] = running.round is not None
    view["lead_in_setting"] = hall.default_lead_in()
    return jsonify(view)


@app.route("/api/net/announce", methods=["POST"])
def api_net_announce():
    """Say something to everyone, one table, or one seat."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    try:
        item = running.show.announce(
            body.get("text"), body.get("weight") or show.NOTICE,
            unit=body.get("unit") or None, seat=body.get("seat") or None,
            seconds=body.get("seconds"), repeat=body.get("repeat"))
    except ValueError as exc:
        abort(400, str(exc))
    return jsonify({"announced": item, "pending": running.show.pending()})


@app.route("/api/net/announce/clear", methods=["POST"])
def api_net_announce_clear():
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    if body.get("all"):
        running.show.clear_all()
    elif body.get("id") is not None:
        running.show.clear(body["id"])
    return jsonify({"pending": running.show.pending(),
                    "attention": running.show.attention})


@app.route("/api/net/attention", methods=["POST"])
def api_net_attention():
    """Blank every table to a message while the host talks; release it after."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    held = running.show.hold_attention(None if body.get("release")
                                       else (body.get("text") or "One moment - "
                                             "eyes up front."))
    return jsonify({"attention": held})


@app.route("/api/net/ping", methods=["POST"])
def api_net_ping():
    """Key a short message to one table, or to the whole room.

    The words go on the screens the way any notice does and the code is in
    the air at the same moment, so a hall that cannot read it yet is told
    anyway and a hall that can has just been spoken to in the language it is
    learning. netcontrol.PINGS is the vocabulary.
    """
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    unit_id = str(body.get("unit") or "") or None
    unit = running.units.get(unit_id) if unit_id else None
    code, words = netcontrol.ping(body.get("say"),
                                  unit.name if unit else running.name,
                                  running.name)
    if not code:
        abort(400, "nothing to key - try " + ", ".join(sorted(netcontrol.PINGS)))
    item = running.show.announce(words, show.NOTICE, unit=unit_id,
                                 seat=str(body.get("seat") or "") or None, cw=code)
    return jsonify({"pinged": item, "pending": running.show.pending()})


@app.route("/api/net/deck", methods=["POST"])
def api_net_deck():
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    out = running.show.set_deck(body.get("deck") or {}, body.get("dwell"),
                                body.get("house"))
    running.show.save()
    return jsonify(out)


@app.route("/api/net/show/mode", methods=["POST"])
def api_net_show_mode():
    """Playing, studying, or between things - the hall's mode, on every screen.

    The mode is not a label on the deck; it is what the hall does. Pressing
    Intermission while the conductor is asking questions used to change a
    word on the host page and nothing else - the game rolled on over the
    host's input - so now Intermission and Studying stop the conductor and
    score whatever question is open, and Playing starts it again if it is
    not running. The host's press means the thing it says.
    """
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    wanted = str(body.get("mode") or show.PLAY).lower()
    try:
        mode = running.show.set_mode(wanted)
    except ValueError as exc:
        abort(400, str(exc))
    if mode == show.PLAY:
        # "Playing in 30 s": the run-up, if the host set one on the press,
        # is remembered and is what every screen counts.
        lead_in = _lead_in_from(body)
        live = hall.conductor()
        if live is None or not live.as_dict()["running"]:
            difficulty = str(body.get("difficulty") or running.difficulty).lower()
            if difficulty not in party.DIFFICULTIES:
                difficulty = running.difficulty
            seconds = body.get("seconds") or None
            hall.start(running, lambda: _ask_net(running, difficulty, None, seconds),
                       lead_in=lead_in)
            log.info("net: playing - the hall conducts again, %.0f s run-up", lead_in)
    else:
        stopped = hall.halt()
        if running.round is not None:
            running.close_round()
        if stopped:
            log.info("net: %s - the conductor stands down", mode)
    return jsonify({"mode": mode, "focus": running.show.focus_view(),
                    "conducting": _conducting()})


def _conducting():
    """Whether the hall is running itself, and what it is doing, for the host."""
    live = hall.conductor()
    return live.as_dict() if live is not None else None


@app.route("/api/net/focus", methods=["POST"])
def api_net_focus():
    """What the room is studying: "everyone - T5 for ten minutes"."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    if body.get("clear"):
        running.show.set_focus(None)
        return jsonify({"focus": None, "mode": running.show.mode})
    section = str(body.get("section") or "").strip().upper() or None
    title = body.get("title")
    if section and not title:
        pool_id = party.DIFFICULTIES.get(
            str(body.get("difficulty") or running.difficulty).lower())
        pool = _pool_or_404(pool_id) if pool_id else None
        if pool is not None:
            title = pool.section_title(section) or pool.subelement_meta.get(
                section, {}).get("title") or ""
    focus = running.show.set_focus(section, title, body.get("text"),
                                   body.get("minutes"))
    # A focus is study, and study is not the game running on: the conductor
    # stands down and an open question is scored, exactly as the mode button.
    hall.halt()
    if running.round is not None:
        running.close_round()
    return jsonify({"focus": focus, "mode": running.show.mode,
                    "conducting": _conducting()})


@app.route("/api/net/notice", methods=["POST"])
def api_net_notice():
    """A club notice for the deck: membership, coming events, a QR to the
    club's own site. Kept on this unit between nets."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    if body.get("remove") is not None:
        return jsonify({"removed": running.show.remove_notice(body["remove"]),
                        "notices": running.show.notices})
    try:
        item = running.show.add_notice(body.get("title"), body.get("text"),
                                       body.get("url"))
    except ValueError as exc:
        abort(400, str(exc))
    return jsonify({"added": item, "notices": running.show.notices})


@app.route("/api/net/sponsor", methods=["POST"])
def api_net_sponsor():
    """A sponsor's card: a name, a line, and optionally their image.

    Multipart when there is a file, JSON when there is not. The image is
    kept under this unit's state and served to the hall from here; nothing
    about it leaves the room.
    """
    running = _net_or_404()
    if request.is_json:
        body = request.get_json(silent=True) or {}
        if body.get("remove") is not None:
            return jsonify({"removed": running.show.remove_sponsor(body["remove"]),
                            "sponsors": running.show.sponsors})
        if body.get("presence") is not None and body.get("id") is not None:
            # How often the card comes round, changed after the fact - a
            # sponsor who bought a quarter of the rotation, or all of it.
            return jsonify({"changed": running.show.set_presence(body["id"], body["presence"]),
                            "sponsors": running.show.sponsors})
        form, up = body, None
    else:
        form, up = request.form, request.files.get("file")
    filename = None
    if up is not None and up.filename:
        filename = show.asset_name(up.filename)
        if not filename:
            abort(400, "a sponsor's card is a PNG, JPG, GIF or WebP image")
        show.ASSETS.mkdir(parents=True, exist_ok=True)
        target = show.ASSETS / filename
        up.save(target)
        if target.stat().st_size > show.MAX_ASSET_MB * 1024 * 1024:
            target.unlink()
            abort(400, f"larger than {show.MAX_ASSET_MB} MB")
    try:
        item = running.show.add_sponsor(form.get("name"), form.get("blurb"),
                                        form.get("url"), filename,
                                        form.get("presence") or form.get("weight") or 1)
    except ValueError as exc:
        if filename:
            (show.ASSETS / filename).unlink(missing_ok=True)
        abort(400, str(exc))
    log.info("show: sponsor added: %s%s", item["name"],
             f" ({filename})" if filename else "")
    return jsonify({"added": item, "sponsors": running.show.sponsors})


@app.route("/api/net/asset/<path:name>")
def api_net_asset(name):
    """A sponsor's image, for every screen in the hall."""
    safe = show.asset_name(name)
    if not safe or not (show.ASSETS / safe).is_file():
        abort(404)
    return send_from_directory(str(show.ASSETS), safe, max_age=300)


@app.route("/api/net/program", methods=["POST"])
def api_net_program():
    """The evening as a list of steps. Setting it does not start it."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    steps = running.show.set_program(body.get("steps") or [])
    running.show.save()
    return jsonify({"steps": steps, "program": running.show.program_view()})


@app.route("/api/net/program/event", methods=["POST"])
def api_net_program_event():
    """Schedule an event: the program filled in one of the shapes an event
    takes - the kitchen table, a class, a club night, a hamfest booth. The
    host edits from there."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    difficulty = str(body.get("difficulty") or running.difficulty).lower()
    if difficulty not in party.DIFFICULTIES:
        difficulty = running.difficulty
    try:
        steps = show.event_steps(str(body.get("event") or "table"), difficulty)
    except ValueError as exc:
        abort(400, str(exc))
    running.show.set_program(steps)
    running.show.save()
    log.info("show: event scheduled - %s, %d steps", body.get("event"), len(steps))
    return jsonify({"steps": running.show.program,
                    "program": running.show.program_view()})


@app.route("/api/net/program/next", methods=["POST"])
def api_net_program_next():
    """One press: the next step happens - the hall's mode, the game, the
    announcement - and every screen follows."""
    running = _net_or_404()
    step = running.show.advance()
    if step is None:
        running.show.set_mode(show.INTERMISSION)
        return jsonify({"step": None, "program": running.show.program_view(),
                        "mode": running.show.mode})
    _act_on_step(running, step)
    return jsonify({"step": step, "program": running.show.program_view(),
                    "mode": running.show.mode})


def _act_on_step(running, step):
    """Make a program step happen. Each kind is one of the host's buttons."""
    kind = step["kind"]
    if kind not in ("rounds", "shootout", "announce"):
        # Leaving the game: the conductor stops and a question still open is
        # scored now, so the screens are the host's rather than half a round's.
        hall.halt()
        if running.round is not None:
            running.close_round()
    if kind == "intermission":
        running.show.set_mode(show.INTERMISSION)
        if step.get("text"):
            running.show.announce(step["text"])
    elif kind == "rounds":
        running.show.set_mode(show.PLAY)
        running.end_shootout()
        wanted = str(step.get("difficulty") or running.difficulty).lower()
        if wanted not in party.DIFFICULTIES:
            wanted = running.difficulty
        seconds = step.get("seconds") or None
        section = step.get("section") or None
        rounds = int(step["rounds"]) if step.get("rounds") else tournament.length_for(wanted)
        hall.start(running, lambda: _ask_net(running, wanted, section, seconds),
                   rounds=rounds)
    elif kind == "shootout":
        running.show.set_mode(show.PLAY)
        _begin_hall_shootout(running, step.get("difficulty"), None,
                             step.get("seconds") or None)
    elif kind == "study":
        running.show.set_focus(step.get("section"), None, step.get("text"),
                               step.get("minutes"))
    elif kind == "announce":
        running.show.announce(step.get("text") or step["label"],
                              show.URGENT if step.get("mode") == "urgent" else show.NOTICE)
    elif kind in ("certificates", "thanks"):
        running.show.set_mode(show.INTERMISSION)
        running.show.announce(step.get("text") or (
            "Certificates are being printed - winners, see the host."
            if kind == "certificates" else
            "Thank you for playing - and thank you to our sponsors."))


@app.route("/api/net/pick", methods=["POST"])
def api_net_pick():
    """The picking table names the subject of the next question."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    unit_id = str(body.get("unit") or "").strip()
    section = str(body.get("section") or "").strip()
    chosen, why = running.choose(unit_id, section)
    if chosen is None:
        return jsonify({"ok": False, "message": why}), 409
    log.info("net: %s picked %s", unit_id, chosen)
    return jsonify({"ok": True, "section": chosen,
                    "shootout": running.shootout_view(unit_id)})


@app.route("/api/net/report", methods=["POST"])
def api_net_report():
    """A unit hands in its cohort's results for the round."""
    running = _net_or_404()
    body = request.get_json(silent=True) or {}
    got, why = running.report(str(body.get("unit", "")),
                              int(body.get("round", 0) or 0),
                              body.get("players") or [],
                              instance=body.get("instance"),
                              address=request.remote_addr)
    if got is None:
        return jsonify({"accepted": False, "reason": why}), 409
    return jsonify({"accepted": True, "counted": got["accepted"],
                    "everyone_in": running.everyone_reported()})


@app.route("/api/net/close", methods=["POST"])
def api_net_close():
    running = _net_or_404()
    summary = running.close_round()
    if summary is None:
        abort(409, "no round is open")
    running.prune()
    return jsonify({"summary": summary, "board": running.board()})


def _nets_heard():
    """The nets on the network this table could report to, fullest first:
    what has been heard, and what the last sweep found."""
    live = discovery.neighbourhood()
    try:
        heard = live.nets() if live is not None else []
    except Exception:                     # a roster is never worth a 500
        heard = []
    return discovery.merge_nets(heard, discovery.found_nets())


def _party_net_view():
    """This table's part in a hall, for the table screen to draw itself by.

    The screen is one of three things - a table on its own, a table that can
    hear a net it is not in, or a node of a net - and the buttons it offers
    follow from which. That is decided here, once, rather than by the page
    piecing it together from three polls.
    """
    link = cohort.bridge()
    hosting = netcontrol.net() is not None
    heard = [] if hosting else _nets_heard()
    return {"connected": link is not None,
            "bridge": link.as_dict() if link else None,
            "ready": bool(link and link.ready),
            "hosting": hosting,
            "heard": heard,
            "auto_join": cohort.auto_join_wanted(conn())}


@app.route("/api/nets/scan", methods=["POST"])
def api_nets_scan():
    """Look for games to join, rather than waiting to overhear one.

    The offer to join a net appears when a net is heard, and hearing can
    fail quietly - an access point that will not carry broadcast, a unit
    announcing down its other interface - or the person was simply not
    looking when it came up. In kiosk mode there is no terminal to go and
    look from, so this is the button: every address on this unit's own
    subnets is asked, on ELMER's port, and what answers is remembered for a
    minute so the offer, the dashboard's panel and auto-join all see it.
    """
    if netcontrol.net() is not None:
        # A host has its own game; the sweep still runs, so the host can
        # see what else is out there, but there is nothing here to join.
        pass
    connection = conn()
    remembered = (db.unit_get(connection, cohort.URL_SETTING) or "").strip()
    result = discovery.sweep(port=int(app.config.get("PORT", 5000)),
                             extra_urls=[remembered] if remembered else ())
    return jsonify(dict(result, nets=_nets_heard(),
                        hosting=netcontrol.net() is not None,
                        connected=cohort.bridge() is not None))


@app.route("/api/party/net", methods=["POST"])
def api_party_net():
    """Point this table at a net control, say it is ready, or cut it loose.

    Three presses land here. An address, typed or picked from the nets the
    unit can hear, joins that net. `ready` is the check-in button on a
    table screen: it joins the net it can hear if it is not in one yet, and
    marks the table ready either way, which is a word the host's panel shows
    beside the table from the next check-in on. `join: false` cuts the table
    loose, by hand, so it stays that way.
    """
    body = request.get_json(silent=True) or {}
    url = str(body.get("url", "")).strip()
    ready = str(body.get("ready", "")).lower() in ("true", "1", "yes")
    connection = conn()
    if str(body.get("join", True)).lower() in ("false", "0") or (
            not url and not ready):
        # By hand, so it stays that way: a table that walks straight back into
        # the net it was just taken out of has not offered a choice.
        cohort.set_auto_join(connection, False)
        cohort.disconnect(connection)
        log.info("cohort: this table runs on its own")
        return jsonify(_party_net_view())
    if netcontrol.net() is not None:
        # The host's own table is in the host's own net already, and a host
        # cannot be a node of somebody else's hall at the same time.
        abort(409, "this unit is running a net - its table is already in it")
    link = cohort.bridge()
    heard = _nets_heard()
    if not url and link is None:
        # Ready, with no address: the net this table can hear, chosen the way
        # auto-join chooses - by the material, then by size.
        chosen = _party_pick_net(heard, _party_class())
        if not chosen:
            return jsonify(dict(_party_net_view(),
                                message="no net to check in with - none can "
                                        "be heard on this network")), 409
        url = chosen["url"]
    if url:
        if not url.startswith(("http://", "https://")):
            url = "http://" + url
        party.room(create=True, cohorts=1)
        cohort.set_auto_join(connection, True)
        if link is None or link.url != url.rstrip("/"):
            _quiet_op25("this table is joining a net")
            known = next((n for n in heard
                          if n["url"].rstrip("/") == url.rstrip("/")), None)
            link = cohort.connect(url, body.get("unit"), body.get("name"),
                                  conn=connection,
                                  token=(known or {}).get("token"))
            _seed_from_heard(link, known)
            log.info("cohort: reporting to net control at %s as %s",
                     link.url, link.unit_id)
        elif body.get("name") and body["name"] != link.name:
            link.name = str(body["name"])[:60]
            cohort.remember(connection, link)
    if ready and link is not None:
        # Ready is the press that hands the table to the hall: whatever it
        # was playing on its own stands down here, and not before.
        if not link.ready:
            _table_yields_to_hall(party.room(create=True, cohorts=1))
        link.ready = True
        log.info("cohort: this table checked in as ready")
    return jsonify(_party_net_view())


@app.route("/api/party/net/pick", methods=["POST"])
def api_party_net_pick():
    """This table's choice of subject, relayed to the hall it reports to.

    The table screen cannot reach the hall itself - another origin - so its
    own server carries the choice across, under this table's unit id.
    """
    link = cohort.bridge()
    if link is None:
        return jsonify({"ok": False, "message": "this table is not in a net"}), 409
    body = request.get_json(silent=True) or {}
    reply = link.pick(str(body.get("section") or "").strip())
    if not reply.get("ok"):
        return jsonify({"ok": False,
                        "message": reply.get("message") or reply.get("error")
                        or "the hall did not take the pick"}), 409
    return jsonify(reply)


@app.route("/api/party/net")
def api_party_net_state():
    return jsonify(_party_net_view())


def _here():
    """This machine's address as the rest of the hall sees it."""
    host = request.host.split(":")[0]
    if host in ("localhost", "127.0.0.1", "::1"):
        found = diagnostics.local_addresses()
        host = found[0][1] if found else host
    port = urlsplit(request.host_url).port or 5000
    return f"http://{host}:{port}"


@app.route("/net")
def net_host():
    """The screen net control runs the hall from.

    The difficulty asked for here names the net, because a network can hold
    more than one at a time and the name is how a table tells them apart. An
    already-running net keeps the name it has: arriving at this screen is not
    a reason to rename the tournament underneath it.
    """
    wanted = str(request.args.get("difficulty", "")).lower()
    if wanted not in party.DIFFICULTIES:
        wanted = "technician"
    running = netcontrol.net()
    if running is None:
        running = _open_net(wanted)
    where = _here()
    # The code goes where a phone is useful, which is into the game.  It used
    # to carry this machine's bare address, so somebody holding a phone up to
    # a screen with a round on it landed on the dashboard and had to go
    # looking - and the address it carried was for other Pis to point
    # themselves at, which is a thing nobody points a phone at and which
    # tables now find on their own anyway.  The address stays in writing
    # beside it for whoever still wants to type it.
    join_url = _join_url("1")
    amateur, commercial = _tournament_choices(conn())
    return render_template("net_host.html", where=where, join_url=join_url,
                           net_name=running.name,
                           difficulty=running.difficulty,
                           amateur=amateur, commercial=commercial,
                           qr_svg=qr.as_svg(join_url, module=6, quiet=3))


@app.route("/net/board")
@app.route("/board")
def net_board():
    """The big board: what the room looks at between rounds.

    This used to refuse with a 404 when no net was running, which on a screen
    at the front of a room is a blank white page and no way to tell whether
    anything is wrong. A board that people are watching should always say what
    is happening, including that nothing is - so it never refuses, and it shows
    a hall, a single table, or an invitation to start one, whichever is true.
    """
    return render_template("net_board.html")


@app.route("/api/board")
def api_board():
    """Whatever this unit is running, shaped for the screen at the front.

    A hall if there are tables checked in, otherwise the table on this machine,
    otherwise nothing - said plainly rather than as an error.
    """
    running = netcontrol.net()
    if running is not None and running.units:
        board = running.board()
        board["kind"] = "hall"
        return jsonify(board)
    room = party.room()
    if room is not None and (room.players or room.round):
        state = room.state()
        state["kind"] = "table"
        state["name"] = "Tournament"
        driver = autoplay.director()
        state["auto"] = driver.as_dict() if driver else None
        return jsonify(state)
    return jsonify({"kind": "idle",
                    "net": running is not None,
                    "where": _here()})


def _certificate_awards(scope, places):
    """Who placed, with the facts about it, from the game this unit ran.

    Never a practice player: a bot on a certificate would be the program
    awarding itself. The facts are counted from the game's own history rather
    than carried as running totals, so a certificate can be printed for a game
    that finished an hour ago and still be right.
    """
    places = max(1, min(int(places or 3), 3))
    if scope == "hall":
        running = netcontrol.net()
        if running is None:
            abort(409, "no net is running on this unit")
        people = [p for p in running.people_for_awards() if not p.get("bot")]
        # Fastest-correct counts per person, from the rounds themselves.
        fastest = {}
        for summary in running.history:
            top = (summary.get("top") or [None])[0]
            if top:
                who = (top["unit"], top["name"])
                fastest[who] = fastest.get(who, 0) + 1
        state = running.plan_state() or {}
        game = {"label": party.LABELS.get(running.difficulty, running.difficulty.title()),
                "length": state.get("length"), "blocks": state.get("blocks"),
                "mode": "shootout" if running.mode == netcontrol.SHOOTOUT else "tournament"}
        awards = []
        for i, p in enumerate(people[:places], start=1):
            entry = dict(p)
            entry["fastest"] = fastest.get((p["unit"], p["name"]), 0)
            entry["blocks_won"] = [b["block"] for b in running.blocks
                                   if (b.get("player") or {}).get("name") == p["name"]
                                   and (b.get("player") or {}).get("unit_name") == p.get("unit_name")]
            awards.append({"place": i, "name": p.get("cert_name") or p["name"],
                           # Whether they said what they wanted on the wall.
                           # A name they chose is theirs; only a play name
                           # standing in for one may be corrected.
                           "chosen": bool(p.get("cert_name")),
                           "lines": certpdf.lines_for(entry, game)})
        return awards, game, running.name
    room = party.room()
    if room is None:
        abort(409, "no table is running on this unit")
    diff = (room.round.payload.get("difficulty") if room.round and room.round.payload
            else None) or _party_class()
    label = party.LABELS.get(diff, str(diff).title())
    if room.mode == party.SHOOTOUT and room.shootout is not None:
        view = room.shootout_view()
        standing = [r for r in view["standing"] if not r["bot"] and not r["gone"]]
        # Fewest letters first; the winner, if there is one, leads.
        standing.sort(key=lambda r: (r["player"] != view.get("winner"), r["letters"], r["name"]))
        game = {"label": label, "mode": "shootout"}
        awards = [{"place": i,
                   "name": room.cert_name_of(r["player"]) or r["name"],
                   "chosen": bool(room.cert_name_of(r["player"])),
                   "lines": certpdf.lines_for({"letters": r["letters"]}, game)}
                  for i, r in enumerate(standing[:places], start=1)]
        return awards, game, "Shootout"
    players = sorted((pl for pl in room.players.values() if not pl.bot),
                     key=lambda pl: (-pl.score, pl.name))
    fastest = {}
    for summary in room.history:
        answers = summary.get("answers") or []
        first = next((a for a in answers if a.get("place") == 1), None)
        if first:
            fastest[first["player_id"]] = fastest.get(first["player_id"], 0) + 1
    game = {"label": label, "length": len(room.history), "mode": "tournament"}
    awards = []
    for i, pl in enumerate(players[:places], start=1):
        entry = {"answered": pl.answered, "correct": pl.correct, "score": pl.score,
                 "fastest": fastest.get(pl.id, 0)}
        awards.append({"place": i, "name": pl.cert_name or pl.name,
                       "chosen": bool(pl.cert_name),
                       "lines": certpdf.lines_for(entry, game)})
    return awards, game, "Tournament"


CERT_SETTING = "certificates.event"


def _thanks_names(connection):
    """Who a certificate's foot or a join page thanks: with a net open, the
    event's sponsors and the supporters in the hall; on a unit by itself,
    its own supporter, if they chose to be named."""
    running = netcontrol.net()
    if running is not None:
        names = [s["name"] for s in running.show.sponsors] + running.supporters()
    else:
        names = [supporter.named_holder(connection)]
    seen, out = set(), []
    for n in names:
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _certificate_details(connection, body=None):
    """The event as the host described it, saved on the unit between prints.

    A club sets these once for the day - the event, who is hosting, the date
    as it should read, where, who signs - and every certificate that evening
    uses them. Defaults come from the station: the QTH for the place, the
    profile's callsign for net control, today for the date.
    """
    saved = db.unit_get(connection, CERT_SETTING) or {}
    if not isinstance(saved, dict):
        saved = {}
    profile = db.get_profile(connection)
    place = qth_for(connection, profile) or {}
    license = profile["settings"].get("license") or {}
    # A grid square is where the station is, not a place for a certificate:
    # "EN26uo" on the wall says nothing to anybody. A named town is used;
    # a bare grid is left blank for the host to fill in.
    where = str(place.get("short") or "")
    if re.fullmatch(r"[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?", where.strip()):
        where = ""
    defaults = {
        "event": "", "club": "",
        "when": f"{date.today().day} {date.today():%B %Y}",
        "where": where,
        "net_control": license.get("callsign") or "",
        "club_signer": "", "places": 3,
    }
    out = dict(defaults)
    out.update({k: v for k, v in saved.items() if k in defaults})
    if body:
        for k in defaults:
            if k in body:
                out[k] = body[k]
    out["places"] = max(1, min(3, int(out.get("places") or 3)))
    for k in ("event", "club", "when", "where", "net_control", "club_signer"):
        out[k] = str(out.get(k) or "").strip()[:80]
    return out


@app.route("/api/tournament/certificates/preview")
def api_tournament_certificates_preview():
    """Who would be awarded, and what the certificate would say - to edit
    before printing. The names come back as the players asked for them, and
    a host who can see a misspelling fixes it here rather than on the wall.
    """
    scope = "hall" if request.args.get("scope") == "hall" else "table"
    try:
        awards, game, default_event = _certificate_awards(scope, 3)
    except Exception:
        awards, game, default_event = [], {}, "tournament"
    details = _certificate_details(conn())
    if not details["event"]:
        details["event"] = f"ELMER {default_event}"
    return jsonify({"awards": awards, "game": game, "details": details})


@app.route("/api/tournament/certificates", methods=["POST"])
def api_tournament_certificates():
    """Certificates for the wall: one page per placing, on the print shelf.

    The event is as the host described it and is remembered on the unit.
    Names may be corrected on the way through - `names` maps a placing to
    what should be printed - because a player who typed "dana" on a phone
    should not have that in 44 point type. What the certificate says about
    the game is what the game recorded; what it says about licenses is
    nothing, in so many words.
    """
    body = request.get_json(silent=True) or {}
    scope = "hall" if str(body.get("scope", "")).lower() == "hall" else "table"
    connection = conn()
    details = _certificate_details(connection, body)
    awards, game, default_event = _certificate_awards(scope, details["places"])
    if not awards:
        return jsonify({"ok": False, "message": "nobody to award yet - no person "
                        "has played a round"}), 409
    # A name the player chose for the wall is theirs and is not corrected,
    # whatever the form sent: nobody turns a Richard into a Dick but Richard.
    # Only a play name standing in for a certificate name may be fixed.
    fixes = body.get("names") or {}
    for a in awards:
        if a.get("chosen"):
            continue
        fixed = str(fixes.get(str(a["place"])) or "").strip()[:48]
        if fixed:
            a["name"] = fixed
    event = details["event"] or f"ELMER {default_event}"
    # Remembered for the next print tonight - not the name fixes, which
    # belong to these people and this print.
    db.unit_set(connection, CERT_SETTING, {k: details[k] for k in
                ("event", "club", "when", "where", "net_control",
                 "club_signer", "places")})
    connection.commit()
    pdf = certpdf.build(
        awards, event=event, when=details["when"] or None,
        where=details["where"], club=details["club"],
        signers={"net_control": details["net_control"],
                 "club": details["club_signer"]},
        mode=game.get("mode"),
        thanks=(("With thanks to " + supporter.words(_thanks_names(connection)) + ".")
                if _thanks_names(connection) and not body.get("no_thanks") else None))
    name = "certificates-" + re.sub(r"[^a-z0-9]+", "-", event.lower()).strip("-") + ".pdf"
    row = prints.keep(pdf, name, "certificates", f"Certificates - {event}",
                      {"scope": scope, "awarded": [a["name"] for a in awards],
                       "game": game.get("label")})
    log.info("certificates: %d for %s (%s)", len(awards), event, scope)
    return _print_reply(row, _wants_raw(body))


@app.route("/api/net/board")
def api_net_board():
    """The hall's big screen, and what a late unit polls to catch up."""
    running = _net_or_404()
    out = running.board()
    out["build"] = _build()
    # What the hall is doing between questions, so a screen can say "waiting
    # for a table" rather than sitting on a stale leaderboard looking broken.
    conductor = hall.conductor()
    out["hall"] = conductor.as_dict() if conductor else None
    return jsonify(out)


def _board_here():
    """This unit's own game, in the shape the board draws.

    The same answer /api/board gives, minus the fetch: the board asks this unit
    for every game on the network, and the one running here is not worth a
    round trip to itself.
    """
    running = netcontrol.net()
    if running is not None and running.units:
        return dict(running.board(), kind="hall")
    room = party.room()
    if room is not None and (room.players or room.round):
        driver = autoplay.director()
        return dict(room.state(), kind="table", name="Tournament",
                    auto=driver.as_dict() if driver else None)
    if running is not None:
        return dict(running.board(), kind="hall")
    return None


@app.route("/api/boards")
def api_boards():
    """Every tournament on the network, for one screen at the front.

    A hall can hold several at once and the board should show the hall, not
    whichever one happens to be running on the Pi the screen is plugged into.
    The neighbours' boards are fetched here rather than from the browser: they
    are on other origins, a board polls every second, and several screens on
    one unit should not each cost the hall a round of requests.
    """
    mine = _board_here()
    out = []
    running = netcontrol.net()
    if mine is not None:
        out.append({"url": "", "here": True, "kind": mine.get("kind"),
                    "name": (running.name if running is not None
                             else "Tournament"),
                    "difficulty": (running.difficulty if running is not None
                                   else ""),
                    "board": mine, "stale": False, "error": None})
    away = [g for g in discovery.games() if g.get("url")]
    # The net this unit reports to, whether or not it was heard announcing
    # itself. A board on a table needs the hall's standings above all, and the
    # master may be on another subnet or on the end of a wire.
    link = cohort.bridge()
    if link is not None and not any(g["url"] == link.url for g in away):
        away.append({"url": link.url, "name": link.net_name or "the net",
                     "difficulty": link.net_difficulty, "units": 0,
                     "kind": "hall", "path": "/api/net/board"})
    for got in netwatch.look(away):
        board = got.get("board")
        if board is not None and got.get("kind") == "hall":
            board = dict(board, kind="hall")
        out.append({"url": got["url"], "here": False,
                    "kind": got.get("kind"), "name": got.get("name") or "",
                    "difficulty": got.get("difficulty") or "",
                    "board": board, "stale": got.get("stale"),
                    "age_s": got.get("age_s"), "error": got.get("error")})
    netwatch.forget(keep=[g["url"] for g in away])
    party_now = _party_standings(out, link, running)
    if link is not None:
        # The net this unit is a table in is not a second tournament to watch
        # alongside its own board - it is the same one, seen from the master.
        # It belongs in the strip at the foot as context, and listing it as a
        # rival to the table's own screen would count these players twice.
        out = [g for g in out if g["url"] != link.url]
    return jsonify({"games": out, "count": len(out), "where": _here(),
                    "build": _build(),
                    "local": _local_standings(), "party": party_now})


def _local_standings():
    """Who is ahead at this table. None when nobody is playing here.

    This is the half of the foot of the board that belongs to the people in
    the room: their own names, their own scores. On a unit that is only net
    control there is nobody at it, and the strip says so by not being there.
    """
    room = party.room()
    if room is None:
        return None
    rows = room.standings()
    if not rows:
        return None
    state = room.state()
    return {"name": "This table", "standings": rows,
            "people": state.get("people", 0), "bots": state.get("bots", 0)}


def _party_standings(games, link, running):
    """Where the tables stand in the hall this unit belongs to.

    Only for a table. Net control's own screen is the hall standings already,
    and repeating them along the foot of it would be the same list twice; the
    unit that needs this is the one whose board can otherwise show nothing but
    its own eight players.
    """
    if link is None:
        return None
    for entry in games:            # not `game`: that is a module here
        if entry.get("url") == link.url and entry.get("board"):
            board = entry["board"]
            return {"name": board.get("name") or entry.get("name") or "The hall",
                    "standings": board.get("standings") or [],
                    "units": board.get("units_present", 0),
                    "players": board.get("players", 0)}
    return None


@app.route("/api/pool-gate", methods=["POST"])
def api_pool_gate():
    """Open every pool, or put the gate back.

    Offered plainly rather than buried: the gate exists so that a first
    evening is not a wall of 2,475 questions, not to tell a licensed operator
    what they may read.
    """
    connection = conn()
    body = request.get_json(silent=True) or {}
    wanted = "off" if body.get("open") else "on"
    profile = db.get_profile(connection)
    settings = dict(profile["settings"])
    settings[gating.SETTING] = wanted
    db.save_settings(connection, settings)
    allowed, state = _open_pools(connection)
    return jsonify({"gate": wanted, "open": sorted(allowed), "state": state})


@app.route("/api/users/password", methods=["POST"])
def api_users_password():
    """Set, change or clear the password on an account.

    Changing one needs the old one, so somebody who wanders off from an open
    dashboard does not come back to an account they are locked out of.
    """
    connection = conn()
    body = request.get_json(silent=True) or {}
    target = body.get("id")
    try:
        target = int(target) if target is not None else connection.user_id
    except (TypeError, ValueError):
        abort(400)
    if not db.user_exists(connection, target):
        abort(404)
    if not db.may_alter(connection, target, body.get("current") or ""):
        return jsonify({"ok": False, "locked": True,
                        "message": "that account already has a password"}), 403
    # Any length. There used to be a four character floor here, which the
    # dialog asking for the password flatly contradicted - it says "any
    # length, anything you like" and then says the password travels in clear,
    # which is the honest threat model: this is a name tag, not a vault.
    # A floor buys nothing against anybody who can already read the wire, and
    # it refuses the nine year old at a club night who wants to be "ab".
    # An empty password is not a short one - it means take the lock off.
    wanted = body.get("password") or ""
    mine = target == connection.user_id
    got = db.change_password(connection, target, wanted, current=body.get("current") or "",
                             data_key=connection.data_key if mine else None)
    log.info("account %s: password %s%s", target, "set" if wanted else "cleared",
             " - sealed data left behind the recovery code" if got["lost"] else "")
    if mine:
        connection.data_key = got["key"]
    payload = {"ok": True, "locked": got["locked"], "sealed": got["sealed"], "lost": got["lost"],
               "users": _user_block(connection)}
    if got["recovery"]:
        payload["recovery"] = got["recovery"]        # shown once, never stored
    response = jsonify(payload)
    if mine:
        _open_session(response, target, got["key"])
    return response


@app.route("/api/users/recover", methods=["POST"])
def api_users_recover():
    """The recovery code opens a seal the password no longer can - after a
    moderator reset, or a forgotten password - and the account takes a new
    password with the key wrapped under it again."""
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        target = int(body.get("id")) if body.get("id") is not None else connection.user_id
    except (TypeError, ValueError):
        abort(400)
    if not db.user_exists(connection, target):
        abort(404)
    password = body.get("password") or ""
    if not password:
        return jsonify({"ok": False, "message": "a new password is needed to wrap the key again"}), 400
    key = db.recover_account(connection, target, body.get("code") or "", password)
    if key is None:
        log.info("recovery for account %s refused: the code does not open it", target)
        return jsonify({"ok": False, "message": "that code does not open this account"}), 403
    log.info("account %s recovered with its code and given a new password", target)
    connection.user_id = target
    connection.data_key = key
    return _open_session(_with_user_cookie({"ok": True, **_user_block(connection)}, target), target, key)


@app.route("/api/users/offered", methods=["POST"])
def api_users_offered():
    """Remember that this account was offered a password, either answer.

    Declining is a real answer and it sticks. Being asked twice about something
    optional is how a program teaches people to dismiss it without reading.
    """
    connection = conn()
    db.mark_password_offered(connection, connection.user_id)
    return jsonify(_user_block(connection))


@app.route("/api/users/moderator", methods=["POST"])
def api_users_moderator():
    """The key the person whose Pi this is holds.

    Set at the unit itself and nowhere else. It opens any account, which is
    what makes a forgotten password at a club night a thirty-second problem
    rather than an evening with a database editor - and is exactly why it
    should not be settable from a phone at the back of the room.
    """
    connection = conn()
    if not _is_local(request.remote_addr):
        return jsonify({"ok": False, "message":
                        "the moderator key is set at the unit itself"}), 403
    body = request.get_json(silent=True) or {}
    if db.has_moderator(connection) and not db.check_moderator(
            connection, body.get("current") or ""):
        return jsonify({"ok": False,
                        "message": "the current moderator key is needed"}), 403
    wanted = body.get("password") or ""
    if wanted and len(wanted) < 4:
        return jsonify({"ok": False, "message": "four characters at least"}), 400
    db.set_moderator(connection, wanted)
    log.info("moderator key %s", "set" if wanted else "cleared")
    return jsonify({"ok": True, "set": bool(wanted)})


@app.route("/api/doctor")
def api_doctor():
    """The same checks --doctor runs, for somebody who is not at a terminal.

    A self-check that only works from a command line is a self-check most
    operators never run, and the station Pi is frequently a kiosk with no
    terminal on it at all.

    Account names are taken out of the paths, exactly as the problem report
    does it: this answers over the network, and which folder somebody keeps
    their radio software in is nobody's business. Whether that folder is sound
    is the part with diagnostic value, and that is kept.
    """
    checks = diagnostics.collect(port=app.config.get("PORT", 5000))
    for check in checks:
        check["detail"] = bugreport.RE_HOME.sub(
            lambda m: m.group(1) + "[user]", check["detail"])
    counts = {"ok": 0, "warn": 0, "FAIL": 0}
    for check in checks:
        counts[check["state"]] = counts.get(check["state"], 0) + 1
    return jsonify({"checks": checks, "counts": counts,
                    "sound": counts.get("FAIL", 0) == 0,
                    "can_fix": _is_local(request.remote_addr),
                    "checked_at": time.time()})


# ------------------------------------------------------------- remedies
# What a press can do about a self-check line. The doctor looks and changes
# nothing; each of these is one remedy, named by the line that calls for
# it, run only from the local screen and only when pressed. Nothing here
# is guessed at: each does the one thing the line said was wanting, and
# says what it did. KC9SP: many operators are plenty smart enough and put
# their energy into other things - the press is for them.

def _remedy_start_menu():
    root = Path(__file__).resolve().parents[1]
    lnk = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "ELMER.lnk"
    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); "
              f"$s.TargetPath = '{root / 'elmer.cmd'}'; $s.Arguments = ''; $s.WorkingDirectory = '{root}'; "
              f"$s.Description = 'ELMER - radio study and propagation'; "
              f"$s.IconLocation = '{root / 'elmer' / 'static' / 'elmer.ico'},0'; $s.WindowStyle = 7; $s.Save()")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                          capture_output=True, text=True, timeout=30)
    if done.returncode:
        return False, (done.stderr or done.stdout).strip()[:200] or "PowerShell refused"
    return True, "ELMER is on the Start Menu, pointing at this copy"


def _remedy_forget_net():
    connection = conn()
    cohort.forget(connection)
    cohort.disconnect(connection)
    return True, "forgotten; this table is on its own until it hears a net or is told one"


def _remedy_leave_net():
    cohort.disconnect(conn())
    cohort.forget(conn())
    return True, "cut loose; this table is on its own"


def _remedy_connect():
    ok, message, _ = update.adopt()
    return ok, message


def _remedy_pyqt5():
    """TowerWitch's own requirements.txt when it has one, else the Qt build's
    known list - into ELMER's Python, which is what starts it on Windows."""
    path = towerwitch.find()
    reqs = (path / "requirements.txt") if path else None
    what = (["-r", str(reqs)] if reqs and reqs.is_file()
            else ["PyQt5", "requests", "utm", "maidenhead", "mgrs", "packaging"])
    done = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet"] + what,
                          capture_output=True, text=True, timeout=900)
    if done.returncode:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-1:]
        return False, "pip could not install TowerWitch's packages" + (f": {tail[0]}" if tail else "")
    return True, "TowerWitch's packages installed - the button can start it now"


def _remedy_poppler():
    winget = shutil.which("winget")
    if not winget:
        return False, "winget is not on this machine - get poppler from github.com/oschwartz10612/poppler-windows"
    done = subprocess.run([winget, "install", "--id", "oschwartz10612.Poppler", "--exact", "--silent",
                           "--accept-source-agreements", "--accept-package-agreements"],
                          capture_output=True, text=True, timeout=600)
    if done.returncode:
        return False, f"winget could not install it (exit {done.returncode})"
    return True, "poppler installed - the NIFOG reader and the library can read now"


def _remedy_stop_op25():
    from . import op25
    stopped = op25.stop(conn(), reason="asked from the self-check")
    return True, f"stopped {stopped}" if stopped else "nothing was running"


def _remedy_manual():
    """Put the User's Guide back on the shelf, or bring it up to date."""
    from . import manual
    done = manual.place(conn(), force=True)
    if done["did"] == "built":
        library.refresh(only=manual.NAME)
        return True, f"{manual.NAME} is in the Library and indexed"
    return False, done.get("why") or done["did"]


REMEDIES = {
    "manual": ("put the User's Guide back in the Library", _remedy_manual),
    "start-menu": ("put ELMER on the Start Menu, with its icon", _remedy_start_menu),
    "forget-net": ("forget the net this table remembers", _remedy_forget_net),
    "leave-net": ("cut this table loose from the net it is reporting to", _remedy_leave_net),
    "connect": ("connect this copy to the repository, so it can update itself", _remedy_connect),
    "pyqt5": ("install TowerWitch's Qt build packages into ELMER's Python", _remedy_pyqt5),
    "poppler": ("install poppler with winget", _remedy_poppler),
    "stop-op25": ("stop OP25", _remedy_stop_op25),
}


@app.route("/api/doctor/fix", methods=["POST"])
def api_doctor_fix():
    """One remedy, by name, from the local screen, when pressed."""
    if not _is_local(request.remote_addr):
        abort(403)
    body = request.get_json(silent=True) or {}
    name = str(body.get("fix") or "")
    if name not in REMEDIES:
        abort(400, "no such remedy")
    what, do = REMEDIES[name]
    try:
        ok, said = do()
    except Exception as exc:
        log.warning("remedy %s: %s: %s", name, type(exc).__name__, exc)
        ok, said = False, f"{type(exc).__name__}: {exc}"
    log.info("remedy %s: %s - %s", name, "done" if ok else "not done", said)
    return jsonify({"ok": bool(ok), "fix": name, "what": what, "said": said})


# The commit this unit runs, for the discovery hello. Every describe asked
# git for it - seven subprocesses, every eight seconds and again for every
# packet heard from another unit, on a Pi that was meant to be running a
# game. It changes when the unit is updated, which is a restart; a minute
# old is plenty.
_version_cache = {"at": 0.0, "head": ""}
VERSION_CACHE_S = 60.0


def _version_now():
    now = time.monotonic()
    if now - _version_cache["at"] < VERSION_CACHE_S:
        return _version_cache["head"]
    try:
        head = (update.state() or {}).get("head") or ""
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        # no git, or a checkout mid-update: the hello goes without a version
        log.debug("describe: no version to say: %s", exc)
        head = _version_cache["head"]
    _version_cache["at"], _version_cache["head"] = now, head
    return head


def _describe_this_unit():
    """What this unit tells the network about itself, for discovery.

    Called from the announcing thread, so it takes no request context and
    never raises: a unit that cannot describe itself should go quiet, not
    bring a thread down.
    """
    # The id tells units apart; the name is what a person reads. They are not
    # the same string: two Pis out of the box share a hostname, so the id
    # carries a mark that makes it unique and the name stays the hostname.
    out = {"unit": cohort.default_unit_id(), "name": cohort.default_unit_name(),
           "version": "", "party": {}}
    out["version"] = _version_now()
    try:
        found = diagnostics.local_addresses()
        host = found[0][1] if found else "127.0.0.1"
        out["url"] = f"http://{host}:{app.config.get('PORT', 5000)}"
    except Exception:
        out.setdefault("url", "")
    # Closed every time. This runs for every announcement sent and every one
    # heard, this unit's own included - several a minute - and a connection
    # left open keeps two files open. A kiosk reached its limit of open files
    # in under half an hour, could open neither its database nor the next
    # page, and the browser spun for ever.
    connection = None
    try:
        connection = db.connect()
        out["share_position"] = db.unit_get(connection, "share_position",
                                            "on") != "off"
        fix = gps.fix(connection)
        # Never pass on a position that came from another unit. Two units with
        # no receiver would otherwise echo one between themselves for ever,
        # and it would never age out or be traceable to a real receiver.
        if fix and fix.get("source") != "elmer-peer":
            out["fix"] = fix
    except Exception:
        pass
    finally:
        if connection is not None:
            connection.close()
    try:
        room = party.room()
        if room is not None:
            state = room.health()
            out["party"] = {"running": bool(room.round),
                            "players": state.get("players", 0),
                            "seats": state.get("seats", 0)}
            golf_open = _golf_open(room)
            if golf_open:
                out["party"]["golf"] = golf_open
        _describe_said.discard("party")
    except Exception as exc:                 # the announcer must go on; say so once
        if "party" not in _describe_said:
            log.warning("discovery: could not describe this unit's table: %s: %s", type(exc).__name__, exc)
            _describe_said.add("party")
    out["net"] = _net_role()
    return out


_describe_said = set()        # which parts of the announcement have failed, said once each


def _golf_open(room):
    """A round of golf this unit is playing, as a neighbour needs it: enough
    to offer it on another unit's table screen - the course, where the group
    is, how many people are in it, whether a foursome has room - or None.
    A tee time waiting in the clubhouse counts: that is the best time to
    join. See discovery.golf_rounds."""
    club = room.clubhouse_view()
    if club:
        return {"course": club.get("course_name") or "", "clubhouse": True,
                "tee_in": club.get("tee_in"), "people": len(club.get("people") or []),
                "full": bool(club.get("full"))}
    g = room.golf
    if g is None or g.over():
        return None
    h = g.hole()
    people = sum(1 for p in room.players.values() if not p.bot)
    return {"course": (g.course or {}).get("name") or "", "clubhouse": False,
            "hole": h["n"] if h else None, "holes": len(g.holes),
            "people": people, "full": people >= party.FOURSOME}


def _net_role():
    """Which part this unit is playing in a hall, for the announcement.

    Three parts and no more: running the net for everyone, reporting to
    somebody else's, or on its own. A unit that is only a table still says
    which net it reports to, so a third unit arriving late can join the same
    net without having to be told where it is by hand.
    """
    role = {}
    try:
        running = netcontrol.net()
        if running is not None:
            role["hosting"] = True
            role["name"] = running.name
            role["token"] = running.token
            role["difficulty"] = running.difficulty
            role["units"] = len(running.present_units())
            role["round"] = running.round_number
            role["mode"] = running.show.mode
    except Exception:
        pass
    try:
        link = cohort.bridge()
        if link is not None:
            role["table_of"] = link.url
            if link.net_name:
                role["table_in"] = link.net_name
            if link.net_token:
                role["table_token"] = link.net_token
    except Exception:
        pass
    return role


@app.route("/api/party/nearby-golf")
def api_party_nearby_golf():
    """Rounds of golf open on other units here, for the table screen to offer
    - see discovery.golf_rounds. Empty when discovery is not running."""
    hood = discovery.neighbourhood()
    return jsonify({"rounds": hood.golf_rounds() if hood else []})


@app.route("/api/peers")
def api_peers():
    """Other ELMERs on this network, and the part this one is playing.

    The roster comes back too - it is what the code works from, and a
    diagnostic wants it - but the dashboard reads only the summary. Nine units
    in a hall is nine names, nine addresses and nine versions on the screen,
    and none of it answers the question actually in front of the operator,
    which is what this unit should do about the others.
    """
    mine = _net_role()
    try:
        # Whether anything is running here at all. A unit with no tournament on
        # it is not "playing independently", it is simply idle, and a panel
        # that tells it otherwise is telling it something untrue.
        mine["playing_here"] = party.room() is not None
    except Exception:
        pass
    # The panel offers to open a net, and a net is named for what it studies,
    # so the choices travel with the answer rather than being written out a
    # second time in the browser.
    choices = [[key, party.LABELS[key]] for key in party.DIFFICULTIES]
    live = discovery.neighbourhood()
    if live is None:
        return jsonify({"running": False, "peers": [], "count": 0,
                        "summary": {"count": 0, "nets": discovery.found_nets()},
                        "me": mine, "difficulties": choices})
    return jsonify(dict(live.as_dict(), me=mine, difficulties=choices))


@app.route("/api/gps/raw")
def api_gps_raw():
    """What gpsd actually says, for working out a disagreement about it."""
    host, port = gps.target(conn())
    return jsonify(gps.probe(host, port,
                             seconds=float(request.args.get("seconds", 4))))


@app.route("/api/gps/phone", methods=["GET", "POST"])
def api_gps_phone():
    """Listen for a phone streaming NMEA, or stop.

    The address to point the phone at is returned, because that is the only
    thing the operator has to type into whichever forwarding app they already
    have, and reading it off the screen beats working it out.
    """
    connection = conn()
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        if body.get("on", True):
            port = int(body.get("port") or phonegps.DEFAULT_PORT)
            try:
                phonegps.start(port)
            except OSError as exc:
                return jsonify({"listening": False,
                                "error": f"could not listen on {port}: {exc}"}), 409
            db.unit_set(connection, "phone_gps_port", port)
        else:
            phonegps.stop_listening()
            db.unit_set(connection, "phone_gps_port", 0)
    live = phonegps.listener()
    state = live.as_dict() if live else {"listening": False,
                                         "port": phonegps.DEFAULT_PORT}
    state["send_to"] = f"{_here().split('//')[1].split(':')[0]}:{state['port']}"
    got = phonegps.current()
    if got:
        from .geocode import to_grid
        state["fix"] = {"lat": got["lat"], "lon": got["lon"],
                        "grid": to_grid(got["lat"], got["lon"]),
                        "mode": got.get("mode"), "alt_m": got.get("alt_m")}
    return jsonify(state)


@app.route("/api/gps")
def api_gps():
    """The station's own GPS fix, named if it can be named.

    "Locate me" used to mean only the browser's geolocation, which on a Pi in
    a vehicle is the one source that cannot work: Chromium resolves position
    through a network lookup service it has no key for, and it never consults
    gpsd. Meanwhile the receiver on the desk has a 3D fix. This offers that fix
    to the page, in the shape the button already saves.
    """
    connection = conn()
    host, port = gps.target(connection)
    if not gps.enabled(connection):
        return jsonify({"located": False, "reason": "off",
                        "detail": "GPS is switched off for this unit"})
    live = gps.place(connection)
    if not live:
        # Say which of the several quite different things went wrong. "No fix"
        # covers a unit with no receiver, a receiver that has not locked yet,
        # and a gpsd on another machine that is not answering, and those are
        # not fixed the same way - so the page should not report them with one
        # sentence either.
        listening = diagnostics.port_in_use(port, host)
        phone = phonegps.listener()
        if listening:
            detail = (f"gpsd at {host}:{port} is answering but has no fix yet "
                      f"- a receiver indoors often never gets one")
        elif phone:
            detail = (f"nothing is listening at {host}:{port}, and no phone is "
                      f"streaming to udp/{phone.port} yet")
        else:
            detail = (f"nothing is listening at {host}:{port} - this unit has "
                      f"no GPS. A phone can be one: turn it on in Settings")
        # No fix, but the unit still knows where it usually is: the typed
        # QTH, offered as such so a caller - TowerWitch on a laptop with no
        # receiver - can take it knowingly rather than have nothing.
        qth = _qth_block(*_unit_qth(connection))
        return jsonify({"located": False, "reason": "no fix", "detail": detail,
                        "gpsd": f"{host}:{port}", "gpsd_listening": listening,
                        "phone_listening": bool(phone), "qth": qth,
                        "sleuth": gps.sleuth(None)})
    place = geocode.reverse(live["lat"], live["lon"]) or {}
    return jsonify({
        "located": True,
        "name": place.get("name") or live["grid"],
        "short": place.get("short") or live["grid"],
        # The kind is the source's own - "gps" only for a receiver on this
        # unit - and the class and label say what it can vouch for, so a
        # page that saves this as the QTH, or TowerWitch taking it, knows
        # whether it holds a fix or somebody's fallback.
        "kind": live.get("kind"), "lat": live["lat"], "lon": live["lon"],
        "grid": live["grid"], "mode": live.get("mode"),
        "vouch": live.get("vouch"), "accuracy_m": live.get("accuracy_m"), "label": live.get("label"),
        "age_s": live.get("age_s"), "from": live.get("from"),
        "source": live.get("source"), "sats": live.get("sats"),
        "seen": live.get("seen"), "hdop": live.get("hdop"),
        # The QTH comes with the fix as well as instead of it. A caller that
        # refuses this fix - TowerWitch refuses one that came from a
        # TowerWitch, because it may be its own coming back round - would
        # otherwise be left with nothing, having asked the one program on
        # the bench that does know where the station is.
        "qth": _qth_block(*_unit_qth(connection)),
        # Where it comes from in words, how it has been going, and what to
        # move if it goes - for TowerWitch's screen as much as this one.
        "sleuth": gps.sleuth(live),
    })


@app.route("/api/reverse-geocode")
def api_reverse_geocode():
    """Name the place at these coordinates - used after browser geolocation."""
    try:
        lat = float(request.args["lat"]); lon = float(request.args["lon"])
    except (KeyError, ValueError):
        abort(400, "need lat and lon")
    place = geocode.reverse(lat, lon)
    if not place:
        place = {"name": f"{lat:.4f}, {lon:.4f}", "short": f"{lat:.4f}, {lon:.4f}",
                 "kind": "coordinates", "lat": lat, "lon": lon,
                 "grid": geocode.to_grid(lat, lon)}
    return jsonify(place)


@app.route("/api/ionosonde")
def api_ionosonde():
    """What the ionosonde network is measuring, and the closest one to you.

    This is the honest answer to where the F2 layer is: somebody points a radar
    straight up and times the echo. 503 when the network cannot be reached, so
    the tools fall back to a typical height and say they are doing so.
    """
    connection = conn()
    qth = qth_for(connection, db.get_profile(connection))
    force = request.args.get("refresh") == "1"
    try:
        lat = float(request.args.get("lat", qth.get("lat")))
        lon = float(request.args.get("lon", qth.get("lon")))
    except (TypeError, ValueError):
        lat = lon = None

    overview = ionosonde.spread(force)
    if overview is None:
        log.warning("ionosonde network unreachable")
        return jsonify({"ok": False, "typical": ionosonde.TYPICAL,
                        "error": "no ionosonde data reachable"}), 503
    closest = ionosonde.nearest(lat, lon) if lat is not None else None
    # Whether it is day where the operator is. A height means nothing on its
    # own: the F2 layer sits around 270 km by day and 330 at night, so the
    # same 245 km is ordinary at noon and distinctly low at eleven at night -
    # and the tool that reads this was calling every low layer a daytime one
    # whatever the hour.
    sun = day = None
    if lat is not None:
        try:
            sun = round(propagation.solar_elevation(lat, lon), 1)
            day = sun > 0
        except Exception:
            sun = day = None
    return jsonify({"ok": True, "spread": overview, "nearest": closest,
                    "typical": ionosonde.TYPICAL,
                    "sun_deg": sun, "day": day,
                    "typical_hmf2": {"day": patterns.TYPICAL_HMF2[True],
                                     "night": patterns.TYPICAL_HMF2[False]},
                    "have_qth": lat is not None})


@app.route("/api/celestial/fix", methods=["POST"])
def api_celestial_fix():
    """Where you are, from sextant sights of the sun and an accurate clock.

    Every step is returned, not just the answer: the point of the tool is that
    somebody can watch the arithmetic happen and come to trust it, and nobody
    trusts a black box they might one day have to rely on.
    """
    body = request.get_json(force=True) or {}
    rows = body.get("sights") or []
    if not isinstance(rows, list) or len(rows) < 2:
        return jsonify({"ok": False,
                        "error": "Two sights at least. One is a circle, not "
                                 "a place."}), 400
    if len(rows) > 8:
        return jsonify({"ok": False, "error": "eight sights is plenty"}), 400

    horizon = body.get("horizon")
    if horizon not in ("artificial", "shadow"):
        horizon = "sea"
    try:
        index_error = float(body.get("index_error_arcmin") or 0.0)
        height_ft = max(0.0, float(body.get("height_ft") or 0.0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "check the corrections"}), 400

    sights, working = [], []
    for i, row in enumerate(rows, 1):
        try:
            hs = float(row.get("hs"))
            when = datetime.fromisoformat(str(row.get("when")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return jsonify({"ok": False,
                            "error": f"sight {i}: check the angle and the time"}), 400
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if not -1.0 <= hs <= 180.0:
            return jsonify({"ok": False,
                            "error": f"sight {i}: {hs} is not an altitude"}), 400
        limb = row.get("limb") if row.get("limb") in ("lower", "upper") else "center"
        done = celestial.reduce_sight(hs, when, index_error, height_ft,
                                      limb, horizon)
        # Each sight carries what it is worth, so a stick reading is not
        # given a sextant's confidence when the uncertainty is worked out.
        sights.append({"ho": done["ho"], "when": when,
                       "sigma": done["sigma_arcmin"]})
        working.append({"n": i, "when": when.isoformat(), "limb": limb,
                        "ho": round(done["ho"], 4),
                        "sigma_arcmin": done["sigma_arcmin"],
                        "steps": [{"name": n, "value": round(v, 4), "why": w}
                                  for n, v, w in done["steps"]]})

    hint = None
    if body.get("use_qth"):
        place = qth_for(conn(), db.get_profile(conn()))
        if place.get("lat") is not None:
            hint = (place["lat"], place["lon"])

    found = celestial.fix(sights, hint=hint)
    if not found.get("ok"):
        return jsonify(found), 400
    found["grid"] = geocode.to_grid(found["lat"], found["lon"])
    found["working"] = working
    found["hinted"] = hint is not None

    # A position is not the answer somebody in trouble needs. "Which way do I
    # walk" is, and the two are only the same to a person who already reads
    # charts. So the fix comes back with the nearest named places and a
    # bearing to each, offline, from the list that shipped with the program.
    try:
        found["landfall"], found["landfall_from"] = places.nearest(
            found["lat"], found["lon"])
    except Exception:                                   # never lose the fix
        log.debug("no places for a celestial fix", exc_info=False)
        found["landfall"], found["landfall_from"] = [], None

    # And which way that bearing is measured from. There is no magnetic model
    # here and there does not need to be one: the same sun that gave the fix
    # gives true north directly, and a compass with an unknown declination is
    # the thing being replaced rather than the thing being relied on.
    now = datetime.now(timezone.utc)
    alt_now, az_now = celestial.altitude_azimuth(found["lat"], found["lon"], now)
    found["north"] = {"when": now.isoformat(), "sun_azimuth": round(az_now, 1),
                      "sun_altitude": round(alt_now, 1)}
    for other in found.get("alternatives", []):
        other["grid"] = geocode.to_grid(other["lat"], other["lon"])
    log.info("celestial fix from %d sights: %s, +/-%s nm (%s geometry)",
             len(sights), found["grid"], found.get("uncertainty_nm"),
             found.get("geometry"))
    return jsonify(found)


@app.route("/api/terrain")
def api_terrain():
    """Ground profile between two points, for the path tool.

    Returns 503 rather than an error when terrain cannot be reached, so the
    page can fall back to the smooth-earth calculation and say so.
    """
    try:
        lat1 = float(request.args["lat1"]); lon1 = float(request.args["lon1"])
        lat2 = float(request.args["lat2"]); lon2 = float(request.args["lon2"])
        samples = int(request.args.get("samples", 80))
    except (KeyError, ValueError):
        abort(400, "need lat1, lon1, lat2, lon2")

    data = terrain.profile(lat1, lon1, lat2, lon2, samples)
    if data is None:
        log.warning("terrain lookup failed for %.4f,%.4f -> %.4f,%.4f",
                    lat1, lon1, lat2, lon2)
        return jsonify({"ok": False,
                        "error": "terrain data unavailable - showing smooth-earth "
                                 "results only"}), 503
    return jsonify({"ok": True, **data})


@app.route("/api/client-error", methods=["POST"])
def api_client_error():
    """Browser-side failures, reported so they land in the same log as the rest.

    A JavaScript error would otherwise only exist in a console nobody is
    looking at, and the page would just sit there looking broken.
    """
    body = request.get_json(force=True, silent=True) or {}
    kind = str(body.get("kind", "error"))
    # A press is a fact, not a fault - it is logged so that a request that
    # never came back has the press beside it. A slow or stalled poll is
    # worth a warning. Everything else is the fault it says it is.
    level = (logging.INFO if kind in ("press",) else
             logging.WARNING if kind in ("slow-poll", "poll-stalled", "deadline") else logging.ERROR)
    log.log(level, "BROWSER %s | %s | line %s | page %s | %s",
            kind, body.get("message"),
            body.get("line"), body.get("page"),
            (request.user_agent.string or "-")[:80])
    if body.get("stack"):
        log.debug("BROWSER stack:\n%s", str(body["stack"])[:4000])
    return jsonify({"logged": True})


def _license_now(prof):
    """The amateur record kept with the profile, its status recomputed from
    the expiry date as of today rather than the day it was fetched."""
    return callsign.refresh_status(dict((prof.get("settings") or {}).get("license") or {}))


def _adopt_license(connection, call, settings=None):
    """Record a callsign on the current user and read its license.

    A callsign is enough to know the license class and when it expires, so
    there is no reason to make the operator tell us separately - and from here
    on it is also what ELMER calls them.
    """
    save = settings is None
    other = uls.service_of(callsign.normalise(call)) if call else None
    if other in ("gmrs", "commercial"):
        # A GMRS or commercial call typed into the amateur box is that
        # license, not a wrong amateur one: filed where it belongs, the
        # amateur call left as it was. The panel has a box for each.
        settings = db.get_profile(connection)["settings"] if save else settings
        settings = (_adopt_gmrs if other == "gmrs" else _adopt_commercial)(call, settings)
        if save:
            db.save_settings(connection, settings)
        return settings
    db.set_callsign(connection, call or "")
    logs.remember_callsign(call)
    settings = db.get_profile(connection)["settings"] if save else settings
    found = callsign.lookup(call) if call else None
    if found is not None or not call:
        settings.pop("license_unreached", None)
    if found and found.get("found"):
        settings["license"] = found
        if found.get("license_class"):
            # The record, pre-populated so that no screen has to ask for
            # something the Commission has already published - and marked as
            # the record's, which clears any earlier answer of the operator's.
            settings["license_class"] = found["license_class"]
            settings.pop(callsign.SOURCE, None)
            settings.pop("license_class_cleared", None)
        log.info("license for %s: %s, expires %s (%s)", found["callsign"],
                 found.get("license_class") or found.get("type"),
                 found.get("expires"), found["status"]["state"])
    elif found is not None:
        settings["license"] = found
    elif call:
        log.warning("license lookup unavailable for %s", call)
        # Noted, so the indicator can say "the FCC could not be reached"
        # rather than "not looked up yet". A record kept for some other
        # callsign says nothing about this one, and would otherwise go on
        # being shown as if it did.
        settings["license_unreached"] = {"callsign": callsign.normalise(call), "on": db.today()}
        if callsign.normalise((settings.get("license") or {}).get("callsign") or "") != callsign.normalise(call):
            settings.pop("license", None)
    if save:
        db.save_settings(connection, settings)
    return settings


def _adopt_gmrs(call, settings):
    """Record a GMRS callsign and read its license - the dates, since a GMRS
    license has no class. Blank takes it off."""
    call = callsign.normalise(call)
    if not call:
        settings.pop("gmrs_call", None)
        settings.pop("gmrs", None)
        return settings
    settings["gmrs_call"] = call
    logs.remember_callsign(call)
    found = callsign.lookup(call)
    if found:
        settings["gmrs"] = found
        if found.get("found"):
            log.info("GMRS license %s: granted %s, expires %s (%s)", call,
                     found.get("granted"), found.get("expires"), found["status"]["state"])
        else:
            log.info("GMRS license %s: %s", call, found.get("reason"))
    else:
        settings["gmrs"] = {"callsign": call, "found": False, "service": "gmrs",
                            "reason": "lookup unavailable - the call is kept, the dates are not known"}
        log.warning("GMRS lookup unavailable for %s", call)
    return settings


def gmrs_license_for(connection, settings=None):
    """The GMRS license this person operates under: their own, or - 47 CFR
    95.1705(c) - a licensee's on this unit who has marked them as family.
    The licensee marks, on their own account; nobody can claim cover."""
    settings = settings if settings is not None else db.get_profile(connection)["settings"]
    # As of today, not as of the day the call was typed in: a GMRS term
    # runs ten years and the day count stored with it goes stale at once.
    own = callsign.refresh_status(settings.get("gmrs"))
    if own and own.get("found"):
        return own
    for prof in db.users(connection):
        if prof["id"] == connection.user_id:
            continue
        theirs = callsign.refresh_status(prof["settings"].get("gmrs"))
        if theirs and theirs.get("found") and connection.user_id in (prof["settings"].get("gmrs_covers") or []):
            return dict(theirs, covered_by=prof["display_name"], via="family")
    return own


def _adopt_commercial(call, settings):
    """Record a commercial operator callsign - a GROL, an MROP, a GMDSS
    ticket - and read its record: the class, the Ship Radar endorsement,
    the dates where there are any. Blank takes it off. Holding one is the
    plainest reason to want the commercial pools on the dashboard, so the
    switch goes on with it; it can be turned back off."""
    call = callsign.normalise(call)
    if not call:
        settings.pop("commercial_call", None)
        settings.pop("commercial_license", None)
        return settings
    settings["commercial_call"] = call
    logs.remember_callsign(call)
    found = callsign.lookup(call)
    if found:
        settings["commercial_license"] = found
        if found.get("found"):
            settings["commercial"] = True
            log.info("commercial license %s: %s, expires %s (%s)", call, found.get("license_class"),
                     found.get("expires") or "never", found["status"]["state"])
        else:
            log.info("commercial license %s: %s", call, found.get("reason"))
    else:
        settings["commercial_license"] = {"callsign": call, "found": False, "service": "commercial",
                                          "reason": "lookup unavailable - the call is kept, the record is not known"}
        log.warning("commercial lookup unavailable for %s", call)
    return settings


GUIDE_SHOTS = paths.ROOT / "docs" / "screenshots" / "guide"


@app.route("/guide/shot/<name>")
def guide_shot(name):
    """One of the user's guide's screenshots.

    Served from docs/ rather than copied into static/: there are three
    megabytes of them and one copy is enough. The name is matched against the
    files actually there, so nothing but a screenshot can be asked for.
    """
    if not GUIDE_SHOTS.is_dir():
        abort(404)
    wanted = {p.name for p in GUIDE_SHOTS.glob("*.png")}
    if name not in wanted:
        abort(404)
    return send_from_directory(GUIDE_SHOTS, name, max_age=86400)


@app.route("/api/uls")
def api_uls():
    """Which of the FCC's license files this unit has read, and when."""
    return jsonify(uls.state())


@app.route("/api/uls/fetch", methods=["POST"])
def api_uls_fetch():
    """Fetch one of the FCC's files now, on a press - the amateur one is
    two hundred megabytes, so it is never fetched on a whim."""
    body = request.get_json(silent=True) or {}
    service = body.get("service") or ""
    if service not in uls.SERVICES:
        abort(400, "which file?")
    return jsonify({"state": uls.ensure(service, force=True), "uls": uls.state()})


def _locked(connection, **extra):
    """The one answer for "this needs the password", in the shape the page
    can act on.

    A 423 has to name whose account it is, because the page asks for that
    person's password where the work is rather than sending anybody off to
    find a menu. There used to be three of these and only one of them said
    so, which meant the same lock produced a prompt in one place and a
    refusal with a lecture in the other two.
    """
    payload = {"ok": False, "sealed": True, "locked": True,
               "user": connection.user_id,
               "name": db.get_profile(connection)["display_name"],
               "message": "Your password unlocks this."}
    payload.update(extra)
    return jsonify(payload), 423


@app.route("/api/settings", methods=["POST"])
def api_settings():
    body = request.get_json(force=True)
    connection = conn()
    if (db.is_sealed_account(connection) and not connection.data_key
            and any(k in body for k in db.SEALED_KEYS)):
        return _locked(connection)
    settings = db.get_profile(connection)["settings"]
    if "callsign" in body:
        settings = _adopt_license(connection, body["callsign"] or "", settings)
    if "gmrs_call" in body:
        settings = _adopt_gmrs(body["gmrs_call"] or "", settings)
    if "commercial_call" in body:
        settings = _adopt_commercial(body["commercial_call"] or "", settings)
    if "gmrs_covers" in body:
        # Only a licensee marks family, and only among the accounts here.
        here = {p["id"] for p in db.users(connection)} - {connection.user_id}
        wanted = {int(u) for u in (body["gmrs_covers"] or []) if str(u).isdigit()} & here
        if (settings.get("gmrs") or {}).get("found"):
            settings["gmrs_covers"] = sorted(wanted)
        else:
            settings.pop("gmrs_covers", None)
    if "units" in body:
        # Narrow on purpose - see elmer/units.py. This is how far away a thing
        # is, not a request to rename the 40 m band.
        settings["units"] = units.system(body["units"])["key"]
    if "license_class" in body:
        # Saying a class by hand is allowed and kept - a license outside the
        # US, an upgrade the published file has not caught up with, a club
        # station. What it cannot do is pass itself off as the record: it is
        # marked as the operator's word unless it agrees with what the FCC
        # has on file, and every screen that shows the class says which.
        #
        # A class somebody holds, though, or none - not every string the band
        # plan can be asked to draw. "Visiting under reciprocity" is a view of
        # the ceiling the FCC puts on a visitor, not a license anybody holds,
        # and a profile that recorded it as one would be saying something
        # untrue about that operator on every screen that shows a class.
        said = str(body["license_class"] or "")
        if said and said not in bandplan.CLASSES and said != bandplan.NO_LICENSE:
            abort(400, "that is not a license class")
        settings["license_class"] = said
        if said:
            settings.pop("license_class_cleared", None)
        record = (settings.get("license") or {})
        # Both spellings, through the one reader - see callsign.record_class.
        record_class = callsign.record_class(record)
        said = str(body["license_class"] or "").strip().title()
        if record_class and said == record_class.strip().title():
            settings.pop(callsign.SOURCE, None)     # this is the record's word
        else:
            # Somebody's own answer: either there is no record to check it
            # against, or there is one and it says something else. Marked
            # either way, and the mark is what tells a deliberate answer
            # from a value some other page left lying in the profile - see
            # the version 8 migration in db.py.
            settings[callsign.SOURCE] = callsign.OWN
    if "state" in body:
        settings["state"] = body["state"]
    if "station_antenna" in body:
        # The station's antenna, one record for the account, which the Lab,
        # the Band Plan, Tools and the station clock read and write
        # (patterns.station_record, elmer.js setStationAntenna).
        if body["station_antenna"] is None:
            settings.pop("station_antenna", None)
        else:
            record = patterns.station_record(body["station_antenna"])
            if record is None:
                abort(400, "station_antenna needs a kind this program knows")
            settings["station_antenna"] = record
    if "focus_band" in body:
        # The band this account is looking at, pressed on the Band Plan or
        # tapped on the station clock; each opens on the other's choice
        # (shackclock.set_focus).
        if not shackclock.set_focus(settings, body["focus_band"]):
            abort(400, "focus_band is one of the band plan's bands, like 20 m")
    if "commercial" in body:
        settings["commercial"] = bool(body["commercial"])
    if "print_cards" in body:
        # A card in a printout's spare space: off, ELMER's choice, or only
        # the ones picked. See pdfcard.py.
        mode = str(body["print_cards"] or "off")
        if mode not in pdfcard.MODES:
            abort(400, "print_cards is one of " + ", ".join(pdfcard.MODES))
        settings["print_cards"] = mode
    if "print_card_picks" in body:
        # Only ids that name a card; the list is the operator's, in their order.
        known = {c["id"] for c in trivia.every_card()}
        picks = [str(i) for i in (body["print_card_picks"] or []) if str(i) in known]
        settings["print_card_picks"] = list(dict.fromkeys(picks))
    if "clock24" in body:
        # The Local clock in the bar in 24-hour time; Zulu always is.
        settings["clock24"] = bool(body["clock24"])
    if "clock_local_first" in body:
        # The station clock with local time large and UTC beside it, for a
        # shack that lives by the kitchen clock. UTC is large when absent.
        settings["clock_local_first"] = bool(body["clock_local_first"])
    if "clock_night_hours" in body:
        # Night vision by the hours (shackclock.NIGHT_HOURS): one of its
        # choices, or "" for not by the hours.
        hours = body["clock_night_hours"] or ""
        if hours not in dict(shackclock.NIGHT_HOURS):
            abort(400, "clock_night_hours is one of the choices offered: " +
                  ", ".join(k or '""' for k, _ in shackclock.NIGHT_HOURS))
        settings["clock_night_hours"] = hours
    if "clock_night" in body:
        # The station clock in shades of red only, to keep the eyes' dark
        # adaptation in a shack at night.
        settings["clock_night"] = bool(body["clock_night"])
    if "clock_alert_tone" in body:
        # A neutral tone when an alert of the first two tiers first comes
        # (alerts.py), off unless switched on: sound is the operator's.
        settings["clock_alert_tone"] = bool(body["clock_alert_tone"])
    if "clock_cycle" in body:
        # The old single switch for the screens in turn, still taken: it
        # sets every one of them (shackclock.switches), and a screen's own
        # switch in the same save has the last word.
        settings["clock_cycle"] = bool(body["clock_cycle"])
        for key in shackclock.TURN_SCREENS:
            settings[key] = bool(body["clock_cycle"])
    for key in (shackclock.TURN_SCREENS + shackclock.PANELS + shackclock.ALERT_SOURCES + shackclock.MOVEMENT
                + shackclock.SHIFT):
        # The screens that take the map's place in turn, the panels that may
        # be left off, the alerts panel's own sources, the movement on the
        # radar and the clouds, and the layout moved against burn-in, one
        # switch each (shackclock.SWITCHES).
        if key in body:
            settings[key] = bool(body[key])
    if "clock_fetch" in body:
        # The station clock's pictures from outside (shackclock.FETCHED):
        # off unless switched on, with what each asks listed on the switch.
        settings["clock_fetch"] = bool(body["clock_fetch"])
    if "clock_band_spots" in body:
        # Spots per band on the station clock: beside each band, the stations
        # WSJT-X decoded here and the POTA activators on it. Off as it comes.
        settings["clock_band_spots"] = bool(body["clock_band_spots"])
    if "clock_drap" in body:
        # HF absorption (D-RAP) as a screen of the clock's, in turn, on a
        # plain map. Off as it comes: three kinds of "darker here" on one map
        # - night, the gray line, absorption - confused what each meant.
        settings["clock_drap"] = bool(body["clock_drap"])
    if "clock_nwr" in body:
        # The NOAA Weather Radio transmitter whose warnings the clock watches:
        # the one the operator's own radio is on. Empty is the nearest in
        # service (nwr.choose); anything not on NOAA's list is refused.
        call = str(body["clock_nwr"] or "").strip().upper()
        if call and not nwr.known(call):
            abort(400, "that is not a NOAA Weather Radio transmitter")
        settings["clock_nwr"] = call
    if "clock_eme" in body:
        # The moon for moonbounce on the station clock: its footprint on the
        # map and a panel of its own. Off unless asked; few operators bounce.
        settings["clock_eme"] = bool(body["clock_eme"])
    if "clock_centers" in body:
        # Where each of the clock's world maps is centered, and how near it
        # is drawn, moved there on the clock (Scott, 2026-12-06); null puts
        # every one back on the QTH, whole.
        if not shackclock.set_centers(settings, body["clock_centers"]):
            abort(400, "clock_centers is {screen: {lon, lat, zoom}}, a screen one of " + ", ".join(shackclock.WORLD_SCREENS))
    if "clock_eme_partner" in body:
        # A sked partner's grid square, for the windows both ends see the
        # moon. Blank clears it; anything else must be a grid.
        text = str(body["clock_eme_partner"] or "").strip()
        if not text:
            settings.pop("clock_eme_partner", None)
        else:
            grid = shackclock.partner_grid(text)
            if not grid:
                abort(400, "the sked partner is a grid square, like FN31 or FN31pr")
            settings["clock_eme_partner"] = grid
    if "rest_minutes" in body:
        # How long the unit's own screen sits quiet before the station clock
        # comes up over it; 0 is never. One of the choices the form offers.
        try:
            minutes = int(body["rest_minutes"])
        except (TypeError, ValueError):
            abort(400, "rest_minutes is a whole number of minutes")
        if minutes not in shackclock.REST_CHOICES:
            abort(400, "rest_minutes is one of " + ", ".join(str(m) for m in shackclock.REST_CHOICES))
        settings["rest_minutes"] = minutes
    if "announce" in body:
        # Whether the unit says its own name in code when it opens. Absent
        # means yes; a station that wants quiet says so once and is quiet.
        settings["announce"] = bool(body["announce"])
    if "shared" in body:
        # The unit's own answer, not this account's; None puts the question back.
        db.set_shared(connection, None if body["shared"] is None else bool(body["shared"]))
        log.info("unit marked %s", {None: "not asked", True: "shared", False: "one person's"}[db.shared(connection)])
    if any(k in body for k in ("supporter_key", "supporter_holder", "supporter_named")):
        # A supporter's key and whether to be named - see elmer/supporter.py.
        # Applied to the same dict as the rest, so a callsign changed in the
        # same save is kept.
        why = supporter.apply(settings, body.get("supporter_key"),
                              body.get("supporter_holder"), body.get("supporter_named"),
                              check=lambda k, h: supporter.verify(k, h, fetch=True))
        if why:
            return jsonify({"ok": False, "message": why}), 400
        link = cohort.bridge()
        if link is not None:
            rec = settings.get(supporter.SETTING) or {}
            link.supporter = rec.get("holder", "") if rec.get("named") else ""
    if "repeaterbook_token" in body:
        # The operator's own RepeaterBook token: theirs, on this unit, for
        # RepeaterBook and nobody else. Never logged - see repeaters.py.
        token = str(body["repeaterbook_token"] or "").strip()
        if token and not repeaters.token_looks_right(token):
            abort(400, "that does not look like a RepeaterBook token - they begin rbuapp_")
        if token and db.shared(connection) and not db.has_password(connection, connection.user_id):
            # On a shared unit an open account is anybody's, and a secret on
            # it is anybody's too. The lock comes first.
            return jsonify({"ok": False, "locked_wanted": True,
                            "message": "On a shared unit a token needs a password on the account first - "
                                       "set one from the account menu, then save the token."}), 403
        if token:
            settings["repeaterbook_token"] = token
        else:
            settings.pop("repeaterbook_token", None)
    if "state" in body:
        # Remembered with the QTH it was picked under; see _state_for_page.
        place = qth_for(connection, {"settings": settings})
        settings["state_for"] = (geocode.to_grid(place["lat"], place["lon"], 4)
                                 if place.get("lat") is not None else "")
    if "location" in body:
        place = body["location"] or {}
        if place.get("lat") is not None and place.get("lon") is not None:
            place.setdefault("grid", geocode.to_grid(place["lat"], place["lon"]))
        settings["location"] = place
        logs.remember_private(place.get("short"), place.get("name"))
        log.info("QTH set to %s (%s)", place.get("grid"), place.get("short") or "unnamed")
        # The coordinator's plan for wherever this is, fetched now while
        # there is a network so the band plan opens on it. Quiet if there
        # is no plan to read or no route out.
        _prefetch_regional(place)
    try:
        db.save_settings(connection, settings)
    except db.Locked:
        return _locked(connection)
    if settings.get("repeaterbook_token") and ("location" in body or "repeaterbook_token" in body):
        # The machines for wherever this is, under the operator's own token.
        _prefetch_repeaterbook(qth_for(connection, {"settings": settings}), settings["repeaterbook_token"])
    return jsonify({"ok": True, **db.public_profile(db.get_profile(connection))})


def _prefetch_repeaterbook(place, token):
    """RepeaterBook's list for the QTH's state, in the background, unless it
    was fetched within the month."""
    state = regional.state_for(place)
    if not state or repeaters.rb_fresh(state):
        return
    import threading

    def run():
        try:
            ok, message, count = repeaters.fetch_repeaterbook(state, token)
            (log.info if ok else log.warning)("repeaterbook: %s", message)
        except Exception as exc:                   # never at the page's expense
            log.debug("repeaterbook prefetch: %s", exc)
    threading.Thread(target=run, name="repeaterbook-prefetch", daemon=True).start()


@app.route("/api/repeaterbook/fetch", methods=["POST"])
def api_repeaterbook_fetch():
    """Fetch now, on the operator's press: the QTH's state, amateur and
    GMRS, under their own token. Answers in a sentence for the panel."""
    connection = conn()
    settings = db.get_profile(connection)["settings"]
    token = settings.get("repeaterbook_token")
    if not token:
        return jsonify({"ok": False, "message": "no RepeaterBook token saved for this account"}), 400
    place = qth_for(connection, {"settings": settings})
    state = regional.state_for(place)
    if not state:
        return jsonify({"ok": False, "message": "set a QTH in a US state first - RepeaterBook's export is by state"}), 400
    ok, message, count = repeaters.fetch_repeaterbook(state, token, force=True)
    (log.info if ok else log.warning)("repeaterbook: %s", message)
    return jsonify({"ok": ok, "message": message, "count": count, "state": state,
                    "credit": repeaters.RB_CREDIT})


# --------------------------------------------------------------------------
# DEVELOPMENT ONLY. Delete this block, elmer/devreset.py, and the Developer
# panel at the foot of tools.html to take it out. Nothing else refers to it.
# --------------------------------------------------------------------------

@app.route("/api/dev/reset")
def api_dev_reset_preview():
    """What a reset would take. Asked first, always."""
    if not _is_local(request.remote_addr):
        abort(403, "a reset can only be asked for from this machine")
    return jsonify(devreset.would_remove())


@app.route("/api/dev/reset", methods=["POST"])
def api_dev_reset():
    """Put this unit back to how a fresh clone finds it.

    Told twice on purpose. The caller has to send back the number of things
    the preview said would go, so a stale page that was opened before somebody
    fetched a day's worth of parks cannot quietly take them.
    """
    _local_json_or_403()
    body = request.get_json(silent=True) or {}
    preview = devreset.would_remove()
    if not preview.get("ok"):
        return jsonify(preview), 400
    if body.get("count") != preview.get("count"):
        return jsonify({"ok": False, "stale": True, "count": preview["count"],
                        "items": preview["items"],
                        "error": "what is here has changed since you looked - "
                                 "read it again before resetting"}), 409
    log.warning("dev reset asked for from %s - restarting to do it", request.remote_addr)
    # Not done here: this process holds the database and the log, and its
    # window holds the browser profile, so the clean would fail on every
    # one of them (and did, on Windows). Marked, and done on the way back up.
    asked = devreset.request()
    if not asked.get("ok"):
        return jsonify(asked), 400
    request_restart()
    return jsonify({"ok": True, "restarting": True, "count": preview["count"]})


# ------------------------------------------------------ end development only


@app.route("/api/quit", methods=["POST"])
def api_quit():
    """Stop the server, for the Exit button in kiosk mode.

    Three things have to hold: the server was started with --kiosk, the request
    came from this machine, and it carries the token minted at startup.  The
    server binds every interface by default, so without those checks anyone on
    the network could turn the study session off.
    """
    if not (app.config["KIOSK"] or app.config.get("WINDOW")):
        abort(404)
    if not _is_local(request.remote_addr):
        log.warning("quit refused: request from %s", request.remote_addr)
        abort(403)
    expected = app.config["KIOSK_TOKEN"] or ""
    supplied = (request.get_json(silent=True) or {}).get("token", "")
    if not expected or not hmac.compare_digest(str(supplied), expected):
        log.warning("quit refused: bad token")
        abort(403)

    log.info("quit requested from the %s", "kiosk browser" if app.config["KIOSK"] else "ELMER window")
    # Answer first, then interrupt the main thread: ./elmer.py closes the
    # browser and exits from there, so the shutdown path is the same one
    # Ctrl+C already takes.
    threading.Timer(0.3, lambda: host.stop_main_thread(
        app.config.get("PORT"))).start()
    return jsonify({"ok": True})


# --------------------------------------------------------------------------
# who is playing
# --------------------------------------------------------------------------
# Switching user is a choice, not a sign-in: there is nothing here worth
# protecting and a password on a family appliance is a barrier to the eight
# year old, not to anyone else.  Removing somebody is the exception - that
# destroys their work, so it has to be done at the unit itself.

def _user_block(connection):
    current = db.get_profile(connection)
    return {"users": [{"id": u["id"], "name": u["name"],
                       "callsign": u["callsign"], "licensed": u["licensed"],
                       "standing": u.get("standing"),
                       # Where the status came from. What a paper says is
                       # its owner's, so everybody else sees only the marks.
                       "evidence": u["evidence"] if u["id"] == current["id"] else papers.public(u["evidence"]),
                       "display_name": u["display_name"],
                       # Whether an account is locked, never anything about
                       # what it is locked with.
                       "locked": u["locked"],
                       "last_seen": u["last_seen"]}
                      for u in db.users(connection)],
            "current": current["id"],
            "display_name": current["display_name"],
            "locked": db.has_password(connection, current["id"]),
            "moderator": db.has_moderator(connection),
            "shared": db.shared(connection),
            # The seal: on, and whether this browser holds the key. What is
            # sealed is named so a page can say "unlock to see your QTH".
            "sealed": bool(current.get("sealed")),
            "recoverable": bool(current.get("recoverable")),
            "unlocked": bool(connection.data_key),
            "sealed_fields": list(current["settings"].get("sealed_fields") or []),
            # Offered once, when the unit stops being one person's. Computed
            # from this account alone, so it reveals nothing about anybody
            # else's - see the note in db.py.
            "offer_password": db.should_offer_password(connection,
                                                       current["id"]),
            "local": _is_local(request.remote_addr)}


def _with_user_cookie(payload, user_id, remember=False):
    """Answer, and remember on this browser who that was.

    `remember` is the operator saying this machine is theirs: the choice
    outlives the window rather than ending with it. The key to any sealed
    data is not kept that way and never will be - it lives in this process
    and dies with it - so a remembered station still asks for the password
    the first time it needs to read something sealed, once, where it needs
    it. Who you are is a convenience; what is sealed is a secret.
    """
    response = jsonify(payload)
    if remember:
        response.set_cookie(USER_COOKIE, str(user_id), max_age=COOKIE_YEARS, samesite="Lax")
    else:
        # Until the window closes or they sign out, which is what being
        # logged in means on a unit other people also use.
        response.set_cookie(USER_COOKIE, str(user_id), samesite="Lax")
    return response


@app.route("/api/users")
def api_users():
    return jsonify(_user_block(conn()))


@app.route("/api/users/switch", methods=["POST"])
def api_users_switch():
    """Become another user on this unit.

    An account with a password is not a name on a list any more: answering
    questions as somebody else quietly corrupts the one record they came here
    to build, and picking their name out of a menu should not be enough to do
    that.
    """
    connection = conn()
    body = request.get_json(silent=True) or {}
    try:
        wanted = int(body.get("id"))
    except (TypeError, ValueError):
        abort(400)
    if not db.user_exists(connection, wanted):
        abort(404)
    password = body.get("password") or ""
    if not db.may_alter(connection, wanted, password):
        log.info("switch to user %s refused: wrong or missing password", wanted)
        return jsonify({"ok": False, "locked": True,
                        "message": "that account has a password"}), 403
    # The password that opens the account opens the seal: the key comes out
    # for this browser's session. An account locked before the seal existed
    # is sealed now, at sign-in, and told its recovery code once.
    key, recovery = None, None
    if db.has_password(connection, wanted) and db.check_password(connection, wanted, password):
        key = db.data_key_for(connection, wanted, password)
        if key is None and not db.is_sealed_account(connection, wanted):
            key, recovery = db.seal_account(connection, wanted, password)
            log.info("account %s sealed at sign-in", wanted)
    connection.user_id = wanted
    connection.data_key = key
    payload = _user_block(connection)
    if recovery:
        payload["recovery"] = recovery
    return _open_session(_with_user_cookie(payload, wanted, bool(body.get("remember"))),
                         wanted, key)


@app.route("/api/users/add", methods=["POST"])
def api_users_add():
    """Somebody new on the unit - after two questions the unit has to
    settle first, and settles here rather than in the page, so no client
    can skip them.

    The first time a second account is about to be made, the unit is asked
    whether it is shared; the answer is kept. On a shared unit the account
    at the controls is asked to lock itself before the new one exists. That
    is the one moment its owner is certainly the one at the controls: an
    open account can be switched into by anyone and given a password by
    anyone, and the person who did that first would own it. "Leave mine
    open" is a real answer and is not asked again.
    """
    connection = conn()
    body = request.get_json(silent=True) or {}
    count = len(db.users(connection))
    shared = db.shared(connection)
    if count == 1 and shared is None:
        if "shared" not in body:
            return jsonify({"ok": False, "ask": "shared",
                            "message": "Is this unit shared? Say so first."}), 409
        shared = bool(body["shared"])
        db.set_shared(connection, shared)
        log.info("unit marked %s", "shared" if shared else "one person's")
    if (shared and not db.has_password(connection, connection.user_id)
            and not db.password_offered(connection, connection.user_id)):
        if not body.get("leave_open"):
            return jsonify({"ok": False, "ask": "password",
                            "message": "Put a password on your own account first, or say to leave it open."}), 409
        db.mark_password_offered(connection, connection.user_id)
    try:
        profile = db.add_user(connection, body.get("name", ""),
                              body.get("callsign", ""))
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    connection.user_id = profile["id"]
    # A callsign given up front is worth resolving straight away: it is what
    # decides whether ELMER calls them by it.
    if profile["callsign"]:
        _adopt_license(connection, profile["callsign"])
    log.info("new user on the unit: %s", profile["display_name"])
    return _with_user_cookie(_user_block(connection), profile["id"])


@app.route("/api/users/rename", methods=["POST"])
def api_users_rename():
    """Rename an account. Its own password, or the moderator's, opens it."""
    connection = conn()
    body = request.get_json(silent=True) or {}
    # Renaming defaults to whoever you currently are, as it always did; an
    # explicit id is for renaming somebody else, which needs their password.
    target = body.get("id")
    try:
        target = int(target) if target is not None else connection.user_id
    except (TypeError, ValueError):
        abort(400)
    if not db.user_exists(connection, target):
        abort(404)
    if not db.may_alter(connection, target, body.get("password") or ""):
        return jsonify({"ok": False, "locked": True,
                        "message": "that account has a password"}), 403
    try:
        db.rename_user(connection, target, body.get("name", ""))
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    return jsonify(_user_block(connection))


@app.route("/api/users/remove", methods=["POST"])
def api_users_remove():
    connection = conn()
    if not _is_local(request.remote_addr):
        log.warning("remove user refused: request from %s", request.remote_addr)
        return jsonify({"ok": False, "message":
                        "removing somebody has to be done at the unit itself"}), 403
    body = request.get_json(silent=True) or {}
    try:
        wanted = int(body.get("id"))
    except (TypeError, ValueError):
        abort(400)
    if not db.user_exists(connection, wanted):
        abort(404)
    if not db.may_alter(connection, wanted, body.get("password") or ""):
        log.warning("remove user %s refused: wrong or missing password", wanted)
        return jsonify({"ok": False, "locked": True,
                        "message": "that account has a password"}), 403
    name = db.get_user(connection, wanted)["display_name"]
    try:
        db.remove_user(connection, wanted)
        papers.remove_all(wanted)
        awards.remove_all(wanted)
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 409
    log.info("removed %s and everything of theirs", name)
    if connection.user_id == wanted:
        connection.user_id = db.first_user_id(connection)
    return _with_user_cookie(_user_block(connection), connection.user_id)


@app.route("/api/scoreboard")
def api_scoreboard():
    """Everyone on the unit, side by side.

    Read from each user's cached standings rather than recomputed: the point is
    a glance at who is doing what, and it should not cost six exam simulations
    per person to draw.
    """
    connection = conn()
    was, board = connection.user_id, []
    week = (datetime.now() - timedelta(days=7)).date().isoformat()
    try:
        for user in db.users(connection):
            connection.user_id = user["id"]
            standings = list((db.kv_get(connection, "standings", {}) or {}).values())
            tracks = ranks.overall(standings) if standings else {}
            counts = connection.execute(
                "SELECT COUNT(*) AS total, "
                "COALESCE(SUM(correct), 0) AS right_ FROM answer_log "
                "WHERE user_id = ?", (user["id"],)).fetchone()
            recent = connection.execute(
                "SELECT COUNT(*) c FROM answer_log WHERE user_id = ? AND day >= ?",
                (user["id"], week)).fetchone()["c"]
            board.append({
                "id": user["id"],
                "name": user["display_name"],
                "licensed": user["licensed"],
                "standing": user.get("standing"),
                "evidence": papers.public(user["evidence"]),
                "titles": {k: t["title"] for k, t in tracks.items()},
                "xp": user["xp"],
                "streak": user["streak_days"],
                "best_streak": user["best_streak"],
                "answered": counts["total"] or 0,
                "accuracy": (counts["right_"] / counts["total"]) if counts["total"] else 0.0,
                "week": recent,
                "last_seen": user["last_seen"],
                "is_you": user["id"] == was,
            })
    finally:
        connection.user_id = was
    board.sort(key=lambda r: (-r["week"], -r["xp"]))
    return jsonify({"board": board})


# --------------------------------------------------------------------------
# updates
# --------------------------------------------------------------------------
# These are gated on the request coming from this machine, and on a JSON
# content type.  Loopback keeps the network out; insisting on JSON keeps a
# page on some other site out, since a cross-origin form post cannot set that
# header without a preflight the browser will refuse.  There is no token here
# because unlike /api/quit these are wanted outside kiosk mode too, where no
# token is ever minted.

def _local_json_or_403():
    if not _is_local(request.remote_addr):
        log.warning("update refused: request from %s", request.remote_addr)
        abort(403)
    if not request.is_json:
        abort(415)


def _update_payload(status):
    """What the dashboard needs, in one object."""
    connection = conn()
    from . import credits
    named = credits.supporters()
    local = _is_local(request.remote_addr)
    # The last --kiosk launch, when it failed: one line on the dashboard with
    # "Report this" beside it. Local screen only, like the report itself.
    kiosk_failed = install_failed = None
    if local:
        from . import installreport, kiosk
        got = kiosk.failed()
        if got:
            kiosk_failed = {"verdict": got.get("verdict"), "at": got.get("at")}
        # The last run of install.sh, when it stopped and nobody has sent or
        # put away its report: the step and where to look, with "Report this".
        got = installreport.failed()
        if got:
            install_failed = {"step": got.get("step"), "at": got.get("at"), "hint": got.get("hint")}
    return {
        "kiosk_failed": kiosk_failed,
        "install_failed": install_failed,
        "policy": update.policy(connection),
        "policies": list(update.POLICIES),
        "state": update.state(),
        "status": status,
        "blocked": update.blocked(status),
        "local": local,
        # the people who have thanked the developer with a coffee, under the build
        "supporters": named,
        "supporter_words": credits.words(named),
        "last_run": _last_update_run(),
    }


def _last_update_run():
    """The screen's last update job, while it has something to say: a
    package still waiting for somebody, or an update finished in the last
    ten minutes. Older than that it is history, and the log has it."""
    job = upgrade.progress()
    if not job:
        return None
    if job.get("running") or job.get("still_needed"):
        return job
    try:
        ended = datetime.fromisoformat(str(job.get("finished")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return job if (datetime.now(timezone.utc) - ended).total_seconds() < 600 else None


@app.route("/api/coffee")
def api_coffee():
    """The dashboard's card, if there is one today: thanks to a supporter,
    or the offer of a coffee to somebody who has used ELMER for a while.
    See elmer/supporter.py for when each is shown."""
    return jsonify(supporter.card(conn()))


@app.route("/api/coffee/shown", methods=["POST"])
def api_coffee_shown():
    body = request.get_json(silent=True) or {}
    kind = str(body.get("kind") or "")
    if kind not in ("coffee", "thanks"):
        abort(400, "which card?")
    supporter.shown(conn(), kind)
    return jsonify({"ok": True})


@app.route("/api/install-report/dismiss", methods=["POST"])
def api_install_report_dismiss():
    """Put away the dashboard's line about a stopped install, unsent."""
    _local_json_or_403()
    from . import installreport
    installreport.dismiss()
    return jsonify({"ok": True})


@app.route("/api/report", methods=["POST"])
def api_report():
    """Write a problem report somebody can read, then decide to send.

    A report can carry the station's identity if asked for, so it is written
    only for a browser on this machine - a phone on the LAN can look at ELMER
    but cannot make it write one.
    """
    if not _is_local(request.remote_addr):
        log.warning("report refused: request from %s", request.remote_addr)
        abort(403)
    body = request.get_json(silent=True) or {}
    include = body.get("station") is True
    said = str(body.get("said") or "")[:bugreport.SAID_MOST]
    kind = bugreport.kind_of(body.get("kind"))
    # A send names the report the page just wrote, when nothing on the page
    # has changed since: that file is what the operator read, and it is sent
    # as it stands. Building it again cost the whole self-check a second
    # time - three to six seconds on a unit - to send the same text.
    written = bugreport.locate(body.get("report")) if body.get("send") else None
    if written is not None and written.name.startswith("elmer-report-"):
        try:
            path, redacted, text = written, not include, written.read_text(encoding="utf-8")
            log.info("%s sent as written, %s", bugreport.KINDS[kind], path.name)
        except OSError as exc:
            log.warning("report %s could not be read to send; writing it again: %s", written.name, exc)
            written = None
    else:
        written = None
    if written is None:
        path, redacted, text = bugreport.write(conn(), include_station=include, said=said, kind=kind)
        log.info("%s written to %s (%s%s)", bugreport.KINDS[kind], path.name,
                 "redacted" if redacted else "with station detail",
                 ", with the operator's account" if said.strip() else "")
    out = {"path": str(path), "redacted": redacted, "text": text,
           "contact": mail.CONTACT, "contact_name": mail.CONTACT_NAME, "way": wayhome.way(),
           # Where to open it and where to save it from - a path on a kiosk
           # with no file manager is a fact, not a thing anybody can press.
           "view": url_for("report_file", name=path.name),
           "download": url_for("report_file", name=path.name, save=1)}
    # Sent only when asked, after it was written - the file is the thing
    # the operator can read, and the press is the operator's decision. The
    # subject leads with their words, so an inbox reads "the band plan tab
    # went blank" rather than a build hash.
    if body.get("send"):
        stamp = bugreport.build_stamp().get("commit") or "unknown"
        head = bugreport.headline(said)
        label = bugreport.KINDS[kind]
        subject = (f"{label} - {head} - build {stamp}" if head
                   else f"{label} - build {stamp} - {time.strftime('%Y-%m-%d')}")
        ok, detail = wayhome.deliver(subject, text, kind=kind)
        out["sent"], out["detail"] = ok, detail
        # A problem report carries a stopped install while it is unanswered
        # (bugreport.build), so one that went has answered it.
        if ok and kind == "problem":
            from . import installreport
            if installreport.failed():
                installreport.mark_sent()
    return jsonify(out)


@app.route("/report/<name>")
def report_file(name):
    """One report, in the browser: readable, printable, savable by hand.

    For the person whose unit has no way home, or whose way home just
    refused - the page says "written to data/elmer-report-....txt" and on a
    kiosk with no terminal and no file manager that sentence is the end of
    the road. This is the link beside it. Local screen only, like writing
    one, and only by the names this program gives its own reports.
    """
    if not _is_local(request.remote_addr):
        abort(403)
    path = bugreport.locate(name)
    if path is None:
        abort(404, "no such report")
    how = "attachment" if request.args.get("save") == "1" else "inline"
    return Response(path.read_text(errors="replace"),
                    mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'{how}; filename="{name}"'})


# ------------------------------------------------------------ mail home
# The unit's outgoing mail, and the weekly field report. Local screen only,
# like the report: a password is typed here and the switch is the operator's.
# The settings are the mail door's; the page is told which door is open
# (wayhome.way()), because with the drop deployed most units never set these.

@app.route("/api/mail")
def api_mail():
    """Where reports go from this unit. It took mail-server settings once;
    reports go by the drop now, and nothing here is set - see mail.py."""
    if not _is_local(request.remote_addr):
        abort(403)
    return jsonify({"contact": mail.CONTACT, "contact_name": mail.CONTACT_NAME,
                    "way": wayhome.way(), "old_settings": bool(mail.old_settings())})


@app.route("/api/mail/test", methods=["POST"])
def api_mail_test():
    if not _is_local(request.remote_addr):
        abort(403)
    # Tests the door reports actually leave by, whichever it is.
    ok, detail = wayhome.test()
    return jsonify({"sent": ok, "detail": detail, "to": mail.CONTACT_NAME})


@app.route("/api/fieldreport", methods=["GET", "POST"])
def api_fieldreport():
    """The weekly card home: the switch, the last one written, or one now."""
    if not _is_local(request.remote_addr):
        abort(403)
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        if "opt_in" in body:
            fieldreport.set_opt_in(body["opt_in"])
        if body.get("preview"):
            path, text = fieldreport.write(conn())
            return jsonify({"settings": fieldreport.settings(), "what": fieldreport.WHAT_IT_SENDS,
                            "latest": {"path": str(path), "text": text}, "way": wayhome.way()})
        if body.get("send"):
            result = fieldreport.send_now(conn(), reason="pressed")
            return jsonify({"settings": fieldreport.settings(), "what": fieldreport.WHAT_IT_SENDS,
                            "result": result, "latest": fieldreport.latest(), "way": wayhome.way()})
    return jsonify({"settings": fieldreport.settings(), "what": fieldreport.WHAT_IT_SENDS,
                    "latest": fieldreport.latest(), "way": wayhome.way(), "contact": mail.CONTACT})


@app.route("/api/log")
def api_log():
    """The tail of this unit's log, for the screen in front of it.

    A kiosk has no terminal. When something has gone wrong the page says
    "the details are in data/elmer.log", and this is how the person at the
    screen reads them without one. Local requests only, like the report,
    because the log carries addresses and callsigns; `level` narrows it to
    the lines worth reading - warnings and errors - and `ref` finds one
    fault by its reference.
    """
    if not _is_local(request.remote_addr):
        abort(403)
    try:
        lines = max(20, min(2000, int(request.args.get("lines") or 300)))
    except ValueError:
        lines = 300
    level = (request.args.get("level") or "").upper()
    ref = (request.args.get("ref") or "").strip()[:12]
    tail = bugreport._tail(bugreport.LOG, lines)
    if ref:
        # The traceback follows its header line without a timestamp, so
        # take the header and everything up to the next stamped line.
        out, taking = [], False
        for ln in tail:
            stamped = len(ln) > 19 and ln[4] == "-" and ln[10] == " "
            if ref in ln:
                taking = True
            elif stamped and taking:
                taking = False
            if taking:
                out.append(ln)
        tail = out
    elif level in ("WARNING", "ERROR"):
        want = (" WARNING ", " ERROR ") if level == "WARNING" else (" ERROR ",)
        tail = [ln for ln in tail if any(w in ln for w in want) or "UNHANDLED" in ln]
    return jsonify({"path": str(bugreport.LOG), "lines": tail,
                    "level": level or "ALL", "ref": ref})


@app.route("/api/update")
def api_update():
    """The cached answer.  Deliberately does not touch the network."""
    return jsonify(_update_payload(update.cached()))


@app.route("/api/update/check", methods=["POST"])
def api_update_check():
    _local_json_or_403()
    # An explicit press means now, but a page that reloads in a loop should
    # not become a fetch in a loop.
    return jsonify(_update_payload(update.check(max_age=20)))


@app.route("/api/update/policy", methods=["POST"])
def api_update_policy():
    _local_json_or_403()
    wanted = (request.get_json(silent=True) or {}).get("policy")
    try:
        update.set_policy(conn(), wanted)
    except ValueError:
        abort(400)
    return jsonify(_update_payload(update.cached()))


@app.route("/api/update/apply", methods=["POST"])
def api_update_apply():
    """Start the update job (see upgrade.py): fetch, put in place, check and
    install what the new version needs, restart. The page follows it on
    /api/update/progress. Refused at once, with the reason, when it cannot
    start - local edits, an update already running."""
    _local_json_or_403()
    ok, message = upgrade.start(request_restart)
    if not ok:
        return jsonify({"ok": False, "message": message}), 409
    return jsonify({"ok": True, "message": message, "progress": upgrade.progress()})


@app.route("/api/update/progress")
def api_update_progress():
    """How far the update job has got: its steps, each with its state and a
    few words, and the fraction of them over. Read-only."""
    return jsonify({"ok": True, "progress": upgrade.progress()})


def request_restart():
    """Come back on the new code, the same way the Exit button stops.

    Answering first and interrupting afterwards keeps one shutdown path rather
    than two: ./elmer.py decides on the way out whether it is stopping or
    starting again.
    """
    app.config["RESTART"] = True
    threading.Timer(0.4, lambda: host.stop_main_thread(
        app.config.get("PORT"))).start()


@app.template_filter("pct")
def _pct(value):
    return f"{100 * (value or 0):.0f}%"


@app.template_filter("fill")
def _fill(value):
    """Meter color band: red below 50%, amber to 80%, green above."""
    value = value or 0
    return "fill-high" if value >= 0.80 else "fill-mid" if value >= 0.50 else "fill-low"


@app.template_filter("width")
def _width(value):
    return f"{100 * max(0.0, min(1.0, value or 0)):.1f}%"
