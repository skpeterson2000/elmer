/* The station clock: the shack at a glance, for a screen nobody is at.

   Three things are asked of the server, each as often as it changes:
   /api/clock once a minute (the sun and the moon, the sky, the spots rated
   from here, the log), the Band Plan's outlook every fifteen minutes, and
   the map's land and relief once. The clocks and the beacons are worked out
   here every second from the browser's own clock, because they are a clock.

   Nothing animates. The map is redrawn once a minute, which is as fast as
   the gray line moves far enough to see, and its day and night are worked
   out on a 360 by 180 grid and scaled up - a 4K screen does not need four
   million suns. A page that is up all day on a Pi has to cost next to
   nothing, so nothing here runs that does not have to. */

const CK = JSON.parse(document.getElementById('ck-data').textContent);
const D2R = Math.PI / 180;
const SUN_GROUND = -0.833;                 // the upper limb on the horizon, refraction in
let ckClock = null, ckOutlook = null, ckLand = null, ckCoast = null, ckRelief = null;
// When /api/clock last answered, so a clock whose unit has gone quiet - a
// browser on another machine, a Pi that has stopped - can say so rather than
// keep showing the last answer as if it were this minute's.
let ckAnswered = Date.now();
const SILENT_MS = 150 * 1000;

const QUALITY = s => s >= 80 ? 'q4' : s >= 60 ? 'q3' : s >= 35 ? 'q2' : s >= 15 ? 'q1' : 'q0';
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const pad = n => String(n).padStart(2, '0');
// "20 m" in the band plan, "20m" in the model: compared as written they never
// matched (shackclock.band_key says the same on the server).
const bandKey = name => String(name || '').replace(/\s+/g, '').toLowerCase();
/* A band's name in its own color with its swatch, as every other page
   prints it (elmer.js bandTag; the colors are palette.py's). */
const BAND_CSS = {}, BAND_COLOR = {};
(CK.palette || []).forEach(b => { BAND_CSS[b.key] = b.css; BAND_COLOR[b.key] = b.color; });
function bandName(name) {
  const css = BAND_CSS[bandKey(name)];
  return css ? '<span class="name band-tag" style="--band:var(--' + css + ')"><i class="band-swatch"></i>' + esc(name) + '</span>'
             : '<span class="name">' + esc(name) + '</span>';
}

function localTime(d, seconds) {
  if (CK.clock24) return pad(d.getHours()) + ':' + pad(d.getMinutes()) + (seconds ? ':' + pad(d.getSeconds()) : '');
  const h = d.getHours() % 12 || 12;
  return h + ':' + pad(d.getMinutes()) + (seconds ? ':' + pad(d.getSeconds()) : '') + (d.getHours() < 12 ? ' AM' : ' PM');
}
const at = iso => { const d = iso ? new Date(iso) : null; return d && !isNaN(d) ? localTime(d) : ''; };
// A time with its day when it is not today's: a reading from 3:40 yesterday
// afternoon is not "3:40 PM" to somebody reading it at breakfast.
const when = iso => {
  const d = iso ? new Date(iso) : null;
  if (!d || isNaN(d)) return '';
  const now = new Date(), y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === now.toDateString()) return localTime(d);
  if (d.toDateString() === y.toDateString()) return 'yesterday ' + localTime(d);
  return d.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) + ' ' + localTime(d);
};
const ageWords = min => min < 90 ? min + ' minutes' : min < 48 * 60 ? Math.round(min / 60) + ' hours'
                                                                      : Math.round(min / 1440) + ' days';

/* ---------- the NCDXF beacons: the same arithmetic as shackclock.py ---------- */

function ckBeaconsAt(when) {
  const t = when || new Date();
  const into = ((t.getUTCHours() * 3600 + t.getUTCMinutes() * 60 + t.getUTCSeconds() +
                 t.getUTCMilliseconds() / 1000) % (10 * CK.beacons.length));
  const slot = Math.floor(into / 10), n = CK.beacons.length;
  return CK.beacon_khz.map((khz, band) => {
    const b = CK.beacons[((slot - band) % n + n) % n];
    return {khz: khz, call: b[0], where: b[1], left: Math.ceil(10 - (into - slot * 10))};
  });
}
window.ckBeaconsAt = ckBeaconsAt;

/* ---------- the clocks, every second ---------- */

function tick() {
  const now = new Date();
  // The large clock carries the seconds; the small one is read for the minute.
  // AM and PM are set small, so a large 12-hour time fits where 24-hour does.
  const utc = pad(now.getUTCHours()) + ':' + pad(now.getUTCMinutes());
  document.getElementById('ck-utc').textContent = CK.local_first ? utc : utc + ':' + pad(now.getUTCSeconds());
  const local = localTime(now, CK.local_first).split(' ');
  document.getElementById('ck-local').innerHTML =
    esc(local[0]) + (local[1] ? '<span class="ck-ampm">' + esc(local[1]) + '</span>' : '');
  document.getElementById('ck-utc-date').textContent =
    now.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC'});
  // An activation's day is UTC's, and in the Americas it ends in the early
  // evening - the log says when, and so does the clock.
  const next = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1));
  document.getElementById('ck-local-date').textContent =
    now.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) +
    ' · UTC day ends ' + localTime(next);
  const beacons = document.querySelector('#ck-beacons .body');
  if (beacons && CK.panels.beacons) {
    beacons.innerHTML = ckBeaconsAt(now).map(b =>
      '<div class="ck-row"><span class="mono">' + (b.khz / 1000).toFixed(3) + '</span> <b>' + b.call +
      '</b> <span class="k">' + esc(b.where) + '</span><span class="v">' + b.left + '&nbsp;s</span></div>').join('') +
      '<div class="tiny muted">The schedule, not a status: NCDXF says which are on the air.</div>';
    // Said once: after that the panel is fit()'s to show or leave out, and
    // a second's tick must not put back a panel the screen had no room for.
    if (!document.getElementById('ck-beacons').dataset.has) { show('ck-beacons', true); fit(); }
  }
}

/* ---------- the map ---------- */

/* Where each world map is centered, and how near it is drawn (Scott,
   2026-12-06). A station's interest starts at its own QTH, so until a
   screen is moved it is centered on the QTH's longitude, to the whole
   degree, the whole world from pole to pole. Dragged - the right mouse
   button, or two fingers - it stays where it was put, kept with the
   account, each screen its own: the reach map on the Pacific while the
   world map stays home. The wheel, or two fingers pinched, draws it nearer
   (up to ZOOM_MOST times) about the place under them, and only then can a
   drag move it north or south: drawn whole, the poles are where they always
   are. A right double-click, or the Station clock page, puts it back. The
   screens are the flat map's; the radar, the shaking round the QTH, the
   moon and the stars are not world maps and do not move. */
const WORLD_SCREENS = ['map', 'drap', 'reach', 'clouds', 'quake', 'volcano'];
const ZOOM_MOST = 8;
// {screen: {lon, lat, zoom}}, as the account keeps it (shackclock.centers).
let ckCenters = {};
Object.entries(CK.centers || {}).forEach(([k, v]) => { ckCenters[k] = Object.assign({lat: 0, zoom: 1}, v); });
let ckView = {lon: 0, lat: 0, zoom: 1};   // the screen being drawn
function ckWorldScreen(name) {
  if (!WORLD_SCREENS.includes(name)) return false;
  if (name === 'quake') { const q = ckQuake(); return !!q && q.kind !== 'near'; }
  return true;
}
// The latitude at the middle, kept where the poles stay on the map.
const ckLatFits = (lat, zoom) => Math.max(-90 + 90 / zoom, Math.min(90 - 90 / zoom, lat));
function ckViewOf(name) {
  const held = ckCenters[name];
  if (held) return {lon: held.lon, zoom: held.zoom, lat: ckLatFits(held.lat, held.zoom)};
  return {lon: ckClock && ckClock.located ? Math.round(ckClock.lon) : 0, lat: 0, zoom: 1};
}
function ckCenter(name) { return ckViewOf(name).lon; }
// Turn the world, and draw it near, for the screen about to be drawn.
function ckPlace() {
  ckView = ckWorldScreen(ckScreen) ? ckViewOf(ckScreen) : {lon: 0, lat: 0, zoom: 1};
}
// A place's x and y on the map as it is drawn: where a mark or a word goes.
const wrap180 = a => ((((a + 180) % 360) + 360) % 360) - 180;
const ckX = w => lon => wrap180(lon - ckView.lon) / 360 * w * ckView.zoom + w / 2;
const ckY = h => lat => (ckView.lat - lat) / 180 * h * ckView.zoom + h / 2;
// The world's own x and y, -180 at the left and the north pole at the top:
// what ckWorld draws in.
const worldX = w => lon => (lon + 180) / 360 * w;
const worldY = h => lat => (90 - lat) / 180 * h;
/* Draw something in the world's own x and y - a picture of the whole
   world, a coastline, a line round it - on the map as it is turned and
   drawn near: as many times as it takes to cover the map, side by side, so
   it runs on across the map's edge. A line drawn in it is ckWorld.k times
   wider than it is set, so a width is set divided by that. */
function ckWorld(ctx, w, draw, h) {
  h = h || w / 2;
  const z = ckView.zoom, span = w * z;
  const x0 = w / 2 - (ckView.lon + 180) / 360 * span, y0 = h / 2 - (90 - ckView.lat) / 180 * h * z;
  ckWorld.k = z;
  for (let n = -2; n <= 2; n++) {
    const dx = x0 + n * span;
    if (dx >= w || dx + span <= 0) continue;
    ctx.save(); ctx.translate(dx, y0); ctx.scale(z, z); draw(); ctx.restore();
  }
  ckWorld.k = 1;
}
ckWorld.k = 1;

function nightLayer(dec, sunLon) {
  // Kept while the sun has moved less than a tenth of a degree: the movement
  // draws the cloud screen twice a second, and the night has not changed.
  const key = dec.toFixed(1) + '|' + sunLon.toFixed(1);
  if (nightLayer.key === key) return nightLayer.layer;
  nightLayer.key = key;
  nightLayer.layer = nightDrawn(dec, sunLon);
  return nightLayer.layer;
}

function nightDrawn(dec, sunLon) {
  // Each cell's sun altitude, from the same spherical triangle as everywhere
  // else: daylight clear, the gray line amber - the sun below the ground but
  // still up for the D layer, which is ELMER's gray line on every page - and
  // night dark.
  const W = 360, H = 180, layer = document.createElement('canvas');
  layer.width = W; layer.height = H;
  const ctx = layer.getContext('2d'), img = ctx.createImageData(W, H), px = img.data;
  const sd = Math.sin(dec * D2R), cd = Math.cos(dec * D2R);
  const dLayer = SUN_GROUND - CK.d_layer_dip;
  // The edges are ramps a degree wide rather than steps: on a grid this
  // coarse a hard threshold draws a staircase once it is scaled up.
  const ramp = (v, width) => Math.max(0, Math.min(1, v / width));
  for (let y = 0; y < H; y++) {
    const lat = (90 - (y + 0.5)) * D2R, sl = Math.sin(lat), cl = Math.cos(lat);
    for (let x = 0; x < W; x++) {
      const lon = -180 + x + 0.5;
      const alt = Math.asin(sl * sd + cl * cd * Math.cos((lon - sunLon) * D2R)) / D2R;
      const i = (y * W + x) * 4;
      const below = ramp(SUN_GROUND - alt, 1.0);          // 0 in daylight, 1 once the sun is down
      const dark = ramp(dLayer - alt, 1.5);               // 0 on the gray line, 1 once it is past
      if (!below) { px[i + 3] = 0; continue; }
      // amber on the gray line, blending to the night's blue-black past it
      px[i] = 255 * (1 - dark) + 2 * dark;
      px[i + 1] = 170 * (1 - dark) + 6 * dark;
      px[i + 2] = 70 * (1 - dark) + 14 * dark;
      px[i + 3] = below * (92 * (1 - dark) + 165 * dark);
    }
  }
  ctx.putImageData(img, 0, 0);
  return layer;
}

function tall() { return window.matchMedia('(max-aspect-ratio: 1/1)').matches; }

/* The canvas at the size the map's place has, which every screen shown in
   that place shares, so the clocks and the panels never move as they turn. */
function ckCanvas() {
  const box = document.getElementById('ck-map'), canvas = document.getElementById('ck-canvas');
  const left = document.getElementById('ck-left'), head = document.getElementById('ck-head');
  // The map is 2:1, as wide as its column allows and no taller than the room
  // the clocks leave - on a tall screen, two fifths of the screen at most, so
  // the panels under it have the rest.
  const gap = parseFloat(getComputedStyle(left).rowGap) || 0;
  // (On a tall screen the column is as high as what is in it, so its own
  // height would only hand the map back the size it already had.)
  const room = tall() ? window.innerHeight * 0.4 : left.clientHeight - head.offsetHeight - gap;
  const w = Math.max(40, Math.floor(Math.min(box.clientWidth, room * 2)));
  const h = Math.floor(w / 2);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ckCanvas.last = {ctx, w, h, canvas};
  return ckCanvas.last;
}

function drawMap() {
  const {ctx, w, h, canvas} = ckCanvas();
  canvas.setAttribute('aria-label', 'The world by day and night, with the gray line');
  // HF absorption is drawn on a plain map: no night, no gray line, no aurora
  // and no moon's footprint, so the absorption is the one thing shaded, and
  // the day-night edge is a thin line (dayNightEdge).
  // The band's reach is drawn the same way, on the ground darkened, so the
  // band's color is the one thing on the map that is bright.
  const plain = ckScreen === 'drap' || ckScreen === 'reach' || ckScreen === 'quake' || ckScreen === 'volcano';
  ckPlace();
  const X = ckX(w), G = worldX(w), Y = ckY(h), WY = worldY(h);
  if (ckRelief) ckWorld(ctx, w, () => ctx.drawImage(ckRelief, 0, 0, w, h), h);
  else {
    ctx.fillStyle = '#0b1622'; ctx.fillRect(0, 0, w, h);
    if (ckLand) ckWorld(ctx, w, () => {
      ctx.fillStyle = '#26303b';
      ctx.beginPath();
      (ckLand.land || []).forEach(ring => ring.forEach((p, n) => n ? ctx.lineTo(G(p[0]), WY(p[1])) : ctx.moveTo(G(p[0]), WY(p[1]))));
      ctx.fill('evenodd');
    }, h);
  }
  // On the cloud screen the ground is taken down, so white cloud stands out
  // from it, and the cloud is laid over the night rather than under it: the
  // infrared sees cloud at night as well as by day, and so should the map.
  const clouded = ckScreen === 'clouds' && ckCloudImg;
  if (clouded) { ctx.fillStyle = 'rgba(5,9,14,.5)'; ctx.fillRect(0, 0, w, h); }
  if (ckScreen === 'reach' || ckScreen === 'quake' || ckScreen === 'volcano') { ctx.fillStyle = 'rgba(5,9,14,.62)'; ctx.fillRect(0, 0, w, h); }
  if (ckClock && !plain) {
    const night = nightLayer(ckClock.sun.lat, ckClock.sun.lon);
    ctx.imageSmoothingEnabled = true;
    ckWorld(ctx, w, () => ctx.drawImage(night, 0, 0, w, h), h);
  }
  if (clouded) {
    ctx.imageSmoothingEnabled = true;
    const shown = ckShown('clouds', ckCloudImg);
    ctx.globalAlpha = 0.92; ckWorld(ctx, w, () => ctx.drawImage(shown, 0, 0, w, h), h); ctx.globalAlpha = 1;
  }
  // NOAA's aurora forecast, when it is on and current: under the coasts.
  const ovation = !plain && ckAurora && ckAurora.ok && ckAuroraImg;
  if (ovation) { ctx.imageSmoothingEnabled = true; ckWorld(ctx, w, () => ctx.drawImage(ckAuroraImg, 0, 0, w, h), h); }
  if (ckCoast) ckWorld(ctx, w, () => {
    ctx.strokeStyle = 'rgba(235,240,245,.45)'; ctx.lineWidth = Math.max(0.6, w / 1600) / ckWorld.k;
    ckCoast.forEach(line => {
      ctx.beginPath();
      line.forEach((p, n) => n ? ctx.lineTo(G(p[0]), WY(p[1])) : ctx.moveTo(G(p[0]), WY(p[1])));
      ctx.stroke();
    });
  }, h);
  if (!ckClock) return;
  const size = Math.max(12, w / 38);
  const mark = (lat, lon, glyph, color) => {
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText(glyph, X(lon) + 1, Y(lat) + 1);
    ctx.fillStyle = color; ctx.fillText(glyph, X(lon), Y(lat));
  };
  if (plain) {
    ckWorld(ctx, w, () => dayNightEdge(ctx, w, h, G, WY), h);
    mark(ckClock.sun.lat, ckClock.sun.lon, '\u2600', '#ffd66b');
    return;
  }
  if (ovation) auroraWords(ctx, w, h, ckShort()
    ? (ckAurora.here != null ? 'Aurora ' + ckAurora.here + '% here, OVATION ' + at(ckAurora.forecast)
                             : 'Aurora: OVATION ' + at(ckAurora.forecast))
    : 'Aurora: NOAA\'s OVATION forecast for ' + at(ckAurora.forecast) +
                             (ckAurora.here != null ? ', ' + ckAurora.here + '% chance overhead at the QTH' : ''));
  else if (ckClock.aurora) drawAurora(ctx, w, h, G, WY, ckClock.aurora);
  if (CK.eme) {
    // The moon's footprint: everywhere it is above the horizon now. Its edge
    // is one latitude for each longitude, as the sun's terminator is, so it
    // is a line across the map and the moon's side is closed off at a pole.
    const edge = [];
    for (let lon = -180; lon <= 180; lon += 2) edge.push([lon, ckFootprint(lon)]);
    const pole = ckClock.moon.lat >= 0 ? 90 : -90;
    ckWorld(ctx, w, () => {
      ctx.beginPath();
      edge.forEach(([lon, lat], n) => n ? ctx.lineTo(G(lon), WY(lat)) : ctx.moveTo(G(lon), WY(lat)));
      ctx.lineTo(G(180), WY(pole)); ctx.lineTo(G(-180), WY(pole)); ctx.closePath();
      ctx.fillStyle = 'rgba(190,215,255,.10)'; ctx.fill();
      ctx.beginPath();
      edge.forEach(([lon, lat], n) => n ? ctx.lineTo(G(lon), WY(lat)) : ctx.moveTo(G(lon), WY(lat)));
      ctx.setLineDash([Math.max(4, w / 160) / ckWorld.k, Math.max(3, w / 240) / ckWorld.k]);
      ctx.strokeStyle = 'rgba(200,222,255,.75)'; ctx.lineWidth = Math.max(1, w / 900) / ckWorld.k; ctx.stroke();
      ctx.setLineDash([]);
    }, h);
  }
  if (ckScreen === 'map' && ckPins.length) drawPins(ctx, w, h, X, Y);
  volcanoMarks(ctx, w, X, Y);
  mark(ckClock.sun.lat, ckClock.sun.lon, '☀', '#ffd66b');
  mark(ckClock.moon.lat, ckClock.moon.lon, '☽', '#f3f6ff');
  if (ckClock.located) mark(ckClock.lat, ckClock.lon, '◯', '#ffffff');
  const partner = CK.eme && ckClock.eme && ckClock.eme.partner;
  if (partner) mark(partner.lat, partner.lon, '◆', '#dbe4f0');
}

/* The parks the panel lists, on the map, as the reach map marks a park: an
   evergreen, its point on the place, in the color of the band the
   activator is on (spotTree in bandplan.js), and its callsign beside it.
   Labeled in the panel's order, so the best placed from here come first. A
   label goes to the right of its park, or the left, above or below,
   whichever is free first; where none is - parks close together, as they
   often are - the park keeps its tree and the panel has its call. */
function parkTree(ctx, x, y, s, fill) {
  const k = s / 7;
  ctx.beginPath();
  ctx.moveTo(x, y - 2.1 * s); ctx.lineTo(x - s, y - 0.2 * s); ctx.lineTo(x - 0.45 * s, y - 0.2 * s);
  ctx.lineTo(x - 1.25 * s, y + 0.9 * s); ctx.lineTo(x + 1.25 * s, y + 0.9 * s); ctx.lineTo(x + 0.45 * s, y - 0.2 * s);
  ctx.lineTo(x + s, y - 0.2 * s); ctx.closePath();
  ctx.save();
  ctx.fillStyle = 'rgba(13,17,23,.95)'; ctx.fillRect(x - 0.32 * s - k, y + 0.9 * s, 0.64 * s + 2 * k, 0.55 * s + k);
  ctx.fillStyle = '#c9b18a'; ctx.fillRect(x - 0.32 * s, y + 0.9 * s, 0.64 * s, 0.5 * s);
  ctx.lineJoin = 'round';
  ctx.lineWidth = 3.2 * k; ctx.strokeStyle = 'rgba(13,17,23,.95)'; ctx.stroke();
  ctx.fillStyle = fill; ctx.fill();
  ctx.lineWidth = 1.1 * k; ctx.strokeStyle = 'rgba(255,255,255,.9)'; ctx.stroke();
  ctx.restore();
}

function drawPins(ctx, w, h, X, Y) {
  const s = Math.max(4, w / 160), size = Math.max(10, w / 72);
  const taken = ckPins.map(p => [X(p.lon) - 1.25 * s, Y(p.lat) - 2.1 * s, X(p.lon) + 1.25 * s, Y(p.lat) + 1.45 * s]);
  if (ckClock.located) {
    const q = Math.max(12, w / 38) / 2;
    taken.push([X(ckClock.lon) - q, Y(ckClock.lat) - q, X(ckClock.lon) + q, Y(ckClock.lat) + q]);
  }
  const clear = box => box[0] >= 0 && box[2] <= w && box[1] >= 0 && box[3] <= h &&
    !taken.some(t => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1]);
  // The last in the panel drawn first, so the best placed is on top.
  ckPins.slice().reverse().forEach(p => parkTree(ctx, X(p.lon), Y(p.lat), s, BAND_COLOR[bandKey(p.band)] || '#dbe4f0'));
  ctx.save();
  ctx.font = '600 ' + size + 'px ' + (getComputedStyle(document.body).getPropertyValue('--mono') || 'monospace');
  ctx.textBaseline = 'middle';
  ckPins.forEach(p => {
    const x = X(p.lon), y = Y(p.lat) - 0.5 * s, tw = ctx.measureText(p.call).width, gap = 1.6 * s, half = size * 0.6;
    const box = [[x + gap, y - half, x + gap + tw, y + half], [x - gap - tw, y - half, x - gap, y + half],
                 [x - tw / 2, y - 2.3 * s - 2 * half, x + tw / 2, y - 2.3 * s],
                 [x - tw / 2, y + 2.1 * s, x + tw / 2, y + 2.1 * s + 2 * half]].find(clear);
    if (!box) return;
    taken.push(box);
    const ty = (box[1] + box[3]) / 2;
    ctx.fillStyle = 'rgba(0,0,0,.7)'; ctx.fillText(p.call, box[0] + 1, ty + 1);
    ctx.fillStyle = '#eef6ee'; ctx.fillText(p.call, box[0], ty);
  });
  ctx.restore();
}

