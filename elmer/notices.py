"""The amateur notices: what radio amateurs' own societies and nets say
about an emergency, for the station clock's alerts panel.

The other sources say where a disaster is. These say where amateurs are
already working one, and what they ask of everyone else - most often to
keep a frequency clear (docs/plans/alerts.md, phase 3; Scott, 2026-12-06).
Two of them:

- **IARU Region 1's emergency communications news**, the feed of its
  "Emergency Comms" posts (`iaru-r1.org/category/emergency-comms/feed/`).
  Its posts carry the requests of every region's societies, relayed by the
  IARU's emergency coordinators: "Venezuela Earthquake - 25th June 2026
  Frequency clearance requested". A post of the last RECENT_S is a line,
  with its title as the IARU wrote it and a link. About 27 KB, answering
  If-None-Match with 304; asked every EVERY_S at most. A post updated
  later keeps the date it was first posted, which is the date read here.
  Regions 2 and 3 have no such feed that was found.
- **The Hurricane Watch Net's home page** (hwn.org). The net has no feed;
  its page carries its status as sentences in sections switched on and off
  by HTML comments. It is read only while the National Hurricane Center
  lists a storm in the Atlantic, every HWN_EVERY_S at most, with
  If-Modified-Since, and the comments are taken out as a browser takes
  them out before anything is read. The net is said to be active only when
  the page says "The Net is Active" in those words; if neither that nor
  "The Net Is Not Active" is there, the line says the page has changed,
  and the log says so. What the page said is forgotten when there is no
  Atlantic storm, and not shown once it is older than HWN_STALE_S, so a
  page that stops answering is not taken to say the net is still active. It is never guessed active (Scott,
  2026-12-06). With it, the net's own alert level ("HWN Alert Level 5 -
  Catastrophic Response Mode - ..."), read from its picture's text.

ELMER only reads them. It never answers, posts or joins a net (Scott,
2026-12-06): what a station does with the notice is its operator's.

One of the clock's pictures from outside: asked only when the operator has
switched those on and the notices with them, only while the clock is
showing. Neither question says anything about the unit. A failure keeps
what is held, with its age, and leaves a line in the log.
"""
import gzip
import html
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

log = logging.getLogger("elmer")

IARU = "https://www.iaru-r1.org/category/emergency-comms/feed/"
HWN = "https://www.hwn.org/"
USER_AGENT = "ELMER/1.0 (personal amateur radio study tool)"
TIMEOUT_S = 20
EVERY_S = 3 * 3600       # the IARU's feed (chosen)
HWN_EVERY_S = 1800       # the net's page, while there is an Atlantic storm (Scott, 2026-12-06)
HWN_STALE_S = 3 * 3600   # a status older than this is not shown: the page not answering is not "still active" (chosen)
RETRY_S = 600
RECENT_S = 72 * 3600     # a post this recent is a line (chosen)
SKEW_S = 120

# The net's own sentences, read with their spaces collapsed and in any case.
HWN_ACTIVE = re.compile(r"the net is active\b[^<]*", re.I)
HWN_NOT_ACTIVE = re.compile(r"the net is not active\b", re.I)
HWN_LEVEL = re.compile(r'alt="(HWN Alert Level \d[^"]*)"', re.I)

_iaru = {"posts": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "etag": None,
         "modified": None}
_hwn = {"status": None, "fetched": 0.0, "tried": 0.0, "error": None, "failing_since": None, "modified": None,
        "changed_said": False}


def _get(url, etag=None, modified=None):
    """(body gunzipped, ETag, Last-Modified); body None when the server
    says it has not changed."""
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if etag:
        headers["If-None-Match"] = etag
    if modified:
        headers["If-Modified-Since"] = modified
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body, response.headers.get("ETag"), response.headers.get("Last-Modified")
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return None, etag, modified
        raise


