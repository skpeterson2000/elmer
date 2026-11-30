#!/usr/bin/env python3
"""A town is found by its name - spelled right, spelled wrong, or with no
connection at all.

    python3 tests/test_place_names.py

"Make contact" could not find Corpus Christi, TX on a Pi whose connection
had dropped: a place name was looked up only over the network, the towns the
unit ships with were never asked, and the failed lookup said nothing anywhere.

What is being proved:

- A town the unit holds is found by name with no network at all: any case,
  any punctuation, the state as its two letters or its name.
- A name typed a little wrong is read as the nearest town the unit holds,
  and marked with what was typed, so the page can say it read one as the
  other. A name that fits several (Springfield) is not guessed at, and a
  callsign is never read as a town.
- A lookup that cannot reach OpenStreetMap says so in the log - without the
  name asked for, which the log never carries - and the path tool says the
  connection may be down rather than "could not place".
- OpenStreetMap answering a name with nothing is not remembered, so a
  moment's trouble on its side is not kept for good.
- The location boxes offer a held town when the geocoder has nothing.
"""
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _isolate  # noqa: E402,F401  - before anything from elmer

FAILS = []


def check(label, got, want):
    ok = got == want
    print(("  ok    " if ok else "  FAIL  ") + label + ": " + repr(got))
    if not ok:
        print("        wanted: " + repr(want))
        FAILS.append(label)


class Said(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def main():
    from elmer import geocode, pathto
    said = Said()
    logging.getLogger("elmer").addHandler(said)
    asked = []

    def offline(url, params):
        asked.append(params.get("q"))
        raise OSError("no route to host")

    geocode._get = offline
    short = lambda q: ((geocode.resolve(q) or {}).get("short"), (geocode.resolve(q) or {}).get("read_as"))  # noqa: E731

    print("\n-- with no connection, the towns the unit holds --")
    for typed in ("Corpus Christi, Tx", "corpus christi texas", "Corpus Christi TX", "CORPUS CHRISTI"):
        check(f"{typed!r} is Corpus Christi, TX", short(typed), ("Corpus Christi, TX", None))
    check("the state spelled out", short("Las Cruces, New Mexico"), ("Las Cruces, NM", None))

    print("\n-- spelled a little wrong --")
    check("'Corpus Cristi, TX' is read as Corpus Christi, and says so",
          short("Corpus Cristi, TX"), ("Corpus Christi, TX", "Corpus Cristi, TX"))
    check("'Corpis Christy tx' too", short("Corpis Christy tx"), ("Corpus Christi, TX", "Corpis Christy tx"))
    check("a name that fits several is not guessed at", geocode.resolve("Springfield"), None)
    check("a callsign is never a town", geocode.resolve("W1AW"), None)

    print("\n-- a lookup that could not be made says so --")
    check("the lookup knows it failed", geocode.lookup_failed(), True)
    warned = [line for line in said.lines if "could not reach OpenStreetMap" in line]
    check("  a line in the log", bool(warned), True)
    check("  without the name asked for", any("Atlantis" in w or "Corpus" in w for w in warned), False)
    got = pathto.resolve_to("Atlantis, ZZ")
    check("the path tool asks whether the connection is up, not 'could not place'",
          "internet connection" in (got or {}).get("error", ""), True)
    got = pathto.resolve_to("Corpus Cristi, TX")
    check("  and finds a misspelled town it holds",
          ((got or {}).get("short"), (got or {}).get("read_as")), ("Corpus Christi, TX", "Corpus Cristi, TX"))

    print("\n-- nothing found is not kept --")
    asked.clear()
    geocode._get = lambda url, params: asked.append(params.get("q")) or []
    geocode.search("Nowhere Whatsoever")
    geocode.search("Nowhere Whatsoever")
    check("asked again the second time, not answered from a remembered nothing", len(asked), 2)
    check("  and an answer, even an empty one, means the lookup was reached", geocode.lookup_failed(), False)

    print("\n-- the location boxes --")
    from elmer import app as appmod
    geocode._get = offline
    got = appmod.app.test_client().get("/api/geocode?q=Corpus%20Cristi%2C%20TX").get_json()
    check("offered the held town when the geocoder has nothing",
          [(r.get("short"), r.get("read_as")) for r in got.get("results", [])],
          [("Corpus Christi, TX", "Corpus Cristi, TX")])

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
