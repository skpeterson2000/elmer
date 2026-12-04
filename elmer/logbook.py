"""The station log: every contact, the operator's own, and the activation it
was made from.

A park or a summit is not activated by being there. It is activated by a
log, and the log is what goes wrong: the tenth contact was made at 7:02 in
the evening Central and is therefore tomorrow's first, two of the ten were
the same station on the same band, the reference typed into the upload was
the next park along. Every one of those is plain once the contacts are in
one place with the clock beside them, and none of them is plain from a
notebook on the tailgate. So this keeps the contacts, counts them the way
the program will count them, and writes the file the program wants.

**Whose log.** Each account keeps its own. The tables carry the account's
id the way every other personal table does, so whoever is signed in at the
unit, or on the phone talking to it, sees their own contacts and nobody
else's. The log is not sealed under a password, as the study record is
not: the WSJT-X listener has to write to it with nobody signed in, and
every POTA and SOTA activation is published by the programs anyway.

**What counts.** The programs' own thresholds, from activations.py, which
quotes them: POTA wants ten contacts in one UTC day, and its rules make a
contact unique on the call, the band, the mode, the UTC day and the park at
the other end - so the same station counts again on another band, another
mode, or from another park. SOTA wants four different stations for the
summit's points. A duplicate is logged, because it happened, and marked,
and not counted. The count is the program's printed line, not a quota of
ELMER's.

**What it writes.** An ADIF file per park, the way POTA's uploader takes
them, and SOTA's own CSV. Uploading is the operator's, on the programs'
own sites: ELMER holds no login to either.
"""
import re
from datetime import datetime, timedelta, timezone

from . import bandplan

# The programs' thresholds, the same numbers activations.py quotes and
# tests/test_activations.py pins to the documents.
POTA_NEEDS = 10
SOTA_NEEDS = 4

# A callsign as it is worked: a prefix or a suffix may ride on it (VE3/K1ABC,
# K1ABC/P, K1ABC/QRP), and it has to have a digit and a letter in it.
CALL_LOOSE = re.compile(r"^(?=.*[0-9])(?=.*[A-Z])[A-Z0-9/]{3,16}$")
POTA_REF = re.compile(r"^[A-Z0-9]{1,4}-\d{4,5}$")
SOTA_REF = re.compile(r"^[A-Z0-9]{1,4}/[A-Z]{2}-\d{3}$")
GRID = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2})?$", re.I)

# The modes a portable station is usually in, and what each is to the
# programs and to ADIF. POTA counts a station once per band per kind of mode
# - CW, phone, data - so the kind is what a duplicate is judged on.
MODES = {
    "SSB":   {"kind": "phone", "adif": ("SSB", ""),    "rst": "59"},
    "FM":    {"kind": "phone", "adif": ("FM", ""),     "rst": "59"},
    "AM":    {"kind": "phone", "adif": ("AM", ""),     "rst": "59"},
    "CW":    {"kind": "cw",    "adif": ("CW", ""),     "rst": "599"},
    "FT8":   {"kind": "data",  "adif": ("FT8", ""),    "rst": ""},
    "FT4":   {"kind": "data",  "adif": ("MFSK", "FT4"), "rst": ""},
    "JS8":   {"kind": "data",  "adif": ("MFSK", "JS8"), "rst": ""},
    "RTTY":  {"kind": "data",  "adif": ("RTTY", ""),   "rst": "599"},
    "PSK31": {"kind": "data",  "adif": ("PSK", "PSK31"), "rst": "599"},
    "OLIVIA": {"kind": "data", "adif": ("OLIVIA", ""), "rst": ""},
}
MODE_ORDER = ("SSB", "CW", "FT8", "FT4", "FM", "AM", "RTTY", "PSK31", "JS8", "OLIVIA")

# ADIF names its bands without the space the band plan puts in them.
EXTRA_BANDS = {"2200 m": (0.1357, 0.1378), "630 m": (0.472, 0.479)}

# SOTA's CSV names a band by a frequency in MHz rather than by its
# wavelength: the dial frequency when the log has it ("14.285MHz"), and
# otherwise the database's own list - 1.8MHz to 1240MHz - for the bands on
# it, and the bottom of the band for the few that are not.
SOTA_BAND = {"160m": "1.8MHz", "80m": "3.5MHz", "60m": "5MHz", "40m": "7MHz", "30m": "10MHz",
             "20m": "14MHz", "17m": "18MHz", "15m": "21MHz", "12m": "24MHz", "10m": "28MHz",
             "6m": "50MHz", "2m": "144MHz", "70cm": "432MHz", "23cm": "1240MHz",
             "2200m": "0.136MHz", "630m": "0.472MHz", "4m": "70MHz", "1.25m": "222MHz", "33cm": "902MHz"}
# The modes the SOTA database takes.
SOTA_MODES = {"CW": "CW", "SSB": "SSB", "FM": "FM", "AM": "AM"}