/* The day-night edge as one thin line, for the plain map under HF
   absorption: where the sun is on the horizon, one latitude for each
   longitude, as the moon's footprint is (ckFootprint). Near an equinox the
   edge runs nearly north and south, and the line is steep there, as it is. */
function dayNightEdge(ctx, w, h, X, Y) {
  const s = ckClock.sun, dec = Math.abs(s.lat) < 0.01 ? 0.01 : s.lat;
  ctx.save();
  ctx.strokeStyle = 'rgba(255,214,107,.8)'; ctx.lineWidth = Math.max(1, w / 900) / ckWorld.k;
  ctx.beginPath();
  for (let lon = -180; lon <= 180; lon += 0.5) {
    const lat = Math.atan(-Math.cos((lon - s.lon) * D2R) / Math.tan(dec * D2R)) / D2R;
    if (lon === -180) ctx.moveTo(X(lon), Y(lat)); else ctx.lineTo(X(lon), Y(lat));
  }
  ctx.stroke();
  ctx.restore();
}

/* The aurora's edge for the Kp in hand, by NOAA's rule of thumb: overhead
   poleward of the line (nightsky.aurora says why there is no second line).
   Where the ring crosses the date line it runs on past 180 rather than
   jumping back across the world: the map is turned (ckWorld draws it either
   side of its edge), so the date line can be anywhere on it. */
function drawAurora(ctx, w, h, X, Y, au) {
  const ring = pts => {
    ctx.beginPath();
    let turn = 0;
    pts.forEach(([lon, lat], n) => {
      if (n && lon - pts[n - 1][0] > 180) turn -= 360;
      else if (n && lon - pts[n - 1][0] < -180) turn += 360;
      if (n) ctx.lineTo(X(lon + turn), Y(lat)); else ctx.moveTo(X(lon), Y(lat));
    });
    ctx.stroke();
  };
  ckWorld(ctx, w, () => {
    ctx.strokeStyle = 'rgba(110,255,160,.8)'; ctx.lineWidth = Math.max(1, w / 650) / ckWorld.k;
    au.overhead.forEach(ring);
  }, h);
  auroraWords(ctx, w, h, 'Aurora, Kp ' + (+au.kp).toFixed(au.kp % 1 ? 1 : 0) +
    (ckShort() ? '' : ': overhead poleward of the green line, by NOAA\'s rule of thumb') + (ckAurora && ckAurora.stale
      ? ' (the forecast is ' + ageWords(Math.round((Date.now() - new Date(ckAurora.forecast)) / 60000)) + ' past)' : ''));
}

/* The aurora's words, at the map's foot: the rule's, or NOAA's forecast. */
function auroraWords(ctx, w, h, words) {
  const size = Math.max(10, w / 80);
  ctx.font = size + 'px sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  const pad = size * 0.45, y = h - size * 1.1;
  ctx.fillStyle = 'rgba(3,6,10,.72)';
  ctx.fillRect(size * 0.4, y - size * 0.75, ctx.measureText(words).width + pad * 2, size * 1.5);
  ctx.fillStyle = 'rgba(170,255,200,.95)'; ctx.fillText(words, size * 0.4 + pad, y);
}

/* Where the moon sits on the horizon, at a longitude: the latitude where
   sin(alt) = sin(lat) sin(dec) + cos(lat) cos(dec) cos(H) is nought, with H
   the moon's hour angle there - the line the EME page and celestial.py use. */
function ckFootprint(lon) {
  const D2R = Math.PI / 180, m = ckClock.moon;
  const dec = Math.abs(m.lat) < 0.01 ? 0.01 : m.lat;
  return Math.atan(-Math.cos((lon - m.lon) * D2R) / Math.tan(dec * D2R)) / D2R;
}
window.ckFootprint = ckFootprint;

/* ---------- the map's place, in turn ---------- */

/* The map holds its place for a minute, then the moon and the night sky
   have it for twenty seconds each - worked out on the unit, nothing fetched.
   Only with a QTH: both are the view from somewhere. The night sky only once
   the sun is down: a chart of stars the sun hides is no use to anybody. The
   setting turns it off, and the map stays. */
const MAP_HOLD_S = 60, SCREEN_HOLD_S = 20;
let ckScreen = 'map', ckScreenSince = Date.now(), ckSky = null, ckSkyAt = 0;
/* Laid over a page (elmer.js, StationClock: the quiet spell, or the clocks
   in the bar) it is a screen saver, and a touch anywhere takes it away.
   Opened as a page of its own - the Station clock button - it is there to be
   looked at: a bar on the map steps between its screens, holds one, and
   returns (ckBar). */
const OVER = new URLSearchParams(location.search).has('over') && window.parent !== window;
const BY_BUTTON = !OVER;
let ckHeld = false;          // a screen chosen by hand stays until Resume
let ckLarge = false;         // the map across the screen, the panels set aside (ckLargeSet)
let ckMoonImg = null, ckMoonKey = '';
let ckDrap = null;
let ckRadar = null, ckRadarImg = null, ckRadarKey = '', ckWarn = null;
let ckQuakes = null, ckVolcanoes = null;
// The reach maps of the bands that carry the path to a far quake or volcano, by band (ckFarReachLoad).
const ckFarReach = {};
let ckClouds = null, ckCloudImg = null, ckCloudKey = '';
let ckLightning = null;
let ckAurora = null, ckAuroraImg = null, ckAuroraKey = '';
let ckPins = [], ckPinKey = '';   // the parks the panel shows, marked on the map (fit)
let ckReach = null, ckReachBand = CK.reach_band || '20m', ckReachField = null, ckSpots = null, ckReachAnt = '';
// The movement (ckMoving): the past pictures of the radar and the clouds,
// by screen, each {times, imgs: {key: Image}}, the last of the times the newest.
const ckMove = {radar: {times: [], imgs: {}}, clouds: {times: [], imgs: {}}};

/* The moon's face from the unit (/api/clock/moon.png): NASA's LRO map on a
   sphere turned to tonight's libration and lit from the sun's side, renewed
   every ten minutes as the server renews it. */
function moonPicture() {
  const now = new Date(), key = now.toISOString().slice(0, 15);
  if (key !== ckMoonKey) {
    ckMoonKey = key;
    const img = new Image();
    img.onload = () => { ckMoonImg = window.ckMoonImg = img; if (ckScreen === 'moon') drawScreen(); };
    img.src = '/api/clock/moon.png?at=' + encodeURIComponent(key);
  }
  return ckMoonImg;
}

function ckScreens() {
  const list = ['map'];
  // HF absorption, when something is being absorbed: a quiet sun is a line
  // in the sky panel instead (drap.QUIET_MHZ).
  if (ckDrap && ckDrap.ok && !ckDrap.quiet) list.push('drap');
  // Radar round the QTH, when there is rain or snow on it, lightning, or a
  // warning out with an area to shade: a clear, quiet sky is a line in the
  // sky panel instead (loadRadar, paintSky).
  if (CK.screens.radar && ckRadar && ckRadar.ok && (ckRadar.wet || ckStrikes().length || ckMapped().length) && ckRadarImg)
    list.push('radar');
  // An earthquake a station could help with, or one shaking the QTH
  // (loadQuakes): the screen comes before the weather's, because it is rarer
  // and matters more when it comes.
  if (CK.screens.quakes && ckQuake()) list.splice(1, 0, 'quake');
  // A volcano at WATCH or ORANGE and up, the same way (loadVolcanoes).
  if (CK.screens.volcanoes && ckVolcano()) list.splice(list.includes('quake') ? 2 : 1, 0, 'volcano');
  // The world's cloud, whenever there is a picture: there is always cloud.
  if (CK.screens.clouds && ckClouds && ckClouds.ok && ckCloudImg) list.push('clouds');
  // Where the focal band reaches from here now: whenever there is a map of
  // it, which needs a QTH and, on HF, a reading of the sky (loadReach).
  if (CK.screens.reach && ckReach && ckReach.ok && ckClock && ckClock.located) list.push('reach');
  if (ckClock && ckClock.located) {
    // The moon only when there is one to look at or work: up, rising
    // within the hour, or a sked window open or opening (moon_screen).
    if (CK.screens.moon && ckClock.moon_view && ckClock.moon_view.show) list.push('moon');
    // The stars only once the sun is down, at the QTH.
    if (CK.screens.sky && ckClock.sun && ckClock.sun.altitude < 0) list.push('sky');
  }
  return list;
}

function drawScreen() {
  ckDrawnWords = ckWordsLevel(); ckDrawnShort = ckDrawnWords !== 'full';
  if (ckScreen === 'reach' && ckReach && ckReach.ok) drawReach();
  else if (ckScreen === 'drap' && ckDrap && ckDrap.ok) drawDrap();
  else if (ckScreen === 'radar' && ckRadar && ckRadar.ok && ckRadarImg) drawRadar();
  else if (ckScreen === 'quake' && ckQuake()) drawQuake();
  else if (ckScreen === 'volcano' && ckVolcano()) drawVolcano(ckVolcano());
  else if (ckScreen === 'clouds' && ckClouds && ckClouds.ok && ckCloudImg) drawClouds();
  else if (ckScreen === 'moon' && ckClock && ckClock.moon_view) drawMoon();
  else if (ckScreen === 'sky' && ckSky && ckSky.located) drawSky();
  else drawMap();
}

async function loadSky() {
  try {
    const r = await fetch('/api/clock/sky');
    if (!r.ok) throw new Error(r.status);
    ckSky = await r.json();
    ckSkyAt = Date.now();
  } catch (e) {
    console.warn('station clock: /api/clock/sky did not answer: ' + e);
  }
  if (ckScreen === 'sky') drawScreen();
}

function ckShow(name) {
  ckScreen = name; ckScreenSince = Date.now();
  if (name === 'sky' && Date.now() - ckSkyAt > 60 * 1000) loadSky();
  drawScreen();
  ckBar();
  alertsFollow();
}
window.ckShow = ckShow;

/* The words on a screen: in full when it comes up, then, after eight
   seconds, only the vital lines - what is at the QTH, what is near, and
   how old the picture is - so the map has the room back. The explanations
   do not change from one turn to the next; what they explain is on the
   Station clock page. Each time a screen comes round it is explained again,
   because who is looking at a screen saver changes. Opened by the button,
   a tap on the map brings the full words back for another eight seconds.
   An old picture, or a source that has stopped answering, is said in full
   either way.
   Then, twenty seconds after the screen came up - a screen's whole turn, so
   only the map and a screen held see it - the box of words over a map goes
   altogether, faded out as the short words fade in, and the map is whole
   (Scott, 2026-12-06). A tap brings the full words back, and they go the
   same way again; an old picture or a source not answering keeps its box.
   The scales stay: they say what the colors mean. */
const WORDS_FULL_MS = 8000, WORDS_GONE_MS = 20000;
let ckWordsUntil = 0, ckDrawnShort = false, ckDrawnWords = 'full';
function ckWordsLevel() {
  const now = Date.now(), since = now - Math.max(ckScreenSince, ckWordsUntil - WORDS_FULL_MS);
  return since < WORDS_FULL_MS || now < ckWordsUntil ? 'full' : since < WORDS_GONE_MS ? 'short' : 'gone';
}
function ckShort() { return ckWordsLevel() !== 'full'; }
/* Whether a screen's box of words is left off now: it has gone, and the
   screen has nothing old or failing to say. */
function ckGone(stale) { return !stale && ckWordsLevel() === 'gone'; }

/* From the full words to the short, or back: the screen as it was is laid
   over the map and faded out over a second, over the screen redrawn - one
   redraw, not one a frame, which a Pi drawing the night would feel. */
function ckFadeWords() {
  const canvas = document.getElementById('ck-canvas');
  let over = document.getElementById('ck-fade');
  if (!over) {
    over = document.createElement('canvas');
    over.id = 'ck-fade';
    over.setAttribute('aria-hidden', 'true');
    canvas.parentNode.insertBefore(over, canvas.nextSibling);
  }
  over.width = canvas.width; over.height = canvas.height;
  over.style.width = canvas.style.width; over.style.height = canvas.style.height;
  over.style.left = canvas.offsetLeft + 'px'; over.style.top = canvas.offsetTop + 'px';
  over.getContext('2d').drawImage(canvas, 0, 0);
  over.style.transition = 'none'; over.style.opacity = '1'; over.hidden = false;
  void over.offsetWidth;
  drawScreen();
  over.style.transition = 'opacity 1s ease'; over.style.opacity = '0';
  clearTimeout(ckFadeWords.done);
  ckFadeWords.done = setTimeout(() => { over.hidden = true; }, 1100);
}

function turnScreens() {
  const list = ckScreens();
  // A screen with nothing left to show - the moon set, the sun up on the
  // sky - gives way to the map, and a hold on it ends with it: what was
  // held is gone.
  if (!list.includes(ckScreen)) { ckHeld = false; ckShow('map'); return; }
  ckBar();
  if (ckWordsLevel() !== ckDrawnWords) ckFadeWords();
  if (ckHeld) return;
  const hold = (ckScreen === 'map' ? MAP_HOLD_S : SCREEN_HOLD_S) * 1000;
  if (list.length < 2 || Date.now() - ckScreenSince < hold) return;
  ckShow(list[(list.indexOf(ckScreen) + 1) % list.length]);
}

/* ---------- by hand: the bar on the map ---------- */

/* Opened by the Station clock button: the screens there are now, by name,
   with the one showing lit; arrows and a swipe on the map step between them;
   Hold keeps the one showing and Resume starts the turn again from it;
   About opens what the screen showing is, on the Station clock page; and
   Return goes back. A screen chosen by hand is held - it was chosen to be
   looked at. The bar fades after ten seconds without a touch, so the map is
   the map again, and comes back at the next. The screens are the turn's own
   (ckScreens): no sky by day, no moon when there is none to see. */
const SCREEN_NAMES = {map: 'Map', quake: 'Quake', volcano: 'Volcano', reach: 'Reach', drap: 'Absorption', radar: 'Radar', clouds: 'Clouds', moon: 'Moon', sky: 'Sky'};
// Each screen's and each panel's topic on the Station clock page, which
// explains it and holds its switches (clock_guide.html).
const SCREEN_TOPIC = {map: 'map', quake: 'quakes', volcano: 'volcanoes', reach: 'reach', drap: 'absorption', radar: 'weather', clouds: 'clouds', moon: 'sun', sky: 'stars'};
const PANEL_TOPIC = {'ck-head': 'clocks', 'ck-bands': 'bands', 'ck-sky': 'sky', 'ck-eme': 'eme', 'ck-sun': 'sun',
                     'ck-spots': 'parks', 'ck-beacons': 'beacons', 'ck-alerts': 'alerts'};
function ckAbout(topic) { location.href = '/clock/guide#topic-' + topic; }
const BAR_FADE_S = 10;

function ckBar() {
  const bar = document.getElementById('ck-ctl');
  if (!BY_BUTTON || !bar) return;
  const list = ckScreens(), key = list.join() + '|' + ckScreen + '|' + ckHeld;
  if (key === ckBar.key) return;
  ckBar.key = key;
  const many = list.length > 1;
  bar.querySelectorAll('.ck-step, #ck-hold').forEach(b => { b.hidden = !many; });
  const names = bar.querySelector('.ck-names');
  names.hidden = !many;
  names.innerHTML = list.map(s => '<button type="button" data-screen="' + s + '" aria-pressed="' +
    (s === ckScreen) + '">' + SCREEN_NAMES[s] + '</button>').join('');
  const hold = document.getElementById('ck-hold');
  hold.textContent = ckHeld ? 'Resume' : 'Hold';
  hold.setAttribute('aria-pressed', String(ckHeld));
  hold.title = ckHeld ? 'Start the turn again from this screen' : 'Keep this screen';
}

function ckStep(by) {
  const list = ckScreens();
  if (list.length < 2) return;
  const i = Math.max(0, list.indexOf(ckScreen));
  ckHeld = true;
  ckShow(list[(i + by + list.length) % list.length]);
}

function ckHold() {
  ckHeld = !ckHeld;
  // Resumed, the screen showing has its whole time before the next.
  if (!ckHeld) ckScreenSince = Date.now();
  ckBar();
}

/* Large: the map across the screen under the clocks, the panels set aside,
   and the turn, the steps and Hold just as they were. Kept in this browser,
   because it is a choice about this screen: a seven-inch screen in the
   truck may want it while the monitor in the shack does not. */
const LARGE_KEY = 'elmer.clock.large';
function ckLargeSet(on) {
  ckLarge = !!on;
  document.getElementById('ck').classList.toggle('large', ckLarge);
  const b = document.getElementById('ck-large');
  if (b) {
    b.setAttribute('aria-pressed', String(ckLarge));
    b.title = ckLarge ? 'Put the panels back beside the map' : 'The map across the screen, under the clocks';
  }
  try { localStorage.setItem(LARGE_KEY, ckLarge ? '1' : '0'); } catch (e) { /* private browsing */ }
  layout();
}
window.ckLargeSet = ckLargeSet;

/* Moving a world map to where the operator wants it (Scott, 2026-12-06):
   dragged by the right mouse button, or two fingers, since one finger's
   sideways swipe turns the screens and a tap on a clock over a page goes
   back to the page; drawn nearer or farther by the wheel, or two fingers
   pinched, about the place under them. Kept when it is let go - the
   center to the whole degree - for the screen it was moved on. A right
   double-click puts that screen back on the QTH, whole. */
let ckDrag = null, ckDragEnded = 0, ckRightAt = 0;
// The view that keeps the place that was at `from` under `to`, at `zoom`.
function ckViewHolding(v0, from, to, zoom, w, h) {
  const lon = v0.lon + (from[0] - w / 2) / (w * v0.zoom) * 360, lat = v0.lat - (from[1] - h / 2) / (h * v0.zoom) * 180;
  zoom = Math.max(1, Math.min(ZOOM_MOST, zoom));
  return {lon: lon - (to[0] - w / 2) / (w * zoom) * 360, zoom,
          lat: ckLatFits(lat + (to[1] - h / 2) / (h * zoom) * 180, zoom)};
}
// As kept: the center to the whole degree, the nearness to two places.
function ckViewKept(v) {
  const zoom = Math.round(v.zoom * 100) / 100;
  return {lon: ((Math.round(v.lon) + 180) % 360 + 360) % 360 - 180, zoom, lat: Math.round(ckLatFits(v.lat, zoom))};
}
function ckDragWire() {
  const canvas = document.getElementById('ck-canvas');
  canvas.style.touchAction = 'pan-y';
  canvas.addEventListener('contextmenu', e => { if (ckWorldScreen(ckScreen)) e.preventDefault(); });
  const touches = new Map();
  const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const mean = () => { const p = [...touches.values()]; return [p.reduce((a, x) => a + x[0], 0) / p.length, p.reduce((a, x) => a + x[1], 0) / p.length]; };
  const spread = () => { const [a, b] = [...touches.values()]; return Math.max(1, Math.hypot(a[0] - b[0], a[1] - b[1])); };
  const size = () => [canvas.clientWidth || 1, canvas.clientHeight || 1];
  const redraw = d => { if (!d.frame) d.frame = requestAnimationFrame(() => { d.frame = 0; if (ckScreen === d.screen) drawScreen(); }); };
  const start = (p, apart) => {
    ckDrag = {screen: ckScreen, p0: p, apart0: apart || 1, v0: ckViewOf(ckScreen), had: ckCenters[ckScreen], moved: false, frame: 0};
  };
  const move = (p, apart) => {
    const d = ckDrag, [w, h] = size();
    if (Math.hypot(p[0] - d.p0[0], p[1] - d.p0[1]) > 3 || Math.abs((apart || 1) / d.apart0 - 1) > 0.03) d.moved = true;
    ckCenters[d.screen] = ckViewHolding(d.v0, d.p0, p, d.v0.zoom * (apart || 1) / d.apart0, w, h);
    redraw(d);
  };
  const end = () => {
    const d = ckDrag;
    ckDrag = null; ckDragEnded = Date.now();
    touches.clear();
    if (!d) return;
    if (!d.moved) {                       // a press, not a drag: as it was
      if (d.had == null) delete ckCenters[d.screen]; else ckCenters[d.screen] = d.had;
      return;
    }
    ckCenters[d.screen] = ckViewKept(ckCenters[d.screen]);
    ckKeepCenter(d.screen, ckCenters[d.screen]);
    drawScreen();
  };
  canvas.addEventListener('pointerdown', e => {
    if (!ckWorldScreen(ckScreen)) return;
    if (e.pointerType === 'touch') {
      touches.set(e.pointerId, at(e));
      if (touches.size === 2 && !ckDrag) start(mean(), spread());
    } else if (e.button === 2) {
      // Twice quickly, without moving: back on the QTH, whole.
      if (Date.now() - ckRightAt < 400) {
        ckRightAt = 0;
        delete ckCenters[ckScreen];
        ckKeepCenter(ckScreen, null);
        drawScreen();
        return;
      }
      ckRightAt = Date.now();
      // Kept moving the map when the pointer leaves it; a pointer the browser no longer knows cannot be.
      try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* dragged on the canvas alone */ }
      start(at(e));
    }
  });
  canvas.addEventListener('pointermove', e => {
    if (!ckDrag) return;
    if (e.pointerType === 'touch') {
      if (!touches.has(e.pointerId)) return;
      touches.set(e.pointerId, at(e));
      if (touches.size >= 2) move(mean(), spread());
    } else move(at(e));
    if (ckDrag && ckDrag.moved) ckRightAt = 0;
  });
  ['pointerup', 'pointercancel'].forEach(ev => canvas.addEventListener(ev, e => {
    if (e.pointerType === 'touch') {
      touches.delete(e.pointerId);
      if (ckDrag && touches.size < 2) end();
    } else if (ckDrag) end();
  }));
  // The wheel: nearer turned toward you, about the place under the pointer;
  // kept once the wheel has been still a moment.
  let resting = null;
  canvas.addEventListener('wheel', e => {
    if (!ckWorldScreen(ckScreen) || ckDrag) return;
    e.preventDefault();
    const [w, h] = size(), p = at(e), v0 = ckViewOf(ckScreen), screen = ckScreen;
    const steps = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
    ckCenters[screen] = ckViewHolding(v0, p, p, v0.zoom * Math.exp(-steps * 0.0015), w, h);
    drawScreen();
    clearTimeout(resting);
    resting = setTimeout(() => {
      ckCenters[screen] = ckViewKept(ckCenters[screen]);
      ckKeepCenter(screen, ckCenters[screen]);
    }, 600);
  }, {passive: false});
}

