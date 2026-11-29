"""What to put up for a frequency and an intention, and how to get it right.

The antenna calculator answers "how long is a dipole for 14.2 MHz", which is
the easy half. A new licensee's actual question is "what should I put up, how
high, which way round, and why is mine not working" - and the honest answers to
those are mostly about height, polarisation and the feedpoint, not about wire
length.

So this turns a frequency and an intended use into a recommendation with its
reasoning attached: what to build, how high to put it, what to feed it with,
what usually goes wrong, and what to do instead when the garden is too small.
The numbers come from the wavelength; the advice is the ordinary consensus of
the craft, written down in one place because a beginner has to collect it from
twenty.

Nothing here is a rule. It is a starting point good enough to make contacts
with, which is what somebody needs before they have the experience to disagree
with it.
"""

import logging
import math

from . import units
import re

log = logging.getLogger("elmer")

C_FT = 983.571                      # speed of light, feet per microsecond


def wavelength_ft(mhz):
    return C_FT / float(mhz)


# Intentions, in the words somebody would use about their own station.
USES = {
    "local": "Local FM - repeaters, simplex and packet",
    "weaksignal": "Weak signal - SSB, CW and EME on VHF and up",
    "satellite": "Satellites",
    "regional": "Regional - out to a few hundred miles",
    "dx": "DX - as far as the band will carry",
    "digital": "Digital modes - FT8, PSK and the like",
    "portable": "Portable or limited space",
}

# What the band plan calls a segment, and what somebody is therefore doing
# there. Above 50 MHz this decides the polarisation, which is the single
# biggest thing about a VHF antenna: FM is vertical and weak-signal work is
# horizontal, and getting it backwards costs about 20 dB.
VHF_KIND_USE = {
    "repeater": "local", "simplex": "local", "digital": "local",
    "cw": "weaksignal", "phone": "weaksignal", "beacon": "weaksignal",
    "image": "weaksignal", "satellite": "satellite",
}


def frequency_context(mhz):
    """What the band plan says this frequency is for, if it says anything.

    Worth asking before assuming. 146.520 is not "a VHF frequency, so probably
    repeaters" - it is the national FM simplex calling channel, and calling it
    a repeater channel is both wrong and a way to annoy people.
    """
    from . import bandplan, personal
    seg = bandplan.segment_at(float(mhz))
    if not seg:
        # Not ours does not mean not anybody's. A J-pole for 462.675 or a
        # whip for channel 19 is an ordinary antenna question from a GMRS
        # licensee or a CB owner, and the answer is the same physics; what
        # changes is the use assumed - these are all local FM or AM
        # simplex, none of them weak-signal work.
        theirs = personal.service_at(float(mhz))
        if not theirs:
            return None
        return {"band": theirs["name"], "kind": "simplex",
                "label": theirs["label"], "point": True,
                "low": theirs["mhz"], "high": theirs["mhz"],
                "service": theirs}
    return {"band": seg["band"], "kind": seg["kind"], "label": seg["label"],
            "point": seg["high"] <= seg["low"],
            "low": seg["low"], "high": seg["high"]}


def default_use(mhz, kind=None):
    """The intention to assume, read from the band plan rather than guessed."""
    mhz = float(mhz)
    seg = frequency_context(mhz)
    kind = (seg or {}).get("kind") or kind
    label = ((seg or {}).get("label") or "").lower()

    if (seg or {}).get("service") and mhz < 50.0:
        return "regional"       # CB: the next few miles of road, not DX

    if mhz >= 50.0:
        # Above 50 MHz the kind alone flattens SSB, CW and FT8 into whatever
        # the band mostly does, which is how 2 m SSB came out as "you want FM
        # repeaters". The label says what the segment is actually for, so read
        # it: horizontal and weak-signal, or vertical and FM, are 20 dB apart
        # on the wrong choice. Where a label carries both - 145.00 is weak
        # signal AND packet AND FM simplex - the kind is the tie-breaker,
        # because that is the band plan's own view of what leads there.
        flat = label.replace("-", " ")
        weak = re.search(r"\b(ssb|cw|ft8|eme|beacon|beacons|weak signal|"
                         r"dx window)\b", flat)
        fm = re.search(r"\b(fm|packet|repeater|repeaters|aprs)\b", flat)
        if weak and not fm:
            return "weaksignal"
        return VHF_KIND_USE.get(kind, "local")

    if kind == "digital" or (kind == "calling" and "ft8" in label):
        return "digital"
    if mhz <= 7.3:
        return "regional"       # 80 and 40 are where a new licensee works nearby
    return "dx"


# What anybody actually builds. A hundred feet is a tall amateur tower - most
# are half that - and it is the ceiling on every height this module suggests
# when nothing about the site has been said. Half a wavelength on 160 m is
# 266 ft, and a program that says "aim for 266 ft" has stopped advising and
# started reciting. Above 200 ft the FAA has to be notified before anything
# goes up (14 CFR 77.9) and the structure registered with the FCC (47 CFR
# Part 17), which is a second reason the number is never that.
TALL_TOWER_FT = 100
FAA_NOTICE_FT = 200

# Above this a half-wave dipole is not the answer for distance, whatever the
# textbook says: a wire that high is not a thing most people have, and at the
# heights they do have a dipole on 80 or 160 m is a near-vertical NVIS antenna
# good for a few hundred miles. The people who work DX on those bands use
# verticals, because a vertical wants radials on the ground rather than height
# in the air. Seventy feet is the far edge of what tall trees give.
DIPOLE_REACH_FT = 70

# And the same for a wire hung *for* NVIS: its ideal on 160 m is 106 ft, and
# it works at 40 because the lobe is overhead either way. Sixty is generous.
NVIS_REACH_FT = 60


def _height(mhz, wavelengths, floor_ft, ceiling_ft=None):
    feet = wavelength_ft(mhz) * wavelengths
    feet = max(feet, floor_ft)
    feet = min(feet, ceiling_ft or TALL_TOWER_FT)
    return round(feet)


def _too_high_to_build(mhz, wavelengths):
    """The height the textbook wants, when it is more than anybody builds."""
    wanted = wavelength_ft(mhz) * wavelengths
    return round(wanted) if wanted > TALL_TOWER_FT else None


def _feedline(mhz):
    """What the coax does at this frequency, in terms that change a decision."""
    if mhz >= 100:
        return ("At these frequencies thin coax is expensive. RG-58 loses "
                "roughly 6 dB per 100 ft at 2 m - three quarters of your power "
                "before it reaches the antenna. Use RG-8X for short runs and "
                "LMR-400 or equivalent for anything over about 50 ft.")
    if mhz >= 28:
        return ("RG-8X is fine for a short run here; if the coax has to cross "
                "the garden, RG-213 or LMR-400 keeps the loss under a decibel.")
    return ("Loss is not the problem at HF - almost any 50 ohm coax will do. "
            "RG-8X is easy to handle and RG-213 is worth it on long runs.")


# --- how to use each antenna, rather than how to build one -------------------
#
# The advice below used to be chosen by what you were trying to do, and it
# picked the antenna for you. That is the right answer to "what should I put
# up", and the wrong one to "I have a full-wave loop, now what" - which came
# back recommending a dipole and quietly changing the selection to match.
#
# So every type the calculator can draw carries its own guidance: what makes it
# work, where to put it, what it is bad at, and what to do next once it is up.
# Not a set of plans. A baseline honest enough to depart from.
#
# `height` is (wavelengths, floor_ft, ceiling_ft) - a fraction of a wavelength,
# never below the floor, capped at the ceiling where going higher stops helping.

