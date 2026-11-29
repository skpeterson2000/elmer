"""The antenna sheet: what to cut, how high to hang it, and what to expect.

Everything the Lab works out about an antenna lives on a screen, and the screen
is indoors. The tape measure is not. This prints the same answers on a piece of
paper somebody can take out to the garden with a pencil - the cut lengths for
the conductor they actually have, the height that job needs, what the takeoff
angle will be when they get there, and what the thing is honestly good for.

It is a build sheet and an evaluation in one, because those are the same
document read at two different moments: before, it says what to make; after, it
says what you have got. Both halves are printed either way, so the sheet still
answers the second question when it is found in a toolbox a year later.

The numbers are the program's own, recomputed here from the same modules the
page uses rather than passed in from the browser - a sheet that disagreed with
the screen would be worse than no sheet. What the caller sends is the choices:
the antenna, the band, the conductor, the height, the site.

Like `rfpdf`, this is reportlab and no browser, so it renders the same from a
phone on the LAN as from the Pi itself.
"""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.graphics.shapes import Line, Rect
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from . import antenna_advice, antennadraw, bandplan, bandpdf, conductors, manuals, patterns, units

INK = colors.HexColor("#1a1a1a")
MUTED = colors.HexColor("#555555")
RULE = colors.HexColor("#999999")
BAND = colors.HexColor("#eeeeee")
WARN = colors.HexColor("#b3261e")

C_FT = 983.571

# What the principal dimension of each antenna actually is, as a fraction of a
# wavelength, and what to call it. A dipole is cut as a half wave and hung by
# its middle, so the number somebody needs at the bench is the leg. A quarter
# wave vertical has one leg and some radials. A loop is a circumference. And
# some of these are not cut to length at all: a Yagi is a boom and a set of
# elements that no single figure describes, and a bought whip is bought.
CUTS = {
    "dipole": {"whole": 0.5, "legs": 2, "leg_name": "each leg",
               "note": "Cut both legs the same and feed the middle."},
    "invertedv": {"whole": 0.5, "legs": 2, "leg_name": "each leg",
                  "note": "Same wire as a flat dipole - the droop changes the "
                          "pattern and the feedpoint impedance, not the "
                          "length. Cut it flat, hang it, then trim."},
    "bowtie": {"whole": 0.5, "legs": 2, "leg_name": "each side",
               "note": "Each side is a pair of wires spread apart. The spread "
                       "is what buys the bandwidth; the length is still a "
                       "half wave."},
    "efhw": {"whole": 0.5, "legs": 1, "leg_name": "the wire",
             "note": "One wire, fed at the end through a transformer - the "
                     "length is a half wave even though only one end is used."},
    "quarter": {"whole": 0.25, "legs": 1, "leg_name": "the radiator",
                "note": "Plus radials, each about the same length. More "
                        "radials matter more than longer ones."},
    "groundplane": {"whole": 0.25, "legs": 1, "leg_name": "the radiator",
                    "note": "Four radials of the same length, sloped down "
                            "about 45 degrees, brings the feedpoint near 50 "
                            "ohms."},
    "fiveeighth": {"whole": 0.625, "legs": 1, "leg_name": "the radiator",
                   "note": "Needs a matching coil at the base - five eighths "
                           "is not resonant on its own."},
    "loop": {"whole": 1.0, "legs": 1, "leg_name": "the full loop",
             "note": "A full wavelength of wire round the perimeter, not "
                     "across it."},
    "jpole": {"whole": 0.75, "legs": 1, "leg_name": "overall",
              "note": "Three quarters of a wave overall: a half-wave radiator "
                      "standing on a quarter-wave matching stub."},
}

