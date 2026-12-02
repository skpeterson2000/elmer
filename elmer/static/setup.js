/* The gear: the things somebody is asked once, gathered where they can be
   found again.
 *
 * None of this is new ground - the callsign is on the Band Plan, the QTH is on
 * the map, the name is in the account menu - and all of that stays where it
 * is, because that is where each one is wanted in the moment. What was missing
 * was a way back to them for somebody who said "later" the first time and then
 * could not remember which page had asked. A gear in the corner is where
 * everybody already looks for that.
 *
 * Each field saves through the same endpoint the page it came from uses, so
 * there is one way of setting a callsign rather than two that can disagree.
 */
(function () {
  const dlg = document.getElementById('setup');
  const gear = document.getElementById('gear-btn');
  if (!dlg || !gear) return;

  const said = document.getElementById('setup-said');
  const nameBox = document.getElementById('setup-name');
  const callBox = document.getElementById('setup-call');
  const classBox = document.getElementById('setup-class');
  /* What the box was showing when the panel opened. Saving used to send the
     class every time, whatever else the operator had come here to change - so
     opening Station while the callsign was still being looked up, and pressing
     save for a name or a unit, wrote down "No license" as the operator's own
     word. It then outranked the FCC record that arrived a minute later, and
     the band plan opened on No license for a station holding an Extra.

     The class is sent only when it has actually been changed here. An answer
     given for oneself is a deliberate act; it should take a deliberate act. */
  const classWas = classBox ? classBox.value : null;
  const qthBox = document.getElementById('setup-qth');
  const unitBox = document.getElementById('setup-units');

  let picked = null;                      // a QTH chosen in this sitting
  let place = null;
  let me = null;                          // this account, for the name

  function say(text, bad) {
    said.textContent = text || '';
    said.style.color = bad ? 'var(--red)' : 'var(--dim)';
  }

  // Fetch now: the operator's press, answered in a sentence beside it.
  const rbFetch = document.getElementById('setup-rb-fetch');
  const rbSaid = document.getElementById('setup-rb-said');
  if (rbFetch) rbFetch.addEventListener('click', async () => {
    rbFetch.disabled = true;
    rbSaid.textContent = 'asking RepeaterBook\u2026';
    try {
      const r = await fetch('/api/repeaterbook/fetch', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      const d = await r.json();
      rbSaid.textContent = d.message + (d.ok && d.count ? ' \u2014 ' + d.credit : '');
    } catch (err) {
      rbSaid.textContent = 'could not ask';
    }
    rbFetch.disabled = false;
  });

  gear.addEventListener('click', async () => {
    say('');
    // Asked for here rather than read off the account menu, which fills its
    // list only when somebody opens it - and most people opening this will
    // never have opened that.
    try {
      const who = await api('/api/users');
      me = (who.users || []).find(u => u.id === who.current) || null;
    } catch (err) {
      me = null;                          // the name field simply will not save
    }
    if (!place) {
      // The picker is the one every other page uses, wired the first time the
      // dialog opens - before that the fields are not on screen to wire.
      place = initPlace('setup-qth', {onPick: p => { picked = p; }});
    }
    if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.show();
    nameBox.focus();
    fillTransmitters();
  });

  /* The NOAA Weather Radio transmitters nearest the QTH, for the station
     clock's warnings to follow (nwr.py). Filled when the panel opens; until
     it is, nothing is sent for it, so a quick save cannot clear the choice. */
  async function fillTransmitters() {
    const box = document.getElementById('setup-clock-nwr');
    if (!box || box.dataset.filled) return;
    let got;
    try { got = await api('/api/clock/transmitters'); } catch (err) { return; }
    const mine = box.dataset.mine || '';
    const name = t => t.call + ' ' + t.site + ', ' + t.freq + ' MHz, ' + Math.round(t.mi) + ' mi' +
      (t.status === 'OUT OF SERVICE' ? ', out of service' : '');
    const first = box.options[0];
    const auto = got.chosen && !got.chosen.chosen ? got.chosen : (got.near || []).find(t => t.status !== 'OUT OF SERVICE');
    if (auto) first.textContent = 'The nearest in service: ' + name(auto);
    (got.near || []).forEach(t => box.add(new Option(name(t), t.call)));
    if (mine && !(got.near || []).some(t => t.call === mine)) {
      box.add(new Option(mine + ' (out of reach from here; the nearest is used)', mine));
    }
    box.value = mine;
    box.dataset.filled = '1';
  }

  document.getElementById('setup-here').addEventListener('click', async e => {
    const btn = e.currentTarget;
    btn.disabled = true;
    const was = btn.textContent;
    btn.textContent = 'Looking…';
    try {
      const fix = await locateMe();
      picked = {lat: fix.lat, lon: fix.lon,
                grid: fix.grid || latLonToGrid(fix.lat, fix.lon),
                name: 'Here', short: 'Here', kind: 'fix',
                // where it came from and how sure, kept with the QTH
                source: fix.source || null, accuracy_m: fix.accuracy_m != null ? fix.accuracy_m : null,
                browser: !!fix.browser};
      document.getElementById('setup-qth-hint').innerHTML =
        '<b>Here</b> &middot; ' + escapeHTML(picked.grid) + ' &middot; ' +
        picked.lat.toFixed(4) + ', ' + picked.lon.toFixed(4);
      qthBox.value = '';
      say('position taken - press Save to keep it');
    } catch (err) {
      say(err.reason || err.message || 'no position available', true);
    } finally {
      btn.disabled = false;
      btn.textContent = was;
    }
  });

  /* Close, and Enter.

     Close used to be the form's first submit button, so Enter anywhere in
     this panel activated it: the panel shut and whatever had just been typed
     went with it. Neither button submits now, and Enter is bound to Save -
     which is what a person pressing it in a settings field means. A textarea
     keeps Enter for itself, being somewhere a newline is wanted. */
  const closer = document.getElementById('setup-close');
  if (closer) closer.addEventListener('click', () => dlg.close());
  dlg.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey) return;
    const el = e.target;
    if (el && (el.tagName === 'TEXTAREA' || el.tagName === 'BUTTON')) return;
    e.preventDefault();
    document.getElementById('setup-save').click();
  });

  document.getElementById('setup-save').addEventListener('click', async e => {
    const btn = e.currentTarget;
    btn.disabled = true;
    say('saving…');
    const trouble = [];
    try {
      // The name lives with the account rather than the settings, and a locked
      // account wants its password before it will answer to a new one.
      const wanted = nameBox.value.trim();
      const mine = me;
      if (wanted && mine && wanted !== (mine.name || mine.display_name)) {
        let password = '';
        if (mine.locked && typeof askPassword === 'function') {
          password = await askPassword(
            {title: 'Rename', label: 'Password for this account'}) || '';
          if (!password) throw new Error('the name needs the password');
        }
        await postJSON('/api/users/rename',
                       {id: mine.id, name: wanted, password: password})
          .catch(() => trouble.push('name'));
      }

      const body = {};
      body.callsign = callBox.value.trim().toUpperCase();
      const gmrsBox = document.getElementById('setup-gmrs');
      if (gmrsBox) body.gmrs_call = gmrsBox.value.trim().toUpperCase();
      const commBox = document.getElementById('setup-commcall');
      if (commBox) body.commercial_call = commBox.value.trim().toUpperCase();
      const family = document.getElementById('setup-gmrs-family');
      if (family) body.gmrs_covers = [...family.querySelectorAll('[data-gmrs-cover]:checked')].map(b => +b.dataset.gmrsCover);
      if (classBox && classBox.value !== classWas) body.license_class = classBox.value;
      if (unitBox) body.units = unitBox.value;
      const commercialBox = document.getElementById('setup-commercial');
      if (commercialBox) body.commercial = commercialBox.checked;
      const clockBox = document.getElementById('setup-clock24');
      if (clockBox) body.clock24 = clockBox.checked;
      const firstBox = document.getElementById('setup-local-first');
      if (firstBox) body.clock_local_first = firstBox.checked;
      const nightBox = document.getElementById('setup-clock-night');
      if (nightBox) body.clock_night = nightBox.checked;
      const fetchBox = document.getElementById('setup-clock-fetch');
      if (fetchBox) body.clock_fetch = fetchBox.checked;
      const drapBox = document.getElementById('setup-clock-drap');
      if (drapBox) body.clock_drap = drapBox.checked;
      const bandSpotsBox = document.getElementById('setup-clock-band-spots');
      if (bandSpotsBox) body.clock_band_spots = bandSpotsBox.checked;
      const cycleBox = document.getElementById('setup-clock-cycle');
      if (cycleBox) body.clock_cycle = cycleBox.checked;
      const emeBox = document.getElementById('setup-clock-eme');
      if (emeBox) body.clock_eme = emeBox.checked;
      const partnerBox = document.getElementById('setup-eme-partner');
      if (partnerBox) body.clock_eme_partner = partnerBox.value.trim();
      const nwrBox = document.getElementById('setup-clock-nwr');
      if (nwrBox && nwrBox.dataset.filled) body.clock_nwr = nwrBox.value;
      const restBox = document.getElementById('setup-rest');
      if (restBox) body.rest_minutes = +restBox.value;
      const announceBox = document.getElementById('setup-announce');
      if (announceBox) body.announce = announceBox.checked;
      const rbBox = document.getElementById('setup-rb');
      if (rbBox && rbBox.value.trim()) body.repeaterbook_token = rbBox.value.trim();   // the box is never pre-filled: typing is the only way a token arrives
      const supBox = document.getElementById('setup-supporter');
      if (supBox) body.supporter_key = supBox.value.trim();        // blank clears it
      const supHolder = document.getElementById('setup-supporter-holder');
      if (supHolder) body.supporter_holder = supHolder.value.trim();
      const supNamed = document.getElementById('setup-supporter-named');
      if (supNamed) body.supporter_named = supNamed.checked;
      const sharedPick = document.querySelector('input[name="setup-shared"]:checked');
      if (sharedPick) body.shared = sharedPick.value === 'shared';
      if (picked) body.location = picked;
      await postJSON('/api/settings', body);

      if (trouble.length) {
        say('saved, except the ' + trouble.join(' and '), true);
        btn.disabled = false;
        return;
      }
      say('saved');
      // The top bar carries the name, the callsign and the rank, so it is
      // wrong until the page comes back.
      setTimeout(() => location.reload(), 400);
    } catch (err) {
      say(err.message || 'could not save', true);
      btn.disabled = false;
    }
  });
})();


/* The saved token is never shown; this is the one way to take it off. */
document.addEventListener('click', async e => {
  const b = e.target.closest('#setup-rb-forget');
  if (!b) return;
  b.disabled = true;
  try { await postJSON('/api/settings', {repeaterbook_token: ''}); location.reload(); }
  catch (err) { b.disabled = false; }
});
