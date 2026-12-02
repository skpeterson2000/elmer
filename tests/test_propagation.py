#!/usr/bin/env python3
"""Checks for the band-quality model behind the band plan's second bar.

    python3 tests/test_propagation.py

The number this produces gets read by somebody deciding whether to call CQ on
SSB now or come back at eight o'clock and use CW, so what is tested here is not
particular values - it is a model, and the values will move as it is tuned -
but the things about the ionosphere that must never come out backwards.

Nothing here touches the network. The model is arithmetic over a flux figure, a
sun angle and a K index; the fetching is somebody else's job.
"""
# runtests: alone - it times the reach map against a budget, so it runs by itself after the rest.
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _isolate  # noqa: E402,F401  - before anything from elmer
from elmer import propagation as P  # noqa: E402

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'}  {label}: {got!r}"
          + ("" if ok else f"  (wanted {want!r})"))
    if not ok:
        FAILS.append(label)


def score(mhz, muf, elevation, k=2):
    return P.band_score(mhz, muf, elevation, k)["score"]


def main():
    # A quiet sun, a mid-latitude QTH, a settled field.
    day_muf, _ = P.estimate_muf(110, 45)
    night_muf, _ = P.estimate_muf(110, -30)

    print("\n-- the shape of the day --")
    # The D layer exists only in daylight and absorbs hardest at the bottom of
    # the spectrum, which is the whole reason 80m is a local band at noon.
    check("80m is better at night than at noon",
          score(3.5, night_muf, -30) > score(3.5, day_muf, 45), True)
    check("40m is better at night than at noon",
          score(7.0, night_muf, -30) > score(7.0, day_muf, 45), True)
    # Not merely "better": 40 m at noon read Good, 63/100, the same green as
    # midnight, and every operator knows it is a regional band at midday with
    # anything further being CW and FT8 work. A full hop through the D layer
    # at its thickest is Fair at best; 80 m for the same hop is shut.
    noon40 = P.band_score(7.0, day_muf, 45, 1.0)
    check("  and at noon 40 m is Fair for a full hop, not Good",
          (noon40["label"], 35 <= noon40["score"] < 60), ("Fair", True))
    check("  said as CW and FT8, not SSB", "SSB will be a struggle" in noon40["modes"], True)
    check("  while 80 m is shut for the same hop", score(3.5, day_muf, 45) < 15, True)
    check("  30 m - the daytime low band - is Good", P.band_score(10.1, day_muf, 45, 1.0)["label"] in ("Good", "Excellent"), True)
    check("  and 40 m at midnight is where it was", score(7.0, night_muf, -30) >= 84, True)
    # And the F layer thins after dark, which takes the high bands with it.
    check("20m is better at noon than at night",
          score(14.0, day_muf, 45) > score(14.0, night_muf, -30), True)

    print("\n-- the MUF is a ceiling, not a suggestion --")
    check("a band well above the MUF is shut", score(28.0, 12.0, 30), 0)
    check("  and just over it is poor, not shut",
          0 < score(13.0, 12.0, 30) < 35, True)
    check("just under the MUF is the best place to be",
          score(10.0, 12.0, 30) > score(3.5, 12.0, 30), True)

    print("\n-- a disturbed field costs everybody --")
    quiet = score(14.0, day_muf, 45, k=1)
    storm = score(14.0, day_muf, 45, k=7)
    check("a K7 storm scores lower than a quiet field", storm < quiet, True)
    check("  and says so in words",
          "flutter" in P.band_score(14.0, day_muf, 45, 7)["why"], True)

    print("\n-- the F layer thins at night, it does not vanish --")
    # The model used to close 40m at midnight in a quiet sun, which is the one
    # thing every operator knows to be false.
    for sfi in (68, 75, 90):
        muf, fof2 = P.estimate_muf(sfi, -40)
        check(f"a quiet midnight at SFI {sfi} still keeps 40m open",
              score(7.0, muf, -40) >= 35, True)

    print("\n-- a score with no distance on it is a trap --")
    # The rating is against MUF(3000), a full hop. On a night with foF2 at 4,
    # 30m rates Good and cannot reach anything within a thousand miles - so
    # somebody reads Good, calls CQ for a local contact, hears nothing, and
    # concludes the tool is wrong. It was not wrong, it was unqualified.
    local = P.band_score(3.5, 11.3, -37, 2.0, 4.0)
    far = P.band_score(10.1, 11.3, -37, 2.0, 4.0)
    shut = P.band_score(14.0, 11.3, -37, 2.0, 4.0)
    check("a band under the critical frequency reaches everywhere",
          local["reaches_local"], True)
    check("  and says so in the reasons", "closer than" in local["why"], False)
    check("a band above it rates well and still reaches nothing near",
          far["score"] >= 60 and far["skip_km"] > 1000, True)
    check("  and the words carry the distance",
          "closer than" in far["why"], True)
    check("a band nothing returns from says that, not a distance",
          shut["skip_km"], None)
    check("the skip zone grows as the frequency climbs",
          P.band_score(7.0, 11.3, -37, 2.0, 4.0)["skip_km"] < far["skip_km"], True)
    check("and with no measured foF2 it makes no claim at all",
          "skip_km" in P.band_score(10.1, 11.3, -37, 2.0), False)
    # The instinct on being told a band cannot reach nearby is to change the
    # antenna. It is the wrong lever: the antenna picks what leaves, the
    # ionosphere picks what returns, and a vertical launches lower - landing
    # further out, not nearer. Frequency is the lever, so the band is named.
    check("a band that cannot reach nearby names one that can",
          far["fills_the_gap"], "80m")
    check("  and a band with no gap has nothing to suggest",
          local["fills_the_gap"], None)
    check("  with nothing suggested when no band is under foF2",
          P.band_score(7.0, 4.0, -37, 2.0, 1.2)["fills_the_gap"], None)
    # Launching lower pushes the first landfall further out. This is the fact
    # that makes "just use a vertical" wrong, so it is worth pinning down.
    from elmer import patterns as _PA
    check("a shallower launch lands further away, not nearer",
          _PA._hop_km(10, 300.0) > _PA._hop_km(30, 300.0), True)

    print("\n-- what a score is worth in practice --")
    check("a good band is open to SSB",
          "SSB" in P.band_score(10.1, 12.0, 20)["modes"], True)
    check("a marginal one is CW and FT8", P._pick(P.MODES, 45),
          "CW and FT8 comfortably; SSB will be a struggle")
    check("a bad one is FT8 or nothing", P._pick(P.MODES, 25),
          "FT8 and CW only")
    check("and a shut band says so", P._pick(P.MODES, 5),
          "nothing much - the band is not open")

    print("\n-- the next 24 hours --")
    start = datetime(2026, 9, 7, 12, 0, tzinfo=timezone.utc)
    hours = P.outlook(7.0, 44.98, -93.27, sfi=110, k_index=2, start=start)
    check("an hour a piece, and the hour it starts", len(hours), 25)
    check("  starting where it was told to", hours[0]["at"], start.isoformat())
    check("  and every one of them scored",
          all(0 <= h["score"] <= 100 for h in hours), True)
    check("  with day and night in it",
          len({h["day"] for h in hours}), 2)
    # 40m is a night band, so its best hour is not a daylight one. It is not
    # at the gray line either: with no path and no far end, nothing here can
    # produce the terminator enhancement, and the model settles on the middle
    # of the night. Saying otherwise - as this comment used to - was claiming
    # something the numbers do not show.
    best = max(hours, key=lambda h: h["score"])
    check("40m's best hour is not the middle of the day",
          best["elevation"] < 15, True)
    noon = max(hours, key=lambda h: h["elevation"])
    check("20m's best hour is not", max(
        P.outlook(14.0, 44.98, -93.27, sfi=110, start=start),
        key=lambda h: h["score"])["day"], True)
    check("  and the sun is up at local noon", noon["day"], True)

    print("\n-- one line through the MUF, not a cliff --")
    # 86 at 0.99 of the MUF and 34 at 1.01 is what this used to say, and on a
    # night with the measured MUF sitting on 20 m the band read Excellent,
    # Poor, Excellent, Poor from hour to hour as the model breathed round it.
    steps = [P.band_score(14.0, 14.0 / r, -30.0, 1.0)["score"]
             for r in (0.80, 0.85, 0.90, 0.95, 0.99, 1.00, 1.01, 1.05, 1.10, 1.20, 1.30, 1.34)]
    check("the score falls without a jump from the peak to nothing",
          all(a >= b for a, b in zip(steps, steps[1:])), True)
    check("  and by nothing like fifty points between neighbours near the MUF",
          max(abs(a - b) for a, b in zip(steps[3:8], steps[4:9])) <= 20, True)
    # The knee is soft on the near side: leaving the peak the band is still
    # nearly at its best, and 30 m at 0.85 of the MUF is as good as it gets.
    check("  a soft knee: 0.85 of the MUF is still in the nineties",
          P.band_score(14.0, 14.0 / 0.85, -30.0, 1.0)["score"] >= 95, True)
    check("  and 0.9 is still Excellent", P.band_score(14.0, 14.0 / 0.9, -30.0, 1.0)["score"] >= 85, True)
    check("  half its peak at the MUF itself - a coin toss for a full hop",
          P.band_score(14.0, 14.0, -30.0, 1.0)["score"], 50)
    check("  and shut a third above it", steps[-1], 0)
    check("  with the words matching",
          "coin toss" in P.band_score(14.0, 14.0, -30.0, 1.0)["why"], True)
    check("  a band well under the MUF is where it was", P.band_score(7.0, 14.2, -30.0, 1.0)["score"] >= 84, True)

    print("\n-- a measurement beats a model about the level --")
    plain = P.outlook(14.0, 44.98, -93.27, sfi=110, start=start)
    measured = round(plain[0]["muf"] * 1.4, 1)
    anchored = P.outlook(14.0, 44.98, -93.27, sfi=110, start=start,
                         muf_now=measured)
    check("the curve is scaled to meet what was measured",
          abs(anchored[0]["muf"] - measured) < 0.6, True)
    check("  and two-thirds of it the next hour, as the reading lets go",
          abs(anchored[1]["muf"] / plain[1]["muf"] - (1 + 0.4 * 2 / 3)) < 0.05, True)
    # Half a day on, the reading is history and the model speaks alone: the
    # same sun angle on the far side of a night is not the same sky.
    check("  but not the far side of the day",
          abs(anchored[12]["muf"] / plain[12]["muf"] - 1.0) < 0.05, True)
    # A reading that disagrees with the model by more than the model could
    # plausibly be wrong by is a different sky, or a broken station.
    check("a wild reading is bounded rather than believed",
          P.muf_anchor(110, 44.98, -93.27, 400.0), P.ANCHOR_RANGE[1])
    check("  and no reading at all changes nothing",
          P.muf_anchor(110, 44.98, -93.27, None), 1.0)

    print("\n-- when a band is worth using --")
    night = P.outlook(3.5, 44.98, -93.27, sfi=110, k_index=2, start=start)
    runs = P.windows(night)
    check("80m has a window and it is at night", bool(runs), True)
    check("  and it does not run the whole day",
          runs[0]["from"] != night[0]["at"] or len(runs) > 1
          or runs[0]["to"] != night[-1]["at"], True)
    shut = [dict(h, score=0) for h in night]
    check("a band that is never open has no window", P.windows(shut), [])
    # "Best about 89/100" is half a sentence. What somebody wants out of a
    # forecast is the hour to be at the radio, and the window carried the
    # height of the peak without ever saying when it fell.
    check("a window says when its peak is, not only how high",
          all("best_at" in w for w in runs), True)
    for run in runs:
        inside = [h for h in night if run["from"] <= h["at"] <= run["to"]]
        check("  and the hour named is the one that scores highest",
              max(h["score"] for h in inside), run["best"])
        check("    at the time it actually happens",
              next(h["at"] for h in inside if h["score"] == run["best"]),
              run["best_at"])
        check("    which falls inside the window it belongs to",
              run["from"] <= run["best_at"] <= run["to"], True)

    print("\n-- the absorbing layer is 80 km up, not underfoot --")
    # The D layer keeps its daylight about nine degrees longer than the ground
    # does, because it is 80 km closer to the sun's line. The term this
    # replaces switched absorption off at the geometric horizon, so the low
    # bands opened nine degrees early and did it between one sample and the
    # next.
    import math as _math
    check("the dip is geometry, not a tuned number",
          round(P.D_LAYER_DIP, 3),
          round(_math.degrees(_math.acos(P.EARTH_RADIUS_KM /
                                         (P.EARTH_RADIUS_KM + P.D_LAYER_KM))), 3))
    check("  which for 80 km is about nine degrees",
          8.5 < P.D_LAYER_DIP < 9.6, True)

    def absorbed(mhz, elev):
        """How much the D layer is taking out, in points of score."""
        clear = P.band_score(mhz, 100.0, -90.0, 0)["score"]
        return clear - P.band_score(mhz, 100.0, elev, 0)["score"]

    check("the band is not wide open the moment the sun touches the horizon",
          absorbed(3.5, 0.0) > 5, True)
    check("  and absorption is gone once the layer itself is in the dark",
          absorbed(3.5, -(P.D_LAYER_DIP + 0.5)), 0)
    check("  with nothing left well below that", absorbed(3.5, -20.0), 0)
    # A step would show up as two values where there should be a slope.
    slope = [absorbed(3.5, e) for e in (6, 3, 0, -3, -6, -9)]
    check("the evening is a ramp, not a cliff",
          len(set(slope)), len(slope))
    check("  running downhill the whole way",
          all(a >= b for a, b in zip(slope, slope[1:])), True)
    # A couple of points of a hundred at a 30-degree sun: the D layer's bill
    # falls as 1/f^1.6 and at 28 MHz there is almost nothing left to charge.
    check("high bands barely notice it either way",
          absorbed(28.0, 30.0) < 5, True)

    print("\n-- the night is not one number --")
    # The old model's day term was sin(elevation) to a power, which is exactly
    # zero at every negative angle, so every hour of every night at every
    # latitude came out identical - and a quarter low. That flatness is what
    # made the band conditions page and the Lab disagree about foF2.
    deep = P._fof2(110, -60, 45)
    dusk = P._fof2(110, -8, 45)
    check("dusk has more layer left than the middle of the night", dusk > deep, True)
    check("  and the difference is real, not rounding",
          dusk - deep > 0.2, True)
    check("the sun still moves it after it has set",
          len({round(P._fof2(110, e, 45), 2) for e in (-40, -20, -10)}), 3)
    check("and noon is well above any of them", P._fof2(110, 60, 45) > dusk, True)

    print("\n-- the model cannot assert an ionosphere that has never existed --")
    # A fitted curve and a multiplier do not know what the earth does. Left
    # alone they stacked up to a MUF near 130 MHz, which is not a prediction,
    # it is arithmetic that got away - and it would be quoted back as fact
    # because it appeared on a screen with a number next to it.
    check("foF2 is held to what has been observed",
          P._fof2(400, 90, 0), P.FOF2_OBSERVED[1])
    check("  even after an ionosonde correction is applied",
          P.levels(400, 90, 0, 3.66, 2.0)[1], P.FOF2_OBSERVED[1])
    check("  and it cannot be talked below the floor either",
          P._fof2(0, -90, 89) >= P.FOF2_OBSERVED[0], True)
    check("the ceiling is where the equatorial anomaly really tops out",
          14.0 <= P.FOF2_OBSERVED[1] <= 17.0, True)
    # It has to stay generous enough for the rare things that do happen.
    check("a 6m F2 opening is still reachable, because it is real",
          P.levels(240, 90, 10, 3.6, 1.3)[0] > 50.0, True)
    check("  while an ordinary evening is untouched",
          P.levels(110, -20, 46)[0] < 15.0, True)

    print("\n-- where you are, not just when --")
    check("the tropics carry more layer than the poles",
          P._fof2(110, 30, 10) > P._fof2(110, 30, 65), True)
    check("  and the two hemispheres are alike",
          P._fof2(110, 30, 40), P._fof2(110, 30, -40))
    check("no QTH is treated as mid-latitude",
          P._fof2(110, 30), P._fof2(110, 30, P.ASSUMED_LATITUDE))

    print("\n-- a reading is carried as an error, not as a level --")
    # The bug this replaces: a sonde's reading was divided by the model
    # evaluated at the *operator's* location, so "the model is low" and "the
    # sonde is in daylight and I am not" arrived as a single number. Corrected
    # at the station's own sun angle, a station that agrees with the model must
    # produce a factor of 1.0 however far away it is and whatever its sun is
    # doing - which is the whole reason the radius can be opened up.
    when = datetime(2026, 9, 7, 12, 0, tzinfo=timezone.utc)
    here = (45.0, -93.0)

    def honest(lat, lon, scale=1.0):
        """A station reporting exactly what the model expects of it."""
        elev = P.solar_elevation(lat, lon, when)
        return {"lat": lat, "lon": lon, "name": f"{lat},{lon}",
                # What the model expects of it now, which includes the layer's
                # own lag - the same figure calibration will compare against.
                "fof2": P._fof2(110, elev, lat,
                                P.f2_drive(lat, lon, when), when) * scale,
                "m3000": 2.9, "age_minutes": 5}

    for lon in (-93.0, -120.0, -70.0):
        agrees = P.calibration(110, *here, when=when, sondes=[honest(45.0, lon)])
        check(f"a station at {lon:.0f} that agrees with the model asks for no change",
              agrees["factor"], 1.0)
    far = P.calibration(110, *here, when=when, sondes=[honest(25.0, -110.0)])
    check("  and so does one 2600 km off in a different latitude and sun",
          far["factor"], 1.0)
    check("    which the old anchor could not have managed",
          round(P.muf_anchor(110, *here,
                             P._fof2(110, P.solar_elevation(25.0, -110.0, when), 25.0) * 2.9,
                             when), 2) != 1.0, True)

    # And a station that really does disagree is still believed.
    low = P.calibration(110, *here, when=when, sondes=[honest(45.0, -100.0, 1.4)])
    check("a station reading 40% high moves the model 40%", low["factor"], 1.4)

    print("\n-- one bad station cannot drag it --")
    # The autoscaler loses the F2 trace often enough that this matters, and the
    # broken station is as likely as any other to be the closest one.
    votes = [honest(45.0, -93.0, 3.0),        # nearest, and wrong
             honest(45.0, -100.0), honest(45.0, -86.0)]
    robust = P.calibration(110, *here, when=when, sondes=votes)
    check("the weighted median ignores the outlier", robust["factor"], 1.0)
    check("  though it still counted the station", robust["stations"], 3)
    check("a reading beyond all reason is bounded",
          P.calibration(110, *here, when=when,
                        sondes=[honest(45.0, -93.0, 40.0)])["factor"],
          P.ANCHOR_RANGE[1])
    check("  and says that is what happened",
          P.calibration(110, *here, when=when,
                        sondes=[honest(45.0, -93.0, 40.0)])["source"], "bounded")
    check("nothing in range is admitted rather than guessed",
          P.calibration(110, *here, when=when, sondes=[honest(-40.0, 140.0)]), None)
    check("  and no QTH means no calibration at all",
          P.calibration(110, None, None, when=when, sondes=[honest(45.0, -93.0)]), None)

    print("\n-- distance costs, but is no longer a cliff --")
    near_w = 1.0 / (1.0 + (200.0 / P.CALIBRATION_HALF_KM) ** 2)
    far_w = 1.0 / (1.0 + (4000.0 / P.CALIBRATION_HALF_KM) ** 2)
    check("a close station outvotes a distant one", near_w > 4 * far_w, True)
    check("  but the distant one still has a voice", far_w > 0.0, True)
    check("the old 2000 km cliff is gone", P.CALIBRATION_KM > 2000, True)

    print("\n-- foF2 and MUF are the same number twice --")
    # They are shown on different pages. They must not be able to drift.
    muf, fof2 = P.estimate_muf(110, 30, 45, 2.9)
    check("MUF is foF2 times the secant factor, and nothing else",
          abs(muf - fof2 * 2.9) < 0.1, True)
    check("a measured M(3000) is used when there is one",
          P.estimate_muf(110, 30, 45, 2.5)[0] < P.estimate_muf(110, 30, 45, 3.4)[0],
          True)
    check("  and the fallback is the network median, not 3.2",
          P.M3000_DEFAULT, 2.9)

    print("\n-- the low bands are not charged twice for the D layer --")
    # 80 m is at its worst under a midday sun and at its best in the middle of
    # the night. Both halves have to come out of the same function, because a
    # forecast that says otherwise is telling somebody to stay off the band at
    # the hour it is theirs.
    noon = P.band_score(3.75, 12.0, 60.0)["score"]
    dark = P.band_score(3.75, 12.0, -20.0)["score"]
    check("80 m at noon is poor", noon < 40, True)
    check("  and after dark it is excellent", dark >= 80, True)
    check("  which is the way round it actually is", dark > noon + 40, True)
    check("the reason is given once it matters",
          "not there" in P.band_score(3.75, 12.0, -20.0)["why"], True)

    print("\n-- and the relief is the D layer's, so daylight keeps its own --")
    # It is the complement of the absorption being charged, so with the layer
    # at full strength it is worth nothing and the daytime answer is the one
    # it always was. Under a lower sun the layer is weaker and a little comes
    # back, which is the same slope the absorption itself runs down.
    bare = 45.0 + 55.0 * max(0.0, 1.0 - abs((3.75 / 12.0) - 0.8) / 0.8)

    def charged(elevation):
        return min(P.D_ABSORPTION_CAP, P.D_ABSORPTION
                   * (max(0.0, math.sin(math.radians(
                       min(90.0, elevation + P.D_LAYER_DIP)))) ** 0.6)
                   * (3.5 / 3.75) ** 1.6)

    check("with the sun overhead nothing is given back",
          P.band_score(3.75, 12.0, 90.0)["score"],
          round(max(0.0, bare - charged(90.0))))
    for elevation in (60.0, 45.0):
        lift = P.band_score(3.75, 12.0, elevation)["score"] - \
            round(max(0.0, bare - charged(elevation)))
        check(f"sun {elevation:g}: a weaker layer gives a little back",
              0 <= lift <= 5, True)

    print("\n-- and only to the bands it was taxing --")
    # 10 m well under a very high MUF is not held down by the D layer, so it
    # must not improve at nightfall. This is the check that caught the first
    # draft of the relief, which lifted every band below the MUF.
    high_dark = P.band_score(28.0, 100.0, -90.0, 0)["score"]
    high_lit = P.band_score(28.0, 100.0, 30.0, 0)["score"]
    check("10 m barely notices the terminator", high_dark - high_lit <= 4, True)
    check("  where 80 m notices it a great deal",
          P.band_score(3.5, 100.0, -90.0, 0)["score"]
          - P.band_score(3.5, 100.0, 30.0, 0)["score"] > 25, True)

    print("\n-- a band over the MUF is not rescued by nightfall --")
    shut = P.band_score(14.1, 12.0, -20.0)
    check("20 m above a night MUF stays shut", shut["score"] < 35, True)
    check("  and says why", "above the" in shut["why"], True)

    print("\n-- night ordering survives the relief --")
    night = {mhz: P.band_score(mhz, 12.0, -20.0)["score"]
             for mhz in (1.8, 3.75, 7.1, 10.1)}
    check("30 m beats 40 beats 80 beats 160",
          [night[10.1] >= night[7.1], night[7.1] >= night[3.75],
           night[3.75] >= night[1.8]], [True, True, True])

    print("\n-- and a measurement is not held across a sky it never saw --")
    # An anchor whose sky was not recorded used to be treated as valid under
    # every sky there is, which carried a noon ionosonde reading through the
    # following midnight and held the MUF up all night.
    start = datetime(2026, 9, 9, 18, 0, tzinfo=timezone.utc)
    lat, lon = 46.6, -94.3
    told = P.outlook(3.75, lat, lon, 150.0, 2.0, start=start, anchor=1.45,
                     anchor_sun=P.solar_elevation(lat, lon, start))
    untold = P.outlook(3.75, lat, lon, 150.0, 2.0, start=start, anchor=1.45,
                       anchor_sun=None)
    night_told = max(r["muf"] for r in told if r["regime"] == "dark")
    night_untold = max(r["muf"] for r in untold if r["regime"] == "dark")
    check("an unrecorded sky is assumed to be this one",
          abs(night_told - night_untold) < 0.05, True)
    # Noon here is near 35 MHz on a 1.45 anchor; the night, released, is
    # the model's own - about 15 at SFI 150 in September now the season is
    # in (the record has September nights 11% above the sun-angle model).
    check("  so the night MUF is the night's, not noon's",
          night_untold < 20.0 and night_untold < 0.6 * told[0]["muf"], True)
    check("and 80 m gets its night back",
          max(r["score"] for r in untold if r["regime"] == "dark") >= 80, True)

    print("\n-- the layer chases the sun, it does not follow it --")
    # Production switches on with sunlight; loss at F2 heights does not switch
    # off with it. So the morning rise is prompt, the afternoon is held up, and
    # foF2 peaks after local noon rather than at it.
    #
    # Scanned finely and on the unrounded figure, because the claim is about
    # where the peak falls: hourly samples and a tenth of a megahertz of
    # rounding would both smear it into a plateau and prove nothing.
    lat, lon = 46.6, -94.3
    base = datetime(2026, 9, 9, 0, 0, tzinfo=timezone.utc)
    grid = [base + timedelta(minutes=10 * n) for n in range(6 * 24)]
    noon = max(grid, key=lambda t: P.solar_elevation(lat, lon, t))
    peak = max(grid, key=lambda t: P._fof2(
        150.0, P.solar_elevation(lat, lon, t), lat, P.f2_drive(lat, lon, t)))
    after = (peak - noon).total_seconds() / 3600.0
    check("the layer's best hour is after the sun's", after > 0.5, True)
    check("  by no more than the lag it was given",
          after <= P.F2_LAG_HOURS + 0.2, True)
    check("  and with no lag the two coincide",
          abs((max(grid, key=lambda t: P._fof2(
              150.0, P.solar_elevation(lat, lon, t), lat))
               - noon).total_seconds()) < 700, True)

    print("\n-- the same sun twice, and not the same layer --")
    # The asymmetry is the point. At equal sun heights either side of noon the
    # layer is fuller in the afternoon, because in the morning it is still
    # filling and in the afternoon it is still draining.
    up_at, down_at = noon - timedelta(hours=4), noon + timedelta(hours=4)
    rising = P.solar_elevation(lat, lon, up_at)
    falling = P.solar_elevation(lat, lon, down_at)
    check("the sun is at the same height either side of noon",
          abs(rising - falling) < 2.0, True)
    up = P.levels(150.0, rising, lat, drive=P.f2_drive(lat, lon, up_at))[1]
    down = P.levels(150.0, falling, lat,
                    drive=P.f2_drive(lat, lon, down_at))[1]
    check("  but the layer is fuller on the way down", down > up, True)
    check("  where the old model could barely tell them apart",
          abs(P.levels(150.0, rising, lat)[1]
              - P.levels(150.0, falling, lat)[1]) < 0.2, True)

    print("\n-- and the lag does not reach into the middle of the night --")
    deep = datetime(2026, 9, 9, 8, 0, tzinfo=timezone.utc)   # local small hours
    el = P.solar_elevation(lat, lon, deep)
    check("the sun is well down", el < -25, True)
    check("  and foF2 there is the model's own",
          abs(P.levels(150.0, el, lat, drive=P.f2_drive(lat, lon, deep))[1]
              - P.levels(150.0, el, lat)[1]) <= 0.3, True)
    check("an angle with no time attached is unlagged, as it always was",
          P._fof2(150.0, 30.0, 45.0), P._fof2(150.0, 30.0, 45.0, None))

    print("\n-- a peak is a stretch, and the window says how wide --")

    def strip(scores, first=6):
        """Hourly rows with the scores given, starting at `first` o'clock."""
        return [{"at": (datetime(2026, 9, 9, first, tzinfo=timezone.utc)
                        + timedelta(hours=n)).isoformat(), "score": v}
                for n, v in enumerate(scores)]

    # A flat top. Naming its first hour and stopping is the thing this fixes.
    flat = P.windows(strip([40, 60, 89, 89, 89, 89, 70, 30]))
    check("one window", len(flat), 1)
    check("  whose peak runs from the first of the flat hours",
          flat[0]["best_from"], strip([0] * 8)[2]["at"])
    check("  to the last of them", flat[0]["best_to"],
          strip([0] * 8)[5]["at"])
    check("  and says how many hours that is", flat[0]["best_hours"], 3)
    check("  while still naming where it starts",
          flat[0]["best_at"], flat[0]["best_from"])

    print("\n-- and a window ends on the last usable hour --")
    check("not on the first unusable one", flat[0]["to"],
          strip([0] * 8)[6]["at"])
    check("  with the width of the window given too", flat[0]["hours"], 6)

    print("\n-- a genuinely sharp peak is still reported as one hour --")
    sharp = P.windows(strip([40, 50, 95, 60, 45]))
    check("the peak has no width to speak of",
          sharp[0]["best_from"], sharp[0]["best_to"])
    check("  which is an hour, not nothing", sharp[0]["best_hours"], 1)

    print("\n-- and an equal hour across a dip is a second chance --")
    # Two openings, not one eight-hour one. The plateau has to be contiguous
    # or the sentence promises a band that shut in the middle of it.
    split = P.windows(strip([88, 88, 20, 88, 88]))
    check("two windows", len(split), 2)
    check("  and the first peak stops at the dip",
          split[0]["best_to"], strip([0] * 5)[1]["at"])
    check("  with the second starting after it",
          split[1]["best_from"], strip([0] * 5)[3]["at"])

    print("\n-- a band that never shuts is one window all day --")
    always = P.windows(strip([70] * 25))
    check("one window", len(always), 1)
    check("  twenty-four hours wide", always[0]["hours"], 24)
    check("a band that never opens has no window",
          P.windows(strip([10] * 25)), [])

    print("\n-- and the DX caveat is not the same at both ends of HF --")
    from elmer import patterns as PA  # noqa: E402
    low = PA.qualify(PA.reach("dipole", "dx", 3.885, height_ft=128), 3.885)
    high = PA.qualify(PA.reach("dipole", "dx", 28.4, height_ft=35), 28.4)
    check("80 m is told the ring is a night one",
          "night ring" in low["real"], True)
    check("  and never that it closes after dark",
          "closes after dark" in low["real"], False)
    check("10 m is told the opposite",
          "closes after dark" in high["real"], True)
    check("  and never that its hours are after dark",
          "night ring" in high["real"], False)
    check("the middle of HF is told it runs both",
          "day and night" in PA.dx_hours(14.2), True)
    # With no frequency it says nothing about the clock at all, because half
    # the guesses would be backwards.
    check("no band, no claim about the hour", "dark" in PA.dx_hours(None),
          False)
    check("  and the regional caveat is untouched",
          "critical frequency" in PA.QUALIFIED["regional"][1], True)

    print("\n-- 11 m, rated with its neighbours --")
    names = [name for name, _, _ in P.BANDS]
    check("11 m sits between 12 m and 10 m", names[names.index("12m") + 1: names.index("10m")], ["11m"])
    check("  in the same wall-chart group", dict((n, g) for n, _, g in P.BANDS)["11m"], "12m-10m")
    check("  and is marked as a personal service", P.PERSONAL.get("11m"), "CB")
    ham = {"conditions": {("12m-10m", "day"): "Good", ("12m-10m", "night"): "Poor"}, "vhf": {}}
    rows = {r["band"]: r for r in P._band_rows(ham, "lit", 31.0)}
    check("it gets the group's rating by day", rows["11m"]["rating"], "Good")
    rows = {r["band"]: r for r in P._band_rows(ham, "lit", 25.0)}
    check("  and the MUF note when the MUF is under it", "above the estimated" in rows["11m"]["note"], True)
    sky = P.path_bands(1500.0, fof2=9.0, hmf2=300.0)
    check("the path tool rates it", any(r["band"] == "11m" for r in sky["bands"]), True)
    check("  but never names it as the band that fills a gap", sky.get("fills_the_gap") != "11m", True)

    print("\n-- where a band reaches, as a map --")
    snap = {"sfi": 120.0, "k_index": 2.0, "hmf2": 300.0, "muf": 20.0, "fof2": 6.0, "muf_source": "test",
            "calibration": {"factor": 1.0, "m3000": 3.1}}
    noon_utc = datetime(2026, 6, 21, 18, 0, tzinfo=timezone.utc)      # midday over Minnesota, night over Asia
    m = P.reach_map(14.0, 46.6, -94.31, snap, when=noon_utc)
    check("a five-degree grid over the globe", (m["rows"], m["cols"], len(m["cells"]), len(m["night"])), (36, 72, 2592, 2592))
    def reach(mm, lat, lon):
        r = int(round((mm["lat0"] - lat) / mm["step"])); c = int(round((lon - mm["lon0"]) / mm["step"]))
        return mm["cells"][r * mm["cols"] + c], mm["night"][r * mm["cols"] + c]
    m40 = P.reach_map(7.0, 46.6, -94.31, snap, when=noon_utc)
    m10 = P.reach_map(28.0, 46.6, -94.31, snap, when=noon_utc)
    check("800 km out at noon: inside 20 m's skip, shut; 40 m carries it", (reach(m, 45, -105)[0], reach(m40, 45, -105)[0] > 0), (0, True))
    check("Europe at noon here is reached on 20 m, in daylight", (reach(m, 45, 5)[0] > 0, reach(m, 45, 5)[1]), (True, False))
    check("Japan is in the dark, and 20 m is shut there while 40 m carries", (reach(m, 35, 135)[1], reach(m, 35, 135)[0], reach(m40, 35, 135)[0] > 0), (True, 0, True))
    check("10 m reaches fewer cells than 20 m under a 20 MHz MUF", sum(1 for c in m10["cells"] if c > 0) < sum(1 for c in m["cells"] if c > 0), True)
    w = P.reach_map(14.0, 46.6, -94.31, snap, when=noon_utc, step=0.5, window=(50, 40, -100, 30))
    check("a window at half a degree is its own grid, clamped not wrapped", (w["window"], w["rows"], w["cols"], w["lat0"], w["lon0"]), (True, 21, 61, 50, -100))
    profile = [w["cells"][20 * w["cols"] + j] for j in range(0, w["cols"], 3)]
    rises = [b - a for a, b in zip(profile, profile[1:]) if b != a]
    check("  the skip's edge is a slope, not a cliff - it takes more than one step to climb", len([r for r in rises if r > 0]) >= 3, True)
    # Every cell is now rated against its own hop's ceiling, so a row out
    # from the skip climbs to the sweet spot under that ceiling and then
    # eases as the band falls further under it - a peak, not a plateau.
    # What must not happen is a fall before the climb is done, or a cliff.
    top = profile.index(max(profile))
    check("  and nothing falls back before the sweet spot, and nothing after it is a cliff",
          (all(b >= a for a, b in zip(profile[:top], profile[1:top + 1])), all(a - b <= 25 for a, b in zip(profile[top:], profile[top + 1:]))), (True, True))
    dusk = datetime(2026, 6, 21, 2, 0, tzinfo=timezone.utc)      # 21:00 in Minnesota - dark here, day over Asia
    one = P.reach_map(3.5, 46.6, -94.31, snap, when=dusk)
    rt = P.reach_map(3.5, 46.6, -94.31, snap, when=dusk, mode="round")
    def at(mm, lat, lon):
        r = int(round((mm["lat0"] - lat) / mm["step"])); c = int(round((lon - mm["lon0"]) / mm["step"])); return mm["cells"][r * mm["cols"] + c]
    check("the round trip reads the sun at both ends: at dusk here, the leg out of our own twilight is the worse one, and dark Europe loses on 80 m",
          (at(one, 47.5, 7.5) > at(rt, 47.5, 7.5), at(rt, 47.5, 7.5) > 0), (True, True))
    check("  the two maps differ where an end is in twilight or daylight and agree where neither is",
          sum(1 for a, b in zip(one["cells"], rt["cells"]) if a != b) > 100, True)
    check("  the mode travels with the map", (one["mode"], rt["mode"]), ("oneway", "round"))
    check("nothing scores past a hundred or under nought", (max(m["cells"]) <= 100, min(m["cells"]) >= 0), (True, True))

    print("\n-- the antenna: the map weighted by the angle each hop leaves at --")
    sky = P.reach_map(7.0, 46.6, -94.31, snap, when=noon_utc)
    nvis = P.reach_map(7.0, 46.6, -94.31, snap, when=noon_utc, antenna={"kind": "invertedv", "height_wl": 0.1})
    high = P.reach_map(7.0, 46.6, -94.31, snap, when=noon_utc, antenna={"kind": "dipole", "height_wl": 0.5})
    lit = lambda mm: sum(1 for c in mm["cells"] if c > 0)
    check("a low inverted V and a high dipole no longer draw the same map", nvis["cells"] != high["cells"], True)
    def mean_at(mm, near):
        vals = []
        for i in range(mm["rows"]):
            for j in range(mm["cols"]):
                glat, glon = mm["lat0"] - i * mm["step"], mm["lon0"] + j * mm["step"]
                km = math.hypot((glat - 46.6) * 111.0, (glon + 94.31) * 111.0 * math.cos(math.radians(46.6)))
                if (km < 500) if near else (2000 < km < 3500):
                    vals.append(mm["cells"][i * mm["cols"] + j])
        return sum(vals) / max(1, len(vals))
    check("  the NVIS wire is dimmer than the sky far out and no dimmer near; the high dipole the other way about",
          # a tenth of a wave up the image adds nothing straight up over real ground - a fifth is where it adds - so "no dimmer" is within a few points
          (mean_at(nvis, False) < 0.6 * mean_at(sky, False), mean_at(nvis, True) >= mean_at(sky, True) - 4, mean_at(high, True) < mean_at(nvis, True)), (True, True, True))
    check("  the high dipole lights nearly every cell the sky does", lit(high) > lit(sky) * 0.95, True)
    check("  Miami, 2500 km out: dim on the NVIS wire - some nine decibels down at that angle, which real ground does not make a null - and kept on the high dipole",
          (at(nvis, 25.5, -80.0) < 0.6 * at(sky, 25.5, -80.0), at(high, 25.5, -80.0) > 1.5 * at(nvis, 25.5, -80.0)), (True, True))
    check("  Chicago, 600 km: the NVIS wire still carries it", at(nvis, 42.5, -87.5) > 0, True)
    check("  the map says which antenna it was weighted for, and the sky alone says none", (nvis["antenna"]["kind"], sky["antenna"]), ("invertedv", None))
    w_low, w_high = P.takeoff_weights("invertedv", 0.1, 300.0), P.takeoff_weights("dipole", 0.5, 300.0)
    check("the weight is the antenna's pattern at the hop's angle: a low wire strong at 300 km and nothing at 2500, a high one the other way round",
          (w_low(300) > 0.9, w_low(2500) < 0.6, w_high(2500) > w_high(300)), (True, True, True))
    check("  and never past the ground's 6 dB or under nought", all(0.0 <= w_high(km) <= P.WEIGHT_CAP for km in range(0, 4000, 50)), True)
    from elmer import patterns as A
    lobe = lambda kind, h, **kw: max(A.elevation(kind, h, **kw), key=lambda p: p["field"])["deg"]
    check("over real ground a vertical's lobe lifts off the horizon; over salt water it stays down; over perfect ground it is on it",
          (15 <= lobe("quarter", 0.0, mhz=14.0) <= 35, lobe("quarter", 0.0, mhz=14.0, ground="sea") <= 12, lobe("quarter", 0.0)), (True, True, 0.0))
    check("  a wire a tenth of a wavelength up radiates overhead, half a wavelength up near 28 degrees",
          (lobe("dipole", 0.1, mhz=7.0), 20 <= lobe("dipole", 0.5, mhz=7.0) <= 35), (90.0, True))
    check("a wire laid east-west favors north and south; laid north-south, east and west - and overhead it does not care",
          (A.field_toward("dipole", 10, 0, 90) > 0.9, A.field_toward("dipole", 10, 90, 90) < 0.2, A.field_toward("dipole", 85, 90, 90) > 0.9), (True, True, True))
    ew = P.reach_map(14.0, 46.6, -94.31, snap, when=noon_utc, antenna={"kind": "dipole", "height_wl": 0.5, "heading": 90})
    ns = P.reach_map(14.0, 46.6, -94.31, snap, when=noon_utc, antenna={"kind": "dipole", "height_wl": 0.5, "heading": 0})
    check("  so on the map Europe is better off the east-west wire's broadside and Miami off the north-south one's",
          (at(ns, 45, 5) > at(ew, 45, 5), at(ew, 25.5, -80.0) > at(ns, 25.5, -80.0)), (True, True))
    check("  and the map says which way it was laid", (ew["antenna"]["heading"], ew["antenna"]["ground"]), (90, "average"))
    night = datetime(2026, 9, 17, 8, 0, tzinfo=timezone.utc)                  # three in the morning in Minnesota
    low_snap = dict(snap, fof2=3.0, muf=9.4)
    v = P.reach_map(7.0, 46.6, -94.31, low_snap, when=night, antenna={"kind": "invertedv", "height_wl": 0.13})
    check("NVIS is decided by the critical frequency over the station, and the map says so: 40 m at 3 am under a 3 MHz foF2 is shut, the near zone a hole out to the skip",
          (v["nvis"]["open"], v["nvis"]["skip_km"] > 1000, "nothing comes back from overhead" in v["nvis"]["words"], v["nvis"]["band"]), (False, True, True, "160m"))
    v = P.reach_map(7.0, 46.6, -94.31, dict(snap, fof2=8.0, muf=24.8), when=night, antenna={"kind": "invertedv", "height_wl": 0.13})
    check("  and under an 8 MHz foF2 the same band comes back from overhead, no skip", (v["nvis"]["open"], v["nvis"]["skip_km"], "no skip" in v["nvis"]["words"]), (True, 0, True))
    import time as _t
    t = _t.perf_counter(); P.reach_map(7.0, 46.6, -94.31, snap, when=noon_utc); took = (_t.perf_counter() - t) * 1000
    check("and it is cheap enough for a Pi - well under a second even on a shared runner", took < 1000, True)

    print("\n" + ("ALL PASS" if not FAILS else f"FAILURES: {FAILS}"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
