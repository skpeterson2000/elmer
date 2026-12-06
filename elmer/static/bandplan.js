/* Band plan: color by activity, shade what your license class may not use. */

/* The activity colors are palette.py's, handed over with the page, so the
   screen and the printed chart read one copy. The same color for a kind on
   every band; the band's own color is the other family, on the buttons,
   the headings and the reach map. */
const KIND_COLOR = window.KIND_COLOR || {};

let bpData = null, bpRegional = null, bpBand = null, bpChannels = [];

function bpClass() { return document.getElementById('bp-class').value; }

/* The owl, where it is earned.
 *
 * Reading another class's privileges is a good and ordinary thing to do - it
 * is how somebody decides whether the upgrade is worth sitting for. Printing
 * one with a callsign on it is not the same act, and the two must never
 * produce the same document. The sheet already stamps itself when the class
 * is not held; this says so before the press rather than after it. */
function bpNotYours(d) {
  const box = document.getElementById('bp-notyours');
  if (!box) return;
  /* No license is not a lapse and gets no owl: it is where everybody
     starts, and the honest sheet for it is the one further down the page -
     FRS, MURS and CB now, GMRS for a fee and no exam, and the amateur bands
     above shown for what they are, the reason to sit the Technician. */
  if (d && d.class === 'none') {
    box.hidden = false;
    box.className = 'notice';
    box.innerHTML =
      '<div><b>No license yet.</b> Every amateur band above reads <i>no</i> ' +
      'for you, and that is the truth of it - but it is not the whole list. ' +
      '<a href="#personal">FRS, MURS and CB</a> are yours today with a radio ' +
      'certified for them, GMRS is a fee and a form with no exam, and CB has ' +
      'its own skip forecast down there, worked from the same sky as 10 m. ' +
      'The Technician exam is thirty-five questions and the pool is in this ' +
      'program.</div>';
    return;
  }
  /* A license from somewhere else, being used here. 47 CFR 97.107 lets a
     visitor holding their own government's amateur authorisation be the
     control operator of a station in the US where there is a reciprocal
     arrangement, and caps what they may do at what an Amateur Extra may do.
     That cap is what the chart above draws, and it is only half the answer:
     the other half is their own license, which this program has never seen.
     Saying the first half without the second would be the dangerous half. */
  /* The charts print a class, and "visiting" is not one. A sheet headed
     that way, with a callsign on it, would read as a claim about an
     operator's authority in a country whose license they do not hold -
     and the chart they actually want exists already, because the ceiling
     they are drawn at is the Amateur Extra one. So the buttons say that
     rather than failing at the server. */
  ['bp-card', 'bp-pdf'].forEach(id => {
    const b = document.getElementById(id);
    if (!b) return;
    const off = !!(d && d.reciprocal);
    b.disabled = off;
    b.title = off ? 'Print the Amateur Extra chart instead - it is the same ceiling. '
                  + 'A sheet headed "visiting" with a callsign on it would read as a claim.' : '';
  });
  if (d && d.reciprocal) {
    box.hidden = false;
    box.className = 'notice';
    box.innerHTML =
      '<div><b>Visiting, on your own license.</b> Under ' +
      '<a href="https://www.ecfr.gov/current/title-47/section-97.107" target="_blank" rel="noopener">47 CFR 97.107</a> ' +
      'an operator holding an amateur authorisation from their own government may be ' +
      'the control operator of a station here, wherever a reciprocal arrangement ' +
      'reaches - CEPT, the IARP, or a bilateral one, and Canada&rsquo;s is written into ' +
      'the rule itself. <b>The chart above is the ceiling, not your privileges.</b> ' +
      'What you may do here is the terms of your own license and the FCC&rsquo;s rules ' +
      'together, and in no case more than an Amateur Extra may do - so read this ' +
      'against your own license and take whichever is the narrower of the two. ' +
      'ELMER has never seen your license and is not guessing at it.' +
      '<br><br>Identify under ' +
      '<a href="https://www.ecfr.gov/current/title-47/section-97.119" target="_blank" rel="noopener">97.119(g)</a>: ' +
      'a Canadian licensee puts the indicator for the US call sign area after their ' +
      'own call, and everybody else puts it before, separated by a slant. ' +
      'None of this is for a US citizen or for anybody already holding an FCC ' +
      'license - that is their FCC license, and it is the class above.</div>';
    return;
  }
  box.className = 'lapse';
  if (!d || !d.above_yours) { box.hidden = true; return; }
  box.hidden = false;
  box.innerHTML =
    '<img src="/static/owl-mind.png" alt="" class="lapse-owl">' +
    '<div>You are reading <b>' + escapeHTML(d.class) + '</b> privileges and ' +
    'you hold <b>' + escapeHTML(d.own_class) + '</b>. Worth reading &mdash; ' +
    'it is how you decide whether the upgrade is worth sitting for. Anything ' +
    'printed from here says on its face that it is a study sheet and not a ' +
    'license, because a chart with a callsign on it gets read as a claim ' +
    'about that station.</div>';
}

/* Bands in the order somebody would actually reach for them, rather than in
   frequency order. The first one this license can hold a conversation on is
   the one to open. */
const BP_PREFERRED = ['20 m', '40 m', '2 m', '10 m', '70 cm', '17 m', '15 m',
                      '80 m', '6 m', '12 m', '30 m', '1.25 m', '160 m'];

function bpHasPhone(band) {
  return (band.privileges || []).some(p => !/CW only|data only|RTTY only/i.test(p[2] || ''));
}

function bpDefaultBand() {
  for (const name of BP_PREFERRED) {
    const band = bpData.bands.find(b => b.name === name && bpHasPhone(b));
    if (band) return band.name;
  }
  const usable = bpData.bands.find(b => b.privileges.length);
  return (usable || bpData.bands[0]).name;
}
function bpState() { return document.getElementById('bp-state').value; }

async function bpLoad() {
  bpData = await api('/api/bandplan?class=' + encodeURIComponent(bpClass()));
  bpNotYours(bpData);
  bpChannels = bpData.channels_60m || [];

  /* One button a band, outlined in the band's own color and filled with it
     when it is the one open: the row is the palette, learned by using it. */
  document.getElementById('bp-bands').innerHTML = bpData.bands.map(b =>
    '<button class="btn sm band-btn' + (b.name === bpBand ? ' on' : '') +
    '" style="' + bandStyle(b.name) + '" data-band="' + escapeHTML(b.name) + '">' + escapeHTML(b.name) + '</button>').join('');
  document.querySelectorAll('#bp-bands [data-band]').forEach(btn =>
    btn.addEventListener('click', () => {
      bpBand = btn.dataset.band;
      remember('bandplan.band', bpBand);
      /* A band pressed is the account's focal band: the station clock's
         reach map follows it, and a band tapped there comes back here.
         A link to a band (below) is a visit, and changes nothing. */
      window.BP_FOCUS = bpBand;
      postJSON('/api/settings', {focus_band: bpBand}).catch(() => {});
      /* In the address, so a band can be linked to and comes back on reload. */
      history.replaceState(null, '', '#' + bpBand.replace(/\s+/g, ''));
      bpRender();
    }));
  /* Which band to open on. A link asking for one wins; then the one you were
     last looking at, because leaving for the Lab and coming back should not
     cost you your place; and only then a default.

     The old default was the first band this class may legally touch, which is
     the lowest one - 160 m for a General, and for a Technician 80 m, where
     they may send CW and nothing else. Both are legal and neither is where
     anybody operates. A Technician who opens the band plan and is shown a
     band they can only key CW on has been told, accurately and unhelpfully,
     that this hobby is not for them yet. So the default is the first band on
     this list they have *phone* privileges on: 20 m for a General, 2 m for a
     Technician, which is where each of them actually is. */
  /* "#20m" opens 20 m; "#20m,spots" opens it at the reach map with the
     parks shown - the POTA page's way in to who is on the air. */
  const hashParts = decodeURIComponent(location.hash.slice(1)).toLowerCase().split(',');
  const asked = hashParts[0];
  bpWantSpots = hashParts.includes('spots');
  const atPart = hashParts.find(p => p.startsWith('at='));
  const whenPart = hashParts.find(p => p.startsWith('when='));
  bpAt = atPart ? atPart.slice(3).toUpperCase() : '';
  bpWhen = whenPart ? whenPart.slice(5).toUpperCase() : '';
  const linked = asked && bpData.bands.find(
    b => b.name.replace(/\s+/g, '').toLowerCase() === asked.replace(/\s+/g, ''));
  const known = name => name && bpData.bands.some(b => b.name === name);

  if (linked) {
    bpBand = linked.name;
  } else if (!known(bpBand)) {
    /* The account's focal band, pressed here or tapped on the station
       clock, kept on the unit; then this browser's own last look. */
    const last = recall('bandplan.band');
    bpBand = known(window.BP_FOCUS) ? window.BP_FOCUS : known(last) ? last : bpDefaultBand();
  }
  remember('bandplan.band', bpBand);
  await bpLoadRegional();
  bpRender();
}

async function bpLoadRegional() {
  const st = bpState();
  if (!st) { bpRegional = null; return; }
  try {
    const r = await api('/api/bandplan/regional/' + encodeURIComponent(st));
    /* A state with no readable plan is not a failure - most coordinators do
       not publish one this can parse. Keep the answer so the page can name
       who covers them instead of showing nothing. */
    bpRegional = r.ok ? r : (r.coordinators ? r : null);
  } catch (e) { bpRegional = null; }
}

/* 60 m is five 2.8 kHz channels and nothing in between, which on a bar 77 kHz
   wide is five slivers a reader could easily take for rounding. So they are
   named under the bar, at the frequency an operator actually dials - the
   suppressed carrier, 1.5 kHz below the channel center the rules name. */
function channelTicks(band) {
  if (!band.channelised || !bpChannels.length) return '';
  const span = band.high - band.low;
  const at = f => ((f - band.low) / span) * 100;
  return '<div class="chanticks">' + bpChannels.map(c =>
    '<i style="left:' + at(c.center).toFixed(3) + '%" title="' + c.name +
      ' — channel center ' + c.center.toFixed(4) + ' MHz, 2.8 kHz wide">' +
      '<b>' + c.n + '</b><span>' + c.dial.toFixed(4) + '</span></i>').join('') +
    '</div>';
}

function bpRender() {
  bpSheetLabel();
  document.querySelectorAll('#bp-bands [data-band]').forEach(b => {
    b.classList.toggle('on', b.dataset.band === bpBand);
  });
  const band = bpData.bands.find(b => b.name === bpBand);
  if (!band) return;
  const span = band.high - band.low;
  const pct = f => ((f - band.low) / span) * 100;

  /* The bar: activity in color, privilege gaps hatched over the top. Each
     segment carries what it needs for the hover card and the click, so the
     bar becomes a way in rather than only a picture. */
  const bars = band.activity.map((a, i) => {
    const w = Math.max(0.35, pct(a.high) - pct(a.low));
    return '<i class="seg" data-seg="' + i + '" style="left:' +
      pct(a.low).toFixed(3) + '%;width:' + w.toFixed(3) + '%;background:' +
      KIND_COLOR[a.kind] + '"></i>';
  }).join('');
  const gaps = band.gaps.map(([lo, hi]) =>
    '<i class="seg gap" style="left:' + pct(lo).toFixed(3) + '%;width:' +
    Math.max(0.3, pct(hi) - pct(lo)).toFixed(3) + '%" title="outside ' +
    escapeHTML(bpClass()) + ' privileges"></i>').join('');

  /* The key: only the kinds this band's bar has, in the usual order, and
     the hatching only where there is some. A key listing what is not on
     the bar sends the eye looking for it. The hatching names the class
     being read, which is not always the one held. */
  const here = new Set(band.activity.map(a => a.kind));
  const classSel = document.getElementById('bp-class');
  const gapWord = bpData.class === 'none' ? 'needs a license'
    : bpData.reciprocal ? 'outside the Amateur Extra ceiling'
    : bpData.class === bpData.own_class || !classSel ? 'outside your privileges'
    : 'outside ' + ((classSel.selectedOptions[0] || {}).text || bpClass()) + ' privileges';
  const legend = '<div class="row bp-legend">' +
    bpData.kinds.filter(([k]) => here.has(k)).map(([k, label]) =>
      '<span class="legend"><i style="background:' + KIND_COLOR[k] + '"></i>' +
      escapeHTML(label) + '</span>').join('') +
    (band.gaps.length
      ? '<span class="legend"><i class="legend-gap"></i>' + escapeHTML(gapWord) + '</span>'
      : '') +
    '</div>';

  const priv = band.privileges.length
    ? band.privileges.map(([lo, hi, modes]) =>
        '<li><span class="mono">' + lo + ' – ' + hi + ' MHz</span> — ' +
        escapeHTML(modes) + '</li>').join('')
    : '<li class="muted">No privileges on this band for ' + escapeHTML(bpClass()) + '.</li>';

  /* Three answers, not two: convention and law do not share their edges, so a
     segment can be partly yours. A bare range in that column is a puzzle - the
     reader sees that something is different without being told what - so the
     reason travels with it, in words, next to the thing it is about. */
  const rows = band.activity.map(a => {
    const you = a.you || {state: 'no'};
    const mark = you.state === 'yes'
      ? '<span class="pill good">yes</span>'
      : you.state === 'part'
        ? '<span class="pill warn">' + you.low + '&ndash;' + you.high + '</span>'
        : '<span class="pill bad">no</span>';
    const why = you.note && you.state !== 'yes'
      ? '<div class="why ' + you.state + '">' + escapeHTML(you.note) + '</div>' : '';
    return '<tr class="' + (you.state === 'no' ? 'denied' : '') + '">' +
      '<td class="mono tiny">' + a.low + (a.high !== a.low ? '<br>' + a.high : '') + '</td>' +
      '<td><span class="dot" style="background:' + KIND_COLOR[a.kind] + '"></span>' +
        escapeHTML((bpData.kinds.find(k => k[0] === a.kind) || [])[1] || a.kind) + '</td>' +
      '<td class="small">' + escapeHTML(a.label) + why + '</td>' +
      '<td>' + mark + '</td></tr>';
  }).join('');

  /* A key: three states in an unlabelled column are not self explanatory
     however carefully the middle one is worded. */
  const key =
    '<div class="tiny muted bp-key">' +
      'Can you use it, in that mode? &nbsp;' +
      '<span class="pill good">yes</span> all of it &nbsp;&middot;&nbsp; ' +
      '<span class="pill warn">range</span> only that part, and the row says why ' +
      '&nbsp;&middot;&nbsp; <span class="pill bad">no</span> none of it' +
    '</div>';

  /* How the band is doing comes first, in a panel of its own, and what is
     where on it second. */
  document.getElementById('bp-cond').innerHTML =
    band.personal === 'CB' ? cbConditions() : conditionBar(band);

  document.getElementById('bp-out').innerHTML =
    '<div class="panel">' +
      '<div class="spread"><h2 class="band-tag" style="margin:0;' + bandStyle(band.name) + '">' + bandSwatch(band.name) + escapeHTML(band.name) + '</h2>' +
      '<span class="mono tiny muted">' + band.low + ' – ' + band.high + ' MHz · ' +
        escapeHTML(band.group) + (band.personal ? ' · ' + escapeHTML(band.personal) + ', no license' : '') + '</span></div>' +
      legend +
      '<div class="bandbar">' + bars + gaps + '</div>' +
      channelTicks(band) +
      '<div class="bandscale"><span>' + band.low + '</span><span>' + band.high + '</span></div>' +
      '<div class="grid cols-2 mt">' +
        '<div><div class="panel-title">Your privileges — ' + escapeHTML(band.rule || '47 CFR 97.301') + '</div>' +
          '<ul class="privlist">' + priv + '</ul></div>' +
        '<div><div class="panel-title">Where the activity is</div>' + key +
          '<table class="data"><tbody>' + rows + '</tbody></table></div>' +
      '</div>' +
    '</div>';

  bindSegments(band);
  bpReach(band);

  const rbox = document.getElementById('bp-regional');
  if (bpRegional && !bpRegional.ok && bpRegional.coordinators) {
    const who = bpRegional.coordinators;
    rbox.innerHTML = '<div class="tiny muted"><b>' +
      escapeHTML(bpRegional.state) + ' is coordinated by ' +
      who.map(c => '<a href="' + escapeHTML(c.url) + '" target="_blank" ' +
        'rel="noopener">' + escapeHTML(c.name) + '</a>').join(' and ') +
      '.</b> ELMER cannot read their plan yet &mdash; there is no common ' +
      'format between coordinators and most publish PDFs or a query form, so ' +
      'the ones it parses are added a site at a time. The national band plan ' +
      'above still applies; the local plan narrows it.' +
      (who.some(c => c.note)
        ? ' ' + who.filter(c => c.note).map(c => escapeHTML(c.note)).join(' ')
        : '') + '</div>';
    return;
  }
  const segs = bpRegional && (bpRegional.bands || {})[band.name];
  if (!segs) {
    rbox.innerHTML = bpState() && bpRegional
      ? '<div class="panel tight mt"><span class="muted small">' +
        escapeHTML(bpRegional.short) + ' publishes no plan for ' + escapeHTML(band.name) +
        '.</span></div>'
      : (bpState() ? '<div class="panel tight mt"><span class="muted small">' +
         'Could not reach the coordinator — showing national conventions only.</span></div>' : '');
    return;
  }
  rbox.innerHTML =
    '<div class="panel mt">' +
      '<div class="spread"><div class="panel-title" style="margin:0">' +
        escapeHTML(bpRegional.name) + ' — coordinated segments for ' + escapeHTML(band.name) +
      '</div><a class="tiny" href="' + bpRegional.plans_url + '" target="_blank" rel="noopener">' +
        'their published plan &rarr;</a></div>' +
      '<table class="data mt"><tbody>' + segs.map(sg =>
        '<tr><td class="mono tiny">' + sg.low + (sg.high !== sg.low ? '<br>' + sg.high : '') + '</td>' +
        '<td><span class="dot" style="background:' + (KIND_COLOR[sg.kind] || '#8b98a5') + '"></span>' +
          escapeHTML(sg.kind) + '</td>' +
        '<td class="small">' + escapeHTML(sg.label) + '</td></tr>').join('') +
      '</tbody></table>' +
      '<div class="tiny muted" style="margin-top:.5rem">Fetched ' +
        escapeHTML(bpRegional.fetched || '') +
        (bpRegional.cached ? ' (cached)' : '') + '. ' + escapeHTML(bpRegional.note || '') + '</div>' +
    '</div>';
}

/* The picker is a view, not a claim.
 *
 * Reading another class's privileges is the point of this page - it is how
 * somebody decides whether the upgrade is worth sitting for - so the list
 * offers every class to everybody. What it must not do is tell the rest of
 * the program that this station holds the class being read. It used to save
 * the choice to the profile on every change, and that one line had two
 * quiet consequences: the study pools are gated on the license, so looking
 * at Extra here opened every pool on the dashboard and at the table; and
 * the owl above compares the class being read with the class held, so with
 * the setting chasing the dropdown the two were never different and the
 * owl could not appear. A license is set where a license is set - the setup
 * page, or the FCC record behind a callsign - and this page opens on it
 * every time, whatever was looked at last. */
document.getElementById('bp-class').addEventListener('change', () => { bpLoad(); });
document.getElementById('bp-state').addEventListener('change', async () => {
  await postJSON('/api/settings', {state: bpState()}).catch(() => {});
  await bpLoadRegional(); bpRender();
});
/* The one-page picture: the bands drawn to scale, for pinning up. The full
   chart is the reference; this is the thing you actually look at. */
document.getElementById('bp-card').addEventListener('click', async () => {
  const btn = document.getElementById('bp-card');
  btn.disabled = true; btn.textContent = 'Building…';
  try {
    const res = await fetch('/api/bandplan/pdf', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({class: bpClass(), layout: 'card'})});
    if (!res.ok) throw new Error(res.status);
    /* Straight to it. A chart that lands in a downloads folder is behind the
       application on a machine with no way out of it and no way back. */
    location.href = (await res.json()).view;
  } catch (e) { toast('Could not build it', 'See data/elmer.log'); }
  btn.disabled = false; btn.textContent = 'One page (PDF)';
});

document.getElementById('bp-pdf').addEventListener('click', async () => {
  const btn = document.getElementById('bp-pdf');
  btn.disabled = true; btn.textContent = 'Building…';
  try {
    const res = await fetch('/api/bandplan/pdf', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({class: bpClass(), state: bpState(),
                            bands: bpData.bands.map(b => b.name),
                            interop: !!(document.getElementById('bp-interop') || {}).checked})});
    if (!res.ok) throw new Error(res.status);
    location.href = (await res.json()).view;
  } catch (e) { toast('Could not build the chart', 'See data/elmer.log'); }
  btn.disabled = false; btn.textContent = 'Full chart (PDF)';
});

/* One band, in one place: the plan, simplex and the repeaters near the QTH -
   or near where the operator is going, typed in the box. The button names the
   band so it is plain which one is coming. See elmer/bandsheet.py. */
function bpSheetLabel() {
  const btn = document.getElementById('bp-sheet');
  if (btn && !btn.disabled) btn.textContent = (bpBand || 'This band') + ' (PDF)';
}
document.getElementById('bp-sheet').addEventListener('click', async () => {
  const btn = document.getElementById('bp-sheet');
  const say = document.getElementById('bp-sheet-say');
  btn.disabled = true; btn.textContent = 'Building…'; say.textContent = '';
  try {
    const res = await fetch('/api/bandplan/band-pdf', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({band: bpBand, class: bpClass(),
                            from: document.getElementById('bp-sheet-from').value.trim(),
                            radius: document.getElementById('bp-sheet-r').value})});
    const d = await res.json().catch(() => ({}));
    if (!res.ok) {
      /* Said where it was asked: a town that could not be found is the
         operator's to fix, and a toast would be gone before it was read. */
      say.innerHTML = '<span class="warntext">' + escapeHTML(d.error || d.description || 'could not build the sheet - see data/elmer.log') + '</span>';
    } else {
      location.href = d.view;
      return;
    }
  } catch (e) { toast('Could not build the sheet', 'See data/elmer.log'); }
  btn.disabled = false; bpSheetLabel();
});

bpLoad();

/* Callsign lookup: the license knows the class, so the operator need not. */
const bpLookupBtn = document.getElementById('bp-lookup');
if (bpLookupBtn) {
  const field = document.getElementById('bp-call');
  const hint = document.getElementById('bp-call-hint');
  const run = async () => {
    const call = (field.value || '').trim().toUpperCase();
    if (!call) return;
    bpLookupBtn.disabled = true;
    hint.textContent = 'checking the FCC record…';
    try {
      const found = await api('/api/callsign/' + encodeURIComponent(call));
      if (!found.found) {
        hint.innerHTML = '<span style="color:var(--red)">' +
          escapeHTML(found.reason || 'no FCC record found') + '</span>';
      } else {
        await postJSON('/api/settings', {callsign: call});
        hint.textContent = 'found — reloading';
        location.reload();
      }
    } catch (e) {
      hint.innerHTML = '<span style="color:var(--red)">lookup unavailable ' +
        '&mdash; pick your class manually</span>';
    }
    bpLookupBtn.disabled = false;
  };
  bpLookupBtn.addEventListener('click', run);
  field.addEventListener('keydown', e => { if (e.key === 'Enter') run(); });
}

/* ---------- nationwide interoperability channels ----------
   Read out of the current NIFOG rather than transcribed, so the list is
   whatever CISA last published rather than whatever was true when this was
   written. Cached server-side; this only ever reads the cache. */
