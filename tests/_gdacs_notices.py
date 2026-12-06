"""GDACS and the amateur notices, replayed: real data kept in tests/data,
for the tests and the guide's figures to stand in for them.

- gdacs_2019-07-06.json: GDACS's event list, orange and red, for the week
  to 2019-07-06, as it gave it on 2026-12-06: the Ridgecrest M7.1, orange
  (the USGS's quake in tests/_quakes.py), and a flood in India.
- gdacs_2025-10-27.json: the same for the week to 2025-10-27, the day of
  the NHC's file in tests/data: Hurricane Melissa, red; Montha and
  Fengshen; an earthquake in Türkiye.
- iaru_r1_emergency_2026-12-06.xml: IARU Region 1's emergency
  communications feed on 2026-12-06, the Radio Club of Honduras's request
  newest.
- hwn_2026-12-06.html: the Hurricane Watch Net's home page on 2026-12-06,
  not active, Alert Level 1.
- hwn_2025-10-29.html: the same page on 2025-10-29 at 01:34 UTC, as the
  Internet Archive kept it, during Melissa: active on 14.325 MHz, Alert
  Level 5.

stub_gdacs moves a week's events so they are recent; stub_notices moves the
IARU's posts so its newest is `ago` seconds old, and serves one of the
net's pages. Nothing is asked of anybody.
"""
import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path

from _tsunamis import _shift

DATA = Path(__file__).resolve().parent / "data"
RIDGECREST_GDACS = datetime(2019, 7, 6, 3, 19, 52, tzinfo=timezone.utc)   # GDACS's time for it
MELISSA_WEEK_END = datetime(2025, 10, 27, 20, 0, tzinfo=timezone.utc)     # after its last event of the week
HONDURAS = datetime(2026, 11, 18, 14, 47, 16, tzinfo=timezone.utc)        # the IARU's newest post
HWN_PAGES = {"not active": "hwn_2026-12-06.html", "active": "hwn_2025-10-29.html"}


def gdacs_body(week, now, ago=1800):
    """A week's answer moved to now: "ridgecrest" so that GDACS's quake came
    `ago` seconds before `now`, as tests/_quakes.py puts the USGS's;
    "melissa" so that the week ended `ago` seconds before `now`; "none" for
    the 204 of a week with nothing orange or red."""
    if week == "none":
        return b""
    name, edge = {"ridgecrest": ("gdacs_2019-07-06.json", RIDGECREST_GDACS),
                  "melissa": ("gdacs_2025-10-27.json", MELISSA_WEEK_END)}[week]
    by = timedelta(seconds=round((datetime.fromtimestamp(now - ago, timezone.utc) - edge).total_seconds()))
    return _shift((DATA / name).read_text(encoding="utf-8"), by).encode()


def stub_gdacs(gdacs, now, week="ridgecrest", ago=1800, asked=None):
    """gdacs._get answering with a week of GDACS's; the addresses asked go
    in `asked`. The state is cleared, so the next current() asks."""
    def get(url):
        if asked is not None:
            asked.append(url)
        return gdacs_body(week, now, ago)
    gdacs._get = get
    gdacs._state.update(events=None, fetched=0.0, tried=0.0, error=None, failing_since=None)


def iaru_body(now, ago=3 * 3600):
    """The IARU's feed with every date moved so its newest post is `ago`
    seconds old."""
    by = datetime.fromtimestamp(now - ago, timezone.utc) - HONDURAS
    by = timedelta(seconds=round(by.total_seconds()))

    def move(m):
        return "<" + m.group(1) + ">" + format_datetime(parsedate_to_datetime(m.group(2)) + by) + "</" + m.group(1) + ">"
    text = (DATA / "iaru_r1_emergency_2026-12-06.xml").read_text(encoding="utf-8")
    return re.sub(r"<(pubDate|lastBuildDate)>([^<]+)</\1>", move, text).encode()


def hwn_body(state):
    """The net's page: "active" and "not active" as it was; "changed", the
    page of 2026-12-06 with its "not active" sentence reworded, as a
    redesign might leave it."""
    if state == "changed":
        page = (DATA / HWN_PAGES["not active"]).read_text(encoding="utf-8")
        return page.replace("The Net Is Not Active At This Time", "No net is running at present").encode()
    return (DATA / HWN_PAGES[state]).read_bytes()


def stub_notices(notices, now, ago=3 * 3600, hwn="not active", asked=None):
    """notices._get answering with the IARU's feed and the net's page in
    the state named; the addresses asked go in `asked`. The state is
    cleared, so the next current() asks."""
    import urllib.error

    def get(url, etag=None, modified=None):
        if asked is not None:
            asked.append(url)
        if url == notices.IARU:
            return iaru_body(now, ago), '"x"', "x"
        if url == notices.HWN:
            return hwn_body(hwn), None, "x"
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    notices._get = get
    notices._iaru.update(posts=None, fetched=0.0, tried=0.0, error=None, failing_since=None, etag=None, modified=None)
    notices._hwn.update(status=None, fetched=0.0, tried=0.0, error=None, failing_since=None, modified=None,
                        changed_said=False)