# How long before 0000 UTC the page starts to say the day is ending. An hour
# is enough to make the last few contacts or to know they will be tomorrow's.
CLOSING_MINUTES = 60


class Refused(ValueError):
    """A contact or an activation the log will not take, with the reason in
    words for the person at the screen."""


# --------------------------------------------------------------------------
# reading what was typed
# --------------------------------------------------------------------------

def clean_call(text):
    """A callsign as the log keeps it: upper case, no spaces, no slashes at
    the ends. None when it is not one."""
    call = re.sub(r"\s+", "", str(text or "")).upper().strip("/")
    if not call or len(call) > 16 or not CALL_LOOSE.match(call):
        return None
    return call


def base_call(call):
    """The part of a callsign that names the station: K1ABC from VE3/K1ABC/P.
    The longest piece with a digit and a letter in it."""
    parts = [p for p in (call or "").split("/") if p]
    named = [p for p in parts if re.search(r"\d", p) and re.search(r"[A-Z]", p) and len(p) >= 3]
    return max(named, key=len) if named else (call or "")


def clean_refs(text, program=None):
    """References typed as "US-1234, US-5678" or "w0d/bb-001": a list, upper
    case, each checked against its program's shape. Raises Refused for one
    that is neither."""
    out = []
    for piece in re.split(r"[\s,;]+", str(text or "").upper()):
        if not piece:
            continue
        if POTA_REF.match(piece):
            kind = "pota"
        elif SOTA_REF.match(piece):
            kind = "sota"
        else:
            raise Refused(f"{piece} is not a park or a summit reference - a park looks like US-1234 "
                          f"and a summit like W0D/BB-001")
        if program and kind != program:
            raise Refused(f"{piece} is a {'park' if kind == 'pota' else 'summit'}, and this is a "
                          f"{'POTA' if program == 'pota' else 'SOTA'} activation")
        if piece not in out:
            out.append(piece)
    return out


def program_of(ref):
    if POTA_REF.match(ref or ""):
        return "pota"
    if SOTA_REF.match(ref or ""):
        return "sota"
    return None


def band_for(khz):
    """The ADIF band for a frequency in kHz - "20m", "70cm" - or None."""
    try:
        mhz = float(khz) / 1000.0
    except (TypeError, ValueError):
        return None
    band = bandplan.band_at(mhz)
    if band:
        return band["name"].replace(" ", "")
    for name, (lo, hi) in EXTRA_BANDS.items():
        if lo <= mhz <= hi:
            return name.replace(" ", "")
    return None


def bands():
    """Every band the log offers, lowest first, as ADIF names them."""
    names = [name.replace(" ", "") for name in EXTRA_BANDS]
    names += [b["name"].replace(" ", "") for b in sorted(bandplan.BANDS, key=lambda b: b["low"])]
    seen, out = set(), []
    for name in names:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return out


def band_edges():
    """Each band's name and edges in MHz, for the page to follow a typed
    frequency with - from the band plan, so there is one list."""
    out = [(name.replace(" ", ""), lo, hi) for name, (lo, hi) in EXTRA_BANDS.items()]
    out += [(b["name"].replace(" ", ""), b["low"], b["high"]) for b in sorted(bandplan.BANDS, key=lambda b: b["low"])]
    return out


def mode_kind(mode):
    return (MODES.get((mode or "").upper()) or {}).get("kind", "data")


def default_rst(mode):
    return (MODES.get((mode or "").upper()) or {}).get("rst", "")


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(when):
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text):
    """A stored or typed UTC time back to a datetime. Accepts the stored
    form, an ISO string with or without the Z, and "YYYY-MM-DD HHMM"."""
    text = str(text or "").strip()
    if not text:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}):?(\d{2})(?::?(\d{2}))?Z?$", text)
    if not m:
        return None
    try:
        return datetime(*map(int, m.group(1).split("-")), int(m.group(2)), int(m.group(3)),
                        int(m.group(4) or 0), tzinfo=timezone.utc)
    except ValueError:
        return None


def when_from(date_text, time_text, now=None):
    """The moment a contact was made, from what the form sent: nothing means
    now; a time alone means that time today, UTC; a date and a time mean
    that. Raises Refused for something that is not a time."""
    now = now or utc_now()
    date_text, time_text = str(date_text or "").strip(), re.sub(r"[^0-9]", "", str(time_text or ""))
    if not date_text and not time_text:
        return now
    day = now.date()
    if date_text:
        try:
            day = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            raise Refused("the date has to be written YYYY-MM-DD")
    if not time_text:
        raise Refused("a date needs a UTC time beside it, like 1432")
    if len(time_text) not in (3, 4):
        raise Refused("the time is four figures of UTC, like 1432")
    hh, mm = int(time_text[:-2]), int(time_text[-2:])
    if hh > 23 or mm > 59:
        raise Refused("the time is four figures of UTC, 0000 to 2359")
    when = datetime(day.year, day.month, day.day, hh, mm, tzinfo=timezone.utc)
    if when > now + timedelta(minutes=5):
        raise Refused("that time is still to come - the log takes UTC, which is ahead of local time "
                      "in the Americas")
    return when


# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------

def _activation_row(row):
    if row is None:
        return None
    out = dict(row)
    out["refs"] = [r for r in (out.get("refs") or "").split(",") if r]
    return out


def _qso_row(row):
    out = dict(row)
    out["their_refs"] = [r for r in (out.get("their_refs") or "").split(",") if r]
    return out


def current(conn):
    """This account's open activation, or None."""
    row = conn.execute("SELECT * FROM activation WHERE user_id = ? AND ended IS NULL "
                       "ORDER BY id DESC LIMIT 1", (conn.user_id,)).fetchone()
    return _activation_row(row)


def get_activation(conn, activation_id):
    row = conn.execute("SELECT * FROM activation WHERE id = ? AND user_id = ?",
                       (activation_id, conn.user_id)).fetchone()
    return _activation_row(row)


# An activation with no program: operating away from home - a Field Day
# site, the jeep, a cabin - for its own sake. Its contacts carry the call and
# grid signed there; nothing is counted toward anything (Scott, 2026-12-03:
# some operators make contact to make contact). At home nothing is started.
NONE = "none"
PROGRAMS = (NONE, "pota", "sota")


def start(conn, program, refs, my_call, my_grid="", note="", now=None):
    """Begin an activation, or a session away with no program, ending any
    this account still had open. Returns it. A session's `note` is its
    label - "Field Day", "the jeep at Lake Itasca" - and it has no refs."""
    program = (program or "").lower()
    if program not in PROGRAMS:
        raise Refused("an activation is POTA or SOTA, or none at all")
    if program == NONE:
        refs = []
        note = re.sub(r"\s+", " ", str(note or "")).strip()[:60]
    else:
        refs = clean_refs(",".join(refs) if isinstance(refs, list) else refs, program)
        if not refs:
            raise Refused("which park or summit? A park looks like US-1234 and a summit like W0D/BB-001")
    if program == "sota" and len(refs) > 1:
        raise Refused("a SOTA activation is one summit")
    call = clean_call(my_call)
    if not call:
        raise Refused("the callsign you are signing, so the log knows whose contacts these are")
    grid = (my_grid or "").strip()
    if grid and not GRID.match(grid):
        raise Refused(f"{grid} is not a grid square")
    now = now or utc_now()
    stamp = _stamp(now)
    conn.execute("UPDATE activation SET ended = ? WHERE user_id = ? AND ended IS NULL",
                 (stamp, conn.user_id))
    cur = conn.execute(
        "INSERT INTO activation (user_id, program, refs, my_call, my_grid, started, note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (conn.user_id, program, ",".join(refs), call, grid.upper()[:4] + grid[4:6].lower(), stamp,
         str(note or "")[:400]))
    conn.commit()
    return get_activation(conn, cur.lastrowid)


def finish(conn, activation_id=None, now=None):
    """End an activation: this one, or whichever is open."""
    act = get_activation(conn, activation_id) if activation_id else current(conn)
    if not act:
        return None
    if not act["ended"]:
        conn.execute("UPDATE activation SET ended = ? WHERE id = ? AND user_id = ?",
                     (_stamp(now or utc_now()), act["id"], conn.user_id))
        conn.commit()
    return get_activation(conn, act["id"])


def resume(conn, activation_id):
    """Open an activation again - the car was moved, the tea was had."""
    act = get_activation(conn, activation_id)
    if not act:
        return None
    conn.execute("UPDATE activation SET ended = ? WHERE user_id = ? AND ended IS NULL AND id != ?",
                 (_stamp(utc_now()), conn.user_id, act["id"]))
    conn.execute("UPDATE activation SET ended = NULL WHERE id = ? AND user_id = ?",
                 (act["id"], conn.user_id))
    conn.commit()
    return get_activation(conn, act["id"])


def remove_activation(conn, activation_id):
    """Delete an activation and every contact in it."""
    act = get_activation(conn, activation_id)
    if not act:
        return 0
    n = conn.execute("DELETE FROM qso WHERE activation_id = ? AND user_id = ?",
                     (act["id"], conn.user_id)).rowcount
    conn.execute("DELETE FROM activation WHERE id = ? AND user_id = ?", (act["id"], conn.user_id))
    conn.commit()
    return n


def activations(conn, limit=50):
    """This account's activations, newest first, each with its count."""
    rows = conn.execute(
        "SELECT a.*, COUNT(q.id) AS contacts FROM activation a "
        "LEFT JOIN qso q ON q.activation_id = a.id AND q.user_id = a.user_id "
        "WHERE a.user_id = ? GROUP BY a.id ORDER BY a.started DESC, a.id DESC LIMIT ?",
        (conn.user_id, int(limit))).fetchall()
    out = []
    for row in rows:
        act = _activation_row(row)
        act["tally"] = tally(act, contacts(conn, act["id"]))
        out.append(act)
    return out