function ckKeepCenter(screen, view) {
  alertsFollow();
  const body = {clock_centers: {}};
  body.clock_centers[screen] = view ? {lon: view.lon, lat: view.lat, zoom: view.zoom} : null;
  fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})
    .catch(e => console.warn('station clock: where the map is centered was not kept: ' + e));
}

function ckBarWire() {
  const bar = document.getElementById('ck-ctl'), canvas = document.getElementById('ck-canvas');
  bar.hidden = false;
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.screen) { ckHeld = true; ckShow(b.dataset.screen); }
    else if (b.dataset.go) ckStep(Number(b.dataset.go));
    else if (b.id === 'ck-hold') ckHold();
    else if (b.id === 'ck-large') ckLargeSet(!ckLarge);
    else if (b.id === 'ck-about') ckAbout(SCREEN_TOPIC[ckScreen] || 'map');
    else if (b.id === 'ck-return') leave();
  });
  // A tap on a panel, or on the clocks, opens its topic on the Station
  // clock page; that page's Back comes here again.
  document.getElementById('ck').classList.add('asks');
  document.getElementById('ck').addEventListener('click', e => {
    // A band tapped is the focal band: its reach, held on the map.
    const row = e.target.closest('.ck-band[data-band]');
    if (row) { ckPickBand(row.dataset.band); return; }
    // An alert with a screen of its own - the radar, the quake, the volcano - shows it, held.
    const line = e.target.closest('.ck-alert-line[data-screen]');
    if (line && ckScreens().includes(line.dataset.screen)) { ckHeld = true; ckShow(line.dataset.screen); return; }
    const part = e.target.closest('.ck-p, #ck-head');
    if (part && PANEL_TOPIC[part.id] && !e.target.closest('a, button')) ckAbout(PANEL_TOPIC[part.id]);
  });
  let fade = null;
  const wake = () => {
    bar.classList.remove('faded');
    clearTimeout(fade);
    fade = setTimeout(() => bar.classList.add('faded'), BAR_FADE_S * 1000);
  };
  ['pointerdown', 'pointermove', 'keydown'].forEach(ev => document.addEventListener(ev, wake, {passive: true}));
  wake();
  // A swipe across the map: right to left for the next, as a page turns.
  let from = null;
  canvas.style.touchAction = 'pan-y';
  canvas.addEventListener('pointerdown', e => { from = e.button === 0 && !ckDrag ? [e.clientX, e.clientY] : null; });
  canvas.addEventListener('pointerup', e => {
    // A drag of the map, by two fingers, is not a swipe when they lift.
    if (!from || ckDrag || Date.now() - ckDragEnded < 400) { from = null; return; }
    const dx = e.clientX - from[0], dy = e.clientY - from[1];
    from = null;
    if (Math.abs(dx) > 40 && Math.abs(dx) > 1.5 * Math.abs(dy)) ckStep(dx < 0 ? 1 : -1);
    // A tap, not a swipe: the screen's full words, for another eight seconds.
    else if (Math.abs(dx) < 10 && Math.abs(dy) < 10) {
      ckWordsUntil = Date.now() + WORDS_FULL_MS;
      if (ckDrawnWords !== 'full') ckFadeWords();
    }
  });
  canvas.addEventListener('pointercancel', () => { from = null; });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') leave();
    else if (e.key === 'ArrowRight') ckStep(1);
    else if (e.key === 'ArrowLeft') ckStep(-1);
    else if ((e.key === 'l' || e.key === 'L') && !e.ctrlKey && !e.metaKey && !e.altKey && !tall()) ckLargeSet(!ckLarge);
    // (A space on a button presses that button.)
    else if (e.key === ' ' && !(e.target instanceof Element && e.target.closest('button'))) { e.preventDefault(); ckHold(); }
  });
  ckBar();
  let large = false;
  try { large = localStorage.getItem(LARGE_KEY) === '1'; } catch (e) { /* private browsing */ }
  ckLargeSet(large);
}
window.ckStep = ckStep;
window.ckHold = ckHold;
window.ckAbout = ckAbout;

/* Lines of words beside a picture on the canvas: a title, then the rest.
   Dry, it only measures: the height the lines would take. */
function canvasWords(ctx, x, y, width, lines, size, dry) {
  ctx.textAlign = 'left'; ctx.textBaseline = 'top';
  let at = y;
  lines.forEach(line => {
    if (line == null || line === false) return;       // a line with nothing to say
    if (!line) { at += size * 0.6; return; }           // '' is a gap
    // A plain string is a line of text. (Not line.big on it: strings carry
    // the old HTML methods big() and small(), so that is always "true".)
    const o = typeof line === 'string' ? {text: line} : line;
    const big = !!o.big, small = !!o.small, text = o.text;
    ctx.font = (big ? '600 ' + Math.round(size * 1.5) : '400 ' + Math.round(small ? size * 0.8 : size)) + 'px sans-serif';
    ctx.fillStyle = o.color || (big ? '#f3f6ff' : small ? 'rgba(200,210,225,.7)' : 'rgba(225,232,242,.92)');
    // Wrap at the column's width, a word at a time.
    let row = '';
    String(text).split(' ').forEach(word => {
      const tryRow = row ? row + ' ' + word : word;
      if (ctx.measureText(tryRow).width > width && row) {
        if (!dry) ctx.fillText(row, x, at);
        at += (big ? size * 1.6 : size * 1.3); row = word;
      } else row = tryRow;
    });
    if (row) { if (!dry) ctx.fillText(row, x, at); at += (big ? size * 1.7 : size * 1.35); }
  });
  return at - y;
}

/* ---------- HF absorption: NOAA SWPC's D-RAP ---------- */

const HF_BANDS = [['160 m', 1.8], ['80 m', 3.5], ['60 m', 5.33], ['40 m', 7.0], ['30 m', 10.1], ['20 m', 14.0],
                  ['17 m', 18.068], ['15 m', 21.0], ['12 m', 24.89], ['10 m', 28.0]];
const DRAP_TOP = 30;

/* A color for a frequency: dark red at 160 m's edge to white-hot at 30 MHz.
   Brighter is worse, so it still reads in night vision's reds. */
function drapColor(mhz, alpha) {
  const t = Math.max(0, Math.min(1, (mhz - 1.8) / (DRAP_TOP - 1.8)));
  const stops = [[0, [140, 25, 25]], [0.35, [225, 105, 30]], [0.7, [250, 215, 70]], [1, [255, 255, 235]]];
  let k = 1;
  while (k < stops.length - 1 && t > stops[k][0]) k++;
  const [t0, c0] = stops[k - 1], [t1, c1] = stops[k], f = (t - t0) / (t1 - t0 || 1);
  const c = c0.map((v, i) => Math.round(v + (c1[i] - v) * f));
  return 'rgba(' + c.join(',') + ',' + alpha + ')';
}

async function loadDrap() {
  if (!CK.fetch || !CK.drap) return;
  try {
    const r = await fetch('/api/clock/drap');
    if (!r.ok) throw new Error(r.status);
    ckDrap = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/drap did not answer: ' + e);
    return;
  }
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  if (ckScreen === 'drap') drawScreen();
}

/* A scale in the bottom corner, moved up clear of the bar on the map when
   the bar reaches that far across: with Large on it, it covered the scale's
   words on a wide map. `x` is where the scale starts across, `y` where it
   would sit, and `below` how far its backing runs under y. */
function ckOverBar(x, y, below) {
  const bar = document.getElementById('ck-ctl'), canvas = document.getElementById('ck-canvas');
  if (!BY_BUTTON || !bar || bar.hidden) return y;
  const b = bar.getBoundingClientRect(), c = canvas.getBoundingClientRect();
  if (!b.width || b.right - c.left < x - 12) return y;
  return Math.min(y, b.top - c.top - 6 - below);
}

function drawDrap() {
  drawMap();
  const {ctx, w, h, canvas} = ckCanvas.last;
  const d = ckDrap;
  canvas.setAttribute('aria-label', 'HF absorption now, from NOAA SWPC D-RAP');
  const X = ckX(w), Y = ckY(h);
  // One pixel a cell, then drawn over the whole map smoothed, as the night
  // is: the cells are centered from 89 to -89 and -178 to 178, so the grid
  // covers the world exactly, and its edges come out soft rather than as a
  // staircase of boxes with seams between them.
  const field = document.createElement('canvas');
  field.width = d.lons.length; field.height = d.lats.length;
  const fx = field.getContext('2d'), px = fx.createImageData(field.width, field.height);
  d.grid.forEach((row, i) => row.forEach((mhz, j) => {
    if (mhz < 1.8) return;
    const c = drapColor(mhz, 1).match(/\d+/g).map(Number), k = 4 * (i * field.width + j);
    px.data[k] = c[0]; px.data[k + 1] = c[1]; px.data[k + 2] = c[2]; px.data[k + 3] = 158;
  }));
  fx.putImageData(px, 0, 0);
  ctx.imageSmoothingEnabled = true;
  ckWorld(ctx, w, () => ctx.drawImage(field, 0, 0, w, h), h);
  if (ckClock && ckClock.located) {
    const size = Math.max(12, w / 38);
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = '#ffffff'; ctx.fillText('\u25ef', X(ckClock.lon), Y(ckClock.lat));
  }
  // The scale, bottom right.
  const bw = w * 0.26, bh = Math.max(6, h / 60), bx = w - bw - w * 0.03;
  const by = ckOverBar(bx, h - bh - h * 0.07, bh + Math.max(9, h / 40) * 1.5);
  const size = Math.max(9, h / 40);
  ctx.fillStyle = 'rgba(3,6,10,.72)'; ctx.fillRect(bx - size * 0.6, by - size * 1.9, bw + size * 1.2, bh + size * 3.4);
  for (let x = 0; x < bw; x++) { ctx.fillStyle = drapColor(1.8 + (DRAP_TOP - 1.8) * x / bw, 1); ctx.fillRect(bx + x, by, 1.2, bh); }
  ctx.font = size + 'px sans-serif'; ctx.fillStyle = 'rgba(225,232,242,.92)'; ctx.textBaseline = 'top'; ctx.textAlign = 'center';
  [2, 5, 10, 20, 30].forEach(f => ctx.fillText(String(f), bx + bw * (f - 1.8) / (DRAP_TOP - 1.8), by + bh + 2));
  ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
  ctx.fillText('MHz losing 1 dB or more', bx, by - 3);
  // The words, top left, on a backing.
  const lost = d.here != null ? HF_BANDS.filter(([, f]) => f < d.here).map(([b]) => b) : null;
  const short = ckShort();
  const lines = [{text: 'HF absorption now', big: true},
    short ? null : {text: 'Each color is the highest frequency there that loses 1 dB going through the D layer; every band below it loses more. ' +
           'The thin line is where the sun is rising or setting now.', small: true},
    lost == null ? null : lost.length ? 'At your QTH: up to ' + d.here.toFixed(1) + ' MHz - ' + lost.join(', ')
                                      : 'At your QTH: none',
    d.xray && (!short || d.xray_warning) ? 'X-rays: ' + d.xray + (d.xray_warning ? ' - ' + d.xray_warning : '') : null,
    d.proton && (!short || d.proton_warning) ? 'Protons: ' + d.proton + (d.proton_warning ? ' - ' + d.proton_warning : '') : null,
    !short && d.recovery && !/no estimate/i.test(d.recovery) ? 'Recovery expected: ' + d.recovery : null,
    {text: (short ? 'D-RAP, ' : 'NOAA SWPC D-RAP, valid ') + when(d.valid) + (d.age_minutes > 30 ? ' (' + ageWords(d.age_minutes) + ' old' +
           (d.failing_since ? '; NOAA has not answered since ' + when(d.failing_since) : '') + ')' : ''), small: true}];
  // In whichever corner keeps the QTH in sight and covers least of the
  // absorption, so the words never sit over what they describe.
  const tsize = Math.max(10, h / 30), tw = w * 0.4;
  const th = canvasWords(ctx, 0, 0, tw, lines, tsize, true);
  const boxW = tw + tsize * 1.2, boxH = th + tsize, m = w * 0.02;
  const corners = [[m, h * 0.04], [w - boxW - m, h * 0.04], [m, h - boxH - h * 0.12], [w - boxW - m, h - boxH - h * 0.2]];
  const cost = ([x, y]) => {
    let c = 0;
    if (ckClock && ckClock.located) {
      const qx = X(ckClock.lon), qy = Y(ckClock.lat);
      if (qx > x - 12 && qx < x + boxW + 12 && qy > y - 12 && qy < y + boxH + 12) c += 1e6;
    }
    d.grid.forEach((row, i) => row.forEach((mhz, j) => {
      const cx = X(d.lons[j]), cy = Y(d.lats[i]);
      if (mhz >= 1.8 && cx > x && cx < x + boxW && cy > y && cy < y + boxH) c += mhz;
    }));
    return c;
  };
  if (ckGone(d.age_minutes > 30 || d.failing_since)) return;
  const [bx0, by0] = corners.reduce((a, b) => cost(b) < cost(a) ? b : a);
  ctx.fillStyle = 'rgba(3,6,10,.78)'; ctx.fillRect(bx0, by0, boxW, boxH);
  canvasWords(ctx, bx0 + tsize * 0.6, by0 + tsize * 0.5, tw, lines, tsize);
}

/* ---------- where the focal band reaches ---------- */

/* The Band Plan's reach map, on the clock's own map (Scott, 2026-12-03):
   where the focal band - the one last pressed on the Band Plan, or tapped
   here in the bands panel - reaches from the QTH now, in the band's own
   color, brighter where it is better. The server works it out from the
   reading every page has, keeps it ten minutes, and costs a Pi about a
   second; asked for here every ten minutes and when the band changes, as
   the Band Plan asks for it. 6 m and 2 m have no forecast, so for them it
   is who is on the band now - heard here and spotted - as on the Band Plan.

   It is drawn for the station's antenna, kept with the account (the one the
   Band Plan and the Lab set), and says which; with none, for the sky alone. */
const SPOTS_ONLY = ['6m', '2m'];
const REACH_WORDS = {
  '6m': '6 m has no forecast: past line of sight it opens by sporadic E, meteor scatter and, near the top of the ' +
        'sun\'s cycle, the F layer. The spots are the evidence: a cluster several hundred to about 1,400 miles off is ' +
        'sporadic E open that way.',
  '2m': '2 m has no forecast: past line of sight it is carried by ducting, now and then sporadic E, meteor scatter ' +
        'and aurora. The spots show what is getting through now; most 2 m contacts are line of sight, or a repeater.'};
const bandWords = key => String(key || '').replace(/^(\d+(?:\.\d+)?)(c?m)$/, '$1 $2');

/* The bands that reach a far place, best chance first, in the words the
   server gave each score (quakes.REACH_WORDS): "30 m good, 40 m and 80 m
   fair, 160 m worth trying". Bands with the same words are said together,
   in their order. At most `most` of them. */
function reachList(reach, most) {
  const groups = [];
  (reach || []).slice(0, most || 6).forEach(r => {
    const last = groups[groups.length - 1];
    if (last && last.words === r.words) last.bands.push(bandWords(r.band));
    else groups.push({words: r.words, bands: [bandWords(r.band)]});
  });
  return groups.map(g => (g.bands.length > 1 ? g.bands.slice(0, -1).join(', ') + ' and ' + g.bands[g.bands.length - 1]
    : g.bands[0]) + ' ' + g.words).join(', ');
}

// The Band Plan's names for them (its antenna list).
const ANTENNA_WORDS = {dipole: 'a dipole', invertedv: 'an inverted V', efhw: 'an end-fed half wave', bowtie: 'a bowtie dipole', loop: 'a loop', quarter: 'a quarter-wave vertical', fiveeighth: 'a 5/8-wave vertical', jpole: 'a J-pole', groundplane: 'a ground plane', whip: 'a vehicle whip', whipdipole: 'a hamstick dipole', screwdriver: 'a screwdriver antenna', yagi: 'a Yagi', moxon: 'a Moxon', hexbeam: 'a hexbeam', quad: 'a quad', phased2: 'two phased verticals', foursquare: 'a 4-square', deltaloop: 'a delta loop', collinear: 'a collinear vertical', duck: 'a handheld\'s rubber duck', vbeam: 'a V-beam', rhombic: 'a rhombic', tefv: 'a terminated end-fed vee', termsloper: 'a terminated sloping wire'};

/* The station's antenna, kept with the account: as the page came, then as
   the minute answer has it, so one changed in the Lab on a phone reaches the
   clock; this browser's own copy only where the account has none. */
function ckStationAntenna() {
  const kept = ckClock && 'station_antenna' in ckClock ? ckClock.station_antenna : CK.station_antenna;
  if (kept && kept.kind && kept.kind !== 'none') return kept;
  try {
    const a = JSON.parse(localStorage.getItem('elmer.station.antenna') || 'null');
    return a && a.kind && a.kind !== 'none' ? a : null;
  } catch (e) { return null; }
}

/* What the reach map is asked for: the band, and the antenna it is drawn for. */
function ckReachQuestion() {
  const band = ckReachBand, ask = {band: band};
  const ant = ckStationAntenna();
  if (ant && !SPOTS_ONLY.includes(band)) {
    ask.antenna = ant.kind;
    if (ant.height_ft) ask.height = ant.height_ft;
    if (ant.heading_deg != null && ant.heading_deg !== '') ask.heading = ant.heading_deg;
    if (ant.ground) ask.ground = ant.ground;
    if (ant.length_ft) ask.length = ant.length_ft;
    if (ant.ends_ft != null) ask.ends = ant.ends_ft;
  }
  return ask;
}
const ckReachAsk = () => JSON.stringify(ckReachQuestion());

async function loadReach() {
  const band = ckReachBand;
  if (!CK.screens.reach) return;
  const ask = ckReachQuestion();
  const ant = ckStationAntenna();
  let d;
  try {
    const r = await fetch('/api/bandplan/reach?' + new URLSearchParams(ask), {cache: 'no-store'});
    d = await r.json();
  } catch (e) {
    console.warn('station clock: the reach map did not answer: ' + e);
    return;
  }
  if (band !== ckReachBand) return;            // another band was picked meanwhile
  d.band_key = band;
  d.antenna_kind = ask.antenna ? ant : null;
  ckReachAnt = JSON.stringify(ask);
  ckReach = d; ckReachField = null;
  if (d.ok && d.spots_only) {
    try { ckSpots = await (await fetch('/api/spots', {cache: 'no-store'})).json(); } catch (e) { ckSpots = null; }
  }
  if (!d.ok) console.warn('station clock: no reach map for ' + band + ': ' + (d.error || 'no answer'));
  if (ckOutlook) paintBands(ckOutlook);
  ckBar();
  if (ckScreen === 'reach') drawScreen();
}

/* A band tapped in the bands panel - on a clock opened by its button, or
   over a page, where a tap anywhere else goes back to the page (Scott,
   2026-12-06) - is the account's focal band from now on, here and on the
   Band Plan, and its reach is held on the map. */
function ckPickBand(key) {
  if (!CK.screens.reach) return;
  if (key !== ckReachBand) {
    ckReachBand = key;
    ckReach = null; ckReachField = null;
    fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({focus_band: key})})
      .catch(e => console.warn('station clock: the focal band was not kept: ' + e));
    if (ckOutlook) paintBands(ckOutlook);
    loadReach().then(() => { if (ckReach && ckReach.ok) { ckHeld = true; ckShow('reach'); } });
    return;
  }
  if (ckReach && ckReach.ok) { ckHeld = true; ckShow('reach'); }
}
window.ckPickBand = ckPickBand;

function hexRGB(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
  return m ? [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16)) : [120, 200, 255];
}

function cubic(p0, p1, p2, p3, t) {
  return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t);
}

/* The score at a point, a cubic pass across the nearest cells, as the Band
   Plan reads its map (reachAt in bandplan.js): the world grid wraps. */
function reachAt(d, lat, lon) {
  const fy = (d.lat0 - lat) / d.step, fx = ((((lon - d.lon0) % 360) + 360) % 360) / d.step;
  const y1 = Math.floor(fy), x1 = Math.floor(fx), ty = fy - y1, tx = fx - x1;
  const rows = d.rows, cols = d.cols, c = d.cells;
  // The world's grid runs on round the world; a window's stops at its edge.
  const col = d.window ? k => Math.min(cols - 1, Math.max(0, k)) : k => ((k % cols) + cols) % cols;
  const cell = (r, k) => c[Math.min(rows - 1, Math.max(0, r)) * cols + col(k)];
  const row = r => cubic(cell(r, x1 - 1), cell(r, x1), cell(r, x1 + 1), cell(r, x1 + 2), tx);
  return Math.max(0, Math.min(100, cubic(row(y1 - 1), row(y1), row(y1 + 1), row(y1 + 2), ty)));
}

/* The band's reach as a picture a degree a pixel, made once a map: clear
   where the band is shut, the band's color where it reaches, more of it
   where it is better. Smoothed when it is laid over the map, as the night is. */
// From nothing at shut, so the edge of the reach is soft, not a step.
const reachAlpha = t => 0.92 * Math.sqrt(t) * Math.min(1, t / 0.2);

function reachField(d, rgb) {
  const field = document.createElement('canvas');
  field.width = 360; field.height = 180;
  const fx = field.getContext('2d'), px = fx.createImageData(360, 180);
  for (let i = 0; i < 180; i++) {
    for (let j = 0; j < 360; j++) {
      const v = reachAt(d, 89.5 - i, -179.5 + j), k = 4 * (i * 360 + j);
      if (v < 1) continue;
      const t = v / 100, lift = Math.max(0, t - 0.7) / 0.3 * 0.35;  // the best is lifted toward white
      px.data[k] = rgb[0] + (255 - rgb[0]) * lift; px.data[k + 1] = rgb[1] + (255 - rgb[1]) * lift;
      px.data[k + 2] = rgb[2] + (255 - rgb[2]) * lift; px.data[k + 3] = Math.round(255 * reachAlpha(t));
    }
  }
  fx.putImageData(px, 0, 0);
  return field;
}

/* Drawn near, a reach map is asked again for the part in view at a finer
   step, as the Band Plan's is once its zoom settles (bandplan.js,
   bpRefine): the same band, for the same antenna, over the view and a fifth
   more each way. Until it comes, and wherever the view has moved past it,
   the whole world's five-degree cells are drawn, scaled up. Asked once the
   map has been still a moment, never while it is being dragged, and only
   for the screen showing - on demand, as a Pi's work should be. */