TYPES = {
    "dipole": {
        "title": "Half-wave dipole",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "why": [
            "The reference every other antenna is measured against, and the "
            "reason gain is quoted in dBd. A well-hung dipole beats an "
            "expensive antenna hung badly, which is most of what there is to "
            "say about antennas.",
            "Height sets the takeoff angle and takeoff angle sets distance. "
            "Half a wavelength up puts the main lobe low enough for DX; at a "
            "quarter wave it fires nearly straight up, which is useless for "
            "distance and exactly right for working your own region.",
        ],
        "watch": [
            "It is broadside - strongest off the sides of the wire, deaf off "
            "the ends. Hang it across the direction you want to work, not "
            "along it.",
            "Put a 1:1 choke balun at the feedpoint. Without one the coax "
            "braid becomes part of the antenna, the pattern goes wherever it "
            "likes and RF comes back into the shack.",
            "The ends are the high-voltage points. Keep them above head "
            "height and away from anything anybody touches.",
        ],
        "better": [
            "Raise it before you do anything else. Ten feet of height is worth "
            "more than any change of wire, connector or brand.",
            "Once it is as high as it goes, turn it: swing the broadside "
            "toward wherever you actually work.",
            "For a second band, hang another dipole from the same feedpoint "
            "rather than buying a tuner. A fan dipole is two wires and a "
            "spreader.",
        ],
    },
    "invertedv": {
        "title": "Inverted-V dipole",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "why": [
            "A dipole that needs one support instead of two, which is why most "
            "wire antennas in the world are this shape. The apex goes up the "
            "mast and the ends slope away to whatever you can tie them to.",
            "The sloping legs round the pattern out - it is less sharply "
            "broadside than a flat dipole, so it is more forgiving about which "
            "way you hung it, at the cost of about a decibel.",
        ],
        "watch": [
            "Keep the angle between the legs above about 90 degrees. Droop "
            "them further and the halves start cancelling each other: the "
            "feedpoint impedance falls, the pattern collapses and the "
            "efficiency goes with it.",
            "The ends come down to where people are. They are the "
            "high-voltage points of the antenna and they need to be out of "
            "reach even though they are the easy part to tie off.",
            "It wants the same 1:1 choke at the feedpoint as any dipole.",
        ],
        "better": [
            "Raise the apex before you widen the legs. The apex is doing most "
            "of the radiating.",
            "If a second support ever appears, flatten it into a proper "
            "dipole and take the decibel back.",
        ],
        "better_nvis": [
            "Keep the ends up. They are the part nearest the ground and the "
            "part that loses power into it - a few feet of clearance is worth "
            "having, and they are the high-voltage ends anyway.",
            "The apex has to sit higher than the height you actually want, "
            "because a V radiates from the current-weighted middle of its "
            "legs rather than from its peak. That allowance is already in the "
            "figure above.",
        ],
    },
    "efhw": {
        "title": "End-fed half wave",
        "height": (0.25, 15, None),
        "polarisation": "horizontal",
        "why": [
            "Fed at one end, so it needs one support and the feedpoint is "
            "where you are standing. Sloping it up into a tree works, which is "
            "why it is the portable operator's antenna.",
            "It is a half wave like any other, so it radiates like one. What "
            "is unusual is only where the feed is.",
        ],
        "watch": [
            "The end of a half wave is a high-impedance point, around 2400 "
            "ohms, so it needs a 49:1 transformer rather than a direct coax "
            "connection. That transformer is an unun, not a balun - an "
            "end-fed is unbalanced on both sides. Half the ones on sale are "
            "labelled wrongly.",
            "It needs a counterpoise and a choke on the coax below the unun. "
            "Without them the braid becomes the counterpoise: RF in the shack, "
            "noise in the receiver, and an SWR that moves when you touch the "
            "rig.",
            "The far end carries the high voltage. Tie it off out of reach.",
        ],
        "better": [
            "A counterpoise about a twentieth of a wavelength long, run away "
            "from the coax, does more for it than any other single change.",
            "Get the far end higher than the feed end. A sloper radiates "
            "mostly from its high half.",
        ],
    },
    "bowtie": {
        "title": "Bowtie dipole",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "why": [
            "A dipole whose legs are two wires spread apart instead of one. "
            "The spread makes it electrically fatter, and a fatter antenna has "
            "a lower Q - which is to say a wider band.",
            "This is the answer to 80 m, where an ordinary dipole is sharp "
            "enough that CW at the bottom and phone at the top are two "
            "different antennas.",
        ],
        "watch": [
            "The width buys bandwidth and does almost nothing for the resonant "
            "length. Cut it as a dipole and let the spreaders do their own "
            "job.",
            "It is still broadside and still needs a choke, and the ends are "
            "still where the voltage is.",
            "More wires and spreaders mean more windage and more to break. It "
            "is a heavier antenna than it looks in a drawing.",
        ],
        "better": [
            "Widen the spread before lengthening anything - that is the knob "
            "that moves bandwidth.",
            "If you only need two spots in a band rather than all of it, a fan "
            "of two thin dipoles is lighter and sharper.",
        ],
    },
    "loop": {
        "title": "Full-wave loop",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "why": [
            "A full wavelength of wire closed on itself. It has a decibel or "
            "two on a dipole and, more usefully, it is quiet: a closed loop "
            "responds to the magnetic field and rejects a good deal of the "
            "local electrical noise a dipole hears.",
            "On a noisy suburban lot that quietness is worth more than the "
            "gain. The signal you can hear beats the signal you cannot.",
            "Hung horizontally and low it fires upward and is a fine regional "
            "antenna; stood up vertically it takes a lower angle and works "
            "distance.",
        ],
        "watch": [
            "The feedpoint is nearer 100 ohms than 50, so it wants a 4:1 balun "
            "or a quarter-wave section of 75-ohm line to match it. Fed "
            "straight with 50-ohm coax it will show a permanent 2:1.",
            "Area matters more than shape. A square is best, a triangle is "
            "fine, and a loop bent around three trees is still a loop - do not "
            "let the geometry stop you putting it up.",
            "It is a full wavelength of wire: on 80 m that is 270 feet, which "
            "is a real estate question before it is an antenna question.",
        ],
        "better": [
            "Get it square before you get it high. Area is the thing.",
            "Feed it at a corner for one polarisation and at the middle of a "
            "side for the other - a free choice most people never make.",
        ],
    },
    "quarter": {
        "title": "Quarter-wave vertical",
        "height": (0.25, 8, None),
        "polarisation": "vertical",
        "why": [
            "Half the wire of a dipole and no need to get it high, because it "
            "works against the ground rather than against its other half. It "
            "radiates at a low angle, which is what distance wants.",
            "It is also the only HF antenna with a ground wave worth the name. "
            "Vertical polarisation survives at the surface where horizontal "
            "cancels against its own reflection, so this is the antenna for "
            "reaching into a skip zone.",
        ],
        "watch": [
            "The radials are the antenna, not an accessory. A quarter wave "
            "over four radials wastes most of its power heating the soil; the "
            "difference between four and thirty-two is several decibels, which "
            "is more than any amplifier in the budget.",
            "More radials buy efficiency, not gain - the pattern hardly "
            "changes. What changes is how much of your power leaves.",
            "It hears everything the neighbourhood emits, because vertical is "
            "the polarisation most noise arrives in. A quiet receiving antenna "
            "and a noisy transmitting one is a normal pairing.",
        ],
        "better": [
            "Lay more radials. Thirty short ones beat four long ones, and they "
            "do not need to be resonant or tidy.",
            "Move it away from the house and toward open ground or water. "
            "What is under the first quarter wavelength matters more than what "
            "the antenna is made of.",
        ],
    },
    "fiveeighth": {
        "title": "5/8-wave vertical",
        "height": (0.625, 8, None),
        "polarisation": "vertical",
        "why": [
            "Taller than a quarter wave and lower-angled for it - about three "
            "decibels toward the horizon, which on VHF is the difference "
            "between reaching the repeater and not.",
            "That is why it is the standard mobile whip on 2 m: the gain goes "
            "where the traffic is rather than up into the sky.",
        ],
        "watch": [
            "Five eighths of a wave is not resonant, so it needs a matching "
            "coil at the base. That coil is part of the antenna and not "
            "optional.",
            "It still needs a ground plane - radials, or a vehicle roof. On a "
            "boot lid or a magnet on a thin panel it is working against "
            "nothing much.",
            "The low angle is a liability as well as an asset: for a repeater "
            "on a hill above you, a quarter wave with its higher lobe can hear "
            "better.",
        ],
        "better": [
            "Get it to the middle of the roof. A ground plane that is "
            "symmetrical beats one that is large.",
            "On HF this is a big antenna for little return - the quarter wave "
            "and better radials is usually the smarter spend.",
        ],
    },
    "jpole": {
        "title": "J-pole",
        "height": (0, 20, 40),
        "polarisation": "vertical",
        "why": [
            "An end-fed half wave with a quarter-wave matching stub built into "
            "the bottom of it, so it needs no radials at all - which is why it "
            "ends up strapped to masts, fences and chimneys everywhere.",
            "Vertically polarised, so it is the right shape for FM repeaters "
            "and simplex, where getting the polarisation right is worth more "
            "than any amount of gain.",
        ],
        "watch": [
            "It is notorious for common-mode current: the feedline runs "
            "alongside the stub and becomes part of the radiator. A choke a "
            "quarter wave below the feedpoint is not optional, and a J-pole "
            "with a hot feedline has a pattern nobody can predict.",
            "Mount it clear of the mast. The mast is a conductor running "
            "parallel to the antenna and it will detune it and skew the "
            "pattern if it is within a foot or so.",
            "Keep the whole thing out of reach. At 2 m somebody standing "
            "beside a transmitting antenna is the RF exposure case that "
            "actually matters.",
        ],
        "better": [
            "Height, then height. Above 50 MHz you are working line of sight "
            "and ten feet usually beats a bigger antenna.",
            "Add the choke before you add anything else, then check whether "
            "the SWR still moves when you touch the coax.",
        ],
    },
    "groundplane": {
        "title": "Ground plane with drooping radials",
        "height": (0, 20, None),
        "polarisation": "vertical",
        "why": [
            "A quarter-wave vertical carried up in the air with its own ground "
            "underneath it - four radials instead of the earth, so the soil "
            "stops mattering.",
            "The radials droop for a reason worth knowing: horizontal, the "
            "feedpoint sits near 36 ohms; sloped to about 45 degrees it rises "
            "to near 50 and matches coax directly. The droop is a matching "
            "device, not a construction convenience.",
        ],
        "watch": [
            "Four radials elevated is genuinely enough - unlike a ground-"
            "mounted vertical, where four is a waste. Elevated radials are a "
            "ground plane; buried ones are a loss reduction scheme.",
            "It is vertically polarised, so it is the wrong antenna for "
            "horizontal weak-signal work on the same band and the right one "
            "for FM.",
            "Keep it clear of the mast and of gutters. Anything conductive "
            "within a fraction of a wavelength joins in.",
        ],
        "better": [
            "Raise it. An elevated ground plane a half wave up is a different "
            "antenna from one on a fence post.",
            "Adjust the droop angle to trim the match before you start cutting "
            "the radiator.",
        ],
    },
    "yagi": {
        "title": "Yagi-Uda beam",
        "height": (0.5, 25, None),
        "polarisation": "horizontal",
        "why": [
            "One driven element and a row of parasitic ones that re-radiate "
            "in step, so the signal adds up forwards and cancels backwards. "
            "The reward is gain in one direction and deafness in the others - "
            "which is as much about not hearing the interference as about "
            "hearing the contact.",
            "Boom length is what buys gain, not element count. A long "
            "three-element beam beats a cramped five-element one, and the "
            "spacing is the design.",
        ],
        "watch": [
            "It has to be pointed. A beam aimed the wrong way is worse than "
            "the dipole you did not put up, and the front-to-back that makes "
            "it quiet also makes it blind.",
            "Height still sets the takeoff angle. A beam at fifteen feet is an "
            "expensive way to work the next county.",
            "It is a real structure in the wind, on a rotator, at the top of a "
            "mast. The engineering is a bigger part of this antenna than the "
            "electrical design.",
        ],
        "better": [
            "Get it higher before adding elements. Height changes the angle; "
            "elements only sharpen what the angle already decided.",
            "Learn where it is deaf. Turning it 20 degrees to null a noise "
            "source is a trick a dipole cannot do at all.",
        ],
    },
    # The other beams. Their figures are their designers' published ones,
    # cited in "source"; L. B. Cebik's are read from the archive of his
    # articles, since cebik.com is gone.
    "moxon": {
        "title": "Moxon rectangle - a two-element beam folded into a rectangle",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "source": "L. B. Cebik W4RNL, \"Designing Moxon Rectangles by Equation and by Model\" and \"The "
                  "Moxon Rectangle: A Review\" (archived at q82.uk/cebik)",
        "why": [
            "A driven element and a reflector, each with its ends folded back toward the other so the "
            "tips nearly touch. The coupling across that small gap is the design: it gives a two-element "
            "beam a front-to-back ratio better than many three-element Yagis - over 30 dB in Cebik's #14 "
            "wire models - in about 70% of a Yagi's width.",
            "Gain is about 5.8 dBi in free space, a fifth of a decibel under a full-size two-element "
            "Yagi, and the front lobe is broad - \"nearly cardioidal\" - so it needs aiming only roughly.",
            "The feedpoint is about 50 ohms, straight off coax, and a wire one built for 20 m covers the "
            "band.",
        ],
        "watch": [
            "The gap between the tails is the whole antenna: an inch or two off and the front-to-back "
            "goes. Build it to the dimensions for your wire and measure the gap last.",
            "Four corners to hold square: an X of spreaders on a mast to turn it, or four supports to "
            "fix it on one heading.",
            "Its front-to-back is sharpest at the design frequency and nearer 20 dB at the band edges.",
        ],
        "better": [
            "Put it on a rotator. It is light enough for a TV rotator on 20 m and up.",
            "Height before anything else, as with every horizontal beam: half a wavelength up and its "
            "lobe is at the angles DX arrives at.",
            "Choke the coax at the feed: a balanced antenna on unbalanced line radiates from the braid.",
        ],
    },
    "hexbeam": {
        "title": "Hexbeam - five bands of two-element beam on one umbrella frame",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "source": "S. Hunt G3TXQ, \"Broadband Hexbeam\" (karinya.net/g3txq/hexbeam; Antennex, December 2007)",
        "why": [
            "A driven element and a reflector for each band, bent into Ws on six fibreglass spreaders "
            "like an upturned umbrella, all fed together at the centre post. G3TXQ's broadband design "
            "covers 20, 17, 15, 12 and 10 m in a turning radius of about 11 ft.",
            "Peak gain by his figures is 3.0 to 3.8 dBd (about 5 to 6 dBi in free space) and peak "
            "front-to-back 13 to 22 dB, best on 20 m - a two-element beam's figures, not a long Yagi's, "
            "on five bands with one feedline.",
            "It weighs 13 to 22 lb, so a light rotator turns it: the beam a garden or a roof can carry.",
        ],
        "watch": [
            "The wire spacing at the tips is critical on 12 and 10 m; the dimensions are G3TXQ's for "
            "bare #14 or #16 copper and are not to be eyeballed.",
            "The figures are peaks. Front-to-back falls toward the band edges, to 14 dB on 20 m in his "
            "model.",
            "It is designed for 20 to 10 m. Below 20 m the elements would not fit the frame.",
        ],
        "better": [
            "Tune each band by its reflector: on 20 m an inch of reflector moves it about 34 kHz.",
            "Height first, as with any horizontal beam.",
        ],
    },
    "quad": {
        "title": "Cubical quad - two full-wave loops, a beam with loops for elements",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "source": "L. B. Cebik W4RNL, \"Some Model Quads 1: Full-Size 2-Element Quads\" (archived at "
                  "q82.uk/cebik)",
        "why": [
            "Each element is a full-wavelength loop on a cross of spreaders - a driven loop and a "
            "reflector loop a little bigger, an eighth of a wavelength behind it. Two quad elements "
            "give about what three Yagi elements do: about 7.1 dBi in free space in Cebik's models.",
            "Fed at the bottom of the loop it is horizontally polarised. The loops' extra height gives "
            "a slightly lower angle than a Yagi at the same boom height, and many operators find it "
            "quieter on receive.",
            "The feedpoint is about 100 ohms at that spacing: a quarter wave of 75 ohm coax brings it "
            "to 50.",
        ],
        "watch": [
            "It is a big, three-dimensional structure in the wind - eight spreaders for two elements - "
            "and ice loads it heavily.",
            "Its front-to-back is narrow-band: Cebik finds 20 dB holding for about 500 kHz on 10 m. Set "
            "the reflector for the part of the band you use.",
            "The SWR rises much faster below resonance than above it - cut a little long.",
        ],
        "better": [
            "Spacing trades gain for front-to-back: Cebik's models run from 0.125 wavelength (7.2 dBi, "
            "about 24 dB) to 0.2 (6.8 dBi), with the best front-to-back near 0.16.",
            "Height first, as with any horizontal beam.",
        ],
    },
    # Verticals with a direction, and the one with gain all round. Figures
    # are the cited sources'; where they disagree the range is given.
    "phased2": {
        "title": "Two phased verticals - aimed by the feed, not a rotator",
        "height": (0, 0, 10),
        "polarisation": "vertical",
        "source": "DF6QV, \"4-Square Antenna in Theory and Practice\" (2014), section 1.1; L. B. Cebik "
                  "W4RNL, \"Don't Be Phased By Phasing\", QRP Quarterly, January 1998",
        "why": [
            "Two quarter-wave verticals a quarter wavelength apart, the rear one fed 90 degrees behind the "
            "front. Toward the front the two waves arrive in step and add; toward the back they arrive half "
            "a cycle apart and cancel. The pattern is a cardioid, and swapping which one is delayed turns "
            "it round - a beam with no rotator.",
            "The gain is \"slightly less than 3 dB\" over one vertical (DF6QV), at the low angles a vertical "
            "works DX at - on 80 and 160 m, where a rotatable beam is out of the question.",
        ],
        "watch": [
            "The phasing is the antenna. Each vertical draws a different feed impedance because of the "
            "other, and getting equal currents in them is what the quarter-wave feed lines - W7EL's "
            "current-forcing method - are for. Equal lengths of coax to each will not do it.",
            "Each vertical wants its own radials, and the two sets overlap; they are bonded where they "
            "cross.",
            "The deep null is narrow-band: Cebik finds over 40 dB at the ideal current and phase, holding "
            "over only part of a band.",
        ],
        "better": [
            "Switch the delay to the other element and the cardioid points the other way.",
            "Four in a square, fed in turn, cover all four quadrants: the 4-square.",
        ],
    },
    "foursquare": {
        "title": "4-square - four phased verticals, switched to four headings",
        "height": (0, 0, 10),
        "polarisation": "vertical",
        "source": "Comtek ACB-4 Four-Square Arrays manual, Rev 4b (2017); DF6QV, \"4-Square Antenna in "
                  "Theory and Practice\" (2014)",
        "why": [
            "Four quarter-wave verticals on the corners of a square a quarter wavelength on a side, fed "
            "through a hybrid coupler so the array fires across a diagonal, switched to any of the four. "
            "The low-band DX station's antenna: the gain of a beam at a vertical's low angle, turned by a "
            "switch.",
            "Comtek gives 4 dB over a single vertical, more than 20 dB front to back over 120 degrees, and "
            "a lobe about 92 degrees wide; higher figures are quoted for well-built arrays (K3LC models "
            "5.4 dBi over good ground on 80 m).",
        ],
        "watch": [
            "It takes ground: on 160 m the square and its radials cover about 400 by 400 ft, on 80 m about "
            "200 by 200.",
            "Symmetry matters - Comtek asks for the elements to match within a foot - and every vertical "
            "wants a full radial field.",
            "The hybrid coupler dumps the imbalance into a load resistor; a hot load means the array is "
            "not balanced.",
        ],
        "better": [
            "Listen with it first: its front to back on receive is the reason most people build one.",
            "Elevated radials on short masts work if the ground cannot be dug.",
        ],
    },
    "deltaloop": {
        "title": "Delta loop - a full-wave triangle, vertically polarised",
        "height": (0.05, 10, None),
        "polarisation": "vertical",
        "source": "L. B. Cebik W4RNL, \"SCV Polarized Wire Antennas: The Delta Branch\" and \"Antennas "
                  "from the Ground Up\" No. 19 (archived at q82.uk/cebik)",
        "why": [
            "A wavelength of wire in a triangle hung from one high support, apex up, fed a quarter of the "
            "way round from the apex so the current makes it vertically polarised. It fires broadside to "
            "the triangle, both ways, at a low angle - a vertical's low angle with no radials.",
            "About 3.3 dBi in free space (Cebik, 40 m), more than a dipole; over ground its lobe sits near "
            "20 degrees with the base 20 ft up.",
            "One support: a tree or a mast holds the apex and the two lower corners are tied off low.",
        ],
        "watch": [
            "About 115 ohms at the feed: a quarter wave of 75 ohm coax brings it near 50.",
            "One band. Its harmonics are not where a dipole's are.",
            "The lower corners carry voltage; keep them above head height.",
        ],
        "better": [
            "Turn the triangle's face toward where you want to work - it fires through the triangle, not "
            "along it.",
            "Raise the base: Cebik's figures gain a little and lower the angle a few degrees from 10 ft to "
            "30.",
        ],
    },
    "collinear": {
        "title": "Collinear vertical - two sections in phase, gain all round",
        "height": (0, 15, None),
        "polarisation": "vertical",
        "source": "L. B. Cebik W4RNL, \"Improved Antenna Performance for VHF FM\" and \"The Case of the "
                  "Curly Collinear\" (archived at q82.uk/cebik)",
        "why": [
            "A five-eighths wave section stacked over a lower one, a phasing coil between them so the two "
            "radiate in step. It is still all round; the gain comes from flattening the pattern - power "
            "that a single vertical sends up into the sky goes toward the horizon instead.",
            "About 3 dB over a quarter-wave ground plane in Cebik's models (3.25 dB on 6 m, 2.6 to 2.9 at "
            "435 MHz): the most a single all-round antenna gets, and why repeaters use them.",
        ],
        "watch": [
            "Flatter means less high-angle coverage: a station close by and below on a hillside can be in "
            "the thinner part of the pattern.",
            "The advertised gain of a single five-eighths is not reached over real ground, Cebik notes; "
            "the collinear's is closer to its claim.",
        ],
        "better": [
            "Height is everything on VHF: the horizon moves out with the square root of it.",
        ],
    },
    "whip": {
        "title": "Loaded mobile whip",
        "height": (0, 4, 12),
        "polarisation": "vertical",
        "why": [
            "A quarter wave on 40 m is 33 feet and does not fit on a car, so a "
            "coil replaces the missing wire electrically. What is left is a "
            "short radiator that resonates where it should.",
            "It works, and the reason it works at all is worth understanding: "
            "you are trading efficiency for a length that fits, deliberately, "
            "and knowing the size of the trade is what lets you improve it.",
        ],
        "watch": [
            "A shortened antenna has a tiny radiation resistance - a few ohms "
            "on 80 m - so the loss resistance in the coil, the connections and "
            "the ground path is what most of the power goes into. Efficiency, "
            "not SWR, is the thing to work on. A perfect 1:1 can be a perfect "
            "match into a heater.",
            "The vehicle is the other half of the antenna. A bad bond between "
            "the mount, the body and the exhaust does more damage than the "
            "coil.",
            "It is sharp. Moving a hundred kilohertz can be enough to need "
            "retuning, which is why continuously tunable screwdriver antennas "
            "exist.",
        ],
        "better": [
            # Lakeview's instruction sheet, on where the whip goes: the higher
            # and more central the better; trunk lip on a sedan, mirror or
            # luggage rack on a van or RV, roof on a pickup with a metal cap;
            # a bumper is the poorest choice and a van's or pickup's rear
            # bumper worst of all, since the whip runs alongside the body.
            "Mount it high and central, and never alongside the body: the "
            "maker's own sheet puts a trunk-lip mount on a sedan, a mirror or "
            "rack mount on a van or RV and a roof mount on a pickup with a "
            "metal cap, and calls the bumper the poorest choice - a rear "
            "bumper on a van or pickup has the whip running parallel to a "
            "wall of steel.",
            "If tuning will not bring it under 1.5:1, the maker's answer is a "
            "capacitor from the feedpoint to ground - 1000 V, roughly 450-600 "
            "pF on 40 m, 200-300 on 20 m, 900-1200 on 75 m - then recheck "
            "resonance, because the match moves it. A tuner at the rig does "
            "the same and widens the usable span up to three times.",
            "Know which one you are working, because this antenna does both, and they are not the same contact. Close in it is ground wave - vertically polarised, hugging the surface, tens of miles of it, and the one kind of propagation a horizontal wire cannot manage at all. The contacts that surprise people are the other kind: a short vertical launches at a low angle, so what little it radiates leaves flat and comes back off the F layer hundreds or thousands of miles out. Working across the country from a moving car on 20 m is not ground wave - it is the ionosphere, reached by an antenna that is inefficient but aimed right. Being inefficient and being short-ranged are different failures, and this antenna only has the first.",
            "Move the coil up the whip. Center loading beats base loading by "
            "a decibel or two, because it puts current where the radiating "
            "happens.",
            "Bond the vehicle properly, then mount as high and as central as "
            "the car allows - a roof beats a bumper by more than any coil "
            "change.",
        ],
    },
    # The handheld's own antenna (DUCK_LOSS_DB, below the table). The measured figures are G4ILO's (Julian
    # Moss, "2m HT antenna shootout", 23 April 2011): relative power at
    # 145 MHz from the same radio, read on a field-strength counter, the
    # Yaesu VX-8GR's supplied duck the reference. A quarter-wave telescopic
    # whip was 3 dB up on it; the Kenwood TH-D72's duck and a 2 inch stubby
    # each 5 dB down; an 8 inch helical level with it. So against the
    # quarter wave, about 3 dB down for a good full-size duck and about 8 for
    # a stubby - the range W1UT gives (Utah VHF Society training, 2026:
    # "-6 to -8 db"). The length range, 4 to 15 percent of a wavelength, is
    # Wikipedia's "Rubber ducky antenna" article.
    "duck": {
        "title": "Rubber duck - the handheld's own antenna",
        "height": (0, 5, 6),
        "polarisation": "vertical",
        "source": "Julian Moss G4ILO, \"2m HT antenna shootout\" (amateurradio.com, 23 April 2011), "
                  "measured at 145 MHz; W1UT, Utah VHF Society training, 30 June 2026",
        "why": [
            "A quarter wave of wire wound into a spring a few inches long and sealed in rubber: "
            "a normal-mode helix, resonant at a length a pocket can carry. A full-size duck is about "
            "15 percent of a wavelength, a stubby as little as 4.",
            "It is half an antenna. The other half is the radio's case and the hand and arm holding "
            "it, which is why the same duck works differently held, clipped to a belt and standing "
            "on a desk.",
        ],
        "watch": [
            "Measured against a quarter-wave whip on the same radio at 145 MHz, G4ILO found a good "
            "full-size duck about 3 dB down and a two-inch stubby about 8 dB down. Five watts into that "
            "stubby did what a watt and a half did into the good duck, and what less than one did "
            "into the quarter wave.",
            "A good SWR is not a good antenna. The coil's loss is in the match, so a duck can read "
            "1.2:1 on the analyzer and still be the weakest antenna in the drawer. The analyzer tells "
            "you where it is resonant, and the hand moves even that.",
            "A dual-band duck is a compromise on both bands, and one sold for a scanner or a "
            "business radio may be resonant well away from the amateur band. G4ILO found the TH-D72's "
            "own duck resonant near 158 MHz.",
        ],
        "better": [
            "A quarter-wave whip on the same connector is the cheapest real improvement: about 3 dB "
            "over a good duck in G4ILO's measurement, the same as doubling the power. A longer whip "
            "does better still, and is more to carry.",
            "Hold the radio upright and up, away from the body: the duck is vertically polarised, "
            "a repeater's antenna is too, and a radio held flat or at the waist throws much of that "
            "away.",
            "For anything past the local repeater, a duck is the antenna to replace, not to tune. "
            "A J-pole or a ground plane on a mast, or a small Yagi held by hand, is a different "
            "radio.",
        ],
    },
    # Two mobile whips back to back on a dipole mount: the "hamstick dipole".
    # The single whip above needs the vehicle body or a set of radials to
    # work against, and in a car park, a condo or an attic there is neither;
    # a second whip is the other half of the antenna, and the ground drops
    # out of the circuit. The measured figures in the text are Virginia RACES'
    # (Cuccio NB3O and Harris KE4SKY, 2001-02, "Hamstick Dipole Is A
    # Practical and Portable Limited-Space HF Antenna"): a pair at 20 ft
    # against a half-wave dipole, 40 m about 10 dB down, 75 m about 18 dB,
    # 20 m about 6 dB below a G5RV; 2:1 SWR bandwidth about 100 kHz on 20 m,
    # 40 on 40 m, 20 on 75 m. Cited rather than derived because a measurement
    # of the real thing beats the formula, and the formula is in the Lab.
    "whipdipole": {
        "title": "Two loaded whips as a dipole - the hamstick dipole",
        "height": (0.15, 12, 30),
        "polarisation": "horizontal",
        "why": [
            "A mobile whip on its own needs a ground - the car body, radials, "
            "a rod - and in a car park, a condo or an attic there is not one. "
            "Two of them back to back on a dipole mount are a dipole, and a "
            "dipole needs no ground at all. That is the whole idea, and it is "
            "why the pair goes up where a single whip cannot.",
            "It is short: sixteen feet tip to tip on a band whose half wave is "
            "66 or 130 ft, so it gives up signal for size exactly as the "
            "single whip does. Virginia RACES measured a pair at 20 ft against "
            "full-size dipoles: 40 m about 10 dB down, 75 m about 18 dB, and "
            "20 m only about 6 dB below a G5RV - and worked European Russia "
            "from a condo balcony with it, which is the other half of the "
            "measurement.",
        ],
        "watch": [
            "Sharp. About 100 kHz between the 2:1 SWR points on 20 m, 40 kHz "
            "on 40 m, 20 kHz on 75 m; a tuner in the rig roughly doubles the "
            "usable span without much loss. Moving from the phone to the CW "
            "end of 40 m means sliding both stingers.",
            "One band per pair of whips. Band changes are a whip swap, so "
            "3/8-24 quick-disconnects and a color code by band turn a job "
            "with tools into a push and a twist.",
            "Horizontal and low is an NVIS antenna: at 20 ft on 40 and 75 m "
            "most of what it radiates goes up and comes back down over your "
            "own region, which is the shape emergency traffic usually wants. "
            "On 20 m and up the same pair at that height is a directional "
            "antenna with broadside lobes, so turn it.",
            "The stinger tips are the high-voltage ends, and at head height "
            "on a tripod they are where a bystander walks. Keep people off "
            "them while transmitting.",
        ],
        "better": [
            "Isolate the mount from the mast. Some RF flows down a metal mast "
            "through the grounded side of the bracket and unbalances the "
            "pair - more so on 20 m and up than on 40 and 75, where a 10-20 "
            "ft mast is a short capacitive stub. A fibreglass or PVC top "
            "section and a 1:1 current balun at the feed cure it.",
            "Choke the coax. Without a balun the feedline joins the antenna, "
            "the tuning moves with its length and RF gets into the rig - the "
            "\"hot chassis\" that shows up as distorted audio. Half a dozen "
            "turns of coax a foot across at the mount, or four or five "
            "Fair-Rite 2643102002 cores over it (about 350 ohms on 75 m), "
            "is the fix; the cores go in the go-kit and over the DC leads "
            "too.",
            "Height buys the low bands most. The pair works at 20 ft; higher "
            "than 20 ft improves 40 and 75 m, where it is least efficient.",
            "Two bands on one coax: bolt two dipole mounts together, link "
            "their center posts with #12 wire, hang 40 m whips on one and 75 "
            "on the other, and feed the lower-band mount. The interaction is "
            "minor.",
            "In a car park with nothing to tie to: a folding TV tripod bolted "
            "to a triangle of angle iron, a plank across the open end, and a "
            "front tyre parked on the plank. Five minutes with practice.",
            # The fan-dipole step, built out of the same whips: N1GY's Octopus
            # (QST, December 2007, pp 36-38), as built and documented by Cliff
            # Pulis KE0CP - four pairs on a stacked pair of pot-metal junction
            # boxes, 40/20/15/10, one coax. His slide deck is the source for
            # the figures here: 15 ft across, 18-20 ft up, 1-2 S-units of
            # directivity, 49 countries from Belen, New Mexico, about $382 in
            # 2011 money.
            "Four pairs on one hub is a fan dipole with no wires - the "
            "Octopus (Geoff Haines N1GY, QST December 2007; Cliff Pulis KE0CP "
            "built and documented one). A pair each for 40, 20, 15 and 10 m "
            "at 45 degrees round a stacked pair of outdoor junction boxes, "
            "one coax: center to the four adjacent hot elements, shield to "
            "the four grounded ones, so the hot half and the grounded half "
            "are each one sector. No switching - only the resonant pair "
            "radiates and the rest sit in its near field doing little. Each "
            "pair tunes to near 1:1 on its own, shows one or two S-units of "
            "directivity, and the whole thing is 15 ft across and turns on a "
            "TV rotator. KE0CP worked 49 countries with his at 18-20 ft.",
            "Building the hub: the hot elements sit on 3/8-24 coupling nuts "
            "through insulating shoulder washers (3/8 x 3/4) that center the "
            "bolt in the conduit hole so it cannot ground to the box; the "
            "grounded elements bolt straight to the box and its ground lug. "
            "Mark one element - KE0CP's gray 20 m whip - as the heading "
            "indicator, and color the rotator dial by band, because each "
            "pair is bidirectional and points its own way.",
        ],
    },
    "screwdriver": {
        "title": "Screwdriver - motor-tuned mobile vertical",
        "height": [0, 5, 12],
        "polarisation": "vertical",
        "why": [
            "A loaded whip is resonant on one band. This one moves its own "
            "coil: a motor drives the winding in and out of the form, so the "
            "same antenna is resonant anywhere from 40 m to 10 m - and on the "
            "big ones from 80 - with no tap to change and no tuner to hide "
            "behind. It is named for the cordless screwdriver the first ones "
            "were built out of.",
            "That is a real trick and it is worth having. What it does not do "
            "is make the antenna long. It is the same short radiator with the "
            "same small radiation resistance, and the coil that makes it "
            "resonant is also where a great deal of the power goes.",
        ],
        "watch": [
            "Resonant is not efficient. The motor will find you a 1:1 on any "
            "frequency you like, and a perfect match into a lossy coil is "
            "still a lossy coil. Efficiency climbs steeply with frequency: on "
            "10 m the whip is most of a quarter wave and behaves like one; on "
            "80 m it is largely a heater with an excellent SWR.",
            "It is sharpest exactly where it is least efficient. Reckon on "
            "retuning after a few tens of kilohertz on 40 m and a couple of "
            "hundred on 20 - which is not a fault, it is the reason the motor "
            "is there. ELMER works the figure out for the frequency you are "
            "on rather than quoting one number for the whole decade.",
            "Do not transmit while it is moving. The contact crossing turns "
            "under power arcs, and pitted contacts are how one of these "
            "starts refusing to tune.",
            "When one stops tuning it is nearly always water and corrosion in "
            "the coil rather than the motor. They live on a bumper at 70 mph "
            "in the rain, which is a hard life for a variable inductor.",
            "The vehicle is still the other half of the antenna. A "
            "screwdriver on a badly bonded mount is a good antenna wasted, "
            "exactly as any mobile whip would be.",
        ],
        "better": [
            "A capacitance hat above the coil is the single best thing most "
            "of these can be given. It raises the radiation resistance and "
            "shortens the coil needed to resonate, which is efficiency bought "
            "with a few ounces of wire and a little wind loading.",
            "Get the base up out of the bodywork. A bumper mount low behind a "
            "steel body is shielded from a good part of the world, and height "
            "at the base does more than length at the top.",
            "Counterpoise, on anything that is not a large steel vehicle. A "
            "fibreglass camper, a trailer or a stationary set-up needs "
            "radials laid out, and the difference is not subtle.",
            "Learn roughly where the coil sits for each band. An automatic "
            "controller hunts for minimum SWR, which is fine until it hunts "
            "across a band edge - knowing where it should be is how you catch "
            "that before you key up.",
        ],
    },
    # The two terminated antennas are from the Marine Corps' own field
    # manual, USMC MCRP 3-40.3C (formerly 6-22D), *Antenna Handbook*, 1999:
    # a US government publication, so free to quote and to build from. The
    # figures below are the handbook's; where the handbook has a slip, the
    # entry says what it printed and what it must have meant.
    "tefv": {
        "title": "Terminated end-fed vee (vertical half-rhombic)",
        # A mast, not a fraction of a wavelength: the handbook's is 50 ft
        # and it is the same mast on every band.
        "height": (0, 50, 50),
        "polarisation": "vertical",
        "source": "USMC MCRP 3-40.3C, Antenna Handbook (1999), pp. 4-37 to "
                  "4-39 and 6-14",
        "why": [
            "Half a rhombic stood on its point: one wire up to the top of a "
            "single mast and down the other side, fed at one end against "
            "ground and ended at the other through a resistor to ground. The "
            "ground supplies the missing half, the way it does for a "
            "quarter-wave vertical. The Marines' Antenna Handbook calls it "
            "the vertical half-rhombic; the amateur name is the TEFV.",
            "The resistor is what makes it different from every other wire "
            "here. It soaks up whatever the wire has not radiated by the time "
            "the current gets there, so nothing reflects, the wire has no "
            "resonance, and one antenna covers everything from the lowest "
            "frequency it is long enough for up to 30 MHz with no tuner "
            "work between bands. The handbook rates it 2 to 30 MHz.",
            "It fires one way, off the resistor end, low - a medium-to-low "
            "angle lobe that gets lower and narrower the more wavelengths "
            "long the wire is, which is why the handbook picks it for "
            "medium and long paths. It is only as wide as the mast's guys, "
            "so several can stand side by side pointing different ways.",
        ],
        "watch": [
            "The resistor takes a real share of the power: the handbook "
            "sizes it for half the transmitter's output, and half is about "
            "what it gets. That is 3 dB spent to buy a flat match across "
            "two decades of frequency and a pattern with no back to it. Use "
            "600 ohms, non-inductive - a wirewound resistor is a coil and "
            "undoes the whole idea. The meter bench on the Tools page works "
            "out a bank of small resistors for your power.",
            "The handbook says to make the terminator from \"100-watt, "
            "106-ohm\" resistors without saying how many. Six in series is "
            "636 ohms, which is what it must mean; it is not one resistor.",
            "Both ends need a good ground - the feed's return and the "
            "resistor's. The handbook asks for ground rods or a counterpoise "
            "at each end. A poor ground at the resistor end is a resistor "
            "in series with the resistor.",
            "It wants room: the handbook's tactical size is 500 ft of wire "
            "on a 50 ft mast, and a wavelength at the lowest frequency is "
            "the least that works. Shorter than that it stops being "
            "directional and becomes an expensive way to heat a resistor.",
        ],
        "better": [
            "Point it. Below 12 MHz aim the resistor end at the station; "
            "above 12 MHz the handbook says to aim it \"10 feet to either "
            "side\" of the station, which can only mean degrees - the lobe "
            "of a long wire splits either side of its axis as the band goes "
            "up, and the Lab's plan view shows the split.",
            "Longer, before higher. The handbook includes a 1,000 ft pattern "
            "for anyone who has the room, and the lobe drops and narrows "
            "with every wavelength added; raising the mast changes much "
            "less.",
            "Feed it through a 12:1 balun to 50 ohm coax, or straight from "
            "the radio's coupler: one terminal to the wire, the other to "
            "ground.",
        ],
    },
    # The long horizontal wires: the V and the rhombic. Their patterns are
    # worked out leg by leg in patterns.py, by the same sum as the
    # terminated wires; the V's angle is ATP 6-02.53's Table E-3.
    "vbeam": {
        "title": "V-beam - two long wires in a V",
        "height": (0.5, 20, None),
        "polarisation": "horizontal",
        "source": "ATP 6-02.53 (31 July 2025), E-33 and E-34, Figure E-5 and Table E-3, pp. 90-91",
        "why": [
            "Two long wires from one feed point, spread apart in a V and fed between them. Each leg is "
            "several wavelengths long and throws its lobes at a shallow angle off its own line; lay the "
            "legs at the right angle and the two legs' lobes add along the line that halves the V.",
            "It fires both ways along that line - out past the open end of the V, and back past the "
            "apex - and the Army rates it a medium- to long-range skywave antenna for paths beyond "
            "4,000 km (ATP 6-02.53, E-33). The right angle depends on how many wavelengths long the legs "
            "are: the ATP's Table E-3 gives 90 degrees at one wavelength, 70 at two and 33 at ten, and "
            "the Lab lays it at that angle for the band you ask about.",
            "The gain grows with the legs. Worked out here, two wavelengths of leg is about 7.5 dBi in "
            "free space and four about 9.7: the gain of a good Yagi from two wires, with no rotator - "
            "aimed by where you lay it.",
        ],
        "watch": [
            "The angle suits one band. On another band the legs are a different number of wavelengths and "
            "the best angle moves; for a V used on several bands the ATP says to use \"an apex angle that "
            "is midway between the extreme angles as determined in table E-3\" (E-34).",
            "It is not resonant and its feed is several hundred ohms. Feed it with open-wire or ladder "
            "line to a tuner; coax straight to the apex would carry current on its outside and radiate.",
            "It takes ground: two legs of 140 ft laid at 70 degrees cover about 115 ft from the apex to "
            "the open end and 160 ft across it, with a support at each of the three corners.",
        ],
        "better": [
            "Lay it on the heading you want. The line that halves the V is the beam heading, both ways - "
            "a V laid toward Europe from the east coast also covers the Pacific behind it.",
            "Make it one way with resistors. \"Adding 300 ohm terminating resistors to the far end of each "
            "leg makes the pattern unidirectional (in the direction away from the apex angle)\" (ATP "
            "6-02.53, E-33) - at the cost of the power they take, about half.",
            "Longer legs before more height. Each wavelength of leg narrows and lowers the lobe more than "
            "raising the wires does.",
        ],
    },
    "rhombic": {
        "title": "Rhombic - a terminated diamond of long wires",
        "height": (0.5, 30, None),
        "polarisation": "horizontal",
        "source": "worked out leg by leg here; the design angle is the travelling-wave wire's "
                  "(Kraus, Antennas, ch. 14)",
        "why": [
            "Four long wires in a diamond, fed at one corner and ended through a resistor at the opposite "
            "one, so the wave runs out along both sides and round to the resistor. Each leg is laid so its "
            "own lobe points down the long axis, and the four add up in one direction.",
            "Terminated, it fires one way, toward the resistor, and has no resonance - like the terminated "
            "vee, one feedline covers a wide range of bands. It was the long-haul point-to-point antenna "
            "of the HF era for that reason.",
            "It is the highest-gain wire antenna in this list. With three wavelengths of leg the Lab works "
            "out about 10.8 dBi in free space, after the half of the power the resistor takes.",
        ],
        "watch": [
            "Size. Four legs of three wavelengths on 20 m are 210 ft each, and laid at the design angle the "
            "diamond is about 380 ft long and 175 ft across, on four supports.",
            "The resistor takes about half the power and must be rated for it - non-inductive, and "
            "matched to the antenna's own impedance of several hundred ohms.",
            "The angle is set for one band. Each leg's angle off the long axis is chosen for one leg length "
            "in wavelengths; on other bands the lobe splits or tilts, as the Lab's plan view shows.",
        ],
        "better": [
            "Point the resistor at the target - the rhombic has almost nothing off its back.",
            "Height sets the wave angle: half a wavelength or more for long paths.",
            "Feed it with open-wire line and a tuner or a matching balun to coax.",
        ],
    },
    "termsloper": {
        "title": "Terminated sloping wire",
        "height": (0, 40, 40),
        "polarisation": "vertical",
        "source": "USMC MCRP 3-40.3C, Antenna Handbook (1999), pp. 4-33 to "
                  "4-36",
        "why": [
            "One wire from the top of one support down to near the ground, "
            "with a 600 ohm resistor from its low end to ground. The "
            "simplest antenna in the handbook that has a direction to it, "
            "and it needs one support.",
            "Terminated, it is a travelling-wave antenna like the vee: no "
            "resonance, a flat match from the lowest frequency it is long "
            "enough for upward, and a lobe that fires toward the resistor. "
            "The handbook's sizes run from 45 to over 500 ft; it calls the "
            "short ones poor and the long ones good for medium and long "
            "paths.",
        ],
        "watch": [
            "The handbook's sentence on feeding it reads \"If the wire is "
            "unterminated, feed the antenna at the low end. If a terminating "
            "resistor is used, feed the antenna low end\" - the same end "
            "twice. A terminated wire fires toward its resistor, and the "
            "handbook also says the low end points at the station, so it is "
            "the resistor that goes at the low end and the feed at the top. "
            "The Lab models it that way.",
            "As with the vee, the resistor is sized for half the power, "
            "non-inductive, and wants a real ground under it.",
            "Short, it is not much of anything. Under about a wavelength at "
            "the operating frequency the lobe stands up and the front-to-back "
            "goes; the handbook's 100 ft wire is a 20 m antenna, not an 80 m "
            "one.",
        ],
        "better": [
            "Aim the low end at the station, and lengthen before you raise: "
            "250 ft does more than a taller support.",
            "Feed the top end through a 12:1 balun to coax, or a coupler at "
            "the top of the support.",
            "Unterminated - no resistor - it is the ordinary sloping long "
            "wire: no heat lost, but bidirectional and fussy about length "
            "and matching again. The resistor is what buys the flat match "
            "and the clean back.",
        ],
    },
}