def contacts(conn, activation_id=None, everything=False, limit=None):
    """Contacts, oldest first: one activation's, the ones made at home
    (activation_id None), or every one (everything=True)."""
    sql, args = "SELECT * FROM qso WHERE user_id = ?", [conn.user_id]
    if not everything:
        if activation_id is None:
            sql += " AND activation_id IS NULL"
        else:
            sql += " AND activation_id = ?"
            args.append(int(activation_id))
    sql += " ORDER BY utc, id"
    rows = [_qso_row(r) for r in conn.execute(sql, args).fetchall()]
    if limit:
        rows = rows[-int(limit):]
    return rows


def get_contact(conn, qso_id):
    row = conn.execute("SELECT * FROM qso WHERE id = ? AND user_id = ?", (qso_id, conn.user_id)).fetchone()
    return _qso_row(row) if row else None


def _fields(body, now=None, keep=None):
    """A contact's columns from what the form or WSJT-X sent, checked."""
    keep = keep or {}

    def given(key):
        return body[key] if key in body else keep.get(key)

    call = clean_call(given("call"))
    if not call:
        raise Refused("that is not a callsign - letters and a digit, like K1ABC or VE3/K1ABC")
    mode = str(given("mode") or "").upper().strip()
    if not mode:
        raise Refused("which mode? SSB, CW, FT8 and the rest")
    if not re.match(r"^[A-Z0-9-]{2,10}$", mode):
        raise Refused(f"{mode} is not a mode the log can write")
    khz = given("freq_khz")
    if khz in ("", None):
        khz = None
    else:
        try:
            khz = round(float(khz), 3)
        except (TypeError, ValueError):
            raise Refused("the frequency is a number of kHz, like 14285 or 7032.5")
        if khz < 100:                       # typed in MHz - 14.285
            khz = round(khz * 1000, 3)
    band = str(given("band") or "").strip().lower().replace(" ", "")
    if khz is not None:
        on = band_for(khz)
        if not on:
            raise Refused(f"{khz:g} kHz is not in an amateur band")
        if band and band != on:
            raise Refused(f"{khz:g} kHz is on {on}, not {band}")
        band = on
    if not band:
        raise Refused("which band? Pick it, or type the frequency and the band follows")
    if band not in bands():
        raise Refused(f"{band} is not a band the log knows")
    if "utc" in body and isinstance(body["utc"], datetime):
        when = body["utc"]
    elif "date" in body or "time" in body:
        when = when_from(body.get("date"), body.get("time"), now=now)
    else:
        when = parse_stamp(keep.get("utc")) if keep.get("utc") else (now or utc_now())
    theirs = given("their_refs")
    theirs = clean_refs(",".join(theirs) if isinstance(theirs, list) else theirs)
    grid = str(given("their_grid") or "").strip()
    if grid and not GRID.match(grid):
        raise Refused(f"{grid} is not a grid square")

    def short(key, n):
        return re.sub(r"[\r\n\t]+", " ", str(given(key) or "")).strip()[:n]

    return {"call": call, "utc": _stamp(when), "band": band, "freq_khz": khz, "mode": mode,
            "rst_sent": short("rst_sent", 8), "rst_rcvd": short("rst_rcvd", 8),
            "their_refs": ",".join(theirs), "their_state": short("their_state", 8).upper(),
            "their_grid": grid.upper()[:4] + grid[4:6].lower(), "name": short("name", 40),
            "note": short("note", 200)}


def add(conn, body, activation_id="current", source="hand", station_call="", now=None):
    """Log a contact. Returns (row, dupe): the contact as kept, and the earlier
    contact it duplicates, if any. A duplicate is logged all the same - it
    happened - and tally() leaves it out of the count."""
    fields = _fields(body, now=now)
    if activation_id == "current":
        act = current(conn)
    else:
        act = get_activation(conn, activation_id) if activation_id else None
    if act:
        # The activation's own reference is never the other end's: a park
        # typed into "their park" is a slip, and a P2P with yourself is not.
        mine = set(act["refs"])
        fields["their_refs"] = ",".join(r for r in fields["their_refs"].split(",") if r and r not in mine)
    station = clean_call(station_call) or (act["my_call"] if act else "")
    if station and base_call(fields["call"]) == base_call(station):
        raise Refused(f"{fields['call']} is the call this log is signed with - a contact is with somebody else")
    cur = conn.execute(
        "INSERT INTO qso (user_id, activation_id, utc, call, band, freq_khz, mode, rst_sent, rst_rcvd, "
        "their_refs, their_state, their_grid, name, note, station_call, source, created) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (conn.user_id, act["id"] if act else None, fields["utc"], fields["call"], fields["band"],
         fields["freq_khz"], fields["mode"], fields["rst_sent"], fields["rst_rcvd"], fields["their_refs"],
         fields["their_state"], fields["their_grid"], fields["name"], fields["note"], station,
         source, _stamp(utc_now())))
    conn.commit()
    row = get_contact(conn, cur.lastrowid)
    return row, duplicate_of(conn, row, act)