NOT_CUT = {
    "phased2": "Two quarter-wave verticals (234/f ft each) a quarter wave apart (246/f ft), the rear "
               "fed 90 degrees behind the front through quarter-wave current-forcing lines; each on its "
               "own radials. Swap the delay to reverse it.",
    "foursquare": "Four quarter-wave verticals (234/f ft) on a square 246/f ft a side, fed through a "
                  "hybrid coupler and switch box on quarter-wave 75 ohm lines, firing across a diagonal; "
                  "each on its own radials. Build to the coupler maker's figures.",
    "deltaloop": "About 1038/f ft of wire in an equilateral triangle, apex up from one support, fed a "
                 "quarter of the way round from the apex for vertical polarisation - about 115 ohms, "
                 "a quarter wave of 75 ohm coax to bring it near 50.",
    "collinear": "A five-eighths wave upper section (584/f ft) over a quarter-wave lower one (234/f), "
                 "a phasing coil between them, on four radials (246/f): build to a published design; "
                 "the coil is what makes it work.",
    "moxon": "Two elements folded into a rectangle; for #14 wire, from L. B. Cebik's table: A, each "
             "element tip to tip, 354/f ft; B, the driver's tail, 56/f; C, the gap between the tails, "
             "10/f; D, the reflector's tail, 68.8/f; E, front to back, 135.6/f. The gap C is the "
             "design - set it last. About 50 ohms, coax through a choke.",
    "hexbeam": "G3TXQ's broadband hexbeam: a driven W and a reflector W per band on six spreaders, "
               "20 to 10 m, all fed at the centre post in 50 ohm coax. Build to his published "
               "dimensions for bare #14 or #16 copper (karinya.net/g3txq/hexbeam); the tip spacing on "
               "12 and 10 m is critical.",
    "quad": "Two full-wave loops an eighth of a wavelength apart, from L. B. Cebik's design: the "
            "driven loop about 987/f ft round, the reflector about 1040/f ft, the spacing 123/f ft. "
            "About 100 ohms at the feed: a quarter wave of 75 ohm coax brings it to 50.",
    "yagi": "A Yagi is a driven element, a reflector and one or more directors "
            "on a boom, and no single length describes it. The driven element "
            "is near a half wave, the reflector about 5% longer and each "
            "director about 5% shorter, but the spacings are what set the "
            "gain and the pattern - build one to a published design rather "
            "than to a rule of thumb.",
    "whip": "A mobile whip is bought, not cut. The element is stainless steel "
            "and the loading coil is what makes a short antenna resonate; "
            "tuning is done by moving the tap or the tip, following the "
            "instructions that came with it.",
    "duck": "A rubber duck is bought, not cut: a quarter wave of wire wound into a spring inside "
            "the rubber, a full-size one about 15% of a wavelength long and a stubby as little as 4%. "
            "The radio's case and your hand are the other half of it. Buy one made for the band, "
            "not for a scanner. Against a quarter-wave whip on the same radio, G4ILO measured a "
            "good duck about 3 dB down and a stubby about 8 dB down at 145 MHz, so the whip is the "
            "upgrade.",
    "screwdriver": "A screwdriver is bought, not cut: the motor moves the coil "
                   "and that is the tuning. What there is to build is the "
                   "mount, the bond to the vehicle and the counterpoise.",
    "whipdipole": "Two mobile whips, bought by band, on a dipole mount - about "
                  "sixteen feet tip to tip, and nothing to cut. Tune by "
                  "sliding both stingers the same amount, phone end to CW "
                  "end; fit 3/8-24 quick-disconnects and color-code the "
                  "whips by band. Put a 1:1 current balun at the mount, "
                  "choke the coax (six turns a foot across, or four or five "
                  "Fair-Rite 2643102002 cores) and keep the top mast section "
                  "non-conductive. Virginia RACES measured a pair at 20 ft "
                  "about 10 dB below a full-size dipole on 40 m, 18 dB on "
                  "75 m and 6 dB below a G5RV on 20 m - and worked Europe "
                  "with it. Four pairs at 45 degrees on one hub and one coax "
                  "is the Octopus (N1GY, QST December 2007): only the "
                  "resonant pair radiates, so no switching, and each pair "
                  "points its own way.",
    # ATP 6-02.53 (2025), E-33 and E-34, Table E-3.
    "vbeam": "Not cut to a band: two long legs from one feed, spread at the angle their length in "
             "wavelengths wants - ATP 6-02.53's Table E-3 gives 90 degrees at one wavelength of leg, "
             "70 at two, 33 at ten; for several bands, midway between. Fed at the apex on open-wire "
             "line to a tuner. It fires both ways along the line that halves the V; 300 ohm "
             "resistors from the far end of each leg make it one way, away from the apex.",
    "rhombic": "Not cut to a band: a diamond of four long legs, fed at one corner and ended through "
               "a non-inductive resistor matched to the antenna - several hundred ohms, rated for half "
               "the power - at the opposite one. Each leg is laid off the long axis so its own lobe "
               "points down it. It fires one way, toward the resistor. Fed on open-wire line to a "
               "tuner or a matching balun.",
    # USMC MCRP 3-40.3C, Antenna Handbook (1999), pp. 4-33 to 4-39 and 6-14.
    "tefv": "Not cut to a band: a terminated antenna has no resonance, so one "
            "length works from the lowest frequency it is long enough for "
            "up to 30 MHz. The handbook's tactical size is 500 ft of wire "
            "over a 50 ft mast - up to the mast top and down again - with "
            "1,000 ft where there is room; a wavelength at the lowest "
            "frequency is the least that works. Feed one end through a 12:1 "
            "balun or the radio's coupler, one terminal to the wire and the "
            "other to ground; at the far end a 600 ohm non-inductive "
            "resistor goes from the wire to a good ground, rated for at "
            "least half the transmitter's power. It fires off the resistor "
            "end: point that end at the station. (The handbook says to aim "
            "it \"10 feet\" to either side above 12 MHz, which can only mean "
            "degrees, and to build the terminator from a \"100-watt, 106-ohm "
            "resistor\"; six of those in series make 600 ohms.)",
    "termsloper": "Not cut to a band: a terminated antenna has no resonance. "
                  "The handbook's sloping wires run from 45 to over 500 ft "
                  "and call the short ones poor; 250 ft and 500 ft do well "
                  "on medium and long paths. One support: the wire runs "
                  "from its top down to the low end, which points at the "
                  "station, with a 600 ohm non-inductive resistor from "
                  "there to ground, rated for half the transmitter's power. "
                  "Feed the other end through a 12:1 balun or a coupler. "
                  "(The handbook's sentence reads \"feed the antenna low "
                  "end\" for both the terminated and the unterminated "
                  "wire; a terminated wire fires toward its resistor, so "
                  "it is the resistor that goes at the low end.)",
}


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"],
                                fontName="Helvetica-Bold", fontSize=16,
                                spaceAfter=2, textColor=INK),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=9.5,
                              textColor=MUTED, spaceAfter=10),
        "h": ParagraphStyle("h", parent=base["Heading2"],
                            fontName="Helvetica-Bold", fontSize=11,
                            spaceBefore=12, spaceAfter=5, textColor=INK),
        "body": ParagraphStyle("b", parent=base["Normal"], fontSize=9,
                               leading=12.5, alignment=TA_LEFT, textColor=INK),
        "small": ParagraphStyle("sm", parent=base["Normal"], fontSize=7.8,
                                leading=10.5, textColor=MUTED),
        "warn": ParagraphStyle("w", parent=base["Normal"], fontSize=8.6,
                               leading=11.5, textColor=WARN),
        "cell": ParagraphStyle("c", parent=base["Normal"], fontSize=8.4,
                               leading=11),
    }