# A good full-size duck's measured gap to a quarter-wave whip on the same
# radio, G4ILO at 145 MHz (TYPES["duck"]). The reach map charges it as power
# that never leaves the radio; a stubby is about 8.
DUCK_LOSS_DB = 3.0


# Whether the antenna somebody has chosen suits what they said they are doing.
# Not to overrule them - they may have one mast, one wire and no choice - but
# because the mismatch is the thing worth knowing, and it is almost always
# polarisation or takeoff angle rather than anything exotic.
WANTS = {
    "local": ("vertical", "FM repeaters and simplex are vertically polarised, "
              "and a horizontal antenna hearing a vertical one loses around "
              "20 dB - more than any amplifier would give back."),
    "weaksignal": ("horizontal", "SSB and CW above 50 MHz are worked "
                   "horizontally polarised, everywhere and by long "
                   "convention. This is the opposite of the FM side of the "
                   "same band."),
}
LOW_ANGLE = {"quarter", "fiveeighth", "groundplane", "jpole", "whip"}
# Terminated wires: a resistor at the far end, a travelling wave, no
# resonance. See patterns.TRAVELLING for how their pattern is worked out.
TRAVELLING = {"tefv", "termsloper"}
# The long horizontal wires, worked out leg by leg like the terminated ones;
# the rhombic is terminated too, the V is not (patterns.to_load).
LONG_WIRES = {"vbeam", "rhombic"}
LONG_WIRE_FEED = ("Not coax to the antenna: the feed is several hundred ohms and not resonant, so "
                  "open-wire or ladder line runs to a tuner, or to a balun and then coax close to "
                  "the shack. Ladder line's loss is small even where the mismatch is large.")


# Near-vertical incidence wants the antenna low, and "low" is a fraction of a
# wavelength rather than a number of feet. These mirror the constants the
# evaluator in the Lab uses, and they have to: the tool told somebody to put an
# inverted-V up at 69 feet for NVIS on 40m and then, three inches further down
# the same page, marked 69 feet as too high for NVIS. Both halves were reading
# the same antenna and only one of them knew what it was for.
NVIS_LOW, NVIS_TARGET, NVIS_HIGH = 0.15, 0.20, 0.25

# An inverted-V does not radiate from its apex. The pattern follows the
# current-weighted mean height, and current is greatest at the center, so the
# mean sits (pi - 2) / pi of the way out along each sloping leg. The apex
# therefore has to be higher than the height you actually want by whatever the
# legs drop - which is why the right apex for NVIS comes out near 35 ft on 40m
# and not the 28 the bare fraction would suggest.
V_CENTROID = (math.pi - 2) / math.pi
DEFAULT_DROOP_DEG = 35.0          # what the Lab's droop slider starts at


# Where to go from here is a different list when the point is to go up.
#
# Every horizontal antenna's improvement advice began "raise it", because for
# distance that is the whole answer and almost nothing else matters. Hung for
# near-vertical incidence it is precisely wrong, and it was being printed under
# a height that had just been chosen to be low - so the tool told somebody to
# put an inverted-V at 35 feet and then, in the next paragraph, to raise it.
# Sites where the antenna stands on something that is not the earth - a
# building, a hull, an airframe - so the low wire's advice does not apply.
ABOVE_GROUND = ("rooftop", "boat", "aircraft")

NVIS_BETTER = [
    "Leave it low. This is the one case in the book where higher is worse: "
    "take it up toward half a wavelength and the lobe splits, and a skip zone "
    "opens between you and the people you put it up to work.",
    "Lay a wire on the ground underneath it instead, a few per cent longer "
    "than the antenna and roughly below it. It acts as a reflector, is worth "
    "a couple of decibels over ordinary soil, and steadies the pattern on "
    "ground that would otherwise be swallowing the downward half.",
    "After that the antenna is not the control any more - the band is. NVIS "
    "works while the frequency stays under the critical frequency, so when it "
    "stops working the answer is a lower band, not a higher mast. The "
    "propagation page says what the critical frequency is right now.",
]


def nvis_height_ft(mhz, kind):
    """How high to hang a horizontal antenna when the point is to go up."""
    wanted = NVIS_TARGET * wavelength_ft(mhz)
    if kind == "invertedv":
        # Half of V_CUT/f, the length each leg actually is.
        leg = V_CUT / 2.0 / float(mhz)
        wanted += V_CENTROID * leg * math.sin(math.radians(DEFAULT_DROOP_DEG))
    # On 160 m a fifth of a wave is 106 ft, which is "deliberately low" only
    # in the arithmetic. NVIS is forgiving of being lower than its ideal - the
    # lobe stays overhead, the ground takes a little more - so the number
    # stops at what people hang wire from, and the site's own cap below it.
    return max(12, min(NVIS_REACH_FT, round(wanted)))


