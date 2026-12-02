# The station clock's fetched screens - a plan

The station clock's map takes turns with other screens (`clock_cycle`). The
first two, the moon and the night sky, and the aurora's edge on the map, are
built: worked out on the unit, nothing fetched (DESIGN.md, *The station
clock*). This is the plan for the screens that need something from outside:
cloud cover, precipitation, HF absorption, satellite passes, NOAA's measured
aurora, and later the sun in several wavelengths. Section 6, added
2026-12-01, is the weather: radar, warnings, clouds and lightning around
the QTH, which the first look missed by asking only for whole-world maps.

Scott's decisions (2026-11-30):

- Fetched screens are **a setting, off until switched on**, which lists what
  each one fetches and from where before it is turned on. The local screens
  always run.
- They **take the map's place in turn**, as the moon and the sky do.
- First build: cloud cover, D-RAP, satellite passes. The sun's pictures
  (SDO) come after.
- The answers to the questions (2026-11-30): D-RAP is skipped when the
  sun is quiet; cloud cover is drawn with its gap over Europe and Africa,
  and says why; precipitation is left out (six hours old is not weather);
  every satellite in CelesTrak's amateur group.
- The moon's screen shows only when the moon is up, rises within the
  hour, or a sked window is open or opening within the hour (built).

## 1. What each one is, and where it comes from

Every source below was read on 2026-12-01 by fetching the live file and its
terms page. None needs a key. Requests carry a generic User-Agent and the
thing asked for, nothing about the operator.

**HF absorption (D-RAP).** NOAA SWPC,
`services.swpc.noaa.gov/text/drap_global_frequencies.txt`: a text grid, 2°
of latitude by 4° of longitude, of the highest frequency absorbed by 1 dB,
in MHz, with the X-ray and proton messages in its header. About 41 KB, 1.5
KB gzipped; it changes with GOES's one-minute X-ray flux. Drawn on ELMER's
own map in ELMER's colors, so night vision works on it, with the header's
words under it. A quiet sun is a map of zeros near the poles, so the screen
is shown only when something is absorbed - otherwise it says so in a line
and is skipped. Public domain (weather.gov/disclaimer); retries no more
often than a minute.

**NOAA's measured aurora (OVATION).** SWPC,
`services.swpc.noaa.gov/json/ovation_aurora_latest.json`: viewing
probability, 0-100%, on a 1° grid of the whole globe (65,160 points), a
30-90 minute forecast, renewed about every five minutes. About 150 KB
gzipped. When switched on and reachable it replaces the Kp rule on the
map, drawn as a soft green field; when it is not, the rule stays and says
it is the rule. Same terms as D-RAP.

**Cloud cover.** NASA GIBS, the three geostationary infrared layers
(`GOES-East_ABI_Band13_Clean_Infrared`, `GOES-West_ABI_Band13_Clean_Infrared`,
`Himawari_AHI_Band13_Clean_Infrared`), each asked for alone as one
equirectangular WMS image (`gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi`,
1024x512, about 60 KB each as JPEG) and laid together on the unit with
Pillow - a single request naming all three dropped one. Ten-minute steps,
about 45 minutes behind the clock. **The catch: no Meteosat layer, so
Europe, Africa and the Middle East (about 5°E to 63°E) are empty**, and
the picture fades past 75° of latitude. The screen draws the gap as a gap
and says why. NOAA's GMGSI mosaic covers the whole world but comes as
NetCDF4, which ELMER's libraries cannot read; SSEC RealEarth's global
image is Mercator, watermarked past a quota, with no terms page. Credit:
"Imagery provided by services from NASA's Global Imagery Browse Services
(GIBS)".

**Precipitation.** GIBS `IMERG_Precipitation_Rate_30min`, the same request:
the whole globe, half-hourly, about 80 KB - **but about six hours behind**.
It is shown as "rain and snow six hours ago", never as now. There is no
keyless whole-world map of fronts.

**Satellite passes.** CelesTrak GP data, the amateur and the station groups
(`celestrak.org/NORAD/elements/gp.php?GROUP=amateur&FORMAT=csv`, about 7 KB
gzipped; `GROUP=stations`). CelesTrak's rules (celestrak.org/usage-policy.php,
2026-11-16) are strict and are followed exactly: CSV, not JSON; gzip asked
for; **no more than once per two-hour update**; on any answer that is not
200, stop and say so in the log, and after a 500 or 503 wait at least 15
minutes. Fifty errors in two hours gets an address firewalled, so a unit
counts its own. New satellites past catalog number 99999 are not in TLE
format, which is another reason for CSV. The passes are worked out on the
unit by SGP4 (written for ELMER from the published algorithm, Vallado et
al. 2006, with its test vectors in the test), for the next twelve hours
over the QTH: rise, highest point and set, with bearings.