api('/api/nifog').then(d => {
  const box = document.getElementById('nifog-channels');
  if (!box) return;
  /* The guide itself is in the Library: read it there, with Back to here. */
  const read = document.getElementById('nifog-read');
  if (read && d.book) {
    read.href = '/library/read/' + encodeURIComponent(d.book) + '?back=' + encodeURIComponent('/bandplan#nifog');
    read.hidden = false;
  }
  if (!d.have) {
    box.innerHTML = '<p class="small muted">ELMER can read the interoperability ' +
      'channels straight out of the current guide &mdash; run ' +
      '<span class="mono">./elmer.py --fetch-nifog</span> once and they appear ' +
      'here and on the printed chart.</p>';
    return;
  }
  /* Folded away by default. 59 rows of channels nobody here may transmit on
     should not be the biggest thing on the band plan page. */
  box.innerHTML =
    '<details class="nifog-more"><summary class="small">' +
      'Nationwide interoperability channels read from the guide (' + d.count +
      ') &mdash; for reference and monitoring</summary>' +
    '<p class="tiny muted" style="margin:.5rem 0">From NIFOG version ' +
      escapeHTML(d.version || '?') + ' (' + escapeHTML(d.dated || '') +
      '), ' + escapeHTML(d.provenance || ('fetched ' + (d.fetched || ''))) + '. ' + d.count + ' channels. ' +
      '<b>None of them is amateur spectrum.</b></p>' +
    d.bands.map(g =>
      '<div class="nifog-band"><div class="tiny mono muted">' + escapeHTML(g.band) +
      '</div><table class="data"><thead><tr><th>Channel</th><th>Use</th>' +
      '<th class="num">RX (MHz)</th><th>RX tone</th>' +
      '<th class="num">TX (MHz)</th><th>TX tone</th></tr></thead><tbody>' +
      g.channels.map(c =>
        '<tr><td class="mono"><b>' + escapeHTML(c.name) + '</b></td>' +
        '<td class="small">' + escapeHTML(c.use) + '</td>' +
        '<td class="num mono tiny">' + c.rx_mhz.toFixed(5).replace(/0+$/, '').replace(/\.$/, '.0') + '</td>' +
        '<td class="mono tiny">' + escapeHTML(c.rx_tone) + '</td>' +
        '<td class="num mono tiny">' + c.tx_mhz.toFixed(5).replace(/0+$/, '').replace(/\.$/, '.0') + '</td>' +
        '<td class="mono tiny">' + escapeHTML(c.tx_tone) + '</td></tr>').join('') +
      '</tbody></table></div>').join('') +
    '</details>';
}).catch(() => {});

/* ---------------------------------------------- the other radios in America
   FRS, GMRS, MURS and CB from /api/personal: one fold per service with its
   law and its channels, then the honest paragraph about an amateur radio on
   those channels. Folded like the NIFOG rows, for the same reason - the
   amateur bands are the page, and this is the rest of the country. */
function psFreq(mhz) {
  return mhz.toFixed(4).replace(/0+$/, '').replace(/\.$/, '.0');
}

function psFacts(svc) {
  const rows = [
    ['Who may use it', svc.license], ['Channels', svc.band],
    ['Power', svc.power], ['Antenna', svc.antenna],
    ['Identification', svc.id], ['Range', svc.range],
    ['Equipment', svc.equipment], ['Uses', svc.uses],
  ];
  return '<table class="data ps-facts"><tbody>' +
    rows.map(([k, v]) => '<tr><th>' + k + '</th><td class="small">' +
      escapeHTML(v) + '</td></tr>').join('') + '</tbody></table>';
}

function psFrsGmrs(rows) {
  return '<table class="data"><thead><tr><th>Ch</th><th class="num">MHz</th>' +
    '<th>FRS</th><th>GMRS</th><th class="num">Repeater in</th><th>Notes</th></tr></thead><tbody>' +
    rows.map(c => '<tr><td class="mono"><b>' + c.n + '</b></td>' +
      '<td class="num mono tiny">' + psFreq(c.mhz) + '</td>' +
      '<td class="tiny nowrap">' + escapeHTML(c.frs) + '</td>' +
      '<td class="tiny nowrap">' + escapeHTML(c.gmrs) + (c.handheld_only ? '<br>handhelds only' : '') + '</td>' +
      '<td class="num mono tiny">' + (c.repeater_input ? psFreq(c.repeater_input) : '&mdash;') + '</td>' +
      '<td class="tiny muted">' + escapeHTML(c.note) + '</td></tr>').join('') +
    '</tbody></table>';
}

function psMurs(rows) {
  return '<table class="data"><thead><tr><th>Ch</th><th class="num">MHz</th>' +
    '<th class="num">Bandwidth</th><th>Notes</th></tr></thead><tbody>' +
    rows.map(c => '<tr><td class="mono"><b>' + c.n + '</b></td>' +
      '<td class="num mono tiny">' + psFreq(c.mhz) + '</td>' +
      '<td class="num tiny">' + c.bandwidth_khz + ' kHz</td>' +
      '<td class="tiny muted">' + escapeHTML(c.note) + '</td></tr>').join('') +
    '</tbody></table>';
}

function psCb(rows) {
  /* Two columns of twenty: forty rows one under the other is a scroll, and
     the channel list is something people read across. */
  const half = Math.ceil(rows.length / 2);
  const col = part => '<table class="data"><thead><tr><th>Ch</th>' +
    '<th class="num">MHz</th><th>Notes</th></tr></thead><tbody>' +
    part.map(c => '<tr' + (c.law ? ' class="law"' : '') + '><td class="mono"><b>' + c.n + '</b></td>' +
      '<td class="num mono tiny">' + psFreq(c.mhz) + '</td>' +
      '<td class="tiny muted">' + escapeHTML(c.note) + '</td></tr>').join('') +
    '</tbody></table>';
  return '<div class="grid" style="grid-template-columns:1fr 1fr;gap:.8rem;align-items:start">' +
    col(rows.slice(0, half)) + col(rows.slice(half)) + '</div>';
}

/* The personal services, drawn once the channel tables arrive and again when
   the outlook does: the CB fold carries the same conditions box as 10 m,
   since 11 m sits between two amateur bands and opens with them, and that
   box is empty until the outlook is in. */
let bpPersonal = null;
api('/api/personal').then(d => { bpPersonal = d; psRender(); }).catch(() => {
  const box = document.getElementById('personal-body');
  if (box) box.innerHTML = '<p class="small muted">Could not load the channel tables.</p>';
});

/* What a score means on CB, in CB's terms: AM on the channels, SSB on 36-40.
   The amateur table talks about CW and FT8, which a CB radio has not got. */
function cbModes(score) {
  return score >= 60 ? 'Skip is in: SSB on 36-40 (call on 38 LSB) and AM will carry too'
    : score >= 38 ? 'Skip is there for SSB on 36-40; AM will struggle past the horizon'
    : score >= 18 ? 'Faint skip - SSB on 38 with patience; AM is local'
    : 'No skip: local only, a few miles by ground wave, more with SSB';
}

function cbConditions() {
  const cond = conditionsFor({name: '11 m'});
  if (!cond || !cond.now) return conditionBar({name: '11 m', high: 27.405});
  const now = Object.assign({}, cond.now, {modes: cbModes(cond.now.score)});
  return '<div class="tiny muted" style="margin-top:.6rem">The one forecast ' +
    'nobody publishes for CB, from the same physics as 10 m: when the MUF ' +
    'passes 27 MHz, or sporadic E arrives in summer, a 4 W call goes ' +
    'hundreds of miles. Legal since 2017 - the 155-mile rule went with the ' +
    'Part 95 rewrite.</div>' +
    conditionBar({name: '11 m', high: 27.405}, Object.assign({}, cond, {now}));
}

/* The GMRS machines within reach of the QTH, from the same list the
   amateur repeaters come from - TowerWitch's, or the import - told apart
   by their eight fixed outputs. A repeater is most of what the GMRS
   license buys, so the fold says where the nearest ones are. */
function gmrsLicense(d) {
  const g = d.gmrs_license;
  if (!g || !g.callsign) return '';
  if (!g.found) return '<p class="tiny muted" style="margin-top:.5rem">' + escapeHTML(g.callsign) + ': ' + escapeHTML(g.reason || 'not on record') + '</p>';
  const st = (g.status || {}).state;
  return '<p class="small" style="margin-top:.5rem">' + (g.covered_by ? escapeHTML(g.covered_by) + '\u2019s license, yours to operate under as family (95.1705(c)): ' : 'Your license: ') +
    '<b class="mono">' + escapeHTML(g.callsign) + '</b>, ' +
    (st === 'current' ? 'good until <b>' + escapeHTML(g.expires) + '</b>' + ((g.status.days || 0) < 90 ? ' <span class="pill warn">renew soon</span> <a href="https://wireless2.fcc.gov/UlsEntry/licManager/login.jsp" target="_blank" rel="noopener">renew at ULS \u2192</a>' : '') :
     st === 'expired' ? '<b>expired ' + escapeHTML(g.expires) + '</b> \u2014 no grace period on GMRS; apply again before transmitting' :
     'granted ' + escapeHTML(g.granted || '')) +
    ' <span class="tiny muted">(' + escapeHTML(g.source || '') + ')</span></p>';
}

function gmrsRepeaters(d) {
  const rows = d.gmrs_repeaters || [];
  if (!rows.length) {
    return '<p class="tiny muted" style="margin-top:.5rem">GMRS repeaters near you: none held. A RepeaterBook token of your own, under ' +
      '<b>Station</b>, fetches them with the amateur machines; failing that, RepeaterBook\u2019s GMRS section exports a CSV per state, which ' +
      'reaches ELMER through TowerWitch\u2019s data folder.</p>';
  }
  return '<div class="panel-title mt" style="margin-bottom:.3rem">GMRS repeaters within reach</div>' +
    '<table class="data"><thead><tr><th>Output</th><th>Tone</th><th>Where</th><th>Miles</th><th>Bearing</th><th>Reach</th></tr></thead><tbody>' +
    rows.map(r => '<tr><td class="mono">' + r.output.toFixed(3) + ' <span class="muted">+5</span></td><td class="mono">' + escapeHTML(String(r.tone || '\u2014')) +
      '</td><td>' + escapeHTML(r.where || r.call || '') + (r.approx ? ' ~' : '') + '</td><td class="mono">' + r.miles + '</td><td class="mono">' + r.bearing + '&deg;</td>' +
      '<td class="tiny">' + escapeHTML(r.reach || '') + '</td></tr>').join('') +
    '</tbody></table><p class="tiny muted">Transmit 5 MHz above the output. At 462 MHz the radio horizon is the reach: a handheld at head height sees a tower ' +
    'some twenty-three miles off, an antenna at twenty feet a few miles more, and 50 W buys margin inside that rather than distance past it. ' +
    'A GMRS license - a fee and a form, no exam - and the owner\u2019s say-so; an FRS radio cannot use a repeater.' +
    (d.gmrs_credit ? ' <a class="muted" href="https://www.repeaterbook.com" target="_blank" rel="noopener">' + escapeHTML(d.gmrs_credit) + '</a>' : '') + '</p>';
}

function psRender() {
  const d = bpPersonal;
  const box = document.getElementById('personal-body');
  if (!box || !d) return;
  const tables = {
    frs: () => psFrsGmrs(d.frs_gmrs), gmrs: () => psFrsGmrs(d.frs_gmrs),
    murs: () => psMurs(d.murs), cb: () => psCb(d.cb),
  };
  const heads = {
    frs: '22 channels, shared with GMRS &mdash; 47 CFR 95.563',
    gmrs: 'the same 22 plus 8 repeater inputs &mdash; 47 CFR 95.1763',
    murs: '5 channels &mdash; 47 CFR 95.2763',
    cb: '40 channels &mdash; 47 CFR 95.963',
  };
  box.innerHTML =
    d.services.map(svc =>
      '<details class="nifog-more ps-service"><summary class="small"><b>' +
        escapeHTML(svc.name) + '</b> &mdash; ' + escapeHTML(svc.long) +
        ' <span class="muted">(' + heads[svc.key] + ')</span></summary>' +
      '<div class="grid cols-2 ps-grid">' +
        '<div>' + psFacts(svc) + '</div>' +
        '<div class="nifog-band" style="margin-top:0">' + tables[svc.key]() + '</div>' +
      '</div>' + (svc.key === 'cb' ? cbConditions() : '') + (svc.key === 'gmrs' ? gmrsLicense(d) + gmrsRepeaters(d) : '') + '</details>').join('') +
    /* Said once, on the page that shows the channels, because this is where
       somebody with a dual-band handheld is looking at 462.675 and
       wondering. */
    '<div class="notice mt">' +
      '<b>Your amateur radio on these channels.</b> ' + escapeHTML(d.amateur.can) + ' ' +
      escapeHTML(d.amateur.law) +
      '<p style="margin:.5rem 0 0">' + escapeHTML(d.amateur.emergency) + '</p>' +
      '<p style="margin:.5rem 0 0">' + escapeHTML(d.amateur.judgment) + '</p>' +
    '</div>' +
    '<div class="small mt"><b>When it is an emergency, in this order:</b>' +
      '<ol class="ps-ladder">' + d.ladder.map(step =>
        '<li><b>' + escapeHTML(step.what) + '.</b> <span class="muted">' +
        escapeHTML(step.how) + '</span></li>').join('') + '</ol></div>';
}

/* ---------- the bar as a way in ----------

   Hovering a segment says what is there and whether the band is open right
   now; clicking one keeps that on screen and offers to carry the frequency
   into the antenna designer. The conditions come from the propagation feed
   already on the dashboard, matched to the band being looked at, so hovering
   costs nothing beyond the one fetch this page makes at load. */

let bpProp = null;
let bpPropAsked = true;    // until the outlook answers, one way or the other
/* The moon and the meteor calendar, kept apart from the outlook because they
   come from a clock rather than the network: they are on the page when the
   space weather is not. */
let bpSky = null;

/* "Set your QTH" opens the station panel here rather than sending anybody to
   another page for it: the gear is on every page, so its button can be. */
document.addEventListener('click', e => {
  if (!e.target.closest('[data-open-station]')) return;
  const gear = document.getElementById('gear-btn');
  if (gear) gear.click();
});

/* The outlook, not the snapshot: the same space weather, asked band by band
   and hour by hour. It costs no network of its own - the unit works it out
   from the reading the dashboard already fetched. */
api('/api/propagation/outlook').then(d => {
  bpPropAsked = false;
  bpProp = d.ok ? d : null;
  bpSky = (d.moon || d.meteors) ? {moon: d.moon || null, meteors: d.meteors || null} : null;
  if (bpData) bpRender();                            // it arrived after the first draw
  if (bpProp) psRender();                            // the CB fold's forecast
}).catch(() => { bpPropAsked = false; if (bpData) bpRender(); });

function conditionsFor(band) {
  if (!bpProp) return null;
  const key = band.name.replace(/\s+/g, '');
  return (bpProp.bands || []).find(b => b.band === key) || null;
}

/* ---------------------------------------------------- how good is it, now */
/* A wall chart rates a group of bands Poor, Fair or Good, twice a day. That
   answers "is it worth turning the radio on". It does not answer the question
   an operator is actually holding, which is whether to call CQ on SSB now or
   come back at eight o'clock and use CW - and the difference between those two
   is most of an evening. So: one number for this band at this hour, what it
   means for the mode, and the shape of the next day beside it.

   The number is a model and is labelled as one wherever it appears. It knows
   the sun's angle here, the MUF, and the state of the field; it knows nothing
   about your antenna, your power or the far end. What it is right about is the
   shape of the day, which is what timing is decided on. */

const QUALITY_CLASS = s =>
  s >= 80 ? 'q4' : s >= 60 ? 'q3' : s >= 35 ? 'q2' : s >= 15 ? 'q1' : 'q0';

/* One word for the sky, from the same three states the model uses. "Tonight"
   used to be hardcoded into three sentences here, which is how a page showing
   a 33-degree sun came to talk about tonight's critical frequency. */
function skyNow() {
  const r = bpProp && bpProp.regime;
  return r === 'gray' ? 'the gray line\u2019s' : r === 'dark' ? 'tonight\u2019s'
                                                : 'today\u2019s';
}

function hourLabel(iso) {
  const d = new Date(iso);
  return String(d.getHours()).padStart(2, '0');
}

/* The gray line as clock times rather than a shaded hour. Both ends come from
   the same ephemeris, differing only in the height asked for: the horizon the
   operator stands on, and the D layer's own horizon 9.03 degrees further down.
   Where the sun does not set at all there is no window and this says nothing
   rather than inventing one. */
function grayWindow() {
  const s = bpProp && bpProp.sun;
  if (!s || s.up_all_day || s.down_all_day) return '';
  const dusk = clockAt(s.set), dark = clockAt(s.d_layer_set);
  const dawn = clockAt(s.d_layer_rise), up = clockAt(s.rise);
  if (!dusk || !dark) return '';
  return ' Tonight the sun sets here at <b>' + dusk + '</b> and on the D ' +
    'layer at <b>' + dark + '</b>, so that is the evening window; in the ' +
    'morning it runs the other way, <b>' + dawn + '</b> to <b>' + up +
    '</b>.';
}

/* What the unit's own ledger says about its forecasting: yesterday's word
   for this hour against what the sondes then read, the correction the unit
   has learned from that record and is applying, and whether the outlook
   moved since last time with the sky still. All measured on this machine;
   none of it leaves it. */
function recordLine() {
  const r = bpProp && bpProp.record;
  if (!r) return '';
  const parts = [];
  const latest = r.skill && r.skill.latest;
  if (latest && latest.forecast != null && latest.measured != null) {
    parts.push('Yesterday at this hour ELMER said MUF <b>' + latest.forecast +
      '</b> MHz; the sondes read <b>' + latest.measured + '</b>.');
  }
  const words = {dark: 'at night', lit: 'by day', gray: 'on the gray line', twilight: 'in twilight'};
  const pers = r.persistence;
  if (pers && pers.hours) {
    parts.push('Past the reading, the curve leans on what the sondes measured at each hour over the last ' +
      (pers.days === 1 ? 'day' : pers.days + ' days') + ' (' + pers.hours + ' of the 25 hours have a record)' +
      ' \u2014 over a year that beat the model at every lead past six hours.');
  }
  const cal = r.calibration;
  if (cal && cal.this_month) {
    const on = Object.keys(cal.this_month).filter(k => cal.this_month[k].applied);
    if (on.length) {
      parts.push('Calibrated here against ' + (cal.stations || []).length + ' sonde' + ((cal.stations || []).length === 1 ? '' : 's') +
        ' over ' + cal.months_known + ' months (' + new Date(cal.made).toLocaleDateString() + '): this month the model runs ' +
        on.map(k => '\u00d7' + cal.this_month[k].factor.toFixed(2) + ' ' + (words[k] || k)).join(', ') +
        ', and the curve is corrected by that where no reading holds.');
    }
  }
  const adj = r.adjustment || {};
  const applied = Object.keys(adj).filter(k => adj[k].applied);
  const waiting = Object.keys(adj).filter(k => !adj[k].applied && adj[k].n && !adj[k].capped);
  const capped = Object.keys(adj).filter(k => adj[k].capped);
  if (applied.length) {
    parts.push('This unit\u2019s own record has the model running ' + applied.map(k =>
      Math.abs(adj[k].measured_bias).toFixed(1) + ' MHz ' + (adj[k].measured_bias > 0 ? 'under' : 'over') +
      ' the sondes ' + (words[k] || k) + ' (' + adj[k].n + ' measured hours)').join(', ') +
      '; the curve is corrected by that where no reading holds.');
  } else if (waiting.length) {
    const k = waiting[0];
    parts.push('This unit is keeping score against the sondes: ' + adj[k].n + ' measured hour' +
      (adj[k].n === 1 ? '' : 's') + ' ' + (words[k] || k) + ' so far; a correction waits for twelve.');
  }
  if (capped.length) {
    parts.push('The record ' + (words[capped[0]] || capped[0]) + ' is off by more than ELMER will correct for on its own (' +
      adj[capped[0]].measured_bias.toFixed(1) + ' MHz) \u2014 a station or a sky worth a look, not a model to nudge.');
  }
  const d = r.drift;
  if (d && d.moved && !d.inputs_moved) {
    parts.push('<span class="warntext">The outlook moved since ' + hourLabel(d.since) + ':00 with the sky unchanged' +
      (d.build_changed ? ' \u2014 the build changed.' : ' \u2014 the model did; it is in the log.') + '</span>');
  }
  return parts.length ? ' ' + parts.join(' ') : '';
}

function forecastStrip(cond) {
  const rows = cond.hours || [];
  if (!rows.length) {
    /* No QTH, so no outlook. This used to be one line of footnote type under
       a full-size heading, which read as a caption to something rather than
       as the something itself being absent - and was missed. The strip is
       drawn anyway, empty, so the space is the same shape it will be once
       filled, and the sentence that fills it is body size with the button
       that fixes it in it. The station panel is on every page, so the fix
       is here, not a link away. */
    const blanks = Array.from({length: 24}, () => '<i class="fc"></i>').join('');
    return '<div class="fcstrip fcempty">' + blanks + '</div>' +
      '<div class="fcwhy"><b>Set your QTH</b> and this becomes the next 24 hours ' +
      'on this band, hour by hour \u2014 the sun\'s angle where you are decides most of it. ' +
      '<button type="button" class="btn sm" data-open-station>Station&hellip;</button></div>';
  }
  /* The best window, worked out before the cells so they can be marked with
     it. A peak is nearly always a plateau and the strip already draws that -
     but "best around 19:00" underneath it says otherwise, so the run gets a
     bar along its top and the sentence gets its width. */
  const top = (cond.windows || []).reduce(
    (best, w) => (best && best.best >= w.best ? best : w), null);
  const peakFrom = top ? top.best_from : null;
  const peakTo = top ? top.best_to : null;

  const cells = rows.map((h, i) => {
    const label = hourLabel(h.at);
    const atBest = peakFrom && h.at >= peakFrom && h.at <= peakTo;
    // "now" under the first cell, then every sixth hour: enough to read the
    // shape against the clock without turning the strip into a ruler.
    const tick = i === 0 ? 'now' : (i % 6 === 0 ? label : '');
    const sky = h.regime === 'gray' ? ', gray line'
              : h.regime === 'twilight' ? ', twilight - the D layer never clears'
              : h.regime === 'dark' ? ', dark' : ', daylight';
    return '<i class="fc ' + QUALITY_CLASS(h.score) + (i === 0 ? ' now' : '') +
      (atBest ? ' peak' : '') +
      (h.regime === 'gray' ? ' gray' : h.regime === 'twilight' ? ' dusk'
                                     : h.regime === 'dark' ? '' : ' day') +
      '" title="' + (i === 0 ? 'Now' : label + ':00 local') + ' — ' + h.score +
      '/100, MUF about ' + h.muf + ' MHz' + sky +
      '">' + (tick ? '<span>' + tick + '</span>' : '') + '</i>';
  }).join('');
  /* Said as an operator would say it: "now until eight", not a pair of
     timestamps - and a band that never shuts should not be reported as
     open from four o'clock until four o'clock. */
  const first = rows[0].at, last = rows[rows.length - 1].at;
  const wins = (cond.windows || []).map(w => {
    const a = hourLabel(w.from), b = hourLabel(w.to);
    if (w.from === first && w.to === last) return '<b>right through the day</b>';
    if (w.from === first) return '<b>now until ' + b + ':00</b>';
    return '<b>' + a + ':00&ndash;' + b + ':00</b>';
  });
  /* The peak, with the hours it covers rather than the hour it starts. A
     band's best is a stretch, not an instant: 40 m can sit within a point of
     its own maximum for eight hours, and naming one of them implies the other
     seven are worse when they are the same. Only a genuinely one-hour peak is
     reported as an hour. */
  const peak = !top ? ''
    : top.best_from === top.best_to
      ? 'best around <b>' + hourLabel(top.best_at) + ':00</b> at ' +
        top.best + '/100.'
      : 'best from <b>' + hourLabel(top.best_from) + ':00</b> to <b>' +
        hourLabel(top.best_to) + ':00</b> at ' + top.best + '/100' +
        // Only worth counting when there is something to count. "1 hours of
        // it" after a pair of adjacent hours is noise, and the two times
        // have already said it.
        (top.best_hours > 1 ? ' &mdash; ' + top.best_hours +
                              ' hours of it.' : '.');
  /* "Worth using right through the day" is true of 40 m at a floor of 38 and
     hides the fact that the middle of it is CW and FT8, not SSB. So the
     longest stretch inside a window where the band is merely Fair is named,
     with the modes that stretch is good for - the strip's colors say it,
     and now the sentence does too. */
  let dip = '';
  {
    let best = null, run = null;
    rows.forEach(h => {
      const fair = h.score >= 38 && h.score < 60;
      if (fair) { run = run || {from: h.at, to: h.at, n: 0}; run.to = h.at; run.n += 1; }
      else { if (run && (!best || run.n > best.n)) best = run; run = null; }
    });
    if (run && (!best || run.n > best.n)) best = run;
    if (best && best.n >= 2 && top && top.best >= 60) {
      dip = ' From <b>' + hourLabel(best.from) + ':00</b> to <b>' + hourLabel(best.to) +
        ':00</b> it is CW and FT8, not SSB' +
        (rows.some(h => h.at >= best.from && h.at <= best.to && h.day)
          ? ' &mdash; the D layer is taking its daytime share.' : '.');
    }
  }
  const say = wins.length
    ? 'Worth using ' + wins.join(' and ') + ', local time &mdash; ' + peak + dip
    : '<b>No usable window in the next day</b> on these numbers &mdash; the ' +
      'band stays under what a contact needs.';
  return '<div class="fcstrip">' + cells + '</div>' +
    '<div class="tiny muted fcsay">' + say +
    ' Color is how good the hour looks; the pale bar along the foot of a ' +
    'cell is daylight, and an amber one is the gray line &mdash; sunset here, ' +
    'but not yet 80 km up, which is where the absorption is.' +
    /* The strip is hourly because the model is. The window itself is not, and
       the unit knows it to the minute: the sun leaves the ground at one time
       and the D layer 80 km up at another, and the gap is the whole event.
       Naming both makes the amber cell a thing somebody can be ready for
       rather than a color they notice afterwards. */
    grayWindow() + recordLine() + '</div>';
}