const FINE_FROM = 1.8;              // nearer than this, the view is asked for (the Band Plan's)
let ckFine = null, ckFineTimer = null, ckFineAsking = '';
function ckFineCovers(d, v) {
  const halfLat = 90 / v.zoom, spanLon = 360 / v.zoom, top = d.lat0, bottom = d.lat0 - (d.rows - 1) * d.step;
  if (top < Math.min(v.lat + halfLat, 89.5) - 0.01 || bottom > Math.max(v.lat - halfLat, -89.5) + 0.01) return false;
  const dl = ((((v.lon - spanLon / 2) - d.lon0) % 360) + 360) % 360;
  return dl + spanLon <= (d.cols - 1) * d.step + 0.01;
}
// The finer grid for this screen's band and view, or null; asked for when it is not in hand.
function ckFineFor(screen, band, base) {
  const v = ckView;
  if (v.zoom < FINE_FROM || !band || !base || base.spots_only) return null;
  const f = ckFine;
  if (f && f.screen === screen && f.band === band && f.base === base && ckFineCovers(f.d, v)) return f;
  if (!ckDrag) {
    clearTimeout(ckFineTimer);
    ckFineTimer = setTimeout(() => ckRefine(screen, band, base), 400);
  }
  return null;
}
async function ckRefine(screen, band, base) {
  if (ckScreen !== screen || ckDrag) return;
  const v = Object.assign({}, ckView);
  if (v.zoom < FINE_FROM) return;
  const spanLon = 360 / v.zoom, spanLat = 180 / v.zoom;
  const ask = Object.assign(ckReachQuestionFor(band, screen === 'quake' || screen === 'volcano'), {
    top: Math.min(89.5, v.lat + spanLat * 0.6).toFixed(2), bottom: Math.max(-89.5, v.lat - spanLat * 0.6).toFixed(2),
    left: (v.lon - spanLon * 0.6).toFixed(2), span: Math.min(360, spanLon * 1.2).toFixed(2),
    step: v.zoom >= 6 ? 0.5 : v.zoom >= 3 ? 1 : 2.5});
  const key = JSON.stringify(ask);
  if (ckFineAsking === key) return;
  ckFineAsking = key;
  try {
    const d = await (await fetch('/api/bandplan/reach?' + new URLSearchParams(ask), {cache: 'no-store'})).json();
    // An answer for a map changed while it was on its way is not this map.
    if (!d.ok || ckScreen !== screen) return;
    ckFine = {screen, band, base, d, field: null};
    drawScreen();
  } catch (e) {
    console.warn('station clock: the finer reach map did not answer; the whole world\'s stands: ' + e);
  } finally {
    if (ckFineAsking === key) ckFineAsking = '';
  }
}
// The finer grid as a picture, three pixels a cell, in the band's color as reachField draws.
function fineField(d, rgb) {
  const W = Math.max(2, Math.min(900, (d.cols - 1) * 3)), H = Math.max(2, Math.min(600, (d.rows - 1) * 3));
  const spanLon = (d.cols - 1) * d.step, spanLat = (d.rows - 1) * d.step;
  const field = document.createElement('canvas');
  field.width = W; field.height = H;
  const fx = field.getContext('2d'), px = fx.createImageData(W, H);
  for (let i = 0; i < H; i++) {
    for (let j = 0; j < W; j++) {
      const v = reachAt(d, d.lat0 - (i + 0.5) / H * spanLat, d.lon0 + (j + 0.5) / W * spanLon), k = 4 * (i * W + j);
      if (v < 1) continue;
      const t = v / 100, lift = Math.max(0, t - 0.7) / 0.3 * 0.35;
      px.data[k] = rgb[0] + (255 - rgb[0]) * lift; px.data[k + 1] = rgb[1] + (255 - rgb[1]) * lift;
      px.data[k + 2] = rgb[2] + (255 - rgb[2]) * lift; px.data[k + 3] = Math.round(255 * reachAlpha(t));
    }
  }
  fx.putImageData(px, 0, 0);
  return field;
}
/* A band's reach on the map: the finer grid where it is in hand for the
   view, else the whole world's. The window is drawn where it is in the
   world's own x, and once more a world to the left, so a window past the
   date line runs on across it. */
function ckReachLay(ctx, w, h, screen, band, base, coarse) {
  const fine = ckFineFor(screen, band, base);
  ctx.imageSmoothingEnabled = true;
  if (!fine) { ckWorld(ctx, w, () => ctx.drawImage(coarse(), 0, 0, w, h), h); return false; }
  const d = fine.d;
  if (!fine.field) fine.field = fineField(d, hexRGB(BAND_COLOR[band]));
  const x = (d.lon0 + 180) / 360 * w, y = (90 - d.lat0) / 180 * h;
  const fw = (d.cols - 1) * d.step / 360 * w, fh = (d.rows - 1) * d.step / 180 * h;
  ckWorld(ctx, w, () => { ctx.drawImage(fine.field, x, y, fw, fh); ctx.drawImage(fine.field, x - w, y, fw, fh); }, h);
  return true;
}

function drawReach() {
  drawMap();
  const {ctx, w, h, canvas} = ckCanvas.last;
  const d = ckReach, key = d.band_key, name = bandWords(key);
  const rgb = hexRGB(BAND_COLOR[key]);
  canvas.setAttribute('aria-label', d.spots_only ? 'Who is on ' + name + ' now, heard here and spotted'
                                                   : 'Where ' + name + ' reaches from here now');
  const X = ckX(w), Y = ckY(h);
  const fill = 'rgb(' + rgb.join(',') + ')';
  let count = 0;
  if (!d.spots_only) {
    ckReachLay(ctx, w, h, 'reach', key, d, () => ckReachField || (ckReachField = reachField(d, rgb)));
  } else if (ckSpots) {
    // Who is on the band: a dot for a station heard here, a tree for a park.
    const s = Math.max(4, w / 160), now = Date.now() / 1000;
    const heard = ((ckSpots.heard && ckSpots.heard.spots) || []).filter(p => bandKey(p.band) === key && p.lat != null);
    const parks = ((ckSpots.pota && ckSpots.pota.spots) || []).filter(p => bandKey(p.band) === key && p.lat != null);
    heard.forEach(p => {
      ctx.globalAlpha = Math.max(0.4, 1 - 0.6 * Math.min(1, (now - p.at) / 1800));
      ctx.beginPath(); ctx.arc(X(p.lon), Y(p.lat), 0.6 * s, 0, 2 * Math.PI);
      ctx.lineWidth = 0.45 * s; ctx.strokeStyle = 'rgba(13,17,23,.95)'; ctx.stroke();
      ctx.fillStyle = fill; ctx.fill();
    });
    ctx.globalAlpha = 1;
    parks.forEach(p => parkTree(ctx, X(p.lon), Y(p.lat), s, fill));
    count = heard.length + parks.length;
  }
  // The QTH, over the color, so it is never lost in it.
  if (ckClock && ckClock.located) {
    const size = Math.max(12, w / 38);
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText('◯', X(ckClock.lon) + 1, Y(ckClock.lat) + 1);
    ctx.fillStyle = '#ffffff'; ctx.fillText('◯', X(ckClock.lon), Y(ckClock.lat));
  }
  // The scale, bottom right: shut to the best, in the band's color.
  const size = Math.max(9, h / 40);
  if (!d.spots_only) {
    const bw = w * 0.22, bh = Math.max(6, h / 60), bx = w - bw - w * 0.03;
    const by = ckOverBar(bx, h - bh - h * 0.07, bh + size * 1.5);
    ctx.fillStyle = 'rgba(3,6,10,.72)'; ctx.fillRect(bx - size * 0.6, by - size * 1.9, bw + size * 1.2, bh + size * 3.4);
    for (let x = 0; x < bw; x++) {
      const t = x / bw;
      ctx.fillStyle = 'rgba(' + rgb.join(',') + ',' + reachAlpha(t) + ')';
      ctx.fillRect(bx + x, by, 1.2, bh);
    }
    ctx.font = size + 'px sans-serif'; ctx.fillStyle = 'rgba(225,232,242,.92)';
    ctx.textBaseline = 'top'; ctx.textAlign = 'left'; ctx.fillText('shut', bx, by + bh + 2);
    ctx.textAlign = 'right'; ctx.fillText('best', bx + bw, by + bh + 2);
    ctx.textAlign = 'left'; ctx.textBaseline = 'bottom'; ctx.fillText('How well it reaches', bx, by - 3);
  }
  // The words, top left, on a backing.
  const short = ckShort();
  // Large, the bands panel is set aside, and the words say how to get it back.
  const large = ckLarge && !tall();
  const ant = d.antenna_kind;
  const antWords = d.spots_only ? null
    : ant ? 'For ' + (ANTENNA_WORDS[ant.kind] || ant.kind) +
            (ant.height_ft ? ' at ' + Math.round(ant.height_ft) + ' ft' : '') + ', ' + Math.round(d.watts_in || d.watts || 100) + ' W'
          : 'The sky alone, for any antenna, at ' + Math.round(d.watts_in || d.watts || 100) + ' W';
  const lines = d.spots_only
    ? [{text: 'Who is on ' + name + ' now', big: true},
       short ? null : {text: REACH_WORDS[key] || '', small: true},
       count ? count + ' station' + (count === 1 ? '' : 's') + ' heard here or spotted' : 'Nobody heard here or spotted on ' + name + ' just now',
       short ? null : {text: 'The focal band: ' + (large ? 'press Large for the bands panel and tap another there'
                                                          : 'tap another in the bands panel') + ', or press one on the Band Plan.', small: true}]
    : [{text: name + ' from here, now', big: true},
       short ? null : {text: 'Where ' + name + ' reaches from your QTH this hour, brighter where it is better: the Band Plan\'s ' +
                       'reach map, a model from today\'s sky. ' + (large ? 'For another band, press Large for the bands panel and tap one there'
                       : 'Tap another band in the bands panel') + ', or press one on the Band Plan.', small: true},
       antWords,
       {text: (d.cached ? 'Worked out within the last ten minutes' : 'Worked out just now') +
              (ckClock && ckClock.sky && ckClock.sky.fetched ? ', from the sky as read ' + when(ckClock.sky.fetched) : ''), small: true}];
  const tsize = Math.max(10, h / 30), tw = w * 0.38;
  const th = canvasWords(ctx, 0, 0, tw, lines, tsize, true);
  const boxW = tw + tsize * 1.2, boxH = th + tsize, m = w * 0.02;
  // Whichever top corner keeps the QTH in sight.
  let bx0 = m;
  if (ckClock && ckClock.located && X(ckClock.lon) < boxW + m + 12 && Y(ckClock.lat) < boxH + h * 0.04 + 12) bx0 = w - boxW - m;
  const by0 = h * 0.04;
  if (ckGone()) return;
  ctx.fillStyle = 'rgba(3,6,10,.78)'; ctx.fillRect(bx0, by0, boxW, boxH);
  canvasWords(ctx, bx0 + tsize * 0.6, by0 + tsize * 0.5, tw, lines, tsize);
}

/* ---------- the weather round the QTH ---------- */

/* Radar from NOAA's nowCOAST and the warnings a NOAA Weather Radio at the
   QTH would sound (radar.py, wxalerts.py, nwr.py), both pictures from
   outside: asked for only with those switched on, the radar every ten
   minutes and the warnings every two, the server keeping to its own floors
   whatever the page asks. */
async function loadRadar() {
  if (!CK.fetch) return;
  try {
    const r = await fetch('/api/clock/radar');
    if (!r.ok) throw new Error(r.status);
    ckRadar = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/radar did not answer: ' + e);
    return;
  }
  // With the radar screen off, the reading is still wanted - the sky panel
  // says where the nearest rain is - but not the picture or its maps.
  const key = ckRadar.ok && CK.screens.radar ? ckRadar.time + '|' + ckRadar.west + '|' + ckRadar.north : '';
  if (key && key !== ckRadarKey) {
    const img = new Image();
    img.onload = () => { ckRadarImg = img; ckRadarKey = key; if (ckScreen === 'radar') drawScreen(); };
    img.src = '/api/clock/radar.png?at=' + encodeURIComponent(key);
  }
  if (ckRadar.ok && CK.screens.radar)
    ckFrames('radar', ckRadar.frames, '|' + ckRadar.west + '|' + ckRadar.north,
             (t, view) => '/api/clock/radar.png?time=' + encodeURIComponent(t) + '&at=' + encodeURIComponent(view));
  ckFramesAgain('radar', ckRadar.ok && CK.screens.radar && ckRadar.filling, loadRadar);
  if (ckRadar.wet && CK.screens.radar) ckRegional();
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  if (ckScreen === 'radar') drawScreen();
}

/* Lightning in the last fifteen minutes (lightning.py): marks on the radar
   and a line in the sky panel. Every five minutes; the steps are fifteen. */
/* NOAA's aurora forecast (ovation.py), in place of the rule of thumb on the
   map while it is current. Every thirty minutes. */
async function loadAurora() {
  if (!CK.fetch) return;
  try {
    const r = await fetch('/api/clock/aurora');
    if (!r.ok) throw new Error(r.status);
    ckAurora = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/aurora did not answer: ' + e);
    return;
  }
  if (ckAurora.ok && ckAurora.forecast !== ckAuroraKey) {
    const img = new Image();
    img.onload = () => { ckAuroraImg = img; ckAuroraKey = ckAurora.forecast; drawScreen(); };
    img.src = '/api/clock/aurora.png?at=' + encodeURIComponent(ckAurora.forecast);
  }
  drawScreen();
}

async function loadLightning() {
  if (!CK.fetch) return;
  try {
    const r = await fetch('/api/clock/lightning');
    if (!r.ok) throw new Error(r.status);
    ckLightning = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/lightning did not answer: ' + e);
    return;
  }
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  if (ckScreen === 'radar') drawScreen();
}
// The warnings with an area to shade: a storm warning's own polygon, or the
// zones and counties the rest are written for.
function ckMapped() {
  return ((ckWarn && ckWarn.alerts) || []).filter(a => (a.polygon && a.polygon.length) || (a.ugc && a.ugc.length));
}

// The strikes to draw: none from a reading too old to stand for now.
function ckStrikes() { return ckLightning && ckLightning.ok && !ckLightning.stale ? ckLightning.cells || [] : []; }

async function loadWarnings() {
  if (!CK.fetch) return;
  try {
    const r = await fetch('/api/clock/warnings');
    if (!r.ok) throw new Error(r.status);
    ckWarn = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/warnings did not answer: ' + e);
    return;
  }
  if (ckMapped().length && CK.screens.radar) ckRegional();
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  if (ckScreen === 'radar') drawScreen();
}

/* The finer map a few hundred miles needs, loaded the first time there is
   rain to draw it under: the shipped relief at 4096 wide, the state,
   county and coast lines the band plan's map draws, the national borders
   at the states' own scale, so the border meets the state lines it ends,
   and the water: the land to fill the sea round, and the lakes and rivers
   people find their way by. And the NWS's zones and counties, by UGC code,
   for the warnings written for them (tools/alertareas.py). */
let ckRegionalMaps = null;
function ckRegional() {
  if (ckRegionalMaps) return ckRegionalMaps;
  ckRegionalMaps = {};
  const got = () => { if (ckScreen === 'radar') drawScreen(); };
  [['states', 'borders-states'], ['counties', 'borders-counties'], ['coast', 'coast-50m'],
   ['countries', 'borders-countries-50m']].forEach(([k, f]) =>
    fetch('/static/maps/' + f + '.json').then(r => r.json())
      .then(lines => { ckRegionalMaps[k] = lines.map(l => [l, ckBox(l)]); got(); }).catch(() => {}));
  const boxed = lines => (lines || []).map(l => [l, ckBox(l)]);
  fetch('/static/maps/land-50m.json').then(r => r.json())
    .then(l => { ckRegionalMaps.land = boxed(l.land); got(); }).catch(() => {});
  fetch('/static/maps/alert-areas.json').then(r => r.json())
    .then(a => { ckRegionalMaps.alertAreas = a; ckRegionalMaps.alertRings = {}; got(); }).catch(() => {});
  fetch('/static/maps/water-10m.json').then(r => r.json())
    .then(wt => { ckRegionalMaps.water = {lakes: boxed(wt.lakes), rivers: boxed(wt.rivers), major: boxed(wt.major)}; got(); })
    .catch(() => {});
  const img = new Image();
  img.onload = () => { ckRegionalMaps.relief = img; got(); };
  img.src = '/static/maps/relief-4k.jpg';
  return ckRegionalMaps;
}
/* A zone's or county's rings, [lon, lat], each with its box: written in
   whole hundredths of a degree, each point the step from the last. */
function ckAreaRings(code) {
  const maps = ckRegionalMaps;
  if (!maps || !maps.alertAreas) return [];
  if (maps.alertRings[code]) return maps.alertRings[code];
  const set = maps.alertAreas[String(code).charAt(2).toLowerCase()] || {};
  const rings = (set[code] || []).map(flat => {
    let x = flat[0], y = flat[1];
    const ring = [[x / 100, y / 100]];
    for (let i = 2; i < flat.length; i += 2) { x += flat[i]; y += flat[i + 1]; ring.push([x / 100, y / 100]); }
    return [ring, ckBox(ring)];
  });
  return (maps.alertRings[code] = rings);
}
const ckBox = line => line.reduce((b, [x, y]) => [Math.min(b[0], x), Math.max(b[1], x), Math.min(b[2], y), Math.max(b[3], y)],
                                  [180, -180, 90, -90]);

const MI_KM = 1.609344;
const distWords = mi => CK.unit === 'km' ? Math.round(mi * MI_KM) + ' km' : Math.round(mi) + ' mi';

/* The regional map a few hundred miles needs, for the box d (west, east,
   south, north): the relief taken down, so what is laid on it is what the
   eye goes to, the water, the counties, the coast, the states, and the
   national borders heavier. The radar and a quake near draw on it. */
function regionalBase(ctx, w, h, d, maps) {
  const X = lon => (lon - d.west) / (d.east - d.west) * w, Y = lat => (d.north - lat) / (d.north - d.south) * h;
  ctx.fillStyle = '#0b1622'; ctx.fillRect(0, 0, w, h);
  if (maps.relief) {
    const rw = maps.relief.width, rh = maps.relief.height;
    ctx.drawImage(maps.relief, (d.west + 180) / 360 * rw, (90 - d.north) / 180 * rh,
                  (d.east - d.west) / 360 * rw, (d.north - d.south) / 180 * rh, 0, 0, w, h);
    ctx.fillStyle = 'rgba(5,9,14,.5)'; ctx.fillRect(0, 0, w, h);
  }
  const inView = b => !(b[1] < d.west || b[0] > d.east || b[3] < d.south || b[2] > d.north);
  const trace = line => line.forEach(([x, y], n) => n ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)));
  const lines = (set, color, width) => {
    if (!set) return;
    ctx.strokeStyle = color; ctx.lineWidth = width;
    set.forEach(([line, b]) => {
      if (!inView(b)) return;
      ctx.beginPath(); trace(line); ctx.stroke();
    });
  };
  // The water, a dark blue that is not the radar's: the sea round the
  // land, the lakes with their islands left land (the even-odd rule), and
  // the rivers, the great ones heavier.
  const WATER = 'rgba(30,62,98,.6)', SHORE = 'rgba(125,170,215,.5)';
  if (maps.land) {
    ctx.beginPath(); ctx.rect(0, 0, w, h);
    maps.land.forEach(([ring, b]) => { if (inView(b)) trace(ring); });
    ctx.fillStyle = WATER; ctx.fill('evenodd');
  }
  if (maps.water) {
    ctx.beginPath();
    maps.water.lakes.forEach(([ring, b]) => { if (inView(b)) trace(ring); });
    ctx.fillStyle = WATER; ctx.fill('evenodd');
    lines(maps.water.lakes, SHORE, 0.9);
    lines(maps.water.rivers, SHORE, 0.9);
    lines(maps.water.major, 'rgba(125,170,215,.65)', 1.7);
  }
  lines(maps.counties, 'rgba(220,230,240,.10)', 0.6);
  lines(maps.coast, 'rgba(235,240,245,.5)', 1);
  lines(maps.states, 'rgba(230,236,242,.4)', 1.1);
  // A national border is a heavier line than a state's, so Canada and
  // Mexico read as other countries, not another state.
  lines(maps.countries, 'rgba(240,244,248,.8)', 2.4);
  return {X, Y, inView, trace, lines};
}

