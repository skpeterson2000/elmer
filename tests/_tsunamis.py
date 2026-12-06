"""The tsunami centers and the cyclone centers, replayed: real data kept in
tests/data, for the tests and the guide's figures to stand in for them.

- tsunami/previous.js: tsunami.gov's list of recent messages as it was on
  2026-12-06, with the Rat Islands M7.5 of 2026-11-30 in it.
- tsunami/<event>_<number>_<product>_<center>CAP.xml: every message of the
  day before and the hours after that quake, as CAP files: NTWC's warning
  for the Aleutians (WEAK51 1 and 2), lowered to an advisory (3) and then
  cancelled (4); the PTWC's threat message for the Pacific (WEPA40 1) and
  its final one (2, whose CAP has no info block, so its text is here too);
  and the information statements between.
- nhc_storms_2025-10-27.json: the NHC's CurrentStorms.json the day before
  Hurricane Melissa, Category 5, reached Jamaica, with watches and warnings
  out, beside Tropical Storm Sonia in the East Pacific, with none.
- wmo_tc_inforce.json and wmo_tc_2026212.json: the WMO's storms in force on
  2026-12-06 - Tropical Cyclone Bertrand, from RSMC La Réunion - and its
  track.

stub_tsunamis(tsunamis, now, ago) moves the night of 2026-11-30 so that the
NTWC's first message came `ago` seconds before `now`; stub_cyclones
answers from the files as they are. Nothing is asked of anybody.
"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
TSUNAMI = DATA / "tsunami"
FIRST = datetime(2026, 11, 30, 3, 14, 19, tzinfo=timezone.utc)   # NTWC's warning, message 1
EPICENTER = (51.623, 176.986)


def _shift(text, by):
    """Every time in a message moved by `by`: the list's "2026-11-30
    03:14:19.0" and the CAP's "2026-11-30T03:14:19-00:00"."""
    def move(m):
        at = datetime.strptime(m.group(1) + " " + m.group(3), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) + by
        return at.strftime("%Y-%m-%d") + m.group(2) + at.strftime("%H:%M:%S")
    return re.sub(r"(\d{4}-\d\d-\d\d)([ T])(\d\d:\d\d:\d\d)", move, text)


def stub_tsunamis(tsunamis, now, ago=600, asked=None):
    """tsunamis._get answering from the files, the night moved so the first
    warning came `ago` seconds before `now`; the addresses asked go in
    `asked`. An address with no file is a 404, as tsunami.gov's would be."""
    import urllib.error
    by = datetime.fromtimestamp(now - ago, timezone.utc) - FIRST
    by = timedelta(seconds=round(by.total_seconds()))

    def get(url, modified=None):
        if asked is not None:
            asked.append(url)
        if url == tsunamis.LIST:
            return _shift((TSUNAMI / "previous.js").read_text(encoding="utf-8"), by).encode(), "x"
        parts = url.split("/events/", 1)[1].split("/")      # PAAQ 2026 11 30 tpaoox 1 WEAK51 PAAQCAP.xml
        name = TSUNAMI / "_".join(parts[4:8])
        if not name.is_file():
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return _shift(name.read_text(encoding="utf-8"), by).encode(), "x"
    tsunamis._get = get
    tsunamis._state.update(list=None, fetched=0.0, tried=0.0, error=None, failing_since=None, modified=None)
    tsunamis._read.clear()


def stub_cyclones(cyclones, asked=None):
    """cyclones._get answering from the files: the NHC's with Melissa and
    Sonia, the WMO's with Bertrand."""
    files = {cyclones.NHC: DATA / "nhc_storms_2025-10-27.json", cyclones.WMO_LIST: DATA / "wmo_tc_inforce.json",
             cyclones.WMO_STORM.format(sysid="2026212"): DATA / "wmo_tc_2026212.json"}

    def get(url, etag=None, modified=None):
        if asked is not None:
            asked.append(url)
        if url not in files:
            import urllib.error
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return files[url].read_bytes(), '"x"', "x"
    cyclones._get = get
    for s in (cyclones._nhc, cyclones._wmo):
        s.update(storms=None, fetched=0.0, tried=0.0, error=None, failing_since=None, modified=None)
    cyclones._nhc["etag"] = None
    cyclones._tracks.clear()
