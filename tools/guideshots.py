#!/usr/bin/env python3
"""Figures for the User's Guide, taken from the running program.

    python3 tools/guideshots.py             # every figure
    python3 tools/guideshots.py cw          # one chapter's
    python3 tools/guideshots.py --list      # what there is

The guide is eighteen thousand words, and the chapters a newcomer needs most
used to be the thinnest of all: CW was fourteen hundred words with no
subheadings and one screenshot at the very bottom, which is the same thing
as none. It is sectioned and illustrated now, and it was this that made
that cheap enough to do.

Part of the reason it was bare is that every picture was taken by hand.
A figure that costs an afternoon is a figure nobody adds, and one taken once
goes quietly out of date as the program moves under it. So they are taken
from the program instead, by this, and can be taken again after any change.

Two things matter about the result. A figure is cropped to the thing being
explained rather than being a picture of a whole window with the thing
somewhere inside it - that is what `where` is for. And the state is set up
first, so the figure shows a session in progress or a record with some
history on it, rather than an empty page on a unit nobody has used.
"""
import argparse
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

SHOTS = ROOT / "docs" / "screenshots" / "guide"

# Which profile the figures are taken as. The first one, unless told
# otherwise: a unit with several sends an unidentified browser to /who.
USER = int(os.environ.get("GUIDESHOT_USER") or 1)
# A figure marked "qth" - the reach map, band conditions, the Lab's hop -
# shows a station that has one, and the first profile need not.
REACH_USER = int(os.environ.get("GUIDESHOT_REACH_USER") or 2)


# The station clock has drawn its map and fitted its panels.
# The words on the clock's screens stay whole in a figure: on the clock they
# give way to their vital lines after eight seconds, and a figure taken past
# that, or in the second they fade, would show whichever it caught.
CLOCK_DRAWN = ("for (let i = 0; i < 60 && !(window.ckFitted && document.querySelector('#ck-bands .ck-band'));"
               " i++) await new Promise(r => setTimeout(r, 250)); ckWordsUntil = Infinity; drawScreen();"
               " await new Promise(r => setTimeout(r, 1500))")
# The figures are taken from /clock as a page of its own, which is how the
# Station clock button opens it, with the bar on the map. All but one show
# it as a screen saver does, laid over a page - the same clock, without the
# bar - and clock-button shows the bar.
CLOCK_READY = CLOCK_DRAWN + "; document.getElementById('ck-ctl').hidden = true"