def edit(conn, qso_id, body):
    """Correct a contact. Returns the contact as kept, or None."""
    row = get_contact(conn, qso_id)
    if not row:
        return None
    keep = dict(row, their_refs=row["their_refs"])
    fields = _fields(body, keep=keep)
    conn.execute(
        "UPDATE qso SET utc = ?, call = ?, band = ?, freq_khz = ?, mode = ?, rst_sent = ?, rst_rcvd = ?, "
        "their_refs = ?, their_state = ?, their_grid = ?, name = ?, note = ? WHERE id = ? AND user_id = ?",
        (fields["utc"], fields["call"], fields["band"], fields["freq_khz"], fields["mode"], fields["rst_sent"],
         fields["rst_rcvd"], fields["their_refs"], fields["their_state"], fields["their_grid"], fields["name"],
         fields["note"], row["id"], conn.user_id))
    conn.commit()
    return get_contact(conn, row["id"])


def remove(conn, qso_id):
    n = conn.execute("DELETE FROM qso WHERE id = ? AND user_id = ?", (qso_id, conn.user_id)).rowcount
    conn.commit()
    return n


# --------------------------------------------------------------------------
# counting the way the programs count
# --------------------------------------------------------------------------

def _dupe_key(row, program):
    """What makes a contact one the program has not had already.

    POTA's rules: the call, the band, the mode, the UTC day and the park at
    the other end (and the activator's own park, which is the activation).
    The call is compared as logged, as the uploader compares it. SOTA's
    points want different stations, so there K1ABC/P is K1ABC.
    """
    day = (row.get("utc") or "")[:10]
    if program == "sota":
        return (day, base_call(row.get("call")))
    theirs = row.get("their_refs") or []
    if isinstance(theirs, str):
        theirs = [r for r in theirs.split(",") if r]
    return (day, row.get("call"), row.get("band"), (row.get("mode") or "").upper(), ",".join(sorted(theirs)))


def duplicate_of(conn, row, act=None):
    """The earlier contact this one repeats, by the program's rule, or None.
    At home - no activation - the same call, band and mode on the same UTC
    day is called a duplicate, which is what a hunter's log usually means.
    In a session with no program nothing is: a second contact with a friend
    is a second contact, with nothing to count it against."""
    program = (act or {}).get("program") or "pota"
    if program == NONE:
        return None
    key = _dupe_key(row, program)
    mine = (row.get("utc") or "", row["id"])
    earlier = [o for o in contacts(conn, act["id"] if act else None)
               if (o["utc"] or "", o["id"]) < mine and _dupe_key(o, program) == key]
    return earlier[0] if earlier else None


def marked(rows, program="pota"):
    """The contacts with each one's standing: `dupe` true for a repeat the
    program will not count again."""
    seen, out = set(), []
    for row in sorted(rows, key=lambda r: (r.get("utc") or "", r.get("id") or 0)):
        if program == NONE:
            out.append(dict(row, dupe=False))
            continue
        key = _dupe_key(row, program)
        out.append(dict(row, dupe=key in seen))
        seen.add(key)
    return out


def tally(act, rows, now=None):
    """How the activation stands with its program, per UTC day: the
    contacts, the ones that count, what the program asks for, and the
    park-to-park and summit-to-summit contacts among them."""
    program = (act or {}).get("program") or "pota"
    # With no program there is nothing asked for: the contacts, by UTC day.
    needs = None if program == NONE else SOTA_NEEDS if program == "sota" else POTA_NEEDS
    days = {}
    for row in marked(rows, program):
        day = (row.get("utc") or "")[:10]
        d = days.setdefault(day, {"day": day, "contacts": 0, "counted": 0, "dupes": 0, "p2p": 0,
                                  "bands": {}, "modes": {}})
        d["contacts"] += 1
        if row["dupe"]:
            d["dupes"] += 1
            continue
        d["counted"] += 1
        if row.get("their_refs"):
            d["p2p"] += 1
        d["bands"][row["band"]] = d["bands"].get(row["band"], 0) + 1
        kind = mode_kind(row["mode"])
        d["modes"][kind] = d["modes"].get(kind, 0) + 1
    out = sorted(days.values(), key=lambda d: d["day"])
    for d in out:
        d["needs"] = needs
        d["made"] = needs is not None and d["counted"] >= needs
    return {"program": program, "needs": needs, "days": out,
            "made": any(d["made"] for d in out), "total": sum(d["contacts"] for d in out),
            "clock": clock(now)}


