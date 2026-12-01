"""Every way out of here, ranked, starting with what the operator already has.

Somebody a long way up a forest road with a handheld and a flat tyre does not
need to be told that a Yagi at fifty feet would work well. They need the list
of things that might work *now*, in the order worth trying, with the honest
odds attached - and they need it from a program that will still answer with no
network, because that is the whole situation.

So this is deliberately not a propagation model. It is the reasoning an Elmer
does out loud: what have you got, what does your license let you use it for,
what is within reach of it, and what have you not thought of yet. Half its
value is in the last part. A Technician with a 5 W handheld usually believes
they have one option and no repeater; they in fact have a repeater they cannot
hear from the valley floor, a national calling channel, APRS, the ISS
digipeater passing overhead twice a day, and - if the sun is behaving - ten
meters. Knowing that is the difference between waiting and working.

The odds are stated in words rather than numbers because numbers here would be
invented. "Worth trying" means worth trying.
"""
from datetime import datetime, timezone

from . import bandplan, celestial, personal, propagation, repeaters

# How good a bet each avenue is, worst to best. Sorting is by this, then by
# how little it asks of the operator.
ODDS = ["no", "long shot", "worth trying", "good"]
ODDS_RANK = {name: n for n, name in enumerate(ODDS)}

# What somebody might have on hand, in the words they would use.
GEAR = {
    "ht": "A handheld (2 m / 70 cm)",
    "mobile_vhf": "A mobile VHF/UHF rig",
    # Not the same radio as the FM mobile, though it does that too: an FT-991A
    # or IC-705 on the shelf means 144.200 USB is on the list, and a page that
    # knows the operator owns one and still only offers 146.52 has wasted the
    # very knowledge it was handed.
    "vhf_ssb": "A VHF/UHF all-mode rig (SSB/CW on 6 m, 2 m, 70 cm)",
    "hf_mobile": "HF with a vehicle whip",
    "hf_wire": "HF, and room to string a wire",
    # The radios most of America carries. Kept apart because they are on
    # different bands, reach different people and answer to different rules
    # - see personal.py. "gmrs" keeps its old key: the rigs table and saved
    # plans use it, and a GMRS radio is an FRS radio's big brother.
    "gmrs": "A GMRS or FRS radio (462/467 MHz)",
    "murs": "A MURS radio (151/154 MHz)",
    "cb": "A CB radio (11 m)",
}

# The cards that need no amateur license: the Part 95 services, the listening
# card, and the rule that applies to everybody.
PERSONAL_KEYS = {"frs-gmrs", "gmrs-repeater", "murs", "cb", "ham-on-frs", "emergency"}

# 47 CFR 97.301: what a license class may actually key up on.
TECH_HF = "Technician HF is 10 m SSB 28.300-28.500, plus CW on 80, 40 and 15."


def sun_state(lat, lon, now=None):
    """Lit, gray or dark where the operator is standing.

    This still asks nothing of the network - `solar_elevation` is arithmetic -
    but it does now ask the sun rather than the clock. What it replaces read
    local solar hour off longitude alone and called 7 to 19 daylight: no
    latitude, so no season, and at 46 N in September it was calling half eight
    in the morning "night" and telling somebody in full daylight that darkness
    wanted 80 m.

    A boolean would still have been wrong at the ends of the day, which is
    exactly where somebody stuck up a forest road is most likely to be looking
    at it. So this returns the same three states everything else now uses.
    """
    when = (datetime.fromtimestamp(now, timezone.utc) if now is not None
            else datetime.now(timezone.utc))
    return propagation.sun_regime(
        propagation.solar_elevation(lat, lon, when), lat, when)


def _class_rank(license):
    """Novice 0 to Extra 4; -1 for no license; 0 for a class not said."""
    return bandplan.CLASS_RANK.get((license or "").title(), 0)


def _has_hf(gear):
    return bool({"hf_mobile", "hf_wire"} & set(gear))


def _vhf(gear):
    return bool({"ht", "mobile_vhf", "vhf_ssb"} & set(gear))


