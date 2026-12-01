"""Golf - a round on a real course, a question a stroke.

KC9SP's game, modelled on the real one. The course is a real one - Pebble
Beach, the Old Course, Augusta - from its card: each hole's par and yards,
the hazards along the line, the wind it usually has. A stroke is a
question. Answer it right and the ball flies; answer it wrong and it is a
foul ball - into the rough, the sand, the water, over the cliff for a
drop and a stroke.

**One at a time.** Golf is not a race. The player who is away - farthest
from the hole; on the tee, the honor, which is the best score on the
last hole - plays, and the rest of the group watches. Nothing in a round
of golf is timed: a golfer rushed at the tee is not playing golf, so the
clock has no say in the shot and no screen shows one. The room waits on
the player who is away for as long as they take.

**The shot.** With the question the player chooses a club from the bag -
driver, 3- and 5-wood, 4- to 9-iron, pitching and sand wedge; on the
green it is the putter and nothing else - and the club sets how far the
ball goes and how it behaves when it lands. A club that can reach the
mark is hit at it and lands within its spread, either side; one that
cannot is a full swing and goes its length. The mark reads the shot
before it is played - see read_mark. The wind adds or takes
yards, and the lie the ball was in takes some too: rough costs a fifth,
sand allows only a wedge and costs more. Where the ball lands is checked
against the course. A correct driver that carries into Rae's Creek is
golf, and the player chose the driver.

**Foul balls.** A wrong answer finds the nearest trouble the club could
have reached: water most often means a drop where you were and a penalty
stroke; sand means you are in it; rough means a short one that did go
forward. Trouble that was not in reach of the club is not in reach of the
foul ball either - a wedge from the fairway cannot find a bunker two
hundred yards on.

**The green.** On it, the game is putting, and putting is about being
right, not fast: a correct answer holes it, a wrong one is a missed putt
and another stroke. A player who has not holed after par plus three
picks up and takes that, the way casual golfers do, so a hole has a
bounded number of questions and the table moves on together.

**What is asked.** Golf is the slow game: the one for sitting and
reasoning an answer through, talking radio with friends between strokes,
nobody missing a shot to a clock. So the questions have a thread. Each
hole takes one test area - a section of the pool, drawn from those not
yet played this round - and stays on it until its questions run out,
then takes another. Once every question in the pool has been asked
once, the ones missed come round again first; after those, the order is
by how hard the questions have measured on this unit, matched to the
shot at hand: a ball on the tee or the fairway gets an easier one, a
ball in the rough or the sand a harder one. A bad lie has its say.

**Scoring** is real golf: strokes against the card - eagle, birdie, par,
bogey and the rest - lowest total over the round wins. A handicap, if the
table switched it on, is strokes given, taken off at the end: a poor
player and a fair one can play the same card. A tie for the lead at the
end is a playoff, hole by hole, sudden death.

**The wind is one wind over the course**, with a bearing: the forecast's
where the unit has one, else the course's prevailing wind drawn around, and
it backs and veers a little from hole to hole. Each shot feels it along the
line it is played on, from the hole's real line on the course map, so a
dogleg's second shot is not the drive's and holes that run different ways
play the same wind differently. The 12th at Augusta swirls, which means it
is drawn for every shot; a course with no map plays its card.

Nothing here has a clock or a question in it. The room says who is away,
which club they chose and whether they were right; this says where the
ball went, in yards and in words - the playback - and who is winning.
"""
import json
import logging
import functools
import math
import random
from pathlib import Path

# The one logger, as every module here takes it. Golf had none until the
# landing model arrived, having never had anything to say; now a surface
# nobody has heard of, a club that is not on the list, a run that works
# out absurd and a ball that skips off the water all have somewhere to be
# said, and the operator can read afterwards what the round actually did.
log = logging.getLogger("elmer")

COURSES_DIR = Path(__file__).resolve().parents[1] / "data" / "golf"

# The bag: eleven clubs and the putter, longest first, and everything each
# one does to a ball in the one row. It was four - driver, wood, iron,
# wedge - which could not say "the 7-iron", and a golfer picks a club by
# the yards in front of them. The four it was are kept, number for number,
# as the driver, the 5-wood, the 7-iron and the sand wedge: the landing
# model was solved against them, and a round hit with those four plays as
# it always did. The clubs between are laid in between, a club's loft
# being a steady walk from one to the next - about ten yards a club
# through the irons, which is what a bag is built to give.
#
#   carry    the most it carries, in yards, from a good lie
#   descent  the angle it comes down at, in degrees - see DESCENT below
#   v_land   landing speed, 0..1 against a flushed driver - see V_LAND
#   spin     the spin figure that checks it - see SPIN_RATE
#   spread   yards long or short of the mark a fair ball lands - CLUB_SPREAD
#   leak     the chance a plain shot drifts off the line - CLUB_LEAK
#   hang     seconds in the air on a full swing - FLIGHT_SECONDS
BAG = (
    # club              carry descent v_land  spin spread  leak  hang
    ("driver",           250,  38.0,  1.000,  0.05,  18,  0.18,  6.0),
    ("3-wood",           230,  40.5,  0.965,  0.09,  16,  0.15,  5.7),
    ("5-wood",           210,  43.0,  0.930,  0.12,  14,  0.12,  5.4),
    ("4-iron",           195,  44.5,  0.850,  0.22,  12,  0.10,  5.1),
    ("5-iron",           185,  45.5,  0.815,  0.26,  11,  0.09,  4.9),
    ("6-iron",           175,  46.5,  0.785,  0.30,  10,  0.07,  4.75),
    ("7-iron",           165,  48.0,  0.756,  0.34,   9,  0.06,  4.6),
    ("8-iron",           153,  49.5,  0.715,  0.41,   8,  0.05,  4.35),
    ("9-iron",           141,  51.0,  0.685,  0.48,   7,  0.04,  4.1),
    ("pitching-wedge",   126,  53.0,  0.650,  0.55,   6,  0.03,  3.85),
    ("sand-wedge",       105,  55.0,  0.620,  0.62,   5,  0.02,  3.6),
)
CLUBS = {row[0]: row[1] for row in BAG}
CLUB_ORDER = tuple(row[0] for row in BAG)
WEDGES = ("pitching-wedge", "sand-wedge")
# What a club is called in words, and on a button too small for that.
CLUB_NAMES = {c: c.replace("-wedge", " wedge") for c in CLUB_ORDER} | {"putter": "putter"}
CLUB_LABELS = {"driver": "Dr", "3-wood": "3W", "5-wood": "5W", "4-iron": "4i", "5-iron": "5i",
               "6-iron": "6i", "7-iron": "7i", "8-iron": "8i", "9-iron": "9i",
               "pitching-wedge": "PW", "sand-wedge": "SW", "putter": "P"}


def club_name(club):
    return CLUB_NAMES.get(club, club or "")


# What the lie costs: a factor on the carry, and the longest club allowed.
# Out of the rough nothing longer than the 5-wood will get the ball up;
# out of the sand, a wedge. The fringe is its own case - see clubs_for.
LIES = {
    "tee": (1.0, "driver"), "fairway": (1.0, "driver"),
    "rough": (0.8, "5-wood"), "sand": (0.6, "pitching-wedge"), "fringe": (1.0, "7-iron"),
}
# A shot the club can reach the pin with is aimed at it, and lands within
# this many yards of it, either side. Full swings are for when the club
# cannot reach, and go the club's length. Both within the club's spread.
AIM = 12
# The club's say in where a fair ball lands. A right answer flies the ball,
# but a driver is longer and wilder than an iron: the spread is how far
# long or short of the mark it can land, and the leak is the chance it
# drifts off the line into the first cut or whatever is out there - a
# bunker, the rough - never the water and never out of bounds, which are a
# wrong answer's to find. "Less bad luck." It is what puts variety in the
# lies after a good tee shot, and so in who is away next.
# Where within the spread, and whether it leaks, is the swing's timing: the
# milliseconds the answer took seed the draw for that stroke. Not a clock -
# a quick answer is no straighter than a slow one - but the same swing
# twice lands the same way, and every stroke lands a little differently,
# which is what a golfer means by luck.
CLUB_SPREAD = {row[0]: row[5] for row in BAG}
CLUB_LEAK = {row[0]: row[6] for row in BAG}
# The soft swing. A club that reaches the mark is swung at it, and hitting
# more club softer is one of the oldest shots there is: into the wind, to
# keep it low, to run it up onto a green. It is not "too much club" - it is
# a different shot, and the ball says so: it launches lower, comes down
# flatter with less spin, and runs on (see SOFT_* below). What golfers do
# not do is swing a long club at a fraction of itself: a driver dropped a
# hundred yards is a swing nobody practices, and it lands wherever it
# likes. So only the long clubs pay for it, and only below SOFT_FLOOR of
# their length: the spread widens by OVERCLUB_SPREAD for each tenth of the
# club left unused past that, to the cap. The irons from the 6 down and the
# wedges are scoring clubs, swung at any length. The aiming mark shows the
# same figure, so the price is seen before it is paid.
LONG_CLUBS = ("driver", "3-wood", "5-wood", "4-iron", "5-iron")
SOFT_FLOOR = 0.7
OVERCLUB_SPREAD = 0.4           # per tenth of the club below SOFT_FLOOR
OVERCLUB_MOST = 2.5
# Round the green nobody swings a club full, and the club is chosen for how
# the ball should behave, not how far it could go: a wedge to pitch it up
# and stop it, a 7-iron to bump it low and let it run. So inside this many
# yards the chipping clubs carry no cost for being "too much" - that is the
# shot - and only the woods and long irons, which nobody chips with, do.
CHIP_RANGE = 50
# And a chip lands closer to where it was meant than a full swing does: the
# spread shrinks with the yards inside CHIP_RANGE, to no less than this
# much of the club's own. A 7-iron bumped fifteen yards is not nine yards
# either way.
CHIP_TIGHTEST = 0.4
CHIPPERS = ("7-iron", "8-iron", "9-iron") + ("pitching-wedge", "sand-wedge")
# The hole has a width. A ball is so many yards along the line and so many
# off it - left negative, right positive. Inside FAIRWAY_HALF either side
# is the fairway (or whatever band crosses it); beyond it are the sides,
# where the card's left and right hazards live, and the first cut where
# nothing does. A green is GREEN_HALF wide either side of the pin. The
# mark a golfer aims at is a point in the same yards, and the leak is a
# push of LEAK_PUSH yards off to one side.
FAIRWAY_HALF = 18
GREEN_HALF = 14
OFF_MOST = 45
LEAK_PUSH = 10
# The fringe: the collar of longer grass round the green, FRINGE yards
# wide, and bordered by rough on every side but the front, where the
# fairway runs up to it. A green is clipped to nothing and does not absorb
# a landing the way a fairway's grass does - a ball that comes down on it
# releases, and can run to the far side and off; the fringe is the middle
# ground, which is why a golfer chips into it on purpose, to take the pace
# off a ball that would otherwise run across the green. A ball that stops
# on the collar can be putted - the putter through it - or chipped.
FRINGE = 2                      # six feet: a collar, not a second green - it was three yards, and drawn true it swamped the putting surface
FRINGE_DRAG = 0.12              # of a putt's roll, lost to the collar when the golfer did not allow for it
# A ball does not stick where it lands. Carry, then roll: the club sets
# how much life the ball has when it comes down - a driver's low, running
# ball has a lot, a wedge's high, spinning one almost none - the surface it
# lands on sets how much of that it keeps, and the wind pushes the roll
# along or holds it up. A crosswind drifts the ball in flight, from the
# side the course says it blows off. What is left after all of that is
# where the ball lies, and where the hazards are read. The mark is where
# the ball comes down; a golfer who wants it to stop short of the creek
# lands it shorter still, as on a course.
# The green. Everyone wants the cup, and the green decides: a putt is
# rolled the distance to the mark, give or take a pace that grows with the
# length, and the slope has its say - downhill runs long, uphill comes up
# short, and a cross-slope breaks the line toward the fall. A ball that
# passes over the cup with pace to spare drops; too much pace and it lips
# out and runs on. Inside TAP_IN feet of the cup is good - a stroke, no
# question. A wrong answer is a bad stroke: never up, or raced past.
CUP_CAPTURE = 0.7               # feet either side of the cup a putt with pace drops in
CUP_OVERRUN = 4.0               # feet past the cup a putt may still have and drop
TAP_IN = 2.0                    # feet: that's good
PUTT_PACE = (0.08, 300.0)       # the pace's spread: eight percent, plus a foot in three hundred
SLOPE_PACE = 0.06               # per percent of grade, on a putt straight up or down it
SLOPE_BREAK = 0.035             # feet of break per foot rolled, per percent of grade
PUTT_LINE = 4.0                 # degrees either side of the line a right answer's putt may start on
DEFAULT_SLOPE = {"falls": "front", "grade": 1.5}
FALLS = {"front": (-1.0, 0.0), "back": (1.0, 0.0), "left": (0.0, -1.0), "right": (0.0, 1.0)}

# --- the green's surface, and a putt rolled across it -----------------------
# A green is not one tilt. The card's fall is the green's general lie, and
# on most greens there is one thing more: a tier, a step between a lower
# green and an upper one, or a ridge running up the middle that sheds a
# ball off either side. Which, where and how steep is drawn from the hole's
# own number, so it is the same green every round - and a card can name its
# own under "slope": {"features": [...]}. green_fall() is the ground's say
# at a point, in percent of grade, pointing downhill; the drawing reads it
# as a field of small arrows, and a metered putt is rolled across it a step
# at a time, so what the golfer sees is what the ball does.
#
# In feet from the cup: x along the hole, past the cup positive; y across
# it, right positive.
TIER_GRADE = (2.0, 4.0)         # percent, at the face of a tier
TIER_WIDTH = (3.0, 6.0)         # feet, the face's half-width
RIDGE_GRADE = (1.5, 3.0)        # percent, on the flanks of a ridge
RIDGE_WIDTH = (6.0, 12.0)       # feet from its crown to its steepest
FEATURE_ODDS = (0.35, 0.35)     # a tier, a ridge; the rest are a plain tilt
# The roll. The ball slows at a constant rate on the flat and the slope
# pushes it downhill as it goes; ROLL_G is how hard, per percent of grade,
# against a flat green's slowing. It is set so a putt across a steady
# cross-slope breaks what SLOPE_BREAK always said it did - twice it, because
# the rolling ball's friction works against the sideways speed the slope
# gives it, which the one-line formula never had to - and straight up a
# slope it comes up short by what SLOPE_PACE said.
ROLL_G = 2 * SLOPE_BREAK
ROLL_STEPS = 400
# The putting meter. It is not the full swing's: its length is a range, the
# first of these that holds the putt with room to spare, and the notch is
# the pace that would stop the ball at the mark on a flat green. The slope
# is the golfer's to read - uphill, past the notch; downhill, short of it.
PUTT_RANGES = (10, 20, 40, 80)  # feet, a full stroke of the meter
PUTT_ROOM = 1.3                 # the range holds the putt this many times over
PUTT_MISREAD = ((0.5, 0.75), (1.3, 1.6))  # a wrong answer's pace: never up, or raced
PUTT_WOBBLE = 8.0               # degrees off line, a wrong answer's putt
PUTT_PREVIEW = 1 / 3            # of the roll the aiming preview shows


def green_features(h):
    """The tier or ridge on this green, if it has one - from the card, or
    drawn from the hole's own number."""
    s = h.get("slope") or {}
    if "features" in s:
        return list(s.get("features") or [])
    rng = random.Random(int(h.get("n") or 0) * 7919 + int(h.get("yards") or 0) * 31 + int(h.get("par") or 0))
    depth = float(h.get("green") or 28) * 3 / 2         # feet from the cup to the green's front and back
    roll = rng.random()
    if roll < FEATURE_ODDS[0]:
        return [{"kind": "tier", "at": round(rng.uniform(-0.6, 0.6) * depth, 1),
                 "grade": round(rng.uniform(*TIER_GRADE), 1), "width": round(rng.uniform(*TIER_WIDTH), 1),
                 # which way the step goes: up toward the back, or down
                 "up": "back" if rng.random() < 0.6 else "front"}]
    if roll < FEATURE_ODDS[0] + FEATURE_ODDS[1]:
        return [{"kind": "ridge", "across": round(rng.uniform(-0.5, 0.5) * GREEN_HALF * 3, 1),
                 "grade": round(rng.uniform(*RIDGE_GRADE), 1), "width": round(rng.uniform(*RIDGE_WIDTH), 1)}]
    return []


def green_fall(h, slope, features, x, y):
    """Downhill at this point of the green, as (along, across) in percent."""
    fx, fy = FALLS[slope["falls"]]
    gx, gy = fx * slope["grade"], fy * slope["grade"]
    for f in features:
        if f.get("kind") == "tier":
            # the face of a step: steepest at its line, gone a few feet off
            u = (x - float(f["at"])) / max(0.5, float(f["width"]))
            face = float(f["grade"]) / math.cosh(u) ** 2
            gx += -face if f.get("up", "back") == "back" else face
        elif f.get("kind") == "ridge":
            # a crown: a ball on either flank is shed away from it
            u = (y - float(f["across"])) / max(0.5, float(f["width"]))
            gy += float(f["grade"]) * u * math.exp(0.5 - u * u / 2)
    return gx, gy


def roll_putt(h, slope, features, bx, by, ux, uy, distance, capture=True):
    """Roll a putt across the green: from (bx, by), on the line (ux, uy),
    struck to stop `distance` feet on a flat green. Returns the path as
    points, whether it dropped, and where it came to rest.

    The ball slows at one unit a second on the flat, so a strike for d feet
    leaves at sqrt(2d); each step the slope pushes it downhill by ROLL_G per
    percent. It drops when it crosses the cup slowly enough to have run no
    more than CUP_OVERRUN past it - unless `capture` is off, for a putt
    that was never going to drop."""
    speed = math.sqrt(2.0 * max(0.05, distance))
    vx, vy = ux * speed, uy * speed
    x, y = bx, by
    dt = max(0.004, speed / ROLL_STEPS * 2)
    catch = math.sqrt(2.0 * CUP_OVERRUN)
    path = [(round(x, 2), round(y, 2))]
    for _ in range(ROLL_STEPS * 3):
        v = math.hypot(vx, vy)
        if v < 0.02:
            break
        gx, gy = green_fall(h, slope, features, x, y)
        ax = -vx / v + ROLL_G * gx
        ay = -vy / v + ROLL_G * gy
        nx, ny = x + vx * dt, y + vy * dt
        # over the cup: the nearest point of this step to it
        sx, sy = nx - x, ny - y
        seg = sx * sx + sy * sy
        t = max(0.0, min(1.0, (-x * sx - y * sy) / seg)) if seg else 0.0
        if capture and math.hypot(x + t * sx, y + t * sy) <= CUP_CAPTURE and v <= catch:
            path.append((0.0, 0.0))
            return {"path": path, "holed": True, "rest": (0.0, 0.0)}
        x, y = nx, ny
        nvx, nvy = vx + ax * dt, vy + ay * dt
        # friction stops a ball; it does not turn it round
        if nvx * vx + nvy * vy < 0 and math.hypot(nvx, nvy) < 1.0 * dt * 2:
            vx = vy = 0.0
        else:
            vx, vy = nvx, nvy
        if len(path) < 400 and (abs(x - path[-1][0]) + abs(y - path[-1][1])) > 0.4:
            path.append((round(x, 2), round(y, 2)))
    path.append((round(x, 2), round(y, 2)))
    return {"path": path, "holed": False, "rest": (x, y)}