# Each figure: where it goes, which page, what to do to
# the page first. `setup` is JavaScript run before the shot, for the state a
# picture needs - a lesson opened, a panel unfolded, an answer typed.
FIGURES = [
    # -- CW: the chapter with the most words in it.
    # The CW page keeps each mode in a pane and hides the rest, so the figure
    # presses the button first - the same press a person makes, rather than
    # reaching for a function the page does not put in global scope. A hidden
    # panel measures zero, and this tool reports it missing rather than
    # writing out a blank picture.
    # The mode is still called `today` in the markup; the button it draws says
    # Next session, which is the word the guide uses.
    {"name": "cw-today", "chapter": "cw", "url": "/cw",
     "where": "#cw-today", "settle": 3.0,
     "setup": "document.querySelector('#cw-modes [data-mode=today]').click()",
     "why": "The session the record has decided on, with its clock and its parts."},
    {"name": "cw-chart", "chapter": "cw", "url": "/cw",
     "where": "#cw-chart", "settle": 3.0,
     "setup": "document.querySelector('#cw-modes [data-mode=chart]').click()",
     "why": "The whole code as a wall chart, which is what a learner looks at."},
    {"name": "cw-learn", "chapter": "cw", "url": "/cw",
     "where": "#cw-learn", "settle": 3.0,
     "setup": "document.querySelector('#cw-modes [data-mode=learn]').click()",
     "why": "Meeting a character: the shape drawn as it sounds, then its name."},
    {"name": "cw-qualify", "chapter": "cw", "url": "/cw",
     "where": "#cw-qualify", "settle": 3.0,
     "setup": "document.querySelector('#cw-modes [data-mode=qualify]').click();"
              " document.getElementById('cw-q-wpm').value = 25;"
              " document.getElementById('cw-q-wpm').dispatchEvent(new Event('input'))",
     "why": "The qualifying run, and what the speed you name actually means."},
    {"name": "cw-rating", "chapter": "cw", "url": "/cw",
     "where": "#cw-rating", "settle": 3.0,
     "setup": "document.querySelector('#cw-modes [data-mode=rating]').click()",
     "why": "The two numbers that move - the speed copied and the speed sent."},
    # -- The band plan: privileges, which is the other wall of prose.
    # (The band's strip is a drawn figure now - tools/guidefigures.py, band-strip.)
    # -- Studying: the drill, and what an explanation looks like.
    {"name": "study-explain", "chapter": "study", "url": "/study/tech2026",
     "where": ".panel", "settle": 3.0,
     "why": "A question with its explanation open, which is the whole of the drill."},
    # -- The Library: the card catalogue, every book on the table or the
    # shelf. Take it on a unit with at least one book on each - the
    # operator's own manuals are in this picture, so a scratch ELMER_STATE
    # is the place to take it.
    # -- Band conditions and the Lab: cropped to what the guide talks about,
    # where they used to be the whole window.
    {"name": "propagation", "chapter": "propagation", "url": "/propagation", "qth": True,
     "region": ["#p-verdict", "#p-stats", "#p-stats + .grid"], "settle": 5.0,
     "why": "The verdict, the numbers and the wall chart."},
    {"name": "lab", "chapter": "lab", "url": "/lab", "qth": True,
     "where": "#pane-skip", "settle": 4.0,
     "why": "The ionospheric hop: the layer, the rays that come back and the skip zone."},
    # -- The reach map. Needs a profile with a QTH; GUIDESHOT_REACH_USER
    # says which (the default is 2, the bench unit's). The parks on it are
    # the real POTA feed, sampled when the server starts - see serve().
    {"name": "reach", "chapter": "bandplan", "url": "/bandplan#20m", "qth": True,
     "region": ["#bp-reach > div:first-child", "#bp-reach-stage", "#bp-spots-line"], "settle": 3.0,
     "setup": "for (let i = 0; i < 90 && !(window.bpReachFor && !bpReachFor.spots_only && bpPlace); i++)"
              " await new Promise(r => setTimeout(r, 500)); await new Promise(r => setTimeout(r, 2500))",
     "why": "Where 20 m reaches from here, now, with the parks on the air."},
    {"name": "reach-6m", "chapter": "bandplan", "url": "/bandplan#6m", "qth": True,
     "region": ["#bp-reach > div:first-child", "#bp-reach-stage", "#bp-reach-spotsonly"], "settle": 3.0,
     "setup": "for (let i = 0; i < 60 && !(window.bpReachFor && bpReachFor.spots_only && bpPlace); i++)"
              " await new Promise(r => setTimeout(r, 500)); await new Promise(r => setTimeout(r, 2500))",
     "why": "6 m: the map with no forecast, the spots and why."},
    # -- Tools: the VNA's two charts, the calibration drill half done, and
    # the terminator's calculator.
    {"name": "tools-vna", "chapter": "tools", "url": "/tools", "where": "#gs-vna", "settle": 3.0,
     "setup": "for (let i = 0; i < 20 && !window.vnLast; i++) await new Promise(r => setTimeout(r, 300));"
              " document.getElementById('vn-chart').parentElement.id = 'gs-vna'",
     "why": "The SWR chart and the Smith chart of the same sweep, side by side."},
    {"name": "tools-calibrate", "chapter": "tools", "url": "/tools", "where": "#gs-cal", "settle": 2.0,
     "setup": "vnCtlEnable(true); vnCalMarks({has: false, measured: ['open', 'short']});"
              " document.querySelector('[data-vna=cal-step][data-value=open]').parentElement.id = 'gs-cal'",
     "why": "A V2 calibration in progress: OPEN and SHORT measured, LOAD and DONE to go."},
    {"name": "tools-terminator", "chapter": "tools", "url": "/tools", "where": "#gs-term", "settle": 2.0,
     "setup": "document.querySelector('[data-tab=meter]').click();"
              " document.getElementById('bt-out').closest('.bench-card').querySelector('.bench-calc').id = 'gs-term'",
     "why": "The terminator calculator: banks of identical resistors for 600 ohms at 100 W."},
    # -- Parks and summits: who is on the air now, from the real feed.
    {"name": "pota-onair", "chapter": "activations", "url": "/activations", "where": "#ac-live", "settle": 3.0,
     "setup": "for (let i = 0; i < 20 && !document.querySelector('#ac-live-bands a, #ac-live-bands span');"
              " i++) await new Promise(r => setTimeout(r, 300))",
     "why": "On the air now: the parks being activated, by band, each a way into the map."},
    # -- The log and a day out. The operator's own unit may have neither, and
    # a figure must not write contacts into somebody's real log to get one,
    # so these are taken from a throwaway state seeded by seed_field() below.
    {"name": "log-activation", "chapter": "activations", "url": "/logbook", "where": "#lb-act",
     "settle": 2.5, "seed": "field",
     "why": "An activation under way: the count in its UTC day, a duplicate, a park-to-park, and a spot."},
    {"name": "log-contacts", "chapter": "activations", "url": "/logbook", "where": "#lb-list",
     "settle": 2.5, "seed": "field",
     "why": "The contacts, newest first, the duplicate struck through and not counted."},
    {"name": "log-start", "chapter": "activations", "url": "/logbook", "where": "#lb-act",
     "settle": 2.5, "seed": "log-home",
     "setup": "localStorage.removeItem('elmer.logbook.program'); lbRenderAct()",
     "why": "Nothing open: None offered first, with a label in place of a park, and nothing to start at home."},
    {"name": "log-worked", "chapter": "activations", "url": "/logbook", "where": "#lb-worked-panel",
     "settle": 2.5, "seed": "log-home",
     "why": "What the log has worked: stations, states lit among the fifty, grid squares and a park hunted."},
    {"name": "outing", "chapter": "activations", "url": "/activations", "where": "#ot", "settle": 3.0,
     "seed": "field",
     "why": "A day out: two parks, each with its leg, its light, its bands and its weather."},
    {"name": "library", "chapter": "library", "url": "/library",
     "where": "#lib-catalogue", "settle": 4.0,
     "why": "The card catalogue: every book, where it is, and whether it may be taken away."},
    # -- The station clock, each from a throwaway unit of its own (seed_clock
    # below), because each is a different setting: as it comes, with local
    # time large and the moon for EME, in night vision, and with its readings
    # stopped. The sky and the parks are the real ones, read as it is taken.
    {"name": "clock", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0, "seed": "clock",
     "setup": CLOCK_READY,
     "why": "The station clock as it comes: UTC large, the gray line, the bands, the sky and the rest."},
    {"name": "clock-counts", "chapter": "clock", "url": "/clock", "where": "#ck-bands", "settle": 6.0,
     "seed": "clock-counts", "setup": CLOCK_READY,
     "why": "Spots per band: what WSJT-X heard here in each band's color, and the parks in theirs."},
    {"name": "clock-eme", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-eme", "setup": CLOCK_READY,
     "why": "Local time large, and the moon for EME: its footprint, its panel and a sked partner."},
    {"name": "clock-night", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-night", "setup": CLOCK_READY,
     "why": "Night vision: the whole clock in shades of red."},
    # Against burn-in: the clock as it is in an odd hour, mirrored.
    {"name": "clock-mirrored", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-mirrored", "setup": CLOCK_READY + "; ckTouched = 0;"
     " ckShift(Math.floor(Date.now() / 7200000) * 7200000 + 3600000); await new Promise(r => setTimeout(r, 800))",
     "why": "Against burn-in: in an odd hour the clock is mirrored, the panels on the left and the clocks turned round."},
    # The screens that take the map's place in turn, each forced on and
    # photographed in the map's own place.
    {"name": "clock-moon", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-moon", "setup": CLOCK_READY + "; ckShow('moon');"
     " for (let i = 0; i < 40 && !window.ckMoonImg; i++) await new Promise(r => setTimeout(r, 250));"
     " ckShow('moon'); await new Promise(r => setTimeout(r, 800))",
     "why": "The moon as it looks from here, with its phase, rise and set, and the next full and new moon."},
    {"name": "clock-sky", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY + "; ckShow('sky');"
     " for (let i = 0; i < 40 && !document.getElementById('ck-canvas').getAttribute('aria-label').startsWith('The sky');"
     " i++) await new Promise(r => setTimeout(r, 250)); await new Promise(r => setTimeout(r, 500))",
     "why": "The night sky over the QTH: the navigational stars, the planets, three for a fix and the star-sight times."},
    {"name": "clock-drap", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-drap", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 40 && !(typeof ckDrap !== 'undefined' && ckDrap); i++) await new Promise(r => setTimeout(r, 250));"
     " ckShow('drap'); await new Promise(r => setTimeout(r, 800))",
     "why": "HF absorption, NOAA's D-RAP, with an example flare: the bands lost at the QTH and the scale."},
    # Opened by the button: the next screen in the turn chosen, so held, with
    # the bar lit for it - whichever screens the sky has when it is taken.
    {"name": "clock-button", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_DRAWN + "; if (ckScreens().length > 1) ckStep(1); else ckHold();"
     " await new Promise(r => setTimeout(r, 1500))",
     "why": "Opened by the Station clock button: the bar on the map to step between its screens, hold one, and go back."},
    # The weather: real radar, lightning and warnings over Phoenix, all taken
    # together the night of 2026-12-01 (seed below).
    {"name": "clock-radar", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-radar", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 60 && !(ckRadarImg && ckWarn && ckRegionalMaps && ckRegionalMaps.relief"
     " && ckRegionalMaps.states && ckRegionalMaps.counties && ckRegionalMaps.countries"
     " && ckRegionalMaps.land && ckRegionalMaps.water && ckRegionalMaps.alertAreas); i++) await new Promise(r => setTimeout(r, 250));"
     " for (let i = 0; i < 40 && !ckLightning; i++) await new Promise(r => setTimeout(r, 250));"
     " ckShow('radar'); await new Promise(r => setTimeout(r, 800))",
     "why": "Radar and lightning round the QTH from NOAA nowCOAST, and the warnings its NOAA Weather Radio would sound, in the sky panel."},
    # An earthquake far off and one shaking the QTH: the 2019 Ridgecrest M7.1,
    # replayed half an hour old from the USGS's own data (seed below), seen
    # from Minnesota and from Ridgecrest.
    {"name": "clock-quake", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-quake", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 80 && !(ckQuakes && ckQuakes.far && ckQuakes.far.length && ckQuakes.far[0].contours"
     " && ckQuakes.far[0].band && ckFarReach[ckQuakes.far[0].band]); i++) { if (i % 8 === 7) await loadQuakes(); await new Promise(r => setTimeout(r, 250)); }"
     " ckShow('quake'); await new Promise(r => setTimeout(r, 800))",
     "why": "An earthquake far off that a station could help with: where it struck, and the reach of the band that carries the path from here now."},
    {"name": "clock-quake-near", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-quake-near", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 80 && !(ckQuakes && ckQuakes.near && ckQuakes.near.contours && ckRegionalMaps"
     " && ckRegionalMaps.relief && ckRegionalMaps.states && ckRegionalMaps.water && ckRegionalMaps.land); i++)"
     " { if (i % 8 === 7) await loadQuakes(); await new Promise(r => setTimeout(r, 250)); }"
     " ckShow('quake'); await new Promise(r => setTimeout(r, 800))",
     "why": "An earthquake shaking the QTH: the USGS's shaking in rings, where it falls below felt, and the bands that reach past it."},
    {"name": "clock-volcano", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-volcano", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 80 && !(ckVolcano() && ckVolcano().band && ckFarReach[ckVolcano().band]); i++)"
     " { if (i % 8 === 7) await loadVolcanoes(); await new Promise(r => setTimeout(r, 250)); }"
     " ckShow('volcano'); await new Promise(r => setTimeout(r, 800))",
     "why": "A volcano the USGS raised to WATCH and ORANGE two hours ago: where it is, and the reach of the band that carries the path from here now."},
    {"name": "clock-clouds", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-clouds", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 60 && !(ckCloudImg && ckAurora && (!ckAurora.ok || ckAuroraImg)); i++)"
     " await new Promise(r => setTimeout(r, 250));"
     " ckShow('clouds'); await new Promise(r => setTimeout(r, 800))",
     "why": "The world's cloud from NOAA's global infrared mosaic, and NOAA's aurora forecast, on the clock's own map."},
    {"name": "clock-stale", "chapter": "clock", "url": "/clock", "region": ["#ck-head", "#ck-map"], "settle": 6.0,
     "seed": "clock-stale", "setup": CLOCK_READY,
     "why": "The strip that says the readings have stopped, and since when."},
    # The parts of the clock, one at a time, for the pictures on the Station
    # clock page (/clock/guide): each panel cropped out of the clock as it
    # comes, the map with nothing else on it, and NOAA's aurora on the map.
    {"name": "clock-head", "chapter": "clock", "url": "/clock", "where": "#ck-head", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY,
     "why": "The clocks: UTC large, local beside it, and the station over its QTH."},
    {"name": "clock-map", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY + "; ckHeld = true; ckShow('map'); await new Promise(r => setTimeout(r, 800))",
     "why": "The map: day and night, the gray line, the QTH, the sun and moon, the aurora line and the parks."},
    # The focal band's reach: 20 m, the band the example unit has picked.
    {"name": "clock-reach", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-reach", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 60 && !(typeof ckReach !== 'undefined' && ckReach && ckReach.ok); i++)"
     " await new Promise(r => setTimeout(r, 250));"
     " ckHeld = true; ckShow('reach'); await new Promise(r => setTimeout(r, 800))",
     "why": "Where the focal band reaches from here now, in its own color, on the clock's map."},
    # Large: the same reach across the screen under the clocks, the bar on it.
    {"name": "clock-large", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-reach", "setup": CLOCK_DRAWN + ";"
     " for (let i = 0; i < 60 && !(typeof ckReach !== 'undefined' && ckReach && ckReach.ok); i++)"
     " await new Promise(r => setTimeout(r, 250));"
     " ckLargeSet(true); ckHeld = true; ckShow('reach'); ckBar.key = null; ckBar();"
     " document.getElementById('ck-ctl').classList.remove('faded');"
     " await new Promise(r => setTimeout(r, 1200))",
     "why": "Large: the map across the screen under the clocks, the panels set aside, still turning or held."},
    {"name": "clock-skypanel", "chapter": "clock", "url": "/clock", "where": "#ck-sky", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY,
     "why": "The sky panel: the solar flux, sunspots, K and A, X-ray and solar wind."},
    {"name": "clock-sun", "chapter": "clock", "url": "/clock", "where": "#ck-sun", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY,
     "why": "The sun and the moon panel: rise and set, the gray line windows, the moon."},
    {"name": "clock-parks", "chapter": "clock", "url": "/clock", "where": "#ck-spots", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY,
     "why": "On the air at parks: the activators rated from here."},
    {"name": "clock-beacons", "chapter": "clock", "url": "/clock", "where": "#ck-beacons", "settle": 6.0,
     "seed": "clock", "setup": CLOCK_READY,
     "why": "The NCDXF beacons by the schedule."},
    {"name": "clock-alerts", "chapter": "clock", "url": "/clock", "where": "#ck", "settle": 6.0,
     "seed": "clock-alerts", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 80 && !(ckAlerts && ckAlerts.items && ckAlerts.items.length && ckAlerts.items[0].tier === 1"
     " && ckFitted && ckFitted[0] === 'ck-alerts'); i++)"
     " { if (i % 8 === 7) { await loadQuakes(); await loadAlerts(); } await new Promise(r => setTimeout(r, 250)); }",
     "why": "An alert here: the alerts panel red at the top of the column, the quake shaking the QTH first, with the bands past the shaking and where to listen."},
    {"name": "clock-alerts-far", "chapter": "clock", "url": "/clock", "where": "#ck-alerts", "settle": 6.0,
     "seed": "clock-alerts-far", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 80 && !(ckAlerts && ckAlerts.items && ckAlerts.items.some(x => x.kind === 'storm')"
     " && ckAlerts.items.some(x => x.kind === 'net') && ckAlerts.items.some(x => x.kind === 'gdacs')"
     " && ckFitted && ckFitted[0] === 'ck-alerts'); i++)"
     " { if (i % 8 === 7) { await loadQuakes(); await loadAlerts(); } await new Promise(r => setTimeout(r, 250)); }",
     "why": "Someone may need a station: a tsunami warning, a hurricane GDACS rates red, the IARU's notice and the Hurricane Watch Net active first, then the rest worth watching, each with the band that reaches it from here now and where to listen."},
    {"name": "clock-emepanel", "chapter": "clock", "url": "/clock", "where": "#ck-eme", "settle": 6.0,
     "seed": "clock-eme", "setup": CLOCK_READY,
     "why": "The moon for EME: where to point, the path, and a sked partner's window."},
    {"name": "clock-aurora", "chapter": "clock", "url": "/clock", "where": "#ck-map", "settle": 6.0,
     "seed": "clock-clouds", "setup": CLOCK_READY + ";"
     " for (let i = 0; i < 60 && !(ckAurora && (!ckAurora.ok || ckAuroraImg)); i++)"
     " await new Promise(r => setTimeout(r, 250));"
     " ckHeld = true; ckShow('map'); await new Promise(r => setTimeout(r, 800))",
     "why": "NOAA's aurora forecast as a green glow on the clock's map."},
    # The Station clock page itself, its head and first topics, taken last
    # of the clock's so the pictures on it are this run's.
    {"name": "clock-guide", "chapter": "clock", "url": "/clock/guide", "settle": 2.0, "seed": "clock",
     "region": [".cg-head", ".cg-contents", "#topic-clocks", "#topic-map"],
     "setup": "for (let i = 0; i < 40 && [...document.querySelectorAll('#topic-clocks img, #topic-map img')]"
              ".some(im => !im.complete); i++)"
              " await new Promise(r => setTimeout(r, 250))",
     "why": "The Station clock page: each part of the clock with its picture, what it is for, and its switch."},
    # -- Places by name, from a unit whose connection is off (seed_offline):
    # a town spelled wrong, read and said so; a park in a state not held.
    {"name": "out-readas", "chapter": "out", "url": "/out", "settle": 2.0, "seed": "offline",
     "region": ["#ro-path .panel > .spread", "#ro-path .panel > .warntext", "#ro-path .panel > p.small"],
     "setup": "document.getElementById('ro-to').value = 'Corpus Cristi, TX'; roPath();"
              " for (let i = 0; i < 60 && !document.querySelector('#ro-path .warntext'); i++)"
              " await new Promise(r => setTimeout(r, 250))",
     "why": "A town spelled wrong, read as the one ELMER holds, and said so."},
    {"name": "out-hold", "chapter": "out", "url": "/out", "where": "#ro-path", "settle": 2.0, "seed": "offline",
     "setup": "document.getElementById('ro-to').value = 'Goose Island State Park, TX'; roPath();"
              " for (let i = 0; i < 60 && !document.querySelector('[data-ro-hold]'); i++)"
              " await new Promise(r => setTimeout(r, 250))",
     "why": "A park in a state whose parks are not held: the offer to hold them."},
    {"name": "parks-states", "chapter": "activations", "url": "/activations", "region": ["#ac-states", "#ac-states + p"],
     "settle": 2.0, "seed": "parks",
     "setup": "for (let i = 0; i < 40 && !document.querySelector('[data-state-drop]'); i++)"
              " await new Promise(r => setTimeout(r, 250))",
     "why": "The states whose parks are held for finding by name, and one more to hold."},
    # -- Keeping ELMER healthy: the dashboard after an install that stopped.
    {"name": "install-stopped", "chapter": "health", "url": "/", "where": "#install-stopped", "settle": 2.0,
     "seed": "install",
     "setup": "for (let i = 0; i < 40 && !document.getElementById('install-stopped'); i++)"
              " await new Promise(r => setTimeout(r, 250))",
     "why": "Where the last install stopped, with Report this and Put away."},
]


def seed_field(state):
    """A unit with a day out planned and a park being activated, for the log's
    figures. Written into a throwaway state directory, never the operator's.
    The other stations are example calls; the parks are real references from
    the National Park Service list every unit carries."""
    code = r"""
import sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, %r)
from elmer import db, logbook, outing
conn = db.connect()
conn.execute("UPDATE profile SET callsign = 'K0DEMO', name = 'Demo' WHERE id = 1")
conn.commit()
s = db.get_profile(conn)["settings"]
s["location"] = {"lat": 46.6, "lon": -94.3, "grid": "EN26"}
db.save_settings(conn, s)
now = logbook.utc_now()
start = now - timedelta(minutes=55)
act = logbook.start(conn, "pota", "US-0690", "K0DEMO", "EL17hg", now=start)
for i, (c, f, m, sent, rcvd, ref) in enumerate([
        ("W1AW", 14285, "SSB", "59", "57", ""), ("N4XYZ", 14285, "SSB", "59", "55", ""),
        ("KB9ZZZ", 14285, "SSB", "57", "59", "US-4567"), ("N4XYZ", 14286, "SSB", "59", "59", ""),
        ("VE3AAA", 14062, "CW", "599", "579", ""), ("K5QRP", 14062, "CW", "559", "599", ""),
        ("W7FTE", 14074, "FT8", "-08", "-12", "")]):
    logbook.add(conn, {"call": c, "freq_khz": f, "mode": m, "rst_sent": sent, "rst_rcvd": rcvd,
                       "their_refs": ref, "utc": start + timedelta(minutes=6 * i + 3)})
day = (datetime.now().astimezone() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
outing.save(conn, {"stops": [{"ref": "US-0716", "at": day.isoformat(), "hours": 2},
                             {"ref": "US-0698", "at": (day + timedelta(hours=4)).isoformat(), "hours": 2.5}]})
p = outing.plan(conn)
p["weather"] = {"US-0716": {"temperature_f": 41, "wind_mph": 9, "wind_from": "NW",
                            "sky_text": "Partly Sunny", "rain_chance": 0.05}}
db.kv_set(conn, outing.KEY, p)
""" % str(ROOT)
    subprocess.run([sys.executable, "-c", code], env=dict(os.environ, ELMER_STATE=str(state)), check=True)


def seed_log_home(state):
    """A log kept at home and on a day away, for the Log page's own figures:
    contacts with their states and grid squares, a park hunted, and a Field
    Day session that has ended. Example calls, in a throwaway state."""
    code = r"""
import sys
from datetime import timedelta
sys.path.insert(0, %r)
from elmer import db, logbook
conn = db.connect()
conn.execute("UPDATE profile SET callsign = 'K0DEMO', name = 'Demo' WHERE id = 1")
conn.commit()
s = db.get_profile(conn)["settings"]
s["location"] = {"lat": 46.6, "lon": -94.3, "grid": "EN26"}
db.save_settings(conn, s)
now = logbook.utc_now()
fd = now - timedelta(days=9)
logbook.start(conn, "none", "", "K0DEMO/P", "EN36", note="Field Day", now=fd)
for i, (c, st, g) in enumerate([("W0AAA", "MN", "EN34"), ("K9BBB", "WI", "EN53"), ("N0CCC", "IA", "EN42"),
                                ("W5DDD", "TX", "EM12"), ("K6EEE", "CA", "CM87")]):
    logbook.add(conn, {"call": c, "band": "40m", "mode": "SSB", "their_state": st, "their_grid": g,
                       "utc": fd + timedelta(minutes=9 * i + 4)})
logbook.finish(conn, now=fd + timedelta(hours=3))
for i, (c, b, m, st, g, ref) in enumerate([
        ("W1AW", "20m", "CW", "CT", "FN31", ""), ("N4XYZ", "20m", "SSB", "FL", "EL96", ""),
        ("KB9ZZZ", "20m", "SSB", "IL", "EN52", "US-4567"), ("VE3AAA", "40m", "CW", "ON", "FN03", ""),
        ("W7FTE", "20m", "FT8", "WA", "CN87", ""), ("K0NET", "2m", "FM", "MN", "EN35", ""),
        ("N8OHO", "40m", "SSB", "OH", "EN80", ""), ("K2NYC", "20m", "SSB", "NY", "FN30", "")]):
    logbook.add(conn, {"call": c, "band": b, "mode": m, "their_state": st, "their_grid": g, "their_refs": ref,
                       "utc": now - timedelta(days=6 - i * 0.7)})
""" % str(ROOT)
    subprocess.run([sys.executable, "-c", code], env=dict(os.environ, ELMER_STATE=str(state)), check=True)


def _under_the_moon():
    """A QTH with the moon well up as the figure is taken. The moon's screen
    comes up only for a moon that is up or about to be, so the figure is
    taken from a station that has one - placed thirty-five degrees west of
    the point under the moon, where it stands about fifty-five degrees high
    in the east. It is named as an example; it is not anybody's station."""
    from datetime import datetime, timezone
    sys.path.insert(0, str(ROOT))
    from elmer import celestial, geocode
    moon = celestial.moon_position(datetime.now(timezone.utc))
    lat = max(-60.0, min(60.0, moon["dec"]))
    lon = ((-moon["gha"] - 35.0 + 180.0) % 360.0) - 180.0
    return {"location": {"lat": round(lat, 2), "lon": round(lon, 2), "grid": geocode.to_grid(lat, lon, 4),
                         "short": "Example QTH"}}


def _unit(state, settings=None, python=""):
    """A throwaway unit: an example station with a QTH and a contact today,
    these settings, and `python` run after - never the operator's own state."""
    code = r"""
import sys
sys.path.insert(0, %r)
from elmer import db, logbook
conn = db.connect()
conn.execute("UPDATE profile SET callsign = 'K0DEMO', name = 'Demo' WHERE id = 1")
conn.commit()
s = db.get_profile(conn)["settings"]
s["location"] = {"lat": 46.6, "lon": -94.3, "grid": "EN26", "short": "Example QTH"}
s["license_class"] = "General"
# The clock as it stands: not drifted or mirrored against burn-in, which a
# shot taken in an odd hour would otherwise be. A shot of it asks for it.
s["clock_shift"] = False
s.update(%r)
db.save_settings(conn, s)
# A morning's contacts in this UTC day, so a figure with the log in it shows
# a log rather than the empty space where one would be. Example calls.
from datetime import datetime, timedelta, timezone
now = datetime.now(timezone.utc)
day = now.replace(hour=0, minute=0, second=0, microsecond=0)
mins = max(10, int((now - day).total_seconds() // 60))
# A calibration run two days ago for this QTH, so the line under the bands
# reads as a calibrated unit's does. It holds no factors, so the forecast in
# the figure is the model's own, not a made-up correction.
from elmer import forecastlog
forecastlog.save_calibration({"made": (now - timedelta(days=2)).isoformat(), "days": 365, "stations": [],
                              "months": {now.strftime("%%m"): {}}, "lat": 46.6, "lon": -94.3}, merge=False)
for i, (c, f, m, sent, rcvd) in enumerate([
        ("W1AW", 14062, "CW", "599", "579"), ("K5QRP", 14060, "CW", "579", "599"),
        ("N4XYZ", 14285, "SSB", "59", "57"), ("VE3AAA", 7038, "CW", "599", "589"),
        ("KB9ZZZ", 14285, "SSB", "57", "59"), ("W7FTE", 14074, "FT8", "-08", "-12"),
        ("AA4BC", 21300, "SSB", "59", "55"), ("N0ACT", 10116, "CW", "559", "599")]):
    logbook.add(conn, {"call": c, "freq_khz": f, "mode": m, "rst_sent": sent, "rst_rcvd": rcvd,
                       "utc": day + timedelta(minutes=int(mins * (i + 1) / 9))})
%s
""" % (str(ROOT), settings or {}, python)
    subprocess.run([sys.executable, "-c", code], env=dict(os.environ, ELMER_STATE=str(state)), check=True)


# The readings stopped fifteen hours ago, the source not answering since:
# the sky is the real one, read now, and only its age is put back.
STALE = """
from datetime import datetime, timedelta, timezone
from elmer import propagation
_real = propagation.snapshot
def _stale(*a, **k):
    got = dict(_real(*a, **k))
    now = datetime.now(timezone.utc)
    got.update(stale=True, age_minutes=912, refreshing=False, fetched=(now - timedelta(minutes=912)).isoformat(),
               failing_since=(now - timedelta(minutes=900)).isoformat(), tried=(now - timedelta(minutes=3)).isoformat())
    return got
propagation.snapshot = _stale
"""
# A unit with its pictures from outside switched on asks NOAA for nothing
# in a figure: each picture a seed does not bring itself is simply not in
# hand, as it would be with the source not answering.
NOTHING_OUTSIDE = """
from elmer import clouds, cyclones, drap, gdacs, lightning, notices, nwr, ovation, quakes, radar, tsunamis, volcanoes, wxalerts
def _not_for_the_figure(*a, **k):
    raise OSError("not for the figure")
for _m, _f in ((clouds, "_get"), (drap, "_fetch"), (lightning, "_get"), (nwr, "_fetch"), (ovation, "_fetch"),
               (quakes, "_get"), (radar, "_get"), (volcanoes, "_get"), (wxalerts, "_fetch"), (tsunamis, "_get"),
               (cyclones, "_get"), (gdacs, "_get"), (notices, "_get")):
    setattr(_m, _f, _not_for_the_figure)
"""
# A flare, for the HF absorption screen: the sun is usually quiet, and a
# figure of a quiet sun is a figure of nothing. The real D-RAP table from the
# tests, with an example flare written in - 22 MHz under the sun as it is
# when the figure is taken, falling as cos(zenith)^0.75 to nothing at the
# terminator - and the X-ray line saying it is an example. NOAA is not asked.
# What a WSJT-X on the unit might have decoded in the last quarter hour on
# a winter afternoon, for the spots-per-band figure: example stations, of
# which the figure shows only how many on each band, never a call. The parks
# beside them are the real feed's, as in every clock figure.
HEARD_HERE = """
import time as _t
from elmer import wsjtx as _w
_L, _now = _w.listener(), _t.time()
_L.state["last_packet"] = _now
for _band, _n in (("40 m", 6), ("30 m", 3), ("20 m", 14), ("17 m", 4), ("15 m", 7), ("12 m", 2)):
    for _i in range(_n):
        _L.heard.stations[("EX%d%s" % (_i, _band), _band)] = {
            "call": "EX%d" % _i, "grid": "FN31", "lat": 41.5, "lon": -73.0, "snr": -10, "mhz": None,
            "band": _band, "mode": "FT8", "at": _now - 40 * _i}
"""

DRAP_FLARE = """
import math
from datetime import datetime, timezone
from pathlib import Path
from elmer import celestial, drap
def _example():
    sun = celestial.sun_position(datetime.now(timezone.utc))
    slat, slon = sun["dec"], ((-sun["gha"] + 180) % 360) - 180
    out = []
    for line in (Path(ROOT_DIR) / "tests" / "data" / "drap_quiet.txt").read_text(encoding="utf-8").splitlines():
        if "|" in line and not line.startswith("#"):
            head, _, cells = line.partition("|")
            lat, r, vals = float(head), math.radians, []
            for j in range(len(cells.split())):
                lon = -178 + 4 * j
                cz = (math.sin(r(lat)) * math.sin(r(slat)) + math.cos(r(lat)) * math.cos(r(slat)) * math.cos(r(lon - slon)))
                vals.append(22.0 * cz ** 0.75 if cz > 0 else 0.0)
            line = head + "|" + "".join("{:5.1f}".format(v) for v in vals)
        elif line.startswith("#  X-RAY Message"):
            line = "#  X-RAY Message : An example flare, for the guide's figure"
        out.append(line)
    return "\\n".join(out)
drap._fetch = _example
""".replace("ROOT_DIR", repr(str(ROOT)))
# The world's cloud: NOAA's real global infrared mosaic, as ELMER asks for
# it (tests/data/clouds_mosaic.jpg, with its time), and D-RAP's quiet file;
# and the aurora, NOAA's real OVATION forecast of the same night, under its
# own times - so a figure taken more than half an hour past 07:09Z on
# 2026-12-02 shows the rule of thumb instead, as a unit would.
# The cloud mosaic and NOAA's aurora forecast kept in the tests, both real,
# with their times moved to now - the mosaic two and a half hours behind, as
# NOAA makes it, and the forecast an hour ahead of its observation - so the
# figure shows what the screen shows on any day, not a day-old picture and a
# forecast gone by (which put the aurora back to the K index's line).
CLOUDS = """
import gzip, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from elmer import clouds, drap, ovation
_d = Path(ROOT_DIR) / "tests" / "data"
_now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
_stamp = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
_ov = json.loads(gzip.decompress((_d / "ovation_latest.json.gz").read_bytes()).decode())
_ov["Observation Time"], _ov["Forecast Time"] = _stamp(_now - timedelta(minutes=10)), _stamp(_now + timedelta(minutes=50))
ovation._fetch = lambda: json.dumps(_ov)
_made = _stamp(_now.replace(minute=0) - timedelta(hours=2))
clouds._get = lambda url, gzip_ok=False: (('<Dimension name="time" default="%s">' % _made).encode()
                                          if "GetCapabilities" in url else (_d / "clouds_mosaic.jpg").read_bytes())
drap._fetch = lambda: (_d / "drap_quiet.txt").read_text(encoding="utf-8")
""".replace("ROOT_DIR", repr(str(ROOT)))
# A storm over Phoenix, for the radar screen: a clear sky is a figure of
# nothing, and the weather where the example QTH is will be whatever it is.
# All real and taken together the night of 2026-12-01
# (tests/data/radar_arizona.json): NOAA nowCOAST's radar for the lower 48,
# kept as its south-western part (radar_arizona.png) and put back in its
# place in the whole picture; its lightning for the lower 48
# (lightning_conus.png); and the NWS's alerts for the counties of the
# Phoenix weather radio transmitter. Nothing is asked of NOAA: D-RAP is the
# quiet file from the tests, and the cloud the mosaic the cloud figure uses.
RADAR_ARIZONA = """
import io, json
from pathlib import Path
from PIL import Image
from elmer import drap, lightning, nwr, radar, wxalerts
_d = Path(ROOT_DIR) / "tests" / "data"
_meta = json.loads((_d / "radar_arizona.json").read_text(encoding="utf-8"))
_full = Image.new("RGBA", (4000, 2000), (0, 0, 0, 0))
_full.paste(Image.open(_d / "radar_arizona.png").convert("RGBA"), tuple(_meta["pixels"][:2]))
_buf = io.BytesIO()
_full.save(_buf, "PNG")
_png = _buf.getvalue()
# All moved to now by the same amount, so the figure is the storm as it was
# seen - the radar, its lightning and its warnings a minute apart, as taken -
# rather than a picture growing a day older with every retake, whose
# warnings had run out and so were no longer in it.
from datetime import datetime, timedelta, timezone
_iso = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
_delta = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=3) - _iso(_meta["radar_time"])
_moved = lambda s: (_iso(s) + _delta).strftime("%Y-%m-%dT%H:%M:%SZ")
_alerts = json.loads(json.dumps(_meta["alerts"]))
for _f in _alerts["features"]:
    for _k in ("sent", "effective", "onset", "expires", "ends"):
        if _f["properties"].get(_k):
            _f["properties"][_k] = (_iso(_f["properties"][_k]) + _delta).isoformat()
radar._get = lambda url, gzip_ok=False: (('<Dimension name="time" default="%s">' % _moved(_meta["radar_time"])).encode()
                                         if "GetCapabilities" in url else _png)
lightning._get = lambda url, gzip_ok=False: (('<Dimension name="time" default="%s">' % _moved(_meta["lightning_time"])).encode()
                                             if "GetCapabilities" in url else (_d / "lightning_conus.png").read_bytes())
wxalerts._fetch = lambda area: _alerts
""".replace("ROOT_DIR", repr(str(ROOT)))
# No connection to OpenStreetMap: what a unit holds is all it has.
OFFLINE = """
from elmer import geocode
def _gone(*a, **k):
    raise OSError("no connection, for the figure")
geocode._get = _gone
"""
# The last install stopped at the system packages, as Raspberry Pi OS's
# apt did over python3-sounddevice.
INSTALL = r'''
from elmer import installreport
installreport.LOG.write_text("Reading package lists...\nE: Unable to locate package python3-sounddevice\n")
installreport.record(False, "System packages needed", "sudo apt-get install -y python3-sounddevice", 100)
'''

# The 2019 Ridgecrest M7.1 (PAGER yellow), replayed as though it had struck
# half an hour before the figure: the USGS's real feed, details, ShakeMap
# grid and contours, from tests/data (tests/_quakes.py). Nothing is asked of
# the USGS.
QUAKE_RIDGECREST = """
import sys, time
sys.path.insert(0, %r)
import _quakes
from elmer import quakes
_quakes.stub(quakes, time.time())
""" % str(ROOT / "tests")

# The USGS's list of US volcanoes above normal, as it was on 2026-12-08
# (tests/_volcanoes.py), with Kilauea's raise to WATCH / ORANGE for episode
# 58 as though it had come two hours before the figure: Great Sitkin, at
# WATCH / ORANGE since July 2021, is a mark on the map and no line, as the
# clock leaves a level that has stood past its three days. Nothing is
# asked of the USGS.
VOLCANOES_LISTED = """
import sys, time
sys.path.insert(0, %r)
import _volcanoes
from elmer import volcanoes
_volcanoes.stub(volcanoes, time.time())
""" % str(ROOT / "tests")

# The tsunami centers and the cyclone centers, replayed (tests/_tsunamis.py):
# the night of the Rat Islands M7.5, 2026-11-30, as though NTWC's warning
# had come ten minutes ago; the NHC's file of 2025-10-27, with Hurricane
# Melissa at Category 5 and watches and warnings out; the WMO's storms in
# force on 2026-12-06. Nothing is asked of anybody.
TSUNAMI_AND_STORMS = """
import sys, time
sys.path.insert(0, %r)
import _tsunamis
from elmer import cyclones, tsunamis
_tsunamis.stub_tsunamis(tsunamis, time.time(), 600)
_tsunamis.stub_cyclones(cyclones)
""" % str(ROOT / "tests")

# GDACS and the amateur notices, replayed (tests/_gdacs_notices.py): GDACS's
# week of Melissa, moved to this week; IARU Region 1's emergency news, its
# newest post three hours old; the Hurricane Watch Net's page during
# Melissa, active. Nothing is asked of anybody.
GDACS_AND_NOTICES = """
import sys, time
sys.path.insert(0, %r)
import _gdacs_notices
from elmer import gdacs, notices
_gdacs_notices.stub_gdacs(gdacs, time.time(), "melissa")
_gdacs_notices.stub_notices(notices, time.time(), hwn="active")
""" % str(ROOT / "tests")

SEEDS = {
    "field": seed_field,
    "log-home": seed_log_home,
    "clock": lambda state: _unit(state),
    "clock-reach": lambda state: _unit(state, {"focus_band": "20 m", "clock_band": "20m"}),
    "clock-counts": lambda state: (_unit(state, {"clock_band_spots": True}), HEARD_HERE)[1],
    "clock-eme": lambda state: _unit(state, {"clock_eme": True, "clock_eme_partner": "JO62qm",
                                             "clock_local_first": True}),
    "clock-night": lambda state: _unit(state, {"clock_night": True}),
    "clock-mirrored": lambda state: _unit(state, {"clock_shift": True}),
    "clock-moon": lambda state: _unit(state, _under_the_moon()),
    "clock-drap": lambda state: (_unit(state, {"clock_fetch": True, "clock_drap": True}), NOTHING_OUTSIDE + DRAP_FLARE)[1],
    "clock-clouds": lambda state: (_unit(state, {"clock_fetch": True}), NOTHING_OUTSIDE + CLOUDS)[1],
    "clock-stale": lambda state: (_unit(state), STALE)[1],
    "clock-radar": lambda state: (_unit(state, {"clock_fetch": True, "location": {
        "lat": 33.45, "lon": -112.07, "grid": "DM33", "short": "Example QTH"}}), NOTHING_OUTSIDE + CLOUDS + RADAR_ARIZONA)[1],
    "clock-quake": lambda state: (_unit(state, {"clock_fetch": True}), NOTHING_OUTSIDE + CLOUDS + QUAKE_RIDGECREST)[1],
    "clock-quake-near": lambda state: (_unit(state, {"clock_fetch": True, "location": {
        "lat": 35.62, "lon": -117.67, "grid": "DM15", "short": "Example QTH"}}),
        NOTHING_OUTSIDE + CLOUDS + QUAKE_RIDGECREST)[1],
    "clock-alerts": lambda state: (_unit(state, {"clock_fetch": True, "location": {
        "lat": 35.62, "lon": -117.67, "grid": "DM15", "short": "Example QTH"}}),
        NOTHING_OUTSIDE + CLOUDS + QUAKE_RIDGECREST + VOLCANOES_LISTED)[1],
    "clock-alerts-far": lambda state: (_unit(state, {"clock_fetch": True}),
                                       NOTHING_OUTSIDE + CLOUDS + QUAKE_RIDGECREST + VOLCANOES_LISTED
                                       + TSUNAMI_AND_STORMS + GDACS_AND_NOTICES)[1],
    "clock-volcano": lambda state: (_unit(state, {"clock_fetch": True}), NOTHING_OUTSIDE + CLOUDS + VOLCANOES_LISTED)[1],
    "offline": lambda state: (_unit(state), OFFLINE)[1],
    # Two states' parks, held from POTA as a person would hold them.
    "parks": lambda state: _unit(state, python="from elmer import references\n"
                                               "references.hold_state('US-MN'); references.hold_state('US-TX')"),
    "install": lambda state: _unit(state, python=INSTALL),
}


def serve(port, state=None, extra=""):
    """ELMER, on a port of its own, with the operator's own state - or, for
    a seeded figure, a throwaway one, with `extra` run in the server first
    (a seed that needs the unit offline, or its readings stopped)."""
    env = dict(os.environ)
    if state is not None:
        env.update(ELMER_STATE=str(state), ELMER_ULS="off", ELMER_REGIONAL="off", ELMER_DROP_URL="",
                   ELMER_TOWERWITCH="")
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r)\n"
         "from elmer.app import app\n"
         # The parks in the figures are the real feed's, taken once here, as
         # the running unit takes it every twenty minutes - never made up.
         "from elmer import spotlog\n"
         "spotlog.sample()\n"
         "%s\n"
         "app.run(host='127.0.0.1', port=%d, threaded=True, use_reloader=False)"
         % (str(ROOT), extra, port)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(150):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1).close()
            return proc
        except Exception:
            time.sleep(0.2)
    proc.terminate()
    raise SystemExit("ELMER did not come up on port %d" % port)