# --- what you have actually got ---------------------------------------------
#
# "Half a wavelength up" is 69 feet on 40m. On a farm that is a mast; in a flat
# it is a daydream, and printing it at somebody in a flat is not advice, it is
# a door closing. Worse, it is the wrong answer: a low antenna is not a broken
# one, it is a different one, and the arithmetic says so plainly. At 25 feet on
# 40m the main lobe is straight up - which makes you a near-vertical station
# whether you meant to be or not, and that is a real capability with a name.
#
# So the height is capped by what somebody can actually do, and the consequence
# is stated as a number rather than softened.
SITES = {
    "tower": {
        "label": "A mast or tower, and room for it",
        "max_ft": None,
        "works": ["Whatever the band calls for. This is the case every book "
                  "is written about."],
        "costs": [],
        "good_at": "everything the textbook says, which is why the textbook "
                   "says it",
    },
    "house": {
        "label": "A house, a garden, some trees",
        "max_ft": 35,
        "room_ft": 150,
        "works": ["A wire from the roofline to a tree, which is most of the "
                  "wire antennas in the world.",
                  "A vertical at the bottom of the garden, where its radials "
                  "can lie under the lawn and it is away from the house wiring."],
        "costs": ["Thirty-five feet is under half a wave below about 14 MHz, "
                  "so on 40m and 80m the takeoff angle stays high. That is a "
                  "regional station on the low bands and a DX one on the high "
                  "ones, from the same wire."],
        "good_at": "20m and up for distance, 40m and 80m for your own region",
    },
    "small": {
        "label": "A small lot or a short garden",
        "max_ft": 22,
        "room_ft": 70,
        "works": ["A low dipole or inverted-V. At this height on the low bands "
                  "it is a near-vertical antenna, which is a capability rather "
                  "than a compromise - it will work the whole state reliably "
                  "when the tower stations are talking over the top of it.",
                  "A quarter-wave vertical, which needs no height at all. It "
                  "wants radials rather than air, and radials fit under grass."],
        "costs": ["On 40m and below the lobe is essentially straight up. "
                  "Chasing DX from here on those bands is fighting the "
                  "geometry; on 20m and up the same wire is a fair performer."],
        "good_at": "regional work on the low bands, and everything normal "
                   "above 14 MHz",
    },
    "attic": {
        "label": "Indoors - the attic or roof space",
        "max_ft": 25,
        "room_ft": 40,
        "works": ["A dipole folded to fit the roof line. Bending the ends down "
                  "or back costs less than not having an antenna.",
                  "Anything on 20m and up, where the wire is short enough to "
                  "fit without folding."],
        "costs": ["A decibel or several into the roof, more with a wet roof, "
                  "and foil-backed insulation or a metal roof stops it dead - "
                  "check before you build.",
                  "Everything in the house is now inside the near field. "
                  "Interference to your own electronics and the RF exposure "
                  "assessment become the limits here, not the antenna."],
        "good_at": "getting on the air at all when nothing outside is allowed",
    },
    "apartment": {
        "label": "A flat - a balcony, or a window",
        "max_ft": 0,
        "works": ["A small magnetic loop. It is tunable, it works indoors, it "
                  "is quiet, and it has deep nulls you can turn onto a noise "
                  "source - which in a block of flats is worth more than gain.",
                  "A wire out of a window, sloping to anywhere it can be tied, "
                  "fed against a counterpoise run along the skirting.",
                  "A short vertical clamped to the balcony rail, with the rail "
                  "itself as the counterpoise.",
                  "Two mobile whips on a dipole mount - a hamstick dipole. It "
                  "needs no ground and no counterpoise, which is what a "
                  "balcony has none of, and a pair has worked Europe from a "
                  "condo on 20 m."],
        "costs": ["No ground and no space, so efficiency is poor and low-angle "
                  "performance is largely out of reach on the low bands.",
                  "The noise floor is usually the real enemy rather than the "
                  "antenna. A city flat can be twenty decibels noisier than a "
                  "field, which costs more than any antenna choice - so a "
                  "quiet antenna beats an efficient one here, and that is why "
                  "the loop is first on the list."],
        "good_at": "20m and up, digital modes, and - if you are high up - "
                   "VHF and UHF from a location most people would envy",
    },
    "mobile": {
        "label": "In the vehicle - mounted on the car or truck",
        # The feedpoint on a roof or a fender sits about here. It is used the
        # same way every other site's cap is: to say what a horizontal antenna
        # would be doing at that height, which on a car is nothing good, and
        # to make the point that height is not the lever here.
        "max_ft": 6,
        "works": ["A loaded whip, which is what this site is for. On 40 m a "
                  "quarter wave is 33 feet and does not fit on a car, so a "
                  "coil stands in for the missing wire and what is left is "
                  "short, sharp and inefficient - deliberately, and knowing "
                  "the size of that trade is what lets you improve it.",
                  "A screwdriver or a tapped coil if you change bands. A "
                  "hamstick is one band and moving a hundred kilohertz can be "
                  "enough to need retuning it.",
                  "VHF and UHF, where a quarter wave is a few inches, the "
                  "whole antenna is full size and efficient, and the car roof "
                  "is a genuinely good ground plane. This is the one place "
                  "where the mobile installation is not a compromise at all."],
        "costs": ["The vehicle is the other half of the antenna, and it is an "
                  "undersized half: a car is about fifteen feet where a 40 m "
                  "quarter wave wants thirty-three. Bond the hood, the trunk, "
                  "the doors and the exhaust to the frame with strap, not "
                  "wire - panels are bolted through paint and are not "
                  "connected at RF until you connect them. A bad bond costs "
                  "more than any coil.",
                  "Most of your power heats the loading coil. Radiation "
                  "resistance on 80 m is a couple of ohms against tens of ohms "
                  "of loss, so a perfect 1:1 can be a perfect match into a "
                  "heater. Efficiency is the thing to work on, and SWR will "
                  "not show it to you.",
                  "The car makes its own noise - alternator, fuel pump, "
                  "ignition, the engine computer. On a quiet band that noise "
                  "floor, not the antenna, is usually what decides whether you "
                  "hear the other station.",
                  "Where it is mounted matters more than what it cost. Center "
                  "of the roof is best and symmetric; a hitch or bumper mount "
                  "puts the whip at the edge and skews the pattern toward the "
                  "far side of the car. Then remember it is up there - "
                  "garages, drive-throughs and low branches all win.",
                  "It is feet from people, so the exposure evaluation is a "
                  "real one here rather than a formality."],
        "good_at": "far more than it has any right to be - a short vertical "
                   "launches low, so the little it radiates leaves flat and "
                   "works distance on 20 m and 40 m, while the ground wave "
                   "covers the near end a home wire flies over",
    },
    "portable": {
        "label": "Nothing at home - I go out",
        "max_ft": 30,
        "works": ["A wire into a tree, or up a fishing pole. Thirty feet in a "
                  "park is easy and beats anything most people manage at home.",
                  "An end-fed half wave, because the feedpoint ends up where "
                  "you are standing and it needs one support.",
                  "Two mobile whips on a dipole mount when there is nothing "
                  "to tie a wire to: sixteen feet on a TV mast, no ground "
                  "needed, up in five minutes, and a fair NVIS antenna on 40 "
                  "and 75 m from a paved car park."],
        "costs": ["It has to go up and come down again every time, so "
                  "everything is a compromise with the walk back to the car."],
        "good_at": "having a better antenna than your house allows, which is "
                   "most of why people do this",
    },
    # A roof is the other urban site: the flat's height without its window,
    # and a square of roof rather than a run of garden - room to turn a
    # small beam, not to stretch a wire. Its height is the building's,
    # asked the way the flat asks for its floor (site_cap).
    "rooftop": {
        "label": "A rooftop - height, and a small square of roof",
        "max_ft": 50,
        "room_ft": 30,
        "works": ["A small beam on a short mast and a rotator: a Yagi or a hexbeam for 20 m and "
                  "up, or a VHF and UHF beam, which is a few feet across. The building is the "
                  "tower, and turning the beam is worth more than the height on top of it.",
                  "A wire made short with coils - a loaded dipole, or two mobile whips on a "
                  "dipole mount - when the low bands' half wave is longer than the roof. The "
                  "coil stands in for the wire that does not fit; Making it fit, below, works "
                  "out the coil for the wire that is up.",
                  "A vertical with a few radials raised off the roof. The roof is not ground - "
                  "membrane, gravel and steel deck all look different to RF - so the radials are "
                  "the ground, lifted clear of it."],
        "costs": ["It is somebody's building. The owner, the lease or the board says yes first, "
                  "and a fixed antenna may need the building's engineer to say where it can sit.",
                  "Lightning and the building's ground: the mast and the feedline are bonded to "
                  "the building's grounding system, and the feedline is grounded where it comes "
                  "inside.",
                  "People walk on roofs. Keep the beam where nobody stands in front of it, and "
                  "do the RF exposure evaluation for the roof as it is used."],
        "good_at": "20 m and up from a small beam at a height a garden station needs a tower "
                   "for, and VHF and UHF from the best seat in the neighborhood",
    },
    # The places people go out to, each named for what it gives: "I go out"
    # above is for not knowing what will be there. A pole is what most
    # people carry - ten meters of telescoping fiberglass, 33 ft - so the
    # field and the shore are capped there, and the trees at what a throw
    # weight reliably gets over a branch.
    "field": {
        "label": "An open field - room to spread out, nothing to tie to",
        "max_ft": 33,
        "works": ["A vertical with its radials spread across the grass. A field has room for as "
                  "many as you care to unroll, a vertical needs no height and leaves the ground "
                  "at a low angle, and a quarter wave on 40 m stands 33 ft - the same telescoping "
                  "pole a wire would hang from.",
                  "An inverted-V or an end-fed half wave from a telescoping fiberglass pole, guyed "
                  "or strapped to a drive-on mount. Thirty-odd feet is a quarter of a wave on "
                  "40 m, a fair NVIS antenna, and half a wave on 10 m.",
                  "The long wires nobody has room for at home: a full-size half wave on 80 m "
                  "between two poles, or a terminated sloper or vee laid out on a pole and stakes "
                  "toward where you want to work."],
        "costs": ["Everything that goes up, you carried and must hold up. A pole standing on its "
                  "own wants guys or a mount, and the wind across an open field finds every weak "
                  "point.",
                  "You and a metal pole are the tallest things for a mile. Take it down when "
                  "thunder is heard, not when the rain starts.",
                  "Ask whose field it is. A park's rules or a farmer's say-so come before the "
                  "first stake goes in."],
        "good_at": "low-angle work from a vertical with a proper radial field, and anything the "
                   "back yard is too small for",
    },
    "trees": {
        "label": "Tall trees - a line thrown over a high branch",
        "max_ft": 60,
        "works": ["A dipole or inverted-V hauled up over a branch fifty or sixty feet up. That is "
                  "half a wave up on 40 m - the height the books draw for working distance - and "
                  "nothing else on this list gets there without a tower.",
                  "An end-fed half wave hanging down from the branch, or sloping from it to a "
                  "stake: one line, one support, and the feed down near the ground where the "
                  "radio is.",
                  "A throw weight on a light line, a slingshot or an air launcher gets the line "
                  "over. Pull a stronger rope up behind it and hang the antenna from that through "
                  "a pulley, so it can come down again without anybody climbing."],
        "costs": ["Once it is up you cannot reach it. Trim the wire on the ground first, and "
                  "leave a halyard - a rope over a pulley - so it can be lowered to adjust.",
                  "Trees move. Tie one end off through a weight or a bungee so a gust swings the "
                  "branch rather than snapping the wire, and expect a rope in the sun to need "
                  "replacing after a few seasons.",
                  "The wire's ends are its high-voltage points. Keep them clear of the leaves - "
                  "wet foliage there costs signal - and out of anybody's reach.",
                  "Throw away from power lines, never over or near one. A line that falls across "
                  "a power line is a path to whoever is holding the other end."],
        "good_at": "height - the one thing that matters most for a horizontal wire on 40 m and "
                   "80 m, and the hardest one to buy",
    },
    "acreage": {
        "label": "Acreage - a farm or a rural lot, room for long wires",
        "max_ft": 40,
        "room_ft": 1000,
        "works": ["A full-size half wave on 160 m or 80 m, end to end: about 260 ft and 130 ft, "
                  "which a town lot never sees and a farm hardly notices.",
                  "A terminated vee or sloper hundreds of feet long, laid toward where you want "
                  "to work. The handbook's 500 ft is one fence line here.",
                  "A Beverage for listening on the low bands: a wire a few feet up, a wavelength "
                  "or more long and terminated at the far end, that hears one way and hears it "
                  "quietly. On a quiet farm it is often the difference between copying a station "
                  "and not.",
                  "Radials as long as you like for a vertical, under a pasture where no mower "
                  "will find them."],
        "costs": ["Long runs mean long feedlines or a remote tuner, and the feedline is where the "
                  "losses hide: a few hundred feet of thin coax on 10 m throws away most of the "
                  "power before it reaches the wire.",
                  "Livestock and machinery. A wire at head height across a field is a hazard to "
                  "both - keep it high, or keep it fenced.",
                  "A long wire in open country gathers lightning. Ground the feedline where it "
                  "comes into the house, and disconnect it when a storm is coming."],
        "good_at": "the low bands, and listening - the quiet of the country is often worth more "
                   "than any antenna",
    },
    "shore": {
        "label": "By salt water - a beach or a shore",
        "max_ft": 33,
        "works": ["A vertical at the water's edge. Salt water is the best ground there is, and a "
                  "vertical standing on it gains several decibels at low angles over the same "
                  "antenna inland - which is why island and park activators set up on the beach. "
                  "The closer to the water the more it gains; a few hundred feet back, most of "
                  "it is gone.",
                  "A quarter wave on a telescoping pole with a few radials lying on the wet sand, "
                  "or a vertical dipole up the pole, which needs no radials at all.",
                  "A horizontal wire works here too, but it gains much less: the sea's gift is at "
                  "the low angles, and a low horizontal wire sends little there."],
        "costs": ["Salt spray gets into every connector and clamp in a weekend. Tape them, and "
                  "rinse the gear in fresh water when you get home.",
                  "The tide. A vertical set at the waterline at low tide can be standing in the "
                  "sea at high tide - look up the tide table first.",
                  "Sand will not hold a stake. Bury a sandbag or use a drive-on mount, and guy "
                  "the pole against the sea breeze."],
        "good_at": "working distance from a vertical and a few watts, where an inland station "
                   "would need a tower",
    },
    "boat": {
        "label": "Afloat - a sailboat or a powerboat",
        "max_ft": 40,
        "means": ("A boat's height is its stay or its whip, and what it stands on matters more "
                  "than how tall it is: a vertical's ground here is the sea itself."),
        "works": ["An insulated backstay on a sailboat: insulators let into the stay make 30 to "
                  "50 ft of it a vertical wire, fed by an automatic tuner at its foot. It is the "
                  "classic blue-water antenna, and it is already up.",
                  "A long whip - 23 ft is the marine standard - with an automatic tuner at its "
                  "base, on a powerboat or a sailboat with no stay to spare.",
                  "Over salt water a vertical is at its best: the sea is the ground the books "
                  "wish they had, and a modest station on a boat works across oceans. The "
                  "Maritime Mobile Service Network meets on 14.300 MHz for exactly this traffic, "
                  "and it is customary to sign /MM after your call."],
        "costs": ["The ground is the hard part. The tuner wants a solid RF ground to the sea - "
                  "copper strap to a bronze through-hull or a ground plate - and a poor one puts "
                  "RF on the instruments, the autopilot and you.",
                  "Interference both ways: the boat's electronics hear the transmitter, and its "
                  "alternator, inverter and refrigeration are your noise floor.",
                  "In another country's waters, that country's rules and its permission apply "
                  "as well."],
        "rules": [("97.11", "97.11(a)", "(a)"), ("97.11", "97.11(b)", "(b)")],
        "good_at": "long-haul HF from a vertical over the best ground there is, and staying in "
                   "touch where the phone gives out",
    },
    "aircraft": {
        "label": "Aloft - in a light aircraft",
        # Height is the aircraft's, and it is not a wire's: nothing on the
        # ground under it shapes the pattern. No cap, and the sentence says
        # what the altitude is worth instead.
        "max_ft": None,
        "means": ("Up here the ground is a mile away and takes no part in the pattern; what the "
                  "height buys is the horizon. At 5,000 ft the radio horizon on VHF is about 100 "
                  "miles out, and at 10,000 ft about 140."),
        "works": ["VHF and UHF, which is where this site shines: a handheld on 2 m simplex is "
                  "heard across several states. Stay on simplex - keyed up at altitude, a "
                  "handheld opens dozens of repeaters at once and ties them all up.",
                  "The handheld's own antenna, inside the cockpit. The airframe shields some of "
                  "it, and that is the trade for not altering the aircraft: an antenna outside "
                  "is a change to the aircraft, for its owner and a mechanic to approve, not the "
                  "radio.",
                  "HF from a light aircraft is rare and hard - an installed antenna or a trailing "
                  "wire approved for that aircraft, and a great deal of noise from the engine "
                  "and avionics. It is customary to sign /AM after your call."],
        "costs": ["The aircraft comes first. The pilot's radios and the controller always outrank "
                  "the amateur one, and if you are the pilot in command, the radio waits for "
                  "cruise.",
                  "On an airliner the answer is no: the airline does not approve it, and the "
                  "rule makes that approval the condition."],
        "rules": [("97.11", "97.11(a)", "(a)"), ("97.11", "97.11(b)", "(b)"),
                  ("97.11", "97.11(c)", "(c)")],
        "good_at": "VHF and UHF simplex over a horizon a hundred miles away - more range from a "
                   "handheld than any mast on the ground gives",
    },
}


def site_rules(site):
    """The rules a site is under, word for word from ELMER's copy of Part 97,
    each with its citation and where to read it. Empty for most sites."""
    from . import explain
    out = []
    for section, citation, starts in (SITES.get(site) or {}).get("rules", []):
        paragraphs = ((explain.part97() or {}).get(section) or {}).get("paragraphs") or []
        quote = next((p for p in paragraphs if p.startswith(starts)), None)
        if not quote:
            log.warning("no paragraph %s in the Part 97 copy for site %s", citation, site)
            continue
        out.append({"citation": "§ " + citation, "quote": quote,
                    "url": f"https://www.ecfr.gov/current/title-47/part-97/section-{section}"})
    return out


def takeoff_deg(height_ft, mhz):
    """Where the main lobe of a horizontal antenna sits, in degrees up."""
    waves = max(0.001, float(height_ft) / wavelength_ft(mhz))
    return math.degrees(math.asin(min(1.0, 1.0 / (4.0 * waves))))


# Where a horizontal wire stops being a low antenna and starts being a ground
# heater. It is a soft edge and it is stated as one: efficiency over real earth
# falls away steadily below about a fifth of a wavelength and is bad by a
# tenth. The number is here so the sentence that uses it can name it.
GROUND_LIMIT = 0.10


def judge_height(kind, mhz, use, yours_ft, suggested_ft):
    """The operator's own height, said plainly beside ELMER's - for
    "Evaluate this setup", which used to overwrite the height somebody could
    actually get with the one ELMER would choose. It is theirs; this says
    what it does and what the other would do, and changes nothing. None when
    no height was given."""
    try:
        yours = float(yours_ft)
    except (TypeError, ValueError):
        return None
    if yours < 0:
        return None
    lam = wavelength_ft(mhz)
    waves = yours / lam
    suggested = float(suggested_ft) if suggested_ft else 0.0
    close = suggested > 0 and abs(yours - suggested) <= max(3.0, 0.15 * suggested)
    shown = ("%g" % round(yours, 1))
    out = {"height_ft": round(yours, 1), "waves": round(waves, 2), "suggested_ft": suggested or None,
           "close": close}
    if kind in LONG_WIRES:
        words = ("The wires at %s ft - %.2f of a wavelength on %g MHz. A long wire's lobe is set by "
                 "how many wavelengths its legs are as much as by its height; the pattern on this "
                 "page is drawn for both." % (shown, waves, mhz))
    elif kind in TRAVELLING:
        words = ("The mast at %s ft. A terminated wire's lobe is set mostly by how many "
                 "wavelengths of wire it has, and much less by the mast; the pattern on this "
                 "page is drawn for your mast." % shown)
        if suggested and not close:
            words += " The handbook's mast is %g ft." % suggested
    elif TYPES.get(kind, {}).get("polarisation") == "horizontal":
        angle = round(takeoff_deg(yours, mhz)) if yours > 0 else 90
        out["takeoff_deg"] = angle
        if waves < GROUND_LIMIT:
            words = ("At %s ft - %.2f of a wavelength on %g MHz - this wire is close enough to the "
                     "ground that much of its power warms the earth: below about a tenth of a "
                     "wavelength the efficiency falls away. It fires nearly straight up, which is "
                     "what NVIS wants, at a cost in signal." % (shown, waves, mhz))
        else:
            words = ("At %s ft - %.2f of a wavelength on %g MHz - this wire's main lobe is about "
                     "%d degrees up." % (shown, waves, mhz, angle))
        if close:
            words += " That is about where ELMER would put it."
        elif suggested:
            theirs = round(takeoff_deg(suggested, mhz))
            out["suggested_takeoff_deg"] = theirs
            if yours < suggested:
                words += (" ELMER would aim for %g ft, where it is about %d degrees up. Yours fires "
                          "higher, which favors the nearer contacts - the county and the region - "
                          "over distance." % (suggested, theirs))
            else:
                words += (" ELMER would aim for %g ft, where it is about %d degrees up. Yours fires "
                          "lower, which favors distance%s." % (
                              suggested, theirs,
                              " - and the nearer stations regional work is for get quieter"
                              if use == "regional" else " over the near ring"))
    else:
        words = ("A vertical's lobe stays low whatever its height, so %s ft changes its angle "
                 "little; height buys a clearer horizon, above the roofs and trees round it, and "
                 "on VHF a longer line of sight." % shown)
        if suggested and not close:
            words += " ELMER's figure for it is %g ft." % suggested
    out["words"] = words + " Everything on this page is worked out for your height."
    return out