def putt_range(feet):
    """The meter's length for a putt of this many feet."""
    for r in PUTT_RANGES:
        if r >= feet * PUTT_ROOM:
            return r
    return PUTT_RANGES[-1]
# The ground's say. A ball lands with the speed it was hit at, and the roll
# is that speed on that surface on that day: a full driver on a running
# fairway goes forty yards more; a three-quarter iron into a soft green
# releases a few and stops. ROLL is a full swing on a fairway of ordinary
# firmness; the speed of a lesser swing scales it, the surface it came down
# on scales it, the wind, and the day.
# How the ball arrives, and how the ground answers - which used to be one
# number each and could not be asked the interesting question.
#
# ROLL was a yard figure per club that quietly bundled three different
# things: how fast the ball was going when it landed, how steeply it came
# down, and how much it was spinning. SURFACE_ROLL was a multiplier rather
# than a friction. Between them there was no way to ask "what if it arrives
# shallow and fast" - so a thinned iron and a flushed one landed the same
# way, and a ball could not skip off water because nothing knew the angle
# it hit at.
#
# Now: the arrival is the club's (speed, descent, spin), the ground's answer
# is a friction, and the run falls out of the two.
#
#     run = BASE · v² · cos(descent) · spin_check / friction · firmness
#
# DESCENT and SPIN are the physical figures - a driver comes in shallow and
# barely turning, a wedge steep and spinning hard. V_LAND is then *solved*
# so that a full swing on a fairway reproduces the 24 / 19 / 11 / 6 this
# replaced, exactly: the same discipline as the wind becoming a bearing,
# where the four cardinal hours came out unchanged. The feel is kept and
# the knobs now mean something. tools/golf_roll.py prints the table these
# produce, which is how they get retuned from play rather than from memory.
DESCENT = {row[0]: row[2] for row in BAG}       # degrees
V_LAND = {row[0]: row[3] for row in BAG}
SPIN_RATE = {row[0]: row[4] for row in BAG}
SPIN_CHECK = 0.186              # how much of the spin figure actually checks it
ROLL_BASE = 9.838               # solved; see the derivation above
STINGER_DESCENT = 0.35          # a punched ball comes in this much flatter
# A part swing is a lower, softer ball, not a full one with less in it: the
# less of the club is used, the flatter it comes down and the less it spins,
# and it keeps more of its pace across the ground - which is why a 9-iron
# played at half of itself runs up onto a green where a full wedge would
# stop. At a full swing every one of these is 1, so nothing a full club does
# is changed. The wedges are the exception: a wedge's loft is what makes a
# part swing land soft, so a wedge chipped or pitched comes down as steep
# and spinning as ever and arrives slower - the old law - and checks.
SOFT_DESCENT = 0.45             # descent at no swing at all, of the club's own
SOFT_SPIN = 1.0                 # spin goes as the used fraction to this power
SOFT_SPEED = 0.1                # and landing pace as the used fraction to this
# So a 9-iron played at 65 yards comes down at about 36 degrees rather than
# 51, and runs ten yards or so - a bump that lands on the approach and
# rolls onto the green - where a full 9-iron runs five and a wedge checks.

# What the ground does about it. A friction, so a bigger number is a
# surface that stops the ball sooner, and the run goes as one over it.
# Every one of these is set to reproduce the multiplier it had, so this
# stage changes the *shape* of the model and none of its behavior:
# x1.33 on the green, x1.00 on the fairway, x0.70 on the fringe, x0.36 in
# the rough, and a ball landing in sand stopping where it pitched.
#
# The fringe is under argument and is deliberately NOT changed here.
# KC9SP reads a collar as intermediate between fairway and green; this
# table has it braking harder than the fairway, which is a deliberate and
# tested ordering (test_golf.py pins green > fairway > fringe > rough).
# Installing a contested number while re-shaping the model would mean two
# changes riding on one commit and no way to tell which moved the game.
# tools/golf_roll.py prints the table under either value; the argument is
# settled there. See docs/golf-plan.md.
FRICTION = {"green": 0.24, "fringe": 0.457, "fairway": 0.32, "tee": 0.32,
            "rough": 0.90, "sand": 40.0}
# What the fringe would be if a collar ran a touch faster than the fairway,
# which is the other reading. Not used; here so the tool can show both.
FRINGE_IF_FAST = 0.30
FRICTION_DEFAULT = "fairway"    # what an unknown surface is charged

# The skip. Not a special case and not a shot anybody is offered: once the
# descent angle is a real quantity, a ball that arrives at water shallow
# enough and fast enough skips off it, the way a flat stone does. Every
# ordinary shot comes down between 38 and 55 degrees and never qualifies. A
# stinger - which is an *earned* flair, punched under the wind - comes in
# at about a third of that, and can. So the trick shot is reachable only
# through a shot somebody earned, and is never promised.
SKIP_ANGLE = 20.0               # degrees; steeper than this and it goes in
SKIP_SPEED = 0.70               # and slower than this it has not the pace
SKIP_ODDS = 0.45                # at the flattest and fastest; less as it steepens
SKIP_RUN = (18, 34)             # yards it carries on across the water
# The wind, by the clock. A caddie says where it is out of the way a pilot
# does - "out of eight o'clock" - twelve being straight down the hole and
# three off the right, and that is one fact with a head component and a
# cross component in it rather than four categories that cannot be mixed.
# The card still says with, into or across; the hour is drawn inside that
# arc, seeded by the hole, so a hole plays the same way every round.
#
# theta is measured clockwise from twelve, so the tail component is
# -cos(theta) - full headwind out of twelve, full tail out of six - and the
# cross component is sin(theta), positive off the right. At the four
# cardinal hours these reproduce the old numbers exactly; in between they
# give what the hour actually implies, which is the point of saying it.
WIND_ARC = {"into": (11, 12, 1), "with": (5, 6, 7),
            "across-left": (8, 9, 10), "across-right": (2, 3, 4)}
WIND_ROLL_TAIL = 0.25           # roll multiplier added downwind, at full tail
WIND_ROLL_HEAD = 0.30           # and taken off into it, so 0.70 out of twelve
WIND_CARRY_TAIL = 0.6           # yards a mile an hour, running before it
WIND_CARRY_HEAD = 0.8           # and against it, which costs more than it gives
WIND_CARRY_CROSS = 0.2          # what a pure crosswind costs in carry anyway
# Sideways drift is a matter of how long the ball is up there. A crosswind
# does not push a ball a fixed distance - it accelerates it sideways for as
# long as the ball is in the air, so a driver that hangs six seconds is
# moved several yards and a pitching wedge laid up forty yards is barely
# touched. Drifting both the same, which is what a flat yards-per-mile-an-
# hour did, is the thing that surprises a golfer: they know the wedge holds
# its line and the game did not.
#
# Flight time is the club's full-swing hang, scaled by how much of its
# length this particular shot was - roughly the square root, a half-length
# iron being up about seven tenths as long, which is near enough for a game.
# The wind at which a day gusts its full spread. Ten, not twenty: eight
# miles an hour gusting to eleven is an ordinary afternoon, and damping
# that made a breeze sit far stiller than one does. What is being caught
# here is the light air below it - three or four miles an hour, which
# genuinely just sits there - not a moderate wind.
GUST_FULL = 10
WIND_DRIFT_PER_SECOND = 0.06    # yards a mile an hour, for each second aloft
FLIGHT_SECONDS = {row[0]: row[7] for row in BAG} | {"putter": 0.0}
STINGER_HANG = 0.4              # a punched ball is under it and down early
# A full driver in a fifteen mile an hour crosswind moves about five yards,
# which is what it does; the old flat figure was 0.35 a mile an hour for
# everything, and this reproduces it for a driver and nothing else.
ROLL_NOISE = (0.7, 1.3)         # the bounce: the roll, times somewhere in here
ROLL_SPEED = 1.2                # the roll goes as the landing speed to this power
RUN_MOST = 80                   # yards; past this the arithmetic has gone wrong, not the ball
# The day - see Day. The ground's firmness comes from how wet it is, and
# how wet it is comes from the sky, hole by hole.
GROUND_WORDS = ((0.25, "firm and running"), (0.55, ""), (0.8, "soft underfoot"), (1.01, "wet - nothing runs"))
SKY_WORDS = {"sun": "sun out", "cloud": "overcast", "shower": "a shower coming through"}
# A green that falls toward the player checks an approach; one that falls
# away releases it; one that falls across nudges the roll toward the fall.
SLOPE_RELEASE = 0.1             # per percent of grade, on the roll
SLOPE_DRIFT = 0.15              # of the roll, per percent of grade, across
# Spin. A wedge pitched onto a green checks: that is what the loft and the
# grooves are for, and a golfer who wants the ball to stop by the flag takes
# one. So a wedge's run on a green is cut to WEDGE_CHECK of what the speed
# alone would give - a yard or two - and half the time it bites and comes
# back. The irons are the other way to play it, landed short and let run;
# a short iron checks now and then, and a long one does not.
WEDGE_CHECK = 0.2
SPIN_ODDS = {"pitching-wedge": 0.5, "sand-wedge": 0.5, "9-iron": 0.3, "8-iron": 0.2, "7-iron": 0.15}
SPIN_BACK = {"pitching-wedge": (1, 4), "sand-wedge": (1, 4), "9-iron": (0, 2), "8-iron": (0, 2), "7-iron": (0, 2)}

# --- the golfer's own hand in the shot --------------------------------------
# Luck is what a golfer tries to take out of the game, not what the game is.
# So a person sets the shot up - its shape and its spin - before the
# question, and after choosing an answer swings at a meter: the strength of
# the swing is where they stop it. The answer still decides the shot. A
# right answer does what the golfer set up; a wrong one does it too much -
# the fade they asked for becomes a slice, the spin balloons it short - so
# the miss comes out of the shot they chose, and choosing is how a golfer
# picks their miss. The practice players send none of this and play the
# shot the way they always have.
#
# The meter. It bounces from nothing to a full swing and back; the golfer
# stops it. Where the mark wants it is shown as a notch - meter_need - and a
# stop inside the sweet zone either side of the notch is dead on. Outside
# it the ball goes that much further or shorter. The scatter a fair ball
# used to get from the club's spread is mostly the meter's now, and only
# METER_SCATTER of it is left to the ground.
METER_SWEET = 0.03             # of a full swing, either side of the notch
METER_SWEET_ADEPT = 0.08       # a hard question answered right is a wider window
# The strike is graded, not a window with a wall round it. A stop inside
# METER_PURE of the notch is dead on; out to the edge of the sweet zone a
# miss counts for half; past it, in full. So every thousandth of the meter
# is a distinction - the next decimal place, as KC9SP put it - and a stop
# two hundredths off is not the same strike as one a hair off.
METER_PURE = 0.008
METER_PURE_ADEPT = 0.02
METER_HALF = 0.5               # how much of a miss counts inside the sweet zone


def strike_error(meter, need, adept=False, lucky=False):
    """How far off the swing counts as, after the sweet zone's forgiveness.
    Positive is past the notch."""
    pure = (METER_PURE_ADEPT if adept else METER_PURE) * (1.5 if lucky else 1.0)
    sweet = (METER_SWEET_ADEPT if adept else METER_SWEET) * (1.5 if lucky else 1.0)
    e = meter - need
    a = abs(e)
    if a <= pure:
        return 0.0
    if a <= sweet:
        return math.copysign((a - pure) * METER_HALF, e)
    return math.copysign((sweet - pure) * METER_HALF + (a - sweet), e)


def strike_words(meter, need, adept=False):
    """The strike, said: pure, or how far off the notch and which way."""
    e = meter - need
    pure = METER_PURE_ADEPT if adept else METER_PURE
    if abs(e) <= pure:
        return "pure"
    how = "a hair" if abs(e) <= METER_SWEET else "well" if abs(e) > 0.1 else ""
    return (how + " " if how else "") + ("past the notch" if e > 0 else "short of the notch")
METER_SCATTER = 0.35           # of the club's spread, left in a metered shot
# Shape: -1 is all the draw a golfer can put on it, curving left; +1 all the
# fade, curving right (a right-hander's shapes). A shaped shot still lands at
# the mark - the curve is the path to it - but a draw comes in hot and runs,
# a fade lands soft and sits, and shaped against a crosswind it holds its
# line while shaped with one it rides it. A leak goes the way it was shaped.
SHAPE_ROLL = 0.25              # of the roll, more for a draw, less for a fade
SHAPE_WIND = 0.6               # of the drift, held or added
SHAPE_FOUL = 1.5               # how much likelier the trouble on the shaped side
SHAPE_WORDS = 0.3              # a shape this strong is said out loud
# Spin: 0 is none, 1 all the club has - and a club has as much as its loft
# gives it, the sand wedge all of it and the driver next to nothing. It checks
# the roll on any surface; past SPIN_BACK_FROM on a green it draws the ball
# back. Too much on a wrong answer and it balloons, and comes down short.
SPIN_CAP = {c: round(SPIN_RATE[c] / SPIN_RATE["sand-wedge"], 3) for c in SPIN_RATE}
SPIN_CHECK_MOST = 0.7          # of the roll, taken off by all the spin there is
SPIN_BACK_FROM = 0.6           # of the club's spin, before it comes back
SPIN_BACK_MOST = 4             # yards, the most a ball is drawn back
SPIN_BALLOON = 15              # yards short a wrong answer with all the spin aims
# The bounce that kicks: ground is not flat, and one landing in eight goes
# sideways a few yards off what it hit.
KICK_ODDS = 0.12
KICK_YARDS = (2, 6)
SIDE_BANDS = {"": ("across", "front", "center", "around", "beyond", ""),
              "left": ("left", "around"), "right": ("right", "around")}


def green_edge(h):
    """The green's half-depth in yards, either side of the pin."""
    return h["green"] / 2 + 5


def green_half(h):
    """The green's half-width in yards: the card's, where it was measured
    (the greenside sand says where the green stops), else GREEN_HALF."""
    try:
        return max(6.0, min(float(GREEN_HALF), float(h.get("green_half") or GREEN_HALF)))
    except (TypeError, ValueError):
        return float(GREEN_HALF)


def hazard_off(h, hz):
    """Where a hazard sits across the hole, in yards off the line, right
    positive: as measured where the card has it, else where its side
    puts it - beside the fairway for left and right, on the line for the
    rest. "around" is two: this returns the right one; the caller mirrors."""
    half = fairway_half(h)
    side = hz.get("side", "")
    if hz.get("off") is not None:
        off = float(hz["off"])
        if side in ("left", "right"):
            # A side hazard's stated offset is measured from the fairway's
            # edge, not from the line of play: nought is at the edge and the
            # rest is out into the rough. Read as center-line yards instead,
            # fifty-three of the ninety side hazards on the shipped courses
            # would sit *inside* their own fairway, which is not how a course
            # is built - and the card drew them there, which is what made a
            # drive down the middle come to rest in a bunker.
            return (-1 if off < 0 or side == "left" else 1) * (half + abs(off))
        return off
    # No stated offset: twelve yards into the rough, which is the same
    # reading the stated ones get and sits it where the ones beside it sit.
    if side == "left":
        return -(half + 12)
    if side == "right":
        return half + 12
    if side == "around":
        return green_half(h) + 8
    return 0.0


def hazard_spans(h, hz):
    """Where a hazard lies across the hole: a list of (center, half-width)
    in yards off the line, right positive. Usually one; "around" is two,
    one either side of the green.

    This is the whole of a hazard's shape across the line, and it is what
    the map draws and what a ball is tested against. It used to be drawn
    from these numbers and decided from the side label alone, so the two
    could disagree and did: a ball down the middle of the fairway was
    called into a bunker that is drawn beside it, and a ball forty yards
    right was called into a bunker drawn at thirty. What is drawn is what
    the ball obeys, and this is the one place that says so.
    """
    side = hz.get("side", "")
    half = fairway_half(h)
    if hz.get("off") is None:
        if side in ("across", "front", "center"):
            # Straight across the line of play: the fairway's width, and a
            # little narrower for one sitting in the middle of it.
            return [(0.0, half * (0.75 if side == "center" else 1.0))]
        if side == "beyond":
            return [(0.0, green_half(h) + 6)]
        if side == "around":
            return [(-(green_half(h) + 8), 7.0), (green_half(h) + 8, 7.0)]
    off = hazard_off(h, hz)
    if hz["kind"] == "water" and side in ("left", "right") and (hz["to"] - hz["from"]) > 80:
        # Water down the length of one side: a band running out to the edge.
        return [(off + (18 if off > 0 else -18), 24.0)]
    if hz["kind"] == "water" and side in ("across", "front"):
        return [(off, half)]
    return [(off, 8.0 if hz["kind"] == "bunker" else 12.0)]


def hazard_covers(h, hz, off):
    """Whether a ball this far off the line is across the hazard at all."""
    across = float(off or 0)
    return any(abs(across - center) <= width for center, width in hazard_spans(h, hz))


def on_the_green(h, at, off):
    """What a ball at these yards is on, of the green and its collar:
    "green", "fringe", or None for neither."""
    edge = green_edge(h)
    along, across = abs(h["yards"] - float(at)), abs(float(off or 0))
    half = green_half(h)
    if along <= edge and across <= half:
        return "green"
    if along <= edge + FRINGE and across <= half + FRINGE:
        return "fringe"
    return None


def fairway_half(h=None):
    """The fairway's half-width on this hole, yards: the card's, or the
    usual eighteen. Every hole its own - the 7th's a lane, the 2nd's a
    field."""
    try:
        return float((h or {}).get("width") or FAIRWAY_HALF)
    except (TypeError, ValueError):
        return float(FAIRWAY_HALF)


def side_of(off, half=None):
    """Which side of the hole a ball this far off the line is on: '' for
    the fairway's width, 'left' or 'right' beyond it."""
    half = FAIRWAY_HALF if half is None else half
    if off < -half:
        return "left"
    if off > half:
        return "right"
    return ""
