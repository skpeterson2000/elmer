/* A day out: the parks and summits being driven to, in order, and what to
   know at each - the leg, the light, the bands from there at that hour, the
   weather once packed, and the UTC day's end where a stop runs past it.

   Times are typed in the operator's own clock, because that is the clock
   the day is planned in, and stored in UTC, because that is the clock the
   programs count in. The page converts; the server only ever sees UTC. */

let otState = null;
let otPoll = null;
const OT_UNITS = (window.UNITS || {short: 'km', per_km: 1});

function otLocalInput(stamp) {
  /* A UTC stamp as the value a datetime-local box wants, in this browser's clock. */
  const d = new Date(stamp);
  const pad = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':' +
    pad(d.getMinutes());
}

function otClock(stamp) {
  const d = new Date(stamp);
  return isNaN(d) ? '' : d.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
}

function otDay(stamp) {
  const d = new Date(stamp);
  return isNaN(d) ? '' : d.toLocaleDateString([], {weekday: 'short', month: 'short', day: 'numeric'});
}

function otMinutes(n) {
  const h = Math.floor(n / 60), m = n % 60;
  return (h ? h + ' h ' : '') + (m || !h ? m + ' min' : '');
}

function otWeather(w) {
  if (!w) return '';
  const metric = (otState && otState.units) === 'metric';
  const temp = w.temperature_f == null ? '' : metric ? Math.round((w.temperature_f - 32) * 5 / 9) + '°C' : w.temperature_f + '°F';
  const wind = metric ? Math.round((w.wind_mph || 0) * 1.609344) + ' km/h' : Math.round(w.wind_mph || 0) + ' mph';
  return [w.sky_text, temp, 'wind ' + (w.wind_from || '') + ' ' + wind,
          'rain ' + Math.round(100 * (w.rain_chance || 0)) + '%'].filter(Boolean).join(' · ');
}

async function otLoad() {
  try { otState = await api('/api/outing'); } catch (e) { return; }
  otRender();
}

async function otSave(stops) {
  try {
    otState = await api('/api/outing', {method: 'POST', body: JSON.stringify({stops: stops})});
  } catch (e) { otLoad(); return; }
  otRender();
}

function otStops() {
  return (otState ? otState.stops : []).map(s => ({ref: s.ref, at: s.at, hours: s.hours}));
}

/* Where a new stop goes in time: an hour's drive after the last one ends,
   or tomorrow at nine for the first. Either is a guess, and the box is
   right there to change it. */
function otNextTime() {
  const stops = otStops();
  if (stops.length) {
    const last = stops[stops.length - 1];
    return new Date(new Date(last.at).getTime() + (last.hours + 1) * 3600e3).toISOString();
  }
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(9, 0, 0, 0);
  return d.toISOString();
}

async function otAdd(ref) {
  ref = (ref || '').trim().toUpperCase();
  if (!ref) return;
  const stops = otStops();
  if (stops.some(s => s.ref === ref)) { toast('Already in the day', ref + ' is one of the stops'); return; }
  stops.push({ref: ref, at: otNextTime(), hours: 1.5});
  await otSave(stops);
  const box = document.getElementById('ot');
  if (box) box.scrollIntoView({block: 'start', behavior: 'smooth'});
}

function otBands(bands) {
  if (!bands) return '<span class="muted">no space weather in hand to forecast from</span>';
  const good = bands.filter(b => b.usable).slice(0, 4);
  if (!good.length) return 'the forecast likes no HF band much from there at that hour';
  return good.map(b => '<span class="pill ' + (b.word === 'Good' ? 'good' : 'info') + '">' + escapeHTML(b.band) +
    ' ' + escapeHTML(b.word.toLowerCase()) + '</span>').join(' ');
}