# A balcony is on a floor, and the floor is the height. The ground floor's
# rail is about four feet up; each storey adds about ten. The tenth floor is
# ninety-odd feet above the street, which on 20 m is a tower's height for
# the takeoff angle and on VHF is a horizon most people would envy - and it
# is above most of the street's noise, though not the building's own.
STOREY_FT = 10
RAIL_FT = 4


def floor_height_ft(floor):
    """How high a balcony rail is on this floor: 1 is the ground floor."""
    try:
        n = max(1, min(120, int(floor)))
    except (TypeError, ValueError):
        n = 1
    return RAIL_FT + STOREY_FT * (n - 1)


# A roof antenna stands on a short mast: the roof is the floors times a
# storey, and a mast clears the parapet and the people on the roof.
ROOF_MAST_FT = 10


def roof_height_ft(floors):
    """How high an antenna on the roof is, for a building of this many floors."""
    try:
        n = max(1, min(120, int(floors)))
    except (TypeError, ValueError):
        n = 1
    return STOREY_FT * n + ROOF_MAST_FT


def site_cap(site, floor=None):
    """The height a site allows, in feet: the site's own cap, or for a flat
    the floor its balcony is on. None means no cap."""
    spec = SITES.get(site)
    if not spec:
        return None
    if site == "apartment" and floor:
        return floor_height_ft(floor)
    if site == "rooftop" and floor:
        return roof_height_ft(floor)
    return spec["max_ft"]


# How far a wire can run in a straight line here, in feet - the other half
# of what a site allows. The heights were always there; the length was not,
# and a small lot was handed 250 ft of terminated wire on 160 m without a
# word. These are what such a place usually offers end to end, not a survey
# of anybody's: a city lot's back yard, a suburban garden's diagonal, the
# length of a roof space. A site without one - the tower "and room for it",
# the field, the car, the balcony - is not held to a length here.
ROOM_NOTE = ("usually about %d ft end to end - if yours is longer, it is "
             "yours that counts")


def room_ft(site):
    """The longest straight run a site usually offers, or None."""
    return (SITES.get(site) or {}).get("room_ft")


def footprint_ft(kind, mhz, height_ft=None, length_ft=None, droop_deg=None, end_ft=None):
    """How much ground this antenna covers in a straight line, in feet, or
    None where length is not what it asks of a site (a vertical wants
    radials under the grass, a beam a mast, a whip a car).

    A dipole is its whole length, 468/f; an inverted-V its legs laid out at
    their droop; an end-fed half wave the same 468/f run out from the feed;
    a full-wave loop a square a quarter wave on a side. A terminated wire is
    its legs from the mast top down to its end posts, TW_END_FT up - so the
    same 250 ft is a shorter run from a taller mast, which is the one thing
    about it the operator can change without buying wire."""
    mhz = float(mhz)
    half = 468.0 / mhz
    if kind in ("dipole", "bowtie", "efhw"):
        return round(half)
    if kind == "invertedv":
        droop = DEFAULT_DROOP_DEG if droop_deg is None else float(droop_deg)
        return round(V_CUT / mhz * math.cos(math.radians(droop)))
    if kind == "loop":
        return round(1005.0 / mhz / 4.0)
    if kind in LONG_WIRES:
        # From the feed corner to the far end, along the long axis: the V's
        # legs at its apex angle, the rhombic's two legs a side at theirs.
        from . import patterns
        leg = float(length_ft or patterns.TRAVELLING[kind]["length_ft"])
        leg_wl = leg / wavelength_ft(mhz)
        if kind == "vbeam":
            half = patterns.vbeam_apex_deg(leg_wl) / 2.0
            return round(leg * math.cos(math.radians(half)))
        half = patterns.rhombic_half_apex_deg(leg_wl)
        return round(2.0 * leg * math.cos(math.radians(half)))
    if kind in ("tefv", "termsloper") and length_ft:
        ends = TW_END_FT if end_ft is None else float(end_ft)
        rise = max(0.0, float(height_ft or 0.0) - ends)
        if kind == "tefv":
            leg = float(length_ft) / 2.0
            return round(2.0 * math.sqrt(max(0.0, leg * leg - min(rise, leg) ** 2)))
        length = float(length_ft)
        return round(math.sqrt(max(0.0, length * length - min(rise, length) ** 2)))
    return None


# The end posts a terminated wire comes down to, as the Lab draws them
# (lab.js TW_END_FT): the resistor and the feed are that far off the ground.
TW_END_FT = 6.0


# Room left at each end of a straight run for the knot, the insulator and the
# rope: a wire is never strung tip to tip across the whole lot.
FIT_MARGIN_FT = 2.0
# The lowest an end is worth bringing a wire to, for somebody bending one:
# head height and a bit, out of reach.
END_CLEAR_FT = 8.0
# #14 wire, the Lab's default conductor: its radius in feet, for the loading
# figures below.
WIRE_RADIUS_FT = 0.064 / 2.0 / 12.0


def loading_uh(mhz, leg_ft):
    """The inductance, microhenries, that resonates a leg this short as a
    quarter wave - a coil at the feed end of each leg of a shortened dipole,
    or at the base of a short vertical. The short-monopole approximation:
    the leg is a transmission line of characteristic impedance
    60 (ln(2l/a) - 1), and the coil supplies the reactance its shortness
    leaves, Z0 / tan(beta l). A starting figure for winding a coil and
    trimming it, not a design; moved out along the leg a coil needs more
    and radiates better."""
    lam = wavelength_ft(mhz)
    bl = 2.0 * math.pi * leg_ft / lam
    if bl >= math.pi / 2.0 or leg_ft <= 0:
        return None
    z0 = 60.0 * (math.log(2.0 * leg_ft / WIRE_RADIUS_FT) - 1.0)
    return z0 / math.tan(bl) / (2.0 * math.pi * mhz)


def fit(kind, mhz, site, height_ft=None, length_ft=None, droop_deg=None, end_ft=None):
    """Whether this antenna goes up where somebody lives, lengthwise, and if
    the straight run is short, how to get it up anyway. None where the site
    sets no length or the antenna asks none of it.

    A short lot is a problem to solve, not a verdict. It used to say "It does
    not fit" and offer a line each of "bend it" and "load it" - which reads
    as the program giving up, and is no use to somebody standing in the
    garden with the wire. So every way is worked out for this wire on this
    lot: how much runs straight and where the rest goes, the droop that gets
    a V in and where its ends land, the coil each leg wants, an inverted-L
    up the support and along, a loop stretched to the lot's shape.
    """
    room = room_ft(site)
    need = footprint_ft(kind, mhz, height_ft, length_ft, droop_deg, end_ft)
    if not room or not need:
        return None
    label = SITES[site]["label"]
    out = {"need_ft": need, "room_ft": room, "fits": need <= room,
           "site_note": ROOM_NOTE % room}
    if out["fits"]:
        return out
    band = f"{mhz:g} MHz"
    h = float(height_ft) if height_ft else None
    indoors = site == "attic"
    roof = site == "rooftop"
    along = "the rafters" if indoors else "the parapet" if roof else "the fence"
    run = max(10.0, room - 2 * FIT_MARGIN_FT)          # the straight run the lot gives
    out["words"] = (f"Straight, this wants about {need} ft, and {label[0].lower() + label[1:]} is "
                    f"{ROOM_NOTE % room}. It goes up anyway - here is how, for this wire:")
    ways = []

    if kind in ("dipole", "bowtie", "invertedv", "efhw"):
        wire = (V_CUT if kind == "invertedv" else 468.0) / mhz
        if kind == "invertedv" and h:
            leg = wire / 2.0
            want = math.degrees(math.acos(min(1.0, run / wire)))
            ends = h - leg * math.sin(math.radians(want))
            if ends >= END_CLEAR_FT and want <= 70:
                # Steep enough to come in whole.
                ways.append(f"Droop it to {want:.0f} degrees. The legs then span {run:.0f} ft and the "
                            f"ends come down to {ends:.0f} ft from a {h:.0f} ft apex - tie them off "
                            "there, out of reach, since the ends are the high-voltage points.")
            elif h > END_CLEAR_FT:
                # Not whole: slope each leg to head height at the lot's edge,
                # and run the rest along it at that height.
                slope = math.degrees(math.atan((h - END_CLEAR_FT) / (run / 2.0)))
                if droop_deg is not None and float(droop_deg) < slope:
                    slope = float(droop_deg)
                on = (run / 2.0) / math.cos(math.radians(slope))
                at = h - (run / 2.0) * math.tan(math.radians(slope))
                rest = leg - on
                if rest > 0:
                    ways.append(f"Bend the ends. Slope each leg down at {slope:.0f} degrees to the "
                                f"edge of the lot, {on:.0f} ft of wire reaching {at:.0f} ft up, and run "
                                f"the last {rest:.0f} ft of each along {along} at that height, or back "
                                "toward the middle a few feet out from the wire. The sloping part "
                                "near the apex carries the current and does nearly all the radiating; "
                                f"it is still a half wave and still resonates on {band}. Cut long and "
                                "trim on the analyzer.")
        tail = (wire - run) / 2.0 if kind != "efhw" else wire - run
        if tail > 0 and not (kind == "invertedv" and h):
            down = max(0.0, (h or 0.0) - END_CLEAR_FT) if h else 0.0
            down = min(down, tail)
            rest = tail - down
            where = (f"straight down {down:.0f} ft toward the ground"
                     + (f", then the last {rest:.0f} ft along {along} or back toward the middle, a few "
                        "feet out from the wire" if rest >= 1 else "")
                     if down >= 1 else
                     f"along {along} at a right angle, or back toward the middle a few feet out "
                     "from the wire")
            if kind == "efhw":
                ways.append(f"Bend it. Run {run:.0f} ft straight from the feed and take the last "
                            f"{tail:.0f} ft {where}. An end-fed will take almost any shape - up a "
                            "tree, along a fence, round a corner - and still resonate; the straight "
                            "part does most of the radiating, so give it the height.")
            else:
                ways.append(f"Bend the ends. Run the middle {run:.0f} ft straight - that is where the "
                            f"current is, and where nearly all the radiating is done - and take the "
                            f"last {tail:.0f} ft of each end {where}. It is still a half wave and "
                            f"still resonates on {band}; it comes out a little short of the book "
                            "figure, so cut long and trim on the analyzer.")
        if kind != "efhw":
            leg = run / 2.0
            uh = loading_uh(mhz, leg)
            if uh:
                ways.append(f"Load it. Keep it to {run:.0f} ft end to end and put a coil in each "
                            f"leg: about {uh:.0f} µH at the feed end of each, as a starting figure - "
                            "moved out along the leg it needs more and radiates better. Loading costs "
                            "bandwidth and a little loss, and it is how most short low-band dipoles are "
                            "built.")
        if mhz < 10.0:
            q = 234.0 / mhz
            up = h or 0.0
            if up and up + run >= q:
                ways.append(f"Go up, then along: an inverted-L. A quarter wave on {band} is {q:.0f} ft: "
                            f"{up:.0f} ft up the support and {q - up:.0f} ft along the lot, fed at the "
                            "bottom against radials or a counterpoise. On the low bands it is the "
                            "classic small-lot antenna, and the vertical part is the part that gets "
                            "out.")
            elif up:
                short = q - up - run
                uh = loading_uh(mhz, up + run)
                ways.append(f"Go up, then along: an inverted-L. {up:.0f} ft up the support and {run:.0f} ft "
                            f"along the lot is {up + run:.0f} ft, {short:.0f} ft short of a quarter wave on "
                            f"{band}" + (f"; about {uh:.0f} µH at the base makes up the difference" if uh else "")
                            + ", fed against radials or a counterpoise. On the low bands it is the classic "
                            "small-lot antenna.")

    if kind == "loop":
        per = 1005.0 / mhz
        side = per / 2.0 - run
        if side > 0 and side <= run:
            ways.append(f"Stretch it to the lot. A loop is any shape that closes: {run:.0f} ft by "
                        f"{side:.0f} ft is the same {per:.0f} ft of wire as the square, and takes "
                        "the lot's length instead of a square's.")
        ways.append("Make it a triangle, or stand it on a corner - one high support and two low "
                    "ones - and the footprint is not a square any more.")

    if kind in ("tefv", "termsloper"):
        rise = max(0.0, float(height_ft or 0.0) - (TW_END_FT if end_ft is None else float(end_ft)))
        if kind == "tefv":
            longest = 2.0 * math.sqrt((room / 2.0) ** 2 + rise ** 2)
        else:
            longest = math.sqrt(room * room + rise * rise)
        mast = round(height_ft or 0)
        article = "an" if str(mast)[0] == "8" or mast in (11, 18) else "a"
        waves = longest / wavelength_ft(mhz)
        if waves >= 1.0:
            ways.append(f"Shorten it to fit. The longest terminated wire this room takes from {article} "
                        f"{mast} ft mast is about {round(longest)} ft - {waves:.1f} wavelengths here. "
                        "Shorter than the handbook's, it is less directional and more of the power "
                        "ends in the resistor, and it still works.")
        else:
            # A terminated wire under a wavelength is the resistor's antenna,
            # as the type's own caution says - so the length the lot takes is
            # said with the band it does suit, not offered for this one.
            suits = wavelength_ft(1.0) / longest
            ways.append(f"Shorten it to fit, for a higher band. The longest terminated wire this room "
                        f"takes from {article} {mast} ft mast is about {round(longest)} ft - "
                        f"{waves:.2f} of a wavelength on {mhz:g} MHz, where it wants at least one; this "
                        f"short, it mostly heats the resistor. That length is a wavelength on about "
                        f"{suits:.0f} MHz, so it is a fine antenna for the upper bands.")
        ways.append("Go taller. A taller mast shortens the run for the same wire: the legs come "
                    "down more steeply.")

    ways.append("Measure corner to corner. The diagonal is longer than the side"
                + ("" if indoors or roof else ", and a wire can cross over the house") +
                " - the straight run that counts is the one you actually have.")
    if mhz < 10.0 and roof:
        ways.append("Or stand it up. A vertical needs height rather than length, and a few radials "
                    "raised a foot or two off the roof are its ground - the roof itself is not one.")
    elif mhz < 10.0 and not indoors:
        ways.append("Or stand it up. A vertical needs height rather than length, and its radials fit "
                    "under the grass - on the low bands it is the usual answer to a small lot.")
    out["instead"] = ways
    return out


# The lowest a wire is worth hanging at all. Twelve to sixteen feet is
# what most people actually manage between two supports; eight is below
# that and still somebody's real garden, and under it the table would be
# offering heights nobody builds.
LOWEST_WORTH_HANGING_FT = 8.0


def reach_for(site, floor=None):
    """How high this person can actually get a wire, in feet.

    None only where there genuinely is no ceiling, which is one site: a
    mast or a tower, chosen deliberately by somebody who has one.

    With nothing said, the answer is not "the sky". It is DIPOLE_REACH_FT -
    the far edge of what tall trees give - because a table of heights is
    something an operator builds from, and a landmark at two hundred and
    seventy-six feet is not a choice they have. It is somebody else's grain
    bin. A rooftop in Manhattan is higher than any of this and is reached
    the honest way, by saying so: the flat's floor picker puts the tenth
    storey near a hundred feet.

    A cap of nought - a flat with no floor named yet - used to read as no
    cap at all, so the one person with the least height in the world was
    shown the most.
    """
    if site == "tower":
        return None
    cap = site_cap(site, floor)
    return cap if cap else DIPOLE_REACH_FT


def reality(kind, mhz, wanted_ft, site, floor=None, have_ft=None):
    """What that height means where somebody actually lives.

    Returns None when the site imposes nothing, so the ordinary case stays
    uncluttered.

    `have_ft` is the height the operator says they have. A site's cap is
    what such a place usually allows; somebody on a small lot with a 40 ft
    support has 40 ft, and was told "what fits here is 22 ft" and offered
    22 in place of their own. As with the lot's length, if theirs is
    higher, it is theirs that counts.
    """
    spec = SITES.get(site)
    if not spec:
        return None
    cap = site_cap(site, floor)
    if cap is not None and have_ft and site != "apartment":
        cap = max(cap, float(have_ft))
    out = {"site": site, "label": spec["label"], "works": list(spec["works"]),
           "costs": list(spec["costs"]), "good_at": spec["good_at"],
           "wanted_ft": wanted_ft, "max_ft": cap, "capped": False,
           "rules": site_rules(site)}
    if spec.get("means"):
        out["means"] = spec["means"]
    if site == "rooftop" and floor:
        out["floors"] = max(1, int(floor))
    if site == "apartment" and floor:
        n = max(1, int(floor))
        out["floor"] = n
        out["floor_ft"] = cap
        # A flat on a floor is a different place from a flat on the ground.
        # The height the balcony gives is real height for the pattern; the
        # window still says how long the wire can be, and the noise is still
        # the city's - less of the street's, all of the building's.
        waves = cap / wavelength_ft(mhz)
        if TYPES.get(kind, {}).get("polarisation") == "horizontal" and cap > 0:
            angle = takeoff_deg(cap, mhz)
            out["takeoff_deg"] = round(angle)
        horizon_km = 4.12 * (cap * 0.3048) ** 0.5
        if n == 1:
            out["means"] = ("The ground floor: the rail is about %d ft up, which is no height "
                            "at all for the pattern, so the balcony's antenna is the one that "
                            "does not need height - the loop, or the rail as a counterpoise."
                            % cap)
        elif waves >= 0.25:
            out["means"] = ("The %s floor puts the rail about %d ft above the street - %.2f of a "
                            "wavelength on %g MHz, which is the height a garden station puts a "
                            "mast up to get. A horizontal wire here fires at about %d degrees, "
                            "DX territory; a vertical on the rail sees a radio horizon %d km "
                            "out on VHF. The window still sets how long the wire can be and the "
                            "building's own noise is still with you, but the street's is "
                            "below you now, and that is the trade a high floor makes."
                            % (_ordinal(n), cap, waves, mhz, round(takeoff_deg(cap, mhz)), round(horizon_km)))
        else:
            out["means"] = ("The %s floor puts the rail about %d ft above the street - %.2f of a "
                            "wavelength on %g MHz, so on this band it is height enough to lift "
                            "the pattern off the ground, not enough to make it a low-angle "
                            "antenna; on VHF the same rail sees a radio horizon about %d km out. "
                            "Above some of the street's noise, inside all of the building's."
                            % (_ordinal(n), cap, waves, mhz, round(horizon_km)))
        out["good_at"] = (spec["good_at"] if n < 4 else
                          "VHF and UHF from a height most people would envy, and 20 m and up "
                          "at a takeoff angle a garden station would need a mast for")
        out["height_ft"] = cap
        return out
    if cap is None or wanted_ft <= cap:
        out["height_ft"] = wanted_ft
        return out
    out["capped"] = True
    out["height_ft"] = cap
    if TYPES.get(kind, {}).get("polarisation") == "horizontal" and cap > 0:
        angle = takeoff_deg(cap, mhz)
        out["takeoff_deg"] = round(angle)
        waves = cap / wavelength_ft(mhz)
        if waves < GROUND_LIMIT:
            # "Low is a capability" is true at a fifth of a wavelength and a
            # lie at a twentieth. Below about a tenth the pattern argument
            # stops being the point: the ground underneath is absorbing the
            # near field faster than the antenna can radiate it, and telling
            # somebody they have built a fine NVIS station is not honest.
            out["means"] = (
                "At %d ft on %g MHz this is %.2f of a wavelength up, and that "
                "is low enough that the pattern is no longer the problem - the "
                "ground under it is. Below about a tenth of a wave the earth "
                "absorbs the near field faster than the wire radiates it, and "
                "several decibels go into warming the soil. A deliberately low "
                "wire for regional work wants a fifth of a wavelength, %d ft "
                "here; this is a good deal less than that. It makes contacts, "
                "and the ways to get more out of it are height, a wire on the "
                "ground beneath it as a reflector, a vertical, which needs no "
                "height - or a mode that needs fewer decibels: CW wants about "
                "7 dB less than SSB, and FT8 about 28."
                % (cap, mhz, waves, round(NVIS_TARGET * wavelength_ft(mhz))))
            return out
        out["means"] = (
            "At %d ft on %g MHz the main lobe sits %d degrees up, not the %d "
            "it would at %d ft. That is not a broken antenna, it is a "
            "different one: %s. Work with it rather than against it - the "
            "contacts it makes easily are the ones the tower stations are "
            "talking over the top of."
            % (cap, mhz, round(angle), round(takeoff_deg(wanted_ft, mhz)),
               wanted_ft,
               "it goes up and comes down over your own region"
               if angle > 55 else
               "it favors a first hop rather than a long one"))
    return out