LEAK_CALLS = ["Leaked it.", "Pushed it a touch.", "Pulled it a hair.", "That got away from him."]
COMPASS = {name: i * 22.5 for i, name in enumerate(
    "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split())}


def compass_deg(point):
    """A compass point as a bearing - "WNW" is 292.5 - or None."""
    return COMPASS.get(str(point or "").strip().upper())


def wind_parts(hour):
    """A clock hour as (tail, cross): how much of the wind is behind you,
    and how much is across you. ``None`` is no wind at all, which is what a
    stinger is played to earn.

    Twelve is dead ahead, so out of twelve is a full headwind and tail is
    -1; out of six it is +1. Cross is positive when the wind is off the
    right, which pushes the ball left. Both are cosine and sine of the same
    angle, which is why a quartering wind is most of a headwind and a bit
    of a crosswind rather than having to be called one or the other.
    """
    if hour is None:
        return 0.0, 0.0
    theta = math.radians((int(hour) % 12) * 30.0)
    return -math.cos(theta), math.sin(theta)


def wind_carry(hour):
    """Yards a mile an hour, by where the wind is out of.

    A headwind costs more than the same tailwind gives, which is the oldest
    complaint in the game, and a crosswind costs a little whatever else it
    is doing. At twelve, three, six and nine this is -0.8, -0.2, +0.6 and
    -0.2, the four numbers this replaced.
    """
    tail, cross = wind_parts(hour)
    gain = WIND_CARRY_TAIL if tail >= 0 else WIND_CARRY_HEAD
    return tail * gain - WIND_CARRY_CROSS * abs(cross)


def wind_roll(hour):
    """The roll multiplier: a ball run on downwind, held up into it."""
    tail, _ = wind_parts(hour)
    return 1.0 + tail * (WIND_ROLL_TAIL if tail >= 0 else WIND_ROLL_HEAD)


def used(carry=None, most=None, club=None):
    """How much of the club this shot uses, 0..1 - its carry over the most
    the club carries. None, or 1, is a full swing - and always 1 for a
    wedge, whose part swings are not soft ones (see SOFT_DESCENT)."""
    if not carry or not most or club in WEDGES:
        return 1.0
    return max(0.05, min(1.0, abs(carry) / float(most)))


def descent_angle(club, flair=None, carry=None, most=None):
    """The angle the ball comes down at, in degrees.

    The club's, flattened by a stinger, and by a soft swing - see
    SOFT_DESCENT. This is the quantity the skip turns on, and the reason
    the skip needs no special case of its own.
    """
    angle = DESCENT.get(club)
    if angle is None:
        if club:                            # a putter has no flight; anything else is a bug
            log.warning("golf: no descent angle for club %r - using the "
                        "7-iron's %.0f degrees", club, DESCENT["7-iron"])
        angle = DESCENT["7-iron"]
    soft = SOFT_DESCENT + (1.0 - SOFT_DESCENT) * used(carry, most, club)
    return angle * soft * (STINGER_DESCENT if flair == "stinger" else 1.0)


def landing_speed(club, carry=None, most=None):
    """How fast the ball is going when it lands, 0..1 against a flushed
    driver. A part swing arrives slower, which is most of why it runs less."""
    speed = V_LAND.get(club, V_LAND["7-iron"])
    if carry and most:
        frac = abs(carry) / float(most)
        # past a full swing (a launched one) the old law; short of it the
        # soft one, which keeps its pace - see SOFT_SPEED
        law = ROLL_SPEED / 2 if (frac > 1 or club in WEDGES) else SOFT_SPEED
        speed *= max(0.3, min(1.15, frac ** law))
    return speed


def friction_of(lie):
    """What the surface charges the ball. Bigger stops it sooner."""
    known = FRICTION.get(lie)
    if known is None:
        log.warning("golf: no friction for a ball on %r - charging it the "
                    "%s's %.2f", lie, FRICTION_DEFAULT, FRICTION[FRICTION_DEFAULT])
        return FRICTION[FRICTION_DEFAULT]
    return known


def run_yards(club, lie, hour=None, carry=None, most=None, flair=None, firmness=1.0):
    """How far the ball runs on after it pitches.

    The arrival against the ground: speed squared, flattened by how steeply
    it came in, checked by its spin, divided by what the surface charges,
    and scaled by how firm the day has left it.
    """
    speed = landing_speed(club, carry, most)
    angle = descent_angle(club, flair, carry, most)
    check = 1.0 - SPIN_CHECK * SPIN_RATE.get(club, SPIN_RATE["7-iron"]) * used(carry, most, club) ** SOFT_SPIN
    run = (ROLL_BASE * speed * speed * math.cos(math.radians(angle)) * check
           / friction_of(lie) * float(firmness) * wind_roll(hour))
    if lie == "green" and club in WEDGES:
        run *= WEDGE_CHECK                 # it bites - see WEDGE_CHECK
    if run < 0 or run > RUN_MOST:
        log.warning("golf: a %s on the %s worked out at %.1f yards of run "
                    "(speed %.2f, descent %.0f deg, firmness %.2f) - "
                    "holding it to %d", club, lie, run, speed, angle,
                    firmness, 0 if run < 0 else RUN_MOST)
        run = 0.0 if run < 0 else float(RUN_MOST)
    return run


def skips(angle, speed, rng):
    """Whether a ball arriving at water at this angle and pace skips off it.

    Flat and fast, or it goes in. The odds fall away as it steepens, so a
    ball just under the angle usually still gets wet.
    """
    if angle >= SKIP_ANGLE or speed < SKIP_SPEED:
        return False
    odds = SKIP_ODDS * (1.0 - angle / SKIP_ANGLE)
    return rng.random() < odds


def flight_seconds(club, carry=None, most=None, flair=None):
    """How long this shot is in the air, near enough for a game.

    The club's full-swing hang, scaled by the root of how much of its
    length the shot actually was - a wedge dropped forty yards is up about
    two seconds, a driver flushed is up six. A stinger is punched under the
    wind and is down early, which is the whole reason anybody hits one.
    """
    hang = FLIGHT_SECONDS.get(club, 4.6)
    if carry and most:
        hang *= max(0.25, min(1.15, (abs(carry) / float(most)) ** 0.5))
    if flair == "stinger":
        hang *= STINGER_HANG
    return hang


def wind_drift(hour, mph, club=None, carry=None, most=None, flair=None):
    """Yards the wind carries the ball sideways, off the side it blows from.

    Positive is to the right of the line. A wind out of nine o'clock - off
    the left - pushes the ball right, which is the sign the crosswind case
    has always used. How far depends on how long the ball is up: see
    :func:`flight_seconds` and the note on WIND_DRIFT_PER_SECOND.
    """
    _, cross = wind_parts(hour)
    if not cross:
        return 0.0
    seconds = flight_seconds(club, carry, most, flair) if club else FLIGHT_SECONDS["driver"]
    return -WIND_DRIFT_PER_SECOND * float(mph or 0) * cross * seconds
# --- the ball in the air ----------------------------------------------------
# The wind used to be a correction on a table: so many yards a mile an hour,
# a fixed sideways drift a second. It was about a third of what the wind
# does to a real ball - a caddie's rule is a percent of carry lost for each
# mile an hour in the face and half that gained with it behind - and it had
# nothing to say about spin, which is most of why a wedge balloons into a
# breeze and a stinger bores through it.
#
# So the ball is flown. A point mass with the drag a dimpled ball has and
# the lift its backspin gives it (the Magnus force), launched at each club's
# angle with each club's spin - tour averages, from launch-monitor data - and
# flown a step at a time through the air as it moves, wind and all. Drag
# goes with the square of the speed through the air, not over the ground,
# which is why a headwind costs more than a tailwind gives without anybody
# having to say so. Backspin holds the ball up, so a high-spinning shot hangs
# and the wind has longer with it; into a breeze it climbs and drops short.
# The shape tilts the spin axis and the ball curves in the air.
#
# The table is still the truth on a calm day. Each club's launch speed is
# solved so that its calm carry is the bag's carry, exactly, for whatever
# spin and shape the golfer set up; what the model adds is only what the
# air does differently from calm. It is flown in meters and handed back in
# yards.
AIR_DENSITY = 1.225             # kg per cubic meter, sea level
BALL_MASS = 0.04593             # kg
BALL_RADIUS = 0.021335          # m
BALL_DRAG = 0.21                # drag coefficient of a dimpled ball with no spin
SPIN_DRAG = 0.30                # and how much more per unit of spin ratio: spin costs speed
LIFT_MOST = 0.42                # the lift coefficient a ball approaches as its spin ratio grows
LIFT_RISE = 3.0                 # how quickly: 1 - exp(-rise * r.omega / v)
# The wind is measured near the ground and a ball peaks thirty meters up,
# where it blows harder. The usual power law, from the ten-meter wind the
# forecast gives, held to a sensible range near the ground and aloft.
WIND_SHEAR = 0.15
WIND_REF_M = 10.0
SPIN_DECAY_S = 22.0             # seconds for the spin to fall to a third or so
SHAPE_TILT = 16.0               # degrees the spin axis tilts at a full draw or fade
GRAVITY = 9.81
MPH = 0.44704                   # meters a second
YARD = 0.9144                   # meters
FLIGHT_DT = 0.02                # seconds a step
# Launch angle and backspin by club, from tour launch-monitor averages; the
# sand wedge, which those tables stop short of, extended the way they run.
LAUNCH = {"driver": (10.9, 2686), "3-wood": (9.2, 3655), "5-wood": (9.4, 4350),
          "4-iron": (11.0, 4836), "5-iron": (12.1, 5361), "6-iron": (14.1, 6231),
          "7-iron": (16.3, 7097), "8-iron": (18.1, 7998), "9-iron": (20.4, 8647),
          "pitching-wedge": (24.2, 9304), "sand-wedge": (28.0, 9800)}
# The golfer's spin, 0..1, as a multiple of the club's own: none at all
# still spins a ball; all of it is a quarter more than a stock swing.
SPIN_FLIGHT = (0.75, 1.25)


def _fly(v0, launch_deg, rpm, wind_x=0.0, wind_y=0.0, tilt_deg=0.0):
    """Fly one ball. x is down the line, y to the right, z up, in meters.
    Returns (carry_m, lateral_m, hang_s, descent_deg)."""
    k = 0.5 * AIR_DENSITY * math.pi * BALL_RADIUS ** 2 / BALL_MASS
    a = math.radians(launch_deg)
    vx, vy, vz = v0 * math.cos(a), 0.0, v0 * math.sin(a)
    x = y = z = t = 0.0
    omega = rpm * 2 * math.pi / 60.0
    # The spin axis: backspin with the top of the ball coming back at the
    # golfer, tilted about the line of flight for a draw (left) or fade.
    tilt = math.radians(tilt_deg)
    wx_, wy_, wz_ = 0.0, -math.cos(tilt), math.sin(tilt)
    decay = math.exp(-FLIGHT_DT / SPIN_DECAY_S)
    for _ in range(4000):
        aloft = max(0.55, min(1.35, (max(z, 1.0) / WIND_REF_M) ** WIND_SHEAR))
        rx, ry, rz = vx - wind_x * aloft, vy - wind_y * aloft, vz
        speed = math.sqrt(rx * rx + ry * ry + rz * rz) or 1e-6
        ratio = BALL_RADIUS * omega / speed
        lift = LIFT_MOST * (1 - math.exp(-LIFT_RISE * ratio))
        drag = BALL_DRAG + SPIN_DRAG * ratio
        # Magnus: along (axis x air velocity), as big as the lift coefficient says
        cx_, cy_, cz_ = wy_ * rz - wz_ * ry, wz_ * rx - wx_ * rz, wx_ * ry - wy_ * rx
        cn = math.sqrt(cx_ * cx_ + cy_ * cy_ + cz_ * cz_) or 1e-6
        f = k * speed * speed
        ax = -f * drag * rx / speed + f * lift * cx_ / cn
        ay = -f * drag * ry / speed + f * lift * cy_ / cn
        az = -f * drag * rz / speed + f * lift * cz_ / cn - GRAVITY
        vx, vy, vz = vx + ax * FLIGHT_DT, vy + ay * FLIGHT_DT, vz + az * FLIGHT_DT
        nx, ny, nz = x + vx * FLIGHT_DT, y + vy * FLIGHT_DT, z + vz * FLIGHT_DT
        t += FLIGHT_DT
        omega *= decay
        if nz < 0 and vz < 0:
            s = z / (z - nz) if z != nz else 1.0            # where between the steps it landed
            descent = math.degrees(math.atan2(-vz, math.hypot(vx, vy)))
            return x + (nx - x) * s, y + (ny - y) * s, t - FLIGHT_DT * (1 - s), descent
        x, y, z = nx, ny, nz
    return x, y, t, 45.0


def _spin_mult(spin):
    return 1.0 if spin is None else SPIN_FLIGHT[0] + (SPIN_FLIGHT[1] - SPIN_FLIGHT[0]) * spin


# How close a solved launch speed must carry to the bag's length: a
# millimeter, which no screen shows and which puts every carry where the
# forty halvings that used to find it put it.
LAUNCH_TOL_M = 0.001
LAUNCH_RANGE = (5.0, 120.0)         # meters a second, the bracket the halving used


@functools.lru_cache(maxsize=512)
def _launch_speed(club, spin_q, shape_q):
    """The launch speed that carries this club its table length on a calm
    day, with this spin and shape. Solved once and kept.

    By the secant method: carry is close to linear in launch speed, so a
    line through the last two tries lands in four or five flights where
    halving the bracket took forty - and a golfer who moves the spin slider
    pays for eleven of these. Halving is kept for a secant that leaves the
    bracket or stops closing, which a smooth carry never does but a
    changed model might."""
    angle, rpm = LAUNCH.get(club, LAUNCH["7-iron"])
    rpm *= _spin_mult(spin_q)
    tilt = SHAPE_TILT * shape_q
    want = CLUBS.get(club, 150) * YARD
    lo, hi = LAUNCH_RANGE

    def miss(v):
        return _fly(v, angle, rpm, tilt_deg=tilt)[0] - want

    v0, v1 = 40.0, 70.0
    m0, m1 = miss(v0), miss(v1)
    for _ in range(12):
        if abs(m1) < LAUNCH_TOL_M:
            return v1
        if m1 == m0:
            break
        v2 = v1 - m1 * (v1 - v0) / (m1 - m0)
        if not lo <= v2 <= hi:
            break
        v0, m0, v1, m1 = v1, m1, v2, miss(v2)
    for _ in range(40):
        mid = (lo + hi) / 2
        if miss(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


@functools.lru_cache(maxsize=8192)
def _flight(club, frac_q, hour, mph_q, spin_q, shape_q):
    angle, rpm = LAUNCH.get(club, LAUNCH["7-iron"])
    v0 = _launch_speed(club, spin_q, shape_q) * frac_q
    tail, cross = wind_parts(hour)
    # cross is positive with the wind off the right, which pushes the ball left
    wind_x, wind_y = tail * mph_q * MPH, -cross * mph_q * MPH
    carry, lateral, hang, descent = _fly(v0, angle, rpm * _spin_mult(spin_q) * frac_q,
                                         wind_x, wind_y, SHAPE_TILT * shape_q)
    return carry / YARD, lateral / YARD, hang, descent


def flight(club, frac=1.0, hour=None, mph=0.0, spin=None, shape=0.0):
    """How this club flies at this much of a full swing, in this wind, with
    this spin and shape: {"carry", "lateral", "hang", "descent"}, in yards,
    seconds and degrees. Rounded on the way in so the answers can be kept."""
    frac = max(0.05, min(1.2, float(frac)))
    c, l, t, d = _flight(club, round(frac, 3), hour, round(float(mph or 0), 1),
                         None if spin is None else round(float(spin), 2), round(float(shape or 0), 2))
    return {"carry": c, "lateral": l, "hang": t, "descent": d}


def wind_on_carry(club, frac, hour, mph, spin=None, shape=0.0):
    """Yards the wind adds to (or takes off) this shot's carry, against calm."""
    if hour is None or not mph:
        return 0.0
    return (flight(club, frac, hour, mph, spin, shape)["carry"]
            - flight(club, frac, None, 0.0, spin, shape)["carry"])


def wind_across(club, frac, hour, mph, spin=None, shape=0.0):
    """Yards the wind moves this shot sideways, against calm - where a
    shaped shot's own curve, which the golfer aims for, is not the wind's."""
    if hour is None or not mph:
        return 0.0
    return (flight(club, frac, hour, mph, spin, shape)["lateral"]
            - flight(club, frac, None, 0.0, spin, shape)["lateral"])


def swing_for(club, carry_yards, hour=None, mph=0.0, spin=None, shape=0.0):
    """How much of a full swing of this club carries this far in this wind:
    the meter's notch. More than 1.0 means it does not get there.

    `flight` flies the swing to the thousandth, so the notch is where the
    last thousandth that falls short meets the first that gets there. A
    secant from the full swing finds the neighborhood in two or three
    flights, and a step or two along the thousandths settles it - where
    eighteen halvings used to walk the whole way in."""
    if carry_yards <= 0:
        return 0.05
    full = flight(club, 1.0, hour, mph, spin, shape)["carry"]
    if full < carry_yards:
        return 1.0 + 1e-3

    def carry(f):
        return flight(club, f, hour, mph, spin, shape)["carry"]

    f0, c0 = 1.0, full
    f1 = max(0.05, min(1.0, carry_yards / full)) if full > 0 else 0.5
    c1 = carry(f1)
    for _ in range(6):
        if abs(c1 - carry_yards) < 0.05 or c1 == c0:
            break
        f2 = max(0.05, min(1.0, f1 - (c1 - carry_yards) * (f1 - f0) / (c1 - c0)))
        f0, c0, f1, c1 = f1, c1, f2, carry(f2)
    # Onto the thousandths: k is the first that carries it. The notch sits
    # a hair inside k's side of the line, so a swing stopped on it gets
    # there; exactly on the line, as the halving left it, about half the
    # notches carried a thousandth short.
    k = max(50, min(1000, int(round(f1 * 1000))))
    while k < 1000 and carry(k / 1000) < carry_yards:
        k += 1
    while k > 50 and carry((k - 1) / 1000) >= carry_yards:
        k -= 1
    return 0.05 if k == 50 else (k - 0.5) / 1000 + 1e-6


# Where a hole ends: picked up at par plus this many.
PICK_UP_OVER = 3
# A foul ball finds the trouble nearest where it was aimed, most of the
# time: a hazard this many yards from the target is half as likely as one
# at it, and one three times as far a tenth. See _foul.
FOUL_NEAR = 20
# The shots worth making. Golf is about the shots - good, bad and regular -
# and some are shaped on purpose: a hook worked around the trees, a stinger
# punched under the wind, a flop over the sand to a tap-in, the approach
# that goes in. Here they are earned by an adept answer: a right answer on
# a question this unit has measured as hard, or the third right answer in a
# row. Which shot depends on where the ball is; the ball still obeys the
# course, it just gets the shot a good golfer would have played from there.
# How far from the lie's wanted hardness a question may be and still be
# likely: the draw's bell, in the pool's 0..1 measure. A quarter means a
# question half a scale away is a fifth as likely as one dead on.
CHOOSE_WIDTH = 0.25
ADEPT_HARDNESS = 0.6            # of the unit's own 0..1 measure; see difficulty.py
ADEPT_STREAK = 3                # right answers in a row, when nothing is measured
HOLE_OUT_ODDS = 1 / 6           # an adept approach from inside HOLE_OUT_FROM yards
HOLE_OUT_FROM = 120
# From inside this the map is the green and its approaches, whatever the
# club - a wedge's length; see Golf.approaching and golfmap.approach_svg.
APPROACH_FROM = 105
FLAIR_CALLS = {
    "worked": ["Worked it around the trees.", "Shaped it out of there.", "Hooked it on purpose, and it came back."],
    "stinger": ["A stinger, under the wind.", "Punched it. The wind never saw it.", "Kept it low. That's the shot."],
    "flop": ["Flopped it to a tap-in.", "Straight up, straight down. Kick-in.", "That's a touch shot."],
    "holed-out": ["Holed it from the fairway!", "It's IN. From out there.", "Walked it in from the fairway."],
    "launched": ["Launched it.", "That one's still going.", "Nuked it."],
    "pure": ["Pured it. Stiff.", "All over the flag.", "Pin high, and close."],
    # The one nobody is offered. It is never chosen by the game the way the
    # others are - it falls out of arriving at water flat and fast - so it
    # is said loudly, or a ball coming out of the water reads as a fault.
    "skipped": ["Skipped it! That's still dry.", "It BOUNCED. Off the water, and out.",
                "Three skips and dry land. Nobody meant that."],
}

# A hole in one. Real on a par 3 - about one in twelve thousand for an
# amateur, which nobody would ever see here - so a right answer from the tee
# of a par 3 drops with these odds instead: rare, and possible, which is
# what an ace is. Never on a par 4 or 5, where the real world says almost
# never and the game says never.
ACE_ODDS = 0.02
# What a golfer says at the moment of contact, by what the ball did. The
# screens show it big, so somebody knows what they hit without reading the
# colored answer - and a clip of the swing can go with it later; the
# reveal looks for static/golf/clips/<kind>.gif and shows it if it is there.
CALLS = {
    "fairway": ["Pured it.", "Right down the middle.", "That'll play.", "Nice shot!", "On the fairway."],
    "green": ["On the dance floor.", "Stuck it.", "That's looking at it.", "Nice shot!"],
    "fringe": ["On the collar.", "Just on the fringe.", "The fringe took the pace off it.", "Putt it from there."],
    "long": ["Flew the green.", "Too much club.", "Airmailed it."],
    "holed": ["In the hole!", "Drained it.", "Bottom of the cup.", "It's in the cup!", "In the cup!",
              "THAT, ladies and gentlemen, is how it is done."],
    "rough": ["Topped it.", "Fat. Chunked it.", "Skied that one.", "In the rough.",
              "OOOPS! That's going to need patching.", "Are you new at this?"],
    "sand": ["Sliced it into the sand.", "Pulled it into the bunker.", "Beach.", "Found the bunker.", "That ball is on the beach."],
    "water": ["Hooked it into the water.", "Wet.", "That's a splash - what was the wind?",
              "That's swimming.", "Are you going after that?", "We all have bad days."],
    "missed": ["Lipped out.", "Left it short.", "Burned the edge."],
}
# How hard a question the lie asks for, as a place in the pool's measured
# hardness - nought the easiest, one the hardest. The tee is a fresh start;
# the sand is not.
LIE_HARDNESS = {"tee": 0.25, "fairway": 0.35, "green": 0.5, "fringe": 0.5, "rough": 0.7, "sand": 0.85}
NAMES = {-3: "albatross", -2: "eagle", -1: "birdie", 0: "par", 1: "bogey",
         2: "double bogey", 3: "triple bogey"}


def _unit(value, lo, hi):
    """A number from the page, held to its range; None when there is none."""
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:                       # NaN
        return None
    return max(lo, min(hi, v))


def courses():
    """Every course shipped, by id, friendliest first."""
    out = {}
    for path in sorted(COURSES_DIR.glob("*.json")):
        if path.name.endswith(".map.json"):
            continue                      # a course's routing (coursemap.py), not a card
        c = json.loads(path.read_text(encoding="utf-8"))
        out[c["id"]] = c
    order = {"technician": 0, "general": 1, "extra": 2}
    return dict(sorted(out.items(), key=lambda kv: order.get(kv[1].get("pool"), 9)))


def course(course_id):
    return courses()[course_id]


def course_for_pool(pool):
    """The course that goes with a pool - Pebble Beach for Technician, the
    Old Course for General, Augusta for Extra."""
    for c in courses().values():
        if c.get("pool") == pool:
            return c
    return None


def score_name(strokes, par):
    d = strokes - par
    if d in NAMES:
        return NAMES[d]
    return f"{d:+d}"


def handicap_from_accuracy(accuracy, holes=18):
    """Strokes given over `holes` holes, from a player's share of right
    answers. Nine in ten and better plays scratch; one in two gets a
    stroke a hole. A round of nine gets half."""
    if accuracy is None:
        return 0
    acc = max(0.0, min(1.0, float(accuracy)))
    full = 0 if acc >= 0.9 else round((0.9 - acc) / 0.4 * 18)
    return max(0, min(18, full)) * holes // 18


class Day:
    """The weather a round is played in, and how it moves.

    A round is four hours, and in four hours the wind gets up and backs
    round, a shower comes through and the sun follows it, and the ground
    that was running at the first is holding at the ninth. So the day is
    a small model rather than a number: the wind walks around the day's
    mean from hole to hole and gusts from shot to shot; the sky steps
    between sun, cloud and shower; the ground's moisture rises under a
    shower and dries in sun and wind, and its firmness - what the roll
    is multiplied by - follows the moisture. It starts from the real
    forecast at the course when the unit had a network (weather.py), and
    from the card's typical wind when it did not.
    """
    WALK = 3.0                  # mph the wind may drift between holes
    PULL = 0.3                  # of the way back to the day's mean, each hole
    GUST = (0.7, 1.4)           # a shot's wind, as a factor on the hole's
    DRY = {"sun": 0.02, "cloud": 0.01, "shower": -0.15}     # moisture per hole
    WIND_DRY = 0.001            # more, per mile an hour
    STEP = {"sun": (("cloud", 0.15),), "cloud": (("sun", 0.25), ("shower", 0.2)), "shower": (("cloud", 0.5),)}

    DIR_SPREAD = 20.0           # degrees a round's wind lies off the course's prevailing
    DIR_MOST = 50.0             # and never more than this
    DIR_WALK = 8.0              # degrees it may back or veer between holes

    def __init__(self, rng, typical_mph=10, forecast=None, from_deg=None):
        self.rng = rng
        self.forecast = forecast or None
        # Which way the wind blows from, a real bearing, so each hole and each
        # shot feels it along its own line - see Golf.wind_clock. Drawn from a
        # generator of its own, seeded from the round's without advancing it,
        # so every other draw in a round is what it always was. Seeded from
        # the state's own numbers, not hash() of it: the state ends in None,
        # and up to Python 3.11 - Raspberry Pi OS bookworm's - hash(None) is
        # where None sits in memory, different every run, so a seeded round
        # (the tests', a replay) drew a new wind each time it was run there.
        words = rng.getstate()[1]
        self.dir_rng = random.Random(sum(int(x) * (i + 1) for i, x in enumerate(words[:32])) + int(words[-1]))
        said = compass_deg((forecast or {}).get("wind_from"))
        if said is not None:
            self.base_deg = said                         # the forecast's own
            self.wind_deg = said
        elif from_deg is not None:
            self.base_deg = float(from_deg)
            # around the prevailing, and never so far from it that the course
            # stops being itself: a tail of the bell curve is cut at DIR_MOST
            off = max(-self.DIR_MOST, min(self.DIR_MOST, self.dir_rng.gauss(0.0, self.DIR_SPREAD)))
            self.wind_deg = (self.base_deg + off) % 360.0
        else:
            self.base_deg = self.dir_rng.uniform(0.0, 360.0)     # a course with no prevailing wind
            self.wind_deg = self.base_deg
        if forecast:
            # The day's wind, not the minute's. The forecast's current hour
            # is a single sample, and somebody teeing off in a lull on a
            # blowy day was handed a dead round - the course's whole
            # character gone because of when they happened to sit down. The
            # round starts from the highest wind of the day instead, which
            # is what "playing Pebble Beach in the afternoon" means. See
            # weather.PEAK_HOURS. A forecast from an older build has no
            # peak in it and falls back to the hour, as it always did.
            self.mean = float(forecast.get("peak_mph")
                              or forecast.get("wind_mph") or typical_mph)
            self.sky = forecast.get("sky") or "sun"
            self.rain_chance = float(forecast.get("rain_chance") or 0.0)
            self.moisture = 0.7 if forecast.get("raining") else 0.3 + 0.3 * self.rain_chance
        else:
            self.mean = float(typical_mph)
            self.sky = rng.choices(("sun", "cloud", "shower"), weights=(5, 3, 1))[0]
            self.rain_chance = {"sun": 0.05, "cloud": 0.25, "shower": 0.6}[self.sky]
            self.moisture = rng.uniform(0.15, 0.6) + (0.3 if self.sky == "shower" else 0.0)
        self.moisture = max(0.0, min(1.0, self.moisture))
        self.wind_mph = max(0, round(self.mean * rng.uniform(0.7, 1.3)))
        self.holes = 0

    def next_hole(self):
        """The day moves on: the wind walks, the sky steps, the ground
        dries or soaks."""
        self.holes += 1
        drift = self.rng.uniform(-self.WALK, self.WALK) + self.PULL * (self.mean - self.wind_mph)
        self.wind_mph = max(0, min(40, round(self.wind_mph + drift)))
        # and backs or veers a little, pulled toward where it came from
        off = ((self.wind_deg - self.base_deg + 180.0) % 360.0) - 180.0
        self.wind_deg = (self.wind_deg + self.dir_rng.uniform(-self.DIR_WALK, self.DIR_WALK)
                         - self.PULL * off) % 360.0
        r = self.rng.random()
        for to, odds in self.STEP[self.sky]:
            # the forecast's rain chance leans the step toward a shower
            if to == "shower":
                odds *= 0.5 + 2.0 * self.rain_chance
            if r < odds:
                self.sky = to
                break
            r -= odds
        self.moisture -= self.DRY[self.sky] + (self.WIND_DRY * self.wind_mph if self.sky != "shower" else 0.0)
        self.moisture = max(0.0, min(1.0, self.moisture))

    def gust(self):
        """This shot's wind: the hole's, gusting or lulling.

        Two things a flat draw between the bounds got wrong. Light air is
        steady - four miles an hour does not gust to six and drop to three,
        it just sits there - so the spread opens as the wind gets up and is
        nearly nothing below a breeze. And a gust is not as likely as the
        lull between gusts: most shots are played in about the wind that is
        blowing, and now and then one is caught. So the draw is triangular
        with its mode at the hole's own wind rather than uniform across the
        range, which is the shape of the thing rather than a box.

        Bounds equal - GUST set to (1.0, 1.0) - is the wind held still, and
        is how the shot tests take the day's life out of a swing.
        """
        low, high = self.GUST
        if low == high:
            return self.wind_mph * low
        share = min(1.0, self.wind_mph / GUST_FULL)
        low = 1.0 - (1.0 - low) * share
        high = 1.0 + (high - 1.0) * share
        return self.wind_mph * self.rng.triangular(low, high, 1.0)

    @property
    def firmness(self):
        """What the roll is multiplied by: bone dry runs a third more,
        soaked runs a third less."""
        return round(1.35 - 0.7 * self.moisture, 3)

    @property
    def ground_words(self):
        return next(w for edge, w in GROUND_WORDS if self.moisture < edge)

    def state(self):
        return {"wind_mph": self.wind_mph, "sky": self.sky, "sky_words": SKY_WORDS.get(self.sky, ""),
                "moisture": round(self.moisture, 2), "firmness": self.firmness,
                "ground_words": self.ground_words,
                "forecast": bool(self.forecast), "where": (self.forecast or {}).get("where", "")}


class Ball:
    """One player's ball on one hole."""

    def __init__(self):
        self.at = 0            # yards from the tee, along the line
        self.off = 0           # yards off the line: left negative, right positive
        self.last_aim = None   # where the last stroke was aimed, for the strip to show beside where it went
        self.lie = "tee"
        self.strokes = 0
        self.holed = False
        self.picked_up = False
        self.log = []          # the playback, a line per stroke

    def done(self):
        return self.holed or self.picked_up


class Golf:

    # The golfer's hand in the stroke being played - see "the golfer's own
    # hand in the shot". Set by _stroke from the answer; these are what a
    # stroke with none of it plays with, which is the shot as it always was.
    _meter = None          # where the meter was stopped, 0..1 of a full swing
    _shape = 0.0           # -1 all draw .. +1 all fade
    _spin = None           # 0..1 of the club's spin; None leaves it to the dice
    _meter_off = None      # how far outside the sweet zone the stop was
    _frac = None           # how much of a full swing the stroke's carry was flown at
    _meter_need = None     # where the notch was, for the stroke being played
    _strike = None         # the strike in words: pure, or how far off and which way

    def __init__(self, players, course, holes=None, handicaps=None, seed=None, seconds=30.0, forecast=None):
        """`players` in seating order; `course` a course dict; `holes` the
        hole numbers to play (default the front nine); `handicaps` strokes
        given per player over the round, or None for none."""
        self.players = list(players)
        self.course = course
        # The front nine unless told otherwise - the course's first nine,
        # which on a course with fewer holes is what it has.
        self.holes = list(holes) if holes else [h["n"] for h in course["holes"]][:9]
        self.round_holes = list(self.holes)      # the card; a playoff adds holes but not to it
        self.handicaps = dict(handicaps or {})
        self.seconds = float(seconds)
        self.rng = random.Random(seed)
        self.cards = {p: {} for p in self.players}      # player -> hole n -> strokes
        self.hole_index = 0
        self.swing = self.rng          # this stroke's draw; seeded by its timing when known
        self.aims = {}                 # player -> {"at", "off"}: the mark they set, for one stroke
        # player -> (view, strokes): "green" or "hole", chosen on the phone for
        # this stroke; gone once the ball has been hit (see zoomed).
        self.views = {}
        self.setup = {}                # player -> {"shape", "spin"}: the shot they set up - see set_setup
        self.before = {}                 # player -> the ball before their last stroke, for a mulligan
        # Luck, earned: a player who answered along with somebody else's
        # stroke and got it right has a little on their side for their next
        # one - the near half of the club's spread, no leak, no bad kick,
        # a kind bounce; on a foul ball, out of the water. One stroke, then
        # it is spent. Ignoring the question or missing it costs nothing.
        self.luck = set()
        self.mulligans = {}              # player -> the hole they took one on
        self._who = None               # whose stroke is being played
        # Not every golfer hits it the same. Power is a factor on every
        # club's length; wildness a factor on the leak. People are 1.0 and
        # 1.0 - the question is their swing. Practice players are given a
        # spread by the room, so a foursome is four different golfers.
        self.power = {p: 1.0 for p in self.players}
        self.wild = {p: 1.0 for p in self.players}
        self.balls = {}
        self.day = Day(self.rng, (course.get("wind") or {}).get("typical_mph", 10), forecast,
                       (course.get("wind") or {}).get("from_deg"))
        # Each hole's real line of play, from the course map, for the wind.
        from . import coursemap
        self._lines = (coursemap.load(course.get("id")) or {}).get("holes") or {}
        self.playoff = []          # players still in a playoff, if one
        self.playoff_holes = 0
        self._winner = None
        self.history = []
        self.logs = {p: {} for p in self.players}       # player -> hole n -> every stroke's words
        # The thread of questions: how often each has been asked this
        # round, which were missed, the section each hole took, and how
        # hard the pool's questions have measured (set by the room).
        self.asked = {}
        self.missed = []
        self.sections_used = []
        self.hole_section = None
        self.hardness = {}
        self.tee_times = []             # who joins at the next tee, in order
        self.streak = {}                # right answers in a row, per player
        self._yards = {}                # player -> (what it rests on, club_yards) - see club_yards
        self._tee_off()

    # The day's wind, as the round has always been asked for it - and set,
    # which the tests do to read the wind's yards exactly.
    @property
    def wind_mph(self):
        return self.day.wind_mph

    @wind_mph.setter
    def wind_mph(self, mph):
        self.day.wind_mph = mph
        self.day.mean = mph

    # ---------------------------------------------------------------- holes

    def hole(self):
        n = self.holes[self.hole_index] if self.hole_index < len(self.holes) else None
        if n is None:
            return None
        return next(h for h in self.course["holes"] if h["n"] == n)

    def _tee_off(self):
        h = self.hole()
        if h is None:
            return
        if self.hole_index > 0:
            self.day.next_hole()
        # The tee is where a group is joined: whoever booked a tee time
        # during the last hole is in the group from this one.
        if not self.playoff:
            for p in self.tee_times:
                if p not in self.players:
                    self.players.append(p)
                    self.cards.setdefault(p, {})
            self.tee_times = []
        playing = self.playoff or self.players
        self.balls = {p: Ball() for p in playing}
        self.hole_section = None            # a new hole takes a new area

    def wind_from(self, h):
        """Which side a crosswind blows off on this course - the card says
        ("off the left"); left unless it says right."""
        said = str((self.course.get("wind") or {}).get("from") or "").lower()
        return "right" if "right" in said and "left" not in said else "left"

    def wind_on(self, h):
        """How the wind sits on this hole for this shot: swirling is drawn
        every time, which is what swirling means."""
        w = h.get("wind", "across")
        if w == "swirling":
            w = self.rng.choice(("with", "into", "across"))
        return w

    def shot_bearing(self, h, player=None):
        """The bearing this shot is played along, from the hole's own line on
        the course map: from the ball toward where it is aimed - so the second
        shot on a dogleg is played along the second leg, not the drive's. The
        tee's line when no player is asked about. None with no map."""
        line = self._lines.get(str(h.get("n")))
        if not line or len(line) < 2:
            return None
        legs, total = [], 0.0
        for (x1, y1), (x2, y2) in zip(line, line[1:]):
            d = math.hypot(x2 - x1, y2 - y1)
            legs.append((total, d, x1, y1, x2, y2))
            total += d
        if total <= 0:
            return None
        per_yard = total / float(h.get("yards") or total / 0.9144)     # map metres per card yard

        def point(yards):
            m = max(0.0, min(total, yards * per_yard))
            for start, d, x1, y1, x2, y2 in legs:
                if m <= start + d or (start, d) == legs[-1][:2]:
                    t = 0.0 if d == 0 else (m - start) / d
                    return x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
            return line[-1]
        ball = self.balls.get(player) if player is not None else None
        at = float(ball.at) if ball is not None else 0.0
        # Toward the golfer's own mark, else this hole's pin - read from `h`,
        # not from whichever hole the round is on.
        mark = self.aims.get(player) if ball is not None else None
        to = float(mark["at"]) if mark else float(h["yards"])
        if abs(to - at) < 5:
            to = at + (5 if to >= at else -5)
        (x1, y1), (x2, y2) = point(at), point(to)
        if math.hypot(x2 - x1, y2 - y1) < 1e-6:
            return None
        return math.degrees(math.atan2(x2 - x1, y2 - y1)) % 360.0

    def wind_words(self, h, player=None):
        """The wind on this shot in the card's words - with, into, across
        off the left or right - from its hour."""
        hour = self.wind_clock(h, player=player)
        if hour is None:
            return h.get("wind")
        if hour in (5, 6, 7):
            return "with"
        if hour in (11, 12, 1):
            return "into"
        return "across off the right" if hour in (2, 3, 4) else "across off the left"

    def wind_clock(self, h, kind=None, player=None):
        """Which hour of the clock this hole's wind is out of.

        The card gives the arc - with, into or across, and across off the
        side the course plays it - and the hour is drawn inside that arc
        from the hole's own number rather than from the round's generator,
        so the same hole is the same wind every round while the eighteen
        are not all quartering the same way. `kind` is the wind as it was
        resolved for this shot, which matters on a swirling hole where it
        is drawn afresh each time.
        """
        # One real wind over the course, felt along this shot's own line:
        # the day's bearing against the bearing the shot is played on, as a
        # clock - twelve dead ahead, six behind, three off the right. The
        # card's with/into/across used to be the wind, fixed to each hole,
        # so a dogleg's second shot felt the drive's wind and the front nine
        # at the Old Course was downwind every round. A swirling hole keeps
        # its swirl, drawn each shot, and a course with no map keeps its card.
        if h.get("wind") != "swirling":
            line = self.shot_bearing(h, player)
            if line is not None:
                rel = (self.day.wind_deg - line) % 360.0
                return int(round(rel / 30.0)) % 12 or 12
        kind = kind or h.get("wind", "across")
        if kind == "across":
            kind = f"across-{self.wind_from(h)}"
        arc = WIND_ARC.get(kind)
        if not arc:
            return None
        # Seeded by the hole's own number - "n" on the card - and the arc,
        # not by self.rng: the generator is the round's, and advancing it
        # here would move every later draw in the round.
        seed = (int(h.get("n") or 0) * 31 + sum(ord(c) for c in kind)) % len(arc)
        return arc[seed]

    def over(self):
        return self._winner is not None or (self.hole() is None and not self.playoff)

    def winner(self):
        return self._winner

    # ---------------------------------------------------------------- clubs

    def clubs_for(self, player):
        """What this player may choose now, longest first; the putter alone
        on the green."""
        ball = self.balls.get(player)
        if ball is None or ball.done():
            return []
        if ball.lie == "green":
            return ["putter"]
        longest = LIES[ball.lie][1]
        clubs = list(CLUB_ORDER[CLUB_ORDER.index(longest):])
        if ball.lie == "fringe":
            # Off the collar: putt it, chip it with a wedge to stop, or
            # bump a 7-iron and let it run - the three shots there are.
            return clubs + ["putter"]
        return clubs

    def ahead(self, player, club=None):
        """What lies in the line of this player's next shot, as a caddie
        would say it at address: the hazards down the line from the ball
        toward the mark, each with its yards from the ball, its side, and
        whether it is in play with the club in hand - within the club's
        reach and run, foreground - or beyond, where a shot at the mark
        that gets away goes, background. A hazard off to the other side
        of the line from the ball and the mark is not in the line."""
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done() or ball.lie in ("green", "fringe"):
            return []
        club = club or self.default_club(player)
        if not club or club == "putter":
            return []
        mark = self.aim(player) or {"at": h["yards"], "off": 0}
        reach = self.reach(player, club) + self.expected_roll(club, "fairway", self.wind_clock(h, player=player)) * ROLL_NOISE[1]
        half = fairway_half(h)
        # the sides the line runs through: the ball's, the mark's, and the
        # middle when either is near it
        mark_off = int(mark.get("off") or 0)
        sides = {side_of(ball.off, half), side_of(mark_off, half)}
        if any(abs(o) <= half for o in (ball.off, mark_off)):
            sides |= {"", "across", "front", "center", "around", "beyond"}
        # a bunker to one side is in the line of a club that can spray that
        # far: the driver's, on most holes; not the wedge's
        if CLUB_SPREAD.get(club, AIM) >= half - abs(mark_off) - 2:
            sides |= {"left", "right"}
        out = []
        for hz in h.get("hazards", []):
            if hz["to"] <= ball.at or hz.get("side", "") not in sides:
                continue
            at = int(hz["from"] - ball.at)
            if hz.get("side") == "beyond" and at < 0:
                at = 0
            out.append({"kind": hz["kind"], "name": hz.get("name") or hz["kind"], "at": max(0, at),
                        "to": int(hz["to"] - ball.at), "side": hz.get("side", ""),
                        "where": "in-play" if hz["from"] <= ball.at + reach else "beyond"})
        out.sort(key=lambda z: z["at"])
        return out[:2]

    def default_club(self, player):
        """The sensible club: the shortest allowed that can reach the pin,
        since a club that reaches is aimed; the longest if none can."""
        allowed = self.clubs_for(player)
        if not allowed:
            return None
        if allowed == ["putter"]:
            return "putter"
        h = self.hole()
        ball = self.balls[player]
        if ball.lie == "fringe":
            return "putter"                 # through the collar: the Texas wedge; the wedge is there to choose
        mark = self.aims.get(player)
        if mark:
            # The golfer said where: the club for those yards, which is what
            # the mark reads and what an unchosen club is swung with.
            return self.club_for(player, abs(float(mark["at"]) - ball.at))
        left = abs(h["yards"] - ball.at)
        for club in reversed(allowed):
            if self.reach(player, club) >= left:
                return club
        # None reaches: the longest - unless a full swing with it, and the
        # run after, would find water lying across the fairway. Then the
        # longest that stops short of it: the lay-up every golfer knows.
        for club in allowed:
            # with room for the club's spread and a lively bounce
            far = (ball.at + self.reach(player, club) + CLUB_SPREAD.get(club, AIM)
                   + self.expected_roll(club, "fairway", self.wind_clock(h, player=player)) * ROLL_NOISE[1])
            water = self._in_band(h, int(far), kinds=("water",))
            crossing = [hz for hz in h.get("hazards", []) if hz["kind"] == "water"
                        and hz.get("side", "") in SIDE_BANDS[""] and ball.at < hz["from"] <= far]
            if not water and not crossing:
                return club
        return allowed[-1]

    # ---------------------------------------------------------------- shots

    def set_swing(self, player, power=1.0, wild=1.0):
        """How this golfer hits it: a factor on the clubs' length and one
        on the leak. For the practice players; a person is 1.0 and 1.0."""
        self.power[player] = max(0.6, min(1.2, float(power)))
        self.wild[player] = max(0.3, min(3.0, float(wild)))

    def reach(self, player, club, lie=None):
        """How far this golfer's club goes from this lie."""
        lie = lie or self.balls[player].lie
        return CLUBS[club] * LIES[lie][0] * self.power.get(player, 1.0)

    def club_yards(self, player):
        """What each club gets from here today, for the picker.

        Held until something it rests on moves - the lie, the golfer's
        power, the shot set up, the hole's wind - rather than worked out
        afresh on every read of the table's state, which a table with four
        players does several times a second."""
        h = self.hole()
        hour = self.wind_clock(h, player=player) if h else None
        ball = self.balls.get(player)
        clubs = tuple(c for c in self.clubs_for(player) if c != "putter")
        key = (ball.lie if ball else None, self.power.get(player, 1.0), self._hand(player),
               hour, float(self.wind_mph or 0), clubs)
        memo = self.__dict__.setdefault("_yards", {})
        held = memo.get(player)
        if held and held[0] == key:
            return dict(held[1])
        yards = {c: int(round(self.plays(player, c))) for c in clubs}
        memo[player] = (key, yards)
        return dict(yards)

    def plays(self, player, club, lie=None):
        """How far this club gets from here in today's wind - the steady
        wind, not a gust, since this is what a golfer reckons at address."""
        h = self.hole()
        hour = self.wind_clock(h, player=player) if h else None
        most = self.reach(player, club, lie)
        spin, shape = self._hand(player)
        return most + wind_on_carry(club, 1.0, hour, float(self.wind_mph or 0), spin, shape) * most / CLUBS[club]

    def set_setup(self, player, shape=0.0, spin=None):
        """The shot this golfer has set up, as the room holds it: the notch
        and the reading are worked out with it, before the stroke."""
        self.setup[player] = {"shape": float(shape or 0.0), "spin": None if spin is None else float(spin)}

    def _hand(self, player):
        """(spin, shape) for this golfer's shot: the stroke's own while it is
        being played, otherwise what they have set up. Nothing set up is a
        stock shot."""
        if player == self._who and self._meter is not None:
            return self._spin, self._shape
        s = self.setup.get(player) or {}
        return s.get("spin"), s.get("shape") or 0.0

    def club_for(self, player, yards):
        """The club for these yards: the shortest this lie allows that gets
        there, or the longest when none does."""
        allowed = [c for c in self.clubs_for(player) if c != "putter"]
        for club in reversed(allowed):
            if self.plays(player, club) >= yards:
                return club
        return allowed[0] if allowed else None

    def overclub(self, player, club, yards):
        """The spread's multiplier for swinging this club at these yards:
        1 for any soft swing a golfer actually plays, wider for a long club
        swung at a fraction of itself - see SOFT_FLOOR."""
        if club not in LONG_CLUBS:
            return 1.0
        plays = self.plays(player, club)
        if plays <= 0 or yards >= plays:
            return 1.0
        frac = yards / plays
        if frac >= SOFT_FLOOR:
            return 1.0
        return min(OVERCLUB_MOST, 1.0 + OVERCLUB_SPREAD * (SOFT_FLOOR - frac) * 10)

    def spread_for(self, player, club, yards):
        """Yards long or short of the mark a fair ball with this club lands,
        aimed at these yards: the club's spread, wider for too much club,
        tighter for a chip. The one figure the carry, the drift across the
        line and the mark's drawn patch are all given."""
        base = CLUB_SPREAD.get(club, AIM)
        if self.plays(player, club) < yards:
            return base                   # a full swing; it goes its length
        chip = yards <= CHIP_RANGE and club in CHIPPERS
        tight = max(CHIP_TIGHTEST, yards / float(CHIP_RANGE)) if chip else 1.0
        return base * self.overclub(player, club, yards) * tight

    def read_mark(self, player, club=None):
        """What the aiming mark says about the shot at it with this club:
        the club the yards want, how far the club in hand gets, where it
        comes down when that is short, and the patch a fair ball lands in.
        One reading for the map and the words both, so the drawing and the
        sentence cannot disagree. None on the green, where it is a putt.

        {"club", "yards", "plays", "reaches", "short", "suggest", "over",
         "chip", "soft", "widen", "runs", "long", "wide",
         "comes_down": {"at", "off"} | None, "says"}
        """
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done() or ball.lie == "green":
            return None
        club = club or self.default_club(player)
        if not club or club == "putter":
            return None
        mark = self.aim(player)
        yards = max(0, int(round(float(mark["at"]) - ball.at)))
        plays = int(round(self.plays(player, club)))
        reaches = plays >= yards
        suggest = self.club_for(player, yards)
        nothing = suggest is not None and self.plays(player, suggest) < yards
        over = (CLUB_ORDER.index(suggest) - CLUB_ORDER.index(club)
                if suggest in CLUB_ORDER and club in CLUB_ORDER else 0)
        spread = self.spread_for(player, club, yards)
        comes_down = None
        if not reaches:
            # Along the line to the mark, as far as the club gets.
            frac = plays / float(yards) if yards else 1.0
            comes_down = {"at": int(round(ball.at + plays)),
                          "off": int(round(ball.off + (float(mark["off"]) - ball.off) * frac))}
        held, want = club_name(club), club_name(suggest)
        widen = self.overclub(player, club, yards) if reaches else 1.0
        chip = reaches and yards <= CHIP_RANGE and club in CHIPPERS
        soft = reaches and not chip and over >= 1 and widen == 1.0
        # What it does when it lands: the run on whatever the mark is on,
        # at this much of the club - the soft swing's whole point.
        runs = None
        if reaches:
            lands_on = on_the_green(h, float(mark["at"]), float(mark["off"])) or "fairway"
            runs = int(round(self.expected_roll(club, lands_on, self.wind_clock(h, player=player), yards,
                                                CLUBS[club] * LIES[ball.lie][0] * self.power.get(player, 1.0))))
            checks = lands_on == "green" and club in WEDGES
            after = "it checks where it lands" if checks else f"it runs about {runs}" if runs >= 2 else "it sits down"
        if chip and club in WEDGES:
            says = f"{yards} to the mark - a chip with the {held}; {after}"
        elif chip:
            says = f"{yards} to the mark - a bump and run with the {held}; {after}"
        elif nothing:
            says = f"{yards} to the mark - nothing in the bag gets there from here; the {held} gets {plays}"
        elif not reaches:
            says = f"{yards} to the mark - the {held} gets {plays}, {yards - plays} short; it is a {want}"
        elif widen > 1.0:
            says = (f"{yards} to the mark - a {want}; the {held} swung at a fraction of itself "
                    f"is a swing nobody practices, and it goes wide")
        elif soft:
            says = f"{yards} to the mark - a soft {held}: lower than a {want}, less spin, and {after}"
        else:
            says = f"{yards} to the mark - the {held}; {after}"
        return {"club": club, "yards": yards, "plays": plays, "reaches": reaches, "short": max(0, yards - plays),
                # where the meter's notch sits, and how wide its sweet zone
                "need": self.meter_need(player, club), "sweet": METER_SWEET,
                # how much spin this club can put on it at all
                "spin_cap": SPIN_CAP.get(club, 0.0),
                "suggest": suggest, "over": max(0, over), "chip": chip, "soft": soft, "widen": round(widen, 2),
                "runs": runs, "long": round(spread, 1), "wide": round(spread * 0.6, 1),
                "comes_down": comes_down, "says": says}

    def set_aim(self, player, at, off=0):
        """The golfer's mark: where they mean the ball to land, in yards
        along the line and off it. Theirs to set, for their next stroke,
        anywhere ahead of the ball and within the hole's width; the
        algorithm feeds the result. Returns the mark as kept, or None."""
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done():
            return None
        try:
            at, off = float(at), float(off)
        except (TypeError, ValueError):
            return None
        if ball.lie in ("green", "fringe"):
            # On the green the mark is anywhere on it, in feet if need be:
            # the cup, or the spot above it the break wants.
            half = h["green"] / 2 + 2
            at = max(h["yards"] - half, min(h["yards"] + half, at))
            off = max(-(green_half(h) + 2), min(green_half(h) + 2, off))
            self.aims[player] = {"at": round(at, 2), "off": round(off, 2)}
            return dict(self.aims[player])
        at, off = int(round(at)), int(round(off))
        at = max(ball.at + 10, min(h["yards"] + 20, at))
        off = max(-OFF_MOST, min(OFF_MOST, off))
        self.aims[player] = {"at": at, "off": off}
        return dict(self.aims[player])

    def clear_aim(self, player):
        self.aims.pop(player, None)

    def aim(self, player):
        """Where this player's next stroke is aimed: their mark, or the
        sensible one - the pin, down the line."""
        h = self.hole()
        if h is None:
            return None
        mark = self.aims.get(player)
        if mark:
            return {"at": mark["at"], "off": mark["off"], "set": True}
        return {"at": h["yards"], "off": 0, "set": False}

    def approaching(self, player):
        """Whether this golfer's next stroke is at the green: the club in
        hand reaches the pin, or the ball is inside a wedge of it. The
        screens zoom the map to the green then, so the mark can be put on
        the fringe or the front edge rather than somewhere near the flag."""
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done() or ball.lie in ("green", "fringe"):
            return False
        # How far there is to play, either side of the pin: read signed, a
        # ball behind the green was an approach however far behind it lay.
        left = abs(h["yards"] - ball.at)
        if left <= APPROACH_FROM:
            return True
        # Any club in the bag that gets there from this lie, not only the one
        # ELMER would hand over: going for a par five in two with more club
        # than suggested is aiming at the green, and was shown the whole hole.
        clubs = [c for c in self.clubs_for(player) if c != "putter"]
        return bool(clubs and max(self.reach(player, c) for c in clubs) >= left)

    def zoomed(self, player):
        """Whether this player's map is zoomed to the green: their own choice
        for this stroke if they made one on the phone, else whether the green
        is the target (approaching). A ball on the green has its own view."""
        ball = self.balls.get(player)
        if ball is None or ball.done() or ball.lie in ("green", "fringe"):
            return False
        chosen = self.views.get(player)
        if chosen and chosen[1] == ball.strokes:
            return chosen[0] == "green"
        return self.approaching(player)

    def set_view(self, player, view):
        """The phone's switch: "green" to zoom to it, "hole" for the whole
        hole, for this stroke only. Returns whether the map is zoomed now."""
        ball = self.balls.get(player)
        if ball is None or ball.done() or view not in ("green", "hole"):
            return self.zoomed(player)
        self.views[player] = (view, ball.strokes)
        return self.zoomed(player)

    def expected_roll(self, club, lie="fairway", hour=None, carry=None, most=None, flair=None):
        """How far a ball with this club is expected to run on after it
        lands there: what a golfer allows for when landing it short. A
        full swing unless the carry is given against the club's most.

        ``hour`` is the clock the wind is out of; downwind the ball runs on
        and into it the ball sits down, which is the tail component of it.
        """
        return run_yards(club, lie, hour, carry, most, flair, self.day.firmness)

    def _carry(self, ball, club, hour, left, mph=None):
        """How far the ball goes. A club that can reach the mark is hit at
        it and lands near it; one that cannot is a full swing and goes its
        length. The wind has its say on both. Nothing about the answer but
        that it was right reaches here: the swing is not timed.

        ``mph`` is this stroke's wind - one gust, drawn once by the caller
        and handed to the carry, the roll and the drift alike, because a
        ball cannot be carried by one wind and blown sideways by another.
        """
        most = CLUBS[club] * LIES[ball.lie][0] * self.power.get(self._who, 1.0)
        scale = most / CLUBS[club]
        gust = self.day.gust() if mph is None else mph
        steady = float(self.wind_mph or 0)
        spin, shape = self._hand(self._who)
        spread = CLUB_SPREAD.get(club, AIM) * (0.5 if getattr(self, "_lucky", False) else 1.0)
        need = swing_for(club, abs(left) / scale, hour, steady, spin, shape)
        if need <= 1.0:
            # Aimed - at the pin, from either side of it, within the club's
            # spread, and wider for a club too many - see OVERCLUB_SPREAD.
            # Swung for the steady wind the golfer saw; flown in this gust.
            spread = self.spread_for(self._who, club, abs(left)) * (0.5 if getattr(self, "_lucky", False) else 1.0)
            self._frac = need
            flown = scale * flight(club, need, hour, gust, spin, shape)["carry"]
            return (-1 if left < 0 else 1) * round(flown + self.swing.uniform(-spread, spread))
        # A full swing: the club's length in this wind, give or take its
        # spread, in the direction the shot is played - back toward the pin,
        # for a ball that finished behind the green.
        self._frac = 1.0
        way = -1 if left < 0 else 1
        flown = scale * flight(club, 1.0, hour, gust, spin, shape)["carry"]
        return way * max(10, round(flown + self.swing.uniform(-spread, spread)))

    def meter_need(self, player, club=None):
        """Where the notch sits on the meter: how much of a full swing of
        this club reaches the golfer's mark in today's steady wind. 1.0 when
        the club cannot reach - the notch is at the top, and a full swing is
        the whole of what it has. None on the green, where it is a putt.

        The same sum the stroke makes, so the notch the page draws and the
        swing the server scores cannot disagree: a mark left on the pin is
        landed short by the run the club is expected to have (see _fair).
        """
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done() or ball.lie == "green":
            return None
        club = club or self.default_club(player)
        if not club or club == "putter":
            return None
        mark = self.aim(player)
        to_mark = float(mark["at"]) - ball.at
        most = CLUBS[club] * LIES[ball.lie][0] * self.power.get(player, 1.0)
        hour = self.wind_clock(h, player=self._who)
        if not mark.get("set") and most >= to_mark:
            to_mark -= int(round(self.expected_roll(club, "green", hour, to_mark, most) * 0.8))
        spin, shape = self._hand(player)
        need = swing_for(club, abs(to_mark) / (most / CLUBS[club]), hour, float(self.wind_mph or 0), spin, shape)
        return round(max(0.05, min(1.0, need)), 4)   # to the decimal place the stroke is scored at

    def _metered_carry(self, ball, club, hour, to_mark, mph, adept, lie=None):
        """How far a swing at the meter goes: where it was stopped, against
        the notch. Dead on inside the sweet zone; past it, the ball goes that
        much further or shorter. The notch is reckoned in the steady wind the
        golfer saw; the ball flies in this stroke's gust."""
        most = CLUBS[club] * LIES[lie or ball.lie][0] * self.power.get(self._who, 1.0)
        scale = most / CLUBS[club]
        gust = self.day.gust() if mph is None else mph
        spin, shape = self._spin, self._shape
        need = max(0.05, min(1.0, swing_for(club, abs(to_mark) / scale, hour, float(self.wind_mph or 0), spin, shape)))
        lucky = getattr(self, "_lucky", False)
        err = strike_error(self._meter, need, adept, lucky)
        self._meter_off = round(err, 3)
        self._meter_need, self._strike = round(need, 4), strike_words(self._meter, need, adept)
        log.debug("golf: %s swung %.3f at a notch of %.3f (%+.3f outside the sweet zone), %s",
                  self._who, self._meter, need, err, club)
        scatter =self.spread_for(self._who, club, abs(to_mark)) * METER_SCATTER * (0.5 if lucky else 1.0)
        way = -1 if to_mark < 0 else 1
        self._frac = max(0.05, need + err)
        flown = scale * flight(club, self._frac, hour, gust, spin, shape)["carry"]
        return way * max(5, round(flown + self.swing.uniform(-scatter, scatter)))

    def _in_band(self, h, at, off=None, kinds=("water", "bunker", "rough")):
        """The hazard a ball at these yards is in, if any, of these kinds.

        Along the hole and across it both. `off` is the ball's yards off the
        line; None asks only "is there one at this distance", which is what
        the caddie's look-ahead wants.

        This used to take a set of side labels instead of the ball's actual
        line, which is how the picture and the play came apart: every ball
        whose label matched was in the hazard however far from it it was,
        and every ball whose label did not could sit in the middle of one.
        """
        for hz in h.get("hazards", []):
            if hz["kind"] not in kinds:
                continue
            if not (hz["from"] <= at <= hz["to"]):
                continue
            if off is not None and not hazard_covers(h, hz, off):
                continue
            return hz
        return None

    def _fair(self, h, ball, club, adept=False):
        """A correct answer: the ball flies, and the course has its say. An
        adept answer gets the shot a good golfer would have played from
        there - see FLAIR_CALLS."""
        wind = self.wind_on(h)
        # One wind, for everything this stroke does. The carry used to draw
        # its own gust while the drift read the hole's steady wind, so a
        # ball could be held up by twenty-five and blown sideways by
        # fifteen on the same swing. The hour it is out of, and the mph it
        # is blowing at this instant, are settled here and handed on.
        hour = self.wind_clock(h, wind, player=self._who)
        mph = self.day.gust()
        if club == "putter" or ball.lie == "green":
            return self._putt(h, ball, right=True, adept=adept)
        if ball.lie == "fringe":
            # A putt leaves the ball at fractional yards; a chip from the
            # collar is read in whole ones like every other shot.
            ball.at, ball.off = int(round(ball.at)), int(round(ball.off))
        left_before = h["yards"] - ball.at
        # The mark: the pin down the line unless the golfer set one. The
        # shot is played at the mark; the pin is what is left after it.
        mark = self.aim(self._who) or {"at": h["yards"], "off": 0, "set": False}
        to_mark = mark["at"] - ball.at
        if not mark.get("set") and club != "putter":
            # Nobody aims at the pin with a club that runs: the ball is
            # landed short by what it is expected to release on the green,
            # and the run does the rest. A golfer who set a mark gets it.
            most = CLUBS[club] * LIES[ball.lie][0] * self.power.get(self._who, 1.0)
            if most >= to_mark:
                to_mark -= int(round(self.expected_roll(club, "green", hour, to_mark, most) * 0.8))
        flair = None
        if adept:
            if left_before <= HOLE_OUT_FROM and self.rng.random() < HOLE_OUT_ODDS:
                ball.strokes += 1
                ball.at = h["yards"]
                ball.holed = True
                ball.lie = "green"            # in the hole, whatever it was played out of
                return {"kind": "holed", "words": f"{club_name(club)}, {left_before} yards - holed it from the fairway",
                        "carry": left_before, "wind": wind, "flair": "holed-out"}
            if club in WEDGES and left_before <= 40:
                ball.strokes += 1
                ball.at = h["yards"] - 1
                ball.lie = "green"
                return {"kind": "green", "words": f"{club_name(club)}, {left_before} yards - flopped it, to a tap-in, 3 feet",
                        "carry": left_before, "wind": wind, "feet": 3, "flair": "flop"}
            if ball.lie in ("rough", "sand"):
                flair = "worked"              # the lie does not cost: shaped out of it
            elif wind == "into":
                flair = "stinger"             # the wind does not cost: punched under it
            elif ball.strokes == 0:
                flair = "launched"            # off the tee: a little more of everything
        if self._meter is not None:
            # The golfer swung at the meter: the stop is the strength. A hard
            # question answered right widens the sweet zone rather than
            # swinging for them - "pure" and "launched" were the game
            # deciding a strike the golfer now makes. Worked out of a bad lie
            # and punched under the wind are still an adept golfer's shots.
            if flair == "launched":
                flair = None
            carry = self._metered_carry(ball, club, None if flair == "stinger" else hour, to_mark, mph,
                                        adept, lie="fairway" if flair == "worked" else None)
        elif flair == "worked":
            lie_was = ball.lie
            ball.lie = "fairway"
            carry = self._carry(ball, club, hour, to_mark, mph)
            ball.lie = lie_was
        elif flair == "stinger":
            carry = self._carry(ball, club, None, to_mark, mph)  # the wind's say, taken away
        elif flair == "launched":
            carry = round(self._carry(ball, club, hour, to_mark, mph) * 1.12)
        elif adept and self.reach(self._who, club) >= to_mark:
            flair = "pure"                    # the club reaches: stiff, all over the mark
            carry = round(to_mark + self.swing.uniform(-4, 4))   # the swing's own luck, like every other strike
        elif adept:
            flair = "launched"                # a full swing with everything in it
            carry = round(self._carry(ball, club, hour, to_mark, mph) * 1.12)
        else:
            carry = self._carry(ball, club, hour, to_mark, mph)
        landed = ball.at + carry
        # Across the line: at the mark's side of it, within the club's
        # spread - and, for a plain shot, the leak: a push off to one side.
        lucky = getattr(self, "_lucky", False)
        spread = self.spread_for(self._who, club, to_mark) * 0.6 * (0.5 if lucky else 1.0)
        off = mark["off"] + (self.swing.uniform(-4, 4) if flair == "pure" else self.swing.uniform(-spread, spread))
        leaked = None
        if not adept and not lucky and self.swing.random() < CLUB_LEAK.get(club, 0.0) * self.wild.get(self._who, 1.0):
            # A shaped shot leaks the way it was shaped: that is the miss the
            # golfer chose.
            leaked = ("left" if self._shape < 0 else "right") if self._shape else \
                "left" if (off < 0 if off else self.swing.random() < 0.5) else "right"
            off += -LEAK_PUSH if leaked == "left" else LEAK_PUSH
            if abs(off) <= fairway_half(h):           # a leak goes off the fairway, by definition
                off = (-1 if leaked == "left" else 1) * (fairway_half(h) + 3)
        # A crosswind drifts the ball in flight, off the side it blows from,
        # by as much as the ball is up there to be pushed - this stroke's
        # gust, this club, this much of a swing. Any hour with a sideways
        # component in it drifts, not only a dead crosswind: a wind out of
        # ten o'clock is mostly in your face and still moves the ball.
        if hour is not None and mph:
            most = CLUBS[club] * LIES[ball.lie][0] * self.power.get(self._who, 1.0)
            # Flown, not reckoned: how far this ball, with this spin and this
            # shape, at this much of a swing, is moved across the line by
            # this gust. A stinger is punched under it and down early.
            spin, shape = self._hand(self._who)
            frac = self._frac if self._frac is not None else min(1.0, abs(carry) / max(1.0, most))
            drift = wind_across(club, frac, hour, mph, spin, shape)
            if flair == "stinger":
                drift *= STINGER_HANG
            off += drift
        off = int(round(max(-OFF_MOST, min(OFF_MOST, off))))
        from_the_tee = ball.strokes == 0
        ball.strokes += 1
        edge = green_edge(h)                     # the green's depth either side of the pin
        # Then the roll: the club's life, on the surface it came down on,
        # with the wind. A pure shot is stiff - it lands and stops; a flop
        # has already been dealt with. The ball is read where it comes to
        # rest, and a roll across a creek is a ball in the creek. The
        # fringe brakes a ball that comes down on it and lets the rest
        # trickle on - the chip through the collar every golfer plays.
        half = fairway_half(h)
        came_down = on_the_green(h, landed, off) or \
            ("sand" if (self._in_band(h, landed, off, kinds=("bunker",))) else
             "rough" if (side_of(off, half) or self._in_band(h, landed, off, kinds=("rough",))) else "fairway")
        roll, spun, kicked = 0, False, None
        if flair != "pure":
            most = CLUBS[club] * LIES[ball.lie][0] * self.power.get(self._who, 1.0)
            roll = self.expected_roll(club, came_down, hour, abs(carry), most, flair) * (
                self.swing.uniform(1.0, ROLL_NOISE[1]) if lucky and came_down != "green" else self.swing.uniform(*ROLL_NOISE))
            # A draw comes in hot and runs; a fade lands soft and sits. And
            # the spin the golfer put on it checks it, as much as the club's
            # loft lets it.
            roll *= 1 - SHAPE_ROLL * self._shape
            spin = None if self._spin is None else self._spin * SPIN_CAP.get(club, 0.0)
            if spin:
                roll *= 1 - SPIN_CHECK_MOST * spin
            if came_down == "green":
                # The green's fall: toward the player checks the ball, away
                # releases it, across nudges the roll toward the fall.
                s = self.slope(h)
                if s["falls"] == "front":
                    roll *= max(0.4, 1 - SLOPE_RELEASE * s["grade"])
                elif s["falls"] == "back":
                    roll *= 1 + SLOPE_RELEASE * s["grade"]
                else:
                    off += (-1 if s["falls"] == "left" else 1) * SLOPE_DRIFT * s["grade"] * roll
                if spin is not None:
                    # The golfer's spin, not the dice: enough of it, on a
                    # club with the loft to carry it, draws the ball back.
                    if spin > SPIN_BACK_FROM:
                        back = SPIN_BACK_MOST * (spin - SPIN_BACK_FROM) / (1 - SPIN_BACK_FROM)
                        roll, spun = -back * self.swing.uniform(0.8, 1.2), True
                elif club in SPIN_ODDS and self.swing.random() < SPIN_ODDS[club]:
                    lo, hi = SPIN_BACK[club]
                    roll, spun = -self.swing.uniform(lo, hi), True
            elif came_down in ("fairway", "rough") and not lucky and self.swing.random() < KICK_ODDS:
                kicked = "left" if self.swing.random() < 0.5 else "right"
                off += (-1 if kicked == "left" else 1) * self.swing.uniform(*KICK_YARDS)
            off = int(round(max(-OFF_MOST, min(OFF_MOST, off))))
        roll = int(round(roll))
        ran_through = None
        if roll > 0:
            for y in range(landed + 1, landed + roll + 1):
                hz_on_the_way = self._in_band(h, y, off, kinds=("water", "bunker"))
                # The card puts the water beyond a green at the pin's own
                # yardage; the green runs on past the pin, and a ball still
                # on it has not gone in.
                if hz_on_the_way and hz_on_the_way.get("side") == "beyond" and y <= h["yards"] + edge \
                        and abs(off) <= green_half(h):
                    continue
                if hz_on_the_way:
                    ran_through, roll = hz_on_the_way, y - landed
                    break
        rest = landed + roll
        left = h["yards"] - rest
        if from_the_tee and h["par"] == 3 and self.rng.random() < ACE_ODDS:
            ball.at = h["yards"]
            ball.holed = True
            ball.lie = "green"
            return {"kind": "holed", "words": f"{club_name(club)}, {h['yards']} yards - IN THE HOLE. An ace.",
                    "carry": h["yards"], "wind": wind, "ace": True}
        side = side_of(off, half)
        rests_on = on_the_green(h, rest, off)
        on_green = rests_on == "green"
        # Beside the green, off its collar, is rough: the fairway ends at
        # the front of the fringe.
        beside_green = rests_on is None and abs(left) <= edge + FRINGE
        if beside_green and not side:
            side = "left" if off < 0 else "right"
        # On the green is on the green, whatever bunkers ring it. Off it,
        # what is where the ball came to rest: down the middle, a creek
        # across the fairway, a bunker in front of the green, the ocean
        # beyond it; off to a side, that side's trouble - or the first cut,
        # when the card has nothing there.
        hz = ran_through or (None if rests_on or flair == "worked" else self._in_band(h, rest, off))
        landed = rest
        ran = (f", spun back {-roll * 3} feet" if spun and roll < 0
               else f", released {roll}" if (came_down == "green" and roll >= 3)
               else f", took the fringe and trickled {roll * 3} feet" if (came_down == "fringe" and 1 <= roll <= 3)
               else f", ran {roll} more" if roll >= 4
               else ", checked up" if (came_down == "green" and roll <= 1 and club in WEDGES + ("7-iron", "8-iron", "9-iron"))
               else ", the fringe checked it" if (came_down == "fringe" and roll < 1) else "")
        if kicked:
            ran = f", kicked {kicked}" + ran
        if abs(self._shape) >= SHAPE_WORDS:
            ran = (", drawn in" if self._shape < 0 else ", faded in") + ran
        wide = f" {side}" if side else ""
        # A ball that arrives at water flat and fast skips off it, the way
        # a stone does. Never offered and never aimable - see SKIP_ANGLE -
        # and loud when it happens, because a ball that goes in the water
        # and comes out reads as a fault unless the game says otherwise.
        if hz and hz["kind"] == "water" and not side:
            angle = descent_angle(club, flair, abs(carry), most if flair != "pure" else None)
            pace = landing_speed(club, abs(carry), most if flair != "pure" else None)
            if skips(angle, pace, self.swing):
                wet_name = hz["name"] or "the water"
                skipped = self.swing.randint(*SKIP_RUN)
                landed = min(landed + skipped, h["yards"] + edge)
                log.info("golf: skipped one off %s - %s in at %.0f degrees, "
                         "%d yards on", wet_name, club, angle, skipped)
                hz = self._in_band(h, landed, off)
                if not (hz and hz["kind"] == "water"):
                    ball.at, ball.off = landed, off
                    rests_on = on_the_green(h, landed, off)
                    ball.lie = rests_on or (hz["kind"] if hz else "fairway")
                    left = int(round(h["yards"] - landed))
                    return {"kind": ball.lie, "flair": "skipped",
                            "words": f"{club_name(club)}, {carry} yards - skipped off "
                                     f"{wet_name} and came out "
                                     f"{skipped} on, {left} to go",
                            "carry": carry, "wind": wind, "skipped": skipped,
                            "left": left, "off": off}
                log.debug("golf: the skip came down in %s again - wet after all", wet_name)
        if hz and hz["kind"] == "water":
            if side:
                # A right answer that drifted stops on the bank: no penalty,
                # a bad lie. The water is a wrong answer's to find.
                ball.at, ball.off, ball.lie = landed, off, "rough"
                return {"kind": "rough", "words": f"{club_name(club)}, {carry} yards - out to the {side}, stopped on the bank of "
                                                  f"{hz['name'] or 'the water'} - {left} to go, from the rough",
                        "carry": carry, "wind": wind, "leak": leaked, "left": left, "off": off}
            how = "ran into" if ran_through else "into"
            at_before = ball.at
            ball.at, ball.off = landed, off
            dropped = self._drop(h, ball, hz, side)
            ball.at = max(ball.at, at_before)
            left = int(round(h["yards"] - ball.at))
            return {"kind": "water", "words": f"{club_name(club)}, {carry} yards - {how} {hz['name'] or 'the water'}; "
                                              f"{dropped}, and a penalty stroke - {left} to go",
                    "carry": carry, "roll": roll, "wind": wind, "hazard": hz["name"], "left": left, "off": ball.off}
        if on_green:
            ball.at, ball.off = landed, off
            ball.lie = "green"
            feet = max(3, int(round((abs(left) ** 2 + off ** 2) ** 0.5 * 3)))
            onto = (" - through the fringe and onto the green" if came_down == "fringe"
                    else " - ran onto the green" if came_down != "green" and roll >= 4 else f"{ran} - on the green")
            if came_down == "green" and left < 0 and not spun and roll >= 3:
                onto = f", released {roll} past the pin - on the green"
            return {"kind": "green", "words": f"{club_name(club)}, {abs(carry)} yards{onto}, {feet} feet",
                    "carry": carry, "roll": roll, "wind": wind, "feet": feet, "flair": flair, "off": off,
                    "via": "fringe" if came_down == "fringe" else None}
        if rests_on == "fringe":
            # Stopped on the collar: putt it from there, or chip it.
            ball.at, ball.off = landed, off
            ball.lie = "fringe"
            feet = max(3, int(round((abs(left) ** 2 + off ** 2) ** 0.5 * 3)))
            where = ("short" if left > 0 and abs(off) <= green_half(h) else "long" if left < 0 and abs(off) <= green_half(h)
                     else "left" if off < 0 else "right")
            return {"kind": "fringe", "words": f"{club_name(club)}, {abs(carry)} yards{ran} - on the fringe, {where}, {feet} feet",
                    "carry": carry, "roll": roll, "wind": wind, "feet": feet, "flair": flair, "off": off}
        if beside_green and not hz:
            # Off the collar, beside the green: the rough that borders it.
            ball.at, ball.off, ball.lie = landed, off, "rough"
            feet = int(round((abs(left) ** 2 + off ** 2) ** 0.5 * 3))
            return {"kind": "rough", "words": f"{club_name(club)}, {abs(carry)} yards{ran} - {side} of the green, in the rough beside it, {feet} feet",
                    "carry": carry, "roll": roll, "wind": wind, "leak": leaked, "left": left, "off": off}
        if side and not hz and abs(left) > edge:
            # Off the fairway's width, into the first cut - by the golfer's
            # own mark, or the club's leak.
            ball.at, ball.off, ball.lie = landed, off, "rough"
            how = f"leaked {side}" if leaked else f"out to the {side}"
            return {"kind": "rough", "words": f"{club_name(club)}, {carry} yards{ran} - {how}, into the first cut - {left} to go",
                    "carry": carry, "roll": roll, "wind": wind, "leak": leaked, "left": left, "off": off}
        if left < -edge:
            # Over the back, and the ball lies where it stopped - which is
            # past the pin. This used to file it at the pin's own yardage,
            # and everything downstream believed it: the plan drew it on
            # top of the cup, the board said nothing left to play, and the
            # hole measured it as the nearest ball there was, so a man
            # sixty yards into the rough behind the green watched somebody
            # ten feet from the cup putt first. Who is away is decided by
            # who is farthest, and that can only be as good as where the
            # balls are said to be.
            ball.at, ball.off = landed, off
            ball.lie = "rough"
            back = int(round(-left))
            how = "ran through the green" if came_down == "green" else "through the green"
            return {"kind": "long",
                    "words": f"{club_name(club)}, {carry} yards - {how}, into the rough behind"
                             f" - {back} back to the pin",
                    "carry": carry, "roll": roll, "wind": wind, "off": off, "left": back}
        ball.at, ball.off = landed, off
        if hz and hz["kind"] == "bunker":
            ball.lie = "sand"
            how = "ran into" if ran_through else (f"leaked {side}, into" if leaked else "into")
            return {"kind": "sand", "words": f"{club_name(club)}, {carry} yards - {how} {hz['name'] or 'the sand'}",
                    "carry": carry, "roll": roll, "wind": wind, "hazard": hz["name"], "leak": leaked, "off": off}
        if hz and hz["kind"] == "rough":
            ball.lie = "rough"
            how = f"leaked {side}, " if leaked else ""
            return {"kind": "rough", "words": f"{club_name(club)}, {carry} yards{ran} - {how}into {hz['name'] or 'the rough'}",
                    "carry": carry, "roll": roll, "wind": wind, "hazard": hz["name"], "leak": leaked, "off": off}
        ball.lie = "fairway"
        where = "fairway" if abs(off) <= half / 2 else f"{side_of(off, half) or ('left' if off < 0 else 'right')} side of the fairway"
        return {"kind": "fairway", "words": f"{club_name(club)}, {carry} yards{ran}, {where} - {left} to go",
                "carry": carry, "roll": roll, "wind": wind, "left": left, "flair": flair, "off": off}

    def slope(self, h):
        """How this green falls, and how much: {"falls", "grade"}."""
        s = dict(DEFAULT_SLOPE)
        s.update(h.get("slope") or {})
        if s.get("falls") not in FALLS:
            s["falls"] = "front"
        s["grade"] = max(0.0, min(5.0, float(s.get("grade") or 0)))
        return s

    def feet_from_cup(self, ball, h):
        """Where the ball sits on the green, in feet from the cup: along
        (short negative, past positive) and across (left negative)."""
        return (ball.at - h["yards"]) * 3.0, ball.off * 3.0

    def _putt_line(self, h, ball, player):
        """A putt's line and length to the golfer's mark, in feet: (bx, by)
        where the ball is, (ux, uy) the way to the mark, and how far. The
        mark left on the pin is the cup."""
        bx, by = self.feet_from_cup(ball, h)
        mark = self.aim(player) or {"at": h["yards"], "off": 0}
        vx, vy = (float(mark["at"]) - h["yards"]) * 3.0 - bx, float(mark["off"]) * 3.0 - by
        length = math.hypot(vx, vy)
        if length < 0.5:
            vx, vy, length = -bx, -by, max(math.hypot(bx, by), 0.5)
        return bx, by, vx / length, vy / length, length

    def putt_meter(self, player, club=None):
        """The putting meter for this golfer, or None when it is not a putt:
        the ball on the green or its collar with the putter in hand, and
        more than a tap-in. The notch is flat pace to the mark, as a share
        of the meter's range; the slope is the golfer's to read."""
        h = self.hole()
        ball = self.balls.get(player)
        if h is None or ball is None or ball.done() or ball.lie not in ("green", "fringe"):
            return None
        if (club or self.default_club(player)) != "putter":
            return None
        bx, by = self.feet_from_cup(ball, h)
        if math.hypot(bx, by) < 1.5:
            return None
        _, _, _, _, length = self._putt_line(h, ball, player)
        full = putt_range(length)
        return {"need": round(min(1.0, length / full), 4), "sweet": METER_SWEET,
                "range": full, "feet": int(round(length)), "putt": True}

    def putt_preview(self, player, club=None):
        """The first part of the putt's roll, struck at the notch - where it
        starts to bend, and which way. Points in feet from the cup; None when
        it is not a putt. Only a part: how far it bends is the read."""
        if self.putt_meter(player, club) is None:
            return None
        h = self.hole()
        bx, by, ux, uy, length = self._putt_line(h, self.balls[player], player)
        rolled = roll_putt(h, self.slope(h), green_features(h), bx, by, ux, uy, length)
        path, out, walked = rolled["path"], [], 0.0
        total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])) or 1.0
        for a, b in zip(path, path[1:]):
            out.append(a)
            walked += math.hypot(b[0] - a[0], b[1] - a[1])
            if walked >= total * PUTT_PREVIEW:
                out.append(b)
                break
        return out

    def _metered_putt(self, h, ball, right, adept, bx, by, ux, uy, length, slope):
        """A putt stroked at the meter: the stop against the notch is the
        pace, and the ball is rolled across the green a step at a time.
        Right, and it goes on the line with the pace the golfer gave it; the
        read is theirs. Wrong, and it is misread - never up, or raced past -
        and off line, and it does not drop. Returns (rx, ry, holed, rolled)."""
        full = putt_range(length)
        need = min(1.0, length / full)
        err = strike_error(self._meter, need, adept)
        self._meter_off = round(err, 3)
        self._meter_need, self._strike = round(need, 4), strike_words(self._meter, need, adept)
        strike = max(0.3, (need + err) * full)
        if right:
            line = PUTT_LINE * (0.25 if adept else 0.5)
        else:
            raced = err > 0 or (err == 0 and self.swing.random() < 0.5)
            strike *= self.swing.uniform(*PUTT_MISREAD[1 if raced else 0])
            line = PUTT_WOBBLE
        ang = math.radians(self.swing.uniform(-line, line))
        ux, uy = ux * math.cos(ang) - uy * math.sin(ang), ux * math.sin(ang) + uy * math.cos(ang)
        if ball.lie == "fringe":
            strike *= 1 - FRINGE_DRAG            # the collar takes some of it
        rolled = roll_putt(h, slope, green_features(h), bx, by, ux, uy, strike, capture=right)
        rx, ry = rolled["rest"]
        log.debug("golf: putt of %.1f ft struck for %.1f (meter %.3f, notch %.3f) - %s",
                  length, strike, self._meter, need, "holed" if rolled["holed"] else f"rests {rx:.1f},{ry:.1f}")
        # How far it actually went along its line - what the words say "short"
        # and "past" by. The pace it was struck at is not that on a slope.
        return rx, ry, rolled["holed"], (rx - bx) * ux + (ry - by) * uy

    def _putt(self, h, ball, right, adept=False):
        """The putt. Everyone wants the cup, and the green decides."""
        ball.strokes += 1
        bx, by = self.feet_from_cup(ball, h)
        mark = self.aim(self._who) or {"at": h["yards"], "off": 0}
        mx, my = (float(mark["at"]) - h["yards"]) * 3.0, float(mark["off"]) * 3.0
        vx, vy = mx - bx, my - by
        length = (vx * vx + vy * vy) ** 0.5
        have = (bx * bx + by * by) ** 0.5                 # the putt's length to the cup
        feet = int(round(have))
        s = self.slope(h)
        fx, fy = FALLS[s["falls"]]
        grade = s["grade"]
        if have < 1.5 and right:
            # a foot away: the tap-in is the stroke
            ball.at, ball.off, ball.holed = h["yards"], 0, True
            return {"kind": "holed", "putt": True, "feet": feet, "words": "tap-in - holed", "carry": 0, "left_feet": 0}
        if length < 0.5:
            vx, vy, length = -bx, -by, max(have, 0.5)     # a mark on the ball: at the cup, then
        ux, uy = vx / length, vy / length
        from_fringe = ball.lie == "fringe"
        if self._meter is not None:
            # Stroked at the meter, and rolled across the green as it is -
            # its tilt, and any tier or ridge on it. See roll_putt.
            rx, ry, holed, rolled = self._metered_putt(h, ball, right, adept, bx, by, ux, uy, length, s)
            along_fall = ux * fx + uy * fy
        else:
            if right:
                pace = PUTT_PACE[0] + length / PUTT_PACE[1]
                line = PUTT_LINE
                if adept:
                    pace, line = pace * 0.5, line * 0.5
                rolled = length * (1 + self.swing.uniform(-pace, pace))
                # and the line: a degree or two either side of where it was meant
                import math as _m
                ang = _m.radians(self.swing.uniform(-line, line))
                ux, uy = ux * _m.cos(ang) - uy * _m.sin(ang), ux * _m.sin(ang) + uy * _m.cos(ang)
            elif self.swing.random() < 0.5:
                rolled = length * self.swing.uniform(0.45, 0.72)          # never up
            else:
                rolled = length * self.swing.uniform(1.25, 1.6)           # raced it
            # The slope: pace on the up-and-down, break across. A golfer who set
            # no mark is taken to have allowed for the pace, as anyone who has
            # putted uphill does; one who set a mark gets the green as it is.
            along_fall = ux * fx + uy * fy
            if mark.get("set"):
                rolled *= 1 + SLOPE_PACE * grade * along_fall
                if from_fringe:
                    rolled *= 1 - FRINGE_DRAG            # the collar takes some of it
            px, py = fx - along_fall * ux, fy - along_fall * uy         # the fall across the line
            brk = SLOPE_BREAK * grade * rolled
            rx, ry = bx + ux * rolled + px * brk, by + uy * rolled + py * brk
            if not right:
                # a bad stroke is off line as well as off pace
                wobble = self.swing.uniform(-0.12, 0.12) * length
                rx, ry = rx - uy * wobble, ry + ux * wobble
            # Over the cup with pace to spare, and it drops. The path is the
            # segment from the ball to where it would rest.
            holed = False
            if right:
                dx, dy = rx - bx, ry - by
                seg = (dx * dx + dy * dy) ** 0.5 or 1e-6
                t = max(0.0, min(1.0, (-bx * dx - by * dy) / (seg * seg)))
                cx, cy = bx + t * dx, by + t * dy
                miss = (cx * cx + cy * cy) ** 0.5
                overrun = seg * (1 - t)
                capture, allow = (CUP_CAPTURE * 1.4, CUP_OVERRUN * 1.5) if adept else (CUP_CAPTURE, CUP_OVERRUN)
                holed = miss <= capture and overrun <= allow and t > 0
        words_slope = ("downhill" if along_fall > 0.4 and grade >= 1 else "uphill" if along_fall < -0.4 and grade >= 1
                       else (f"breaking {s['falls']}" if s["falls"] in ("left", "right") else "across the slope")
                       if grade >= 1.5 and abs(along_fall) < 0.7 else "")
        head = (f"putt from the fringe, {feet} feet" if from_fringe else f"putt, {feet} feet") + (f", {words_slope}" if words_slope else "")
        if holed:
            ball.at, ball.off, ball.holed = h["yards"], 0, True
            return {"kind": "holed", "putt": True, "feet": feet, "words": f"{head} - holed", "carry": 0, "left_feet": 0}
        left = (rx * rx + ry * ry) ** 0.5
        if right and left <= TAP_IN:
            ball.strokes += 1                       # the tap-in: a stroke, no question
            ball.at, ball.off, ball.holed = h["yards"], 0, True
            return {"kind": "holed", "putt": True, "feet": feet, "tap_in": True,
                    "words": f"{head} - to {'a foot' if left < 1.5 else str(int(round(left))) + ' feet'}, that's good - and the tap-in is a stroke",
                    "carry": 0, "left_feet": 0}
        ball.at, ball.off = h["yards"] + rx / 3.0, ry / 3.0
        left_ft = max(1, int(round(left)))
        stopped_on = on_the_green(h, ball.at, ball.off)
        if stopped_on is None:
            ball.lie = "rough"                      # raced it off the green
            ball.at, ball.off = round(ball.at), round(ball.off)
            return {"kind": "missed", "putt": True, "feet": feet, "words": f"{head} - raced it off the green",
                    "carry": 0, "left_feet": left_ft}
        ball.lie = stopped_on
        how = ("holed" if holed else (f"{left_ft} feet past" if (rx * ux + ry * uy) > (bx * ux + by * uy) + length else
                                     f"{left_ft} feet short" if left_ft and rolled < length * 0.9 else f"to {left_ft} feet"))
        if not right:
            how = f"left it short, {left_ft} feet" if rolled < length else f"raced it past, {left_ft} feet"
        if stopped_on == "fringe":
            how += ", onto the fringe"
        return {"kind": "green" if right else "missed", "putt": True, "feet": feet, "words": f"{head} - {how}",
                "carry": 0, "left_feet": left_ft}

    def _drop(self, h, ball, hz, side=""):
        """The ball is in the water: a penalty stroke, and a drop where it
        went in - short of water across the hole, on the bank beside water
        down a side, behind the green when it flew into the sea beyond.
        Not stroke and distance, which is the harsh option and the slow
        one; this is what a golfer does. Returns where, in words."""
        ball.strokes += 1                            # the penalty
        half = fairway_half(h)
        where = hz.get("side", "")
        if where == "beyond":
            ball.at = int(round(h["yards"] + green_edge(h) + 2))
            ball.off = int(round(max(-half, min(half, ball.off))))
            ball.lie = "rough"
            return "dropped behind the green, in the rough"
        if where in ("left", "right") or side in ("left", "right"):
            s = where if where in ("left", "right") else side
            ball.at = int(round(max(ball.at, min(hz["to"], max(hz["from"], ball.at)))))
            ball.off = (-1 if s == "left" else 1) * (half + 3)
            ball.lie = "rough"
            return f"dropped on the bank, {s}"
        ball.at = int(round(hz["from"] - 3))
        ball.off = int(round(max(-half, min(half, ball.off))))
        ball.lie = "fairway" if abs(ball.off) <= half else "rough"
        return f"dropped short of {hz.get('name') or 'the water'}"

    def _foul(self, h, ball, club):
        """A wrong answer: the ball finds the nearest trouble the club could
        have reached. Nothing in reach means a short one into the rough."""
        if club == "putter" or ball.lie == "green":
            return self._putt(h, ball, right=False)
        ball.strokes += 1
        # Which way this shot is played. A ball that finished behind the
        # green is played back toward it, so the trouble it can find is the
        # trouble between it and the pin, and a short one goes toward the
        # pin rather than further out into the hayfield.
        way = -1 if ball.at > h["yards"] else 1
        # A soft swing at the meter cannot find trouble a full one would.
        strength = self._meter if self._meter is not None else 1.0
        reach = ball.at + way * CLUBS[club] * LIES[ball.lie][0] * self.power.get(self._who, 1.0) * max(0.2, strength)
        # The shape set up, overdone: a fade is a slice now, a draw a hook.
        # It is said so, and it chooses the side of the trouble.
        s = self._shape
        how = ("sliced it" if s > 0 else "hooked it") if abs(s) >= SHAPE_WORDS else "a foul ball"
        lo, hi = min(ball.at, reach), max(ball.at, reach)
        ahead = [hz for hz in h.get("hazards", [])
                 if hz["to"] > lo and hz["from"] <= hi and hz["kind"] in ("water", "bunker", "rough")]
        if not ahead:
            # short, and off to one side - the rough is beside the fairway,
            # not down the middle of it, and the strip shows it there
            ball.at += way * max(20, round(CLUBS[club] * 0.4))
            ball.lie = "rough"
            side = (-1 if s < 0 else 1) if s else \
                -1 if ball.off < 0 else 1 if ball.off > 0 else self.swing.choice((-1, 1))
            ball.off = side * int(round(fairway_half(h) + self.swing.uniform(4, 12)))
            return {"kind": "rough", "words": f"{club_name(club)}, {how} - short and into the rough on the {'left' if side < 0 else 'right'}",
                    "carry": 0, "off": ball.off}
        weights = {"water": 2, "bunker": 3, "rough": 3}

        def shaped(x):
            """The shape's say in which trouble: its own side likelier, the
            other side less likely, the middle of the hole untouched."""
            if not s or x.get("side") not in ("left", "right"):
                return 1.0
            if (x["side"] == "left") == (s < 0):
                return 1.0 + SHAPE_FOUL * abs(s)
            return max(0.1, 1.0 - abs(s))
        if getattr(self, "_lucky", False) and any(x["kind"] != "water" for x in ahead):
            ahead = [x for x in ahead if x["kind"] != "water"]     # luck keeps it dry
        # A bad swing still goes roughly where it was meant to: the trouble
        # it finds is nearly always the trouble by the target - the bunker
        # guarding the green the ball was hit at - and only now and then the
        # one it was topped into on the way. So each hazard's chance falls
        # away with its yards from where the ball was aimed (FOUL_NEAR).
        # The club cannot be aimed further than it reaches, from either
        # side of the pin.
        target = float(self.aim(self._who)["at"])
        if self._spin:
            # Too much spin on a bad swing balloons it, and it comes down
            # short - into the trouble in front of what it was hit at.
            target -= way * SPIN_BALLOON * self._spin * SPIN_CAP.get(club, 0.0)
        target = max(lo, min(hi, target))
        near = lambda x: 0.0 if x["from"] <= target <= x["to"] else min(abs(target - x["from"]), abs(target - x["to"]))  # noqa: E731
        hz = self.rng.choices(ahead, weights=[weights[x["kind"]] * shaped(x) / (1.0 + (near(x) / FOUL_NEAR) ** 2)
                                              for x in ahead])[0]
        name = hz["name"] or hz["kind"]
        if hz["kind"] == "water":
            at_before = ball.at
            ball.at = max(ball.at + 10, hz["from"])
            dropped = self._drop(h, ball, hz)
            ball.at = max(ball.at, at_before)
            left = int(round(h["yards"] - ball.at))
            return {"kind": "water", "words": f"{club_name(club)}, {how} - into {name}; {dropped}, and a penalty stroke - {left} to go",
                    "carry": 0, "hazard": name, "left": left, "off": ball.off}
        # In the hazard it just named, and in the part of it the card draws.
        # This used to push the ball ten yards on whatever that overran, and
        # set it beside the fairway whatever side of the hole the hazard was
        # actually on - so a ball "in the bunker" could come to rest past the
        # end of it, or thirty yards away from it across the hole.
        ball.at = int(min(max(ball.at + 10, hz["from"], min(target, hz["to"])), hz["to"]))
        ball.lie = "sand" if hz["kind"] == "bunker" else "rough"
        spans = hazard_spans(h, hz)
        # The part of it nearest the ball's line - or, for a shaped shot, the
        # part out on the side it was shaped to.
        toward = math.copysign(OFF_MOST, s) if s else ball.off
        center, width = min(spans, key=lambda span: abs(span[0] - toward))
        ball.off = int(round(center + self.swing.uniform(-width / 2, width / 2)))
        return {"kind": ball.lie, "words": f"{club_name(club)}, {how} - into {name}", "carry": 0, "hazard": name,
                "off": ball.off}

    def away(self):
        """Whose turn it is: the ball farthest from the hole plays first,
        as on a course. On the tee, the honor - the best score on the last
        hole plays first - and seating order settles the rest. None when
        every ball on the hole is down."""
        h = self.hole()
        if h is None:
            return None
        playing = [p for p in (self.playoff or self.players)
                   if p in self.balls and not self.balls[p].done()]
        if not playing:
            return None
        order = {p: i for i, p in enumerate(self.players)}
        if all(self.balls[p].strokes == 0 for p in playing):
            last = self.history[-1] if self.history else None
            card = (last or {}).get("card") or {}
            return min(playing, key=lambda p: (card.get(p, 99), order[p]))
        # Farthest from the hole - as the crow flies, along and across
        # both. Along alone had a ball pin-high on the collar, fifteen
        # yards to the side, counted as nearer than one three yards short
        # on the green, and its owner watching the other putt.
        def from_hole(p):
            b = self.balls[p]
            return ((h["yards"] - b.at) ** 2 + (b.off or 0) ** 2) ** 0.5
        return max(playing, key=lambda p: (from_hole(p), -order[p]))

    def _stroke(self, h, p, ball, answer):
        """One player's stroke with one answer: where the ball went, in
        words, and the ball moved."""
        a = answer or {}
        self._who = p
        played_from = ball.lie
        # Where the ball was, kept for a mulligan: the stroke undone, a
        # fresh ball from the same spot.
        self.before[p] = {"hole": h["n"], "at": ball.at, "off": ball.off, "lie": ball.lie, "strokes": ball.strokes,
                          "holed": ball.holed, "picked_up": ball.picked_up, "log": len(ball.log),
                          "aim": self.aims.get(p)}
        # The swing's timing seeds this stroke's draw - see CLUB_SPREAD.
        try:
            ms = int(a.get("ms")) if a.get("ms") is not None else None
        except (TypeError, ValueError):
            ms = None
        self.swing = random.Random(ms) if ms is not None else self.rng
        ball.last_aim = self.aim(p)       # the mark this stroke is played at, kept beside the result
        club = a.get("club") or self.default_club(p)
        if club not in self.clubs_for(p):
            club = self.default_club(p)
        self._lucky = p in self.luck
        self.luck.discard(p)              # spent on this stroke, whichever way it goes
        # The golfer's own hand: the meter's stop, and the shape and spin set
        # up before the question. Anything missing or unreadable is the shot
        # as the game used to play it.
        self._meter = _unit(a.get("meter"), 0.0, 1.0)
        self._shape = _unit(a.get("shape"), -1.0, 1.0) or 0.0
        self._spin = _unit(a.get("spin"), 0.0, 1.0)
        self._meter_off = None
        self._frac = None
        self._meter_need = self._strike = None
        qid = a.get("question_id")
        if qid:
            if a.get("correct"):
                if qid in self.missed:
                    self.missed.remove(qid)     # learned, then
            elif qid not in self.missed:
                self.missed.append(qid)
        if a.get("correct"):
            self.streak[p] = self.streak.get(p, 0) + 1
            adept = (bool(qid) and self.hardness.get(qid, 0.0) >= ADEPT_HARDNESS) \
                or self.streak[p] >= ADEPT_STREAK or bool(a.get("adept"))
            shot = self._fair(h, ball, club, adept=adept)
        else:
            self.streak[p] = 0
            shot = self._foul(h, ball, club)
        if self._lucky:
            shot["luck"] = True
        if self._meter is not None:
            # For the screens: where the meter was stopped, and how far
            # outside the sweet zone - nought is dead on.
            shot["meter"] = round(self._meter, 4)
            shot["meter_off"] = self._meter_off
            # and against what: the notch, to the next decimal place, and
            # the strike in a word - for the screens to say back
            shot["meter_need"] = self._meter_need
            shot["strike"] = self._strike
            # Every swing, right answer or wrong - a foul ball was swung
            # too, and a log that wrote only the good ones could not tell a
            # swing that missed from a stroke that never had a meter.
            log.info("golf: %s swung %.3f with the %s, shape %+.2f, spin %s - %s: %s",
                     p, self._meter, club, self._shape,
                     "-" if self._spin is None else f"{self._spin:.2f}",
                     "right" if a.get("correct") else "wrong", shot.get("words", ""))
        flair = shot.get("flair")
        shot["call"] = ("A hole in one!" if shot.get("ace")
                        else self.rng.choice(FLAIR_CALLS[flair]) if flair in FLAIR_CALLS
                        else self.rng.choice(LEAK_CALLS) if shot.get("leak")
                        else self.rng.choice(CALLS.get(shot["kind"], ["That's a shot."])))
        if not ball.holed and ball.strokes >= h["par"] + PICK_UP_OVER:
            ball.picked_up = True
            ball.strokes = h["par"] + PICK_UP_OVER
            shot["words"] += f" - picked up, {score_name(ball.strokes, h['par'])}"
            shot["score"] = score_name(ball.strokes, h["par"])
        elif ball.holed and shot.get("tap_in"):
            # The tap-in is a stroke - a conceded putt counts, on any card -
            # and it is written as a line of its own so the strokes on the
            # card and the lines in the history are the same number. It
            # used to be folded into the putt's line, and a golfer who
            # counted the lines was one short and called it cheating.
            shot["also"] = f"tap-in - holed, {ball.strokes} for {score_name(ball.strokes, h['par'])}"
            shot["score"] = score_name(ball.strokes, h["par"])
        elif ball.holed:
            shot["words"] += f" - {ball.strokes} for {score_name(ball.strokes, h['par'])}"
            shot["score"] = score_name(ball.strokes, h["par"])
        shot.update(strokes=ball.strokes, at=ball.at, off=ball.off, lie=ball.lie, club=club,
                    done=ball.done(), holed=ball.holed, aim=ball.last_aim, **{"from": played_from})
        self.aims.pop(p, None)            # a mark is for one stroke
        self.before[p]["foul"] = not bool(a.get("correct"))
        ball.log.append(shot["words"])
        if shot.get("also"):
            ball.log.append(shot["also"])
        self.logs.setdefault(p, {})[h["n"]] = list(ball.log)
        return shot

    def grant_luck(self, player):
        """A little luck for this player's next stroke - see self.luck."""
        if player in self.balls:
            self.luck.add(player)

    def can_mulligan(self, player):
        """Whether this golfer may take a mulligan now: their last stroke
        was on this hole and was a foul ball, the hole is still being
        played, and they have not had one on this hole. Once a hole, the
        way a friendly game gives it."""
        h = self.hole()
        b = self.before.get(player)
        ball = self.balls.get(player)
        if h is None or b is None or ball is None or b.get("hole") != h["n"] or not b.get("foul"):
            return False
        if self.mulligans.get(player) == h["n"] or ball.done():
            return False
        return True

    def mulligan(self, player):
        """The foul ball taken back: the ball, the strokes and the mark as
        they were before it; the words say so on the card; the next
        stroke is a fresh question from the same spot. Returns the words,
        or None when there is no mulligan to be had."""
        if not self.can_mulligan(player):
            return None
        h = self.hole()
        b = self.before[player]
        ball = self.balls[player]
        ball.at, ball.off, ball.lie = b["at"], b["off"], b["lie"]
        ball.strokes, ball.holed, ball.picked_up = b["strokes"], b["holed"], b["picked_up"]
        del ball.log[b["log"]:]
        if b.get("aim"):
            self.aims[player] = dict(b["aim"])
        self.mulligans[player] = h["n"]
        b["foul"] = False
        where = "the tee" if ball.strokes == 0 else f"{int(round(abs(h['yards'] - ball.at)))} out"
        words = f"mulligan - a fresh ball from {where}"
        ball.log.append(words)
        self.logs.setdefault(player, {})[h["n"]] = list(ball.log)
        # the history keeps the foul ball's row, with the mulligan written on it
        for row in reversed(self.history):
            if row.get("hole") == h["n"] and player in (row.get("shots") or {}):
                row["shots"][player]["mulligan"] = words
                break
        return words

    def _after(self, h, shots):
        """The hole's state after some strokes; the next hole if it is done."""
        hole_done = all(b.done() for b in self.balls.values())
        row = {"hole": h["n"], "par": h["par"], "shots": shots, "hole_done": hole_done,
               "wind_mph": self.day.wind_mph}
        if hole_done:
            for p, b in self.balls.items():
                self.cards[p][h["n"]] = b.strokes
            row["card"] = {p: b.strokes for p, b in self.balls.items()}
            self._next_hole()
            row["round_over"] = self.over()
            row["winner"] = self._winner
        self.history.append(row)
        return row

    def play_one(self, player, answer):
        """One stroke, by the player who is away: `answer` is
        {"correct", "club"}, or None for a player who never played the
        shot - a foul ball. Returns the shot in words, and the hole's state
        after it. The way a round is played."""
        h = self.hole()
        if h is None or self.over():
            return {"error": "the round is over"}
        ball = self.balls.get(player)
        if ball is None or ball.done():
            return {"error": "not on this hole"}
        shot = self._stroke(h, player, ball, answer)
        return self._after(h, {player: shot})

    def play(self, answers):
        """Everybody's strokes at once: `answers` is {player: {"correct",
        "club"}}, a player not in it plays a foul ball. Returns every shot
        in words, and the hole's state after them. The rules tests use it;
        the room plays one at a time, see play_one."""
        h = self.hole()
        if h is None or self.over():
            return {"error": "the round is over"}
        shots = {}
        for p, ball in self.balls.items():
            if ball.done():
                continue
            shots[p] = self._stroke(h, p, ball, answers.get(p))
        return self._after(h, shots)

    def add_player(self, player):
        """Somebody arriving mid-round arranges a tee time: if the group is
        still on the tee they join it now; otherwise they join at the next
        tee, and watch this hole with the group. No card for the holes
        before. In a playoff they watch."""
        if player in self.players or player in self.tee_times:
            return
        h = self.hole()
        on_the_tee = (h is not None and not self.playoff
                      and all(b.strokes == 0 for b in self.balls.values()))
        if on_the_tee:
            self.players.append(player)
            self.cards[player] = {}
            self.balls[player] = Ball()
            return
        if self.playoff or h is None:
            self.players.append(player)      # watching; there is no tee to join at
            self.cards[player] = {}
            return
        self.tee_times.append(player)

    def has_tee_time(self, player):
        return player in self.tee_times

    def drop(self, player):
        """Somebody left: their ball is picked up, the round goes on without
        them, and the hole moves on if theirs was the last ball on it."""
        if player in self.tee_times:
            self.tee_times.remove(player)
            return None
        if player not in self.players:
            return None
        self.players.remove(player)
        self.cards.pop(player, None)
        self.playoff = [p for p in self.playoff if p != player]
        self.balls.pop(player, None)
        h = self.hole()
        if h is not None and self.balls and all(b.done() for b in self.balls.values()):
            return self._after(h, {})
        if self.playoff and len(self.playoff) == 1:
            self._winner = self.playoff[0]
            self.playoff = []
        return None

    def _next_hole(self):
        if self.playoff:
            # Sudden death: a hole that separates them ends it.
            scores = {p: self.balls[p].strokes for p in self.playoff}
            best = min(scores.values())
            still = [p for p in self.playoff if scores[p] == best]
            self.playoff_holes += 1
            if len(still) == 1:
                self._winner = still[0]
                self.playoff = []
                return
            self.playoff = still
            self._tee_off_playoff()
            return
        self.hole_index += 1
        if self.hole() is None:
            board = self.leaderboard()
            if not board:
                return
            top = board[0]["net"]
            tied = [r["player"] for r in board if r["net"] == top]
            if len(tied) == 1:
                self._winner = tied[0]
            else:
                self.playoff = tied
                self._tee_off_playoff()
        else:
            self._tee_off()

    def _tee_off_playoff(self):
        """A playoff plays on from the next hole of the course, round again."""
        played = set(self.holes)
        candidates = [h["n"] for h in self.course["holes"] if h["n"] not in played] or \
                     [h["n"] for h in self.course["holes"]]
        n = candidates[(self.playoff_holes) % len(candidates)]
        self.holes.append(n)
        self.hole_index = len(self.holes) - 1
        self._tee_off()

    # ------------------------------------------------------------ questions
    # Which question the room asks is the room's business - it has the pool
    # and the unit's log. This keeps the thread: the area a hole is on, what
    # has been asked, what was missed, and what the lie calls for.

    def note_asked(self, question_id):
        self.asked[question_id] = self.asked.get(question_id, 0) + 1

    def pick_section(self, by_section):
        """`by_section` is {section: [question ids not yet asked this
        round]}. This hole's section while it has any left; else one not
        yet played this round, at random; else any with some left; else
        None - every question has been asked once."""
        live = {sec: ids for sec, ids in by_section.items() if ids}
        if self.hole_section in live:
            return self.hole_section
        fresh = [sec for sec in live if sec not in self.sections_used]
        pick = (self.rng.choice(sorted(fresh)) if fresh
                else self.rng.choice(sorted(live)) if live else None)
        if pick is not None:
            self.hole_section = pick
            self.sections_used.append(pick)
        return pick

    def choose(self, candidates, player, seen=None):
        """One of `candidates` for this player's stroke.

        Questions nobody on this unit has met come first, the way the
        tournament draws - a group that plays every Thursday should not
        meet the same forty questions every Thursday. Then, where the pool
        has measured hardness, the draw leans toward what the lie calls
        for: nearer the wanted hardness is likelier, but every question can
        come. It used to take the three nearest and pick one of those,
        which put the same three up on every first fairway stroke of every
        round and never showed a section's easy or hard questions at all."""
        ids = list(candidates)
        if not ids:
            return None
        if seen:
            fresh = [q for q in ids if q not in seen]
            if fresh:
                ids = fresh
        ranked = [q for q in ids if q in self.hardness]
        if len(ranked) < 3:
            return self.rng.choice(ids)
        ball = self.balls.get(player)
        want = LIE_HARDNESS.get(ball.lie if ball else "fairway", 0.5)
        lo, hi = min(self.hardness[q] for q in ranked), max(self.hardness[q] for q in ranked)
        span = (hi - lo) or 1.0
        weights = [math.exp(-(((self.hardness[q] - lo) / span - want) / CHOOSE_WIDTH) ** 2 / 2) for q in ranked]
        return self.rng.choices(ranked, weights=weights)[0]

    def draw(self, by_section, all_ids, player, seen=None):
        """The question for this stroke, from the pool as the room presents
        it: `by_section` every question by section, `all_ids` every
        question, `seen` the questions anybody on this unit has met. One
        area per hole until it runs dry; every question once, the unmet
        first; then the misses, once more each - on purpose, since a
        question missed is one to meet again; then by hardness against
        the lie."""
        left = {sec: [q for q in ids if q not in self.asked] for sec, ids in by_section.items()}
        section = self.pick_section(left)
        if section is not None:
            return self.choose(left[section], player, seen), section
        again = [q for q in self.missed if self.asked.get(q, 0) < 2]
        if again:
            return again[0], None
        fewest = min(self.asked.get(q, 0) for q in all_ids) if all_ids else 0
        return self.choose([q for q in all_ids if self.asked.get(q, 0) == fewest], player, seen), None

    # ---------------------------------------------------------------- views

    def par_so_far(self, player):
        return sum(next(h["par"] for h in self.course["holes"] if h["n"] == n)
                   for n in self.cards[player] if n in self.round_holes)

    def leaderboard(self):
        """Everybody, best first: gross, strokes given, net, and to par -
        over the round's holes; a playoff decides, it does not count."""
        rows = []
        for p in self.players:
            on_card = {n: s for n, s in self.cards[p].items() if n in self.round_holes}
            gross = sum(on_card.values())
            given = int(self.handicaps.get(p, 0))
            played = len(on_card)
            rows.append({"player": p, "gross": gross, "given": given, "net": gross - given,
                         "holes": played, "to_par": gross - given - self.par_so_far(p),
                         # the card itself: strokes by hole, for a scorecard
                         "card": {str(n): s for n, s in on_card.items()}})
        rows.sort(key=lambda r: (r["net"], r["gross"]))
        for i, r in enumerate(rows, start=1):
            r["place"] = i
        return rows

    def as_dict(self):
        h = self.hole()
        return {
            "course": self.course["id"], "course_name": self.course["name"],
            "hole": h["n"] if h else None, "par": h["par"] if h else None,
            "yards": h["yards"] if h else None, "hole_name": (h.get("name") or "") if h else "",
            # the wind along the hole from the tee; each ball has its own below
            "hole_wind": self.wind_words(h) if h else None, "wind_mph": self.day.wind_mph,
            "wind_from_deg": round(self.day.wind_deg),
            "day": self.day.state(), "ground_words": self.day.ground_words,
            "holes_played": self.hole_index, "holes": len(self.holes),
            "slope": self.slope(h) if h else None,
            "balls": {p: {"at": b.at, "off": b.off, "lie": b.lie, "strokes": b.strokes, "holed": b.holed,
                          # How far there is to play, not how far short it is:
                          # a ball past the pin has yards to go like any other,
                          # and read signed it showed as a negative, or as the
                          # nothing that a ball filed at the pin came to.
                          "picked_up": b.picked_up, "left": int(round(abs(h["yards"] - b.at))) if h else 0,
                          "feet": (int(round(((b.at - h["yards"]) ** 2 + b.off ** 2) ** 0.5 * 3)) if h and b.lie in ("green", "fringe") else None),
                          # zoomed to the green on the map: this stroke's own
                          # choice, else whether the green is the target
                          "approaching": self.zoomed(p),
                          "reaches_green": self.approaching(p),
                          # the wind on this ball's next shot, along its own line
                          "wind": self.wind_words(h, p) if h else None,
                          "wind_hour": self.wind_clock(h, player=p) if h else None,
                          "aim": self.aim(p), "last_aim": b.last_aim,
                          "clubs": self.clubs_for(p), "default_club": self.default_club(p),
                          # what each club gets from here today, for the picker
                          "club_yards": self.club_yards(p),
                          "can_mulligan": self.can_mulligan(p),
                          "luck": p in self.luck,
                          "log": list(b.log), "ahead": self.ahead(p)}
                      for p, b in self.balls.items()},
            # every stroke of every hole, in words, by player: the history a
            # name on the card opens, so a score can always be counted
            "logs": {p: {str(n): lines for n, lines in holes.items()} for p, holes in self.logs.items()},
            "leaderboard": self.leaderboard(),
            # the round's holes with their pars, in order: the scorecard's top rows
            "round_holes": [{"n": n, "par": next(x["par"] for x in self.course["holes"] if x["n"] == n)}
                            for n in self.round_holes],
            "playoff": list(self.playoff), "handicaps": bool(self.handicaps),
            "away": self.away(), "hole_section": self.hole_section,
            "tee_times": list(self.tee_times),
            "asked": sum(self.asked.values()), "missed": len(self.missed),
            "winner": self._winner, "over": self.over(),
            "club_names": dict(CLUB_NAMES), "club_labels": dict(CLUB_LABELS),
        }