def take(figure, port, browser):
    """One figure. Returns what happened, for the caller to print."""
    out = SHOTS / (figure["name"] + ".png")
    url = "http://127.0.0.1:%d%s" % (port, figure["url"])
    setup = figure.get("setup") or ""
    where = figure.get("where")
    if figure.get("region"):
        # Several elements cropped as one: a transparent box laid over all of
        # them, and the shutter cropped to the box. Nothing on the page moves.
        setup += ("; await new Promise(r => setTimeout(r, 300));"
                  " const gsEls = %r.map(q => document.querySelector(q)).filter(Boolean);"
                  " if (gsEls.length) { const rs = gsEls.map(e => e.getBoundingClientRect());"
                  " const box = document.createElement('div'); box.id = 'gs-region';"
                  " const t = Math.min(...rs.map(r => r.top)) + scrollY, l = Math.min(...rs.map(r => r.left)) + scrollX;"
                  " box.style.cssText = 'position:absolute;pointer-events:none;top:' + t + 'px;left:' + l +"
                  " 'px;width:' + (Math.max(...rs.map(r => r.right)) + scrollX - l) + 'px;height:' +"
                  " (Math.max(...rs.map(r => r.bottom)) + scrollY - t) + 'px';"
                  " document.body.appendChild(box); }") % (figure["region"],)
        where = "#gs-region"
    # The setup runs, then the page is given a moment to settle into it before
    # the shutter. Returning the selector's own size tells us whether there was
    # anything there to photograph.
    # Where it actually landed is reported too: a unit with more than one
    # profile sends a browser with no cookie to /who, and every figure then
    # quietly photographs the wrong page. Better to say so.
    js = ("(async () => { if (location.pathname.indexOf('/who') === 0)"
          " return 'AT /who - this unit has more than one profile';"
          " %s; await new Promise(r => setTimeout(r, 900));"
          " const el = document.querySelector(%r);"
          " return el ? Math.round(el.getBoundingClientRect().width) : 0; })()"
          % (setup, where))
    try:
        width = browser.evaluate(url, js, width=1280, height=900,
                                 settle=figure.get("settle", 2.5),
                                 out=str(out), clip=where,
                                 # Say who we are, or a unit with two profiles
                                 # answers /who and the figure is of that.
                                 cookies={"elmer_user": str(REACH_USER if figure.get("qth") else USER)})
    except Exception as exc:
        return "failed  %-18s %s" % (figure["name"], exc)
    if isinstance(width, str):
        # The setup threw. Said in full, because the usual cause is that the
        # page moved and the figure is now asking for something that is gone.
        out.unlink(missing_ok=True)
        return "ERROR   %-18s %s" % (figure["name"], width[:120])
    if not width:
        # The shot was taken before the crop could be worked out, so there is a
        # picture of the whole window sitting there under a name that promises
        # a panel. Left behind, it goes in the guide and nobody notices until a
        # reader does. Take it away and say what happened.
        out.unlink(missing_ok=True)
        return ("MISSING %-18s nothing matched %s on %s - hidden, or the page "
                "has moved (no file written)"
                % (figure["name"], where, figure["url"]))
    size = out.stat().st_size if out.is_file() else 0
    return "ok      %-18s %s  (%d px wide, %d KB)" % (
        figure["name"], figure["url"], width, size // 1024)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("chapter", nargs="?", help="only this chapter's figures")
    ap.add_argument("--list", action="store_true", help="what there is, and why")
    args = ap.parse_args()

    wanted = [f for f in FIGURES if not args.chapter or f["chapter"] == args.chapter]
    if args.list:
        for f in FIGURES:
            print("%-10s %-18s %-22s %s" % (f["chapter"], f["name"], f["url"], f["why"]))
        return 0
    if not wanted:
        print("no figures for %r - try --list" % args.chapter)
        return 1

    import _browser
    if not _browser.available():
        print("this needs chromium")
        return 1
    SHOTS.mkdir(parents=True, exist_ok=True)
    plain = [f for f in wanted if not f.get("seed")]
    seeded = {}
    for f in wanted:
        if f.get("seed"):
            seeded.setdefault(f["seed"], []).append(f)
    batches = [(None, plain)] if plain else []
    batches += [(name, figs) for name, figs in seeded.items()]
    import tempfile
    for seed, figures in batches:
        state = None
        extra = ""
        if seed:
            state = Path(tempfile.mkdtemp(prefix="elmer-guide-%s-" % seed))
            extra = SEEDS[seed](state) or ""
        port = _browser._free_port()
        server = serve(port, state, extra)
        try:
            for figure in figures:
                print(take(figure, port, _browser), flush=True)
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