function drawRadar() {
  const {ctx, w, h, canvas} = ckCanvas();
  const d = ckRadar, maps = ckRegional();
  canvas.setAttribute('aria-label', d.wet || ckStrikes().length ? 'Weather radar round the QTH, from NOAA nowCOAST'
                                   : 'Weather warnings round the QTH, from the National Weather Service');
  const {X, Y, inView, trace} = regionalBase(ctx, w, h, d, maps);
  // The watched warnings' areas: a storm warning's own polygon, else the
  // zones and counties it is written for. Shaded under the rain, so the
  // rain still reads, and outlined over it; red over the QTH, amber not.
  const areas = ckMapped().map(a => ({a, rings: a.polygon && a.polygon.length
    ? a.polygon.map(ring => [ring, ckBox(ring)])
    : [].concat(...a.ugc.map(ckAreaRings))})).filter(m => m.rings.some(([, b]) => inView(b)));
  const hue = a => a.over ? '255,90,90' : '255,190,80';
  areas.forEach(({a, rings}) => {
    ctx.beginPath();
    rings.forEach(([ring, b]) => { if (inView(b)) { trace(ring); ctx.closePath(); } });
    ctx.fillStyle = 'rgba(' + hue(a) + ',.16)'; ctx.fill('evenodd');
  });
  ctx.imageSmoothingEnabled = true;
  ctx.drawImage(ckShown('radar', ckRadarImg), 0, 0, w, h);
  areas.forEach(({a, rings}) => {
    ctx.beginPath();
    rings.forEach(([ring, b]) => { if (inView(b)) { trace(ring); ctx.closePath(); } });
    // A storm warning's own polygon heavier than a zone's: zones in the
    // mountains follow the contours and read as lace at full weight.
    ctx.strokeStyle = 'rgba(' + hue(a) + ',.9)'; ctx.lineWidth = a.polygon && a.polygon.length ? 2 : 1.2; ctx.stroke();
  });
  // Lightning in the last fifteen minutes: a mark, bigger as it is heavier,
  // bright on a dark edge so it reads over any color of rain. The cells are
  // 8 km and touch in a busy storm, where a mark each made a hatched block:
  // the heaviest are marked first, and none within two marks of another,
  // so a storm reads as a field of strikes and a lone strike keeps its own.
  const unit = Math.max(1, h / 400), kept = [];
  ckStrikes().slice().sort((a, b) => b[2] - a[2]).forEach(([lat, lon, lvl]) => {
    const x = X(lon), y = Y(lat), r = (1.6 + lvl) * unit;
    if (kept.some(([kx, ky]) => Math.hypot(kx - x, ky - y) < 4.4 * unit + 2 * r)) return;
    kept.push([x, y]);
    ctx.beginPath(); ctx.moveTo(x - r, y); ctx.lineTo(x + r, y); ctx.moveTo(x, y - r); ctx.lineTo(x, y + r);
    ctx.strokeStyle = 'rgba(0,0,0,.8)'; ctx.lineWidth = 3.2; ctx.stroke();
    ctx.strokeStyle = '#fff36b'; ctx.lineWidth = 1.6; ctx.stroke();
  });
  // Rings round the QTH in the operator's units, and the QTH.
  const qx = X(d.lon), qy = Y(d.lat), perMi = h / ((d.north - d.south) * 110.57 / MI_KM);
  const rings = CK.unit === 'km' ? [100, 200].map(k => [k / MI_KM, k + ' km']) : [[50, '50 mi'], [100, '100 mi']];
  const size = Math.max(10, h / 32);
  ctx.setLineDash([3, 5]); ctx.strokeStyle = 'rgba(230,236,242,.4)'; ctx.lineWidth = 1;
  ctx.font = size * 0.85 + 'px sans-serif'; ctx.fillStyle = 'rgba(230,236,242,.6)';
  ctx.textAlign = 'left'; ctx.textBaseline = 'bottom';
  rings.forEach(([mi, label]) => {
    ctx.beginPath(); ctx.arc(qx, qy, mi * perMi, 0, 2 * Math.PI); ctx.stroke();
    ctx.fillText(label, qx + mi * perMi * 0.71 + 3, qy - mi * perMi * 0.71);
  });
  ctx.setLineDash([]);
  ctx.strokeStyle = '#ffd166'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(qx - 7, qy); ctx.lineTo(qx + 7, qy); ctx.moveTo(qx, qy - 7); ctx.lineTo(qx, qy + 7); ctx.stroke();

  const n = d.nearest, over = n && n.mi <= 3;
  const old = d.age_minutes > 20;
  const lt = ckLightning && ckLightning.ok && !ckLightning.stale ? ckLightning.nearest : null;
  const short = ckShort();
  const quiet = !d.wet && !ckStrikes().length;
  const words = [{text: quiet ? 'Weather warnings' : 'Radar', big: true},
    quiet ? 'No rain or snow in view' : null,
    over ? 'Rain or snow over the QTH now' : n ? 'Nearest rain or snow: ' + distWords(n.mi) + ' ' + compass(n.bearing) : null,
    lt ? 'Lightning, the last 15 minutes: ' + distWords(lt.mi) + ' ' + compass(lt.bearing) + ' (+)' : null,
    // A line a kind of warning, with how many when there are several, and
    // under it, in full words, the NWS's line on what the first is about.
    ...[].concat(...Object.entries(((ckWarn && ckWarn.alerts) || []).reduce((kinds, a) => {
      const k = kinds[a.event] || (kinds[a.event] = {n: 0, over: false, what: a.what});
      k.n += 1; k.over = k.over || a.over === true;
      return kinds;
    }, {})).slice(0, 2).map(([event, k]) => [event + (k.n > 1 ? ' (' + k.n + ')' : '') + (k.over ? ', over the QTH' : ''),
      short || !k.what ? null : {text: esc0(k.what), small: true}])),
    {text: 'NOAA nowCOAST, ' + at(d.time) + (old ? ' (' + ageWords(d.age_minutes) + ' old' +
           (d.failing_since ? '; nowCOAST has not answered since ' + when(d.failing_since) : '') + ')' : '') +
           (short ? '; NOAA data, drawn by ELMER' : ''), small: true},
    short ? null : {text: (quiet ? '' : 'Light echoes blue and green, heavy yellow to red.') +
           (lt ? ' Lightning from Vaisala\'s networks, gridded by NOAA\'s Ocean Prediction Center.' : '') +
           (areas.length ? ' Warnings shaded where the National Weather Service issued them, red over the QTH.' : '') +
           (ckMoving('radar') ? ' Moving: the last three hours, a picture every twenty minutes.' : '') +
           ' Drawn by ELMER from NOAA\'s data; not an official product.', small: true}];
  // Placed by the newest picture whichever is showing, so the words stay put as it moves.
  const box = ckGone(old || d.failing_since) ? null : wordsClear(ctx, w, h, words, ckRadarImg, qx, qy);
  drawMoving(ctx, w, h, 'radar', box);
  // Each warning named on its area, where the most of it is in view - after
  // the words, so a name is never half under them: one that would be, or
  // would be on another's name, is left off; the words list every kind.
  const named = box ? [box] : [], lsize = Math.max(10, h / 34);
  ctx.font = 'bold ' + lsize + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  areas.forEach(({a, rings}) => {
    const seen = rings.filter(([, b]) => inView(b)).map(([, b]) =>
      [Math.max(b[0], d.west), Math.min(b[1], d.east), Math.max(b[2], d.south), Math.min(b[3], d.north)]);
    const big = seen.reduce((m, b) => (b[1] - b[0]) * (b[3] - b[2]) > (m[1] - m[0]) * (m[3] - m[2]) ? b : m);
    const tw = ctx.measureText(a.event).width + 8, th = lsize * 1.3;
    const x = Math.min(w - tw / 2, Math.max(tw / 2, X((big[0] + big[1]) / 2)));
    const y = Math.min(h - th / 2, Math.max(th / 2, Y((big[2] + big[3]) / 2)));
    const r = [x - tw / 2, y - th / 2, tw, th];
    if (named.some(n => r[0] < n[0] + n[2] && n[0] < r[0] + r[2] && r[1] < n[1] + n[3] && n[1] < r[1] + r[3])) return;
    named.push(r);
    ctx.lineWidth = 3; ctx.strokeStyle = 'rgba(5,9,14,.85)'; ctx.strokeText(a.event, x, y);
    ctx.fillStyle = 'rgba(' + hue(a) + ',1)'; ctx.fillText(a.event, x, y);
  });
}

/* Words on a backing, in whichever corner covers least of a picture laid
   over the whole canvas - the rain, the cloud - and keeps the QTH clear:
   the picture is read at 64 by 32 for how much of it each corner hides. */
function wordsClear(ctx, w, h, words, img, qx, qy) {
  const tsize = Math.max(10, h / 30), tw = w * 0.36;
  const th = canvasWords(ctx, 0, 0, tw, words, tsize, true);
  const boxW = tw + tsize * 1.2, boxH = th + tsize, m = w * 0.02;
  const corners = [[m, h * 0.04], [w - boxW - m, h * 0.04], [m, h - boxH - h * 0.04], [w - boxW - m, h - boxH - h * 0.04]];
  const probe = document.createElement('canvas');
  probe.width = 64; probe.height = 32;
  const pc = probe.getContext('2d');
  // A picture of the whole world is looked at as the map is turned and drawn near (ckWorld).
  ckWorld(pc, 64, () => pc.drawImage(img, 0, 0, 64, 32), 32);
  const alpha = pc.getImageData(0, 0, 64, 32).data;
  const cost = ([x, y]) => {
    let c = qx != null && qx > x - 12 && qx < x + boxW + 12 && qy > y - 12 && qy < y + boxH + 12 ? 1e6 : 0;
    for (let j = Math.floor(y / h * 32); j < Math.min(32, Math.ceil((y + boxH) / h * 32)); j++)
      for (let i = Math.floor(x / w * 64); i < Math.min(64, Math.ceil((x + boxW) / w * 64)); i++)
        c += alpha[(j * 64 + i) * 4 + 3];
    return c;
  };
  const [bx0, by0] = corners.reduce((a, b) => cost(b) < cost(a) ? b : a);
  ctx.fillStyle = 'rgba(3,6,10,.78)'; ctx.fillRect(bx0, by0, boxW, boxH);
  canvasWords(ctx, bx0 + tsize * 0.6, by0 + tsize * 0.5, tw, words, tsize);
  return [bx0, by0, boxW, boxH];
}

/* Cloud cover over the whole world (clouds.py): NOAA's global infrared
   mosaic, turned on the unit into a layer of white cloud, laid on the map
   over the night, on ground taken down. Asked for every twenty minutes; the
   picture is hourly. */
async function loadClouds() {
  if (!CK.fetch || !CK.screens.clouds) return;
  try {
    const r = await fetch('/api/clock/clouds');
    if (!r.ok) throw new Error(r.status);
    ckClouds = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/clouds did not answer: ' + e);
    return;
  }
  if (ckClouds.ok && ckClouds.time !== ckCloudKey) {
    const img = new Image();
    img.onload = () => { ckCloudImg = img; ckCloudKey = ckClouds.time; if (ckScreen === 'clouds') drawScreen(); };
    img.src = '/api/clock/clouds.png?at=' + encodeURIComponent(ckClouds.time);
  }
  if (ckClouds.ok) ckFrames('clouds', ckClouds.frames, '', t => '/api/clock/clouds.png?time=' + encodeURIComponent(t));
  ckFramesAgain('clouds', ckClouds.ok && ckClouds.filling, loadClouds);
  if (ckScreen === 'clouds') drawScreen();
}

function drawClouds() {
  drawMap();
  const {ctx, w, h, canvas} = ckCanvas.last;
  const d = ckClouds;
  canvas.setAttribute('aria-label', 'Cloud cover over the world, from NOAA\'s global infrared satellite mosaic');
  const X = ckX(w), Y = ckY(h);
  const short = ckShort();
  const words = [{text: 'Clouds', big: true},
    'NOAA\'s global satellite mosaic, ' + at(d.time) + ', ' + ageWords(d.age_minutes) + ' old' +
      (d.failing_since ? '; nowCOAST has not answered since ' + when(d.failing_since) : ''),
    short ? {text: 'NOAA data, drawn by ELMER', small: true} : {text: 'Infrared, day and night alike: the colder, the whiter, so high cloud is brightest, low cloud faint, ' +
           'and in winter frozen ground shows too. Two to three hours behind, NOAA says; nothing past 73 degrees ' +
           'north and south.' + (ckMoving('clouds') ? ' Moving: every picture NOAA keeps, an hour apart.' : '') +
           ' Drawn by ELMER from NOAA\'s data; not an official product.', small: true}];
  const here = ckClock && ckClock.located;
  const box = ckGone(d.failing_since) ? null
    : wordsClear(ctx, w, h, words, ckCloudImg, here ? X(ckClock.lon) : null, here ? Y(ckClock.lat) : null);
  drawMoving(ctx, w, h, 'clouds', box);
}

/* ---------- against burn-in, and night by the hours ---------- */

/* A screen left on all day keeps the same picture on the same pixels: the
   panels' boxes and headings, the large figures of the clock. On an OLED or
   a plasma that wears in for good, and on an LCD it leaves a ghost for a
   while. So, with the switch on (it is, as it comes), the whole page drifts
   inside its own margin - a step a minute, a pixel or two, on a slow
   figure that comes round in about 28 hours - which the eye does not
   see but which moves every edge; and on the hour, every other hour, the
   page is mirrored: the panels on the left and the clocks and the map on
   the right, the two clocks in the other order, which puts the big blocks
   on other pixels altogether. A mirror waits while somebody has touched
   the clock in the last two minutes, so it never moves under a hand; the
   drift is too small to. Both are worked out from the time alone, so every
   load of the page agrees on them. (Scott, 2026-12-06; the screen-saver
   plan's section 6.) */
const SHIFT_STEP_MS = 60 * 1000, SHIFT_VMIN = 1.2, MIRROR_QUIET_MS = 2 * 60 * 1000;
let ckTouched = 0, ckMirrored = false, ckShiftMove = null;

/* Where the page is drifted to at a time, in vmin, x and y: never more than
   SHIFT_VMIN, inside the page's 1.6 vmin margin, so nothing leaves the screen.
   Across in 74 minutes and up and down in 46, so it comes round in 28 hours;
   a step is at most 0.2 vmin, 1.4 pixels on a 720-line screen. (Stepped, not
   glided: a glide would have a Pi repaint the whole page for every frame.) */
function ckShiftAt(t) {
  const n = Math.floor(t / SHIFT_STEP_MS);
  return [SHIFT_VMIN * Math.sin(2 * Math.PI * n / 74), SHIFT_VMIN * Math.sin(2 * Math.PI * n / 46)];
}
const ckMirrorAt = t => Math.floor(t / 3600000) % 2 === 1;

function ckShift(t) {
  t = t == null ? Date.now() : t;
  const page = document.getElementById('ck');
  const at = CK.shift ? ckShiftAt(t) : [0, 0];
  const move = CK.shift ? 'translate(' + at[0].toFixed(3) + 'vmin, ' + at[1].toFixed(3) + 'vmin)' : '';
  if (move !== ckShiftMove) { page.style.transform = move; ckShiftMove = move; }
  const mirror = !!CK.shift && ckMirrorAt(t);
  if (mirror !== ckMirrored && Date.now() - ckTouched >= MIRROR_QUIET_MS) {
    ckMirrored = mirror;
    page.classList.toggle('mirrored', mirror);
    layout();
  }
}
['pointerdown', 'keydown', 'wheel'].forEach(ev => document.addEventListener(ev, () => { ckTouched = Date.now(); },
                                                                         {passive: true, capture: true}));

/* Night vision always (its own switch), or by the hours chosen on the
   Station clock page: from sunset to sunrise at the QTH, or between two
   hours of the local time, the second the next morning. Only red then
   reaches the screen, which is easy on the eyes in a dark shack and leaves
   an OLED's green and blue resting through the night. */
function ckNightAt(d, sunAltitude) {
  if (CK.night) return true;
  const hours = CK.night_hours;
  if (!hours) return false;
  if (hours === 'sun') return sunAltitude != null && sunAltitude < SUN_GROUND;
  const [from, to] = hours.split('-').map(Number), hr = d.getHours();
  return from < to ? hr >= from && hr < to : hr >= from || hr < to;
}

function ckNight(d) {
  const sun = ckClock && ckClock.located && ckClock.sun ? ckClock.sun.altitude : null;
  const on = ckNightAt(d || new Date(), sun);
  if (document.documentElement.classList.contains('night') !== on) document.documentElement.classList.toggle('night', on);
}

/* ---------- movement ---------- */

/* The radar's last three hours and the cloud's last eight or so, played in
   a loop while the screen is up (Scott, 2026-12-06): each past picture half
   a second, the newest two, and round again. The server keeps the past
   pictures (radar.frames, clouds.frames) and lists them, oldest first; the
   page loads each once and keeps it while it is listed. A picture not yet
   loaded is left out of the loop, and with fewer than two there is no
   movement, only the newest, as before. The Show movement switch. */
const MOVE_STEP_MS = 500, MOVE_HOLD_MS = 2000;
let ckMoveAt = 0, ckMoveIndex = 0, ckMoveScreen = '';

/* While the server is still asking for the past pictures - the first time,
   which takes a minute or so - the page asks for the list again in half a
   minute rather than at its next ten or twenty, once at a time. */
function ckFramesAgain(kind, filling, load) {
  if (!filling || !CK.movement || ckFramesAgain[kind]) return;
  ckFramesAgain[kind] = setTimeout(() => { ckFramesAgain[kind] = 0; load(); }, 30 * 1000);
}

function ckFrames(kind, times, view, url) {
  const m = ckMove[kind];
  m.times = CK.movement && Array.isArray(times) ? times.map(t => t + view) : [];
  Object.keys(m.imgs).forEach(k => { if (!m.times.includes(k)) delete m.imgs[k]; });
  m.times.forEach(k => {
    if (m.imgs[k]) return;
    const img = new Image();
    m.imgs[k] = img;
    img.onerror = () => console.warn('station clock: a past ' + kind + ' picture did not load: ' + k);
    img.src = url(k.slice(0, k.length - view.length), view);
  });
}

/* The pictures loaded to play on a screen, oldest first, as [time, Image],
   or null when there is no movement to show there. */
function ckMoving(kind) {
  const m = ckMove[kind];
  if (!CK.movement || !m) return null;
  const ready = m.times.filter(k => m.imgs[k] && m.imgs[k].complete && m.imgs[k].naturalWidth)
    .map(k => [k.split('|')[0], m.imgs[k]]);
  return ready.length > 1 ? ready : null;
}

/* The picture to draw on a screen now: the loop's, or the newest. */
function ckShown(kind, newest) {
  const frames = ckScreen === kind ? ckMoving(kind) : null;
  return frames ? frames[Math.min(ckMoveIndex, frames.length - 1)][1] : newest;
}

function ckMoveStep() {
  const frames = ckMoving(ckScreen);
  if (!frames) { ckMoveScreen = ''; return; }
  const now = Date.now();
  if (ckMoveScreen !== ckScreen) {
    // A screen come round starts from the oldest picture.
    ckMoveScreen = ckScreen; ckMoveIndex = 0; ckMoveAt = now; drawScreen(); return;
  }
  const last = ckMoveIndex >= frames.length - 1;
  if (now - ckMoveAt < (last ? MOVE_HOLD_MS : MOVE_STEP_MS)) return;
  ckMoveIndex = last ? 0 : ckMoveIndex + 1; ckMoveAt = now;
  drawScreen();
}

/* The time of the picture showing, at the top of the map, with a dot a
   picture and the one showing marked: so the newest is never taken for an
   old one, nor an old one for now. Centered in the room the words leave
   beside them when they are at the top too. */
function drawMoving(ctx, w, h, kind, box) {
  const frames = ckMoving(kind);
  if (!frames) return;
  const i = Math.min(ckMoveIndex, frames.length - 1), n = frames.length;
  const size = Math.max(10, h / 30), gap = size * 0.6, dotsW = n * gap;
  const text = at(frames[i][0]) + (i === n - 1 ? ', the newest' : '');
  ctx.font = 'bold ' + size + 'px sans-serif';
  const bw = Math.max(ctx.measureText(text).width, dotsW) + size * 1.2, bh = size * 2.2, y = h * 0.04;
  let cx = w / 2;
  if (box && box[1] < y + bh) cx = box[0] + box[2] / 2 < w / 2 ? (box[0] + box[2] + w) / 2 : box[0] / 2;
  ctx.fillStyle = 'rgba(3,6,10,.78)'; ctx.fillRect(cx - bw / 2, y, bw, bh);
  ctx.fillStyle = '#e6ecf2'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
  ctx.fillText(text, cx, y + size * 0.3);
  for (let k = 0; k < n; k++) {
    ctx.beginPath(); ctx.arc(cx - dotsW / 2 + gap * (k + 0.5), y + size * 1.7, size * 0.18, 0, 2 * Math.PI);
    ctx.fillStyle = k === i ? '#ffd166' : 'rgba(230,236,242,' + (k < i ? '.6' : '.25') + ')'; ctx.fill();
  }
}

const dayWords = iso => {
  const d = iso ? new Date(iso) : null;
  return d && !isNaN(d) ? d.toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'}) + ', ' + localTime(d) : '';
};
const compass = az => ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'][Math.round(az / 22.5) % 16];

/* The moon as it looks from here: lit on the side the sun is, by as much as
   it is, and tilted as the sky tilts it (nightsky.moon_view's limb angle,
   counterclockwise from straight up, as somebody facing the moon sees it).
   The dark part is drawn faintly, as earthshine shows it. */
function drawMoon() {
  const {ctx, w, h, canvas} = ckCanvas();
  const m = ckClock.moon_view, sun = ckClock.moon || {};
  canvas.setAttribute('aria-label', 'The moon as it looks from here, ' + Math.round(m.lit * 100) + ' percent lit');
  ctx.fillStyle = '#05080c'; ctx.fillRect(0, 0, w, h);
  const R = h * 0.4, cx = h * 0.5 + w * 0.03, cy = h * 0.5;
  const face = moonPicture();
  if (face) {
    // Lunar north stands at north_angle, counterclockwise from straight up:
    // the moon's axis, turned by the sky's own tilt at this place and hour.
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-(m.north_angle || 0) * D2R);
    ctx.drawImage(face, -R, -R, 2 * R, 2 * R);
    ctx.restore();
  } else {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.beginPath(); ctx.arc(0, 0, R, 0, 2 * Math.PI);
  ctx.fillStyle = '#1a2230'; ctx.fill();
  ctx.rotate(-Math.PI / 2 - m.limb_angle * D2R);
  // In this frame the bright limb is toward +x. The terminator is half an
  // ellipse whose width follows the lit fraction: on the lit side for a
  // crescent, past the middle for a gibbous moon.
  const k = Math.max(0, Math.min(1, m.lit)), rx = R * Math.abs(2 * k - 1);
  const glow = ctx.createRadialGradient(-R * 0.3, -R * 0.3, R * 0.1, 0, 0, R);
  glow.addColorStop(0, '#fbfbf4'); glow.addColorStop(1, '#cfcfc4');
  ctx.beginPath();
  ctx.arc(0, 0, R, -Math.PI / 2, Math.PI / 2, false);
  if (k >= 0.5) ctx.ellipse(0, 0, rx, R, 0, Math.PI / 2, 3 * Math.PI / 2, false);
  else ctx.ellipse(0, 0, rx, R, 0, Math.PI / 2, -Math.PI / 2, true);
  ctx.closePath();
  ctx.fillStyle = glow; ctx.fill();
  ctx.restore();
  ctx.beginPath(); ctx.arc(cx, cy, R, 0, 2 * Math.PI);
  ctx.strokeStyle = 'rgba(220,228,240,.25)'; ctx.lineWidth = 1; ctx.stroke();
  }

  const size = Math.max(11, h / 24);
  const where = m.alt > 0
    ? 'Up now, ' + Math.round(m.alt) + '° high, ' + compass(m.az) + ' (' + Math.round(m.az) + '°)'
    : m.show === 'rising' ? 'Rising within the hour'
    : 'Below the horizon now';
  const sked = m.show === 'sked' && ckClock.eme && ckClock.eme.partner
    ? (ckClock.eme.partner.windows || []).find(([a, b]) => new Date(b) > new Date()) : null;
  const name = m.name.charAt(0).toUpperCase() + m.name.slice(1);
  const short = ckShort();
  const lines = [
    {text: 'The moon', big: true},
    name + ', ' + Math.round(m.lit * 100) + '% lit',
    short ? null : (m.waxing ? 'Waxing' : 'Waning') + (m.age_days != null ? ', ' + m.age_days.toFixed(1) + ' days since new' : ''),
    where,
    sked ? 'EME with ' + ckClock.eme.partner.grid + ': ' + (new Date(sked[0]) <= new Date() ? 'open now, until ' + at(sked[1])
                                                          : 'opens ' + at(sked[0])) : null,
    [sun.rise ? 'Rises ' + at(sun.rise) : '', sun.set ? 'sets ' + at(sun.set) : ''].filter(Boolean).join(' · ') || null,
  ];
  if (!short) lines.push(
    '',
    'Full moon ' + dayWords(m.next_full),
    'New moon ' + dayWords(m.next_new),
    (m.distance != null ? m.distance.toLocaleString('en-US') + ' ' + CK.unit + ' away' : null),
    '',
    {text: face ? 'Its face tonight, turned as the sky turns it here, from NASA\'s Lunar Reconnaissance Orbiter map (NASA SVS).'
                : 'Seen from here and tilted as the sky tilts it; the dark side drawn faintly, as earthshine shows it.', small: true});
  const x0 = cx + R + w * 0.06;
  canvasWords(ctx, x0, h * 0.1, w - x0 - w * 0.03, lines, size);
}