# The card's bar height rather than the chart's, because like the card's it
# appears once here instead of repeating down a page. Not enlarged: what makes
# one of these recognizable is the pattern of the segments, not their size -
# 60 m is five channels and could not be mistaken for anything at any scale -
# and that recognition comes from having seen the bar before. It needs no
# help from the layout and none from the page pointing at it.
STRIP_H = bandpdf.BAR_H


def covers_whole(span, band):
    """Whether this antenna holds under 2:1 right across the band."""
    if span.get("low") is None or span.get("high") is None:
        return False
    return span["low"] <= band["low"] and span["high"] >= band["high"]


def _band_strip(mhz, span, license_class, width):
    """The whole band this antenna is cut for, with its slice marked on it.

    Drawn by the same code as the band chart, deliberately: an operator with
    both printed should see one picture, not two dialects of it. What is added
    here is where this particular antenna sits - the span it holds under 2:1,
    outlined on the band, so the sheet answers "what else is this good for"
    without being asked.
    """
    band = bandplan.band_at(mhz)
    if not band:
        return None, None
    name = band["name"]
    drawing = bandpdf.activity_bar(name, license_class, width, height=STRIP_H)
    low, high = band["low"], band["high"]
    reach = (high - low) or 1.0

    def at(f):
        return max(0.0, min(width, (f - low) / reach * width))

    base = bandpdf.CHART_LABEL_H
    # An antenna whose 2:1 window is wider than the band has no slice to
    # outline - the outline would sit exactly on the bar's own edges and
    # vanish, while implying the opposite of what is true. That case is told
    # in words underneath instead, where it is better news anyway.
    if not covers_whole(span, band) and span.get("low") is not None:
        x0, x1 = at(span["low"]), at(span["high"])
        # Outlined twice, pale over dark, so it reads on any of the segment
        # colors underneath rather than only on the light ones.
        for color, inset, wide in ((colors.white, 0.0, 2.4),
                                    (colors.black, 1.2, 1.0)):
            drawing.add(Rect(x0 + inset, base + inset,
                             max(1.5, x1 - x0 - 2 * inset),
                             STRIP_H - 2 * inset,
                             fillColor=None, strokeColor=color,
                             strokeWidth=wide))
    tick = at(mhz)
    drawing.add(Line(tick, base - 2, tick, base + STRIP_H + 2,
                     strokeColor=colors.black, strokeWidth=2.0))
    drawing.add(Line(tick, base - 2, tick, base + STRIP_H + 2,
                     strokeColor=colors.white, strokeWidth=0.8))
    return drawing, band