/* Above about 30 MHz none of this applies, and pretending otherwise would put
   "Closed, 0/100" on 2 m every day of the year. The F layer does not refract
   up there: openings are sporadic E, tropospheric ducting, aurora and meteor
   scatter. So the bands above HF get what is actually known - what the network
   is reporting right now - and an honest sentence about why there is no curve.

   That sentence used to say there was "no daily curve to show", which claims
   more than we know. Two of those four keep fairly regular hours, and they
   keep DIFFERENT ones - which is the whole reason this is worth spelling out
   rather than saying "dawn" once and leaving it:

     Tropospheric ducting is a ground-level effect. The nocturnal inversion
     builds while the ground radiates its heat away and the air above it does
     not, so the duct is deepest at the end of the night and the sun pulls it
     apart within a couple of hours of clearing the horizon. Its clock is
     sunrise, and sunrise moves through the year.

     Meteor scatter is not a sunlight effect at all. The rate peaks near 06:00
     local because that is when your side of the Earth has swung round to face
     the direction of travel and is sweeping the debris up head-on, and that
     hour barely moves with the season. Here at 46 N the two anchors are
     within half an hour of each other in September and nearly two hours apart
     in December, so quoting one number for both would be wrong for a good
     part of the year.

   Note which sunrise is which. `regime` calls an hour "lit" at elevation >= 0,
   the sun over the horizon where the operator is standing, and "gray" down to
   D_LAYER_DIP - 9.03 degrees below, where the sun has left the ground but not
   yet the D layer 80 km up. That D-layer geometry is most of the shape of the
   HF strip. Up here it is worth almost nothing: D absorption falls as 1/f^2,
   so what costs 80 m its whole daylight costs 2 m nothing measurable. The
   inversion is weather at head height, and the ground's own sunrise is the
   one that governs it - so this reads the "lit" flip and not the gray hour.
   Getting that backwards would hand somebody an hour that is right on 80 m
   and 40 minutes early on 2 m. */

/* Sunrise where the operator is standing, to the minute.

   This used to hunt for the hour the daylight flag turned over in the forecast
   rows, which could only ever be right to the nearest hour and was reading a
   flag to answer a question about the sky. The unit computes the real time
   now: the same ephemeris that reduces a sextant sight, solved for the moment
   rather than for the altitude. Nothing is fetched and nothing is cached, so
   this is as true with the network unplugged as with it. Inside a polar day or
   night there is no sunrise to name and the server says so instead. */
function clockAt(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  return String(d.getHours()).padStart(2, '0') + ':' +
         String(d.getMinutes()).padStart(2, '0');
}

function sunriseAt() {
  return clockAt(bpProp && bpProp.sun && bpProp.sun.rise);
}
/* The moon, for the moonbounce crowd, who will notice its absence before
   anybody notices the aurora: where it is from here, when it rises and
   sets, how far away it is against the average (the path goes there and
   back, so the loss runs as the fourth power of the distance), how far it
   sits from the sun, and the declination - a moon low in the south has the
   galaxy behind it. All of it from a clock and the QTH; nothing fetched.
   And the meteor calendar beside it: the shower on now, or the next. */
function localClock(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
}
function moonBox(moon, met) {
  const parts = [];
  if (moon) {
    const where = moon.up
      ? '<b>' + Math.round(moon.altitude) + '°</b> above the horizon at a bearing of <b>' + Math.round(moon.azimuth) + '°</b>' +
        (moon.set ? ', setting at <b>' + localClock(moon.set) + '</b>' : '')
      : 'below the horizon' + (moon.rise ? ', rising at <b>' + localClock(moon.rise) + '</b>' : '');
    const dist = moon.loss_db < -0.3 ? 'near perigee, ' + (-moon.loss_db).toFixed(1) + ' dB better than the average path'
      : moon.loss_db > 0.3 ? 'near apogee, ' + moon.loss_db.toFixed(1) + ' dB down on the average path'
      : 'about an average distance, ' + Math.round(moon.distance_km / 1000) + ',000 km';
    parts.push('<b>Moonbounce.</b> The moon is ' + where + ' — ' + dist + ', declination ' +
      (moon.declination >= 0 ? '+' : '') + Math.round(moon.declination) + '°, ' + Math.round(moon.sun_separation) +
      '° from the sun, ' + escapeHTML(moon.phase.name) + '. ' +
      (moon.up ? 'The verdict is <b>' + escapeHTML(moon.verdict) + '</b>: ' + escapeHTML((moon.reasons || []).join('; ')) + '.'
               : 'Nothing to point at until it rises.') +
      ' The loss runs as the fourth power of the distance because the path goes there and back; a moon low in the south has the galaxy behind it, and the sun within fifteen degrees puts its noise in the beam.' +
      ' <a href="/eme">The EME page</a> paints who else can see it.');
  }
  if (met) {
    const line = met.now
      ? 'The <b>' + escapeHTML(met.now.name) + '</b> are on — peak ' + escapeHTML(met.now.peak) + ', ZHR about ' + met.now.zhr + '.'
      : met.next ? 'The next shower is the <b>' + escapeHTML(met.next.name) + '</b>, peaking ' + escapeHTML(met.next.peak) +
        ' (' + met.next.days + ' days), ZHR about ' + met.next.zhr + '.' : '';
    if (line) parts.push('<b>Meteor calendar.</b> ' + line + ' Random meteors are there every morning near 06:00; a shower is when it is worth staying up.');
  }
  return parts.length ? '<div class="tiny muted mt">' + parts.join('<br>') + '</div>' : '';
}
function vhfBox(band) {
  const v = (bpProp && bpProp.vhf) || {};
  const hour = sunriseAt();
  const eskip = v['E-Skip/north_america'] || '';
  const aurora = v['vhf-aurora/northern_hemi'] || '';
  const open = t => t && !/closed/i.test(t);
  const bits = [];
  if (eskip) bits.push('<span class="pill ' + (open(eskip) ? 'q4' : 'q0') +
    '">Sporadic E: ' + escapeHTML(eskip) + '</span>');
  if (aurora) bits.push('<span class="pill ' + (open(aurora) ? 'q2' : 'q0') +
    '">Aurora: ' + escapeHTML(aurora) + '</span>');
  const moon = bpSky && bpSky.moon;
  if (moon) bits.push('<span class="pill ' + ({good: 'q4', fair: 'q2', poor: 'q1', down: 'q0'}[moon.verdict] || 'q0') +
    '">Moon: ' + (moon.up ? moon.verdict + ', ' + Math.round(moon.altitude) + '° up' : 'down') + '</span>');
  const met = bpSky && bpSky.meteors;
  if (met && met.now) bits.push('<span class="pill q4">' + escapeHTML(met.now.name) + ' peak' + (met.now.days ? (met.now.days > 0 ? ' in ' + met.now.days + ' d' : ' ' + (-met.now.days) + ' d ago') : ' today') + '</span>');
  return '<div class="condbox">' +
    '<div class="condhead"><span class="panel-title" style="margin:0">' +
      'Conditions on ' + bandTag(band.name) + ' now</span>' + bits.join(' ') +
    '</div>' +
    '<div class="tiny muted">Above about 30 MHz the F layer does not bend a ' +
      'signal back, so there is no MUF to be under and no curve we can work ' +
      'out for you. What opens these bands is sporadic E, tropospheric ' +
      'ducting, aurora and meteor scatter, and not one of them follows a ' +
      'solar flux number &mdash; which is why the HF bands get a strip and ' +
      'this gets a paragraph. The line above is what the network is ' +
      'reporting at this moment' + (bpProp && bpProp.aurora ?
      ', with the auroral activity index at ' + bpProp.aurora : '') + '.</div>' +
    '<div class="tiny muted mt"><b>Two of them do keep hours, though, and ' +
      'they are not the same hours.</b> ' +
      '<b>Tropospheric ducting</b> runs on sunrise: the ground gives its heat ' +
      'back overnight, the air above stays warm, and that inversion bends ' +
      'signals far past the horizon. It is deepest at the end of the night ' +
      'and the sun takes it apart within a couple of hours of clearing the ' +
      'horizon' + (hour ? ' &mdash; sunrise here is <b>' + hour +
      '</b> local' : '') + '. ' +
      '<b>Meteor scatter</b> runs on a different clock entirely: it peaks ' +
      'near <b>06:00</b> local whatever the season, because that is when your ' +
      'side of the Earth has turned to face the way the planet is traveling ' +
      'and sweeps the debris up head-on instead of catching it from behind. ' +
      'In midsummer those two land almost together; in December they are ' +
      'nearly two hours apart. Neither is a prediction &mdash; both are just ' +
      'when it is worth going to look.</div>' +
    moonBox(moon, met) +
    '<div class="tiny muted mt">The gray line does almost nothing for you up ' +
      'here. D-layer absorption falls as 1/f&sup2;, so what shuts 80 m all ' +
      'day costs 2 m nothing you could measure &mdash; the whole business of ' +
      'the sun setting on the ground before it sets 80 km up is an HF story. ' +
      'And line of sight is always there, at every hour: for that, the ' +
      '<a href="/lab#ant">antenna and terrain tools</a> are the ones that ' +
      'answer.</div></div>';
}

/* ---------------------------------------------------- where the band reaches */
/* The path model asked for every cell of a grid, drawn as a map with a
   viewport on it: drag to pan, the wheel or a pinch to zoom, a double tap
   to zoom in, a press to come back to the whole world. The world is the
   five-degree grid; a zoomed window asks the model for the same area at a
   finer step - half a degree and below - once the hand has stopped, so the
   edge of a skip zone is real detail and not the coarse grid stretched.
   Fetched on the band button and on a settled zoom, never polled; drawn at
   half resolution while the hand is moving and in full when it stops. The
   coast is the EME page's. */
let bpCoast = null, bpReachFor = null;
fetch('/static/maps/coast.json').then(r => r.json()).then(c => { bpCoast = c; if (bpReachFor) bpReachDraw(false); }).catch(() => {});

/* Land and water, filled. The map drew only coastlines over land and sea of
   the same near-black, so the band's glow read as sitting on the lines
   rather than on an ocean or a continent. Now the sea is a dim blue-slate
   and the land a dim warm charcoal, both close to the background so that
   the band's color is still the only thing on the map that means anything:
   the tint shows where the reach is weak or nothing and fades out as it
   brightens, and at a strong signal a pixel is the band's color alone.
   Natural Earth's shapes (tools/land.py); the coarse one with the page, the
   fine one fetched the first time the map is zoomed to want it. Without
   either, the map is drawn as it always was. */
const REACH_WATER = [10, 24, 44];
const REACH_LAND = [30, 30, 27];
const REACH_TINT_FADE = 60;                 // by this score the tint is gone
let bpLand = null;
fetch('/static/maps/land.json').then(r => r.json()).then(l => { bpLand = l; bpGlobeMask = null; if (bpReachFor) bpReachDraw(false); })
  .catch(() => { /* no fill: the map is drawn as it always was */ });

/* The shapes to fill at this zoom: the fine ones once they are here. */
function bpLandFor(zoom) {
  return (zoom >= 3 && bpLayer('land50')) || bpLand;
}

/* The ground as a raised-relief globe: green lowland, tan plateau, brown
   mountain and snow, the shelf pale and the deep sea dark - Natural Earth's
   shaded relief, turned down a touch (tools/relief.py). With it under the
   map, the forecast is drawn as a cloud over the ground the way a weather
   map draws one, and **Map** puts back the plain tints. One picture comes
   with the page, a sharper one the first time the map is zoomed in to want
   it; each is read once into its pixels, which the map samples by latitude
   and longitude in either view. Without them the plain map is drawn. */
const bpRelief = {coarse: null, fine: null};      // {W, H, data}; false while on its way
function bpReliefLoad(which, file) {
  if (bpRelief[which] !== null) return;
  bpRelief[which] = false;
  const img = new Image();
  img.onload = () => {
    try {
      const c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
      const g = c.getContext('2d');
      g.drawImage(img, 0, 0);
      bpRelief[which] = {W: c.width, H: c.height, data: g.getImageData(0, 0, c.width, c.height).data};
      if (bpReachFor) bpReachDraw(false);
    } catch (e) {
      console.warn('relief ' + file + ' could not be read: ' + e);
      bpRelief[which] = undefined;              // given up on; the plain map stands
    }
  };
  img.onerror = () => { console.warn('relief ' + file + ' did not load; drawing the plain map'); bpRelief[which] = undefined; };
  img.src = '/static/maps/' + file;
}
function bpReliefFor(zoom) {
  if (bpView.base !== 'relief') return null;
  bpReliefLoad('coarse', 'relief.jpg');
  if (zoom >= 3) bpReliefLoad('fine', 'relief-4k.jpg');
  return (zoom >= 3 && bpRelief.fine) || bpRelief.coarse || null;
}
/* The ground's color at a place, blended from the four nearest pixels so a
   close zoom is soft rather than blocky; the world wraps east to west. */
function reliefAt(r, lat, lon, out) {
  const fx = (lon + 180) / 360 * r.W - 0.5, fy = (90 - lat) / 180 * r.H - 0.5;
  const x0 = Math.floor(fx), y0 = Math.floor(fy), tx = fx - x0, ty = fy - y0;
  const xa = ((x0 % r.W) + r.W) % r.W, xb = (xa + 1) % r.W;
  const ya = Math.max(0, Math.min(r.H - 1, y0)), yb = Math.max(0, Math.min(r.H - 1, y0 + 1));
  const d = r.data, a = (ya * r.W + xa) * 4, b = (ya * r.W + xb) * 4, c = (yb * r.W + xa) * 4, e = (yb * r.W + xb) * 4;
  for (let i = 0; i < 3; i++) {
    const top = d[a + i] + (d[b + i] - d[a + i]) * tx, bot = d[c + i] + (d[e + i] - d[c + i]) * tx;
    out[i] = top + (bot - top) * ty;
  }
}

/* The forecast as a cloud. It thickens and whitens as the reach strengthens,
   all the way to the top of the scale, and where it is strongest it takes a
   wash of the band's own color, so which band it is still shows in the
   cloud and not only in its lines. Night falls on the ground and not on the
   cloud. A soft shadow under it, a few pixels down and to the right, lifts
   it off the ground. **Cloud** fades the cloud alone: the isolines stay at
   full strength, so at nothing the map is the ground with the forecast
   drawn on it in lines. The field under it is worked out once a view and
   kept, so moving the slider only blends again - instant, even on a Pi. */
let REACH_RGB = [74, 222, 128];
/* The band on the relief is the band on the plain map. The relief map is
   the plain map with its two flat tints - dim blue sea, dim charcoal land -
   replaced by the relief, dimmed to sit where those tints sit, and then
   the very same sum: the band's ramp, the ground showing through where the
   band is weak and fading out by REACH_TINT_FADE, all of it shaded by night.
   Where the band is strong the two maps are the same pixel. The slider
   blends that toward the relief at full brightness, the bare ground at 0%.
   (It was a pale cloud of one flat color laid thinly over a bright ground,
   which on 20 m put green at a third strength over green lowland and made
   the relief look the worse map.) */
const RELIEF_UNDER_BAND = 0.5;                 // the relief's brightness under the band, against bare
function reliefBand(groundC, rampC, bgC, v, op) {
  const f = Math.max(0, 1 - v / REACH_TINT_FADE);
  const plain = rampC + (groundC * RELIEF_UNDER_BAND - bgC) * f;
  return groundC + (plain - groundC) * op;
}
/* The field kept for one view: the score, the night's shade and the shaded
   ground under each pixel. A score below zero is past the far side of the
   world in the great-circle view. */
let bpCloudKept = null;
function bpCloudField(parts, W, H) {
  const k = bpCloudKept;
  if (k && k.W === W && k.H === H && k.parts.length === parts.length && k.parts.every((p, i) => p === parts[i])) return {kept: true, f: k};
  bpCloudKept = {parts: parts, W: W, H: H, score: new Float32Array(W * H), shade: new Float32Array(W * H), ground: new Uint8ClampedArray(W * H * 3)};
  return {kept: false, f: bpCloudKept};
}
function bpCloudPaint(px, f, coarse) {
  const {W, H, score, shade, ground} = f;
  const op = Math.max(0, Math.min(100, bpView.cloud)) / 100;
  for (let i = 0; i < W * H; i++) {
    const o = i * 4, v = score[i];
    if (v < 0) { px[o] = REACH_BG[0]; px[o + 1] = REACH_BG[1]; px[o + 2] = REACH_BG[2]; px[o + 3] = 255; continue; }
    const k = Math.round(v) * 3, sh = shade[i];
    for (let c = 0; c < 3; c++) px[o + c] = reliefBand(ground[i * 3 + c], REACH_LUT[k + c] * sh, REACH_BG[c] * sh, v, op);
    px[o + 3] = 255;
  }
  /* The isolines in the plain map's own shade - its ramp at that score,
     darkened as the plain map darkens a line, and shaded by night - two
     pixels wide so they hold on a busy ground, and the same whatever the
     slider says, so at 0% the forecast is the ground with its lines on it.
     Not while the hand is moving. */
  if (coarse) return;
  const band = v => { let b = 0; for (const c of REACH_CONTOURS) if (v >= c) b++; return b; };
  const mark = (j, v) => {
    const o = j * 4, k = Math.round(v) * 3, sh = shade[j] * 0.55;
    px[o] = REACH_LUT[k] * sh; px[o + 1] = REACH_LUT[k + 1] * sh; px[o + 2] = REACH_LUT[k + 2] * sh;
  };
  for (let y = 0; y < H - 1; y++) {
    for (let x = 0; x < W - 1; x++) {
      const i = y * W + x;
      if (score[i] < 0 || score[i + 1] < 0 || score[i + W] < 0) continue;
      const b = band(score[i]);
      if (b !== band(score[i + 1]) || b !== band(score[i + W])) { const v = score[i]; mark(i, v); mark(i + 1, v); mark(i + W, v); }
    }
  }
}

/* The isolines' numbers, the way a weather map labels its isobars: a few on
   each line, turned to run along it and kept upright, spread apart and clear
   of the station's mark. The strongest lines are labelled first: they are
   the small inner loops, and labelled last they found the outer line's
   numbers already sitting in their room. The same map labels the same
   places: candidates are taken in a fixed scattered order, not top to
   bottom, so the numbers do not all pile up along the first line the scan
   meets. */
function bpContourLabels(ctx, score, W, H, avoid) {
  const placed = avoid ? [avoid] : [];
  const gap = 130, margin = 26, step = 3;
  ctx.save();
  ctx.font = 'bold 13px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round'; ctx.lineWidth = 3.5; ctx.strokeStyle = 'rgba(13,17,23,.85)'; ctx.fillStyle = '#fff';
  REACH_CONTOURS.slice().reverse().forEach(level => {
    const cand = [];
    for (let y = margin; y < H - margin; y += step) {
      for (let x = margin; x < W - margin; x += step) {
        const i = y * W + x, a = score[i], b = score[i + step], c = score[i + step * W];
        if (a < 0 || b < 0 || c < 0) continue;
        if ((a >= level) !== (b >= level) || (a >= level) !== (c >= level)) cand.push(i);
      }
    }
    const n = cand.length, stride = n % 7919 ? 7919 : 1;
    let count = 0;
    for (let k = 0; k < n && count < 3; k++) {
      const i = cand[(k * stride) % n], x = i % W, y = (i - x) / W;
      if (placed.some(p => (p[0] - x) * (p[0] - x) + (p[1] - y) * (p[1] - y) < gap * gap)) continue;
      // the score climbs across the line, so the line runs at right angles to that
      let ang = Math.atan2(score[i + 1] - score[i - 1], -(score[i + W] - score[i - W]));
      if (ang > Math.PI / 2) ang -= Math.PI;
      if (ang < -Math.PI / 2) ang += Math.PI;
      ctx.save(); ctx.translate(x, y); ctx.rotate(ang);
      ctx.strokeText(String(level), 0, 0); ctx.fillText(String(level), 0, 0);
      ctx.restore();
      placed.push([x, y]);
      count++;
    }
  });
  ctx.restore();
}

/* Each ring's box, [west, south, east, north], worked out once per set of
   shapes, so a view draws only the rings it can see. */
function bpRingBoxes(rings) {
  return rings.map(r => {
    let w = 180, s = 90, e = -180, n = -90;
    r.forEach(p => { if (p[0] < w) w = p[0]; if (p[0] > e) e = p[0]; if (p[1] < s) s = p[1]; if (p[1] > n) n = p[1]; });
    return [w, s, e, n];
  });
}

/* Fill land white and lakes black into a W x H canvas, with `x(lon)` and
   `y(lat)` linear in longitude - a ring is drawn once more a whole turn to
   either side, so land across the edge of the view is filled on both sides
   of it. `view` is [west, south, east, north] in degrees, west possibly
   below -180 or east above 180: only rings whose box meets it are drawn.
   Drawing all of them made a zoomed drag ten times slower - the fine
   shapes are 73,000 points and most of the world is off the screen.
   Returns the coverage per pixel, 0 to 255: the fill's own antialiasing,
   so a coast is soft rather than stepped. */