/* The sky over the QTH now, as a star finder draws it: the horizon is the
   circle, straight up its middle, north at the top and east on the left -
   the sky seen lying on your back with your head to the north. The
   navigational stars are named, the three best placed for a fix ringed,
   and the pointers to the pole drawn in. */
function drawSky() {
  const {ctx, w, h, canvas} = ckCanvas();
  const s = ckSky;
  canvas.setAttribute('aria-label', 'The sky over the QTH now, with the navigational stars');
  ctx.fillStyle = s.dark === 'dusk' ? '#081220' : '#03060b';
  ctx.fillRect(0, 0, w, h);
  const R = h * 0.45, cx = h * 0.5 + w * 0.02, cy = h * 0.5;
  const P = (alt, az) => {
    const r = R * (90 - alt) / 90;
    return [cx - r * Math.sin(az * D2R), cy - r * Math.cos(az * D2R)];
  };
  ctx.beginPath(); ctx.arc(cx, cy, R, 0, 2 * Math.PI);
  ctx.fillStyle = s.dark === 'night' ? '#050a14' : '#0a1424'; ctx.fill();
  ctx.strokeStyle = 'rgba(200,215,235,.55)'; ctx.lineWidth = 1.2; ctx.stroke();
  ctx.setLineDash([2, 4]); ctx.strokeStyle = 'rgba(200,215,235,.18)';
  [30, 60].forEach(a => { ctx.beginPath(); ctx.arc(cx, cy, R * (90 - a) / 90, 0, 2 * Math.PI); ctx.stroke(); });
  ctx.setLineDash([]);
  const size = Math.max(10, h / 30);
  ctx.font = 'bold ' + size + 'px sans-serif'; ctx.fillStyle = 'rgba(220,230,245,.85)';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  [['N', 0], ['E', 90], ['S', 180], ['W', 270]].forEach(([t, az]) => {
    const [x, y] = P(-6, az); ctx.fillText(t, x, y);
  });
  const faint = s.dark === 'dusk' ? 0.6 : 1;
  const dot = (x, y, mag, color) => {
    const r = Math.max(0.6, (4.8 - mag) * R / 330);
    ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fillStyle = color; ctx.fill();
    return r;
  };
  s.field.forEach(([alt, az, mag]) => { const [x, y] = P(alt, az); dot(x, y, mag, 'rgba(205,215,232,' + (0.75 * faint) + ')'); });
  // The pointers: Merak through Dubhe to Polaris, and the long arm of the
  // Southern Cross toward the south pole of the sky.
  const g = s.guides || {}, byName = {};
  s.stars.forEach(st => { byName[st.name] = st; });
  ctx.setLineDash([4, 5]); ctx.strokeStyle = 'rgba(255,214,107,.45)'; ctx.lineWidth = 1;
  const guide = (a, b, stretch) => {
    if (!a || !b || a.alt < 0 || b.alt < 0) return;
    const [x1, y1] = P(a.alt, a.az), [x2, y2] = P(b.alt, b.az);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 + (x2 - x1) * stretch, y1 + (y2 - y1) * stretch); ctx.stroke();
  };
  if (g.Merak && byName.Dubhe && byName.Polaris && byName.Polaris.alt > 0) {
    guide(g.Merak, byName.Dubhe, 1);
    guide(byName.Dubhe, byName.Polaris, 1);
  }
  guide(byName.Gacrux, byName.Acrux, 4.5);
  ctx.setLineDash([]);
  const pole = s.lat >= 0 ? {alt: s.lat, az: 0} : {alt: -s.lat, az: 180};
  if (pole.alt > 0) {
    const [x, y] = P(pole.alt, pole.az);
    ctx.strokeStyle = 'rgba(255,214,107,.8)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x - 5, y); ctx.lineTo(x + 5, y); ctx.moveTo(x, y - 5); ctx.lineTo(x, y + 5); ctx.stroke();
  }
  const fix = new Set(s.fix || []);
  ctx.font = Math.round(size * 0.82) + 'px sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  s.stars.filter(st => st.alt > 0).forEach(st => {
    const [x, y] = P(st.alt, st.az);
    const r = dot(x, y, st.mag, 'rgba(250,250,255,' + faint + ')');
    if (fix.has(st.name)) {
      ctx.beginPath(); ctx.arc(x, y, r + 4, 0, 2 * Math.PI);
      ctx.strokeStyle = 'rgba(255,190,80,.95)'; ctx.lineWidth = 1.5; ctx.stroke();
    }
    if (st.mag <= 1.6 || fix.has(st.name) || st.name === 'Polaris') {
      ctx.fillStyle = fix.has(st.name) ? 'rgba(255,205,120,.95)' : 'rgba(200,215,235,' + (0.85 * faint) + ')';
      ctx.fillText(st.name, x + r + 3, y);
    }
  });
  s.planets.filter(pl => pl.alt > 0).forEach(pl => {
    const [x, y] = P(pl.alt, pl.az);
    ctx.beginPath(); ctx.arc(x, y, Math.max(2.5, R / 90), 0, 2 * Math.PI);
    ctx.fillStyle = '#ffd98a'; ctx.fill();
    ctx.fillStyle = 'rgba(255,217,138,.95)'; ctx.fillText(pl.name, x + 6, y);
  });
  if (s.moon && s.moon.alt > 0) {
    const [x, y] = P(s.moon.alt, s.moon.az);
    ctx.beginPath(); ctx.arc(x, y, Math.max(5, R / 40), 0, 2 * Math.PI);
    ctx.fillStyle = 'rgba(240,240,230,.9)'; ctx.fill();
    ctx.fillStyle = 'rgba(240,240,230,.9)'; ctx.fillText('Moon', x + R / 30, y);
  }

  // Beside it, in words: the stars for a fix now, the windows to take them,
  // and Polaris's height, which is the latitude near enough. It is shown only
  // once the sun is down (ckScreens); at dusk the stars for a fix and Polaris
  // wait for the sun to be six degrees down, when they can be seen.
  const short = ckShort();
  const lines = [{text: 'The sky over ' + (ckClock && ckClock.qth ? ckClock.qth : 'the QTH'), big: true}];
  if (!short) lines.push({text: s.dark === 'dusk' ? 'The sun is just down; the brightest stars first.'
                   : s.dark === 'twilight' ? 'Twilight: the stars are out and the horizon is still a line - the time for star sights.'
                   : 'Night.', small: true});
  const tw = s.twilight || {};
  const ev = tw.evening || {}, mo = tw.morning || {};
  if (s.fix && s.fix.length) {
    lines.push('', short ? null : {text: 'For a fix now, well spread round the horizon:', small: true});
    s.fix.forEach(name => {
      const st = byName[name];
      lines.push(name + ': ' + Math.round(st.alt) + '° up, ' + compass(st.az) + ' (' + Math.round(st.az) + '°)');
    });
  } else if (s.dark === 'dusk') {
    // No bearings to stars the sun hides: the server offers none until it
    // is six degrees down (nightsky.CIVIL).
    const from = ev.civil && new Date(ev.civil) > new Date() ? ', at ' + at(ev.civil) : '';
    lines.push('', {text: 'Stars for a fix are named once the sun is six degrees down' + from + '.', small: true});
  }
  if (!short && ev.civil && ev.nautical) lines.push('', 'Star sights, evening: ' + at(ev.civil) + ' to ' + at(ev.nautical));
  if (!short && mo.nautical && mo.civil) lines.push('Star sights, morning: ' + at(mo.nautical) + ' to ' + at(mo.civil));
  const pol = byName.Polaris;
  if (s.dark !== 'dusk') {
    if (pol && pol.alt > 0) lines.push('', 'Polaris: ' + pol.alt.toFixed(1) + '° up - your latitude, within a degree');
    else if (s.lat < 0 && byName.Acrux && byName.Acrux.alt > 0) lines.push('', 'The Southern Cross’s long arm points to the south pole of the sky.');
  }
  const up = s.planets.filter(pl => pl.alt > 0).map(pl => pl.name);
  if (!short && up.length) lines.push('Planets up: ' + up.join(', '));
  if (!short) lines.push('', {text: 'North at the top, east on the left, as the sky looks lying on your back. Stars to magnitude 4.5; the navigational stars named.', small: true});
  const x0 = cx + R + w * 0.05;
  canvasWords(ctx, x0, h * 0.05, w - x0 - w * 0.02, lines, Math.max(10, h / 28));
}

/* ---------- the panels ---------- */

function show(id, has) {
  const el = document.getElementById(id);
  el.dataset.has = has ? '1' : '';
  el.hidden = !has;
}
function body(id) { return document.querySelector('#' + id + ' .body'); }

/* The station's name over its place, as a station ID reads: whose station
   this is, from across the room, then where it is. */
function paintWhere(d) {
  const call = CK.callsign ? '<b class="ck-call">' + esc(CK.callsign) + '</b>' : '';
  const place = !d.located ? 'No QTH set' : CK.callsign
    ? esc(d.qth) + (d.grid && d.grid !== d.qth ? ' · ' + esc(d.grid) : '')
    : '<b>' + esc(d.qth) + '</b>' + (d.grid && d.grid !== d.qth ? '<br>' + esc(d.grid) : '');
  document.getElementById('ck-where').innerHTML = call + place;
}

/* ---------- earthquakes ---------- */

/* Earthquakes from the USGS (quakes.py), for Scott's two reasons
   (2026-12-06): a far quake a station could help with - where it struck and
   the reach of the band that carries the path from here now, so a station
   that is up can be the one that is reached - and a quake shaking the QTH,
   where help is likely to come from outside the shaken area: where the
   shaking fades and which bands reach past it. The shaking is the USGS's
   own ShakeMap, read on the unit; until a quake has one, nothing is said
   about its shaking here. */
const ROMAN = ['', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII'];
const roman = m => ROMAN[Math.max(1, Math.min(12, Math.round(m)))];
// The ShakeMap legend's word for the shaking at each level (USGS).
const SHAKING = ['', 'not felt', 'weak', 'weak', 'light', 'moderate', 'strong', 'very strong', 'severe', 'violent',
                 'extreme', 'extreme', 'extreme'];
const shakingWords = m => roman(m) + ', ' + SHAKING[Math.max(1, Math.min(12, Math.round(m)))];
const PAGER_WORDS = {yellow: 'yellow', orange: 'orange', red: 'red', green: 'green'};
const agoWords = hours => hours < 1 ? Math.max(1, Math.round(hours * 60)) + ' minutes ago'
  : hours < 2 ? 'an hour ago' : Math.round(hours) + ' hours ago';
const kmWords = km => distWords(km / MI_KM);

// The quake the screen is for: one shaking the QTH first, else the far one.
function ckQuake() {
  const q = ckQuakes;
  if (!q || !q.on || !q.ok) return null;
  if (q.near) return {kind: 'near', q: q.near};
  if (q.far && q.far.length) return {kind: 'far', q: q.far[0]};
  return null;
}

async function loadQuakes() {
  if (!CK.fetch || !CK.screens.quakes) return;
  try {
    const r = await fetch('/api/clock/quakes');
    if (!r.ok) throw new Error(r.status);
    ckQuakes = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/quakes did not answer: ' + e);
    return;
  }
  const now = ckQuake();
  if (now && now.kind === 'near') ckRegional();
  // The far quake's band: its reach from here, for the station's antenna.
  if (now && now.kind === 'far' && now.q.band) await ckFarReachLoad(now.q.band);
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  ckBar();
  if (ckScreen === 'quake') drawScreen();
}

// The reach map of a band that carries the path to a far quake or volcano,
// asked of the unit as for the focal band, and kept ten minutes.
async function ckFarReachLoad(band) {
  const ask = ckReachQuestionFor(band, true), key = JSON.stringify(ask), had = ckFarReach[band];
  if (had && had.ask === key && Date.now() - had.at < 10 * 60 * 1000) return;
  try {
    const d = await (await fetch('/api/bandplan/reach?' + new URLSearchParams(ask), {cache: 'no-store'})).json();
    if (d.ok) ckFarReach[band] = {ask: key, at: Date.now(), d, field: null};
  } catch (e) { console.warn('station clock: the reach map of ' + band + ' did not answer: ' + e); }
}

// Draw it, in the band's own color, as the Reach screen does.
function ckFarReachDraw(ctx, w, h, band) {
  const r = band && ckFarReach[band];
  if (!r) return false;
  ckReachLay(ctx, w, h, ckScreen, band, r.d, () => r.field || (r.field = reachField(r.d, hexRGB(BAND_COLOR[band]))));
  return true;
}

// The reach map is asked for the quake's band as for the focal band.
/* The question for a band's map. A far quake's or volcano's is the round
   trip - a contact, heard both ways, which is what its words are scored on
   (quakes.far_reach) - so the map drawn and the bands listed agree. */
/* The bands the bands panel calls good or better now that carry no contact
   with a far place: the panel rates each band from here in its best
   direction, and a far place is one path, which may be in the dark when the
   band is wide open the other way. Said on the far screens, so a panel
   saying 20 m Excellent beside a volcano reached only on 60 m reads as two
   answers to two questions, not as one screen disagreeing with itself
   (Scott, 2026-12-07). */
function ckOpenNotThere(reach) {
  if (!ckOutlook || !ckOutlook.ok) return null;
  const there = new Set((reach || []).map(r => bandKey(r.band)));
  const open = (ckOutlook.bands || []).filter(b => b.mhz < 30 && ((b.now && b.now.score) || 0) >= 60
                                               && !there.has(bandKey(b.band))).map(b => bandWords(bandKey(b.band)));
  if (!open.length) return null;
  const list = open.length > 1 ? open.slice(0, -1).join(', ') + ' and ' + open[open.length - 1] : open[0];
  return 'Open from here, but not both ways there now: ' + list;
}

function ckReachQuestionFor(band, round) {
  const was = ckReachBand;
  ckReachBand = band;
  try { return Object.assign(ckReachQuestion(), round ? {mode: 'round'} : {}); } finally { ckReachBand = was; }
}

// A ShakeMap's contours, whole levels only, in the USGS's own colors, each
// named once by its level; drawn with whatever X and Y the map has.
function drawContours(ctx, contours, X, Y, w, h, width) {
  const named = [];
  const size = Math.max(9, h / 40);
  ctx.font = 'bold ' + size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  (contours || []).filter(c => Math.abs(c.mmi - Math.round(c.mmi)) < 0.01).forEach(c => {
    ctx.strokeStyle = c.color; ctx.lineWidth = width;
    let label = null;
    c.lines.forEach(line => {
      ctx.beginPath();
      // On a turned world map a ring can cross the map's edge: it is broken there, not drawn back across.
      line.forEach(([x, y], n) => n && Math.abs(X(x) - X(line[n - 1][0])) < w / 2 ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)));
      ctx.stroke();
      const mid = line[Math.floor(line.length / 2)], mx = X(mid[0]), my = Y(mid[1]);
      if (!label && mx > size && mx < w - size && my > size && my < h - size) label = [mx, my];
    });
    if (label && !named.some(([x, y]) => Math.hypot(x - label[0], y - label[1]) < size * 2.5)) {
      named.push(label);
      ctx.lineWidth = 3; ctx.strokeStyle = 'rgba(5,9,14,.85)'; ctx.strokeText(roman(c.mmi), label[0], label[1]);
      ctx.fillStyle = c.color; ctx.fillText(roman(c.mmi), label[0], label[1]);
    }
  });
}

function quakeMark(ctx, x, y, r) {
  ctx.beginPath();
  for (let i = 0; i < 10; i++) {
    const a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.45 : r;
    i ? ctx.lineTo(x + rr * Math.cos(a), y + rr * Math.sin(a)) : ctx.moveTo(x + rr * Math.cos(a), y + rr * Math.sin(a));
  }
  ctx.closePath();
  ctx.fillStyle = '#ff5a5a'; ctx.fill();
  ctx.lineWidth = 2; ctx.strokeStyle = 'rgba(5,9,14,.9)'; ctx.stroke();
}

function drawQuake() {
  const now = ckQuake();
  if (now.kind === 'near') drawQuakeNear(now.q); else drawQuakeFar(now.q);
}

/* Far: the reach of the band that carries the path best now, on the
   world map, as the Reach screen draws it, with the quake marked on it. */
function drawQuakeFar(q) {
  drawMap();
  const {ctx, w, h, canvas} = ckCanvas.last;
  canvas.setAttribute('aria-label', 'An earthquake far from here, and where the band that carries a contact there both ways reaches now');
  const X = ckX(w), Y = ckY(h);
  ckFarReachDraw(ctx, w, h, q.band);
  drawContours(ctx, q.contours, X, Y, w, h, 1.2);
  if (ckClock && ckClock.located) {
    const size = Math.max(12, w / 38);
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText('◯', X(ckClock.lon) + 1, Y(ckClock.lat) + 1);
    ctx.fillStyle = '#ffffff'; ctx.fillText('◯', X(ckClock.lon), Y(ckClock.lat));
  }
  quakeMark(ctx, X(q.lon), Y(q.lat), Math.max(8, w / 70));
  const short = ckShort();
  const words = [{text: 'Earthquake, M' + q.mag.toFixed(1), big: true},
    esc0(q.place) + (q.km != null ? ', ' + kmWords(q.km) + ' ' + compass(q.bearing) + ' from here' : '') + ', ' + agoWords(q.hours),
    q.pager && q.pager !== 'green' ? 'USGS PAGER: ' + PAGER_WORDS[q.pager] + (q.tsunami ? '; the tsunami flag is up' : '')
      : q.tsunami ? 'The tsunami flag is up' : null,
    q.reach && q.reach.length ? 'Round trip now: ' + reachList(q.reach, short ? 3 : 5) + '. Drawn: ' + bandWords(q.band)
      : q.km != null ? 'No band carries a contact there just now' : null,
    ckOpenNotThere(q.reach),
    short ? null : {text: 'Where phones and the internet are down, a station that can be reached is worth having on the air: ' +
      'to listen, to relay, to carry a welfare message. Drawn is where ' + (q.band ? bandWords(q.band) : 'the band') +
      ' carries a contact both ways from here now, brighter where it is better, and where the quake struck' + (q.contours ? ', with the USGS\'s shaking in rings' : '') + '.', small: true},
    {text: 'USGS, read ' + (ckQuakes.age_minutes ? ageWords(ckQuakes.age_minutes) + ' ago' : 'just now') +
      (short ? '; drawn by ELMER' : '. Drawn by ELMER from the USGS\'s data; not an official product.'), small: true}];
  quakeWordsBox(ctx, w, h, words, [[X(q.lon), Y(q.lat)]].concat(ckClock && ckClock.located ? [[X(ckClock.lon), Y(ckClock.lat)]] : []));
}

/* Near: the region round the QTH, the USGS's shaking in rings, the quake,
   the QTH, and a dashed ring as far as the nearest place the shaking falls
   below "felt" - where help is likely to come from. */
// The ground round the QTH that the screen of a quake shaking it shows:
// the edge of the shaking, or the quake, with room round it.
function quakeNearBox(q) {
  const lat = ckClock.lat, lon = ckClock.lon;
  const half = Math.min(8, Math.max(2.5, (Math.max(q.edge_km || 0, q.km || 0) / 111) * 1.3));
  const halfLon = half * 2 / Math.max(0.2, Math.cos(lat * Math.PI / 180));
  return {west: lon - halfLon, east: lon + halfLon, south: lat - half, north: lat + half};
}

function drawQuakeNear(q) {
  const {ctx, w, h, canvas} = ckCanvas();
  canvas.setAttribute('aria-label', 'An earthquake shaking here, from the USGS ShakeMap');
  const lat = ckClock.lat, lon = ckClock.lon;
  const d = quakeNearBox(q);
  const {X, Y} = regionalBase(ctx, w, h, d, ckRegional());
  drawContours(ctx, q.contours, X, Y, w, h, 2);
  const qx = X(lon), qy = Y(lat), perKm = h / ((d.north - d.south) * 111.2);
  if (q.edge_km) {
    ctx.setLineDash([6, 6]); ctx.strokeStyle = 'rgba(230,236,242,.85)'; ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.arc(qx, qy, q.edge_km * perKm, 0, 2 * Math.PI); ctx.stroke(); ctx.setLineDash([]);
  }
  quakeMark(ctx, X(q.lon), Y(q.lat), Math.max(8, w / 60));
  // The QTH, on a dark edge, so it reads over the rings' colors.
  const cross = Math.max(8, w / 90);
  ctx.beginPath(); ctx.moveTo(qx - cross, qy); ctx.lineTo(qx + cross, qy); ctx.moveTo(qx, qy - cross); ctx.lineTo(qx, qy + cross);
  ctx.strokeStyle = 'rgba(5,9,14,.9)'; ctx.lineWidth = 5; ctx.stroke();
  ctx.strokeStyle = '#ffd166'; ctx.lineWidth = 2.2; ctx.stroke();
  const short = ckShort();
  // The bands, grouped by how each gets there: "80 m and 60 m straight up and back; 40 m one hop".
  const ways = {};
  (q.bands || []).slice(0, 4).forEach(b => (ways[(q.how || {})[b] || ''] = ways[(q.how || {})[b] || ''] || []).push(bandWords(b)));
  const and = list => list.length > 1 ? list.slice(0, -1).join(', ') + ' and ' + list[list.length - 1] : list[0];
  const reachWords = Object.entries(ways).map(([how, list]) => and(list) + (how ? ' ' + how : '')).join('; ');
  const words = [{text: q.shaken ? 'Earthquake: in the shaken area' : 'Earthquake: felt here', big: true},
    'M' + q.mag.toFixed(1) + ', ' + kmWords(q.km) + ' ' + compass(q.bearing) + ', ' + agoWords(q.hours),
    'Shaking here: ' + shakingWords(q.mmi_here) + ' (USGS ShakeMap)',
    q.edge_km != null ? (q.edge_beyond ? 'IV, light, or more as far as the USGS\'s map goes: past ' + kmWords(q.edge_km)
                                       : 'The nearest place shaken less than IV, light: ' + kmWords(q.edge_km) + ' away, the dashed ring') : null,
    reachWords ? 'To reach past it now: ' + reachWords : null,
    short ? null : {text: 'Help is likely to come from outside the shaken area. The lower bands straight up and back - NVIS - ' +
      'reach a few hundred miles with no skip zone, which is how a region\'s emergency nets are worked.', small: true},
    {text: 'USGS ShakeMap' + (short ? '; drawn by ELMER' : '. Drawn by ELMER from the USGS\'s data; not an official product.'), small: true}];
  quakeWordsBox(ctx, w, h, words, [[qx, qy], [X(q.lon), Y(q.lat)]], q.edge_km ? q.edge_km * perKm : 0);
}

const esc0 = t => String(t == null ? '' : t);

/* The words on a backing, in whichever corner keeps the places that matter -
   the quake, the QTH - in sight, and as far as it can from the first of
   them when none can (the ring round it, when there is one, counted in). */