def _ssb_calling():
    """The weak-signal calling frequencies, read from the band plan rather
    than typed here again: (band, MHz) for every VHF/UHF band that names one."""
    out = []
    for band in ("6 m", "2 m", "1.25 m", "70 cm"):
        for low, high, kind, label in bandplan.activity_for(band):
            if kind == "calling" and "SSB" in label:
                out.append((band, low))
                break
    return out


def _sky_ways(lat, lon, now=None):
    """The two paths that go up rather than along, for the all-mode rig: the
    moon, while it is up or about to be, and a meteor shower while one is
    on. Both are honest long shots from a single antenna and a hundred
    watts, and both are on the list because somebody with that rig and
    nobody on 144.200 has more sky to try than they think."""
    when = (datetime.fromtimestamp(now, timezone.utc) if now is not None
            else datetime.now(timezone.utc))
    out = []
    try:
        moon = celestial.eme_outlook(lat, lon, when)
    except Exception:
        moon = None
    if moon:
        rise_in = None
        if not moon["up"] and moon.get("rise"):
            rise_in = (datetime.fromisoformat(moon["rise"]) - when).total_seconds() / 3600
        if moon["up"] or (rise_in is not None and rise_in <= 6):
            if moon["up"]:
                where = (f"The moon is {moon['altitude']:.0f} degrees up at a bearing of "
                         f"{moon['azimuth']:.0f}" + (f", setting in about {_hours_until(moon['set'], when)}"
                                                    if moon.get("set") else "") + ".")
            else:
                where = f"The moon rises in about {_hours_until(moon['rise'], when)}."
            out.append({
                "key": "eme", "title": "The moon - EME, if you can point at it",
                "odds": "long shot",
                "needs": "An all-mode 2 m rig, a beam you can aim and elevate (a single "
                         "long Yagi will do for the big stations), a preamp at the "
                         "antenna, and WSJT-X",
                "do": (f"{where} Point the beam at it - the bearing and elevation are "
                       f"on the EME page, and the sun's are not the moon's. Q65-60A on "
                       f"144.100-144.160, and listen first: the big stations - hundreds "
                       f"of them in Europe, Japan and the US - run enough antenna that a "
                       f"single Yagi and 100 W is worked from their end. Reply to a CQ "
                       f"before calling your own. " +
                       ("; ".join(moon["reasons"]) + "." if moon["reasons"] else "")),
                "why": (f"Verdict from here right now: {moon['verdict']}. Every EME contact "
                        f"is line of sight to a target a quarter of a million miles off, "
                        f"and the only geography in it is whether both ends can see the "
                        f"moon at once. That is the window the EME page paints - who "
                        f"else on Earth can point at it this minute."),
            })
    met = celestial.meteor_outlook(when)
    if met.get("now"):
        shower = met["now"]
        out.append({
            "key": "meteor", "title": f"Meteor scatter - the {shower['name']} are on",
            "odds": "worth trying",
            "needs": "An all-mode 6 m or 2 m rig, a beam or even a dipole, and WSJT-X",
            "do": (f"MSK144 on 50.260 or 144.360, 15-second sequences, the beam toward "
                   f"stations 500 to 1,200 miles off. Mornings are best - after midnight "
                   f"local, the Earth's leading edge faces the stream. Peak "
                   f"{shower['peak']}, ZHR about {shower['zhr']}."),
            "why": ("A meteor's trail ionises for a second or two, and a burst on a "
                    "big shower carries a 6 m or 2 m signal 1,000 miles that the band "
                    "will not carry any other way today. The digital modes were built "
                    "to complete a contact in those seconds; a voice cannot."),
        })
    return out


def _hours_until(iso, when):
    """"about two hours", from an ISO time and now - said, not clocked,
    because this text has no idea what time zone the operator keeps."""
    hours = (datetime.fromisoformat(iso) - when).total_seconds() / 3600
    if hours < 0.75:
        return f"{max(1, round(hours * 60))} minutes"
    if hours < 1.5:
        return "an hour"
    return f"{round(hours)} hours"