function otRender() {
  const box = document.getElementById('ot-stops');
  if (!box || !otState) return;
  const stops = otState.stops || [];
  const when = document.getElementById('ot-when');
  if (when) {
    when.textContent = otState.packed ? 'packed ' + otDay(otState.packed) + ' ' + otClock(otState.packed)
      : stops.length ? 'not packed yet' : '';
  }
  if (!stops.length) {
    box.innerHTML = '<p class="small muted" style="margin:.2rem 0">No stops yet. Add a park or a summit by its ' +
      'reference or its name, or with <b>Add to the day out</b> on one looked up below.</p>';
  } else {
    box.innerHTML = stops.map((s, i) => {
      const summit = s.kind === 'summit';
      const lines = [];
      if (s.unknown) {
        lines.push('<span style="color:var(--amber)">Not in the held lists, so there is nothing to say about where ' +
          'it is. Fetch what is near, from a position near it.</span>');
      } else {
        if (s.leg) {
          lines.push(Math.round(s.leg.km * OT_UNITS.per_km) + ' ' + OT_UNITS.short + ' at ' + s.leg.bearing +
            '° from ' + escapeHTML(s.leg.from || 'the start') + ', in a straight line');
        }
        const sun = s.sun || {};
        if (sun.up && sun.sets) {
          lines.push('sunset ' + otClock(sun.sets) + ', ' + otMinutes(sun.light_minutes) + ' after you arrive' +
            (sun.dark_before_end ? ' <span style="color:var(--amber)">- dark before you leave</span>' : ''));
        } else if (!sun.up) {
          lines.push('<span style="color:var(--amber)">you arrive after dark</span>');
        }
        lines.push(otBands(s.bands));
        if (s.weather) lines.push(escapeHTML(otWeather(s.weather)));
        if (s.record && s.record.sentence) lines.push('<span class="muted">' + escapeHTML(s.record.sentence) + '</span>');
      }
      const warn = s.utc_day ? '<p class="small" style="margin:.3rem 0 0;color:var(--amber)">Runs past 0000 UTC, at ' +
        otClock(s.utc_day.at) + ' your time: contacts after that count toward the next UTC day, and POTA counts ' +
        'each day on its own.</p>' : '';
      return '<div class="ot-stop" style="border-top:1px solid var(--line);padding:.7rem 0">' +
        '<div class="spread" style="align-items:center"><div><span class="mono muted">' + (i + 1) + '.</span> ' +
        '<span class="mono" style="color:var(' + (summit ? '--blue' : '--green') + ')">' + escapeHTML(s.ref) + '</span> ' +
        escapeHTML(s.name || '') + (s.past ? ' <span class="tiny muted">past</span>' : '') + '</div>' +
        '<div class="row" style="gap:.3rem">' +
        '<input class="btn sm" type="datetime-local" data-at="' + i + '" value="' + otLocalInput(s.at) + '">' +
        '<input class="btn sm num" type="number" min="0.25" max="12" step="0.25" data-hours="' + i + '" value="' + s.hours +
        '" title="hours on the air there"><span class="tiny muted">h</span>' +
        (i ? '<button class="btn sm ghost" data-up="' + i + '" title="earlier in the day">&uarr;</button>' : '') +
        '<button class="btn sm ghost" data-drop="' + i + '" title="take it out of the day">&times;</button></div></div>' +
        '<div class="small" style="margin-top:.35rem;line-height:1.7">' + lines.join('<br>') + '</div>' + warn +
        '<div class="row" style="margin-top:.4rem;gap:.4rem">' +
        '<a class="btn sm" href="/logbook?start=' + encodeURIComponent(s.ref) + '">Start the activation here</a>' +
        (s.lat != null ? '<a class="btn sm ghost" href="/bandplan#' + otBestBand(s) + ',spots,at=' +
          encodeURIComponent(s.ref) + ',when=' + encodeURIComponent(s.at) + '">Reach map from there</a>' : '') + '</div></div>';
    }).join('');
    const sky = otState.sky;
    if (sky && sky.sfi != null) {
      box.innerHTML += '<p class="tiny muted" style="margin:.4rem 0 0">Times are in your own clock. The bands are the forecast from each stop at ' +
        'its hour, from the flux (' + Math.round(sky.sfi) + ') and K index (' + Number(sky.k || 0).toFixed(1) + ') as they are now' +
        (otState.same_sky ? '.' : ': the sun is exactly known that far ahead, the flux and the field are not.') + '</p>';
    }
  }
  box.querySelectorAll('[data-at]').forEach(el => el.onchange = () => {
    const stops = otStops();
    const d = new Date(el.value);
    if (isNaN(d)) return;
    stops[+el.dataset.at].at = d.toISOString();
    otSave(stops);
  });
  box.querySelectorAll('[data-hours]').forEach(el => el.onchange = () => {
    const stops = otStops();
    stops[+el.dataset.hours].hours = parseFloat(el.value) || 1.5;
    otSave(stops);
  });
  box.querySelectorAll('[data-up]').forEach(el => el.onclick = () => {
    const stops = otStops(), i = +el.dataset.up;
    [stops[i - 1], stops[i]] = [stops[i], stops[i - 1]];
    otSave(stops);
  });
  box.querySelectorAll('[data-drop]').forEach(el => el.onclick = () => {
    const stops = otStops();
    stops.splice(+el.dataset.drop, 1);
    otSave(stops);
  });
  otRenderPacking();
  const pack = document.getElementById('ot-pack');
  if (pack) {
    pack.disabled = !stops.length || !otState.local || !!(otState.packing && otState.packing.running);
    pack.title = otState.local ? 'fetch each stop\'s record, its weather, and the area around the first stop'
      : 'from the unit\'s own screen: it spends somebody else\'s bandwidth, and that is decided there';
  }
  const print = document.getElementById('ot-print');
  if (print) print.disabled = !stops.length;
}