**The sun (later).** NASA SDO,
`sdo.gsfc.nasa.gov/assets/img/latest/latest_512_{0193,0304,0171,HMIIC}.jpg`,
about 50 KB each. Not copyrighted; credit "Courtesy of NASA/SDO and the
AIA, EVE, and HMI science teams". Each captioned with what it means for HF.

## 2. What it costs a Pi, and when it runs

- Nothing is fetched unless the setting is on and the clock is showing.
  The clock is the idle screen, so this is the unit being idle, which is
  when the principles allow background work.
- Each source has its own floor: D-RAP and OVATION 10 minutes, the cloud
  and rain pictures 20, CelesTrak two hours. A screen whose source has not
  answered shows its last picture with its age, then is skipped, with a
  line in the log each time it fails, never silently.
- Pillow lays the cloud layers together once per fetch, on the server, at
  1024x512; the browser draws the result.

## 3. Its place in the fidelity promises

Each source goes under *What leaves a unit* in DESIGN.md in the commit
that adds it: the address, what is asked, how often. The settings line
lists them before the switch is turned on. A picture that is old says how
old.

## 4. The questions

1. **D-RAP when the sun is quiet.** Suggested: skip the screen, and say
   "no HF absorption" in the sky panel instead.
2. **Cloud cover's gap over Europe and Africa.** Draw it and say why
   (suggested), or leave cloud cover out until a whole-world source ELMER
   can read turns up? - Overtaken: the global mosaic on nowCOAST (section
   6) has no gap, and is built (`clouds.py`, Scott, 2026-12-01).
3. **Precipitation six hours old.** Worth a screen at that age, or leave it?
4. **Which satellites.** All of CelesTrak's amateur group (96 objects), or
   a short list the operator picks?

## 5. Order of work, with the tests for each

1. **The setting and its list of sources** - built (`clock_fetch`,
   `shackclock.FETCHED`); test_drap: off, nothing is asked.
2. **D-RAP** - built (`drap.py`); parser held to a captured file
   (tests/data/drap_quiet.txt), the asking rules, the screen.
3. **OVATION** in place of the Kp rule - parser held to a captured file;
   the rule comes back when it does not answer. Built (`ovation.py`,
   2026-12-02): every thirty minutes rather than ten, for the jeeps'
   cellular; the rule comes back once a forecast is half an hour past.
4. **Cloud cover** - the three layers composited, the gap drawn and named.
5. **Precipitation** - the same, labelled with its age.
6. **SGP4 and the passes** - the published test vectors; CelesTrak's rules
   (once per two hours, stop on an error) held by a stubbed server.
7. **The sun** - after the first build.

## 6. The weather around the QTH (added 2026-12-01)

Scott asked whether a usable weather map had been missed. It had. Section
1 asked for maps of the whole world to lay on the clock's world map, and on
those terms rain was six hours old and fronts did not exist. NOAA's
strength is the United States and its waters, and a map around the QTH is
what weather is for. ELMER is for the US license exams, so most units are
where it is best.

Every source below answered on 2026-12-01 at 03:40-03:46 UTC, fetched live,
and none needs a key. The times are the servers' own.

**nowCOAST** (`nowcoast.noaa.gov/geoserver`, NOAA's operational map
service) has nearly all of it as WMS layers: pictures in any projection,
including the plain latitude-longitude one ELMER's map is drawn in
(EPSG:4326), with a transparent background, so a layer lays straight onto
ELMER's own map and night vision, the QTH mark and the gray line still
work. Its capabilities declare no fees and no access constraints. Its own
web pages are an application that could not be read as text, so the terms
are the capabilities and NOAA's general ones (below).

| Layer | What | How fresh | Size |
|---|---|---|---|
| `weather_radar:conus_base_reflectivity_mosaic` (and Alaska, Hawaii, the Caribbean, Guam) | Radar: rain and snow now | about 4 min steps, six hours of them; 3 min old | 23 KB for the lower 48 at 1000x500 |
| `alerts:watches_warnings_advisories` | The NWS's watches, warnings and advisories as their colored areas | live, no time steps | 65 KB |
| `satellite:goes_longwave_imagery` | GOES East and West infrared: clouds, day and night | 5 min steps; 3 min old | - |
| `satellite:global_longwave_imagery_mosaic` | Clouds over the whole world, Europe and Africa included | hourly; 46 min old | 266 KB at 1024x512 |
| `lightning_detection:ldn_lightning_strike_density` | Lightning strike density, 25 S to 80 N | 15 min steps; 16 min old | 3 KB |