def gmrs_words(gmrs):
    """The operator's GMRS license in a clause, or None when there is none
    on record: what the card says they need is different once they have it."""
    if not gmrs or not gmrs.get("found"):
        return None
    state = (gmrs.get("status") or {}).get("state")
    call = gmrs["callsign"]
    if gmrs.get("covered_by"):
        # 47 CFR 95.1705(c): the licensee's immediate family operate under
        # the licensee's call. Said that way, with the rule.
        return (f"you operate under {call}, {gmrs['covered_by']}'s license, as family (95.1705(c))"
                + (f", good until {gmrs.get('expires')}" if state == "current" else ""))
    if state == "current":
        return f"you hold {call}, good until {gmrs.get('expires')}"
    if state == "expired":
        return f"{call} expired {gmrs.get('expires')} - a GMRS license has no grace period, so it must be applied for again before you transmit"
    return f"you hold {call}"


def gmrs_repeater_ways(lat, lon, height_ft=6.0, conn=None, gmrs=None):
    """The nearest GMRS repeater, for the GMRS radio - a machine a GMRS
    licensee may key at 50 W and an FRS radio cannot, which is most of
    what the license buys."""
    rows, _ = repeaters.nearby(lat, lon, None, limit=4, height_ft=height_ft, conn=conn, service="gmrs")
    if not rows:
        return []
    best = rows[0]
    held = gmrs_words(gmrs)
    return [{
        "key": "gmrs-repeater", "title": f"The GMRS repeater at {best['where'] or best['call']}, {best['output']:.3f}",
        "odds": "good" if best["km"] < 30 else "worth trying",
        "needs": (f"A GMRS radio - {held}; the license covers the whole family, and an FRS radio cannot use a repeater"
                  if held else
                  "A GMRS radio and the GMRS license - a fee and a form, no exam - which covers the "
                  "whole family; an FRS radio cannot use a repeater"),
        "do": (f"Listen on {best['output']:.3f}, transmit 5 MHz up on {best['output'] + 5:.3f}"
               + (f", tone {best['tone']}" if best.get("tone") else "") + f". It is {best['miles']} miles away on a "
               f"bearing of {best['bearing']}\u00b0, {repeaters.reach_words(best['km'])}. "
               + (f"Say {gmrs['callsign']}." if held else "Say your GMRS call, which begins with W.")),
        "why": (f"{len(rows)} GMRS machine{'' if len(rows) == 1 else 's'} within reach of here. A repeater on a "
                f"tower turns a handheld's mile into thirty; on GMRS that costs the license and nothing else, "
                f"and the machines are often open to any licensee - ask the owner, whose call is on the listing."),
        "rows": [{"output": r["output"], "call": r["call"], "where": r["where"], "miles": r["miles"],
                  "bearing": r["bearing"], "tone": r.get("tone"), "approx": r.get("approx"),
                  "reach": repeaters.reach_words(r["km"])} for r in rows],
    }]


def repeater_ways(lat, lon, gear, height_ft=6.0, conn=None):
    """The machines in range, which is where anybody should start."""
    if not _vhf(gear):
        return []
    watts = 50 if "mobile_vhf" in gear else 5
    rows, source = repeaters.nearby(lat, lon, None, limit=6,
                                    height_ft=height_ft, conn=conn)
    cover = repeaters.coverage(lat, lon)
    if not rows:
        if not cover["known"]:
            return [{
                "key": "repeater-unknown", "title": "A repeater - but ELMER has "
                "no list for here", "odds": "worth trying",
                "needs": "Any VHF/UHF radio",
                "do": "Scan 145.110-145.490 and 146.610-147.390 for a machine "
                      "identifying in Morse, and 442-445 above that. Repeaters "
                      "announce themselves every few minutes, so a scan of the "
                      "output sub-bands finds them without a list.",
                "why": "ELMER has no repeater data for this area, which is not "
                       "the same as there being none. A RepeaterBook export for "
                       "the area, imported into TowerWitch, gives it one - get "
                       "it while you still have a signal.",
            }]
        return []
    best = rows[0]
    odds = "good" if best["km"] < 40 else "worth trying"
    if watts == 5 and best["km"] > 40:
        odds = "long shot"
    return [{
        "key": "repeater", "title": f"{best['call']} on {best['output']:.3f}",
        "odds": odds,
        "needs": ("A handheld" if watts == 5 else "A mobile rig")
                 + f" - the nearest is on {best['band']}, and the rest are below",
        "do": (f"{best['output']:.3f} MHz, "
               + (f"offset {best['offset']:+.1f} MHz, " if best.get("offset") else "")
               + (f"tone {best['tone']}. " if best.get("tone") else "no tone listed. ")
               + f"It is {best['miles']} miles away on a bearing of "
                 f"{best['bearing']}\u00b0. Get the antenna high and clear first: "
                 f"at these frequencies moving twenty feet uphill beats "
                 f"twenty watts."),
        "why": (f"{len(rows)} machine{'' if len(rows) == 1 else 's'} within "
                f"reach, nearest {best['miles']} miles. List from {source}."),
        "rows": rows,
    }]