# --------------------------------------------------------------------------
# what this log has worked
# --------------------------------------------------------------------------

# The fifty, for "of 50": Worked All States is these, and DC is not one.
US_STATES = ("AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA",
             "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
             "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT",
             "VA", "WA", "WV", "WI", "WY")


def _worked_keys(row):
    """What one contact works: its station, its state, its grid square
    (the four-character field and square), its parks and its summits."""
    theirs = row.get("their_refs") or []
    if isinstance(theirs, str):
        theirs = [r for r in theirs.split(",") if r]
    state = (row.get("their_state") or "").strip().upper()
    grid = (row.get("their_grid") or "").strip()[:4].upper()
    return {"stations": {base_call(row.get("call"))} - {""},
            "states": {state} if state in US_STATES else set(),
            "grids": {grid} if len(grid) == 4 and GRID.match(grid) else set(),
            "parks": {r for r in theirs if program_of(r) == "pota"},
            "summits": {r for r in theirs if program_of(r) == "sota"}}


def worked(conn):
    """Everything this account's log has worked, from every contact in it:
    stations, US states, grid squares, parks and summits hunted. Worked,
    not confirmed - a confirmation is the other station's, and Logbook of
    the World's - and nothing here is a goal."""
    sets = {k: set() for k in ("stations", "states", "grids", "parks", "summits")}
    rows = contacts(conn, everything=True)
    for row in rows:
        for k, v in _worked_keys(row).items():
            sets[k] |= v
    out = {k: sorted(v) for k, v in sets.items()}
    out["contacts"] = len(rows)
    out["states_of"] = len(US_STATES)
    return out


def firsts(conn, row):
    """What this contact worked that no other contact in the log had: a new
    state, grid square, park or summit, and a station never worked before.
    Said once, when it is logged; it is a fact about the log, not a prize."""
    mine = _worked_keys(row)
    before = {k: set() for k in mine}
    for other in contacts(conn, everything=True):
        if other["id"] == row["id"]:
            continue
        for k, v in _worked_keys(other).items():
            before[k] |= v
    return {k: sorted(v - before[k]) for k, v in mine.items() if v - before[k]}


def glance(conn, now=None):
    """The log in a line, for the station clock: how many contacts this
    account has logged in the current UTC day, and the last one. A fact to
    read, not a target - nothing here counts toward anything."""
    now = now or utc_now()
    day = now.astimezone(timezone.utc).date().isoformat()
    today = conn.execute("SELECT COUNT(*) FROM qso WHERE user_id = ? AND utc >= ?",
                         (conn.user_id, day)).fetchone()[0]
    row = conn.execute("SELECT call, band, mode, utc FROM qso WHERE user_id = ? "
                       "ORDER BY utc DESC, id DESC LIMIT 1", (conn.user_id,)).fetchone()
    last = ({"call": row["call"], "band": row["band"], "mode": row["mode"], "utc": row["utc"]}
            if row else None)
    return {"today": int(today), "last": last, "day": day}