**The global cloud mosaic answers question 2 in section 4.** It covers
Europe, Africa and the Middle East, which GIBS's three geostationary layers
leave empty, in one request rather than three laid together with Pillow.
Hourly is fresh enough for clouds. Suggested: build cloud cover from it
instead of GIBS, and drop the gap.

**Warnings, as words.** `api.weather.gov/alerts/active`, which ELMER
already asks for the golf course's forecast. Its terms
(weather.gov/documentation/services-web-api): open data, free for any
purpose; a rate limit that is not published but "generous"; a User-Agent
naming the application, with a contact if you like - ELMER's generic one
("ELMER/1.0 (personal amateur radio study tool)") names the program and
nobody. A warning over the QTH is when a SKYWARN net comes up and when an
operator thinks about the antennas, so it is the one piece worth a line in
a panel even when the screen is not showing.

**Others looked at, and why not first:**

- NOAA/NESDIS STAR's GOES pictures (`cdn.star.nesdis.noaa.gov`, GeoColor for
  the lower 48 and regional sectors, the GLM lightning mapper): 1-2 minutes
  old and handsome, but 0.7-1.3 MB each, in the satellite's own projection
  so nothing of ELMER's lays over them, and the site says plainly that its
  imagery is "not considered operational", is supported Monday to Friday,
  and "should not be used to support ... emergency ... operations". nowCOAST
  carries the same satellites operationally.
- The NCEP radar server behind radar.weather.gov
  (`opengeo.ncep.noaa.gov/geoserver`): fresher steps (2 min) but not
  documented for anybody else's use. nowCOAST is the published one.
- WPC's surface analysis (`wpc.ncep.noaa.gov/sfc/namussfcwbg.gif`): the fronts,
  highs and lows the section 1 search could not find, every three hours,
  41 KB. A busy white chart with small type: it would be a lamp on a dark
  clock, night vision cannot do anything with it, and it is unreadable on a
  7-inch screen. Left out unless Scott wants it as a picture.

**Terms.** weather.gov/disclaimer covers the NWS and NOAA's centers: public
domain, free for any lawful purpose, provided the material is not claimed
as one's own, not used to imply NOAA's endorsement, and not altered and
then presented as official. A screen that recolors radar for night vision
is altered, so it says it is drawn by ELMER from NOAA's data and is not an
official product. The same page's "appropriate use" asks a program to know
each product's refresh time and ask no faster, to ask only for what it
needs, and to retry a failure no more than once a minute.

**What leaves a unit, and the QTH.** Golf asks the NWS for the course's
weather, never the operator's. Weather around the QTH is the first request
about the QTH itself, so it is asked for in a way that does not say where
the station is:

- Radar, clouds, lightning and the warning areas are asked for a fixed
  region - the lower 48, Alaska, Hawaii, the Caribbean, Guam - and the
  QTH's part is cut out on the unit. The lower 48's radar at 2000x1000 is
  about 100 KB. The region is the only thing a request says.
- Warnings as words are asked for by state (`?area=MN`), and which of
  them to watch is worked out on the unit, from the QTH and NOAA's own
  list of its weather radio transmitters (below). The state is the only
  thing the request says.

Each goes under *What leaves a unit* in DESIGN.md in the commit that adds
it, and in the clock's list of pictures from outside before it is switched
on, as D-RAP is.

**Which warnings to watch: the QTH's NOAA Weather Radio transmitter.**
Scott, 2026-12-01: the program knows the QTH and the NOAA weather stations,
so the assignment of which alerts to watch comes from the program, not
from asking anybody. NOAA's NWR County Coverage Listing
(weather.gov/nwr/county_coverage, whose data is the script
`weather.gov/source/nwr/JS/CCL.js`, 2.5 MB) is the whole country: 6,751
rows of county, its SAME code, and the transmitter that covers it - call
sign, site, frequency, position, power, status (1,020 NORMAL, 14 OUT OF
SERVICE, 2 DEGRADED on 2026-12-01), forecast office, and the part of the
county ("north 1/2") where only part is covered. 1,036 transmitters,
3,368 county codes, 60 states and territories. Packed to the rows ELMER
needs it is 188 KB, 44 KB gzipped. Every NWS alert carries the SAME codes
it is for (`geocode.SAME`), the same six digits.