function bpFillMask(W, H, land, x, y, turn, view) {
  const off = document.createElement('canvas'); off.width = W; off.height = H;
  const g = off.getContext('2d');
  g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
  if (!land.boxes) land.boxes = {land: bpRingBoxes(land.land || []), lakes: bpRingBoxes(land.lakes || [])};
  const fill = (rings, boxes, style) => {
    g.fillStyle = style; g.beginPath();
    [-360, 0, 360].forEach((deg, j) => {
      const shift = [-turn, 0, turn][j];
      rings.forEach((r, k) => {
        const b = boxes[k];
        if (view && (b[2] + deg < view[0] || b[0] + deg > view[2] || b[3] < view[1] || b[1] > view[3])) return;
        r.forEach((p, i) => { const px = x(p[0]) + shift, py = y(p[1]); if (i) g.lineTo(px, py); else g.moveTo(px, py); });
        g.closePath();
      });
    });
    g.fill('evenodd');
  };
  fill(land.land || [], land.boxes.land, '#fff');
  fill(land.lakes || [], land.boxes.lakes, '#000');
  const rgba = g.getImageData(0, 0, W, H).data;
  const out = new Uint8Array(W * H);
  for (let i = 0; i < out.length; i++) out[i] = rgba[i * 4];
  return out;
}

/* The whole world as a land mask, for the great-circle view, where a pixel
   is found from its latitude and longitude rather than by drawing the
   shapes: they cross the rim, the far side of the world, in ways a filled
   path cannot follow. Made once, a sixth of a degree to a pixel, from the
   coarse shapes whatever the zoom: made from the fine ones it cost 600 ms
   in one piece on a desktop, seconds on a Pi, and at a sixth of a degree
   the two are nearly the same mask. The fine coastline is drawn over it. */
let bpGlobeMask = null;
function bpGlobeLand(land) {
  if (!land) return null;
  if (bpGlobeMask && bpGlobeMask.land === land) return bpGlobeMask;
  const W = 2048, H = 1024;
  const mask = bpFillMask(W, H, land, lon => (lon + 180) * W / 360, lat => (90 - lat) * H / 180, W);
  bpGlobeMask = {land: land, W: W, H: H, mask: mask};
  return bpGlobeMask;
}

/* A pixel's color: the band's, over the land's or the water's tint as far
   as the reach is weak, all under the night's shade. `m` is 0 at sea, 255
   on land, between at the coast. */
function reachPixel(px, o, v, m, shade) {
  const k = Math.round(v) * 3;
  const f = Math.max(0, 1 - v / REACH_TINT_FADE) * (m === null ? 0 : 1);
  const t = (m || 0) / 255;
  for (let i = 0; i < 3; i++) {
    const base = REACH_WATER[i] + (REACH_LAND[i] - REACH_WATER[i]) * t;
    px[o + i] = (REACH_LUT[k + i] + (base - REACH_BG[i]) * f) * shade;
  }
  px[o + 3] = 255;
}

/* The borders, and a finer coast, each fetched the first time the zoom
   wants it and never before: countries are small and always drawn,
   states arrive at a few times in, US counties well in - a person
   estimating a null's edge against a county line has zoomed to where a
   county is a shape. "Auto" is that rule; the select overrides it. */
const bpLayers = {countries: null, states: null, counties: null, coast50: null, land50: null};
const bpLayerFiles = {countries: 'borders-countries.json', states: 'borders-states.json', counties: 'borders-counties.json',
                      coast50: 'coast-50m.json', land50: 'land-50m.json'};
function bpLayer(name) {
  if (bpLayers[name] || bpLayers[name] === false) return bpLayers[name] || null;
  bpLayers[name] = false;                          // asked for; not here yet
  fetch('/static/maps/' + bpLayerFiles[name]).then(r => r.json()).then(lines => { bpLayers[name] = lines; if (bpReachFor) bpReachDraw(false); })
    .catch(() => { bpLayers[name] = null; });
  return null;
}
function bpBorderLevel() {
  const sel = document.getElementById('bp-reach-borders');
  const mode = sel ? sel.value : 'auto';
  if (mode !== 'auto') return mode;
  return bpView.zoom >= 7 ? 'counties' : bpView.zoom >= 2.5 ? 'states' : 'countries';
}

/* A continuous ramp in the band's own color, so the eye reads a field and
   not a legend, and reads which band's field it is from the color on its
   button. Strength is intensity: at the best, the band's color at its most
   saturated; below that, the same color fading - losing its saturation
   toward gray and its light toward the background - until where the band
   is shut there is next to nothing of it. It used to pale toward white at
   the top, which made every band's best look alike, white-hot; a strong 15 m
   and a strong 40 m are now as different as their buttons. The legend's
   gradient is written from the same stops, so it cannot drift from the map. */
const REACH_BG = [13, 17, 23];                      // --bg
const REACH_FALLBACK = '#4ade80';                    // a band with no color: 20 m's
function bandRGB(hex) {
  const c = /^#([0-9a-f]{6})$/i.test(hex || '') ? hex : REACH_FALLBACK;
  return [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
}
/* The band's color at full intensity: saturation pushed most of the way to
   full, and the lightness held to the middle, where a color is most itself -
   a pale band (15 m's lavender) deepens rather than staying pastel. */
function vividRGB(rgb) {
  const [r, g, b] = rgb.map(v => v / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
  let h = 0;
  if (d) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  const s0 = d ? d / (1 - Math.abs(2 * l - 1)) : 0;
  const s = s0 + (1 - s0) * 0.6, L = Math.max(0.45, Math.min(0.6, l));
  const C = (1 - Math.abs(2 * L - 1)) * s, X = C * (1 - Math.abs(((h % 6) + 6) % 6 % 2 - 1)), m = L - C / 2;
  const hh = ((h % 6) + 6) % 6;
  const [r1, g1, b1] = hh < 1 ? [C, X, 0] : hh < 2 ? [X, C, 0] : hh < 3 ? [0, C, X] : hh < 4 ? [0, X, C] : hh < 5 ? [X, 0, C] : [C, 0, X];
  return [r1, g1, b1].map(v => Math.round((v + m) * 255));
}
/* The same color, faded by t (0 = itself, 1 = gone): first toward the gray of
   its own lightness, then toward the background. */
function fadedRGB(rgb, t) {
  const gray = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2];
  return rgb.map((v, i) => {
    const washed = v + (gray - v) * t * 0.7;
    return Math.round(washed + (REACH_BG[i] - washed) * t);
  });
}
function reachStops(hex) {
  const full = vividRGB(bandRGB(hex));
  return [[0, fadedRGB(full, 0.92)], [15, fadedRGB(full, 0.8)], [40, fadedRGB(full, 0.55)],
          [70, fadedRGB(full, 0.25)], [100, full]];
}
function reachLUT(stops) {
  const lut = new Uint8ClampedArray(101 * 3);
  for (let v = 0; v <= 100; v++) {
    for (let i = 1; i < stops.length; i++) {
      const [s1, c1] = stops[i - 1], [s2, c2] = stops[i];
      if (v <= s2) {
        const t = (v - s1) / (s2 - s1);
        lut[v * 3] = c1[0] + (c2[0] - c1[0]) * t; lut[v * 3 + 1] = c1[1] + (c2[1] - c1[1]) * t; lut[v * 3 + 2] = c1[2] + (c2[2] - c1[2]) * t;
        break;
      }
    }
  }
  return lut;
}
let REACH_LUT = reachLUT(reachStops(REACH_FALLBACK));
/* The map and its legend take the band's color together. */
function reachPaint(bandName) {
  REACH_LUT = reachLUT(reachStops(bandColor(bandName)));
  REACH_RGB = bandRGB(bandColor(bandName));          // the band's own color, as on its button
  reachLegend();
}
/* The legend is the map's own colors: the band's ramp on the plain ground,
   and on the relief the cloud at the slider's strength over a mid-tone of
   the ground, from bare at shut to the band's full color at the best. */
function reachLegend() {
  const ramp = document.querySelector('#bp-reach .bp-reach-ramp');
  if (!ramp) return;
  let stops;
  if (bpView.base === 'relief') {
    const ground = [96, 112, 104], op = bpView.cloud / 100;
    stops = [0, 15, 30, 45, 60, 70, 100].map(v => [v, ground.map((g, i) => Math.round(reliefBand(g, REACH_LUT[v * 3 + i], REACH_BG[i], v, op)))]);
  } else {
    stops = [0, 15, 40, 70, 100].map(v => [v, [REACH_LUT[v * 3], REACH_LUT[v * 3 + 1], REACH_LUT[v * 3 + 2]]]);
  }
  ramp.style.background = 'linear-gradient(90deg, ' + stops.map(([v, c]) => 'rgb(' + c.join(',') + ') ' + v + '%').join(', ') + ')';
}
const REACH_CONTOURS = [20, 40, 60, 80];        // the isolines, like a weather map's

function cubic(p0, p1, p2, p3, t) {
  return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t);
}

/* The score at any point, a cubic pass across the sixteen nearest cell
   centers. The world grid wraps in longitude; a window grid clamps. */
function reachAt(d, lat, lon) {
  const fy = (d.lat0 - lat) / d.step;
  let dl = lon - d.lon0;
  if (!d.window) dl = ((dl % 360) + 360) % 360;
  const fx = dl / d.step;
  const y1 = Math.floor(fy), x1 = Math.floor(fx);
  const ty = fy - y1, tx = fx - x1;
  const c = d.cells, rows = d.rows, cols = d.cols;
  const col = d.window ? k => Math.min(cols - 1, Math.max(0, k)) : k => ((k % cols) + cols) % cols;
  const cell = (r, k) => c[Math.min(rows - 1, Math.max(0, r)) * cols + col(k)];
  const r0 = cubic(cell(y1 - 1, x1 - 1), cell(y1 - 1, x1), cell(y1 - 1, x1 + 1), cell(y1 - 1, x1 + 2), tx);
  const r1 = cubic(cell(y1, x1 - 1), cell(y1, x1), cell(y1, x1 + 1), cell(y1, x1 + 2), tx);
  const r2 = cubic(cell(y1 + 1, x1 - 1), cell(y1 + 1, x1), cell(y1 + 1, x1 + 1), cell(y1 + 1, x1 + 2), tx);
  const r3 = cubic(cell(y1 + 2, x1 - 1), cell(y1 + 2, x1), cell(y1 + 2, x1 + 1), cell(y1 + 2, x1 + 2), tx);
  return Math.max(0, Math.min(100, cubic(r0, r1, r2, r3, ty)));
}

/* Whether a window grid covers this point, with a cell to spare. */
function inWindow(w, lat, lon) {
  if (!w || !w.window) return false;
  if (lat > w.lat0 || lat < w.lat0 - (w.rows - 1) * w.step) return false;
  const dl = ((lon - w.lon0) % 360 + 360) % 360;
  return dl <= (w.cols - 1) * w.step;
}

/* The viewport: the middle of the picture and how far in it is. Zoom 1 is
   the whole world with the operator at the center. */
const bpView = {lat: 0, lon: 0, zoom: 1, dragging: false, refined: null, timer: null, band: null,
                proj: recall('bandplan.proj', 'flat'),    // 'flat', or 'globe' - see bpReachDrawGlobe
                base: recall('bandplan.base', 'relief') === 'plain' ? 'plain' : 'relief',   // the ground - see bpReliefFor
                cloud: bpCloudRecalled()};               // the cloud's strength, 0-100 - see bpCloudPaint
function bpCloudRecalled() {
  // Full by default: the band then reads exactly as on the plain map.
  const n = Number(recall('bandplan.cloud', 100));
  return isFinite(n) ? Math.max(0, Math.min(100, n)) : 100;
}

/* The great-circle view: azimuthal equidistant, centered on the QTH. On
   the flat map a throw that runs off the top carries on over the pole and
   comes down half a world to the side - right, but it looks like a smear
   along the edge that has nothing to do with the lobe it came from. Here
   every straight line out from the middle is a real beam heading, the
   distance from the middle is the real distance along the path, and the rim
   is the far side of the world - so a lobe is one unbroken fan, over the
   pole and down the other side, and there is no edge for a signal to leave
   by. It is the map an operator aims a beam with. */
function bpReachDrawGlobe(coarse) {
  const d = bpReachFor;
  const canvas = document.getElementById('bp-reach-map');
  if (!d || !canvas || !d.qth) return;
  const full = {w: canvas.width, h: canvas.height};
  const scale = coarse ? 2 : 1;
  const W = Math.round(full.w / scale), H = Math.round(full.h / scale);
  const ctx = canvas.getContext('2d');
  const view = bpView;
  const D2R = Math.PI / 180, PI = Math.PI;
  const p0 = d.qth.lat * D2R, l0 = d.qth.lon * D2R, sp0 = Math.sin(p0), cp0 = Math.cos(p0);
  const R = (Math.min(W, H) / 2 - 18 / scale) * view.zoom, cx = W / 2, cy = H / 2;
  const sd = Math.sin(d.sun.dec * D2R), cd = Math.cos(d.sun.dec * D2R);
  const bg = [13, 17, 23];
  const img = ctx.createImageData(W, H);
  const px = img.data;
  const relief = bpReliefFor(view.zoom);
  // On the relief the field is kept for the view, so the cloud slider only blends again.
  const field = relief ? bpCloudField(['globe', d, view.zoom, relief], W, H) : null;
  const score = field ? field.f.score : new Float32Array(W * H);
  const gm = relief ? null : bpGlobeLand(bpLand);     // land and water, looked up by place
  const rgb = [0, 0, 0];
  if (!field || !field.kept) {
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = y * W + x, o = i * 4;
        const dx = (x + 0.5 - cx) / R * PI, dy = (cy - (y + 0.5)) / R * PI;
        const c = Math.hypot(dx, dy);
        if (c > PI) {                      // past the far side of the world
          score[i] = -1;
          px[o] = bg[0]; px[o + 1] = bg[1]; px[o + 2] = bg[2]; px[o + 3] = 255;
          continue;
        }
        const az = Math.atan2(dx, dy), sc = Math.sin(c), cc = Math.cos(c);
        const sl = sp0 * cc + cp0 * sc * Math.cos(az);
        const lat = Math.asin(Math.max(-1, Math.min(1, sl)));
        const lon = l0 + Math.atan2(Math.sin(az) * sc * cp0, cc - sp0 * sl);
        const latD = lat / D2R, lonD = ((lon / D2R + 540) % 360) - 180;
        const v = reachAt(d, latD, lonD);
        score[i] = v;
        const alt = Math.asin(sl * sd + Math.cos(lat) * cd * Math.cos((d.sun.gha + lonD) * D2R)) / D2R;
        const t = Math.max(0, Math.min(1, (alt + 12) / 18));
        const shade = 0.42 + 0.58 * t * t * (3 - 2 * t);
        if (field) {
          reliefAt(relief, latD, lonD, rgb);
          field.f.shade[i] = shade;
          field.f.ground[i * 3] = rgb[0] * shade; field.f.ground[i * 3 + 1] = rgb[1] * shade; field.f.ground[i * 3 + 2] = rgb[2] * shade;
          continue;
        }
        const m = gm ? gm.mask[Math.min(gm.H - 1, Math.floor((90 - latD) * gm.H / 180)) * gm.W +
                               Math.min(gm.W - 1, Math.floor((lonD + 180) * gm.W / 360))] : null;
        reachPixel(px, o, v, m, shade);
      }
    }
  }
  if (field) bpCloudPaint(px, field.f, coarse);
  else if (!coarse) {
    const band = v => { let b = 0; for (const c of REACH_CONTOURS) if (v >= c) b++; return b; };
    for (let y = 0; y < H - 1; y++) {
      for (let x = 0; x < W - 1; x++) {
        const i = y * W + x;
        if (score[i] < 0 || score[i + 1] < 0 || score[i + W] < 0) continue;
        const b = band(score[i]);
        if (b !== band(score[i + 1]) || b !== band(score[i + W])) {
          const o = i * 4;
          px[o] *= 0.55; px[o + 1] *= 0.55; px[o + 2] *= 0.55;
        }
      }
    }
  }
  if (scale === 1) {
    ctx.putImageData(img, 0, 0);
  } else {
    const off = document.createElement('canvas'); off.width = W; off.height = H;
    off.getContext('2d').putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(off, 0, 0, full.w, full.h);
  }
  /* Forward, for lines drawn over it: a place's bearing and distance from
     the QTH become its angle and radius. */
  const Rf = R * scale, cxf = full.w / 2, cyf = full.h / 2;
  const project = (lonD, latD) => {
    const f = latD * D2R, dl = lonD * D2R - l0;
    const cc = Math.max(-1, Math.min(1, sp0 * Math.sin(f) + cp0 * Math.cos(f) * Math.cos(dl)));
    const c = Math.acos(cc);
    const az = Math.atan2(Math.sin(dl) * Math.cos(f), cp0 * Math.sin(f) - sp0 * Math.cos(f) * Math.cos(dl));
    const r = Rf * c / PI;
    return [cxf + r * Math.sin(az), cyf - r * Math.cos(az), c];
  };
  const strokeLines = (lines, style, width) => {
    if (!lines) return;
    ctx.strokeStyle = style; ctx.lineWidth = width; ctx.lineJoin = 'round';
    ctx.beginPath();
    lines.forEach(line => {
      let last = null;
      line.forEach(p => {
        const [x, y, c] = project(p[0], p[1]);
        /* Near the far side of the world neighbouring points can land on
           opposite sides of the rim; a jump that long is a break, not a line. */
        if (last === null || c > PI * 0.985 || Math.hypot(x - last[0], y - last[1]) > Rf / 4) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
        last = [x, y];
      });
    });
    ctx.stroke();
  };
  const level = bpBorderLevel();
  if (level !== 'none') {
    strokeLines(bpLayer('countries'), 'rgba(255,255,255,.42)', view.zoom >= 3 ? 1.1 : 0.9);
    if (level === 'states' || level === 'counties') strokeLines(bpLayer('states'), 'rgba(255,255,255,.30)', 0.9);
    if (level === 'counties') strokeLines(bpLayer('counties'), 'rgba(255,255,255,.22)', 0.8);
  }
  const coast = view.zoom >= 3 ? (bpLayer('coast50') || bpCoast) : bpCoast;
  strokeLines(coast, 'rgba(245,248,252,.65)', view.zoom >= 3 ? 1.5 : 1.2);
  if (!coarse) bpContourLabels(ctx, score, W, H, [cxf, cyf]);
  /* The distance rings and the bearings: what this view is for. */
  ctx.save();
  ctx.strokeStyle = 'rgba(255,255,255,.16)'; ctx.fillStyle = 'rgba(255,255,255,.62)';
  ctx.lineWidth = 1; ctx.font = '11px system-ui, sans-serif'; ctx.textAlign = 'left';
  const ringKm = view.zoom >= 4 ? 1000 : view.zoom >= 2 ? 2500 : 5000;
  for (let km = ringKm; km < 20000; km += ringKm) {
    const r = Rf * (km / 6371) / PI;
    if (r > Math.hypot(full.w, full.h)) break;
    ctx.beginPath(); ctx.arc(cxf, cyf, r, 0, 2 * PI); ctx.stroke();
    ctx.fillText(typeof awayText === 'function' ? awayText(km) : km.toLocaleString() + ' km', cxf + 4, cyf - r - 3);
  }
  ctx.strokeStyle = 'rgba(255,255,255,.34)';
  ctx.beginPath(); ctx.arc(cxf, cyf, Rf, 0, 2 * PI); ctx.stroke();
  ctx.textAlign = 'center';
  ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'].forEach((name, i) => {
    const a = i * 45 * D2R;
    ctx.strokeStyle = 'rgba(255,255,255,.10)';
    ctx.beginPath(); ctx.moveTo(cxf, cyf); ctx.lineTo(cxf + Rf * Math.sin(a), cyf - Rf * Math.cos(a)); ctx.stroke();
    const lx = cxf + (Rf + 11) * Math.sin(a), ly = cyf - (Rf + 11) * Math.cos(a) + 4;
    if (lx > 8 && lx < full.w - 8 && ly > 10 && ly < full.h - 2) ctx.fillText(name, lx, ly);
  });
  ctx.restore();
  const here = getComputedStyle(document.documentElement).getPropertyValue('--attention').trim() || '#ff7a00';
  ctx.save();
  ctx.shadowColor = here; ctx.shadowBlur = 14;
  ctx.strokeStyle = here; ctx.lineWidth = 2.5;
  ctx.beginPath(); ctx.arc(cxf, cyf, 7, 0, 2 * PI); ctx.stroke();
  ctx.restore();
  ctx.fillStyle = here; ctx.beginPath(); ctx.arc(cxf, cyf, 2.2, 0, 2 * PI); ctx.fill();
  const zoomEl = document.getElementById('bp-reach-zoom');
  if (zoomEl) zoomEl.textContent = view.zoom > 1.05 ? '×' + (view.zoom < 10 ? view.zoom.toFixed(1) : Math.round(view.zoom)) + ' · great circle' : 'great circle';
  bpPlace = (lon, lat) => { const p = project(lon, lat); return p[2] > PI * 0.995 ? null : [p[0], p[1]]; };
  bpSpotsDraw();
}