def _band_legend(name, style):
    """What the colors in that band mean - only the ones actually in it."""
    seen = []
    for _low, _high, kind, _label in bandplan.activity_for(name):
        if kind not in seen:
            seen.append(kind)
    if not seen:
        return None
    parts = []
    for kind in seen:
        color = bandpdf.KIND_COLOR.get(kind, colors.gray)
        parts.append(f'<font color="#{color.hexval()[2:]}">&#9608;</font> '
                     f'{bandpdf.KIND_LABEL.get(kind, kind)}')
    return Paragraph(" &nbsp;".join(parts), style)


def _feet_inches(feet):
    """Feet and inches, because that is what the tape measure is marked in."""
    if feet is None:
        return "—"
    whole = int(feet)
    inches = (feet - whole) * 12.0
    if round(inches, 1) >= 12.0:
        whole, inches = whole + 1, 0.0
    return f"{whole} ft {inches:.1f} in"


def _grid(rows, widths, styles, extra=None):
    table = Table(rows, colWidths=widths, hAlign="LEFT")
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8.4),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.4),
        ("BACKGROUND", (0, 0), (-1, 0), BAND),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    table.setStyle(TableStyle(style + (extra or [])))
    return table


def dimensions(kind, mhz, conductor_key):
    """What to cut, for this antenna on this band out of this material.

    The velocity factor is the conductor's, not a constant: 468/f is the wire
    answer and a fatter element comes out shorter. Both are printed, because
    the difference between them is the thing worth understanding and somebody
    checking this against a book needs to see why it disagrees.
    """
    cut = CUTS.get(kind)
    if not cut:
        return None
    spec = conductors.describe(conductor_key, mhz)
    free_ft = C_FT / float(mhz)
    whole_ft = free_ft * cut["whole"] * spec["k"]
    wire_ft = free_ft * cut["whole"] * conductors.REFERENCE_K
    leg_ft = whole_ft / cut["legs"] if cut["legs"] > 1 else whole_ft
    return {
        "conductor": spec,
        "free_space_ft": free_ft,
        "overall_ft": whole_ft,
        "leg_ft": leg_ft,
        "leg_name": cut["leg_name"],
        "legs": cut["legs"],
        "wire_reference_ft": wire_ft,
        "shorter_by_in": (wire_ft - whole_ft) * 12.0,
        "note": cut["note"],
    }