def ways(lat, lon, gear=(), license="Technician", height_ft=6.0, now=None,
         conn=None, gmrs=None):
    """Everything worth trying from here, best bet first. `gmrs` is the
    operator's GMRS license record, where one is held."""
    gear = set(gear or [])
    out = list(repeater_ways(lat, lon, gear, height_ft, conn))
    if "gmrs" in gear:
        out += gmrs_repeater_ways(lat, lon, height_ft, conn, gmrs)
    state = sun_state(lat, lon, now)
    day = state == "lit"
    rank = _class_rank(license)

    if "vhf_ssb" in gear:
        # The weak-signal calling frequencies. Not a footnote to FM simplex:
        # the people on 144.200 have beams and preamps and habits, and SSB
        # hears a signal 10-15 dB below what FM can detect before anybody
        # mentions the antenna. The frequencies come from the band plan, so
        # this card and that page cannot disagree.
        calls = dict(_ssb_calling())
        two = calls.get("2 m", 144.2)
        others = ", ".join(f"{mhz:.3f} on {band}" for band, mhz in calls.items()
                           if band != "2 m")
        out.append({
            "key": "vhf-ssb", "title": f"2 m SSB - {two:.3f}, the weak-signal "
                                       f"calling frequency",
            "odds": "worth trying",
            "needs": "An all-mode VHF/UHF rig - FT-991A, IC-705, FT-818, "
                     "IC-9700 and their kind - and the antenna horizontal if "
                     "you can manage it",
            "do": (f"{two:.3f} MHz USB. Call, then listen a full minute; then "
                   f"tune 144.200-144.275 slowly, because SSB stations are not "
                   f"on one channel. Also {others}. Lay the antenna horizontal "
                   f"- a mobile whip on its side, a dipole, a beam if you have "
                   f"one - and point toward the nearest city: the weak-signal "
                   f"crowd is horizontally polarised and a vertical costs "
                   f"about 20 dB against them."),
            "why": ("SSB with a beam and a preamp at the far end hears what FM "
                    "simplex never will - 10 to 15 dB of it before polarisation "
                    "is counted - and the people on 144.200 scan it out of "
                    "habit, run nets on it and sit on it in contests. It is "
                    "also where tropospheric ducting shows up first: 2 m SSB "
                    "has carried hundreds of miles on evenings when 146.52 "
                    "reached the next town."),
        })

    if "vhf_ssb" in gear:
        out.extend(_sky_ways(lat, lon, now))

    if _vhf(gear):
        out.append({
            "key": "simplex", "title": "The national calling channels",
            "odds": "worth trying",
            "needs": "Any VHF/UHF radio",
            "do": "146.520 MHz FM on 2 m, 446.000 on 70 cm. Call, then listen "
                  "for a full minute before calling again - somebody hearing "
                  "you has to get to their radio. Say where you are in words "
                  "anybody would know, not in a grid square.",
            "why": "These are monitored by people who scan them out of habit, "
                   "including in vehicles on the road you came in on. No "
                   "repeater has to be working for this to reach somebody.",
        })
        out.append({
            "key": "aprs", "title": "APRS - a message, not a voice",
            "odds": "worth trying",
            "needs": "A radio that can do APRS, or a phone app and a cable",
            "do": "144.390 MHz. Beacon your position, then send a message to "
                  "somebody's callsign or to EMAIL-2 to reach an address. A "
                  "digipeater on a hill relays what your voice cannot carry.",
            "why": "Data survives a path that speech does not, and a beacon "
                   "keeps working while you do something else. It also leaves "
                   "a track of where you were, which matters if anybody ends "
                   "up looking.",
        })
        out.append({
            "key": "iss", "title": "The ISS digipeater, overhead twice a day",
            "odds": "long shot",
            "needs": "A handheld, and patience",
            "do": "145.825 MHz FM, APRS, path ARISS. It passes for about ten "
                  "minutes at a time. Hold the antenna vertically, point up "
                  "and away from hills, and beacon steadily through the pass.",
            "why": "This is the one that surprises people: 250 miles of "
                   "altitude means no terrain in the way at all, and a 5 W "
                   "handheld reaches it. When the valley has beaten every "
                   "ground path you have, the sky has not been tried.",
        })
        out.append({
            "key": "satellite", "title": "An FM satellite pass",
            "odds": "long shot",
            "needs": "A handheld, ideally a small hand-held beam",
            "do": "Work a pass on one of the FM birds - full duplex if the "
                  "radio can, and follow the Doppler. Any pass list held on a "
                  "phone works offline once it is downloaded.",
            "why": "A satellite is a repeater that nothing can stand between "
                   "you and. It asks more of you than the ISS digipeater does, "
                   "but people work them from parking spaces with a handful of "
                   "aluminium.",
        })

    if _has_hf(gear):
        # Twilight keeps 40: the absorber never goes, so the band that would
        # normally take over after dark does not get its advantage.
        band = ("40 m (7.175-7.300)" if state in ("lit", "twilight")
                else "80 m (3.800-4.000)")
        # The half hour nobody should be told to sit out. Both bands are worth
        # a call: 40 has not shut and 80 has stopped being absorbed, and the
        # only instruction that fits is to follow the one down to the other.
        timing = {
            "lit": "Daylight wants 40; ",
            "gray": "You are on the gray line - the sun has set here but not "
                    "on the absorbing layer 80 km up, so it is going and 80 is "
                    "opening while 40 is still up. Call on 40, then follow it "
                    "down to 80; ",
            "dark": "Darkness wants 80; ",
            "twilight": "The sun is down but it will not clear the absorbing "
                        "layer tonight - this far north in summer there is no "
                        "real gray line and 80 stays lossy, so 40 is still the "
                        "better bet even though it is dark; ",
        }[state]
        # A whip and no wire is the commonest HF kit in a vehicle, and the
        # trick that turns it into a regional antenna is two of them: a pair
        # of loaded whips on a dipole mount is a dipole with no ground in it,
        # which is exactly what a paved car park has none of. Measured about
        # 10 dB down on 40 m at 20 ft (Virginia RACES, 2001-02) - and heard.
        whips = ("If what you have is whips and no wire: two of them back to "
                 "back on a dipole mount, sixteen feet on any mast, is a "
                 "dipole - it needs no ground, no radials and no car body, and "
                 "at 20 ft on 40 or 75 m it fires straight up like the wire "
                 "would. Ten decibels down on a full-size dipole and still "
                 "heard across the state. "
                 if "hf_mobile" in gear and "hf_wire" not in gear else "")
        out.append({
            "key": "nvis", "title": f"Regional HF - {band}, straight up",
            "odds": "good" if rank >= bandplan.CLASS_RANK["General"] else "no",
            "needs": "HF phone privileges - General or above",
            "do": (whips + f"Get the wire low and flat and work {band}. Low is what "
                   f"aims it upward: a fifth of a wavelength is the peak - "
                   f"about 50 ft on 80 m, 27 on 40 - but anything from head "
                   f"height up still goes straight up, because height buys "
                   f"signal here, not direction. Do not hoist it to half a "
                   f"wave: that is where the ground reflection cancels "
                   f"overhead and opens the very hole you are trying to "
                   f"cover. Signal goes up, comes back "
                   f"down over the whole area, and there is no skip zone in the "
                   f"middle. Call on the calling frequencies, then tune slowly "
                   f"and answer somebody."),
            "why": ("A low wire is not a compromise here, it is the design: it "
                    "covers everything within about 300 miles, which is where "
                    "the people who can actually come and get you are. "
                    + timing
                    + "the band that works is the one below the critical "
                      "frequency."),
        })
        out.append({
            "key": "dx", "title": "Long-haul HF - 20 m and up",
            "odds": "worth trying" if rank >= bandplan.CLASS_RANK["General"] else "no",
            "needs": "HF phone privileges - General or above",
            "do": "14.200-14.300 by day. A vehicle whip is inefficient and "
                  "works anyway; get the feedpoint away from the body and put "
                  "counterpoise wires on the ground.",
            "why": "Distance is easier than the middle distance on HF. Talking "
                   "to somebody a thousand miles away who can telephone "
                   "somebody fifty miles from you is a perfectly good rescue.",
        })
        if rank < bandplan.CLASS_RANK["General"]:
            out.append({
                "key": "tech-hf", "title": "Ten meters, which your license does allow",
                "odds": "worth trying" if day else "long shot",
                "needs": "A Technician license and an HF radio",
                "do": "28.300-28.500 MHz SSB. Also CW on 80, 40 and 15 if you "
                      "have the key and the code.",
                "why": TECH_HF + " It is widely believed that a Technician has "
                       "no HF at all, and people sit next to a radio they are "
                       "allowed to use. When 10 m is open it goes a very long "
                       "way on very little.",
            })

    # The personal radio services, 47 CFR Part 95: a card for each radio
    # the operator has, and a different card when what they have is an
    # amateur radio that happens to tune the channels. A person with no
    # gear ticked at all gets CB and FRS/GMRS offered anyway, because the
    # radio in the next car is one of those far more often than it is ours.
    if "gmrs" in gear or not gear:
        out.append({
            "key": "frs-gmrs", "title": "FRS / GMRS - channel 20 with the "
                                        "travel tone, then 1 and 16",
            "odds": "worth trying",
            "needs": (f"An FRS or GMRS radio - {gmrs_words(gmrs)} (47 CFR 95.1705)." if gmrs_words(gmrs) else
                      "An FRS or GMRS radio. FRS needs no license; GMRS needs "
                      "the no-exam one (47 CFR 95.1705)."),
            "do": "462.675 MHz - channel 20 - with a 141.3 Hz tone is the "
                  "travellers' assistance channel by long convention and "
                  "carries a good many GMRS repeaters, so try it first with "
                  "the tone on and with it off. Then channel 1, where every "
                  "blister-pack radio comes out of the box, and 16 where the "
                  "trail groups are. With a GMRS license and a repeater "
                  "within reach, the input is 5 MHz up (467.675 for channel "
                  "20). Say EMERGENCY rather than Mayday on GMRS "
                  "(95.1733(a)(7)), and give your call at the end.",
            "why": "There are more of these radios in the country than there "
                   "are amateurs, and they are in the places people go to be "
                   "away from telephones - campgrounds, trailheads, hunting "
                   "camps. Any channel may carry emergency and traveller "
                   "traffic and must give it priority (95.1731(a)). A GMRS "
                   "repeater on a hill hears a 2 W handheld a long way.",
        })
    if "murs" in gear:
        out.append({
            "key": "murs", "title": "MURS - 154.570 and 154.600 first",
            "odds": "long shot",
            "needs": "A MURS radio. No license (95.305).",
            "do": "154.570 and 154.600 - the old Blue Dot and Green Dot "
                  "business channels, where most MURS radios and every "
                  "driveway alarm ship - then 151.820, .880 and .940 "
                  "(narrowband). Two watts and VHF: get high, get clear, and "
                  "call more than once. Whoever answers is close.",
            "why": "Few people listen to MURS on purpose, but the ones who "
                   "do - a farm, a hunting camp, a store - have a base "
                   "antenna on a pole and a telephone indoors. External "
                   "antennas are allowed on MURS (95.2741), which is why a "
                   "2 W base can hear across a county of flat ground.",
        })
    if "cb" in gear or not gear:
        out.append({
            "key": "cb", "title": "CB - channel 9, then 19",
            "odds": "worth trying",
            "needs": "A CB radio. No license, no call sign (95.305).",
            "do": "Channel 9 (27.065 AM) first: it is reserved by law for "
                  "emergency and traveller assistance (95.931(a)(2)), so "
                  "anyone on it is there to hear you. Then 19 (27.185), "
                  "where the trucks are - call with the road and the "
                  "mile marker. If the radio has sideband, 38 LSB is the "
                  "SSB calling channel: 12 W PEP and a quiet band. Plain "
                  "language; a handle is fine.",
            "why": "On a road with any freight on it, 19 is the busiest "
                   "frequency for a hundred miles, and a trucker on it has a "
                   "working radio, a telephone, and is going somewhere. When "
                   "10 m is open so is 11, and skip carries 4 W a long way "
                   "to somebody who can telephone your county from theirs.",
        })
    if _vhf(gear) and "gmrs" not in gear:
        # The awkward truth, said once and plainly rather than left to be
        # discovered: the handheld will tune these channels, listening to
        # them is legal and useful, and transmitting on them is 97.403
        # territory and nothing less. See personal.AMATEUR_ON_THESE.
        out.append({
            "key": "ham-on-frs", "title": "Your handheld hears the FRS/GMRS "
                                          "and MURS channels - listen there",
            "odds": "worth trying",
            "needs": "Any amateur VHF/UHF radio, in receive",
            "do": "Scan 462.550-462.725 and 467.5625-467.7125 (FRS/GMRS, 22 "
                  "channels), 154.570 and 154.600 (MURS). Voices there mean "
                  "people within a mile or two - a campground, a work crew, "
                  "a family on a trail - and knowing that changes what you "
                  "do next. Listening is legal on every one of them.",
            "why": personal.AMATEUR_ON_THESE["law"] + " " +
                   personal.AMATEUR_ON_THESE["judgment"],
        })

    out.append({
        "key": "emergency", "title": "If it is life or property: any means at all",
        "odds": "the rule",
        "needs": "Nothing but the situation being genuine",
        "do": "Call for help on whatever will carry - any frequency, any "
              "service, any power, licensed or not. Say MAYDAY or EMERGENCY, "
              "who you are, where you are, and what is wrong. Then stay put "
              "and keep the radio on. In this order:",
        "why": "47 CFR 97.403 says an amateur station may use any means of "
               "radiocommunication at its disposal to provide essential "
               "communication when life or property is in immediate danger and "
               "normal systems are not available; 97.405 says the same of a "
               "station in distress. That is the rule that makes the box the "
               "box: everything above is about being effective, and this one "
               "is about being allowed. It is not a loophole and it is not "
               "for convenience - but when it applies, it applies completely, "
               "and nobody has ever been penalised for it. The order is not "
               "in the rule; it is what an Elmer would tell you, and the "
               "reason for it is the third step: a public-safety channel is "
               "somebody's working frequency, and the FRS, GMRS and CB "
               "channels have people on them who can telephone.",
        "ladder": personal.LADDER,
    })

    # No license: the amateur avenues are not avenues. What is left is the
    # personal services and the emergency rule, which is the honest list -
    # and a longer one than most people with a blister-pack pair suspect.
    if rank < 0:
        for way in out:
            if way["key"] not in PERSONAL_KEYS:
                way["odds"] = "no"

    def sort_key(way):
        # The emergency rule is the floor under the list, not the top of it.
        # Offering it first would answer "how do I get a message out" with
        # "declare an emergency", which is wrong for a flat tyre and dulls the
        # one entry that must keep its force for the day it is needed.
        return (way["key"] == "emergency",
                -ODDS_RANK.get(way["odds"], 0),
                way["key"] != "repeater")
    return [w for w in sorted(out, key=sort_key) if w["odds"] != "no"]


def summary(lat, lon, gear=(), license="Technician", now=None, conn=None, gmrs=None):
    """The whole answer, with the reasoning that produced it attached."""
    found = ways(lat, lon, gear, license, now=now, conn=conn, gmrs=gmrs)
    cover = repeaters.coverage(lat, lon)
    return {
        "ways": found,
        "coverage": cover,
        "sun": sun_state(lat, lon, now),
        # Kept for anything still asking the old question. "Daytime" now means
        # the absorber is up, which is what it was always taken to mean.
        "daytime": sun_state(lat, lon, now) == "lit",
        "license": license,
        "gear": sorted(gear or []),
        "note": ("Start with the top of this list and work down. Every entry "
                 "is something that has worked for somebody; none of them is "
                 "a promise. Height and a clear horizon do more than power at "
                 "VHF, and patience does more than either."),
    }