function bpReachDraw(coarse) {
  if (bpView.proj === 'globe' && bpReachFor && bpReachFor.qth) return bpReachDrawGlobe(coarse);
  const d = bpReachFor;
  const canvas = document.getElementById('bp-reach-map');
  if (!d || !canvas) return;
  const full = {w: canvas.width, h: canvas.height};
  const scale = coarse ? 2 : 1;
  const W = full.w / scale, H = full.h / scale;
  const ctx = canvas.getContext('2d');
  const view = bpView;
  const spanLon = 360 / view.zoom, spanLat = 180 / view.zoom;
  const wrap = lon => ((lon + 180) % 360 + 360) % 360 - 180;
  const lonAt = x => wrap(view.lon - spanLon / 2 + (x + 0.5) * (spanLon / W));
  const latAt = y => view.lat + spanLat / 2 - (y + 0.5) * (spanLat / H);
  const fine = view.refined && view.refined.band === view.band ? view.refined : null;
  const img = ctx.createImageData(W, H);
  const px = img.data;
  const D2R = Math.PI / 180;
  const sd = Math.sin(d.sun.dec * D2R), cd = Math.cos(d.sun.dec * D2R);
  const left = view.lon - spanLon / 2, topLat = view.lat + spanLat / 2;
  const relief = bpReliefFor(view.zoom);
  // On the relief the field is kept for the view, so the cloud slider only blends again.
  const field = relief ? bpCloudField(['flat', d, fine, view.zoom, view.lat, view.lon, relief], W, H) : null;
  const score = field ? field.f.score : new Float32Array(W * H);
  // Land and water under the reach, filled at this view's own resolution - the plain ground only.
  const land = relief ? null : bpLandFor(view.zoom);
  const mask = land ? bpFillMask(W, H, land, lon => (lon - left) * W / spanLon, lat => (topLat - lat) * H / spanLat, 360 * W / spanLon,
                                 [left, topLat - spanLat, left + spanLon, topLat]) : null;
  const rgb = [0, 0, 0];
  if (!field || !field.kept) {
    for (let y = 0; y < H; y++) {
      const lat = latAt(y);
      const sl = Math.sin(lat * D2R), cl = Math.cos(lat * D2R);
      for (let x = 0; x < W; x++) {
        const i = y * W + x;
        const lon = lonAt(x);
        const v = (fine && inWindow(fine, lat, lon)) ? reachAt(fine, lat, lon) : reachAt(d, lat, lon);
        score[i] = v;
        const alt = Math.asin(sl * sd + cl * cd * Math.cos((d.sun.gha + lon) * D2R)) / D2R;
        const t = Math.max(0, Math.min(1, (alt + 12) / 18));
        const shade = 0.42 + 0.58 * t * t * (3 - 2 * t);
        if (field) {
          reliefAt(relief, lat, lon, rgb);
          field.f.shade[i] = shade;
          field.f.ground[i * 3] = rgb[0] * shade; field.f.ground[i * 3 + 1] = rgb[1] * shade; field.f.ground[i * 3 + 2] = rgb[2] * shade;
        } else {
          reachPixel(px, i * 4, v, mask ? mask[i] : null, shade);
        }
      }
    }
  }
  /* The isolines: where the score crosses a contour between a pixel and
     its neighbour, that pixel is drawn a shade darker - a line one pixel
     wide at every threshold, the way a weather map draws its fronts. On
     the relief the cloud draws its own, in the band's color. */
  if (field) bpCloudPaint(px, field.f, coarse);
  else if (!coarse) {
    const band = v => { let b = 0; for (const c of REACH_CONTOURS) if (v >= c) b++; return b; };
    for (let y = 0; y < H - 1; y++) {
      for (let x = 0; x < W - 1; x++) {
        const i = y * W + x, b = band(score[i]);
        if (b !== band(score[i + 1]) || b !== band(score[i + W])) {
          const o = i * 4;
          px[o] *= 0.55; px[o + 1] *= 0.55; px[o + 2] *= 0.55;
        }
      }
    }
  }
  if (scale === 1) {
    ctx.putImageData(img, 0, 0);
  } else {
    const off = document.createElement('canvas'); off.width = W; off.height = H;
    off.getContext('2d').putImageData(img, 0, 0);
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(off, 0, 0, full.w, full.h);
  }
  const X = lon => (((lon - view.lon + spanLon / 2) % 360 + 360) % 360) * (full.w / spanLon);
  const Y = lat => (view.lat + spanLat / 2 - lat) * (full.h / spanLat);
  const every = view.zoom >= 8 ? 5 : view.zoom >= 3 ? 10 : 30;
  ctx.strokeStyle = 'rgba(255,255,255,.08)'; ctx.lineWidth = 1;
  for (let lon = -180; lon < 180; lon += every) { const x = X(lon); if (x >= 0 && x <= full.w) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, full.h); ctx.stroke(); } }
  for (let lat = -90 + every; lat < 90; lat += every) { const y = Y(lat); if (y >= 0 && y <= full.h) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(full.w, y); ctx.stroke(); } }
  const strokeLines = (lines, style, width) => {
    if (!lines) return;
    ctx.strokeStyle = style; ctx.lineWidth = width; ctx.lineJoin = 'round';
    const top = view.lat + spanLat / 2, bottom = view.lat - spanLat / 2;
    ctx.beginPath();
    lines.forEach(line => {
      /* a line wholly above or below the view is not drawn at all */
      const p0 = line[0];
      if (line.length < 40 && (p0[1] > top + 5 || p0[1] < bottom - 5)) return;
      let last = null;
      line.forEach(p => {
        const x = X(p[0]), y = Y(p[1]);
        if (last === null || Math.abs(x - last) > full.w / 2) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        last = x;
      });
    });
    ctx.stroke();
  };
  const level = bpBorderLevel();
  if (level !== 'none') {
    strokeLines(bpLayer('countries'), 'rgba(255,255,255,.42)', view.zoom >= 3 ? 1.1 : 0.9);
    if (level === 'states' || level === 'counties') strokeLines(bpLayer('states'), 'rgba(255,255,255,.30)', 0.9);
    if (level === 'counties') strokeLines(bpLayer('counties'), 'rgba(255,255,255,.22)', 0.8);
  }
  const coast = view.zoom >= 3 ? (bpLayer('coast50') || bpCoast) : bpCoast;
  strokeLines(coast, 'rgba(245,248,252,.65)', view.zoom >= 3 ? 1.5 : 1.2);
  if (!coarse) bpContourLabels(ctx, score, W, H, d.qth ? [X(d.qth.lon), Y(d.qth.lat)] : null);
  if (d.qth) {
    const x = X(d.qth.lon), y = Y(d.qth.lat);
    if (x >= -20 && x <= full.w + 20 && y >= -20 && y <= full.h + 20) {
      /* "You are here" is the one thing on the map that must be found at
         once, in any band's color - so it is the attention color, the
         safety orange that means look here and nothing else on the screen. */
      const here = getComputedStyle(document.documentElement).getPropertyValue('--attention').trim() || '#ff7a00';
      ctx.save();
      ctx.shadowColor = here; ctx.shadowBlur = 14;
      ctx.strokeStyle = here; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.arc(x, y, 7, 0, 2 * Math.PI); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = here; ctx.beginPath(); ctx.arc(x, y, 2.2, 0, 2 * Math.PI); ctx.fill();
    }
  }
  const zoomEl = document.getElementById('bp-reach-zoom');
  if (zoomEl) zoomEl.textContent = view.zoom > 1.05 ? '×' + (view.zoom < 10 ? view.zoom.toFixed(1) : Math.round(view.zoom)) + (fine ? ' · ' + fine.step + '° detail' : ' · 5° grid') : '';
  bpPlace = (lon, lat) => {
    const x = X(lon), y = Y(lat);
    return x >= -12 && x <= full.w + 12 && y >= -12 && y <= full.h + 12 ? [x, y] : null;
  };
  bpSpotsDraw();
}

/* A settled zoom asks the model for the window at a finer step. */
async function bpRefine() {
  const d = bpReachFor;
  if (!d || d.spots_only || bpView.zoom < 1.8 || bpView.proj === 'globe') { bpView.refined = null; return; }
  const spanLon = 360 / bpView.zoom, spanLat = 180 / bpView.zoom;
  const top = Math.min(89.5, bpView.lat + spanLat * 0.6), bottom = Math.max(-89.5, bpView.lat - spanLat * 0.6);
  const left = bpView.lon - spanLon * 0.6, span = Math.min(360, spanLon * 1.2);
  const step = bpView.zoom >= 12 ? 0.25 : bpView.zoom >= 6 ? 0.5 : bpView.zoom >= 3 ? 1 : 2.5;
  const key = bpView.band, mode = bpReachMode();
  /* The window is the same map, closer: the same antenna, power and mode as
     the whole one. It used to ask for the window without them, and a zoom
     drew the sky alone at the default 100 W of SSB - every direction alike,
     so a terminated vee laid south lit Hudson Bay as brightly as Texas. */
  const ant = bpReachAntenna();
  const antKey = JSON.stringify(ant);
  try {
    const r = await fetch('/api/bandplan/reach?' + new URLSearchParams(Object.assign({band: key.split('|')[0], mode: mode, top: top.toFixed(2), bottom: bottom.toFixed(2), left: left.toFixed(2), span: span.toFixed(2), step: step}, ant, bpReachFrom())), {cache: 'no-store'});
    const w = await r.json();
    // An answer for settings changed while it was on its way is not this map.
    if (!w.ok || bpView.band !== key || bpReachMode() !== mode || JSON.stringify(bpReachAntenna()) !== antKey) return;
    w.band = key;
    bpView.refined = w;
    bpReachDraw(false);
  } catch (e) { /* the coarse grid stands */ }
}

function bpViewSettled() {
  clearTimeout(bpView.timer);
  bpView.timer = setTimeout(() => { bpReachDraw(false); bpRefine(); }, 350);
}

function bpZoomAt(factor, cx, cy) {
  if (bpView.proj === 'globe') {
    // centered on the station by definition: it zooms about the middle
    bpView.zoom = Math.max(1, Math.min(24, bpView.zoom * factor));
    bpReachDraw(true);
    clearTimeout(bpView.timer);
    bpView.timer = setTimeout(() => bpReachDraw(false), 250);
    return;
  }
  const canvas = document.getElementById('bp-reach-map');
  const rect = canvas.getBoundingClientRect();
  const fx = (cx - rect.left) / rect.width, fy = (cy - rect.top) / rect.height;
  const spanLon = 360 / bpView.zoom, spanLat = 180 / bpView.zoom;
  const lonUnder = bpView.lon - spanLon / 2 + fx * spanLon, latUnder = bpView.lat + spanLat / 2 - fy * spanLat;
  bpView.zoom = Math.max(1, Math.min(24, bpView.zoom * factor));
  const nLon = 360 / bpView.zoom, nLat = 180 / bpView.zoom;
  bpView.lon = lonUnder - (fx - 0.5) * nLon;
  bpView.lat = Math.max(-90 + nLat / 2, Math.min(90 - nLat / 2, latUnder + (fy - 0.5) * nLat));
  if (bpView.zoom <= 1.001) { bpView.lat = 0; bpView.lon = bpReachFor && bpReachFor.qth ? bpReachFor.qth.lon : 0; }
  bpReachDraw(true);
  bpViewSettled();
}

function bpReachBind() {
  const canvas = document.getElementById('bp-reach-map');
  if (!canvas || canvas.dataset.bound) return;
  canvas.dataset.bound = '1';
  const pointers = new Map();
  let pinch = null, lastTap = 0;
  canvas.addEventListener('wheel', e => { e.preventDefault(); bpZoomAt(e.deltaY < 0 ? 1.25 : 0.8, e.clientX, e.clientY); }, {passive: false});
  let pressAt = null;
  canvas.addEventListener('pointerdown', e => {
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
    pressAt = pointers.size === 1 ? {x: e.clientX, y: e.clientY} : null;
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = {dist: Math.hypot(a.x - b.x, a.y - b.y), zoom: bpView.zoom};
    } else if (pointers.size === 1) {
      const now = Date.now();
      if (now - lastTap < 320) { bpZoomAt(2, e.clientX, e.clientY); lastTap = 0; } else lastTap = now;
    }
  });
  canvas.addEventListener('pointermove', e => {
    if (!pointers.has(e.pointerId)) return;
    const was = pointers.get(e.pointerId);
    pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
    const rect = canvas.getBoundingClientRect();
    if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      const want = Math.max(1, Math.min(24, pinch.zoom * dist / pinch.dist));
      bpZoomAt(want / bpView.zoom, (a.x + b.x) / 2, (a.y + b.y) / 2);
      return;
    }
    if (pointers.size === 1 && bpView.proj !== 'globe' && (e.buttons & 1 || e.pointerType === 'touch')) {
      const spanLon = 360 / bpView.zoom, spanLat = 180 / bpView.zoom;
      bpView.lon -= (e.clientX - was.x) / rect.width * spanLon;
      bpView.lat = Math.max(-90 + spanLat / 2, Math.min(90 - spanLat / 2, bpView.lat + (e.clientY - was.y) / rect.height * spanLat));
      bpView.dragging = true;
      bpReachDraw(true);
      bpViewSettled();
    }
  });
  const up = e => { pointers.delete(e.pointerId); if (pointers.size < 2) pinch = null; bpView.dragging = false; };
  /* A press that did not move is a press, not the end of a drag: on a tree it
     opens the park's card, and is not counted toward a double-tap zoom. */
  canvas.addEventListener('pointerup', e => {
    const was = pressAt;
    pressAt = null;
    if (was && Math.hypot(e.clientX - was.x, e.clientY - was.y) < 6 && bpSpotPress(e)) lastTap = 0;
  });
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up); canvas.addEventListener('pointerleave', up);
  document.querySelectorAll('input[name="bp-reach-mode"]').forEach(r => r.addEventListener('change', () => {
    remember('bandplan.reachmode', bpReachMode());
    const band = bpData && bpData.bands.find(b => b.name === bpBand);
    if (band) bpReach(band);
  }));
  const keptMode = recall('bandplan.reachmode', 'oneway');
  const modeEl = document.querySelector('input[name="bp-reach-mode"][value="' + keptMode + '"]');
  if (modeEl) modeEl.checked = true;
  const borders = document.getElementById('bp-reach-borders');
  if (borders) borders.addEventListener('change', () => { remember('bandplan.borders', borders.value); bpReachDraw(false); });
  if (borders) { const kept = recall('bandplan.borders', 'auto'); if ([...borders.options].some(o => o.value === kept)) borders.value = kept; }
  const proj = document.getElementById('bp-reach-proj');
  if (proj) {
    proj.value = bpView.proj === 'globe' ? 'globe' : 'flat';
    proj.addEventListener('change', () => {
      bpView.proj = proj.value;
      remember('bandplan.proj', proj.value);
      bpView.zoom = 1; bpView.lat = 0; bpView.lon = bpReachFor && bpReachFor.qth ? bpReachFor.qth.lon : 0; bpView.refined = null;
      bpReachDraw(false);
    });
  }
  const reset = document.getElementById('bp-reach-reset');
  if (reset) reset.addEventListener('click', () => { bpView.zoom = 1; bpView.lat = 0; bpView.lon = bpReachFor && bpReachFor.qth ? bpReachFor.qth.lon : 0; bpView.refined = null; bpReachDraw(false); });
  /* The ground, and the cloud's strength over it. The slider blends the
     kept field again on every step of the hand, a frame at a time. */
  const base = document.getElementById('bp-reach-base');
  const cloud = document.getElementById('bp-reach-cloud');
  const cloudPct = document.getElementById('bp-reach-cloud-pct');
  const cloudWrap = document.getElementById('bp-reach-cloud-wrap');
  const showCloud = () => {
    if (cloudWrap) cloudWrap.hidden = bpView.base !== 'relief';
    if (cloud) cloud.value = bpView.cloud;
    if (cloudPct) cloudPct.textContent = Math.round(bpView.cloud) + '%';
  };
  if (base) {
    base.value = bpView.base;
    base.addEventListener('change', () => {
      bpView.base = base.value === 'plain' ? 'plain' : 'relief';
      remember('bandplan.base', bpView.base);
      bpCloudKept = null;
      showCloud(); reachLegend(); bpReachDraw(false);
    });
  }
  if (cloud) {
    let queued = false;
    cloud.addEventListener('input', () => {
      bpView.cloud = Math.max(0, Math.min(100, Number(cloud.value) || 0));
      showCloud(); reachLegend();
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; bpReachDraw(false); });
    });
    cloud.addEventListener('change', () => remember('bandplan.cloud', bpView.cloud));
  }
  showCloud();
}

/* ----------------------------------------------------------- spots ---
   Who is on the air, over the forecast for the band on the map: POTA
   activators at their parks - a tree, to say "a park, go and work it" -
   and the stations this unit's own WSJT-X has decoded, at their grid
   squares, a dot. Both in the band's own color, ringed dark and light so
   they stand out of the cloud of that same color, and fading as they age.
   They are drawn on a canvas of their own over the map; each of the map's
   draws leaves bpPlace behind, which turns a place into that view's
   pixels, flat or great circle. (SOTA's summits wait on SOTA's own terms
   for software that connects to its API - see DESIGN.) */
let bpSpots = null, bpPlace = null, bpSpotBand = null, bpSpotHits = [], bpSpotTimer = null;
let bpWantSpots = false;           // opened from a link asking for the spots - see bpLoad
/* Opened from a day out: the map drawn from a park or a summit ("at=US-0690")
   and at the hour of the stop ("when=" a UTC time) rather than from here, now. */
let bpAt = '', bpWhen = '';

function bpReachFrom() {
  const o = {};
  if (bpAt) o.at = bpAt;
  if (bpWhen) o.when = bpWhen;
  return o;
}
const SPOT_REFRESH_MS = 60 * 1000;

const spotBandKey = name => String(name || '').replace(/\s+/g, '').toLowerCase();

function spotAgeMin(spot, kind, now) {
  if (kind === 'heard') return (now / 1000 - spot.at) / 60;
  const t = spot.spotted ? Date.parse(spot.spotted) : NaN;
  return isFinite(t) ? (now - t) / 60000 : 0;
}

function spotAgoText(min) {
  return min < 1 ? 'just now' : min < 90 ? Math.round(min) + ' min ago' : Math.round(min / 60) + ' h ago';
}

/* A park: an evergreen, its point on the place. */
function spotTree(ctx, x, y, k, fill) {
  const s = 7 * k;
  const shape = () => {
    ctx.beginPath();
    ctx.moveTo(x, y - 2.1 * s); ctx.lineTo(x - s, y - 0.2 * s); ctx.lineTo(x - 0.45 * s, y - 0.2 * s);
    ctx.lineTo(x - 1.25 * s, y + 0.9 * s); ctx.lineTo(x + 1.25 * s, y + 0.9 * s); ctx.lineTo(x + 0.45 * s, y - 0.2 * s);
    ctx.lineTo(x + s, y - 0.2 * s); ctx.closePath();
  };
  ctx.fillStyle = 'rgba(13,17,23,.95)'; ctx.fillRect(x - 0.32 * s - k, y + 0.9 * s, 0.64 * s + 2 * k, 0.55 * s + k);
  ctx.fillStyle = '#c9b18a'; ctx.fillRect(x - 0.32 * s, y + 0.9 * s, 0.64 * s, 0.5 * s);
  shape(); ctx.lineJoin = 'round';
  ctx.lineWidth = 3.2 * k; ctx.strokeStyle = 'rgba(13,17,23,.95)'; ctx.stroke();
  ctx.fillStyle = fill; ctx.fill();
  ctx.lineWidth = 1.1 * k; ctx.strokeStyle = 'rgba(255,255,255,.9)'; ctx.stroke();
}

/* A station heard here: a dot. */
function spotDot(ctx, x, y, k, fill) {
  ctx.beginPath(); ctx.arc(x, y, 4.2 * k, 0, 2 * Math.PI);
  ctx.lineWidth = 3 * k; ctx.strokeStyle = 'rgba(13,17,23,.95)'; ctx.stroke();
  ctx.fillStyle = fill; ctx.fill();
  ctx.lineWidth = 1 * k; ctx.strokeStyle = 'rgba(255,255,255,.85)'; ctx.stroke();
}

function bpSpotsOn(id) { const el = document.getElementById(id); return !el || el.checked; }

function bpSpotsDraw() {
  const canvas = document.getElementById('bp-reach-spots');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  bpSpotHits = [];
  if (!bpSpots || !bpPlace || !bpReachFor) return;
  const k = canvas.width / Math.max(1, canvas.clientWidth || canvas.width);
  const fill = 'rgb(' + REACH_RGB.map(Math.round).join(',') + ')';
  const band = spotBandKey(bpSpotBand), now = Date.now();
  const layers = [];
  if (bpSpotsOn('bp-spots-heard')) layers.push(['heard', (bpSpots.heard && bpSpots.heard.spots) || [], 30]);
  if (bpSpotsOn('bp-spots-pota')) layers.push(['pota', (bpSpots.pota && bpSpots.pota.spots) || [], 75]);
  layers.forEach(([kind, spots, fade]) => {
    // oldest first, so the newest is on top
    spots.filter(s => spotBandKey(s.band) === band)
      .map(s => ({s, age: spotAgeMin(s, kind, now)}))
      .sort((a, b) => b.age - a.age)
      .forEach(({s, age}) => {
        const at = bpPlace(s.lon, s.lat);
        if (!at) return;
        ctx.globalAlpha = Math.max(0.4, 1 - 0.6 * Math.min(1, age / fade));
        if (kind === 'pota') spotTree(ctx, at[0], at[1], k, fill); else spotDot(ctx, at[0], at[1], k, fill);
        bpSpotHits.push({x: at[0], y: at[1] - (kind === 'pota' ? 6 * k : 0), kind, s, age});
      });
  });
  ctx.globalAlpha = 1;
}

/* What the map says at a station's own spot: the same number the color and
   the lines there are drawn from, in the way the switch is set (one way, or
   the round trip), for the power and the mode on the panel. It is the
   model's score, not a chance anybody measured, and the line says whose
   number it is. The zoomed window's finer grid is read where it covers the
   spot, as the drawing does. Nothing on the bands that have spots alone. */
function bpSpotReach(s) {
  const d = bpReachFor;
  if (!d || d.spots_only || !d.cells || !isFinite(s.lat) || !isFinite(s.lon)) return '';
  const fine = bpView.refined && bpView.refined.band === bpView.band ? bpView.refined : null;
  const v = Math.round((fine && inWindow(fine, s.lat, s.lon)) ? reachAt(fine, s.lat, s.lon) : reachAt(d, s.lat, s.lon));
  const words = v >= 80 ? 'about as good as the model gets' : v >= 60 ? 'good' : v >= 35 ? 'fair'
    : v >= 20 ? 'poor' : 'all but shut';
  const how = bpReachMode() === 'round' ? 'the round trip' : 'one way';
  const emission = EMISSIONS[d.emission] || 'SSB';
  let line = 'The map there, ' + how + ', at ' + (d.watts || 0) + ' W of ' + emission + ': <b>' + v +
    '</b> of 100, ' + words + '.';
  /* A CW station rated as SSB is rated about 14 dB short; say so, rather
     than leave a park on CW looking shut because the panel says SSB. */
  const theirs = String(s.mode || '').toLowerCase();
  if (EMISSIONS[theirs] && theirs !== d.emission) {
    line += ' They are on ' + EMISSIONS[theirs] + '; set the map’s mode to ' + EMISSIONS[theirs] + ' to rate them as they are.';
  }
  return '<br><span class="tiny">' + line + '</span>';
}

function bpSpotTipHTML(h) {
  const s = h.s, freq = s.mhz ? s.mhz.toFixed(3) + ' MHz' : '', ago = spotAgoText(h.age);
  if (h.kind === 'pota') {
    return '<b>' + escapeHTML(s.call) + '</b> is on the air from <b>' + escapeHTML(s.ref) + '</b>' +
      (s.name ? ' &mdash; ' + escapeHTML(s.name) : '') + '<br>' + escapeHTML([freq, s.mode].filter(Boolean).join(' ')) +
      ', spotted ' + ago + '. A park on the air is a contact waiting: give them a call.' + bpSpotReach(s) +
      '<br><span class="tiny muted">Press the tree for the park’s card.</span>';
  }
  return '<b>' + escapeHTML(s.call) + '</b> (' + escapeHTML(s.grid) + ') heard here at ' +
    (s.snr > 0 ? '+' : '') + s.snr + ' dB' + (freq ? ' on ' + escapeHTML(freq) : '') + (s.mode ? ' ' + escapeHTML(s.mode) : '') +
    ', ' + ago + '.' + bpSpotReach(s);
}

/* The spot nearest a point on the screen, within a fingertip of it, or null.
   `kind` keeps it to the trees when only a park will do. */
function bpSpotAt(clientX, clientY, kind) {
  const canvas = document.getElementById('bp-reach-map');
  if (!canvas || !bpSpotHits.length) return null;
  const r = canvas.getBoundingClientRect(), k = canvas.width / r.width;
  const x = (clientX - r.left) * k, y = (clientY - r.top) * k;
  let best = null, bestD = 11 * k;
  bpSpotHits.forEach(h => {
    if (kind && h.kind !== kind) return;
    const d = Math.hypot(h.x - x, h.y - y);
    if (d < bestD) { best = h; bestD = d; }
  });
  return best;
}

/* A tree pressed: the park's card under the map, the one the POTA / SOTA page
   shows for a place picked there. Reading it asks the program for the park's
   record, which is what picking a park has always done. True when the press
   was on a tree, so the map does not also take it as half a double-tap. */
