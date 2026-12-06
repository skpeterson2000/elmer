/* The Station clock page (clock_guide.html): each switch saved the moment it
   is changed, with a word beside it to say so, and the NOAA Weather Radio
   transmitters near the QTH filled in for the weather's choice. */
(function () {
  'use strict';

  // A word under the switch that was changed: saved, or why not.
  function said(el, text, bad) {
    const sets = el.closest('.cg-sets') || el.parentNode;
    let note = sets.querySelector('.cg-saved');
    if (!note) {
      note = document.createElement('div');
      note.className = 'cg-saved';
      note.setAttribute('role', 'status');
      sets.appendChild(note);
    }
    note.textContent = text;
    note.classList.toggle('bad', !!bad);
    clearTimeout(note.fade);
    if (!bad) note.fade = setTimeout(() => { note.textContent = ''; }, 2500);
  }

  function value(el) {
    if (el.type === 'checkbox') return el.checked;
    if (el.dataset.setting === 'rest_minutes') return +el.value;
    return el.value.trim();
  }

  async function save(el) {
    const key = el.dataset.setting;
    const body = {};
    body[key] = value(el);
    try {
      await postJSON('/api/settings', body);
      said(el, 'Saved. The clock follows it the next time it opens.');
    } catch (err) {
      said(el, (err && err.message) || 'Not saved.', true);
      return;
    }
    // The topics that need pictures from outside say so while they are off.
    if (key === 'clock_fetch') {
      document.querySelectorAll('.cg-needs').forEach(p => { p.hidden = el.checked; });
    }
  }

  document.querySelectorAll('[data-setting]').forEach(el => {
    el.addEventListener('change', () => save(el));
  });
  // The sked partner's grid is typed: saved on Enter as well as on leaving it.
  const partner = document.getElementById('cg-clock_eme_partner');
  if (partner) {
    partner.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); partner.blur(); } });
  }

  // Every world map back on the QTH, wherever it was dragged on the clock.
  const centers = document.getElementById('cg-centers-reset');
  if (centers) {
    centers.addEventListener('click', async () => {
      try {
        await postJSON('/api/settings', {clock_centers: null});
      } catch (err) {
        said(centers, (err && err.message) || 'Not saved.', true);
        return;
      }
      centers.disabled = true;
      said(centers, 'Every map is centered on your QTH again.');
    });
  }

  /* The NOAA Weather Radio transmitters nearest the QTH (nwr.py), as the
     station settings once listed them. The choice is not sent until the
     list is in, so a change cannot clear a choice the list has not shown. */
  async function fillTransmitters() {
    const box = document.getElementById('cg-clock_nwr');
    if (!box) return;
    let got;
    try { got = await api('/api/clock/transmitters'); } catch (err) { box.disabled = true; return; }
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
  const nwrBox = document.getElementById('cg-clock_nwr');
  if (nwrBox) nwrBox.disabled = true;
  fillTransmitters().then(() => { if (nwrBox && nwrBox.dataset.filled) nwrBox.disabled = false; });

  /* Back to the clock. Opened from the clock - a tap on one of its panels -
     this goes back in the history, so the clock's own Return still goes to
     wherever the clock was opened from. Arrived at any other way, it opens
     the clock. */
  const back = document.getElementById('cg-back');
  if (back) {
    back.addEventListener('click', e => {
      let from = '';
      try { from = new URL(document.referrer).pathname; } catch (err) { from = ''; }
      if (from === '/clock' && history.length > 1) { e.preventDefault(); history.back(); }
    });
  }
})();