So: the unit finds the transmitter a weather radio at the QTH would be
tuned to - the nearest one in service, which the operator can change, to
the one their own radio is on - and watches the alerts carrying any of its
counties' SAME codes. That is exactly what that weather radio would sound,
said in the words a ham already uses: "Watching what WXJ64 Leader, 162.550
MHz, 11 mi, broadcasts: Cass, Crow Wing (north), Morrison, Otter Tail,
Todd (north) and Wadena." A storm-based warning (tornado, severe
thunderstorm, flash flood) also carries its polygon, and the unit tests the
QTH against it, to say "over the QTH" rather than "in the transmitter's
area". Tried from the test QTH at Pequot Lakes on 2026-12-01: WXJ64 Leader,
11 mi; KZZ84 Aitkin, 38; WWG98 Park Rapids, 46.

The arithmetic is a thousand distances, done by ELMER. Scott offered
TowerWitch for it; it is not needed, and the clock should not wait on a
second Pi being on (a Pi running TowerWitch is not an ELMER host). The
other way round is worth having: TowerWitch's NOAA tab is a hand-typed
list of Minnesota's transmitters, and it could take this list from ELMER,
whole-country, from NOAA, with the transmitter nearest wherever it is.

The listing is built into the program by a tool, as the star table is
(`tools/nwrlist.py`, fetched once by whoever builds, never by a unit
unasked), and the build checks its counts and refuses a short one, because
it is read out of a web page's script rather than a published data file,
and a script can change shape. A transmitter's status changes (out of
service for repair), which is question 6.

**How it would look.** Radar and the warning areas laid on ELMER's own map,
zoomed to a few hundred miles round the QTH, with the radar's time and age,
and the last hour's steps played as a short loop when it is showing. Clouds
the same, or world-wide from the mosaic. Lightning as marks on the same
map. A warning over the QTH a line in the sky panel, in the NWS's words,
with its time to expire. Under the bar from the Station clock button, each
is a screen to step to and hold.

**What it costs a Pi.** Asked only while the clock is showing and the
pictures from outside are on, as now: radar every 10 minutes at most
(it changes every 4, but Scott's jeep Pis are on cellular: 10, he said
on 2026-12-01, halves the worst day to about 35 MB), clouds 15 (GOES) or 60 (the mosaic), lightning 15, the
warning words 2 - the NWS's own example for short-fused warnings is once
or twice a minute, and two minutes is gentler. A loop is the last few
steps, asked once each and kept; a step already held is not asked again.
Pillow cuts and recolors on the server once per fetch.

**Questions:**

5. **Which first** - answered by Scott on 2026-12-01: radar first, with
   the warnings as a line in the sky panel. Built (`radar.py`,
   `wxalerts.py`, `nwr.py`, tests/test_clock_weather.py), with a watched
   warning's own area drawn on the radar. Clouds from the global mosaic
   next (answering question 2), lightning after.
6. **Which warnings to watch** - answered by Scott on 2026-12-01: worked
   out by the program from the QTH and the NOAA transmitters (above),
   nothing sent. The transmitters' status goes stale in a shipped list,
   so - Scott, 2026-12-01 - it ships with each release, and when the
   weather pictures are switched on the unit reads NOAA's listing again
   once a month, as one more line in the settings' list of what is asked.
7. **A unit outside the US.** None of this covers it except the cloud
   mosaic. Built as suggested: a unit is offered only the radar region and
   the transmitter that cover its QTH, and none where none does.
8. **Lightning's source.** nowCOAST's layer does not name its detection
   network. To be found out before it is built: whose data it is and on
   what terms, since some lightning networks are licensed. - Found
   (2026-12-02): the NWS Ocean Prediction Center's 8 km grid of Vaisala's
   NLDN and GLD360, which OPC's product description
   (ocean.weather.gov/lightning/lightning_pdd.php) calls "a derived product
   and ... therefore acceptable for distribution to the public". Built.
9. **The fronts.** Leave out (suggested), or show WPC's chart as a picture?

**Order of work, after the D-RAP and OVATION items in section 5:**

8. **Radar and warning areas** - the region cut and recolored, held to a
   captured nowCOAST picture; the asking floor and the region-only request
   held by a stubbed server; the screen and its age.
9. **The transmitter list** - `tools/nwrlist.py`, its parser held to a
   captured piece of CCL.js and the build's counts; the nearest
   transmitter in service from a QTH; the operator's own choice kept.
10. **Warnings as words** - parser held to captured alerts, one with a
    polygon and one by county codes only; the match to the transmitter's
    counties and the QTH's polygon test; the sky panel's line, with the
    transmitter named.
11. **Clouds** - the global mosaic in place of GIBS (section 1), held the
    same way. Built: a JPEG on black, turned into a white layer on the
    unit, laid over the night; test_clock_weather.
12. **Lightning** - once question 8 is settled. Built (`lightning.py`):
    marks on the radar, a line in the sky panel within 100 miles, and an
    old reading said to be old, never a clear sky; test_clock_weather.