def parse_iaru(body):
    """The feed as [{title, url, posted}], `posted` a timestamp. A feed
    without its channel is refused."""
    channel = ElementTree.fromstring(body).find("channel")
    if channel is None:
        raise ValueError("the IARU's feed is not in the shape it was")
    out = []
    for item in channel.findall("item"):
        try:
            posted = parsedate_to_datetime(item.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            continue
        title = re.sub(r"\s+", " ", html.unescape(item.findtext("title") or "")).strip()
        if title:
            out.append({"title": title, "url": (item.findtext("link") or "").strip(), "posted": posted})
    return out


def visible(page):
    """The page with its comments taken out, as a browser takes them out:
    from each "<!--" to the next "-->". The net switches a section off by
    leaving its opening comment unclosed, so that what follows is inside
    it to the section's end."""
    return re.sub(r"<!--.*?-->", "", page, flags=re.S)


def parse_hwn(page):
    """The net's status from its page: {state, words, level}, `state`
    "active", "not active", or "changed" when neither sentence is there (or
    both are), `words` the net's own sentence when active, `level` its
    alert level's words when shown."""
    shown = visible(page)
    level = HWN_LEVEL.search(shown)
    level = re.sub(r"\s+", " ", html.unescape(level.group(1))).strip() if level else None
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<(?!br\b)[^>]*>", " ", shown, flags=re.I)))
    active, idle = HWN_ACTIVE.search(text), HWN_NOT_ACTIVE.search(text)
    if active and not idle:
        return {"state": "active", "words": active.group(0).strip(), "level": level}
    if idle and not active:
        return {"state": "not active", "words": None, "level": level}
    return {"state": "changed", "words": None, "level": level}


def _failed(s, name, exc, now, what):
    s["error"] = str(exc) or exc.__class__.__name__
    s["failing_since"] = s["failing_since"] or now
    log.warning("Notices: %s did not answer (%s); %s", name, s["error"],
                "keeping the %s from %d minutes ago" % (what, (now - s["fetched"]) / 60)
                if s["fetched"] else "there is none in hand yet")


def _ask_iaru(now):
    s = _iaru
    if now - max(s["fetched"], s["tried"]) < (RETRY_S if s["error"] else EVERY_S):
        return
    s["tried"] = now
    try:
        held = s["posts"] is not None
        body, etag, modified = _get(IARU, s["etag"] if held else None, s["modified"] if held else None)
        if body is not None:
            s["posts"] = parse_iaru(body)
        s.update(fetched=now, etag=etag, modified=modified, error=None, failing_since=None)
    except Exception as exc:
        _failed(s, "IARU Region 1's emergency news", exc, now, "posts")


def _ask_hwn(now):
    s = _hwn
    if now - max(s["fetched"], s["tried"]) < (RETRY_S if s["error"] else HWN_EVERY_S):
        return
    s["tried"] = now
    try:
        body, _, modified = _get(HWN, None, s["modified"] if s["status"] else None)
        if body is not None:
            s["status"] = parse_hwn(body.decode("utf-8", "replace"))
            if s["status"]["state"] == "changed" and not s["changed_said"]:
                log.warning("Notices: the Hurricane Watch Net's page no longer says in words ELMER knows "
                            "whether the net is active; the alerts panel says the page has changed and links it")
            s["changed_said"] = s["status"]["state"] == "changed"
        s.update(fetched=now, modified=modified, error=None, failing_since=None)
    except Exception as exc:
        _failed(s, "the Hurricane Watch Net's page", exc, now, "status")


def _state_out(s, held, now):
    return {"ok": held, "error": s["error"],
            "failing_since": datetime.fromtimestamp(s["failing_since"], timezone.utc).isoformat(timespec="minutes")
            if s["failing_since"] else None,
            "age_minutes": round((now - s["fetched"]) / 60) if held else None}


def current(atlantic=False, now=None):
    """The notices, asking when it is time: {ok, posts, hwn, iaru,
    hwn_read}. The net's page is asked, and its status given, only while
    `atlantic` - the NHC lists a storm in the Atlantic."""
    now = now or time.time()
    _ask_iaru(now)
    out = {"ok": _iaru["posts"] is not None,
           "posts": [dict(p, when=datetime.fromtimestamp(p["posted"], timezone.utc).isoformat(timespec="minutes"))
                     for p in _iaru["posts"] or [] if now - RECENT_S <= p["posted"] <= now + SKEW_S],
           "iaru": _state_out(_iaru, _iaru["posts"] is not None, now), "hwn": None, "hwn_read": None}
    if atlantic:
        _ask_hwn(now)
        fresh = _hwn["status"] is not None and now - _hwn["fetched"] <= HWN_STALE_S
        out["hwn"] = _hwn["status"] if fresh else None
        out["hwn_read"] = _state_out(_hwn, fresh, now)
    else:
        # No Atlantic storm: what the page said is forgotten, so the next
        # storm starts from the page itself and never from the last one's.
        _hwn.update(status=None, fetched=0.0, tried=0.0, modified=None, error=None, failing_since=None,
                    changed_said=False)
    return out