function bpSpotPress(e) {
  const hit = bpSpotAt(e.clientX, e.clientY, 'pota');
  if (!hit || !hit.s.ref) return false;
  const box = document.getElementById('bp-park'), card = document.getElementById('bp-park-card');
  if (!box || !card) return false;
  const ref = hit.s.ref;
  box.hidden = false;
  box.dataset.ref = ref;
  parkArrive(box, false);           // a tree is always a park
  card.innerHTML = '<p class="small muted">Reading ' + escapeHTML(ref) + '&hellip;</p>';
  box.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  api('/api/reference?ref=' + encodeURIComponent(ref))
    .then(r => { if (box.dataset.ref === ref) parkCard(r, card, {activator: hit.s.call}); })
    .catch(() => {
      if (box.dataset.ref === ref) card.innerHTML = '<p class="small muted">Could not read ' + escapeHTML(ref) + ' - see data/elmer.log.</p>';
    });
  return true;
}

{
  const shut = document.getElementById('bp-park-shut');
  if (shut) shut.addEventListener('click', () => { document.getElementById('bp-park').hidden = true; });
}

function bpSpotHover(e) {
  const tip = document.getElementById('bp-spot-tip'), canvas = document.getElementById('bp-reach-map');
  if (!tip || !canvas) return;
  if (e.buttons || !bpSpotHits.length) { tip.hidden = true; canvas.style.cursor = 'grab'; return; }
  const r = canvas.getBoundingClientRect();
  const best = bpSpotAt(e.clientX, e.clientY);
  // A tree is something to press; the rest of the map is something to drag.
  canvas.style.cursor = best && best.kind === 'pota' ? 'pointer' : 'grab';
  if (!best) { tip.hidden = true; return; }
  tip.innerHTML = bpSpotTipHTML(best);
  tip.hidden = false;
  const left = Math.min(r.width - tip.offsetWidth - 6, Math.max(6, e.clientX - r.left + 14));
  const top = e.clientY - r.top + 14 + tip.offsetHeight > r.height ? e.clientY - r.top - tip.offsetHeight - 10 : e.clientY - r.top + 14;
  tip.style.left = left + 'px'; tip.style.top = Math.max(4, top) + 'px';
}

function bpSpotsLine() {
  const line = document.getElementById('bp-spots-line');
  if (!line || !bpSpots) return;
  const band = spotBandKey(bpSpotBand), name = bpSpotBand || 'this band';
  const parts = [];
  const pota = bpSpots.pota || {};
  if (bpSpotsOn('bp-spots-pota')) {
    const here = (pota.spots || []).filter(s => spotBandKey(s.band) === band).length;
    parts.push(pota.as_of && !pota.stale
      ? '<b>' + here + '</b> park' + (here === 1 ? '' : 's') + ' on the air on ' + escapeHTML(name) +
        ' (POTA, as of ' + escapeHTML(pota.as_of.slice(11, 16)) + ' UTC)'
      : 'POTA activators show once the feed has been sampled - every twenty minutes, when the unit has a network');
  }
  const heard = bpSpots.heard || {};
  if (bpSpotsOn('bp-spots-heard')) {
    const all = heard.spots || [], here = all.filter(s => spotBandKey(s.band) === band).length;
    let words;
    if (!heard.enabled) words = 'the WSJT-X listener is off';
    else if (heard.error) words = '<span style="color:var(--amber)">WSJT-X listener: ' + escapeHTML(heard.error) + '</span>';
    else if (!heard.last_packet) words = 'listening for WSJT-X on ' + escapeHTML(heard.where) + ' - nothing received yet; see the listener below';
    else {
      words = '<b>' + here + '</b> station' + (here === 1 ? '' : 's') + ' heard here on ' + escapeHTML(name) +
        ' in the last ' + heard.minutes + ' minutes' + (all.length > here ? ', ' + (all.length - here) + ' on other bands' : '');
      const on = (heard.dial || []).map(d => d.mhz + ' MHz ' + d.mode).join(', ');
      if (on) words += ' &middot; WSJT-X is on ' + escapeHTML(on);
      if (heard.quiet_s > 300) words += ' &middot; nothing from it for ' + Math.round(heard.quiet_s / 60) + ' min';
    }
    parts.push(words);
  }
  line.innerHTML = parts.join(' &middot; ');
}

async function bpSpotsFetch() {
  const box = document.getElementById('bp-reach');
  if (!box || box.hidden || document.visibilityState === 'hidden') return;
  try { bpSpots = await api('/api/spots'); } catch (e) { return; }
  bpSpotsDraw();
  bpSpotsLine();
  bpWsjtxFill();
}

function bpSpotsStart() {
  if (bpSpotTimer) { bpSpotsDraw(); bpSpotsLine(); return; }
  bpSpotTimer = setInterval(bpSpotsFetch, SPOT_REFRESH_MS);
  bpSpotsFetch();
  const map = document.getElementById('bp-reach-map');
  if (map) {
    map.addEventListener('pointermove', bpSpotHover);
    map.addEventListener('pointerleave', () => { const t = document.getElementById('bp-spot-tip'); if (t) t.hidden = true; });
  }
  ['bp-spots-pota', 'bp-spots-heard'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.checked = recall('bandplan.' + id, '1') !== '0';
    el.addEventListener('change', () => { remember('bandplan.' + id, el.checked ? '1' : '0'); bpSpotsDraw(); bpSpotsLine(); });
  });
  if (bpWantSpots) {
    // came here to see who is on the air: the parks on, and the map in view
    bpWantSpots = false;
    const parks = document.getElementById('bp-spots-pota');
    if (parks && !parks.checked) { parks.checked = true; remember('bandplan.bp-spots-pota', '1'); }
    const box = document.getElementById('bp-reach');
    if (box && !box.hidden) box.scrollIntoView({block: 'start'});
  }
  const save = document.getElementById('bp-wsjtx-save');
  if (save) save.addEventListener('click', bpWsjtxSave);
}

let bpWsjtxFilled = false;
function bpWsjtxFill() {
  const c = bpSpots && bpSpots.heard && bpSpots.heard.config;
  if (!c || bpWsjtxFilled) return;
  bpWsjtxFilled = true;
  document.getElementById('bp-wsjtx-on').checked = !!c.enabled;
  document.getElementById('bp-wsjtx-host').value = c.host;
  document.getElementById('bp-wsjtx-port').value = c.port;
  document.getElementById('bp-wsjtx-group').value = c.multicast || '';
}

async function bpWsjtxSave() {
  const out = document.getElementById('bp-wsjtx-out');
  out.textContent = 'opening...';
  let d;
  try {
    d = await postJSON('/api/spots/wsjtx', {
      enabled: document.getElementById('bp-wsjtx-on').checked,
      host: document.getElementById('bp-wsjtx-host').value.trim(),
      port: parseInt(document.getElementById('bp-wsjtx-port').value, 10),
      multicast: document.getElementById('bp-wsjtx-group').value.trim(),
    });
  } catch (e) {
    out.textContent = 'only from the unit itself - the listener is not changed from across the network';
    return;
  }
  out.innerHTML = d.ok ? 'set - listening on ' + escapeHTML(d.heard.where) : '<span style="color:var(--amber)">' + escapeHTML(d.error) + '</span>';
  setTimeout(bpSpotsFetch, 1500);
}

/* One way or the round trip - see propagation.reach_map. */
function bpReachMode() {
  const el = document.querySelector('input[name="bp-reach-mode"]:checked');
  return el && el.value === 'round' ? 'round' : 'oneway';
}
/* The emission - SSB, AM, FM, CW, FT8. It decides what the far end needs
   above the noise, so it decides the ground wave's reach, on 11 m the
   lawful power with it, and - since the map learned to add up a skywave
   path - how much of the sky's reach can actually be heard. The sky does
   not care what is modulated onto it; the far end's receiver does. */
const EMISSIONS = {ssb: 'SSB', am: 'AM', fm: 'FM', cw: 'CW', ft8: 'FT8'};
const CB_EMISSIONS = {am: 4, fm: 4, ssb: 12};      // 47 CFR 95.967: the watts each may run
function bpReachEmission() {
  const el = document.querySelector('input[name="bp-reach-em"]:checked');
  return el && EMISSIONS[el.value] ? el.value : 'ssb';
}
function bpSetEmission(em) {
  const r = document.querySelector('input[name="bp-reach-em"][value="' + em + '"]');
  if (r) r.checked = true;
}
/* 11 m is CB, and CB is 4 W carrier on AM or FM and 12 W PEP on SSB, with
   no CW or data. So on that band the mode is held to those three, the
   watts box is set to the ceiling for the mode and capped there, and the
   operator's own figure is kept to one side and put back on leaving. */
function bpReachLaw(band) {
  const w = document.getElementById('bp-reach-w');
  const cb = !!(band && band.personal === 'CB');
  document.querySelectorAll('input[name="bp-reach-em"]').forEach(r => { r.disabled = cb && !(r.value in CB_EMISSIONS); });
  if (cb) {
    let em = bpReachEmission();
    if (!(em in CB_EMISSIONS)) { em = 'am'; bpSetEmission(em); }
    const cap = CB_EMISSIONS[em];
    if (w) {
      if (!w.dataset.cb) { w.dataset.cb = '1'; w.dataset.was = w.value; }
      w.max = cap;
      if (+w.value > cap || w.dataset.cap !== String(cap)) w.value = cap;
      w.dataset.cap = String(cap);
    }
  } else if (w && w.dataset.cb) {
    w.max = 1500;
    if (w.dataset.was) w.value = w.dataset.was;
    delete w.dataset.cb; delete w.dataset.cap; delete w.dataset.was;
  }
  /* FM where the rules let the class being read transmit it - the server's
     bandplan.fm_permission, with the rule. Out of bounds, the choice stays
     on the panel, so that pressing it can say why, and is marked. */
  const fm = document.querySelector('input[name="bp-reach-em"][value="fm"]');
  const label = fm && fm.closest('label');
  if (label && band && band.fm) {
    const out = band.fm.permitted === false;
    label.classList.toggle('oob', out);
    label.title = out ? 'Out of bounds for the class shown on ' + band.name + ': ' + band.fm.why : '';
  }
}
/* The owl, where FM is out of bounds: no map for an emission the class shown
   may not transmit here, and the rule that says so, quoted. A map of how far
   it would carry is the kind of answer that invites the transmission. */
function bpReachOutOfBounds(perm, bandName) {
  const box = document.getElementById('bp-reach-oob');
  const canvas = document.getElementById('bp-reach-map');
  if (!box) return;
  box.hidden = !perm;
  if (canvas) canvas.style.opacity = perm ? '0.18' : '';
  if (!perm) return;
  ['bp-reach-gain', 'bp-reach-mode', 'bp-reach-far', 'bp-reach-laid', 'bp-reach-nvis-words'].forEach(id => {
    const el = document.getElementById(id); if (el) el.hidden = true;
  });
  // the note under the map describes a map, and there is none
  const note = document.getElementById('bp-reach-note');
  if (note) note.textContent = '';
  const rules = (perm.rules || []).filter(r => r.quote).map(r =>
    '<blockquote class="small" style="margin:.4rem 0 0 0">' + escapeHTML(r.quote) + ' <a href="' + escapeHTML(r.url) +
    '" class="tiny muted">' + escapeHTML(r.citation) + '</a></blockquote>').join('');
  box.innerHTML = '<img src="/static/owl-mind.png" alt="" class="lapse-owl">' +
    '<div><b>Out of bounds: FM on ' + escapeHTML(bandName) + ' for the class shown.</b> ' + escapeHTML(perm.why) +
    ' No map is drawn for it.' + rules + '</div>';
  document.getElementById('bp-reach-when').textContent = 'out of bounds';
}
let bpReachCache = {};
/* The operator's own antenna, for the map. The Lab remembers what was last
   designed there - kind and height - and the map opens on it, the way Make
   Contact pre-ticks the gear on the shelf; the controls on the panel change
   it for a look at another, and that choice is remembered here. Nothing is
   stored twice: the Lab's memory is read, and only the panel's own choice
   is kept by the panel. */
/* What the height means, in words, for this shape of antenna. Over a
   horizontal wire the ground's reflection makes the lobe: the height moves
   it between the zenith and DX, and the NVIS height is up or down from here,
   whichever it is. A vertical or a terminated wire sends its power low at any
   height - weak straight up is the antenna's own pattern, not the ground's -
   and no height makes either an NVIS antenna. These were a horizontal wire's
   words for every antenna, and told the owner of a 10 ft terminated vee it
   stood at "a DX height" and should "come down" to 28 ft. */
function bpHeightWords(a, g, bandName, ft, sgn) {
  const band = escapeHTML(bandName);
  if (a.shape === 'vertical' || a.shape === 'travelling') {
    const own = a.shape === 'vertical'
      ? 'A vertical sends its power low and little straight up, at any height: that is the antenna, not the ground.'
      : 'A terminated wire fires low along its length, toward the resistor, and sends little straight up at any height: that is the antenna, not the ground.';
    return own + ' No height makes it an NVIS antenna; for NVIS on ' + band + ', a horizontal wire about ' + a.nvis_ft + ' ft up.';
  }
  const reflection = g.overhead_db >= 2 ? 'The ground’s reflection is adding straight up: the county’s height.'
    : g.overhead_db <= -4 ? 'The reflection is cancelling straight up: a DX height, with a dip over the county.'
    : 'Neither adding nor cancelling much straight up.';
  if (a.nvis) {
    return reflection + ' <b>At this height on this band that is an NVIS antenna</b>, whatever the switch says - the lobe is overhead, ' +
      'and low angles are weak (' + sgn(g.low_db) + ' at 20°) but not shut: on a mode that decodes deep in the noise, far paths can still open. ' +
      (a.low_angle_ft
        ? 'About ' + a.low_angle_ft + ' ft is where the lobe leaves the zenith on ' + band + '.'
        : 'No sensible height moves the lobe off the zenith on this band.');
  }
  const to = a.nvis_ft;
  return reflection + (Math.abs(to - ft) <= 2
    ? ' For NVIS on ' + band + ' this is about the height.'
    : ' For NVIS on ' + band + ' you would ' + (to < ft ? 'come down' : 'go up') + ' to about ' + to + ' ft.');
}

function bpReachAntenna() {
  const sel = document.getElementById('bp-reach-ant'), h = document.getElementById('bp-reach-h'), w = document.getElementById('bp-reach-w');
  const hd = document.getElementById('bp-reach-hd'), gnd = document.getElementById('bp-reach-gnd');
  if (!sel) return {};
  /* A terminated wire's pattern needs its length; the Lab's, when the Lab
     last designed that kind, and the handbook's size otherwise. */
  /* The wire the Lab has on screen for this kind, kept every time its type
     or length changes there (lab.antenna.wire). The Lab's full record is
     kept only when advice is asked for, and a length typed without that
     never arrived: 50 ft in the Lab, and the map drew the handbook's 500. */
  const lab = recall('lab.antenna', null) || {};
  // The station's antenna first (elmer.js), when it is this kind; then the
  // Lab's wire record, which it replaced.
  const station = stationAntenna();
  const wire = station && station.kind === sel.value
    ? {kind: station.kind, length_ft: station.length_ft, ends_ft: station.ends_ft}
    : (recall('lab.antenna.wire', null) || {});
  const terminated = BP_WIRE_KINDS.includes(sel.value);
  // What is typed beside the antenna here comes first of all.
  const lenBox = document.getElementById('bp-reach-len'), endsBox = document.getElementById('bp-reach-ends');
  if (terminated && lenBox && +lenBox.value >= 20) { wire.kind = sel.value; wire.length_ft = +lenBox.value; }
  if (terminated && endsBox && endsBox.value !== '' && +endsBox.value >= 0) { wire.kind = sel.value; wire.ends_ft = +endsBox.value; }
  const lengthFt = !terminated ? 0
    : wire.kind === sel.value && wire.length_ft > 0 ? wire.length_ft
    : lab.kind === sel.value && lab.length_ft > 0 ? lab.length_ft : 0;
  const length = lengthFt > 0 ? String(Math.round(lengthFt)) : '';
  // where its ends are tied off, as the Lab has it: the handbook's posts otherwise
  const endsFt = terminated && wire.kind === sel.value && wire.ends_ft >= 0 ? wire.ends_ft : null;
  return {antenna: sel.value, height: h && h.value ? h.value : '30', watts: w && w.value ? w.value : '100',
          heading: hd && hd.value !== '' ? hd.value : '', ground: gnd ? gnd.value : 'average',
          emission: bpReachEmission(), length: length, ends: endsFt === null ? '' : String(endsFt),
          // the class being read: whether FM is in bounds is the class's question
          class: typeof bpClass === 'function' ? bpClass() : ''};
}
/* Which way the antenna is laid, said where the box is. A blank box is
   drawn as north rather than as all round - all round drew a Yagi or a
   terminated wire as a vertical, a beam covering everywhere - and the page
   says it was assumed. A terminated wire gets the most words, because it
   fires one way and "laid" has to mean the right end: an operator told to
   expect Europe who finds only South America should be able to tell whether
   the wire or the program is facing the wrong way. */
function bpReachLaid(d) {
  const box = document.getElementById('bp-reach-laid'), hd = document.getElementById('bp-reach-hd');
  const a = d && d.antenna;
  const directed = a && a.heading !== null && a.heading !== undefined;
  if (hd) {
    hd.style.borderColor = directed && a.heading_assumed ? 'var(--amber)' : '';
    hd.placeholder = directed && a.heading_assumed ? '0 ?' : 'laid';
  }
  if (!box) return;
  box.hidden = !directed;
  if (!directed) return;
  const h = Math.round(a.heading) % 360;
  const toward = ['north', 'northeast', 'east', 'southeast', 'south', 'southwest', 'west', 'northwest'][Math.round(h / 45) % 8];
  const terminated = a.kind === 'tefv' || a.kind === 'termsloper';
  const how = a.kind === 'vbeam'
    ? 'A V-beam fires both ways along the line that halves the V. Laid is that line toward the open end, in degrees from north; it fires that way and back past the apex alike.'
    : a.kind === 'rhombic'
    ? 'A rhombic fires one way, along its long axis toward the resistor. Laid is the bearing from the feed corner to the resistor, in degrees from north.'
    : terminated
    ? 'A terminated wire fires one way, off its resistor end. Laid is the bearing from the feed end to the resistor, in degrees from north - stand at the feed, face the resistor, and read the compass.'
    : ['phased2', 'foursquare'].includes(a.kind)
      ? 'Laid is the way the array fires, in degrees from north - switched by its feed, not turned.'
    : a.kind === 'deltaloop'
      ? 'Laid is the way the triangle runs, in degrees from north. It fires through its face, both ways, so 0 and 180 draw the same.'
    : ['yagi', 'moxon', 'hexbeam', 'quad'].includes(a.kind)
      ? 'Laid is the way the beam points, in degrees from north.'
      : 'Laid is the way the wire runs, in degrees from north. A wire fires broadside, both ways, so 0 and 180 draw the same.';
  box.innerHTML = (a.heading_assumed
    ? '<b style="color:var(--amber)">Laid toward north (0°) - assumed, because the box is empty.</b> The shape is right; the direction is a guess until you set it. ' + how
    : '<b>Laid at ' + h + '°</b>' + (terminated ? ', so it fires ' + toward + ' and the lobe on the map should point that way. If it points somewhere you did not mean, it is the wire that needs turning.' : '.') + ' ' + (terminated ? '' : how))
    + (terminated ? ' ' + bpWireWords(a.wire) : '');
}
/* Which wire the map drew, and what its length does to it. The band plan has
   no box for a terminated wire's length; it takes the Lab's, or the
   handbook's when the Lab has not said, and the two can be different
   antennas: a short one is steep and nearly all round, a long one low and
   one way, with lobes stacked above the main one and nulls between them. */
function bpWireWords(w) {
  if (!w || !w.length_ft) return '';
  const said = w.from === 'given'
    ? '<b>Drawn as ' + w.length_ft + ' ft of wire</b>, as you have it - ' + w.length_wl.toFixed(1) + ' wavelengths here.'
    : '<b>Drawn as ' + w.length_ft + ' ft of wire, the handbook’s size</b> - ' + w.length_wl.toFixed(1) +
      ' wavelengths here. Set its length beside the antenna and the map draws yours - and the Lab has it too.';
  const lobes = w.length_wl >= 2
    ? ' A terminated wire this long fires in lobes: the main one low, smaller ones above it, and nulls between them - so a ring close in, where a hop needs a steep angle, can be dark. The model draws those nulls clean; real ground, the lie of the land and a sagging wire fill them part way.'
    : w.length_wl < 1
      ? ' A terminated wire this short is less than a wavelength long, too short to build the one-way low lobe it is known for: most of it goes up, and round.'
      : '';
  return said + lobes;
}
/* What the panel keeps between visits: the choices, with the operator's
   own watts rather than the CB ceiling standing in for them. */
