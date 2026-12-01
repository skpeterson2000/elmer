# The station clock's fetched screens - a plan

The station clock's map takes turns with other screens (`clock_cycle`). The
first two, the moon and the night sky, and the aurora's edge on the map, are
built: worked out on the unit, nothing fetched (DESIGN.md, *The station
clock*). This is the plan for the screens that need something from outside:
cloud cover, precipitation, HF absorption, satellite passes, NOAA's measured
aurora, and later the sun in several wavelengths.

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
   can read turns up?
3. **Precipitation six hours old.** Worth a screen at that age, or leave it?
4. **Which satellites.** All of CelesTrak's amateur group (96 objects), or
   a short list the operator picks?

## 5. Order of work, with the tests for each

1. **The setting and its list of sources** - built (`clock_fetch`,
   `shackclock.FETCHED`); test_drap: off, nothing is asked.
2. **D-RAP** - built (`drap.py`); parser held to a captured file
   (tests/data/drap_quiet.txt), the asking rules, the screen.
3. **OVATION** in place of the Kp rule - parser held to a captured file;
   the rule comes back when it does not answer.
4. **Cloud cover** - the three layers composited, the gap drawn and named.
5. **Precipitation** - the same, labelled with its age.
6. **SGP4 and the passes** - the published test vectors; CelesTrak's rules
   (once per two hours, stop on an error) held by a stubbed server.
7. **The sun** - after the first build.
