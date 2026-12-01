#!/usr/bin/env python3
"""Build data/sky/stars.json, the stars the station clock's night sky draws.

    python3 tools/skystars.py path/to/bsc5.dat

The source is the Yale Bright Star Catalogue, 5th revised edition (Hoffleit
and Warren, 1991), as distributed by the Harvard-Smithsonian Telescope Data
Center (tdc-www.harvard.edu/catalogs/bsc5.html) and the CDS (V/50). It is
fetched once by whoever runs this, never by a unit: the unit carries the file
this writes.

Two lists come out:

- "nav": the 57 navigational stars of the Nautical Almanac, numbered as the
  almanac numbers them, and Polaris as 0. Their names are the almanac's.
- "field": every other star to magnitude 4.5, as [ra, dec, mag], so the
  chart looks like the sky and the named stars can be found in it.

Plus Merak, by name, for the pointer line from the Big Dipper to Polaris.

Positions are J2000 (FK5), in degrees; proper motion in arcseconds a year,
right ascension's already multiplied by cos(dec), as the catalogue gives it.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "sky" / "stars.json"
FIELD_MAG = 4.5

# The almanac's list, its numbers and names, by Bayer designation in the
# catalogue's own spelling. A superscript component the catalogue carries
# (theta-1 Eridani, alpha-1 Centauri, alpha-1 Crucis, alpha-2 Librae) is the bright one.
NAV = [
    (1, "Alpheratz", "Alp And"), (2, "Ankaa", "Alp Phe"), (3, "Schedar", "Alp Cas"),
    (4, "Diphda", "Bet Cet"), (5, "Achernar", "Alp Eri"), (6, "Hamal", "Alp Ari"),
    (7, "Acamar", "The1Eri"), (8, "Menkar", "Alp Cet"), (9, "Mirfak", "Alp Per"),
    (10, "Aldebaran", "Alp Tau"), (11, "Rigel", "Bet Ori"), (12, "Capella", "Alp Aur"),
    (13, "Bellatrix", "Gam Ori"), (14, "Elnath", "Bet Tau"), (15, "Alnilam", "Eps Ori"),
    (16, "Betelgeuse", "Alp Ori"), (17, "Canopus", "Alp Car"), (18, "Sirius", "Alp CMa"),
    (19, "Adhara", "Eps CMa"), (20, "Procyon", "Alp CMi"), (21, "Pollux", "Bet Gem"),
    (22, "Avior", "Eps Car"), (23, "Suhail", "Lam Vel"), (24, "Miaplacidus", "Bet Car"),
    (25, "Alphard", "Alp Hya"), (26, "Regulus", "Alp Leo"), (27, "Dubhe", "Alp UMa"),
    (28, "Denebola", "Bet Leo"), (29, "Gienah", "Gam Crv"), (30, "Acrux", "Alp1Cru"),
    (31, "Gacrux", "Gam Cru"), (32, "Alioth", "Eps UMa"), (33, "Spica", "Alp Vir"),
    (34, "Alkaid", "Eta UMa"), (35, "Hadar", "Bet Cen"), (36, "Menkent", "The Cen"),
    (37, "Arcturus", "Alp Boo"), (38, "Rigil Kentaurus", "Alp1Cen"), (39, "Zubenelgenubi", "Alp2Lib"),
    (40, "Kochab", "Bet UMi"), (41, "Alphecca", "Alp CrB"), (42, "Antares", "Alp Sco"),
    (43, "Atria", "Alp TrA"), (44, "Sabik", "Eta Oph"), (45, "Shaula", "Lam Sco"),
    (46, "Rasalhague", "Alp Oph"), (47, "Eltanin", "Gam Dra"), (48, "Kaus Australis", "Eps Sgr"),
    (49, "Vega", "Alp Lyr"), (50, "Nunki", "Sig Sgr"), (51, "Altair", "Alp Aql"),
    (52, "Peacock", "Alp Pav"), (53, "Deneb", "Alp Cyg"), (54, "Enif", "Eps Peg"),
    (55, "Al Na'ir", "Alp Gru"), (56, "Fomalhaut", "Alp PsA"), (57, "Markab", "Alp Peg"),
    (0, "Polaris", "Alp UMi"),
]
GUIDES = [("Merak", "Bet UMa")]


def parse(line):
    """One catalogue record, or None for the handful with no position."""
    line = line.rstrip("\n").ljust(197)
    if not line[75:77].strip() or not line[102:107].strip():
        return None
    ra = (int(line[75:77]) + int(line[77:79]) / 60 + float(line[79:83]) / 3600) * 15
    dec = (int(line[84:86]) + int(line[86:88]) / 60 + int(line[88:90]) / 3600) * (-1 if line[83] == "-" else 1)
    return {"hr": int(line[0:4]), "bayer": line[7:14], "ra": round(ra, 5), "dec": round(dec, 5),
            "pmra": float(line[148:154] or 0), "pmdec": float(line[154:160] or 0),
            "mag": float(line[102:107])}


def main(source):
    stars = [s for s in (parse(line) for line in open(source, encoding="latin-1")) if s]
    by_bayer = {}
    for s in stars:
        by_bayer.setdefault(s["bayer"], s)
    nav, named = [], set()
    for num, name, bayer in NAV:
        s = by_bayer.get(bayer)
        if s is None:
            sys.exit(f"{name} ({bayer}) is not in {source}")
        nav.append({"n": num, "name": name, **s})
        named.add(s["hr"])
    guides = []
    for name, bayer in GUIDES:
        s = by_bayer[bayer]
        guides.append({"name": name, **s})
        named.add(s["hr"])
    field = [[s["ra"], s["dec"], s["mag"]] for s in stars
             if s["mag"] <= FIELD_MAG and s["hr"] not in named]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Yale Bright Star Catalogue, 5th revised ed. (Hoffleit & Warren 1991); J2000",
        "nav": nav, "guides": guides, "field": field}, separators=(",", ":")) + "\n")
    print(f"wrote {OUT}: {len(nav)} named, {len(guides)} guide, {len(field)} field stars")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