function otBestBand(s) {
  const b = (s.bands || []).find(x => x.usable) || (s.bands || [])[0];
  return b ? b.band : '20m';
}

function otRenderPacking() {
  const box = document.getElementById('ot-pack-lines');
  if (!box) return;
  const p = otState.packing;
  if (!p) { box.innerHTML = ''; return; }
  box.innerHTML = (p.running ? '<b>Packing&hellip;</b><br>' : '') +
    (p.lines || []).slice(-14).map(l => escapeHTML(l)).join('<br>');
  clearTimeout(otPoll);
  if (p.running) otPoll = setTimeout(otLoad, 1500);
}

document.addEventListener('DOMContentLoaded', () => {
  if (!document.getElementById('ot')) return;
  otLoad();
  const add = document.getElementById('ot-add');
  const matches = document.getElementById('ot-matches');
  let t = null;
  const look = async () => {
    const text = add.value.trim();
    if (/^[A-Z0-9]{1,4}-\d{4,5}$/i.test(text) || /^[A-Z0-9]{1,4}\/[A-Z]{2}-\d{3}$/i.test(text)) {
      matches.innerHTML = '';
      return;
    }
    if (text.length < 3) { matches.innerHTML = ''; return; }
    let d;
    try { d = await api('/api/reference?q=' + encodeURIComponent(text)); } catch (e) { return; }
    matches.innerHTML = (d.matches || []).slice(0, 8).map(m => '<button class="btn sm ghost" data-ref="' +
      escapeHTML(m.ref) + '"><span class="mono">' + escapeHTML(m.ref) + '</span> ' + escapeHTML(m.name || '') +
      '</button>').join(' ');
    matches.querySelectorAll('button').forEach(b => b.onclick = () => {
      otAdd(b.dataset.ref); add.value = ''; matches.innerHTML = '';
    });
  };
  add.addEventListener('input', () => { clearTimeout(t); t = setTimeout(look, 300); });
  add.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    e.preventDefault();
    const text = add.value.trim();
    if (/^[A-Z0-9]{1,4}-\d{4,5}$/i.test(text) || /^[A-Z0-9]{1,4}\/[A-Z]{2}-\d{3}$/i.test(text)) {
      otAdd(text); add.value = ''; matches.innerHTML = '';
    } else {
      look();
    }
  });
  document.getElementById('ot-add-go').onclick = () => {
    const text = add.value.trim();
    if (/^[A-Z0-9]{1,4}-\d{4,5}$/i.test(text) || /^[A-Z0-9]{1,4}\/[A-Z]{2}-\d{3}$/i.test(text)) {
      otAdd(text); add.value = '';
    } else {
      look();
    }
  };
  document.getElementById('ot-pack').onclick = async () => {
    try { otState = await api('/api/outing/pack', {method: 'POST', body: '{}'}); } catch (e) { return; }
    otRender();
  };
  document.getElementById('ot-print').onclick = async () => {
    let made;
    try { made = await api('/api/outing/print', {method: 'POST', body: '{}'}); } catch (e) { return; }
    if (made && made.view) window.location = made.view;
  };
  document.getElementById('ot-clear').onclick = async () => {
    if (!otState.stops.length || !confirm('Clear the day out?')) return;
    otState = await api('/api/outing/clear', {method: 'POST', body: '{}'});
    otRender();
  };
});