def build(kind, mhz, height_ft, conductor_key="wire14", site="house",
          use=None, callsign="", nvis=False, license_class="Extra", unit=None, lat=None,
          spare=None):
    """The sheet, as PDF bytes.

    A cut sheet goes to the garage with somebody and gives both systems,
    because paper cannot be switched over once it is printed. What `unit`
    changes is which one leads: the operator's own in the first column, the
    other beside it. Leading with feet for somebody who reads metres is the
    sheet answering a question they did not ask, in the place they are least
    able to do anything about it.
    """
    lead_metric = units.system(unit)["short_len"] == "m"
    st = _styles()
    advice = antenna_advice.for_type(mhz, kind, use=use, site=site)
    title = advice.get("title") or kind
    dims = dimensions(kind, mhz, conductor_key)
    spec = conductors.describe(conductor_key, mhz)

    height_ft = float(height_ft)
    lam_ft = C_FT / float(mhz)
    takeoff = antenna_advice.takeoff_deg(height_ft, mhz)
    # What the job wants is the antenna's own ideal, asked for without a site
    # so nothing has capped it yet; `reality` is then what the site does to
    # that. Passing the planned height in as the wanted one - which the first
    # draft did - made every row of the table echo the same figure back.
    wanted_ft = antenna_advice.for_type(mhz, kind, use=use).get("height_ft")
    reality = antenna_advice.reality(kind, mhz, wanted_ft or height_ft, site)
    nvis_ft = antenna_advice.nvis_height_ft(mhz, kind)

    # base_q rather than the table, because an antenna that covers a decade
    # does not have one Q - see patterns.Q_SCALES_WITH_BAND.
    q = spec["q_scale"] * patterns.base_q(kind, mhz)
    # The resistance at the planned height, as the Lab's curve and the heights
    # table read it; a V's wire hangs below its apex, at the Lab's own droop.
    wire_wl = height_ft / lam_ft
    if kind == "invertedv":
        wire_wl -= antenna_advice.v_centroid_drop_wl(antenna_advice.DEFAULT_DROOP_DEG)
    feed_r = antenna_advice.feed_r_at(kind, wire_wl, antenna_advice.DEFAULT_DROOP_DEG, mhz=mhz)
    z = patterns.feedpoint_z(kind, mhz, mhz, q=q, r=feed_r)
    span = patterns.usable_bandwidth(kind, mhz, q=q, r=feed_r)

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=LETTER,
                            leftMargin=0.7 * inch, rightMargin=0.7 * inch,
                            topMargin=0.6 * inch, bottomMargin=0.6 * inch,
                            title=f"{title} for {mhz:.3f} MHz",
                            author="ELMER")
    flow = [Paragraph(f"{title} &mdash; {mhz:.3f} MHz", st["title"])]
    made = date.today().isoformat()
    who = f"{callsign} &middot; " if callsign else ""
    flow.append(Paragraph(
        f"{who}Build sheet and evaluation &middot; {made} &middot; "
        f"wavelength {units.say_ft(lam_ft, unit, 1)} &middot; {advice.get('use_label', '')}",
        st["sub"]))

    # --- the band it lives on -----------------------------------------------
    # Once per sheet and near the top. An antenna cut for one frequency covers
    # a slice of a band, and the rest of that band is full of things the same
    # wire will do - a mode nobody thought of is usually only out of mind
    # because it was out of sight, which is the reason the sheet says so.
    #
    # It is also what tells one sheet from another in a pile, since no two
    # bands share a pattern of segments. That half is for whoever maintains
    # this and not for the operator: it works by having been seen before, so
    # it wants no tailoring and no explaining on the page.
    strip, band = _band_strip(mhz, span, license_class, 7.1 * inch)
    if strip is not None:
        flow.append(Spacer(1, 2))
        flow.append(strip)
        legend = _band_legend(band["name"], st["sub"])
        if legend is not None:
            flow.append(legend)
        if covers_whole(span, band):
            where = (f"<b>{band['name']}</b> &mdash; this antenna holds under "
                     f"2:1 across the whole band, so everything on the bar is "
                     f"within reach of it without retuning anything. Most of "
                     f"what is up there is a mode rather than a frequency.")
        elif span.get("low") is not None:
            # Quoted inside the band, because a window that runs off the end
            # of it is not usable width - it is width spent somewhere the
            # license does not go.
            low = max(span["low"], band["low"])
            high = min(span["high"], band["high"])
            khz = round((high - low) * 1000)
            where = (f"<b>{band['name']}</b> &mdash; the outlined slice is "
                     f"where this antenna holds under 2:1: {low:.3f} to "
                     f"{high:.3f} MHz, {khz} kHz of the {band['name']} band. "
                     f"The rest of the bar is still there, and most of what is "
                     f"in it is a mode rather than a frequency.")
        else:
            where = (f"<b>{band['name']}</b> &mdash; nothing here holds under "
                     f"2:1 with this antenna as described. The marked line is "
                     f"what it is cut for, and the bar is the band it is "
                     f"sitting in.")
        flow.append(Paragraph(where, st["sub"]))

    # --- what to cut --------------------------------------------------------
    flow.append(Paragraph("What to cut", st["h"]))
    if dims:
        def both(feet):
            """The length twice, the operator's system first."""
            imperial, metric = _feet_inches(feet), f"{feet * 0.3048:.3f} m"
            return (metric, imperial) if lead_metric else (imperial, metric)

        rows = [["", "In meters" if lead_metric else "Length",
                 "Length" if lead_metric else "In meters"]]
        if dims["legs"] > 1:
            rows.append([dims["leg_name"].capitalize(), *both(dims["leg_ft"])])
        rows.append(["Overall", *both(dims["overall_ft"])])
        if not dims["conductor"].get("reference"):
            rows.append([Paragraph("If it were #14 wire", st["cell"]),
                         *both(dims["wire_reference_ft"])])
        flow.append(_grid(rows, [2.2 * inch, 1.7 * inch, 1.5 * inch], st))
        flow.append(Spacer(1, 5))
        flow.append(Paragraph(dims["note"], st["body"]))
        flow.append(Paragraph(
            "Cut it long and trim. Every published length is a starting point: "
            "the ground under it, the trees beside it and the feedline all "
            "move resonance, and taking wire off is easy where putting it back "
            "is not. Trim both legs equally, an inch at a time, and check "
            "after each cut.", st["body"]))
        if abs(dims["shorter_by_in"]) >= 0.5 and spec.get("insulated"):
            # The jacket, not the thickness, is what shortens it; the figure
            # is the AUXFOG's (conductors.INSULATED_K).
            flow.append(Paragraph(
                f"This comes out {units.say_in(abs(dims['shorter_by_in']), unit)} "
                f"shorter than the 468/f a book would give you, because that "
                f"rule is for bare wire and this is {spec['label']}: the jacket "
                f"loads it and it resonates lower. The AUXFOG's table of "
                f"dipole lengths (p. D-7) puts insulated #14 at 0.95 to 0.96 "
                f"of bare.", st["body"]))
        elif abs(dims["shorter_by_in"]) >= 0.5:
            flow.append(Paragraph(
                f"This comes out {units.say_in(abs(dims['shorter_by_in']), unit)} "
                f"{'shorter' if dims['shorter_by_in'] > 0 else 'longer'} than "
                f"the 468/f a book would give you, because that rule assumes "
                f"thin wire and this is {spec['label']}. A fatter conductor is "
                f"electrically a little shorter and covers "
                f"{spec['band_scale']:.2f}&times; the bandwidth.", st["body"]))
    else:
        flow.append(Paragraph(NOT_CUT.get(kind, "This antenna is not cut to a "
                                                "single length."), st["body"]))
        # The one number a bought whip does have: where the maker's chart
        # says to start the stinger for this frequency.
        tune = advice.get("tuning")
        if tune:
            flow.append(Paragraph(
                f"<b>Where to start the whip.</b> Lakeview's chart for the "
                f"{tune['model']} ({tune['band']} Hamstick) puts the exposed "
                f"stainless whip at about <b>{units.say_in(tune['inches'], unit)}</b> for "
                f"{mhz:.3f} MHz, moving about {abs(tune['per_100khz']):.1f} in "
                f"per 100 kHz - shorter for higher"
                + (", on both whips of the pair alike" if tune.get("pair") else "")
                + f". {tune['note']}", st["body"]))

    # The antenna as it goes up, labelled in the operator's own units - the
    # tables say what to cut, this says where it goes (antennadraw).
    def say(feet):
        return f"{feet * 0.3048:.2f} m" if lead_metric else _feet_inches(feet)
    drawing = antennadraw.sketch(kind, mhz, height_ft, say, dims=dims)
    if drawing is not None:
        flow.append(Spacer(1, 6))
        flow.append(drawing)

    # --- the material -------------------------------------------------------
    flow.append(Paragraph("What it is made of", st["h"]))
    mat = [["Conductor", "Diameter", "Velocity factor", "Bandwidth vs wire"],
           [Paragraph(spec["label"], st["cell"]), f"{spec['od_mm']} mm",
            f"{spec['k']:.4f}", f"{spec['band_scale']:.2f}×"]]
    flow.append(_grid(mat, [2.4 * inch, 1.1 * inch, 1.3 * inch, 1.4 * inch],
                      st))
    flow.append(Spacer(1, 5))
    flow.append(Paragraph(spec["note"], st["body"]))
    if spec.get("caution"):
        flow.append(Paragraph("Watch: " + spec["caution"], st["warn"]))

    # --- how high -----------------------------------------------------------
    flow.append(Paragraph("How high, and what that buys", st["h"]))
    hrows = [["", "Height", "As wavelengths", "Takeoff angle"],
             ["Planned", _feet_inches(height_ft),
              f"{height_ft / lam_ft:.2f} λ", f"{round(takeoff)}°"]]
    if wanted_ft and abs(float(wanted_ft) - height_ft) >= 1.0:
        want = float(wanted_ft)
        hrows.append([Paragraph("What the job wants", st["cell"]),
                      _feet_inches(want), f"{want / lam_ft:.2f} λ",
                      f"{round(antenna_advice.takeoff_deg(want, mhz))}°"])
    if abs(float(nvis_ft) - height_ft) >= 1.0:
        hrows.append([Paragraph("For NVIS, deliberately low", st["cell"]),
                      _feet_inches(nvis_ft), f"{nvis_ft / lam_ft:.2f} λ",
                      f"{round(antenna_advice.takeoff_deg(nvis_ft, mhz))}°"])
    flow.append(_grid(hrows, [2.0 * inch, 1.3 * inch, 1.3 * inch, 1.5 * inch],
                      st))
    flow.append(Spacer(1, 5))
    if reality.get("means"):
        flow.append(Paragraph(reality["means"], st["body"]))
    if reality.get("capped"):
        flow.append(Paragraph(
            f"Capped at {units.say_ft(reality['max_ft'], unit)} by the site, not by the "
            f"arithmetic. A low antenna is not a broken one - it is a "
            f"different one, and the takeoff angle above says which.",
            st["body"]))

    # Where that height sends it: the Lab's two views, from the same model.
    plots = antennadraw.pattern_pair(kind, mhz, height_ft)
    if plots is not None:
        flow.append(KeepTogether([Paragraph("Where it sends the signal", st["h"]), plots]))

    # Where that comes down, by day and by night: the sheet does not know the
    # hour it will be used at, so it gives both, and the Army's table of the
    # same thing beside the model's (manuals.TAKEOFF_DISTANCE).
    feet = antennadraw.footprint_pair(kind, mhz, height_ft, unit=unit, lat=lat)
    if feet is not None:
        _, day, night = antennadraw.rings_for(kind, mhz, height_ft)
        words = [Paragraph("Where it lands, by day and by night", st["h"]), feet]
        row = manuals.takeoff_distance(day["takeoff_deg"])
        if row:
            def at(r):
                if lead_metric:
                    return f"{r['deg']}° comes down about {r['day_km']:,} km by day and {r['night_km']:,} km by night"
                return f"{r['deg']}° about {r['day_mi']:,} miles by day and {r['night_mi']:,} by night"
            c = row["cite"]
            words.append(Paragraph(
                f"The main lobe leaves at about {day['takeoff_deg']:.0f}°. The Army's table of take-off "
                f"angle against distance puts " + "; ".join(at(r) for r in row["rows"]) +
                f" ({c['book']}, {c['table'].split('.')[0]}, p. {c['page']}).", st["body"]))
        words.append(Paragraph(
            "Drawn for a typical noon and midnight: where the lobe comes down, past the skip that sky "
            "leaves, or nothing where the layer does not turn this band back at that hour. The real sky "
            "moves with the season and the sun's cycle - the Lab and the Band Plan's reach map read the "
            "live critical frequency and say what it is doing now.", st["small"]))
        flow.append(KeepTogether(words))

    # --- electrically -------------------------------------------------------
    flow.append(Paragraph("What the instrument should see", st["h"]))
    erows = [["At resonance", "Feedpoint", "Under 2:1 SWR", "Feedline"],
             [f"{mhz:.3f} MHz",
              f"{z.real:.0f} + j{z.imag:.0f} Ω" if z.imag >= 0
              else f"{z.real:.0f} − j{abs(z.imag):.0f} Ω",
              f"{span['khz']:.0f} kHz" if span else "—",
              Paragraph(str(advice.get("feedline", "")), st["cell"])]]
    flow.append(_grid(erows, [1.3 * inch, 1.5 * inch, 1.2 * inch, 2.1 * inch],
                      st))
    flow.append(Spacer(1, 5))
    if span:
        flow.append(Paragraph(
            f"That is {span['low']:.3f} to {span['high']:.3f} MHz "
            f"({span['percent']:.1f}% of center) — which is what says whether "
            f"one antenna covers the whole band or only the end of it you cut "
            f"it for.", st["body"]))
    flow.append(Paragraph(
        "Those are modelled, not measured, and they assume the antenna is "
        "clear of everything. A real one over real ground reads differently, "
        "and the sign of the reactance is the useful part: inductive (+j) "
        "means it is long, capacitive (−j) means it is short.", st["body"]))

    # --- what it is for -----------------------------------------------------
    flow.append(Paragraph("What it is for", st["h"]))
    for line in advice.get("why") or []:
        flow.append(Paragraph(str(line), st["body"]))
    for line in advice.get("watch") or []:
        flow.append(Paragraph("Watch: " + str(line), st["warn"]))
    for line in advice.get("better") or []:
        flow.append(Paragraph("Better: " + str(line), st["body"]))

    # --- the site -----------------------------------------------------------
    flow.append(KeepTogether([
        Paragraph(f"Where you are putting it &mdash; {reality.get('label', '')}",
                  st["h"])]))
    for line in reality.get("works", []):
        flow.append(Paragraph("• " + str(line), st["body"]))
    for line in reality.get("costs", []):
        flow.append(Paragraph("– " + str(line), st["warn"]))
    if reality.get("good_at"):
        flow.append(Paragraph("Good at: " + str(reality["good_at"]), st["body"]))

    flow.append(Spacer(1, 12))
    flow.append(Paragraph(
        "Every figure here is a model, and a model is a baseline honest enough "
        "to depart from. It knows the frequency, the height, the material and "
        "the ground it was told about; it does not know your trees, your soil "
        "or the shed roof. Build it, measure it, and trust the instrument over "
        "this sheet where they disagree — then you will know something "
        "the arithmetic could not tell you. Made by ELMER.", st["small"]))
    # A card in what the last page leaves over, when the operator wants
    # one - last, because it measures the room the rest has left. See
    # pdfcard.py.
    if spare is not None:
        flow.append(spare)

    doc.build(flow)
    return out.getvalue()