def suits(kind, use, mhz):
    """Whether this antenna is the right shape for this intention."""
    spec = TYPES.get(kind)
    if not spec:
        return None
    if kind == "duck" and mhz < 28.0:
        return {"verdict": "out of its range",
                "note": "A rubber duck is made for VHF and UHF, where a quarter wave is a couple of "
                        "feet or less and a spring a few inches long can stand in for it. On HF the "
                        "same idea is a loaded whip, and the radio's case is far too small to be the "
                        "other half of it."}
    want = WANTS.get(use)
    if want and spec["polarisation"] != want[0]:
        return {"verdict": "wrong shape",
                "note": "A %s is %s polarised and %s. %s Nothing else you do "
                        "to this antenna will get that back."
                        % (spec["title"].lower(), spec["polarisation"], use,
                           want[1])}
    if kind in LONG_WIRES:
        if mhz > 30.0:
            return {"verdict": "out of its range here",
                    "note": "Worked out here for HF. On VHF the same shapes are a few feet of rod, and a "
                            "Yagi does the job on a boom."}
        if use == "regional":
            return {"verdict": "wrong shape for the near end",
                    "note": "Long wires fire low, at the shallow angles long paths leave at; the county "
                            "wants a low dipole firing straight up."}
        if use in ("dx", "digital"):
            return {"verdict": "well suited",
                    "note": "Low and narrow along its heading - the gain of a beam from wire, aimed by "
                            "where it is laid."}
        return None
    if kind in TRAVELLING:
        # Polarised vertically, like the verticals, but nothing like them
        # in what they are for: a long wire with a direction and a low
        # lobe, which is a DX antenna and not a county one.
        if mhz > 30.0:
            return {"verdict": "out of its range",
                    "note": "The handbook rates it 2 to 30 MHz. Above that "
                            "hundreds of feet of wire is dozens of "
                            "wavelengths, the lobe is a pencil pointing into "
                            "the ground, and a beam does the job in a "
                            "fraction of the space."}
        if use == "regional":
            return {"verdict": "wrong shape for the near end",
                    "note": "A terminated wire fires low and one way, which is "
                            "what medium and long paths want and the opposite "
                            "of near-vertical incidence. The handbook it comes "
                            "from names only a low dipole and the AS-2259 for "
                            "NVIS; for the county, hang a dipole low beside it."}
        if use in ("dx", "digital"):
            return {"verdict": "well suited",
                    "note": "Low, one way, and flat across every band it is "
                            "long enough for. Point the resistor end where you "
                            "want to work; the price is the half of the power "
                            "the resistor keeps."}
    if use == "regional":
        if kind in LOW_ANGLE:
            # True about the skywave and only half the story. A vertical is
            # the one antenna with a ground wave worth having, so it covers
            # the near end that a low horizontal wire reaches over the top of.
            # Saying only "wrong shape" contradicts every operator who has
            # made contacts down the road on a mobile whip.
            reach = ""
            try:
                from . import groundwave
                km = groundwave.useful_range_km(mhz, 100.0, "average")
                if mhz > groundwave.SURFACE_WAVE_MAX_MHZ:
                    # Different radio entirely up here. Saying "ground wave"
                    # about a 2 m contact is the wrong name for the right
                    # distance, and the wrong name is what sticks.
                    reach = (" Up here none of that is the question anyway: "
                             "above about 30 MHz there is no ionospheric "
                             "return to be under and no surface wave worth "
                             "the name, so what you work is line of sight and "
                             "whatever diffracts over the edge of it. Height "
                             "and terrain decide that, not takeoff angle.")
                elif km:
                    reach = (" What it does have is a ground wave - about %d "
                             "miles of it here at 100 W over average ground, "
                             "vertically polarised and hugging the surface. "
                             "That is the near end a low wire flies straight "
                             "over, and it is the one thing a horizontal "
                             "antenna cannot do at all."
                             % round(km / 1.609))
            except Exception:
                pass
            return {"verdict": "wrong shape for the far end",
                    "note": "Near-vertical incidence needs the signal going "
                            "up, and a %s puts it out along the ground - which "
                            "is the one direction that does not come back down "
                            "a few hundred miles away.%s"
                            % (spec["title"].lower(), reach)}
        return {"verdict": "works, hung low",
                "note": "For regional work hang it deliberately low, around a "
                        "fifth of a wavelength. This is the one case where low "
                        "is the right answer rather than a compromise, and "
                        "getting it up near half a wave puts a skip zone "
                        "between you and the people you are trying to work."}
    if use == "dx" and spec["polarisation"] == "vertical":
        # The thing a vertical is genuinely best at, and the reason a nine-foot
        # whip on a moving car works distance that a wire in a garden does not.
        # It is not that the whip is efficient - it is badly inefficient - it
        # is that what little it radiates leaves at the right angle.
        return {"verdict": "well suited",
                "note": "A vertical needs no height to get a low takeoff "
                        "angle: it has one by its shape, against the ground "
                        "rather than above it. Low angle is what distance "
                        "wants, which is why a short loaded whip on a car "
                        "works stations a horizontal wire in a garden cannot "
                        "reach - not because it is efficient, it is not, but "
                        "because the little it does radiate leaves at the "
                        "right angle. Spend the effort on the ground system, "
                        "which is where the loss is."}
    if use == "dx" and kind in ("dipole", "invertedv", "bowtie", "loop"):
        return {"verdict": "works, hung high",
                "note": "For distance the height is the whole argument: it "
                        "sets the takeoff angle, and a wire antenna below a "
                        "quarter wave is shouting at the sky above it however "
                        "well it is made."}
    if use == "satellite" and kind != "yagi":
        return {"verdict": "wrong shape",
                "note": "A pass is overhead and moving, and a fixed antenna "
                        "has a null exactly where the pass is best. This wants "
                        "something small you can point and twist by hand."}
    return {"verdict": "suits it", "note": ""}