function bpReachRemember(extra) {
  const w = document.getElementById('bp-reach-w');
  const own = bpReachAntenna();
  if (w && w.dataset.cb && w.dataset.was) own.watts = w.dataset.was;
  remember('bandplan.reach.antenna', Object.assign(own, extra || {}));
}
function bpReachSeed() {
  const sel = document.getElementById('bp-reach-ant'), h = document.getElementById('bp-reach-h'), w = document.getElementById('bp-reach-w');
  if (!sel || sel.dataset.seeded) return;
  sel.dataset.seeded = '1';
  const own = recall('bandplan.reach.antenna', null);
  const lab = recall('lab.antenna', null) || {};
  const kind = (own && own.antenna) || (lab.kind && [...sel.options].some(o => o.value === lab.kind) ? lab.kind : '') || 'dipole';
  sel.value = [...sel.options].some(o => o.value === kind) ? kind : 'dipole';
  if (h) h.value = (own && own.height) || (lab.height_ft > 0 ? Math.round(lab.height_ft) : 30);
  if (w) w.value = (own && own.watts) || (lab.watts > 0 ? Math.round(lab.watts) : 100);
  if (own && own.emission) bpSetEmission(own.emission);
  const hd = document.getElementById('bp-reach-hd'), gnd = document.getElementById('bp-reach-gnd');
  /* Which way it is laid: the Lab's, when the Lab last turned this same
     antenna - the two must never disagree about where a beam points - and
     otherwise whatever this panel was last told. */
  const labLaid = lab.heading_kind === sel.value && lab.heading_deg >= 0;
  if (hd) hd.value = labLaid ? Math.round(lab.heading_deg)
    : (own && own.heading !== undefined) ? own.heading : (lab.heading_deg >= 0 ? Math.round(lab.heading_deg) : '');
  if (gnd && own && own.ground) gnd.value = own.ground;
  bpApplyStation();
  bpTwFields();
  /* The ground, rated rather than guessed: the soil and water surveys at the
     QTH (siteground.py), turned into the four grounds the map knows. Kept on
     the unit once rated, so it answers again without a signal. */
  const rateBtn = document.getElementById('bp-reach-gnd-rate');
  if (gnd && rateBtn && !rateBtn.dataset.wired) {
    rateBtn.dataset.wired = '1';
    rateBtn.addEventListener('click', async () => {
      rateBtn.disabled = true;
      rateBtn.textContent = 'asking the surveys...';
      try {
        const d = await (await fetch('/api/ground')).json();
        if (d.pattern && [...gnd.options].some(o => o.value === d.pattern)) {
          gnd.value = d.pattern;
          gnd.dispatchEvent(new Event('change', {bubbles: true}));
          rateBtn.textContent = 'rated: ' + (d.label || d.pattern).toLowerCase();
          rateBtn.title = (d.headline || '') + ' - more in the Lab, under Ground.';
        } else {
          rateBtn.textContent = 'rate mine';
          rateBtn.title = d.error || d.headline || 'no rating for here';
          if (typeof toast === 'function') toast('Ground not rated', d.error || d.headline || '');
        }
      } catch (e) {
        rateBtn.textContent = 'rate mine';
      } finally {
        rateBtn.disabled = false;
      }
    });
  }
  /* The NVIS switch: a low wire, and the map brought in to the one-hop
     window round the station, where NVIS lives. It is a way of asking the
     question; the answer is the critical frequency line, which says whether
     this band comes back from overhead at all. */
  const nvis = document.getElementById('bp-reach-nvis');
  if (nvis) {
    nvis.checked = !!(own && own.nvis);
    nvis.addEventListener('change', () => {
      const band = bpData && bpData.bands.find(b => b.name === bpBand);
      const extra = {nvis: nvis.checked};
      if (nvis.checked && band) {
        /* What was on the panel before the switch took it. Ticking this
           sets an inverted V a fifth of a wave up, and unticking used to
           set nothing back - so the panel kept the NVIS wire and the map
           drew the same picture either way. The whole point of the switch
           is the comparison, and there was none: a vertical and a low wire
           are 17 dB apart at the angle a hundred-kilometer hop needs, and
           the map was being asked to show that difference against itself.
           Kept in the remembered settings rather than on the element, so
           it survives a reload with the box already ticked. */
        extra.before = {antenna: sel.value, height: h ? h.value : null};
        const mhz = (band.low + band.high) / 2;
        sel.value = 'invertedv';
        if (h) h.value = Math.max(6, Math.round(0.2 * 983.571 / mhz));   // a fifth of a wavelength: where the image adds most straight up
        const qth = bpReachFor && bpReachFor.qth;
        if (qth) { bpView.zoom = 5; bpView.lat = qth.lat; bpView.lon = qth.lon; bpView.refined = null; }
      } else {
        const before = (recall('bandplan.reach.antenna', null) || {}).before;
        if (before) {
          if (before.antenna) sel.value = before.antenna;
          if (h && before.height) h.value = before.height;
        }
        extra.before = null;
      }
      bpReachRemember(extra);
      bpReachCache = {}; bpView.refined = null;
      if (band) bpReach(band);
    });
  }
  const ems = Array.from(document.querySelectorAll('input[name="bp-reach-em"]'));
  const len = document.getElementById('bp-reach-len'), endsBox = document.getElementById('bp-reach-ends');
  const cutBox = document.getElementById('bp-reach-cut');
  [sel, h, w, hd, gnd, len, endsBox, cutBox].concat(ems).forEach(el => el && el.addEventListener('change', () => {
    const band = bpData && bpData.bands.find(b => b.name === bpBand);
    if (el.name === 'bp-reach-em') bpReachLaw(band);    // a new mode on CB moves the ceiling
    if (el === sel) {
      // A new antenna: the length and ends were the old one's.
      if (len) len.value = '';
      if (endsBox) endsBox.value = '';
      bpTwFields();
    }
    if ([sel, h, hd, gnd, len, endsBox, cutBox].includes(el)) bpToStation();
    bpReachRemember();
    bpReachCache = {}; bpView.refined = null;
    if (band) bpReach(band);
  }));
}
/* The station's antenna (elmer.js), both ways. Chosen here, it is the Lab's
   and the analyzer's too; chosen there, it is this map's. The NVIS switch's
   stand-in wire is a what-if and is not written - only a choice made here. */
/* "Set up an antenna for this" takes the antenna on this page to the Lab.
   The shared station antenna was written only when a control here was
   changed, so an antenna this page had seeded or remembered never reached
   the Lab, and one chosen since in the Lab or on the analyzer was shown
   there instead. So the press writes what is on screen first, and the link
   carries the kind, height and power as well, for a browser that keeps
   nothing between pages. With no antenna chosen here the Lab suggests one,
   as before. */
document.addEventListener('click', e => {
  const link = e.target.closest('a.bp-to-lab');
  if (!link) return;
  const sel = document.getElementById('bp-reach-ant');
  if (!sel || sel.value === 'none' || !sel.value) return;
  bpToStation();
  const url = new URL(link.href, location.href);
  url.searchParams.set('kind', sel.value);
  const h = document.getElementById('bp-reach-h'), w = document.getElementById('bp-reach-w');
  if (h && +h.value > 0) url.searchParams.set('h', h.value);
  if (w && +w.value > 0) url.searchParams.set('pw', w.dataset.cb && w.dataset.was ? w.dataset.was : w.value);
  link.href = url.pathname + url.search + url.hash;
});

function bpToStation() {
  const sel = document.getElementById('bp-reach-ant');
  if (!sel || sel.value === 'none') return;
  const h = document.getElementById('bp-reach-h'), hd = document.getElementById('bp-reach-hd');
  const gnd = document.getElementById('bp-reach-gnd');
  const terminated = BP_WIRE_KINDS.includes(sel.value);
  const len = document.getElementById('bp-reach-len'), ends = document.getElementById('bp-reach-ends');
  setStationAntenna({kind: sel.value,
                     height_ft: h && +h.value > 0 ? +h.value : undefined,
                     heading_deg: hd && hd.value !== '' ? +hd.value : undefined,
                     ground: gnd ? gnd.value : undefined,
                     length_ft: terminated && len && +len.value >= 20 ? +len.value : undefined,
                     ends_ft: terminated && ends && ends.value !== '' ? +ends.value : undefined,
                     cut_mhz: (() => { const c = document.getElementById('bp-reach-cut');
                                       return c && c.value ? +c.value : undefined; })()}, 'bandplan');
}
/* The wires whose length is the operator's: the terminated ones, and the V
   and the rhombic, whose legs are. */
const BP_WIRE_KINDS = ['tefv', 'termsloper', 'vbeam', 'rhombic'];
/* The length and ends boxes, shown for those wires only; a V's and a
   rhombic's length is a leg's, and they have no ends to tie off. */
function bpTwFields() {
  const sel = document.getElementById('bp-reach-ant'), box = document.getElementById('bp-reach-tw');
  if (!sel || !box) return;
  box.hidden = !BP_WIRE_KINDS.includes(sel.value);
  box.style.display = box.hidden ? 'none' : 'inline-flex';
  const legs = sel.value === 'vbeam' || sel.value === 'rhombic';
  const words = document.getElementById('bp-reach-len-words');
  if (words) words.textContent = legs ? 'ft each leg' : 'ft of wire';
  const ends = document.getElementById('bp-reach-ends-wrap');
  if (ends) ends.style.display = legs ? 'none' : 'inline-flex';
}
function bpApplyStation() {
  const st = stationAntenna();
  const nvis = document.getElementById('bp-reach-nvis');
  if (!st || (nvis && nvis.checked)) return false;
  const sel = document.getElementById('bp-reach-ant'), h = document.getElementById('bp-reach-h');
  const hd = document.getElementById('bp-reach-hd'), gnd = document.getElementById('bp-reach-gnd');
  if (!sel || ![...sel.options].some(o => o.value === st.kind)) return false;
  sel.value = st.kind;
  if (h && st.height_ft > 0) h.value = Math.round(st.height_ft);
  if (hd) hd.value = st.heading_deg >= 0 ? Math.round(st.heading_deg) : '';
  if (gnd && st.ground && [...gnd.options].some(o => o.value === st.ground)) gnd.value = st.ground;
  const len = document.getElementById('bp-reach-len'), ends = document.getElementById('bp-reach-ends');
  if (len) len.value = st.length_ft > 0 ? Math.round(st.length_ft) : '';
  if (ends) ends.value = st.ends_ft >= 0 ? st.ends_ft : '';
  const cut = document.getElementById('bp-reach-cut');
  if (cut) {
    const want = st.cut_mhz > 0 ? [...cut.options].find(o => o.value && Math.abs(+o.value - st.cut_mhz) < 0.01) : null;
    cut.value = want ? want.value : '';
  }
  bpTwFields();
  return true;
}
/* Changed in the Lab in another window of this browser: follow it. */
document.addEventListener('station-antenna', () => {
  if (!bpApplyStation()) return;
  bpReachRemember();
  bpReachCache = {}; bpView.refined = null;
  const band = bpData && bpData.bands.find(b => b.name === bpBand);
  if (band) bpReach(band);
});
/* 6 m and 2 m get the map with no forecast on it. What carries them past
   line of sight - sporadic E, meteor scatter, ducting, aurora - is local,
   short-lived and not in the model, so the server sends an empty grid, the
   sun and the QTH, and the map is the ground, the night and the spots: the
   stations actually being heard and the parks actually on the air, which on
   these bands are the only evidence an opening is there. The controls that
   only shape a forecast are put away while it shows. */
const SPOTS_ONLY_BANDS = ['6m', '2m'];
const SPOTS_ONLY_WORDS = {
  '6m': '6 m has no forecast here: past line of sight it opens by sporadic E, meteor scatter and, ' +
        'near the top of the sun\'s cycle, the F layer - local, short-lived openings no solar number predicts. The spots ' +
        'are the evidence. Stations your WSJT-X decodes, and parks on the air, where they are right now: a cluster of ' +
        'them several hundred to about 1,400 miles off is sporadic E open in that direction, and worth a call while it lasts.',
  '2m': '2 m has no forecast here: past line of sight it is carried by tropospheric ducting, now and then sporadic E, ' +
        'meteor scatter and aurora, none of which the model predicts. The spots show what is getting through right ' +
        'now; most 2 m contacts are line of sight, or through a repeater.',
};

function bpReachForecastShown(on) {
  const row = document.getElementById('bp-reach-proj');
  const controls = row ? row.closest('.row') : null;
  if (controls) {
    [...controls.children].forEach(el => {
      const keep = el.classList.contains('bp-pair') || el.id === 'bp-reach-reset';
      if (!keep) el.style.display = on ? '' : 'none';
    });
  }
  const ramp = document.querySelector('#bp-reach .bp-reach-ramp');
  if (ramp && ramp.parentElement) ramp.parentElement.style.display = on ? '' : 'none';
  if (!on) {
    ['bp-reach-gain', 'bp-reach-mode', 'bp-reach-far', 'bp-reach-laid', 'bp-reach-nvis-words'].forEach(id => {
      const el = document.getElementById(id); if (el) el.hidden = true;
    });
  }
  const words = document.getElementById('bp-reach-spotsonly');
  if (words) words.hidden = on;
  const a = document.getElementById('bp-reach-title-a'), b = document.getElementById('bp-reach-title-b');
  if (a) a.textContent = on ? 'Where' : 'Who is on';
  let from = 'reaches from here, now';
  if (bpAt) {
    const t = bpWhen ? new Date(bpWhen.replace(/Z$/, '') + 'Z') : null;
    from = 'reaches from ' + bpAt + (t && !isNaN(t) ? ', ' + t.toLocaleString([], {weekday: 'short', hour: 'numeric', minute: '2-digit'}) : ', now');
  }
  if (b) b.textContent = on ? from : 'now - heard here and spotted';
  const center = document.getElementById('bp-reach-center');
  if (center && bpAt) center.textContent = 'centered on ' + bpAt;
}

async function bpReachSpotsOnly(band) {
  const name = band.name.replace(/\s+/g, ''), key = name + '|spots';
  document.getElementById('bp-reach-band').innerHTML = bandTag(band.name);
  reachPaint(band.name);
  bpReachOutOfBounds(null, band.name);
  const words = document.getElementById('bp-reach-spotsonly');
  if (words) words.textContent = SPOTS_ONLY_WORDS[name] || '';
  const note = document.getElementById('bp-reach-note');
  let d = bpReachCache[key];
  if (!d) {
    document.getElementById('bp-reach-when').textContent = '';
    try {
      d = await (await fetch('/api/bandplan/reach?band=' + encodeURIComponent(name), {cache: 'no-store'})).json();
    } catch (e) {
      if (note) note.textContent = 'no map just now';
      return;
    }
    if (!d.ok) { if (note) note.textContent = d.error || 'no map just now'; return; }
    bpReachCache[key] = d;
  }
  if (bpBand !== band.name) return;              // the band moved on while this was fetched
  if (note) note.textContent = '';
  const fresh = bpView.band !== key;
  bpReachFor = d;
  bpView.band = key;
  bpView.refined = null;
  if (fresh && bpView.zoom <= 1.001) bpView.lon = d.qth ? d.qth.lon : 0;
  bpSpotBand = band.name;
  bpReachBind();
  bpReachDraw(false);
  bpSpotsStart();
  document.getElementById('bp-reach-when').textContent = 'no forecast on this band - the spots are the evidence';
}

async function bpReach(band) {
  const box = document.getElementById('bp-reach');
  if (!box) return;
  bpReachSeed();
  bpReachLaw(band);
  const mode = bpReachMode();
  const ant = bpReachAntenna();
  const key = band.name.replace(/\s+/g, '') + '|' + mode + '|' + ant.antenna + '|' + ant.height + '|' + ant.watts + '|' + ant.emission;
  const hf = band.high <= 30;
  const spotsOnly = !hf && SPOTS_ONLY_BANDS.includes(band.name.replace(/\s+/g, ''));
  box.hidden = !hf && !spotsOnly;
  bpReachForecastShown(hf);
  if (spotsOnly) { bpReachSpotsOnly(band); return; }
  if (!hf) return;
  document.getElementById('bp-reach-band').innerHTML = bandTag(band.name);
  reachPaint(band.name);
  /* FM out of bounds for the class shown: the owl, and no map. The last map
     is cleared rather than left under it, and a zoom does not redraw it. */
  const oob = ant.emission === 'fm' && band.fm && band.fm.permitted === false ? band.fm : null;
  bpReachOutOfBounds(oob, band.name);
  const clear = () => {
    bpReachFor = null; bpView.refined = null;
    const c = document.getElementById('bp-reach-map');
    if (c) c.getContext('2d').clearRect(0, 0, c.width, c.height);
  };
  if (oob) { clear(); return; }
  let d = bpReachCache[key];
  if (!d) {
    document.getElementById('bp-reach-when').textContent = 'working it out…';
    try {
      const r = await fetch('/api/bandplan/reach?' + new URLSearchParams(Object.assign({band: band.name.replace(/\s+/g, ''), mode: mode}, ant, bpReachFrom())), {cache: 'no-store'});
      d = await r.json();
    } catch (e) {
      document.getElementById('bp-reach-when').textContent = '';
      document.getElementById('bp-reach-note').textContent = 'no map just now';
      return;
    }
    // The server's own word on the rule - a page older than the rule, say.
    if (d.out_of_bounds) { bpReachOutOfBounds(d.out_of_bounds, d.band || band.name); clear(); return; }
    if (!d.ok) { document.getElementById('bp-reach-note').textContent = d.error || 'no map just now'; return; }
    bpReachCache[key] = d;
  }
  if (bpBand !== band.name || bpReachMode() !== mode) return;   // the band or the mode moved on while this was fetched
  const fresh = bpView.band !== key;
  bpReachFor = d;
  bpView.band = key;
  if (fresh) {
    /* a new band keeps the viewport the hand set, but its detail is its own */
    bpView.refined = null;
    if (bpView.zoom <= 1.001) bpView.lon = d.qth ? d.qth.lon : 0;
  }
  bpSpotBand = band.name;
  bpReachBind();
  bpReachDraw(false);
  bpSpotsStart();
  if (bpView.zoom >= 1.8) bpRefine();
  document.getElementById('bp-reach-when').textContent = 'at ' + hourLabel(d.at) + ':00' +
    (d.muf_here ? ' · MUF(3000) here ' + d.muf_here + ' MHz' : '') +
    (d.fof2_here ? ' · foF2 ' + d.fof2_here + ' MHz' : '') + (d.muf_source ? ' (' + d.muf_source + ')' : '');
  /* The switch reports what the antenna is, rather than what was last
     asked for. NVIS is not a mode anybody selects: an inverted V at 35 feet
     is an eighth of a wave up on 80 m and has its whole lobe overhead, and
     the same wire is a wavelength up on 10 m and works DX. So the box
     follows the height and the band, and if it ticks itself back on after
     being turned off, that is the answer - the line below names the height
     that would change it. */
  const nvisBox = document.getElementById('bp-reach-nvis');
  if (nvisBox && d.antenna) nvisBox.checked = !!d.antenna.nvis;
  /* The far end of a round trip: what the other station needs to answer -
     the gear, and in the US the license. Shown for the contact, not for the
     one-way path, because it is about the reply. */
  /* The critical frequency over the station decides NVIS, and the line says
     so whenever the antenna is a low one or the switch is on - a hole in the
     near zone is the sky's doing, not the antenna's, and it should not have
     to be guessed at. */
  const nvisWords = document.getElementById('bp-reach-nvis-words');
  if (nvisWords) {
    const low = d.antenna && d.antenna.height_wl <= 0.2;
    const on = (document.getElementById('bp-reach-nvis') || {}).checked;
    nvisWords.hidden = !(d.nvis && (low || on));
    if (d.nvis) nvisWords.innerHTML = '<b>NVIS ' + (d.nvis.open ? 'open' : 'shut') + ' on ' + escapeHTML(band.name) + ':</b> ' + escapeHTML(d.nvis.words) + '.';
  }
  /* The height's effect in numbers. The map's colors saturate over much of
     the near zone, so a wire raised from a quarter wave to a half looks the
     same shade while the model has moved it eleven decibels overhead; this
     line says so, against a dipole in free space, at three angles. */
  const gainLine = document.getElementById('bp-reach-gain');
  if (gainLine) {
    const g = d.antenna && d.antenna.gain;
    gainLine.hidden = !g;
    if (g) {
      const sgn = x => (x >= 0 ? '+' : '\u2212') + Math.abs(x).toFixed(1) + ' dB';
      const ft = Math.round(d.antenna.height_ft || 0);
      gainLine.innerHTML = '<b>This antenna at ' + ft + ' ft is ' + (g.height_wl || 0).toFixed(2) + ' of a wavelength up on ' + escapeHTML(band.name) + ':</b> ' +
        sgn(g.overhead_db) + ' straight up, ' + sgn(g.steep_db) + ' at 45\u00b0, ' + sgn(g.low_db) + ' at 20\u00b0, against a dipole in free space; ' +
        'its best angle is ' + g.best_deg + '\u00b0 at ' + sgn(g.best_db) + '. ' + bpHeightWords(d.antenna, g, band.name, ft, sgn);
    }
  }
  /* Why the modes draw such different pictures. The map showed the effect
     and never said where it came from: one watt of FT8 draws what a hundred
     watts of SSB draws, which reads as a fault until somebody knows FT8
     decodes twenty-eight decibels below where SSB is readable. The figure
     was already on the page, in the mode selector's hover text, which is
     invisible on a touchscreen and unread on any. */
  const modeLine = document.getElementById('bp-reach-mode');
  if (modeLine) {
    const md = d.emission_depth;
    modeLine.hidden = !md;
    if (md) {
      const name = String(md.mode || '').toUpperCase();
      const equal = (d.watts || 0) * md.times;
      /* Whole numbers once they are big enough for a fraction to be noise:
         "631x" and not "631.0x", but "0.3 W" and not "0 W". */
      const round1 = x => x >= 10 ? Math.round(x).toLocaleString() : x.toFixed(1);
      const asWatts = round1(equal);
      const asTimes = round1(md.times);
      /* What the mode itself asks for, in the two numbers the comparison is
         made of: the slot it is copied in and how far above the noise it
         has to sit there. */
      const asks = escapeHTML(name) + ' is copied in ' + (md.bandwidth_hz >= 1000
          ? (md.bandwidth_hz / 1000).toFixed(1).replace(/\.0$/, '') + ' kHz'
          : md.bandwidth_hz + ' Hz')
        + ' and needs to sit ' + (md.snr_db >= 0 ? md.snr_db + ' dB above' : Math.abs(md.snr_db) + ' dB below')
        + ' the noise there';
      let s;
      if (md.vs_ssb_db > 0.5) {
        s = '<b>' + escapeHTML(name) + ' hears ' + md.vs_ssb_db.toFixed(1) + ' dB deeper than SSB</b> - '
          + asTimes + 'x in power. The ' + (d.watts || 0) + ' W on the panel reaches like '
          + asWatts + ' W of SSB would'
          + (equal > md.legal_watts ? ', which is past the legal limit - a mode can buy what an amplifier may not.' : '.');
      } else if (md.vs_ssb_db < -0.5) {
        s = '<b>' + escapeHTML(name) + ' needs ' + Math.abs(md.vs_ssb_db).toFixed(1) + ' dB more than SSB</b> - '
          + 'it is copied in a wider slot. The ' + (d.watts || 0) + ' W on the panel reaches like '
          + asWatts + ' W of SSB would.';
      } else {
        /* The default view, and the one most people will never change. Say
           what it is a picture of before saying what the others would be. */
        s = '<b>This map is a phone signal.</b> ' + asks
          + ', and that is what the colors are worked out from.';
      }
      const alts = Object.keys(md.others || {}).map(k =>
        k.toUpperCase() + ' hears ' + md.others[k].db.toFixed(1) + ' dB deeper ('
        + md.others[k].times.toLocaleString() + 'x the power)');
      if (alts.length) {
        s += ' The other modes are copied in different widths and need different margins: '
          + alts.join(', ') + '. Press one and the map is worked out again for it.'
          + ' The same gap on every band - it is the mode’s own, and does not move with frequency.';
      }
      /* FM over the sky: what the fade allowance is for, and why a 10 m FM
         signal can reach farther than a broadcast station without the map
         having lost its mind. */
      if (md.sky_fade_db > 0) {
        s += ' <b>Over the sky, FM needs ' + md.sky_fade_db.toFixed(1) + ' dB more.</b> The sky fades, and FM drops out'
          + ' all at once below its threshold where SSB only gets weaker, so the map rates FM to stay above it '
          + Math.round((md.fade_availability || 0.9) * 100) + '% of the time. In an opening, 10 m FM still carries'
          + ' across a continent - farther than a broadcast FM station, which is on VHF, where nothing comes back'
          + ' from the sky and the horizon is the edge - but it comes and goes where SSB would hold.';
      }
      /* FM where it is in bounds: the rule that shapes it, quoted, and - a
         different matter - whether anybody operates it here. Narrow FM is
         legal on 20 m for a General, and nobody there is listening for it. */
      if (md.mode === 'fm' && band.fm && band.fm.permitted) {
        const narrow = (band.fm.rules || []).find(r => r.quote);
        s += ' ' + escapeHTML(band.fm.why)
          + (narrow ? ' <span class="muted">' + escapeHTML(narrow.quote) + ' <a class="tiny muted" href="' + escapeHTML(narrow.url) + '">'
                      + escapeHTML(narrow.citation) + '</a></span>' : '')
          + (band.fm_used === false ? ' <b>Legal here, and not used:</b> the band plan has no FM activity on '
             + escapeHTML(band.name) + ', so few will be listening for it.' : '');
      }
      modeLine.innerHTML = s;
    }
  }
  const far = document.getElementById('bp-reach-far');
  if (far) {
    const fe = d.far_end;
    far.hidden = !(mode === 'round' && fe);
    if (fe) far.innerHTML = '<b>At the far end</b>, to answer: ' + escapeHTML(fe.equipment) + '; ' + escapeHTML(fe.license_words) + '; ' + escapeHTML(fe.abroad) + '.';
  }
  bpReachLaid(d);
  const antWords = d.antenna
    ? 'Weighted for ' + escapeHTML((document.querySelector('#bp-reach-ant option:checked') || {}).textContent || d.antenna.kind) + ' ' + Math.round(d.antenna.height_ft || 0) + ' ft up - ' + (d.antenna.height_wl || 0).toFixed(2) + ' of a wavelength - over ' + escapeHTML((document.querySelector('#bp-reach-gnd option:checked') || {}).textContent || 'average ground') + (d.antenna.heading !== null && d.antenna.heading !== undefined ? ', laid at ' + Math.round(d.antenna.heading) + '°' + (d.antenna.heading_assumed ? ' (assumed - the laid box is empty)' : '') : ', the same all round') + ': each path by the angle its first hop leaves at, the ground\'s reflection at that angle, and what the antenna puts that way. Real terrain still moves the lobes. '
    : 'The sky alone, every takeoff angle served equally, which no antenna does - pick yours above. ';
  /* A duck's measured loss, charged as power: the map's watts are what it
     radiates, and the radio's are said beside them. */
  const lossWords = d.antenna_loss_db
    ? 'A rubber duck radiates about ' + d.antenna_loss_db + ' dB less than a quarter-wave whip would from the same radio (G4ILO, measured on 2 m), so the map is drawn at ' +
      d.watts + ' W of the ' + d.watts_in + ' W the radio makes; a stubby gives up about 8 dB. '
    : '';
  /* The long way round: a path does not stop at the edge of the map or at
     the far side of the world, and where going the other way is the better
     path, the map is lit by it and says so. */
  const longWords = d.long_cells
    ? d.long_cells + (d.long_cells === 1 ? ' place on this map is' : ' places on this map are') +
      ' reached better the long way round - leaving on the opposite bearing and carrying on past the far side of the world. '
    : '';
  document.getElementById('bp-reach-note').textContent = longWords + antWords + lossWords +
    'A model, and labelled as one: one sonde’s reading anchoring a modelled sky, read at the midpoint of each path - the sun’s angle there, not here. ' +
    'It knows the geometry - inside the skip, one hop out to ' + d.one_hop_km + ' km, several past it, each hop paid for, the edges soft the way the layer is - and nothing of the far end’s antenna. ' +
    'Each cell is rated against its own hop’s ceiling, from the layer’s shape' + (d.nvis && d.nvis.m3000_of_layer ? ' (M(3000) ' + d.nvis.m3000_of_layer + ')' : '') + ': straight up the ceiling is the critical frequency itself, and a near hop crosses the D layer once and nearly straight, so the county is rated as the county and not as a long path. ' +
    'Ground wave to about ' + d.ground_km + ' km on ' + (EMISSIONS[d.emission] || 'SSB') + ' at ' + d.watts + ' W' + (d.emission === 'am' ? ' carrier' : '') +
    (d.watts_cap ? ' - the lawful ceiling on this band, whatever the box says (47 CFR 95.967)' : '') +
    '; the mode and the watts decide that and nothing else here. Drag to look round; the wheel, a pinch or a double tap to zoom in, and the model is asked again for that window in finer detail. What it is right about is the shape.';
}