def clock(now=None):
    """Where the UTC day is: the date it is, and the minutes to 0000 UTC,
    with `closing` true in the last hour. An activation's day is UTC's, and
    in the Americas it ends in the early evening."""
    now = now or utc_now()
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    left = int((midnight - now).total_seconds() // 60)
    return {"day": now.date().isoformat(), "minutes_left": left, "closing": left <= CLOSING_MINUTES,
            "ends": _stamp(midnight)}


# --------------------------------------------------------------------------
# park-to-park, from the spots the unit holds
# --------------------------------------------------------------------------

def spotted(call, spots):
    """The park a station is spotted at, from a batch of POTA spots: the
    reference, its name, the frequency and the mode - or None."""
    want = base_call(clean_call(call) or "")
    if not want:
        return None
    for spot in spots or []:
        if base_call(spot.get("call") or "") == want and spot.get("ref"):
            return {"ref": spot["ref"], "name": spot.get("name") or "", "mhz": spot.get("mhz"),
                    "mode": spot.get("mode") or "", "band": (spot.get("band") or "").replace(" ", "")}
    return None


def worked_before(conn, call, limit=5):
    """The last few times this account worked a station, newest first."""
    want = base_call(clean_call(call) or "")
    if not want:
        return []
    rows = conn.execute("SELECT * FROM qso WHERE user_id = ? AND (call = ? OR call LIKE ? OR call LIKE ?) "
                        "ORDER BY utc DESC LIMIT ?",
                        (conn.user_id, want, f"%/{want}", f"{want}/%", int(limit) * 4)).fetchall()
    return [_qso_row(r) for r in rows if base_call(r["call"]) == want][:limit]


# --------------------------------------------------------------------------
# the activation zone, on a summit
# --------------------------------------------------------------------------

# SOTA's zone is set by each Association; this is the figure most of them use.
ZONE_M = 25
# How far from the summit's point a position stops being about this summit
# at all: past this the GPS is somewhere else, and its height says nothing.
ZONE_FAR_KM = 3.0


def zone(summit, fix):
    """Where the operator stands against a summit's activation zone, from a
    GPS fix with a height in it. None when there is nothing to say - no
    height for the summit, no fix, or no height in the fix.

    A GPS height is good to ten or twenty meters at best, which is most of
    the zone, so this says how far below the top the receiver puts you and
    leaves the judgment where it belongs: with the ground under your feet.
    """
    if not summit or not fix or summit.get("alt_m") in (None, "") or fix.get("alt_m") is None:
        return None
    from . import geo
    try:
        top, here = float(summit["alt_m"]), float(fix["alt_m"])
    except (TypeError, ValueError):
        return None
    km, _bearing = geo.great_circle(fix["lat"], fix["lon"], summit["lat"], summit["lon"])
    below = round(top - here)
    out = {"summit_m": round(top), "here_m": round(here), "below_m": below, "km": round(km, 2),
           "zone_m": ZONE_M, "source": fix.get("source") or "gps", "far": km > ZONE_FAR_KM}
    out["inside"] = (not out["far"]) and below <= ZONE_M
    return out


# --------------------------------------------------------------------------
# the files the programs take
# --------------------------------------------------------------------------

def _ascii(text):
    """ADI is an ASCII format. Anything else is dropped rather than written
    as bytes a reader will count differently from the length beside it."""
    return "".join(ch for ch in str(text or "") if 32 <= ord(ch) < 127)


def _field(name, value):
    value = _ascii(value)
    return f"<{name}:{len(value)}>{value} " if value else ""


def _adif_header(note):
    return (_ascii(note) + "\n" + _field("ADIF_VER", "3.1.4") + _field("PROGRAMID", "ELMER")
            + _field("CREATED_TIMESTAMP", utc_now().strftime("%Y%m%d %H%M%S")) + "<EOH>\n")


def _adif_record(row, act=None, my_ref=None):
    when = parse_stamp(row["utc"])
    mode, submode = (MODES.get(row["mode"]) or {}).get("adif", (row["mode"], ""))
    station = row.get("station_call") or (act or {}).get("my_call") or ""
    out = [_field("CALL", row["call"]), _field("QSO_DATE", when.strftime("%Y%m%d")),
           _field("TIME_ON", when.strftime("%H%M%S")), _field("BAND", row["band"]),
           _field("MODE", mode), _field("SUBMODE", submode)]
    if row.get("freq_khz"):
        out.append(_field("FREQ", f"{row['freq_khz'] / 1000:.6f}".rstrip("0").rstrip(".")))
    out += [_field("RST_SENT", row.get("rst_sent")), _field("RST_RCVD", row.get("rst_rcvd")),
            _field("STATION_CALLSIGN", station), _field("OPERATOR", base_call(station)),
            _field("NAME", row.get("name")), _field("STATE", row.get("their_state")),
            _field("GRIDSQUARE", row.get("their_grid")), _field("COMMENT", row.get("note"))]
    if act:
        out.append(_field("MY_GRIDSQUARE", act.get("my_grid")))
        if act["program"] == "pota" and my_ref:
            out += [_field("MY_SIG", "POTA"), _field("MY_SIG_INFO", my_ref), _field("MY_POTA_REF", my_ref)]
        elif act["program"] == "sota" and my_ref:
            out.append(_field("MY_SOTA_REF", my_ref))
    theirs = row.get("their_refs") or []
    parks = [r for r in theirs if program_of(r) == "pota"]
    summits = [r for r in theirs if program_of(r) == "sota"]
    if parks:
        out += [_field("SIG", "POTA"), _field("SIG_INFO", parks[0]), _field("POTA_REF", ",".join(parks))]
    if summits:
        out.append(_field("SOTA_REF", summits[0]))
    return "".join(out).rstrip() + " <EOR>\n"


def adif(rows, act=None, my_ref=None, note="Written by ELMER"):
    """An ADI file: every contact given, from one park if `my_ref` is named."""
    return _adif_header(note) + "".join(_adif_record(r, act, my_ref) for r in rows)


def _file_call(call):
    return re.sub(r"[^A-Z0-9]+", "-", (call or "").upper()).strip("-") or "LOG"


def pota_files(act, rows):
    """One ADIF file per park, each named the way POTA's own guidance names
    them (CALL@PARK-YYYYMMDD.adi), with every contact of the activation in
    each - a two-fer's contacts count at both parks. Duplicates are left
    out, since the uploader would count them as nothing anyway, and a
    file with none in it is one somebody uploads and wonders about."""
    kept = [r for r in marked(rows, "pota") if not r["dupe"]]
    if not kept:
        return []
    day = parse_stamp(kept[0]["utc"]).strftime("%Y%m%d")
    out = []
    for ref in act["refs"]:
        name = f"{_file_call(act['my_call'])}@{ref}-{day}.adi"
        out.append((name, adif(kept, act, ref, note=f"POTA activation of {ref} by {act['my_call']}, "
                                                    f"written by ELMER")))
    return out


def session_file(act, rows):
    """A session with no program: one ADIF of its contacts, signed with the
    call and the grid it ran under, named for the call, the first UTC day
    and its label."""
    rows = sorted(rows, key=lambda r: (r.get("utc") or "", r.get("id") or 0))
    day = parse_stamp(rows[0]["utc"]).strftime("%Y%m%d") if rows else utc_now().strftime("%Y%m%d")
    label = re.sub(r"[^a-z0-9]+", "-", (act.get("note") or "").lower()).strip("-")[:30]
    name = f"{_file_call(act['my_call'])}-{day}" + (f"-{label}" if label else "") + ".adi"
    what = f"Operating as {act['my_call']}" + (f", {act['note']}" if act.get("note") else "")
    return name, adif(rows, act, None, note=what + ", written by ELMER")


def sota_days(rows):
    """The UTC days an activation's contacts fall in. The SOTA database
    takes each day's activation as a file of its own."""
    return sorted({(r.get("utc") or "")[:10] for r in rows if r.get("utc")})


def _sota_cell(text):
    text = _ascii(text)
    return '"' + text.replace('"', "'") + '"' if "," in text or '"' in text else text


def sota_csv(act, rows, day=None):
    """SOTA's upload CSV, version 2, for one UTC day: a line per contact in
    time order, CRLF between them, as the database's help gives it -
    V2,my call,my summit,dd/mm/yy,HHMM,band,mode,their call,their summit,notes.
    The day is the first one when none is named."""
    rows = sorted(rows, key=lambda r: (r.get("utc") or "", r.get("id") or 0))
    day = day or (sota_days(rows) or [None])[0]
    lines = []
    for row in rows:
        if (row.get("utc") or "")[:10] != day:
            continue
        when = parse_stamp(row["utc"])
        theirs = [r for r in row.get("their_refs") or [] if program_of(r) == "sota"]
        band = f"{row['freq_khz'] / 1000:.4f}".rstrip("0").rstrip(".") + "MHz" if row.get("freq_khz") \
            else SOTA_BAND.get(row["band"], "Other")
        cells = ["V2", row.get("station_call") or act["my_call"], act["refs"][0], when.strftime("%d/%m/%y"),
                 when.strftime("%H%M"), band, _sota_mode(row["mode"]), row["call"],
                 theirs[0] if theirs else "", _sota_cell(row.get("note"))]
        lines.append(",".join(cells))
    return "\r\n".join(lines) + ("\r\n" if lines else "")


def _sota_mode(mode):
    mode = (mode or "").upper()
    if mode in SOTA_MODES:
        return SOTA_MODES[mode]
    return "Data" if mode_kind(mode) == "data" else "Other"


def sota_file_name(act, rows, day=None):
    day = day or (sota_days(rows) or [utc_now().date().isoformat()])[0]
    return f"{_file_call(act['my_call'])}@{act['refs'][0].replace('/', '_')}-{day.replace('-', '')}.csv"


# --------------------------------------------------------------------------
# from WSJT-X
# --------------------------------------------------------------------------

WSJTX_USER_KEY = "log_wsjtx_user"


def wsjtx_account(conn):
    """Which account WSJT-X's logged contacts go to, or None for nobody.
    One at a time: the listener is the unit's, and a contact belongs in
    exactly one log."""
    from . import db
    who = db.unit_get(conn, WSJTX_USER_KEY)
    return int(who) if who and db.user_exists(conn, int(who)) else None


def set_wsjtx_account(conn, user_id):
    from . import db
    db.unit_set(conn, WSJTX_USER_KEY, int(user_id) if user_id else None)


def from_wsjtx(msg, connect=None):
    """A QSO Logged message from WSJT-X or JTDX, into the log of the account
    that asked for them. Returns the contact kept, or None when nobody has
    asked or the message would not make a contact."""
    from . import db
    connect = connect or db.connect
    conn = connect()
    try:
        who = wsjtx_account(conn)
        if not who:
            return None
        conn.user_id = who
        when = msg.get("on") or msg.get("off")
        body = {"call": msg.get("call"), "mode": msg.get("mode"), "freq_khz": (msg.get("hz") or 0) / 1000 or None,
                "rst_sent": msg.get("rst_sent"), "rst_rcvd": msg.get("rst_rcvd"), "name": msg.get("name"),
                "their_grid": (msg.get("grid") or "")[:6], "note": msg.get("comment"),
                "utc": when.replace(microsecond=0) if when else utc_now()}
        if body["their_grid"] and not GRID.match(body["their_grid"]):
            body["their_grid"] = ""
        row, _dupe = add(conn, body, source="wsjtx", station_call=msg.get("my_call") or "")
        from . import activity
        activity.touch("log")
        return row
    finally:
        conn.close()