function quakeWordsBox(ctx, w, h, words, keep, ring) {
  if (ckGone()) return;
  const tsize = Math.max(10, h / 30), tw = w * 0.38;
  const th = canvasWords(ctx, 0, 0, tw, words, tsize, true);
  const boxW = tw + tsize * 1.2, boxH = th + tsize, m = w * 0.02;
  const corners = [[m, h * 0.04], [w - boxW - m, h * 0.04], [m, h - boxH - h * 0.04], [w - boxW - m, h - boxH - h * 0.04]];
  const pad = 14 + (ring || 0);
  const cost = ([x, y]) => (keep || []).reduce((c, [px, py], n) => {
    const dx = Math.max(x - px, 0, px - (x + boxW)), dy = Math.max(y - py, 0, py - (y + boxH));
    const gap = Math.hypot(dx, dy);
    return c + (gap < (n ? 14 : pad) ? 1e6 : 0) - (n ? 0 : gap);
  }, 0);
  const [bx, by] = corners.reduce((a, b) => cost(b) < cost(a) ? b : a);
  ctx.fillStyle = 'rgba(3,6,10,.78)'; ctx.fillRect(bx, by, boxW, boxH);
  canvasWords(ctx, bx + tsize * 0.6, by + tsize * 0.5, tw, words, tsize);
}

/* ---------- volcanoes ---------- */

/* The US volcanoes the USGS has raised above normal (volcanoes.py), for the
   earthquakes' two reasons, more rarely: an eruption can cut a place off
   and ground its aircraft, and ash falls where people live. ADVISORY or
   YELLOW and up are marked on the map in their aviation color; WATCH or
   ORANGE and up take a turn, on the reach map of the band that carries
   the path from here now, and a line in the alerts panel. */
const VOLCANO_COLOR = ['#9aa4ae', '#ffd166', '#ff9a3c', '#ff4d4d'];
// The USGS's own words for each level ("Alert Level System").
const VOLCANO_MEANS = {
  ADVISORY: 'Volcano is exhibiting signs of elevated unrest above known background level or, after a change from a higher level, volcanic activity has decreased significantly but continues to be closely monitored for possible renewed increase.',
  WATCH: 'Volcano is exhibiting heightened or escalating unrest with increased potential of eruption, timeframe uncertain, OR eruption is underway but poses limited hazards.',
  WARNING: 'Hazardous eruption is imminent, underway, or suspected.'};
const COLOR_MEANS = {
  ORANGE: 'Volcano is exhibiting heightened or escalating unrest with increased potential of eruption, timeframe uncertain, OR eruption is underway with no or minor volcanic-ash emissions.',
  RED: 'Eruption is imminent with significant emission of volcanic ash into the atmosphere likely OR eruption is underway or suspected with significant emission of volcanic ash into the atmosphere.'};

function ckVolcano() {
  const v = ckVolcanoes;
  return v && v.on && v.ok && v.first ? v.first : null;
}

async function loadVolcanoes() {
  if (!CK.fetch || !CK.screens.volcanoes) return;
  try {
    const r = await fetch('/api/clock/volcanoes');
    if (!r.ok) throw new Error(r.status);
    ckVolcanoes = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/volcanoes did not answer: ' + e);
    return;
  }
  const v = ckVolcano();
  if (v && v.band) await ckFarReachLoad(v.band);
  if (ckClock) { paintSky(ckClock.sky); fit(); }
  ckBar();
  if (ckScreen === 'volcano' || ckScreen === 'map') drawScreen();
}

function volcanoTriangle(ctx, x, y, r, color) {
  // On the date line - the Aleutians - drawn at both edges of the map.
  const w = parseFloat(ctx.canvas.style.width) || ctx.canvas.width;
  if (x < r) volcanoTriangle1(ctx, x + w, y, r, color);
  if (x > w - r) volcanoTriangle1(ctx, x - w, y, r, color);
  volcanoTriangle1(ctx, x, y, r, color);
}

function volcanoTriangle1(ctx, x, y, r, color) {
  ctx.beginPath(); ctx.moveTo(x, y - r); ctx.lineTo(x + r * 0.95, y + r * 0.7); ctx.lineTo(x - r * 0.95, y + r * 0.7); ctx.closePath();
  ctx.fillStyle = color; ctx.fill();
  ctx.lineWidth = 2; ctx.strokeStyle = 'rgba(5,9,14,.9)'; ctx.stroke();
}

// Every volcano at ADVISORY or YELLOW and up, on the world map, in its color.
function volcanoMarks(ctx, w, X, Y) {
  const v = ckVolcanoes;
  if (!CK.screens.volcanoes || !v || !v.on || !v.ok) return;
  (v.marked || []).forEach(m => volcanoTriangle(ctx, X(m.lon), Y(m.lat), Math.max(5, w / 140), VOLCANO_COLOR[m.rank] || VOLCANO_COLOR[1]));
}

const levelWords = v => [v.alert, v.color].filter(Boolean).join(' / ');

/* Its turn: the reach of the band that carries the path from here now, on
   the plain map, as a far quake's, with the volcano marked large. */
function drawVolcano(v) {
  drawMap();
  const {ctx, w, h, canvas} = ckCanvas.last;
  canvas.setAttribute('aria-label', 'A volcano the USGS has raised to ' + levelWords(v) + ', and where the band that carries a contact there both ways reaches now');
  const X = ckX(w), Y = ckY(h);
  ckFarReachDraw(ctx, w, h, v.band);
  (ckVolcanoes.marked || []).forEach(m => m.vnum !== v.vnum &&
    volcanoTriangle(ctx, X(m.lon), Y(m.lat), Math.max(5, w / 140), VOLCANO_COLOR[m.rank] || VOLCANO_COLOR[1]));
  if (ckClock && ckClock.located) {
    const size = Math.max(12, w / 38);
    ctx.font = size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText('◯', X(ckClock.lon) + 1, Y(ckClock.lat) + 1);
    ctx.fillStyle = '#ffffff'; ctx.fillText('◯', X(ckClock.lon), Y(ckClock.lat));
  }
  volcanoTriangle(ctx, X(v.lon), Y(v.lat), Math.max(9, w / 60), VOLCANO_COLOR[v.rank] || VOLCANO_COLOR[2]);
  const short = ckShort();
  // Since when: a volcano can stay at one level for years (Great Sitkin, ORANGE since July 2021).
  const since = v.changed ? ', since ' + new Date(v.changed).toLocaleDateString('en-US', {month: 'long', day: 'numeric', year: 'numeric'}) : '';
  const meaning = VOLCANO_MEANS[v.alert] || COLOR_MEANS[v.color];
  const syn = v.synopsis && v.synopsis.length > 260 ? v.synopsis.slice(0, 257).replace(/\s+\S*$/, '') + '…' : v.synopsis;
  const words = [{text: 'Volcano: ' + esc0(v.name), big: true},
    (v.region ? esc0(v.region) : 'The US') + (v.km != null ? ', ' + kmWords(v.km) + ' ' + compass(v.bearing) + ' from here' : ''),
    'USGS: ' + (v.alert ? v.alert : '') + (v.alert && v.color ? '; aviation color code ' : '') + (v.color || '') + since,
    v.reach && v.reach.length ? 'Round trip now: ' + reachList(v.reach, short ? 3 : 5) + '. Drawn: ' + bandWords(v.band)
      : v.km != null ? 'No band carries a contact there just now' : null,
    ckOpenNotThere(v.reach),
    short || !meaning ? null : {text: v.alert + ', in the USGS\'s words: "' + meaning + '"', small: true},
    short || !syn ? null : {text: esc0(syn), small: true},
    {text: 'USGS volcano notice' + (v.sent ? ' of ' + when(v.sent) : '') +
      (short ? '; drawn by ELMER' : '. Drawn by ELMER from the USGS\'s data; not an official product.'), small: true}];
  quakeWordsBox(ctx, w, h, words, [[X(v.lon), Y(v.lat)]].concat(ckClock && ckClock.located ? [[X(ckClock.lon), Y(ckClock.lat)]] : []));
}

/* ---------- the alerts ---------- */

/* Who may need a radio amateur now (alerts.py; Scott, 2026-12-06): the
   weather warnings, the quakes, the volcanoes, the tsunamis and the
   tropical cyclones, in one ranked list, in the tiers the Station clock page prints - here, someone
   may need a station now, worth watching - each line with the band that
   reaches it from here now and where to listen. From across the room the
   first two tiers color the panel, red or amber, and move it to the top of
   the column beside the map. With nothing out, one line says what is
   watched and how old each reading is, so a quiet panel is not mistaken
   for a dead one. ELMER advises; it never transmits or calls anyone. */
let ckAlerts = null;
const ALERTS_HEARD = 'elmer.clock.alerts.heard';
const SHOWN_ALERTS = 5;

async function loadAlerts() {
  if (!CK.fetch) { ckAlerts = null; paintAlerts(); return; }
  try {
    const r = await fetch('/api/clock/alerts');
    if (!r.ok) throw new Error(r.status);
    ckAlerts = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock/alerts did not answer: ' + e);
    return;
  }
  paintAlerts();
  fit();
}

const agoAt = iso => agoWords(Math.max(0, (Date.now() - new Date(iso)) / 3600e3));
// GDACS's events run for days: an hour count to two days, then the day.
const dayOf = iso => new Date(iso).toLocaleDateString('en-US', {month: 'short', day: 'numeric'});
const gdacsWhen = i => (Date.now() - new Date(i.when)) / 3600e3 < 48 ? agoAt(i.when)
  : (['EQ', 'VO'].includes(i.hazard) ? 'on ' : 'since ') + dayOf(i.when);
const gdacsWords = i => i.gdacs ? ', GDACS ' + esc(i.gdacs) : '';
const khzWords = l => l.khz.map(k => String(k)).join(' or ') + ' kHz';
const dayYear = iso => new Date(iso).toLocaleDateString('en-US', {month: 'long', day: 'numeric', year: 'numeric'});

/* What the screen showing shows (Scott, 2026-12-08): within each tier,
   the alerts on it come first, so the panel speaks of the map beside it -
   the warning in the next county while the radar is up, the volcano on
   its own screen - and what is off it waits its turn in the same tier.
   The tiers themselves never move: "someone may need a station now" stays
   above "worth watching" whatever is on the screen. A world map counts as
   it is drawn now, turned and drawn near; the radar and the shaking round
   the QTH as their own ground. A weather warning is the QTH's own, so it
   is where the QTH is; a notice has no place and is on no screen. The moon
   and the stars are not maps, and leave the order as it came. */
const boxHas = d => (lat, lon) => lat >= d.south && lat <= d.north &&
  [lon, lon - 360, lon + 360].some(x => x >= d.west && x <= d.east);
function ckOnScreen() {
  if (ckScreen === 'radar') return ckRadar && ckRadar.ok ? boxHas(ckRadar) : null;
  if (ckScreen === 'quake') {
    const q = ckQuake();
    if (q && q.kind === 'near') return ckClock && ckClock.located ? boxHas(quakeNearBox(q.q)) : null;
  }
  if (!ckWorldScreen(ckScreen)) return null;
  const v = ckViewOf(ckScreen);
  return (lat, lon) => Math.abs(wrap180(lon - v.lon)) <= 180 / v.zoom && Math.abs(lat - v.lat) <= 90 / v.zoom;
}
function alertsInOrder() {
  const items = (ckAlerts && ckAlerts.items) || [], has = ckOnScreen();
  if (!has) return items;
  const qth = ckClock && ckClock.located ? [ckClock.lat, ckClock.lon] : null;
  const on = i => { const p = i.lat != null ? [i.lat, i.lon] : i.kind === 'weather' ? qth : null; return !!p && has(p[0], p[1]); };
  return items.map((i, n) => [i.tier, on(i) ? 0 : 1, n, i])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]).map(x => x[3]);
}
const alertsKey = items => items.map(i => i.id).join('|');
// The screen changed, or a map was moved: the panel again, if its order has.
function alertsFollow() {
  if (!ckAlerts || !ckAlerts.on || alertsKey(alertsInOrder()) === paintAlerts.key) return;
  paintAlerts(true);
  fit();
}

function alertLine(i) {
  const cls = i.tier === 1 ? 'ck-here' : i.tier === 2 ? 'ck-warn' : 'tiny';
  const where = i.km != null ? ', ' + kmWords(i.km) + ' ' + compass(i.bearing) : '';
  let what = '<b>' + esc(i.title) + '</b>';
  // The NWS's own line on what it is about (wxalerts.gist): a Special
  // Weather Statement is otherwise only its name.
  if (i.kind === 'weather') what += (i.ends ? ' until ' + at(i.ends) : '') + (i.over ? ', over the QTH' : '') +
    (i.what ? ': ' + esc(i.what) : '');
  else if (i.kind === 'quake') {
    // A tsunami from this quake, from the warning centers, is said here
    // rather than on a line of its own (alerts._with_quakes).
    const wave = i.wave ? ', ' + esc(i.wave.words) + ' (' + i.wave.centers.map(esc).join(', ') + ')'
      : i.tsunami ? ', tsunami flag' : '';
    what += i.mmi_here ? where + (i.when ? ', ' + agoAt(i.when) : '') + ': shaking here ' + shakingWords(i.mmi_here) + wave
      : ' ' + esc(i.place) + where + (i.pager && i.pager !== 'green' ? ', PAGER ' + esc(i.pager) : '') +
        gdacsWords(i) + wave + (i.when ? ', ' + agoAt(i.when) : '') + (i.unmapped ? ', not yet mapped by the USGS' : '');
  } else if (i.kind === 'tsunami') what += ', ' + i.centers.map(esc).join(' and ') + ': ' +
    (i.mag ? 'M' + i.mag.toFixed(1) + ' ' : '') + esc(i.place) + where + (i.when ? ', ' + agoAt(i.when) : '');
  else if (i.kind === 'storm') what += (i.category ? ', Category ' + i.category : '') + ', ' + esc(i.center) +
    gdacsWords(i) + (i.warnings ? ': watches or warnings out' : '') + where;
  // GDACS's own words for it, and the countries when its name does not say them.
  else if (i.kind === 'gdacs') what += ', GDACS ' + esc(i.color) + (i.words ? ': ' + esc(i.words) : '') +
    (i.country && !i.title.includes(i.country) ? ', ' + esc(i.country) : '') + where + ', ' + gdacsWhen(i);
  else if (i.kind === 'notice') what += ', ' + esc(i.source) + (i.when ? ', ' + agoAt(i.when) : '');
  // The net's own sentence, and its alert level without the explanation.
  else if (i.kind === 'net') what += i.state === 'active'
    ? ': \u201c' + esc(i.words) + '\u201d' + (i.level ? '; ' + esc(i.level.split(' - ').slice(0, 2).join(' - ')) : '')
    : ': its page has changed, and whether the net is active cannot be read here; see hwn.org';
  // Raised within the last three days, how long ago; one standing longer
  // (near, or at WARNING or RED), since when (volcanoes.FRESH_DAYS).
  else what += (i.region ? ', ' + esc(i.region) : '') + ', ' + esc(levelWords(i)) + gdacsWords(i) + where +
    (i.near ? ', within ' + distWords(100) : '') +
    (i.since ? (i.fresh ? ', raised ' + agoAt(i.since) : ', since ' + dayYear(i.since)) : '');
  let how = '';
  if (i.kind === 'weather' && i.nwr) how = 'NWR ' + esc(i.nwr.call) + ' ' + esc(i.nwr.site) + ', ' + esc(i.nwr.freq) + ' MHz';
  else if (i.band) {
    const listen = i.listen ? '; listen on ' + khzWords(i.listen) + (i.listen.band !== i.band ? ' (' + bandWords(i.listen.band) + ')' : '') : '';
    // Every band the reach map scores there, best chance first (quakes.far_reach).
    how = i.reach && i.reach.length ? 'Round trip now: ' + reachList(i.reach, ckShort() ? 3 : 5) + listen
      : (i.mmi_here ? 'Past the shaking, ' : '') + bandWords(i.band) + ' reaches it now' + listen;
  } else if (i.km != null && !i.unmapped && i.kind !== 'weather') how = 'No band carries a contact there just now';
  return '<div class="ck-alert-line ' + cls + '"' + (i.screen ? ' data-screen="' + esc(i.screen) + '"' : '') + '>' + what +
    (how ? '<br><span class="ck-alert-how">' + how + '</span>' : '') + '</div>';
}

function quietLine(watching) {
  const each = (watching || []).map(w => w.ok
    ? esc(w.source) + ' ' + (w.age_minutes ? ageWords(w.age_minutes) + ' ago' : 'just now')
      + (w.failing_since ? ' (not answering since ' + when(w.failing_since) + ')' : '')
    : esc(w.source) + (w.failing_since ? ' not answering since ' + when(w.failing_since) : ' not in hand yet'));
  return '<div class="tiny">Nothing out' + (each.length ? '. Read: ' + each.join(', ') : '') + '</div>';
}

function paintAlerts(reordered) {
  const el = document.getElementById('ck-alerts');
  if (!el) return;
  const a = ckAlerts;
  if (!a || !a.on) { show('ck-alerts', false); return; }
  const items = alertsInOrder();
  paintAlerts.key = alertsKey(items);
  const top = items.length ? items[0].tier : null;
  el.classList.toggle('ck-alert-1', top === 1);
  el.classList.toggle('ck-alert-2', top === 2);
  // The first two tiers at the top of the column beside the map; the third
  // where the log was, under it (fit places the panels by rank).
  if (top && top <= 2) { el.dataset.rank = '0'; delete el.dataset.under; }
  else { el.dataset.rank = '7'; el.dataset.under = '1'; }
  el.querySelector('h2').textContent = top === 1 ? 'Alerts: here' : top === 2 ? 'Alerts: someone may need a station' : 'Alerts';
  // As many lines as there is room for (fit trims them from the foot, as
  // it trims the parks), and under them how many more there are.
  body('ck-alerts').dataset.total = items.length;
  body('ck-alerts').innerHTML = items.length
    ? items.slice(0, SHOWN_ALERTS).map(alertLine).join('') + '<div class="tiny" id="ck-alerts-foot"></div>'
    : quietLine(a.watching);
  show('ck-alerts', true);
  if (!reordered) alertTone(items);
}

/* A neutral tone, two short notes, when an alert of the first two tiers
   first comes - only with its switch on, and once for each alert in this
   browser, however often the clock comes up. A browser keeps sound off
   until the page has been touched once. */
let ckAudio = null;
function alertTone(items) {
  if (!CK.alert_tone) return;
  const urgent = items.filter(i => i.tier <= 2).map(i => i.id);
  let heard = [];
  try { heard = JSON.parse(localStorage.getItem(ALERTS_HEARD) || '[]'); } catch (e) { heard = []; }
  if (!urgent.some(id => !heard.includes(id))) return;
  try { localStorage.setItem(ALERTS_HEARD, JSON.stringify(urgent.concat(heard.filter(id => !urgent.includes(id))).slice(0, 60))); }
  catch (e) { /* a browser that keeps nothing hears it each time */ }
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    ckAudio = ckAudio || new Ctx();
    if (ckAudio.state === 'suspended') ckAudio.resume();
    [0, 0.35].forEach(at0 => {
      const o = ckAudio.createOscillator(), g = ckAudio.createGain(), t = ckAudio.currentTime + 0.05 + at0;
      o.frequency.value = 660;
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.12, t + 0.01);
      g.gain.setValueAtTime(0.12, t + 0.2); g.gain.linearRampToValueAtTime(0, t + 0.22);
      o.connect(g).connect(ckAudio.destination); o.start(t); o.stop(t + 0.25);
    });
  } catch (e) { console.warn('station clock: the alert tone did not sound: ' + e); }
}

function paintSky(sky) {
  if (!sky || !sky.ok) {
    body('ck-sky').innerHTML = '<span class="muted">No reading of the sky in hand yet.</span>';
    show('ck-sky', true);
    return;
  }
  const num = (label, v) => v == null || v === '' ? '' : '<div class="ck-num"><b>' + esc(v) + '</b>' + label + '</div>';
  const read = sky.fetched ? 'read ' + when(sky.fetched) : '';
  // Old, and why: a fetch on its way, or the source not answering. "A new
  // one on its way" was said all night by a unit with no connection.
  const age = !sky.stale ? '' : ' · ' + ageWords(sky.age_minutes) + ' old' +
    (sky.failing_since ? '; hamqsl.com has not answered since ' + when(sky.failing_since)
                       : ', a new one on its way');
  body('ck-sky').innerHTML = '<div class="ck-nums">' +
    num('solar flux', sky.sfi) + num('sunspots', sky.sunspots) + num('K index', sky.k_index) +
    num('A index', sky.a_index) + num('X-ray', sky.xray) +
    num('solar wind, km/s', sky.solar_wind) + num('aurora', sky.aurora) + '</div>' +
    (sky.verdict ? '<div class="tiny" style="margin-top:.25rem">' + esc(sky.verdict) + '</div>' : '') +
    (ckDrap && ckDrap.ok ? '<div class="tiny">' + (ckDrap.quiet
        ? 'No HF absorption (NOAA D-RAP, ' + esc(when(ckDrap.valid)) + ')'
        : 'HF absorption to ' + ckDrap.max.toFixed(1) + ' MHz at worst: on the map, in turn') + '</div>' : '') +
    weatherLines() +
    '<div class="tiny ' + (sky.failing_since ? 'ck-old' : 'muted') + '">' + read + age + '</div>';
  show('ck-sky', true);
}

/* The weather in the sky panel: lightning near, and the radar's clear sky
   when there is no rain to give the radar a turn. The warnings are in the
   alerts panel (paintAlerts). */
function lightningLine() {
  const lg = ckLightning;
  if (!lg || !lg.on || !lg.covered || !lg.ok) return null;
  if (lg.stale) return {old: 'lightning reading ' + ageWords(lg.age_minutes) + ' old' +
                             (lg.failing_since ? ', nowCOAST not answering since ' + when(lg.failing_since) : '')};
  const n = lg.nearest;
  if (n && n.mi <= lg.near_mi) return {near: 'Lightning ' + distWords(n.mi) + ' ' + compass(n.bearing) + ', the last 15 minutes'};
  return {clear: 'no lightning within ' + distWords(lg.near_mi)};
}

function weatherLines() {
  // The warnings themselves, and the transmitter to listen on, are in the
  // alerts panel (paintAlerts); here, the radar and the lightning.
  const rd = ckRadar, lt = lightningLine();
  const bolt = lt && lt.near ? '<div class="ck-warn"><b>' + esc(lt.near) + '</b></div>' : '';
  const stale = lt && lt.old ? '<div class="tiny ck-old">' + esc(lt.old) + '</div>' : '';
  return bolt + (rd && rd.on && rd.ok && !rd.wet ? '<div class="tiny">Radar: no rain or snow within ' + distWords(170) +
                 (lt && lt.clear ? ', ' + lt.clear : '') + '</div>' : '') + stale;
}