function conditionBar(band, given) {
  /* Above about 30 MHz there is usually no F layer return and so no daily
     curve worth drawing - but "usually" is not "never", and 6m is the band
     where it matters. It is in the propagation model, the outlook returns a
     full day of hours for it, and since the critical frequency was bounded at
     what has actually been observed the modelled MUF reaches 58 MHz at solar
     maximum, which is a real 6m F2 opening. Throwing that away and printing
     only the sporadic-E note told somebody nothing on the one VHF band the
     model can speak about. So it gets both: the curve where there is one, and
     the note about what else opens it. */
  if (band.high > 30) {
    const vhf = vhfBox(band);
    const cond = conditionsFor(band);
    if (!cond || !cond.now || !(cond.hours || []).length) return vhf;
    return vhf + '<div class="condbox">' +
      '<div class="panel-title" style="margin:0">If the F layer reaches it</div>' +
      '<div class="tiny muted">Rare, and worth showing because it is the one ' +
      'band above 30 MHz where it happens: at solar maximum the critical ' +
      'frequency can climb far enough that 6m opens like an HF band. This is ' +
      'the same model the HF bands use, and on most days it will say the ' +
      'band is shut - which is the honest answer.</div>' +
      forecastStrip(cond) + '</div>';
  }
  const cond = given || conditionsFor(band);
  if (!cond || !cond.now) {
    if (bpPropAsked) return '<div class="condbox"><div class="tiny muted">Reading the band conditions&hellip;</div></div>';
    return '<div class="condbox"><div class="tiny muted">Band conditions ' +
      'unavailable &mdash; the space-weather feed could not be reached.</div></div>';
  }
  const now = cond.now;
  const st = bpProp.station;
  const where = st ? escapeHTML(st.name) + ', ' + st.km + ' km away, ' +
    st.age_minutes + ' min ago' : '';
  /* Where the MUF came from, in the words that are true of it. A reading a
     long way from the model is not thrown away and not swallowed either: it
     is pulled as far as it is allowed to go, and the line says so. */
  /* Four ways the MUF can have been arrived at, and they are not the same
     claim. Every sonde is compared against the model at its own sun angle, so
     a distant one can still correct the level here without dragging its own
     daylight along with it - but "corrected by stations a long way off" is a
     weaker thing to say than "measured next door", and the line says which. */
  const votes = st ? st.stations + ' sonde' + (st.stations === 1 ? '' : 's') : '';
  const from = bpProp.muf_source === 'measured'
    ? 'MUF from ' + votes + ', nearest ' + where
    : bpProp.muf_source === 'regional'
      ? 'MUF corrected by ' + votes + ', the nearest ' + where + ' — far ' +
        'enough that this is a regional figure rather than a local one'
      : bpProp.muf_source === 'bounded'
        ? 'MUF from ' + votes + ' (nearest ' + where + ', reading foF2 ' +
          st.measured + ' MHz), held partway back to the model, which disagrees'
        : 'MUF estimated from SFI ' + bpProp.sfi + ' — no sonde within range';
  return '<div class="condbox">' +
    '<div class="condhead">' +
      '<span class="panel-title" style="margin:0">Conditions on ' +
        bandTag(band.name) + ' now</span>' +
      '<span class="pill ' + QUALITY_CLASS(now.score) + '">' +
        escapeHTML(now.label) + ' &middot; ' + now.score + '/100</span>' +
      /* The wall chart beside ours. Agreement is worth a quiet line - it is
         a real second opinion and it confirming us is information. A
         disagreement gets said out loud and explained underneath, because a
         reader who spots the contradiction on their own and is not told why
         it exists has been given two numbers and no way to choose. */
      (cond.rating
        ? '<span class="pill ' + (now.wall && !now.wall.agree ? 'warn' : 'info') +
          '">wall chart: ' + escapeHTML(cond.rating) +
          (now.wall && !now.wall.agree ? ' \u2260 ' + escapeHTML(now.wall.ours)
                                       : ' \u2713') + '</span>'
        : '') +
    '</div>' +
    '<div class="condmeter"><i class="' + QUALITY_CLASS(now.score) +
      '" style="width:' + now.score + '%"></i></div>' +
    /* Said where the two numbers are, not in a footnote. */
    (now.wall && !now.wall.agree
      ? '<div class="small" style="color:var(--amber)">' +
        escapeHTML(now.wall.note) + '</div>'
      : '') +
    /* A score with no distance on it is the misleading part. The rating is
       against MUF(3000) - a full hop - so a band can read Good and still not
       reach the next county, which is how somebody ends up calling CQ into a
       skip zone and concluding the tool is wrong. */
    (now.skip_km === undefined ? '' :
      now.skip_km === null
        ? '<div class="small" style="color:var(--red)">Reaches nobody &mdash; ' +
          'nothing comes back at any angle just now.</div>'
        : now.reaches_local
          ? '<div class="small" style="color:var(--green)">Reaches everywhere, ' +
            'local included &mdash; this band is under the critical frequency, ' +
            'so it comes back from straight overhead.</div>'
          : '<div class="small" style="color:var(--amber)">Nothing closer than ' +
            '<b>' + awayText(now.skip_km) + '</b>. The rating ' +
            'is for a long path; inside that is a skip zone, and neither power ' +
            'nor a different antenna crosses it &mdash; the antenna decides ' +
            'what you launch, the ionosphere decides what comes back, and it ' +
            'is returning nothing steep enough to land nearer. A vertical is ' +
            'the wrong way: it launches lower, which lands further out still. ' +
            (now.fills_the_gap
              ? 'The lever that works is frequency &mdash; <b>' +
                escapeHTML(now.fills_the_gap) + '</b> is under ' + skyNow() +
                ' critical frequency and reaches them.'
              : 'Nothing on HF is under ' + skyNow() + ' critical frequency, so ' +
                'the close-in answer is ground wave, VHF or a repeater.') +
            (now.ground_wave && now.ground_wave.miles
              ? ' Ground wave covers the first <b>' + now.ground_wave.miles +
                ' miles</b> of it on this band &mdash; from a vertical, over ' +
                escapeHTML(now.ground_wave.ground_label.toLowerCase()) +
                ', at ' + now.ground_wave.watts + ' W' + (now.ground_wave.mode === 'am' ? ' carrier' : '') +
                ' on ' + escapeHTML(now.ground_wave.mode_label || 'SSB') + '. A horizontal antenna has almost none.'
              : '') +
            '</div>') +
    '<div class="small condmode"><b>' + escapeHTML(now.modes) + '</b></div>' +
    '<div class="tiny muted">' + escapeHTML(now.why) + '. ' + from +
      '; K index ' + bpProp.k_index + '.</div>' +
    '<div class="panel-title mt" style="margin-bottom:.3rem">The next 24 hours</div>' +
    forecastStrip(cond) +
    '<div class="tiny muted fcnote">A model, not a prediction service: sun ' +
      'angle, MUF and the state of the field, with today\'s flux held where it ' +
      'is. It knows nothing about your antenna or the far end.</div>' +
    '</div>';
}

function segMiddle(a) {
  return a.high > a.low ? (a.low + a.high) / 2 : a.low;
}

/* The intention to carry across, read from what the segment is for. */

function segCardHTML(a, band, forPick) {
  const cond = conditionsFor(band);
  const you = a.you || {state: 'no'};
  const range = a.high > a.low ? a.low + '–' + a.high : String(a.low);
  const rate = cond && cond.now
    ? '<div class="small"><span class="pill ' + QUALITY_CLASS(cond.now.score) +
      '">' + escapeHTML(cond.now.label) + ' · ' + cond.now.score + '/100</span> ' +
      'on ' + bandTag(band.name) + ' right now</div>' +
      '<div class="tiny">' + escapeHTML(cond.now.modes) + '</div>' +
      '<div class="tiny muted">MUF about ' + (bpProp.muf || '?') + ' MHz · ' +
      'SFI ' + bpProp.sfi + ' · K ' + bpProp.k_index + '</div>'
    : '<div class="tiny muted">Band conditions unavailable.</div>';
  const mark = you.state === 'yes' ? '<span class="pill good">yours</span>'
    : you.state === 'part' ? '<span class="pill warn">' + you.low + '–' + you.high + '</span>'
    : '<span class="pill bad">not yours</span>';
  return '<div class="seg-card-head"><b>' + escapeHTML(a.label) + '</b> ' + mark +
      '<span class="tiny mono muted">' + range + ' MHz</span></div>' +
    rate +
    (you.note ? '<div class="tiny" style="color:var(--amber);margin-top:.3rem">' +
      escapeHTML(you.note) + '</div>' : '') +
    (forPick
      ? '<div class="row" style="gap:.5rem;margin-top:.6rem">' +
          /* No use= here on purpose. Deciding what a frequency is for by
             looking at the band is how 2 m SSB came out as "you want FM
             repeaters": the band plan already knows, and antenna_advice
             reads it. Send the frequency and let it answer. */
          /* The class goes with it. This page has its own selector and
             every figure on it is drawn for whatever that says - so somebody
             reading the Extra plan and clicking through was being answered
             against whatever their profile happened to hold, which is a
             different question from the one they were looking at. */
          /* No kind= either. It carried the segment's activity - phone,
             CW, calling - which the Lab read as an antenna, found was not
             the one chosen on the map, and so suggested one in its place:
             the antenna picked here never arrived. The Lab reads the
             station's antenna for itself. */
          '<a class="btn sm primary bp-to-lab" href="/lab?f=' + segMiddle(a).toFixed(3) +
            '&class=' + encodeURIComponent(bpClass()) +
            '#ant">Set up an antenna for this →</a>' +
          '<a class="btn sm ghost" href="/propagation">Full conditions</a>' +
          '<button class="btn sm ghost" id="bp-unpick">close</button>' +
        '</div>'
      : '<div class="tiny muted" style="margin-top:.4rem">Click for what to put ' +
        'up for it.</div>');
}

function bindSegments(band) {
  const bar = document.querySelector('#bp-out .bandbar');
  const hover = document.getElementById('bp-hover');
  const picked = document.getElementById('bp-picked');
  if (!bar || !hover) return;
  picked.innerHTML = '';

  bar.querySelectorAll('.seg[data-seg]').forEach(el => {
    const a = band.activity[+el.dataset.seg];
    if (!a) return;
    el.addEventListener('mouseenter', e => {
      hover.innerHTML = segCardHTML(a, band, false);
      hover.hidden = false;
      place(e);
    });
    const place = e => {
      const box = bar.getBoundingClientRect();
      hover.style.left = Math.min(Math.max(e.clientX - 135, 8),
                                  window.innerWidth - 278) + 'px';
      hover.style.top = (box.bottom + 8) + 'px';
    };
    el.addEventListener('mousemove', place);
    el.addEventListener('mouseleave', () => { hover.hidden = true; });
    el.addEventListener('click', () => {
      hover.hidden = true;
      picked.innerHTML = '<div class="panel tight mt seg-picked">' +
        segCardHTML(a, band, true) + '</div>';
      const shut = document.getElementById('bp-unpick');
      if (shut) shut.addEventListener('click', () => { picked.innerHTML = ''; });
      picked.scrollIntoView({behavior: 'smooth', block: 'nearest'});
    });
  });
}


/* ------------------------------------------- is it worth the effort? */
/* Four licenses, two rows of spectrum, and the width of it each may key
   up - stacked by the most a segment lets you do there. A horizontal bar
   a class, not a pie a class: the four are read against each other along
   one scale, and the megahertz are printed, because a pie hides the
   magnitude that is the whole argument. HF and VHF/UHF are separate bars
   because a Technician already holds nearly every VHF/UHF hertz; it is
   the General step that opens HF, where the world is. */
/* The same color for a mode as the band bar above uses - phone green, CW
   blue, data violet, image amber - because a reader who has just learned
   the bar's key should not have to learn a second one three inches down. */
const WORTH_COLOR = {phone: KIND_COLOR.phone || '#3fb950', cw: KIND_COLOR.cw || '#58a6ff',
                      data: KIND_COLOR.digital || '#bc8cff', image: KIND_COLOR.image || '#ffb454'};
const WORTH_NAME = {phone: 'phone', cw: 'CW', data: 'data', image: 'image'};

function worthBar(row, total, colors) {
  const W = 420, H = 18, gap = 2;
  const parts = [];
  let x = 0;
  const px = mhz => Math.max(0, mhz / total * W);
  const emissions = ['phone', 'image', 'data', 'cw'];
  emissions.forEach(k => {
    const mhz = (row.by || {})[k] || 0;
    if (!mhz) return;
    const w = px(mhz);
    parts.push(`<rect x="${x.toFixed(1)}" y="0" width="${Math.max(1, w - gap).toFixed(1)}" height="${H}" rx="2" fill="${colors[k]}"><title>${WORTH_NAME[k]}: ${mhz.toFixed(3)} MHz</title></rect>`);
    x += w;
  });
  (row.personal || []).forEach(p => {
    const w = px(p.mhz);
    parts.push(`<rect x="${x.toFixed(1)}" y="0" width="${Math.max(1.5, w - gap).toFixed(1)}" height="${H}" rx="2" fill="${colors.phone}"><title>${escapeHTML(p.label)}: ${p.mhz.toFixed(3)} MHz - voice, license-free</title></rect>`);
    x += Math.max(2, w);
  });
  parts.push(`<rect x="${x.toFixed(1)}" y="${H / 2 - 3}" width="${Math.max(0, W - x).toFixed(1)}" height="6" rx="3" fill="var(--line)"><title>not yours: ${(total - (row.mhz || 0) - (row.personal || []).reduce((a, p) => a + p.mhz, 0)).toFixed(3)} MHz</title></rect>`);
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" preserveAspectRatio="none" role="img" aria-label="${escapeHTML(row.label)}">${parts.join('')}</svg>`;
}

function worthRender(d) {
  const box = document.getElementById('bp-worth');
  if (!box || !d) return;
  const legend = '<div class="row tiny muted" style="gap:.9rem;flex-wrap:wrap;margin:.2rem 0 .6rem">' +
    ['phone', 'image', 'data', 'cw'].map(k => `<span><i class="worth-swatch" style="background:${WORTH_COLOR[k]}"></i>${WORTH_NAME[k]}</span>`).join('') +
    '<span><i class="worth-swatch" style="background:var(--line)"></i>not yours</span>' +
    '<span class="muted">the color is the most a segment lets you do; CW is allowed wherever phone is</span></div>';
  const groups = d.groups.map(g => {
    const rows = g.rows.map(r => {
      const mine = (r.mhz || 0) + (r.personal || []).reduce((a, p) => a + p.mhz, 0);
      const pct = g.total_mhz ? Math.round(100 * mine / g.total_mhz) : 0;
      const what = r.personal && r.personal.length
        ? r.personal.map(p => p.label).join(' and ') + ' - voice'
        : ['phone', 'image', 'data', 'cw'].filter(k => (r.by || {})[k]).map(k => WORTH_NAME[k] + ' ' + r.by[k].toFixed(2)).join(', ');
      return `<tr><th scope="row">${escapeHTML(r.label)}</th><td class="worth-bar">${worthBar(r, g.total_mhz, WORTH_COLOR)}</td>` +
        `<td class="mono worth-num">${mine.toFixed(mine < 1 ? 2 : 1)} MHz <span class="muted">${r.personal && r.personal.length ? 'its own channels' : pct + '%'}</span></td><td class="tiny muted worth-what">${escapeHTML(what)}</td></tr>`;
    }).join('');
    return `<div class="worth-group"><div class="spread" style="align-items:baseline"><b>${escapeHTML(g.group)}</b> <span class="tiny muted">${g.total_mhz.toFixed(1)} MHz of amateur allocation in ${g.bands.length} bands &middot; reaches ${escapeHTML(g.reach)}</span></div>` +
      `<table class="worth">${rows}</table></div>`;
  }).join('');
  /* The power ceiling: a bar a radio, on the ham's own scale - decibels -
     because half a watt to fifteen hundred is three and a half thousand to
     one and a linear bar would show nothing but the amateur. The watts are
     printed; the decibels below 1500 W are the number an operator feels. */
  const power = (d.power || []);
  const DB_LO = 20, DB_HI = 62;                          // 0.1 W to 1500 W, in dBm
  const powerRows = power.map(r => {
    const w = Math.max(2, (r.dbm - DB_LO) / (DB_HI - DB_LO) * 420);
    /* the license family - earth tones, the strata - from palette.py */
    const CLASS_COLOR = window.CLASS_COLOR || {};
    const color = CLASS_COLOR[r.license] || CLASS_COLOR.ham || '#c9784a';
    const watts = r.watts >= 1000 ? (r.watts / 1000).toFixed(1) + ' kW' : r.watts + ' ' + r.unit;
    return `<tr class="${bpClass() === r.license || (bpClass() === 'Extra' && r.license === 'General') ? 'worth-me' : ''}"><th scope="row">${escapeHTML(r.label)}</th>` +
      `<td class="worth-bar"><svg viewBox="0 0 420 18" width="100%" height="18" preserveAspectRatio="none" role="img" aria-label="${escapeHTML(r.label)} ${watts}">` +
      `<rect x="0" y="6" width="420" height="6" rx="3" fill="var(--line)"/><rect x="0" y="0" width="${w.toFixed(1)}" height="18" rx="2" fill="${color}"><title>${escapeHTML(r.note)}</title></rect></svg></td>` +
      `<td class="mono worth-num">${watts} <span class="muted">${r.db_below ? '-' + r.db_below.toFixed(0) + ' dB' : 'the ceiling'}</span></td>` +
      `<td class="tiny muted worth-what">${escapeHTML(r.antenna)}</td></tr>`;
  }).join('');
  const powerBlock = `<div class="worth-group"><div class="spread" style="align-items:baseline"><b>Power</b> <span class="tiny muted">the most each radio may run, on a decibel scale - each 6 dB is an S-unit at the far end; the antenna rule beside it</span></div>` +
    `<table class="worth">${powerRows}</table></div>`;
  box.innerHTML = legend + groups + powerBlock +
    `<p class="tiny muted" style="margin:.6rem 0 0;max-width:84ch">The bars are to one scale within a row: the gray is what the row's whole allocation would be. ` +
    `Read across, the step that matters is the first one - from a license-free radio to a Technician, VHF and UHF go from a few channels to all of it, ` +
    `and HF from CB to ten meters with the world on it when the sun is up; the General step opens the rest of HF, and the Extra the last of every band. ` +
    `GMRS - a fee and a form, no exam - adds ${d.gmrs_mhz.toFixed(1)} MHz of UHF at 50 W with repeaters for a family, and is the one step that is not an exam. ` +
    `On power, a Technician's handheld on 2 m may run the same two or five watts as an FRS radio - and a beam on the roof, which the FRS radio may never have, is where the difference is made; the 1500 W is there when the band asks for it. ` +
    `Thirty-five questions from a pool of about four hundred, all of it in this program, is the Technician.</p>` +
    `<details class="derivation"><summary class="tiny">The same as a table</summary><table class="data tiny"><tr><th>group</th><th>license</th><th>MHz</th><th>of</th><th>by what you can do</th></tr>` +
    d.groups.map(g => g.rows.map(r => `<tr><td>${escapeHTML(g.group)}</td><td>${escapeHTML(r.label)}</td><td class="mono">${((r.mhz || 0) + (r.personal || []).reduce((a, p) => a + p.mhz, 0)).toFixed(3)}</td><td class="mono">${g.total_mhz.toFixed(3)}</td><td>${escapeHTML(r.personal && r.personal.length ? r.personal.map(p => p.label + ' ' + p.mhz.toFixed(3)).join('; ') : Object.entries(r.by || {}).map(([k, v]) => WORTH_NAME[k] + ' ' + v.toFixed(3)).join('; '))}</td></tr>`).join('')).join('') +
    `</table><table class="data tiny mt"><tr><th>radio</th><th>watts</th><th>dBm</th><th>below 1500 W</th><th>rule</th><th>antenna</th></tr>` +
    power.map(r => `<tr><td>${escapeHTML(r.label)}</td><td class="mono">${r.watts} ${escapeHTML(r.unit)}</td><td class="mono">${r.dbm}</td><td class="mono">${r.db_below} dB (${r.s_units} S-units)</td><td>${escapeHTML(r.note)}</td><td>${escapeHTML(r.antenna)}</td></tr>`).join('') +
    `</table></details>`;
  // the row of the class being read is marked, so the selector and the chart agree
  const cls = bpClass();
  box.querySelectorAll('table.worth tr').forEach(tr => tr.classList.toggle('worth-me', tr.querySelector('th').textContent === (cls === 'none' ? 'No license' : cls)));
}

let bpWorth = null;
api('/api/bandplan/allocation').then(d => { bpWorth = d; worthRender(d); }).catch(() => {});
document.getElementById('bp-class').addEventListener('change', () => { if (bpWorth) worthRender(bpWorth); });