def _ordinal(n):
    return "%d%s" % (n, "tsnrhtdd"[(n // 10 % 10 != 1) * (n % 10 < 4) * n % 10::4])


def for_type(mhz, kind, use=None, site=None, floor=None, have_ft=None):
    """How to use the antenna somebody has actually chosen.

    The other half of `recommend`. That one answers "what should I put up";
    this answers "I have one of these, now what" - which is the question
    somebody asks once they own an antenna, and the one the tool used to
    answer by recommending a dipole instead.
    """
    mhz = float(mhz)
    spec = TYPES[kind]
    use = use if use in USES else default_use(mhz, kind)
    # The height follows what the antenna is being used for, not only what it
    # is. Half a wavelength is right for distance and wrong for the county.
    # Not where there is no earth under it to hang low over: a wire on a
    # twelve-storey roof was told "leave it low" and to lay a reflector on the
    # ground beneath it.
    hanging_low = (use == "regional" and spec["polarisation"] == "horizontal"
                   and site not in ABOVE_GROUND)
    if hanging_low:
        height = nvis_height_ft(mhz, kind)
    else:
        # floor_ft, not floor: `floor` is which floor a flat is on, and a
        # local of the same name once shadowed it - a ground-floor flat was
        # told it was on the twentieth, the dipole spec's floor in feet.
        fraction, floor_ft, ceiling = spec["height"]
        height = _height(mhz, fraction, floor_ft, ceiling)
    # And then what is actually possible where somebody lives. The ideal
    # height is worth knowing; a number they cannot reach is worth less than
    # the truth about the one they can.
    where = reality(kind, mhz, height, site, floor, have_ft)
    if where:
        height = where["height_ft"]
    fit = suits(kind, use, mhz)
    # A bought whip has no length to cut, but it does have a whip to slide,
    # and the maker printed a chart for where to start. Read here for the
    # single whip and the pair alike - it is the same whip either side.
    tuning = None
    if kind in ("whip", "whipdipole"):
        from . import whipbuild
        tuning = whipbuild.stinger_inches(mhz)
        if tuning:
            tuning = dict(tuning, note=whipbuild.CHART_NOTE,
                          pair=(kind == "whipdipole"))
    return {
        "mhz": mhz, "use": use, "use_label": USES[use],
        "wavelength_ft": round(wavelength_ft(mhz), 1),
        "type": kind, "chosen": True,
        "tuning": tuning,
        "title": spec["title"],
        "height_ft": height,
        "polarisation": spec["polarisation"],
        "why": list(spec["why"]),
        "watch": list(spec["watch"]),
        "better": (NVIS_BETTER + list(spec.get("better_nvis", []))
                   if hanging_low else list(spec["better"])),
        "fit": fit,
        "reality": where,
        "nvis": use == "regional" and spec["polarisation"] == "horizontal",
        "alternative": None,
        "feedline": LONG_WIRE_FEED if kind in LONG_WIRES else _feedline(mhz),
        "context": frequency_context(mhz),
    }


# --- how high, for the feed to match --------------------------------------
#
# A horizontal dipole's feedpoint resistance is not 73 ohms. It is 73 ohms in
# free space; over the ground it swings with height, because the wire sees its
# own reflection - the image antenna, carrying the opposite current - and the
# two couple. At a tenth of a wave up it is about 22 ohms; it crosses 50 near
# 0.16 of a wave, which is the one height where coax matches it with nothing
# in between; it peaks near 98 ohms at 0.35 of a wave, which is the worst
# match to 50 ohm coax you can arrange; it comes back through 73 at half a
# wave, dips to 58 at 0.6, and settles toward 73 as the ground gets further
# away. The period is half a wavelength. KC9SP called it cyclical, and it is.
#
# Worked from the mutual impedance of two parallel half-wave dipoles, which is
# the standard result (Kraus), with the cosine integral done here in plain
# Python so that no unit needs scipy for it. It is the
# perfect-ground curve: over real ground the swings are smaller and shift a
# little, so these are the heights to start looking, not the height to stop
# at. The pattern changes with height too, and that is elsewhere on the page.
_EULER_GAMMA = 0.57721566490153286061


def _ci(x):
    """The cosine integral Ci(x), in plain Python.

    Ci(x) = gamma + ln x + sum_{k>=1} (-1)^k x^(2k) / (2k (2k)!). The
    series converges for every x; the question is only whether the terms get
    large enough on the way to eat the double's precision. The largest
    argument this module ever asks for is about 17 - a dipole a full
    wavelength up - where the biggest term is near 10^5 against an answer
    near 0.1, which double precision carries with ten digits to spare. It
    used to be scipy's, and scipy is 30 MB that Raspberry Pi OS happens to
    have and a clean install does not; the fleet should not depend on that
    for one integral.
    """
    if x <= 0:
        raise ValueError("Ci is defined for x > 0")
    if x > 40:
        # Asymptotic, for completeness: nothing here reaches it.
        f = (1 / x) * (1 - 2 / x**2 + 24 / x**4 - 720 / x**6)
        g = (1 / x**2) * (1 - 6 / x**2 + 120 / x**4 - 5040 / x**6)
        return f * math.sin(x) - g * math.cos(x)
    total, term, k = 0.0, 1.0, 0
    x2 = x * x
    while True:
        k += 1
        # term_k = (-1)^k x^(2k) / (2k)!, built from term_{k-1}
        term *= -x2 / ((2 * k - 1) * (2 * k))
        piece = term / (2 * k)
        total += piece
        if k > 4 and abs(piece) < 1e-17 * max(1.0, abs(total)):
            break
        if k > 400:                                   # pragma: no cover
            break
    return _EULER_GAMMA + math.log(x) + total

FREE_SPACE_OHMS = 73.13
# The half-wave's own reactance, with its resistance its self-impedance in
# free space (Kraus): the real-ground image below mixes the two.
FREE_SPACE_X = 42.5


def _si(x):
    """The sine integral Si(x), in plain Python, as _ci is:
    Si(x) = sum_{k>=0} (-1)^k x^(2k+1) / ((2k+1) (2k+1)!)."""
    if x == 0:
        return 0.0
    if x > 40:
        f = (1 / x) * (1 - 2 / x**2 + 24 / x**4 - 720 / x**6)
        g = (1 / x**2) * (1 - 6 / x**2 + 120 / x**4 - 5040 / x**6)
        return math.pi / 2 - f * math.cos(x) - g * math.sin(x)
    total, term, k = x, x, 0
    x2 = x * x
    while True:
        k += 1
        term *= -x2 / ((2 * k) * (2 * k + 1))
        piece = term / (2 * k + 1)
        total += piece
        if k > 4 and abs(piece) < 1e-17 * max(1.0, abs(total)):
            break
        if k > 400:                                   # pragma: no cover
            break
    return total


def _mutual_x(d_wavelengths, half_length=0.5):
    """Mutual reactance of side-by-side thin half-wave dipoles, ohms (Kraus)."""
    k = 2.0 * math.pi
    r = math.hypot(d_wavelengths, half_length)
    return -30.0 * (2.0 * _si(k * d_wavelengths)
                    - _si(k * (r + half_length)) - _si(k * (r - half_length)))


def _mutual_r(d_wavelengths, half_length=0.5):
    """Mutual resistance of side-by-side thin half-wave dipoles, ohms."""
    k = 2.0 * math.pi
    r = math.hypot(d_wavelengths, half_length)
    return 30.0 * (2.0 * _ci(k * d_wavelengths)
                   - _ci(k * (r + half_length)) - _ci(k * (r - half_length)))


# An inverted V is not a dipole hung crooked, and the program says so in two
# places already - patterns.py, "the droop pulls the feedpoint down to about
# 50 ohms", and the Lab's own note, "the droop changes the pattern and the
# feedpoint". The heights table then printed the flat dipole's 73 ohms under
# a heading that said inverted V.
#
# These are the textbook figures for a half-wave V in free space: 73 ohms
# flat, near 50 at 45 degrees of droop, near 40 at 60. A smooth curve through
# the three, the same way radialZ() in the Lab does it for drooping radials,
# and for the same reason - so the slider moves the number the note claims,
# rather than the note asserting one thing beside a table that says another.
# It is a fit through published values, not a modelled result, and the
# comment is here so nobody mistakes it for one.
def v_free_space_ohms(droop_deg):
    """A half-wave inverted V's free-space feedpoint resistance, ohms."""
    x = max(0.0, min(90.0, float(droop_deg))) / 90.0
    return FREE_SPACE_OHMS - 36.0 * x - 21.0 * x * x


# An inverted V is cut about 5% short of a flat dipole - its drooping legs
# load it - so its overall length is V_CUT/f feet, the figure the Lab's table
# prints, and each leg half that. The Lab's ends-and-droop geometry, its
# drawing and this module all cut the same wire; this took a leg of 234/f,
# a flat dipole's, while the table said to cut 222.5/f.
V_CUT = 445.0
# Against a wavelength of 983.571/f a leg is this fraction of a wave whatever
# the band, and the drop below the apex is too.
V_LEG_WL = V_CUT / 2.0 / 983.571


def v_centroid_drop_wl(droop_deg):
    """How far below its apex an inverted V behaves as though it hangs.

    The pattern follows the current-weighted mean height and current is
    greatest at the center, so the mean sits V_CENTROID of the way out
    along each sloping leg. At the Lab's default droop this is about a
    twentieth of a wavelength - fifteen feet on 80 m, which is the whole
    difference between a wire that works and one that does not.
    """
    return V_CENTROID * V_LEG_WL * math.sin(math.radians(max(0.0, min(90.0, float(droop_deg)))))


def feedpoint_resistance(height_wavelengths, droop_deg=0.0, mhz=None, ground="average"):
    """A half-wave's feedpoint resistance at this height, ohms.

    `height_wavelengths` is the height of the wire itself - for a V, the
    height it behaves as though it hangs at, which is not its apex; see
    v_centroid_drop_wl(). None if the height is too low to mean anything.

    With no `mhz` it is over perfect ground: the wire's own 73 ohms less its
    coupling to a perfect mirror image of itself, the textbook curve - which
    falls toward nothing as the wire comes down, because a perfect mirror
    cancels it. No yard is a perfect mirror. With `mhz`, the image is
    weighted by the ground's own reflection at that frequency
    (patterns.fresnel, straight down): weaker and turned in phase, so it
    cannot cancel the wire, and the resistance levels off instead of
    falling to zero. Z = Z11 + Gamma Z12(2h), the reflection-coefficient
    image; Gamma = -1 gives the textbook. What it leaves out is the soil's
    own loss in the near field, which below about a tenth of a wave adds
    more resistance still - so near the ground this is a floor, not the
    figure, and the curve says so.

    The droop lowers the free-space figure, and the ground's own term is
    scaled with it: the image couples to a drooping wire more weakly than
    to a flat one, and in the same proportion to a first approximation.
    """
    if height_wavelengths <= 0.02:
        return None
    base = v_free_space_ohms(droop_deg) if droop_deg else FREE_SPACE_OHMS
    scale = base / FREE_SPACE_OHMS
    d = 2.0 * height_wavelengths
    if not mhz or ground == "perfect":
        return base - _mutual_r(d) * scale
    from . import patterns
    gamma, _ = patterns.fresnel(math.pi / 2.0, float(mhz), ground)
    z12 = complex(_mutual_r(d), _mutual_x(d)) * scale
    return base + (gamma * z12).real


def feed_r_at(kind, wire_height_wl, droop_deg=0.0, mhz=None, ground="average"):
    """The feed resistance of this antenna at this height, where the heights
    table knows it: a half-wave dipole or inverted V, over perfect ground.
    None for anything else, and for a wire too low to mean anything.

    `wire_height_wl` is the wire's own height - for a V, the height it
    behaves as though it hangs at, below its apex (v_centroid_drop_wl). The
    Lab's SWR curve and the build sheet ask here, so they read the same
    resistance the heights table prints for the same height."""
    if kind not in ("dipole", "invertedv"):
        return None
    return feedpoint_resistance(wire_height_wl, droop_deg if kind == "invertedv" else 0.0,
                                mhz=mhz, ground=ground)


def _swr_into_50(r):
    return max(r, 50.0) / min(r, 50.0)


# Where the curve does something worth knowing, in wavelengths. Found once by
# scanning the curve rather than typed in, so they cannot drift from it.
def _landmarks(droop_deg=0.0, mhz=None, ground="average"):
    """Where the curve does something, in wavelengths of *wire* height.

    A V's droop moves all of them: the free-space figure it returns to is
    lower, so "back at its free-space 73 ohms" is not 73 and the crossings
    are not in the same places. Scanned for the droop asked about rather
    than taken from the flat one.
    """
    hs = [i / 1000.0 for i in range(40, 1001)]
    # over the real ground when the band is known, as the curve is drawn;
    # the textbook's perfect ground when it is not
    rs = [feedpoint_resistance(h, droop_deg, mhz=mhz, ground=ground) for h in hs]
    natural = v_free_space_ohms(droop_deg) if droop_deg else FREE_SPACE_OHMS
    marks = []
    for i in range(1, len(hs) - 1):
        a, b, c = rs[i - 1], rs[i], rs[i + 1]
        if (a - 50.0) * (b - 50.0) <= 0 and a != b:
            marks.append(("match", hs[i], b, "feed near 50 ohms - coax matches it with nothing in between"))
        if (a - natural) * (b - natural) <= 0 and a != b:
            marks.append(("natural", hs[i], b,
                          f"back at its free-space {round(natural)} ohms"))
        if b > a and b > c:
            marks.append(("peak", hs[i], b, "the high point: the worst match to 50 ohm coax on the way up"))
        if b < a and b < c:
            marks.append(("dip", hs[i], b, "a shallow dip"))
    # The first "natural" crossing sits a hair above the match and says nothing
    # the match does not; keep landmarks that are at least 0.03 wave apart.
    kept = []
    for m in marks:
        if not kept or m[1] - kept[-1][1] >= 0.03:
            kept.append(m)
    return kept


_LANDMARKS = _landmarks()
# Scanning is a thousand evaluations; the slider moves a degree at a time and
# the table is drawn on every move, so each droop is scanned once.
_LANDMARK_CACHE = {0: _LANDMARKS}


def landmarks_for(droop_deg=0.0, mhz=None, ground="average"):
    deg = int(round(float(droop_deg or 0)))
    key = deg if not mhz else (deg, round(float(mhz), 2), ground)
    if key not in _LANDMARK_CACHE:
        if len(_LANDMARK_CACHE) > 64:
            _LANDMARK_CACHE.clear()
            _LANDMARK_CACHE[0] = _LANDMARKS
        _LANDMARK_CACHE[key] = _landmarks(deg, mhz, ground) if mhz else _landmarks(deg)
    return _LANDMARK_CACHE[key]


# Where else a wire is resonant, and why it depends on where you feed it.
#
# A wire n half-waves long has a voltage maximum at each end and a current
# maximum in the middle of every half-wave. Where the feed sits decides
# which multiples are any use:
#
#   end-fed     the end is a voltage maximum at *every* multiple, so each
#               one is a high impedance the 49:1 can match. This is the
#               whole reason a 40 m end-fed hears 20, 15 and 10, and the
#               reason people buy them.
#   center-fed  the center is a current maximum on odd multiples and a
#               current *null* on even ones. At twice the fundamental a
#               dipole's feedpoint is thousands of ohms: a 40 m dipole
#               works 15 m and not 20 m, which surprises people yearly.
#   quarter     a base-fed quarter wave is the same story a step down -
#               odd multiples only, so 3f and 5f.
#
# Loaded antennas are left out on purpose. A coil is a lump of inductance
# at one frequency and a different one at the next, so a screwdriver or a
# loaded whip has no orderly harmonic series to show.
# A loop is deliberately absent. A full-wave loop does have resonances
# above its fundamental, but where the feed lands on them depends on where
# it was tapped and on the loop's shape, and this would be guessing.
HARMONIC_SERIES = {
    "efhw": "every",
    "dipole": "odd", "invertedv": "odd", "bowtie": "odd",
    "quarter": "odd", "groundplane": "odd",
}

# Why each kind has the series it has, in the words the note uses.
HARMONIC_WHY = {
    "efhw": "fed at the end, and the end is a voltage maximum at every multiple",
    "dipole": "fed at the center, where only the odd multiples put current",
    "invertedv": "fed at the center, where only the odd multiples put current",
    "bowtie": "fed at the center, where only the odd multiples put current",
    "quarter": "fed at the base, which is a current maximum only on the odd quarter-waves",
    "groundplane": "fed at the base, which is a current maximum only on the odd quarter-waves",
}

# The harmonics of a real wire are near the multiples and not on them: the
# end effect that shortens the fundamental counts for less as the wire gets
# electrically longer, so the higher resonances creep *up*. It is why a wire
# cut at the bottom of 40 m lands inside the higher bands and one cut at the
# top can fall off the end of them.
#
# This does not pretend to a figure for the creep. It flags the harmonics
# that sit in the top half of the band they land in, because those are the
# ones the creep carries out of it - which is the part an operator can act
# on, by cutting the wire a little long.
#
# A fixed margin in megahertz was tried and is wrong: 30 m is fifty
# kilohertz wide and 10 m is seventeen hundred, so any one figure either
# flags everything on the narrow bands or nothing on the wide ones. Half a
# band is half a band whatever its width.


def harmonics(kind, mhz, most=5):
    """Where else this antenna is resonant, and whether anybody may use it.

    Each entry is a multiple of the fundamental with the band it lands in,
    or None when it lands between bands - which is the useful half of the
    answer. A 40 m end-fed is a four-band antenna; a 30 m one is not, and
    it is the same wire cut differently. Nobody should have to work that
    out with a calculator to find out which to build.

    Returns [] for an antenna with no orderly series - anything loaded, and
    anything that is not a plain wire.
    """
    from . import bandplan
    series = HARMONIC_SERIES.get(kind)
    if not series or not mhz:
        return []
    out = []
    for n in range(2, most + 2):
        if series == "odd" and n % 2 == 0:
            continue
        f = float(mhz) * n
        if f > 148.0:                    # past 2 m nobody is using a wire's harmonic
            break
        band = bandplan.band_at(f)
        name = band["name"] if band else None
        high_half = bool(band) and f >= (band["low"] + band["high"]) / 2.0
        out.append({"n": n, "mhz": round(f, 3), "band": name,
                    "near_edge": high_half})
    return out


def harmonic_words(kind, mhz):
    """The harmonics in a sentence, or None when there is nothing to say."""
    rows = harmonics(kind, mhz)
    if not rows:
        return None
    useful = [r for r in rows if r["band"]]
    if not useful:
        return ("Nothing else lands in a band: its harmonics fall between "
                "them, so this one is the band it was cut for and no more.")
    said = ", ".join(f"{r['band']} ({r['mhz']:.3f})" for r in useful)
    why = HARMONIC_WHY.get(kind, "by where it is fed")
    return f"Also resonant in {said} - {why}."


def mismatch_loss_db(swr):
    """What an SWR costs in power not accepted, in dB - the honest size of
    a mismatch, which is small: 1.5:1 is 0.18 dB, 2:1 is 0.5 dB."""
    swr = max(1.0, float(swr))
    rho = (swr - 1.0) / (swr + 1.0)
    return -10.0 * math.log10(1.0 - rho * rho)


def height_curve(mhz, step=0.01, top=1.0, top_ft=None, droop_deg=0.0, ground="average"):
    """The whole story against height, for a graph: the feedpoint
    resistance, the SWR that means into 50 ohm coax, and where the main
    lobe points, every hundredth of a wave up.

    `top_ft` ends it a little above the height this operator can reach,
    rather than at a full wavelength. On 80 m a wavelength is two hundred
    and seventy-eight feet, and a graph drawn to there spends four fifths
    of its width on heights nobody is going to build, squeezing the part
    that matters into the first inch.

    It starts at LOWEST_WORTH_HANGING_FT for the same reason: a hundredth
    of a wave is a foot and a half on 10 m, which is not a height, it is a
    trip hazard.
    """
    lam = wavelength_ft(mhz)
    drop = v_centroid_drop_wl(droop_deg) if droop_deg else 0.0
    if top_ft:
        # a third again above the reach, so the ground beyond it can be
        # shaded and seen to be shaded rather than simply missing. The
        # reach is an apex height - it is what the trees give - so the
        # drop comes off it before it becomes a wire height.
        top = min(top, max(2.0 * step, (float(top_ft) * 1.33) / lam - drop))
    start = max(0.04, LOWEST_WORTH_HANGING_FT / lam)
    if top <= start:
        # The reach is below anything worth hanging - a wire on the car, or
        # a balcony rail. Draw what there is rather than nothing: that the
        # whole of the available height sits down here is the finding.
        start = max(0.005, top * 0.25)
    # A hundredth of a wave is nearly three feet on 80 m, so a short garden
    # capped at twenty-two would be drawn from half a dozen points and look
    # like a decision rather than a curve. The step follows the range.
    span = max(0.0, top - start)
    while span / step < 24 and step > 0.0005:
        step /= 2.0
    # Walked by index rather than by adding: accumulating a hundredth of a
    # wave ninety-two times drifts, and the last point came out at 0.99 of
    # a wavelength instead of the whole one it was asked for.
    # Starting at a height rather than at a round fraction leaves the grid
    # offset, so the last step lands short of the top: the curve is drawn
    # to the height it was asked for, not to the nearest step below it.
    heights = [start + i * step
               for i in range(int(math.floor((top - start) / step + 1e-9)) + 1)]
    if heights and top - heights[-1] > step / 8.0:
        heights.append(top)
    out = []
    for h in heights:
        r = feedpoint_resistance(h, droop_deg, mhz=mhz, ground=ground)
        textbook = feedpoint_resistance(h, droop_deg)
        if r is not None:
            # Plotted against the apex, because that is the height on the
            # slider and the one somebody can measure; the resistance and
            # the angle are the wire's own, at the height it behaves at.
            out.append({"wavelengths": round(h + drop, 2),
                        "ft": round((h + drop) * lam, 1),
                        "wire_ft": round(h * lam, 1),
                        "ohms": round(r, 1), "swr": round(_swr_into_50(r), 2),
                        "ohms_perfect": round(textbook, 1),
                        "takeoff": round(takeoff_deg(h * lam, mhz), 1)})
    return out


def match_versus_height(mhz, wanted_ft, unit=None):
    """Why the height to aim for is not the height where the coax matches
    - in the numbers, so nobody has to take it on trust. The match is worth
    a fraction of a decibel; the takeoff angle is worth the contact. And an
    antenna receives exactly the way it transmits, so the same height that
    puts the signal out low brings the far signals in."""
    lam = wavelength_ft(mhz)
    match = next((m for m in landmarks_for(0, mhz) if m[0] == "match"), None)
    if match is None or wanted_ft <= 0:
        return None
    match_ft = round(match[1] * lam)
    r_wanted = feedpoint_resistance(wanted_ft / lam, mhz=mhz)
    if r_wanted is None:
        return None
    swr_wanted = _swr_into_50(r_wanted)
    loss = mismatch_loss_db(swr_wanted)
    low_angle = takeoff_deg(match_ft, mhz)
    high_angle = takeoff_deg(wanted_ft, mhz)
    return (f"Why not the {units.say_ft(match_ft, unit)} where the coax matches? Because the match is worth "
            f"almost nothing and the angle is worth everything. At {units.say_ft(wanted_ft, unit)} the feed is "
            f"about {round(r_wanted)} ohms, SWR {swr_wanted:.1f} - which costs {loss:.2f} dB, less "
            f"than a tenth of an S-unit. At {units.say_ft(match_ft, unit)} the main lobe points "
            f"{'straight up' if low_angle >= 85 else f'{low_angle:.0f} degrees up'} - a cloud warmer; "
            f"at {units.say_ft(wanted_ft, unit)} it is {high_angle:.0f} degrees, which is "
            f"where DX comes from. And an antenna receives exactly the way it transmits: the height "
            f"that puts your signal out low is the height that brings the far ones in. Take the "
            f"height; let the SWR be {swr_wanted:.1f}.")


def matching_heights(mhz, reach_ft=None, droop_deg=0.0, ground="average"):
    """The heights worth knowing about for a horizontal wire on this band.

    Each with the feedpoint resistance there, the SWR that means into 50 ohm
    coax, and whether it is within what the site allows - because a height
    the garden cannot reach is worth knowing about and not worth aiming at.

    `droop_deg` makes it an inverted V's table rather than a flat dipole's,
    and the two are not the same list. The heights given are the *apex* -
    what somebody hauls up and can measure from the ground - while the
    resistance at each is the wire's own, worked out at the height the V
    behaves as though it hangs at, which is the apex less the centroid
    drop. Hand a V a flat dipole's table and every figure in it is for an
    antenna nobody has.
    """
    lam = wavelength_ft(mhz)
    drop = v_centroid_drop_wl(droop_deg) if droop_deg else 0.0
    out = []
    for what, h, r, note in landmarks_for(droop_deg, mhz, ground):
        # Two heights, and the difference between them is the point: the
        # apex is what somebody hauls up and can measure from the ground,
        # and the wire height is where the antenna behaves as though it
        # is - which is what sets the impedance and the takeoff angle.
        # They are the same number for a flat dipole and are not for a V.
        apex_wl = h + drop
        ft = round(apex_wl * lam)
        wire_ft = round(h * lam, 1)
        out.append({
            "what": what, "wavelengths": round(apex_wl, 2), "ft": ft,
            "wire_ft": wire_ft, "wire_wavelengths": round(h, 2),
            "ohms": round(r), "swr": round(_swr_into_50(r), 1),
            "loss_db": round(mismatch_loss_db(_swr_into_50(r)), 2),
            "takeoff": round(takeoff_deg(wire_ft, mhz)),
            "note": note,
            "reachable": (reach_ft is None) or (ft <= reach_ft),
        })
    return out


# --- what the power changes -------------------------------------------------
#
# Not the antenna. A thicker element does not take more power to drive: the
# power that leaves an antenna is I squared times its radiation resistance,
# and the element's diameter barely touches that - a fat element has a little
# more bandwidth and a little *less* loss, because the RF runs on its skin and
# a fat wire has more skin. QRP operators use thin wire because it is light
# and packs small, and because at five watts its loss is nothing to them; not
# because thin wire needs less power. Say so, because the belief is common.
#
# What the power does change is what has to survive it: the heat in the wire
# (usually nothing, and the number says so), the voltage at the end of an
# end-fed (hundreds of volts at 100 W, thousands at the legal limit), the core
# in a 49:1 transformer or a choke, the coil of a loaded whip, which eats the
# power the short element cannot radiate, the coax, and the people nearby -
# which is the RF exposure tool's job, and this hands it the watts.

COPPER_RHO = 1.72e-8                # ohm meters
LEGAL_LIMIT_W = 1500.0


def conductor_loss_ohms(mhz, od_mm, sigma_rel, length_m):
    """Effective series loss of a half-wave of this wire, at the feedpoint.

    RF runs in a skin about delta deep. The current is taken as flowing in
    a ring that deep inside the surface, pi (d delta - delta^2) in area, and
    where the wire is no more than two skins across, in all of it. The ring
    used to be taken as pi d delta, which is the same thing for any wire
    much fatter than the skin - #14 is sixty-six skins across on 40 m - and
    wrong for one that is not: 40 AWG magnet wire is three, and the old
    figure put its loss below its own DC resistance, which no wire has.
    Current on a half wave is sinusoidal, so the loss resistance referred
    to the feedpoint is half the wire's total.
    """
    rho = COPPER_RHO / max(sigma_rel, 1e-3)
    f = mhz * 1e6
    delta = math.sqrt(rho / (math.pi * f * 4e-7 * math.pi))
    d = od_mm / 1000.0
    area = math.pi * (d * delta - delta * delta) if d > 2.0 * delta else math.pi * d * d / 4.0
    r_per_m = rho / area
    return r_per_m * length_m / 2.0


# Preece's fusing currents (W. H. Preece, 1884): a wire of diameter d inches
# in air melts at I = a d^1.5 amperes. It is the current that burns a wire
# through in seconds, not one it can carry - the enamel or the jacket gives
# up long before - and a thick wire is nowhere near it at any legal power.
# A hair-thin one is: 40 AWG copper melts at about 1.8 A, and 100 W into a
# 40 m dipole of it is nearly 1 A at the feed.
PREECE_A = {"copper": 10244.0, "aluminium": 7585.0, "steel": 3148.0}
FUSE_WARN = 0.25                    # a feed current past this share of it is said


def fusing_amps(od_mm, material):
    """Preece's fusing current for a wire of this diameter, or None."""
    a = PREECE_A.get(material)
    return a * (float(od_mm) / 25.4) ** 1.5 if a else None


def power_notes(kind, mhz, watts, od_mm=1.63, sigma_rel=1.0, coil_loss_ohms=None,
                whip_r_rad=None, material="copper"):
    """What this much power asks of this antenna, in numbers and sentences."""
    watts = float(watts or 0)
    if watts <= 0:
        return None
    out = {"watts": watts, "items": [], "exposure": True}
    horizontal = kind in ("dipole", "invertedv", "efhw", "bowtie", "loop")
    if horizontal:
        length_m = wavelength_ft(mhz) * 0.3048 * (1.0 if kind == "loop" else 0.5)
        r_loss = conductor_loss_ohms(mhz, od_mm, sigma_rel, length_m)
        r_rad = FREE_SPACE_OHMS
        heat = watts * r_loss / (r_rad + r_loss)
        out["wire_heat_w"] = round(heat, 1)
        out["wire_loss_ohms"] = round(r_loss, 2)
        out["items"].append(
            f"The wire itself turns about {heat:.1f} W of your {watts:.0f} W "
            f"into heat, spread along its whole length - {r_loss:.1f} ohms of "
            f"loss against {r_rad:.0f} of radiation. A thicker wire would lose "
            f"less, not need more: the RF runs on the skin, and a fat wire has "
            f"more skin.")
        # The current at the feed, where it peaks, against what melts the wire.
        amps = math.sqrt(watts / (r_rad + r_loss))
        fuse = fusing_amps(od_mm, material)
        out["feed_amps"] = round(amps, 2)
        if fuse and amps >= FUSE_WARN * fuse:
            out["fusing_amps"] = round(fuse, 2)
            out["items"].append(
                f"About {amps:.1f} A flows at the feed at {watts:.0f} W, and this "
                f"wire melts at about {fuse:.1f} A (Preece's fusing current) - the "
                f"current that burns it through in seconds, not one it can carry, "
                f"and the enamel or the jacket gives up well before. On a wire "
                f"this thin, run QRP.")
    if kind == "efhw":
        r_end = 2500.0
        v_end = math.sqrt(watts * r_end)
        out["end_volts"] = round(v_end)
        out["items"].append(
            f"The far end sits near {r_end:.0f} ohms, so at {watts:.0f} W it "
            f"swings to about {v_end:.0f} V. Tie it off on an insulator, out of "
            f"reach, and not through a leaf.")
        out["items"].append(
            "The 49:1 transformer is rated in watts and the rating is real: a "
            "core that saturates heats, the match drifts, and the coax braid "
            "starts radiating. Buy the rating for the power you will actually "
            "run" + (", and at this level that is a large core." if watts > 400 else "."))
    if kind == "rhombic":
        out["resistor_w"] = round(watts / 2.0)
        out["items"].append(
            f"The resistor at the far corner takes about {watts / 2.0:.0f} W of your {watts:.0f} W and "
            f"must be rated for it continuously - non-inductive, outdoors, and matched to the antenna's "
            f"own impedance of several hundred ohms.")
    if kind in TRAVELLING:
        # The handbook's figure: the resistor is sized for half the power
        # because half is what reaches it (MCRP 3-40.3C, p. 4-38).
        out["resistor_w"] = round(watts / 2.0)
        out["items"].append(
            f"The resistor at the far end takes about {watts / 2.0:.0f} W of "
            f"your {watts:.0f} W and turns it into heat, and it must be rated "
            f"for that continuously - non-inductive, 600 ohms, outdoors. The "
            f"handbook's own recipe is 100 W, 106 ohm parts; six of those in "
            f"series is 636 ohms and 600 W.")
    if kind in ("whip", "screwdriver", "whipdipole") and coil_loss_ohms and whip_r_rad:
        coil_w = watts * coil_loss_ohms / (coil_loss_ohms + whip_r_rad)
        out["coil_heat_w"] = round(coil_w)
        out["items"].append(
            (f"The two coils take what the short elements cannot radiate: about "
             if kind == "whipdipole" else
             f"The coil takes what the short element cannot radiate: about ") +
            f"{coil_w:.0f} W of your {watts:.0f} W becomes heat in "
            f"{'them' if kind == 'whipdipole' else 'it'}. That is "
            f"the number to size the coil and its former for" +
            (" - and at this level it is a serious amount of heat in a small "
             "space." if coil_w > 50 else "."))
    if watts > 100:
        out["items"].append(
            "Coax has a power rating and it falls with SWR. RG-58 is not for "
            "this; RG-8X is marginal above a few hundred watts; RG-213 or "
            "LMR-400 is the honest choice, and the connectors matter as much.")
    if kind in ("dipole", "invertedv", "bowtie", "loop", "yagi", "whipdipole", "moxon", "hexbeam", "quad"):
        out["items"].append(
            "A 1:1 current balun at the feed keeps the coax from becoming part "
            "of the antenna. Its core is rated too; above a few hundred watts "
            "use one that says so.")
    if watts > LEGAL_LIMIT_W:
        out["items"].append(
            f"{watts:.0f} W is above the 1500 W PEP the rules allow "
            f"(47 CFR 97.313).")
    return out


def _site_type(mhz, site, use):
    """The antenna the site rules in, or None to let the intention decide.

    Only the sites that impose something have a view. A house with trees and
    a tower with room both leave the choice to what the antenna is for.

    A vehicle: nobody hangs a dipole off a car. Below 30 MHz the quarter wave
    does not fit and a coil stands in for the missing wire; above it the whole
    antenna is full size and a five-eighths gets real gain from a roof that is
    finally a good ground plane.

    A flat: nothing can go up, so on HF the wire goes *out* - an end-fed half
    wave from the window or balcony, sloping to wherever it can be tied, with
    the feedpoint indoors where the radio is. Where even that is too long,
    which is 80 m and below, a loaded vertical clamped to the rail with the
    rail as counterpoise. On VHF a J-pole on the balcony.

    An attic: a dipole folded to the roof line where the wire is short enough,
    which is 20 m and up; below that an end-fed, which bends where a dipole's
    balance would rather it did not.

    A short garden: an inverted-V where the half wave fits, and on the low
    bands an end-fed run as a sloper, which wants one support and works against
    its own ground reflection - a thing worth learning to tune rather than
    fighting for height the garden has not got.

    Nothing at home: the end-fed, which is what most people carry to a park
    for the same reasons - one support, and the feedpoint at your feet.

    FM on VHF is vertical wherever you are, so a J-pole whatever the site.
    """
    if site == "mobile":
        return "fiveeighth" if mhz > 30.0 else "whip"
    if mhz > 30.0:
        if site in ("apartment", "attic"):
            return "jpole"
        if site == "rooftop":
            return "yagi"
        if site == "aircraft":
            return "quarter"
        return None                          # small, portable: the use decides
    half = wavelength_ft(mhz) / 2.0
    if site == "apartment":
        return "efhw" if half <= 40.0 else "whip"
    if site == "attic":
        return "invertedv" if half <= 35.0 else "efhw"
    if site == "small":
        return "invertedv" if half <= 35.0 else "efhw"
    if site == "portable":
        return "efhw"
    if site == "rooftop":
        # a beam where it fits a roof and a rotator; below 20 m its elements
        # are longer than the roof, and the wire is loaded instead
        return "yagi" if mhz >= 14.0 else "whipdipole"
    if site == "aircraft":
        return "whip"
    if site == "field":
        return "quarter" if 234.0 / mhz <= SITES["field"]["max_ft"] else "invertedv"
    if site == "trees":
        return "invertedv"
    if site == "shore":
        return "quarter" if 234.0 / mhz <= SITES["shore"]["max_ft"] else "whip"
    if site == "boat":
        return "quarter"
    if site == "acreage":
        # the room is the point: the full-size wire a town lot never sees
        return "dipole"
    return None


# What to call a site-chosen antenna: the type's name says what it is, this
# says what to do with it where you are, which is the sentence somebody who has
# just said "a flat" is waiting for.
_STEERED_TITLES = {
    ("apartment", "efhw"): "An end-fed half wave out of the window, sloping to "
                           "wherever it can be tied",
    ("apartment", "whip"): "A loaded vertical clamped to the balcony rail, with "
                           "the rail as the counterpoise",
    ("apartment", "jpole"): "A J-pole on the balcony, as clear of the building "
                            "as the rail allows",
    ("attic", "invertedv"): "An inverted-V under the roof line, ends bent to fit",
    ("attic", "efhw"): "An end-fed half wave zigzagged through the roof space",
    ("attic", "jpole"): "A J-pole in the roof space, as high under the ridge as "
                        "it will go",
    ("small", "invertedv"): "An inverted-V from one pole, legs down to the fence",
    ("small", "efhw"): "An end-fed half wave as a sloper, tuned to its own ground "
                       "reflection",
    ("portable", "efhw"): "An end-fed half wave into a tree or up a pole",
    ("mobile", "whip"): "A loaded whip on the vehicle - mag-mount or bumper",
    ("mobile", "fiveeighth"): "A five-eighths wave whip on the roof, which is a "
                              "good ground plane at last",
    ("rooftop", "yagi"): "A small beam on a short mast and a rotator, the building as the tower",
    ("rooftop", "whipdipole"): "A loaded dipole on the roof - two whips, the coils standing in "
                               "for the wire that does not fit",
    ("field", "quarter"): "A quarter-wave vertical up a telescoping pole, radials across the grass",
    ("field", "invertedv"): "An inverted-V from a telescoping pole, legs staked out across the field",
    ("trees", "invertedv"): "An inverted-V hauled up over a high branch, legs down to stakes",
    ("acreage", "dipole"): "A full-size half-wave dipole, end to end, as high as the farm allows",
    ("shore", "quarter"): "A quarter-wave vertical at the water's edge, radials on the wet sand",
    ("shore", "whip"): "A loaded vertical at the water's edge, radials on the wet sand",
    ("boat", "quarter"): "An insulated backstay or a long whip through an automatic tuner, "
                         "grounded to the sea",
    ("aircraft", "quarter"): "The handheld's own antenna, from inside the cockpit",
    ("aircraft", "whip"): "An antenna installed and approved for the aircraft - not one added to it",
}


def _steered_title(kind, site, mhz):
    return _STEERED_TITLES.get((site, kind)) or TYPES[kind]["title"]


def recommend(mhz, use=None, kind=None, site=None, floor=None, unit=None, have_ft=None):
    """A starting antenna for this frequency and intention, with its reasoning.
    `floor` is which floor a flat's balcony is on, and matters only there;
    `have_ft` the height the operator says they have, which outranks the
    site's usual cap (see reality)."""
    mhz = float(mhz)
    # Somebody who named an antenna wants to be taught that antenna, not
    # talked back to a dipole.
    if kind in TYPES:
        return for_type(mhz, kind, use, site, floor, have_ft)
    # What somebody has to work with settles the question before what they
    # want to do with it does, because the site is the thing that rules
    # antennas out. This used to be true only of a vehicle; a flat, an attic
    # and a short garden all got "a half-wave dipole, as high as you can
    # manage" - 69 feet of wire offered to a balcony - while the notes for
    # those very sites, a few lines down, said a wire out of the window or a
    # short vertical on the rail. The program knew and did not act on it.
    steered = _site_type(mhz, site, use)
    if steered:
        out = for_type(mhz, steered, use, site, floor, have_ft)
        out["title"] = _steered_title(steered, site, mhz)
        out["steered"] = True          # the site chose this, not the intention
        return out
    use = use if use in USES else default_use(mhz, kind)
    lam = wavelength_ft(mhz)
    out = {
        "mhz": mhz, "use": use, "use_label": USES[use],
        "wavelength_ft": round(lam, 1),
        "alternative": None, "nvis": False,
    }

    # Not "or mhz >= 50": that was the original sin here, a blanket assumption
    # that anything above 50 MHz is somebody chasing repeaters. The frequency
    # decides through the band plan now, and this branch only handles the case
    # where it really is FM.
    if use == "local":
        out.update({
            "type": "jpole",
            "title": "A J-pole vertical, as high as you can get it",
            "height_ft": _height(mhz, 0, 20, 40),
            "why": [
                "FM repeaters and simplex are vertically polarised, and a "
                "horizontal antenna hearing a vertical one loses around 20 dB "
                "- more than any amplifier you could buy would give back. "
                "Getting the polarisation right is the single biggest thing "
                "here.",
                "Above 50 MHz you are working line of sight, so height beats "
                "gain. Ten feet higher usually does more than a bigger "
                "antenna, because it is the roofline and the trees in the way "
                "rather than the power.",
            ],
            "watch": [
                "Mount it clear of metal - a mast, gutter or wall within a "
                "couple of feet detunes it and skews the pattern.",
                "Keep the whole antenna out of reach. At 2 m a person standing "
                "beside a transmitting antenna is the RF exposure case that "
                "actually matters.",
            ],
        })
        out["alternative"] = ("A quarter-wave ground plane with four drooping "
                              "radials does the same job and is easier to "
                              "build; the J-pole's advantage is that it needs "
                              "no radials and can be strapped to a mast.")

    elif use == "regional":
        out.update({
            "type": "invertedv",
            "nvis": True,
            # Named for what it actually is. It said "A low dipole" while
            # recommending an inverted-V, and the alternative underneath
            # mentioned a flat dipole - so the page appeared to be proposing
            # two antennas at once to somebody who has never put up either.
            "title": "An inverted-V, hung deliberately low",
            "height_ft": _height(mhz, 0.18, 15, NVIS_REACH_FT),
            "why": [
                f"For a few hundred miles you want the signal going up, not "
                f"out. At about a fifth of a wavelength up - {_height(mhz, 0.18, 15)} "
                f"ft here - a horizontal wire radiates almost straight up and "
                f"the ionosphere returns it over the whole region with no skip "
                f"zone in the middle.",
                "This is the one case where a low antenna is the right answer "
                "rather than a compromise, which is worth knowing before "
                "somebody talks you into a tower.",
                "An inverted-V is a dipole. Same wire, same length, same "
                "feedpoint - it just hangs from one support in the middle "
                "with the ends sloping away, instead of being stretched flat "
                "between two. That is why the two names turn up in the same "
                "breath: they are one antenna and two ways of hanging it.",
            ],
            "watch": [
                "Higher is worse here, not better: get it up near half a "
                "wavelength and you start putting a skip zone between you and "
                "the people you are trying to work.",
                "The ends of the wire are the high-voltage points, and on a "
                "V they are the ends that come down towards people. Keep them "
                "above head height and away from anything anybody touches.",
            ],
        })
        out["alternative"] = ("Two supports rather than one? Then a flat "
                              "dipole between them is worth about a decibel "
                              "over the V. The V is the pick here because it "
                              "hangs from a single point in the middle, which "
                              "is what most people actually have.")

    elif use == "weaksignal":
        out.update({
            "type": "yagi",
            "title": "A horizontal beam - and horizontal is the point",
            "height_ft": _height(mhz, 0, 25, 60),
            "why": [
                "SSB, CW and EME on VHF and up are worked horizontally "
                "polarised, by long convention and everywhere. This is the "
                "exact opposite of the FM side of the same band, and it is why "
                "the vertical on your roof hears nothing on 144.200 while the "
                "repeaters come booming in.",
                "Cross-polarisation costs around 20 dB. That is not a "
                "refinement - it is the difference between a solid contact and "
                "not knowing anybody is there.",
                "Weak-signal work rewards gain in a way FM does not, because "
                "you are digging signals out of the noise rather than either "
                "hearing a repeater or not. A small beam you can turn is worth "
                "more here than height alone.",
            ],
            "watch": [
                "Mount it well clear of a vertical on the same mast, and of "
                "gutters and wiring - at these wavelengths a meter is a long "
                "way and everything nearby is part of the antenna.",
                "Rotating it matters. A beam pointed the wrong way is worse "
                "than the dipole you did not put up.",
            ],
        })
        out["alternative"] = ("A plain horizontal dipole is the honest place to "
                              "start: it gets the polarisation right, which is "
                              "most of the battle, and costs almost nothing.")

    elif use == "satellite":
        out.update({
            "type": "yagi",
            "title": "A small beam you can point and twist",
            "height_ft": _height(mhz, 0, 6, 12),
            "why": [
                "A satellite is not on the horizon, it is overhead and moving. "
                "A fixed vertical has a null straight up, which is precisely "
                "where the pass is best - so the antenna most people already "
                "own is the wrong shape for this.",
                "A handheld beam solves it cheaply: you point it, and because "
                "you can rotate it in your hands you can chase the "
                "polarisation as the spacecraft tumbles. Height barely matters "
                "here - a clear view of the sky does.",
            ],
            "watch": [
                "Satellites are usually circularly polarised while your beam is "
                "linear, so the signal fades in and out as the two drift "
                "against each other. Twisting the antenna is the fix, and that "
                "fading is normal rather than a fault.",
                "Doppler shifts the frequency through the pass - up on "
                "approach, down going away. You retune as you go, and on the "
                "higher bands you retune a lot.",
            ],
        })
        out["alternative"] = ("A turnstile or eggbeater is omnidirectional and "
                              "needs no aiming, at the cost of the gain a beam "
                              "gives you - a fair trade for unattended or "
                              "digital work.")

    elif use == "portable":
        out.update({
            "type": "efhw",
            "title": "An end-fed half wave",
            "height_ft": _height(mhz, 0.25, 15),
            "why": [
                "Fed at one end, so it needs one support and the feedpoint is "
                "where you are standing. Sloping it up into a tree works.",
                "The end of a half wave is a high-impedance point - around "
                "2400 ohms - so it needs a 49:1 transformer, not a direct coax "
                "connection. That transformer is an unun, not a balun: a balun "
                "converts balanced to unbalanced, and an end-fed is unbalanced "
                "on both sides. Half the ones on sale are labelled wrongly.",
            ],
            "watch": [
                "On open-wire line instead of coax it becomes an end-fed "
                "Zepp: a real antenna, but only one conductor of the feeder "
                "attaches to the wire, so the feeder currents never balance and "
                "it radiates. Center-feed it as a doublet if that matters.",
                "It needs a counterpoise, and a choke on the coax below the "
                "unun - a 1:1 current balun, which really is a balun. Without "
                "them the braid becomes the counterpoise: RF in the shack, "
                "noise in the receiver, and an SWR that moves when you touch "
                "the rig.",
                "The far end carries the high voltage. Tie it off out of reach.",
            ],
        })
        out["alternative"] = ("A quarter-wave vertical with radials laid on the "
                              "ground packs smaller and is less fussy about "
                              "what it is hung from.")

    elif wavelength_ft(mhz) / 2.0 > DIPOLE_REACH_FT:   # dx on the low bands
        # 80 m and 160 m. Half a wave up is 133 and 266 ft; the dipole "as
        # high as you can manage" was being recommended here for years with
        # the physics of why 266 ft works explained underneath, to people
        # with a forty-foot tree. What they actually have room for is the
        # antenna the low-band DXers actually use.
        quarter = _height(mhz, 0.25, 20)
        wanted = round(wavelength_ft(mhz) / 2.0)
        out.update({
            "type": "quarter",
            "title": "A quarter-wave vertical over radials - height is not to "
                     "be had on this band, so use the ground instead",
            "height_ft": quarter,
            "why": [
                f"For distance a dipole wants to be half a wavelength up, and "
                f"on this band that is about {units.say_ft(wanted, unit)}. Nobody has that: a "
                f"hundred feet is a tall tower, and above {units.say_ft(FAA_NOTICE_FT, unit)} "
                f"the FAA has to be told (14 CFR 77.9) and the structure "
                f"registered (47 CFR Part 17). At the heights people do have, "
                f"a dipole here is a near-vertical antenna - good for a few "
                f"hundred miles and no further.",
                f"A quarter-wave vertical is {units.say_ft(quarter, unit)} tall, and what it "
                f"needs is not height but ground: radials laid on it, as many "
                f"as you can manage. Its low takeoff angle is what the dipole "
                f"cannot get without the tower, which is why the people who "
                f"work DX on 80 and 160 use one.",
                "It is vertically polarised, so it hears more noise than a "
                "horizontal wire - the usual arrangement is to transmit on the "
                "vertical and listen on something else.",
            ],
            "watch": [
                "Radials are most of the antenna. Sixteen short ones beat four "
                "long ones; more beat both.",
                "The base is a high-current point, so the ground connection and "
                "radial bond are where losses live. Bond everything.",
                "A full quarter wave on 160 m is 130 ft of vertical. Most "
                "people build a shorter one and load it - an inverted-L, with "
                "the top run out horizontally, is the usual shape.",
            ],
            "better": [
                "An inverted-L: the vertical you can afford, with the rest of "
                "the quarter wave run out horizontally from the top.",
            ],
        })
        out["alternative"] = ("Only working out to a few hundred miles? A "
                              "dipole at whatever height you have - even 30 ft "
                              "- is the better antenna for that, because that "
                              "low it fires straight up and comes down "
                              "regionally.")

    else:                                     # dx, and digital on HF
        half_wave = _height(mhz, 0.5, 20)
        out.update({
            "type": "dipole",
            "title": "A half-wave dipole, as high as you can manage",
            "height_ft": half_wave,
            "why": [
                f"Height sets the takeoff angle, and takeoff angle decides "
                f"distance. Half a wavelength up - about {units.say_ft(half_wave, unit)} here - "
                f"puts the main lobe low enough to work DX; much lower and you "
                f"are shouting at the sky above you.",
                "A dipole is the reference every other antenna is measured "
                "against, and a well-hung one beats an expensive antenna hung "
                "badly. Start here before spending money.",
                match_versus_height(mhz, half_wave, unit),
            ],
            "watch": [
                "It is broadside: strongest off the sides of the wire, deaf off "
                "the ends. Hang it across the direction you want to work.",
                "Put a 1:1 choke balun at the feedpoint. Without one the coax "
                "braid radiates, the pattern goes where it likes and RF comes "
                "back into the shack.",
                "The ends are high voltage. Keep them out of reach.",
            ],
        })
        if use == "digital":
            out["watch"].append(
                "Digital modes are 100% duty cycle - full power the whole "
                "transmission, not the fifth of it that voice averages. Turn "
                "the power down, and redo the RF exposure evaluation for the "
                "mode you actually run.")
        out["alternative"] = ("No second support? An inverted-V from a single "
                              "mast gives up about a decibel and takes a "
                              "rounder pattern - a good trade for most gardens.")
        out["why"] = [w for w in out["why"] if w]

    out["feedline"] = _feedline(mhz)
    out["context"] = frequency_context(mhz)
    return out