function paintSun(d) {
  const s = d.sun, m = d.moon, lines = [];
  const row = (k, v) => '<div class="ck-row"><span class="k">' + k + '</span><span class="v">' + v + '</span></div>';
  if (d.located) {
    if (s.up_all_day) lines.push(row('Sun', 'up all day'));
    else if (s.down_all_day) lines.push(row('Sun', 'down all day'));
    else {
      lines.push(row('Sunrise, sunset', at(s.rise) + ' · ' + at(s.set)));
      if (s.set && s.d_layer_set) lines.push(row('Gray line, evening', at(s.set) + '–' + at(s.d_layer_set)));
      if (s.d_layer_rise && s.rise) lines.push(row('Gray line, morning', at(s.d_layer_rise) + '–' + at(s.rise)));
    }
    lines.push(row('Sun now', s.altitude > 0 ? Math.round(s.altitude) + '° up' : Math.round(-s.altitude) + '° down'));
  }
  const phase = m.phase || {};
  let moon = esc(phase.name || '') + ', ' + Math.round((phase.lit || 0) * 100) + '% lit';
  if (d.located && m.altitude != null) {
    moon += m.up ? ' · up ' + Math.round(m.altitude) + '°' + (m.verdict ? ', EME ' + esc(m.verdict) : '')
                 : (m.rise ? ' · rises ' + at(m.rise) : ' · down');
  }
  lines.push(row('Moon', moon));
  const met = d.meteors || {};
  if (met.now) lines.push(row('Meteors', esc(met.now.name) + (met.now.days ? ', peak in ' + met.now.days + ' d' : ', peak today') + ' (ZHR ' + met.now.zhr + ')'));
  else if (met.next && met.next.days <= 14) lines.push(row('Meteors', esc(met.next.name) + ' in ' + met.next.days + ' days'));
  if (!d.located) lines.push('<div class="tiny muted">Set a QTH for the times from here.</div>');
  body('ck-sun').innerHTML = lines.join('');
  show('ck-sun', true);
}

const EME_WORD = {good: 'q4', fair: 'q2', poor: 'q1', down: 'q0'};

function paintEme(d) {
  if (!CK.eme) return;
  const e = d.eme;
  if (!e) {
    body('ck-eme').innerHTML = '<span class="muted">' + (d.located ? 'The moon is not in hand this minute.'
                                                                    : 'Set a QTH for the moon from here.') + '</span>';
    show('ck-eme', true);
    return;
  }
  const row = (k, v) => '<div class="ck-row"><span class="k">' + k + '</span><span class="v">' + v + '</span></div>';
  const lines = [];
  lines.push('<div><span class="ck-eme-word ' + (EME_WORD[e.verdict] || 'q0') + '">' + esc(e.verdict) + '</span> ' +
             '<span class="tiny">' + esc((e.reasons || []).join('; ')) + '</span></div>');
  if (e.up) {
    lines.push(row('Point', 'az ' + Math.round(e.azimuth) + '° · el ' + Math.round(e.altitude) + '°'));
    if (e.set) lines.push(row('Sets', at(e.set)));
  } else if (e.rise) lines.push(row('Rises', at(e.rise)));
  const loss = e.loss_db || 0;
  lines.push(row('Path loss', Math.abs(loss) < 0.05 ? 'the average'
                 : Math.abs(loss).toFixed(1) + ' dB ' + (loss > 0 ? 'over' : 'under') + ' the average'));
  lines.push(row('From the sun', Math.round(e.sun_separation) + '°'));
  lines.push(row('Declination', (e.declination >= 0 ? '+' : '') + Math.round(e.declination) + '°'));
  const p = e.partner;
  if (p) {
    const spans = p.windows || [];
    const now = Date.now();
    let when = 'no window in the next day';
    if (spans.length) {
      const [a, b] = spans[0];
      when = new Date(a).getTime() <= now + 60000 ? 'both see it now, until ' + at(b) : 'both see it ' + at(a) + '–' + at(b);
    }
    lines.push(row('Sked, ' + esc(p.grid), (p.distance != null ? p.distance + ' ' + esc(CK.unit) + ' · ' : '') + when));
  }
  body('ck-eme').innerHTML = lines.join('');
  show('ck-eme', true);
}

function paintSpots(sp) {
  // Switched off, no panel, and so no parks on the map (fit) or in the bands.
  if (!CK.panels.parks) { show('ck-spots', false); return; }
  const rows = (sp && sp.rows) || [];
  if (!rows.length) {
    body('ck-spots').innerHTML = '<span class="muted">' +
      (sp && sp.stale ? 'The last sample of the spot feed is over an hour old.' : 'No activators in the latest sample.') + '</span>';
    show('ck-spots', true);
    return;
  }
  const html = rows.map((r, i) => {
    let how = esc(r.band || '') + ' ' + esc(r.mode || '');
    if (r.distance != null) how += ' · ' + r.distance + ' ' + esc(CK.unit) + ' ' + r.bearing + '°';
    const word = r.rated ? '<div class="how ' + (r.works ? QUALITY(r.score || 0) : 'q0') + '">' + esc(r.label || '') + '</div>' : '';
    // The park's mark, as on the map: a tree in its band's color.
    const css = BAND_CSS[bandKey(r.band)];
    const pin = r.lat != null && r.lon != null
      ? '<svg class="pin" viewBox="-1.4 -2.3 2.8 3.9" aria-hidden="true"' + (css ? ' style="--band:var(--' + css + ')"' : '') +
        '><rect x="-.32" y=".9" width=".64" height=".5" fill="#c9b18a"/><path d="M0 -2.1L-1 -.2L-.45 -.2L-1.25 .9L1.25 .9' +
        'L.45 -.2L1 -.2Z" fill="currentColor" stroke="rgba(255,255,255,.9)" stroke-width=".16" stroke-linejoin="round"/></svg>' : '';
    return '<div class="ck-spot" data-trim="1" data-i="' + i + '"><div class="who">' + pin + '<b>' + esc(r.call) + '</b> ' + esc(r.ref) +
      ' <span class="muted">' + esc(r.name || '') + '</span><div class="tiny muted">' + how + '</div></div>' + word + '</div>';
  }).join('');
  body('ck-spots').innerHTML = html + '<div class="tiny muted" id="ck-spots-foot"></div>';
  body('ck-spots').dataset.total = sp.count;
  show('ck-spots', true);
}

/* The strip across the top when the readings have stopped: the unit not
   answering this page, or the sky not renewed and its source not answering.
   A reading a few minutes past its time with a fetch under way is not news;
   one with fetches failing, or over an hour old, is. */
function paintStale() {
  const el = document.getElementById('ck-stale');
  if (!el) return;
  const sky = (ckClock && ckClock.sky) || {};
  let big = '', small = '';
  if (Date.now() - ckAnswered > SILENT_MS) {
    big = 'The unit has not answered since ' + localTime(new Date(ckAnswered));
    small = 'Everything on this screen is from then. The clock itself keeps time.';
  } else if (sky.ok && sky.stale && (sky.failing_since || sky.age_minutes >= 60)) {
    big = 'No new readings since ' + when(sky.fetched);
    small = (sky.failing_since
      ? 'hamqsl.com, where the sky comes from, has not answered since ' + when(sky.failing_since) +
        (sky.tried ? ' (last tried ' + at(sky.tried) + ')' : '') + '. '
      : '') + 'The sky and the bands here are from ' + when(sky.fetched) + '.';
  }
  el.innerHTML = big ? esc(big) + '<small>' + esc(small) + '</small>' : '';
  const was = el.hidden;
  el.hidden = !big;
  if (was !== el.hidden) layout();
}
window.ckPaintStale = paintStale;

/* Whether the calibration still stands for here and now, by the guide's
   rules for when to run it (forecastlog.standing): a quiet line when it does,
   and what would bring it up to date when it does not. */
function calibrationWords(st) {
  if (!st) return '';
  const day = iso => { const d = iso ? new Date(iso) : null;
    return d && !isNaN(d) ? d.toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'}) : ''; };
  const there = 'on the Propagation page';
  switch (st.state) {
    case 'current': return 'Calibrated for here: this month from a run on ' + day(st.made) + '.';
    case 'due': return 'This month\'s calibration is from a run on ' + day(st.made) +
                       '; a quarter run ' + there + ' would bring it up to date.';
    case 'month': return 'This month is not calibrated yet; a quarter run ' + there + ' would measure it.';
    case 'moved':
      return 'Calibrated about ' + st.distance + ' ' + CK.unit + ' from here; run it again for this QTH, ' + there + '.';
    case 'none': return 'Not calibrated for this place yet: Calibrate my forecast, ' + there + '.';
  }
  return '';
}

/* Spots per band, at a band row's end: the stations WSJT-X decoded here in
   the last fifteen minutes, in the band's color, and the POTA activators on
   it, in the parks color - each slot kept when empty, so the boxes line up. */
function bandCounts(name) {
  const c = CK.band_spots && ckClock && ckClock.per_band;
  if (!c) return '';
  const key = bandKey(name), heard = c.hearing ? c.heard[key] || 0 : 0, pota = c.pota[key] || 0;
  const css = BAND_CSS[key];
  return '<span class="ck-counts">' +
    (heard ? '<b class="ck-n heard"' + (css ? ' style="--band:var(--' + css + ')"' : '') + '>' + heard + '</b>'
           : '<b class="ck-n none"></b>') +
    (!CK.panels.parks ? '' : pota ? '<b class="ck-n pota">' + pota + '</b>' : '<b class="ck-n none"></b>') + '</span>';
}

/* What the boxes are, under the bands. */
function countsKey(c) {
  return (c.hearing ? 'Boxes: stations WSJT-X decoded here in the last ' + c.minutes + ' minutes, in the band\'s color'
                    : 'Boxes: WSJT-X has not been heard from in ' + c.minutes + ' minutes') +
    (CK.panels.parks ? '; <b class="ck-n pota" style="display:inline-block">n</b> POTA activators.' : '.');
}

function paintBands(o) {
  if (!o || !o.ok) {
    body('ck-bands').innerHTML = '<span class="muted">No outlook without a reading of the sky.</span>';
    show('ck-bands', true);
    return;
  }
  // Above about 30 MHz the model has nothing to say, so 6 m is left to the
  // Band Plan, which says what the network is reporting instead.
  const counts = CK.band_spots && ckClock && ckClock.per_band;
  const rows = (o.bands || []).filter(b => b.mhz < 30).map(b => {
    const score = (b.now && b.now.score) || 0;
    // The first box is now - the word beside it - and the rest the hours ahead.
    const cells = (b.hours || []).slice(0, 7).map((h, i) => '<i class="' + QUALITY(h.score) + '" title="' +
      (i ? at(h.at) : 'Now') + ' ' + h.score + '/100"></i>').join('');
    const mine = !CK.permitted || CK.permitted.indexOf(bandKey(b.band)) >= 0;
    const focal = CK.screens.reach && bandKey(b.band) === ckReachBand;
    return '<div class="ck-band ' + QUALITY(score) + (mine ? '' : ' not-yours') + (counts ? ' counted' : '') +
      (focal ? ' focal' : '') + '" data-band="' + esc(bandKey(b.band)) + '"' +
      (focal && BAND_CSS[bandKey(b.band)] ? ' style="--band:var(--' + BAND_CSS[bandKey(b.band)] + ')"' : '') +
      (CK.screens.reach ? ' role="button" tabindex="0" title="Show where ' + esc(b.band) + ' reaches from here"' : '') + '>' +
      bandName(b.band) + '<span class="word">' + esc((b.now && b.now.label) || '') +
      '</span><span class="ck-strip">' + cells + '</span>' + bandCounts(b.band) + '</div>';
  }).join('');
  // How good the outlook has been, from this unit's own record, with the
  // count beside it - said only once there is a record to say. Until then
  // the line rests: "not yet enough record here" read across a room as the
  // unit not knowing where it was, when the calibration page already says
  // what the record is and how it grows (Scott, 2026-11-30).
  let record = '';
  const six = o.record && o.record.skill && o.record.skill.by_lead && o.record.skill.by_lead['6'];
  if (!o.located) record = 'Now only: set a QTH for the next six hours from here.';
  else {
    record = calibrationWords(o.record && o.record.standing);
    if (six && six.n >= 24 && six.mae != null) {
      record += ' Six hours ahead, the MUF forecast has been off by ' + six.mae.toFixed(1) +
        ' MHz on average here (' + six.n + ' readings).';
    }
  }
  const sky = (ckClock && ckClock.sky) || {};
  const from = sky.stale && sky.fetched ? 'From the sky as read ' + when(sky.fetched) + '. ' : '';
  body('ck-bands').innerHTML = rows + '<div class="tiny muted" style="margin-top:.2rem">' +
    (from ? '<span class="ck-old">' + esc(from) + '</span>' : '') + 'Now and the next six hours. ' + record +
    (counts ? '<br>' + countsKey(counts) : '') + '</div>';
  show('ck-bands', true);
}

/* ---------- fitting the screen ---------- */

/* Measured, not assumed. Everything with something to show goes in, each
   panel in its home: the bands, the sky, the sun and the spots beside the
   map, the beacons and the log under it. Then, while the column beside the
   map overflows, the spot list gives up rows from its foot (down to three),
   and after that its lowest-ranked panel moves down under the map. Under
   the map the same again, and there a panel that still does not fit is
   left out - always the lowest-ranked one left. On a tall screen there is
   no room beside the map, so there is one column and it is all ranked
   together. Nothing is shrunk to make room, and nothing is cut in half. */
function fit() {
  // Large, the panels are set aside and nothing can be measured: they stay
  // as they were last fitted, and the parks on the map are as many as the
  // spots panel showed then, from its newest rows (five, opened large).
  if (ckLarge && !tall()) { fitPins(fit.pinned == null ? 5 : fit.pinned); return; }
  const side = document.getElementById('ck-side'), under = document.getElementById('ck-under');
  const all = Array.from(document.querySelectorAll('.ck-p')).sort((a, b) => a.dataset.rank - b.dataset.rank);
  all.forEach(p => {
    (p.dataset.under && !tall() ? under : side).appendChild(p);
    p.hidden = !p.dataset.has;
  });
  const over = el => el.scrollHeight > el.clientHeight + 1;
  const spots = document.getElementById('ck-spots');
  const trims = Array.from(spots.querySelectorAll('[data-trim]'));
  trims.forEach(r => { r.hidden = false; });
  let shown = trims.length;
  // The line under a trimmed list ("3 of 88 activators...") is written in
  // before anything is measured, so the trimming leaves room for it; written
  // after, as it was, it added a line to a column just measured as full, and
  // the column overflowed by that line on a first fit. Taken away again at
  // the end if nothing was trimmed, which can only make room.
  const foot = document.getElementById('ck-spots-foot');
  const total = +body('ck-spots').dataset.total || trims.length;
  const footWords = n => n < total ? n + ' of ' + total + ' activators, the best placed from here first' : '';
  if (foot) foot.textContent = footWords(Math.min(trims.length, total - 1));
  const trim = area => { while (spots.parentNode === area && !spots.hidden && over(area) && shown > 3) trims[--shown].hidden = true; };
  // The alerts the same way, down to the first: a warning out is one line
  // in the panel however little room there is, rather than the panel left
  // out whole as the log was (it was often left out on a laptop's screen
  // with the parks and the beacons on).
  const alerts = document.getElementById('ck-alerts');
  const alertRows = Array.from(alerts.querySelectorAll('.ck-alert-line'));
  const alertTotal = +body('ck-alerts').dataset.total || alertRows.length;
  let alertsShown = alertRows.length;
  const alertFoot = () => {
    const f = document.getElementById('ck-alerts-foot');
    if (f) f.textContent = alertsShown < alertTotal ? 'and ' + (alertTotal - alertsShown) + ' more' : '';
  };
  const alertsWhole = () => { alertRows.forEach(r => { r.hidden = false; }); alertsShown = alertRows.length; alertFoot(); };
  const trimAlerts = area => {
    while (alerts.parentNode === area && !alerts.hidden && over(area) && alertsShown > 1) {
      alertRows[--alertsShown].hidden = true;
      alertFoot();
    }
  };
  alertsWhole();
  const ranked = area => all.filter(p => p.parentNode === area && !p.hidden);
  trim(side);
  if (!tall()) {
    while (over(side) && ranked(side).length > 1) {
      const last = ranked(side).pop();
      // An alert at the top of the column gives up its last lines before
      // the bands or the sky give up their place beside the map.
      if (+last.dataset.rank <= 2 && alerts.parentNode === side && !alerts.hidden && alertsShown > 1) {
        trimAlerts(side);
        continue;
      }
      under.insertBefore(last, under.firstChild);
      if (last === spots) { trims.forEach(r => { r.hidden = false; }); shown = trims.length; }
      if (last === alerts) alertsWhole();
    }
    trim(under);
  }
  const area = tall() ? side : under;
  trimAlerts(area);
  for (let list = ranked(area); over(area) && list.length; list = ranked(area)) list.pop().hidden = true;
  // Room left beside the map. Panels move under it while the column beside
  // it overflows, and the lowest of them may then be left out for want of
  // room there - while the column it left has room to spare, empty under
  // the sun and the moon. So a panel left out is tried beside the map, in
  // rank order, and kept where it fits; the first that does not stays out,
  // and so does everything ranked below it.
  if (!tall()) {
    for (const p of all.filter(p => p.hidden && p.dataset.has)) {
      side.appendChild(p);
      p.hidden = false;
      if (p === alerts) { alertsWhole(); trimAlerts(side); }
      if (over(side)) { p.hidden = true; break; }
    }
  }
  if (foot) foot.textContent = footWords(shown);
  window.ckFitted = all.filter(p => !p.hidden).map(p => p.id);
  // The parks on the map are the ones the panel shows, now that it is
  // known which those are: none when the panel is left out.
  fit.pinned = spots.hidden ? 0 : shown;
  fitPins(fit.pinned);
}

function fitPins(count) {
  const rows = (ckClock && ckClock.spots && ckClock.spots.rows) || [];
  const trims = Array.from(document.querySelectorAll('#ck-spots [data-trim]')).slice(0, count);
  const pins = trims.map(r => rows[+r.dataset.i]).filter(r => r && r.lat != null && r.lon != null);
  const key = pins.map(r => r.call + '@' + r.ref).join(' ');
  if (key !== ckPinKey) {
    ckPins = pins; ckPinKey = key;
    if (ckScreen === 'map') drawScreen();
  }
}

function layout() { drawScreen(); fit(); }

/* ---------- asking the server ---------- */

async function loadClock() {
  try {
    const r = await fetch('/api/clock');
    if (!r.ok) throw new Error(r.status);
    ckClock = await r.json();
  } catch (e) {
    console.warn('station clock: /api/clock did not answer: ' + e);
    paintStale();
    return;
  }
  ckAnswered = Date.now();
  paintStale();
  // Picked on the Band Plan, perhaps from another screen: follow it.
  if (ckClock.reach_band && ckClock.reach_band !== ckReachBand) {
    ckReachBand = ckClock.reach_band;
    loadReach();
  } else if (ckReach && ckReachAnt && ckReachAsk() !== ckReachAnt) {
    loadReach();                                   // the antenna was changed elsewhere
  }
  if (ckOutlook) paintBands(ckOutlook);
  paintWhere(ckClock); paintSky(ckClock.sky); paintEme(ckClock); paintSun(ckClock); paintSpots(ckClock.spots);
  layout();
}

async function loadBands() {
  try {
    const r = await fetch('/api/propagation/outlook');
    ckOutlook = await r.json();
  } catch (e) {
    console.warn('station clock: the outlook did not answer: ' + e);
    return;
  }
  paintBands(ckOutlook);
  fit();
}

fetch('/static/maps/coast.json').then(r => r.json()).then(c => { ckCoast = c; drawScreen(); }).catch(() => {});
fetch('/static/maps/land.json').then(r => r.json()).then(l => { ckLand = l; if (!ckRelief) drawScreen(); }).catch(() => {});
{
  const img = new Image();
  img.onload = () => { ckRelief = img; drawScreen(); };
  img.src = '/static/maps/relief.jpg';
}

tick();
ckShift(); ckNight();
setInterval(tick, 1000);
setInterval(turnScreens, 1000);
setInterval(ckMoveStep, 100);
setInterval(() => { ckShift(); ckNight(); }, 1000);
loadClock();
loadBands();
loadDrap();
setInterval(loadDrap, 10 * 60 * 1000);
loadReach();
setInterval(loadReach, 10 * 60 * 1000);
loadRadar();
setInterval(loadRadar, 10 * 60 * 1000);
loadWarnings();
setInterval(loadWarnings, 2 * 60 * 1000);
loadLightning();
setInterval(loadLightning, 5 * 60 * 1000);
loadQuakes();
setInterval(loadQuakes, 2 * 60 * 1000);
loadVolcanoes();
setInterval(loadVolcanoes, 5 * 60 * 1000);
loadAlerts();
setInterval(loadAlerts, 2 * 60 * 1000);
loadAurora();
setInterval(loadAurora, 30 * 60 * 1000);
loadClouds();
setInterval(loadClouds, 20 * 60 * 1000);
setInterval(loadClock, 60 * 1000);
setInterval(loadBands, 15 * 60 * 1000);
window.addEventListener('resize', layout);

/* Back to where the operator was. Laid over a page (elmer.js, StationClock),
   that is the page underneath, untouched, and a touch, a key or a click
   anywhere does it: a screen saver. Opened by the Station clock button, as a
   page of its own, it is the page before it, and only Return or Escape does
   it: a touch there is for the clock. */
function leave() {
  if (OVER) window.parent.postMessage({elmer: 'clock-leave'}, location.origin);
  else if (history.length > 1) history.back();
  else location.href = '/';
}
ckDragWire();
if (!BY_BUTTON) {
  // Over a page, a press goes back to it - but a band tapped is its reach,
  // and the map dragged by the right button or two fingers is turned
  // (Scott, 2026-12-06). One finger on the map waits a moment for a second.
  let touchAt = 0, waiting = null;
  const unless = () => {
    clearTimeout(waiting); waiting = null;
    if (!ckDrag && ckDragEnded < touchAt) leave();
  };
  document.addEventListener('pointerdown', e => {
    if (e.target.closest && e.target.closest('.ck-band[data-band]')) return;
    if (e.target.id === 'ck-canvas' && ckWorldScreen(ckScreen)) {
      if (e.pointerType === 'mouse' && e.button === 2) return;
      if (e.pointerType === 'touch') {
        if (!waiting) { touchAt = Date.now(); waiting = setTimeout(unless, 300); }
        return;
      }
    }
    leave();
  });
  document.addEventListener('pointerup', e => { if (waiting && e.pointerType === 'touch' && !ckDrag) unless(); });
  document.addEventListener('click', e => {
    const row = e.target.closest && e.target.closest('.ck-band[data-band]');
    if (row) ckPickBand(row.dataset.band);
  });
  document.addEventListener('keydown', leave);
  setTimeout(() => { document.getElementById('ck-hint').hidden = true; }, 15000);
} else {
  document.getElementById('ck-hint').hidden = true;
  ckBarWire();
}
