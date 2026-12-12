/* Family cookbook. Everything here is an extra: the pages read fine without it. */
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const store = { get: (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } } };

  /* Pick one for us: deal a tested dish off the deck */
  const pickBtn = $('[data-pick]');
  if (pickBtn) {
    const all = JSON.parse($('#pick-data').textContent), card = $('.deal__card'), img = $('img', card);
    let bag = [], now = card.getAttribute('href');
    pickBtn.addEventListener('click', async () => {
      if (!bag.length) bag = all.filter((d) => d.u !== now).sort(() => Math.random() - 0.5);
      const d = bag.pop();
      if (!d) return;
      now = d.u;
      if (img && d.i) {
        const next = new Image();
        next.sizes = img.sizes; next.srcset = `/img/${d.i}-640.webp 640w, /img/${d.i}-1200.webp 1200w`;
        try { await next.decode(); } catch { /* show it anyway */ }
        if (now !== d.u) return;
        img.srcset = next.srcset; img.src = `/img/${d.i}-640.webp`; img.alt = d.n;
      }
      card.href = d.u;
      $('.deal__name', card).textContent = d.n; $('.deal__time', card).textContent = d.t; $('.deal__made', card).textContent = d.m;
      card.classList.remove('is-dealt'); void card.offsetWidth; card.classList.add('is-dealt');
      pickBtn.textContent = 'Pick another';
    });
  }

  /* Filters, kept in the address so Back and bookmarks work */
  const form = $('[data-filters]');
  if (form) {
    const q = $('#q'), items = $$('.dish'), count = $('[data-count]'), empty = $('[data-empty]');
    const read = () => ({ q: q.value.trim().toLowerCase(), kind: form.kind.value, status: form.status.value, quick: form.quick.checked ? '1' : '' });
    const apply = (push) => {
      const f = read(), words = f.q.split(/[\s,]+/).filter(Boolean);
      let n = 0;
      items.forEach((li) => {
        const d = li.dataset;
        const ok = (!f.kind || d.kind === f.kind) && (!f.status || d.status === f.status) && (!f.quick || +d.min <= 30) && words.every((w) => d.find.includes(w) || (w.length > 3 && w.endsWith('s') && d.find.includes(w.slice(0, -1))));
        li.hidden = !ok; n += ok;
      });
      count.textContent = n === items.length ? `${n} recipes, newest cooking first` : `${n} of ${items.length} recipes`;
      empty.hidden = n > 0;
      if (push) {
        const p = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
        history.replaceState(null, '', (p.size ? `?${p}` : location.pathname) + (p.size ? '#recipes' : ''));
      }
    };
    const p = new URLSearchParams(location.search);
    q.value = p.get('q') || '';
    ['kind', 'status'].forEach((k) => { const r = $$(`input[name="${k}"]`, form).find((i) => i.value === (p.get(k) || '')); if (r) r.checked = true; });
    form.quick.checked = p.get('quick') === '1';
    form.addEventListener('change', () => apply(true));
    form.addEventListener('submit', (ev) => ev.preventDefault());
    q.addEventListener('input', () => apply(true));
    $('[data-clear]').addEventListener('click', () => { form.reset(); $$('input[value=""]', form).forEach((i) => { i.checked = true; }); form.quick.checked = false; q.value = ''; apply(true); q.focus(); });
    apply(false);
  }

  /* Share: the phone's own share sheet, or copy the link */
  $$('[data-share]').forEach((b) => b.addEventListener('click', async () => {
    const url = b.dataset.share, say = $('[data-shared]');
    if (navigator.share && matchMedia('(pointer: coarse)').matches) { try { await navigator.share({ title: b.dataset.title, url }); } catch { /* changed their mind */ } return; }
    try { await navigator.clipboard.writeText(url); say.textContent = 'Link copied.'; } catch { say.textContent = url; }
  }));

  /* The week's shopping list: ticks kept on this device for that week, and a plain copy of what is still to buy */
  const shop = $('[data-shop]');
  if (shop) {
    const k = `shop:${shop.dataset.shop}`, boxes = $$('.buy input', shop), clear = $('[data-untick]', shop), said = $('[data-copied]', shop);
    const on = new Set(store.get(k) || []);
    boxes.forEach((b) => { b.checked = on.has(b.name); });
    const save = () => { store.set(k, boxes.filter((b) => b.checked).map((b) => b.name)); if (clear) clear.hidden = !boxes.some((b) => b.checked); };
    boxes.forEach((b) => b.addEventListener('change', save));
    clear?.addEventListener('click', () => { boxes.forEach((b) => { b.checked = false; }); save(); });
    save();
    $('[data-sendlist]', shop)?.addEventListener('submit', (ev) => { ev.target.have.value = JSON.stringify(boxes.filter((b) => b.checked).map((b) => b.name)); });
    $('[data-copylist]', shop)?.addEventListener('click', async () => {
      const out = [document.querySelector('h1')?.textContent.trim() || 'Shopping'];
      $$('.buy__aisle', shop).forEach((a) => {
        const left = $$('li', a).filter((li) => !$('input', li).checked);
        if (!left.length) return;
        out.push('', $('h3', a).textContent.toUpperCase());
        left.forEach((li) => { const amt = $('.buy__amt', li); out.push(`- ${$('.buy__name', li).textContent}${amt ? `, ${amt.textContent}` : ''}`); });
      });
      const text = out.join('\n');
      try { await navigator.clipboard.writeText(text); said.textContent = 'Copied what is still to buy.'; } catch { said.textContent = 'Couldn’t copy here. Select the list and copy it instead.'; }
    });
  }

  /* A recipe: ticks that survive a locked phone, and cooking mode */
  const art = $('[data-recipe]');
  if (!art) return;
  const key = `ticks:${art.dataset.recipe}`, boxes = $$('[data-ings] input'), untick = $('[data-untick]');
  const saved = store.get(key);
  // Ticks last half a day, so next week's dinner starts clean.
  if (saved && Date.now() - saved.at < 432e5) boxes.forEach((b) => { b.checked = saved.on.includes(b.name); });
  const dialog = $('[data-cookmode]'), cookIngs = $('[data-cookings]');
  const sync = () => {
    const on = boxes.filter((b) => b.checked).map((b) => b.name);
    store.set(key, { at: Date.now(), on }); untick.hidden = !on.length;
    $$('input', cookIngs).forEach((c) => { c.checked = on.includes(c.name); });
  };
  boxes.forEach((b) => b.addEventListener('change', sync));
  untick.addEventListener('click', () => { boxes.forEach((b) => { b.checked = false; }); sync(); boxes[0]?.focus(); });

  const src = $('[data-ings]');
  [...src.children].filter((c) => c.matches('h3, .ings, .aside')).forEach((c) => cookIngs.append(c.cloneNode(true)));
  cookIngs.addEventListener('change', (ev) => { const b = boxes.find((x) => x.name === ev.target.name); if (b) { b.checked = ev.target.checked; sync(); } });
  sync();

  const list = $$('.steps > li'), stepEl = $('[data-step]'), nEl = $('[data-n]'), startEl = $('[data-start]'), running = $('[data-running]');
  const prev = $('[data-prev]'), next = $('[data-next]'), ingBtn = $('[data-showings]');
  let at = 0, lock = null, audio = null, timers = [], tick = null;
  const say = (s) => (s >= 3600 ? `${s / 3600} hr` : s % 60 ? clock(s) : `${s / 60} min`);
  const clock = (s) => { const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = String(s % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}`; };
  const keepAwake = async () => { try { lock = await navigator.wakeLock?.request('screen'); } catch { lock = null; } };
  const chime = () => {
    if (!audio) return;
    [0, 0.35, 0.7, 1.6, 1.95, 2.3].forEach((t, i) => {
      const o = audio.createOscillator(), g = audio.createGain(), s = audio.currentTime + t;
      o.frequency.value = [660, 784, 988][i % 3]; o.connect(g); g.connect(audio.destination);
      g.gain.setValueAtTime(0.0001, s); g.gain.exponentialRampToValueAtTime(0.35, s + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, s + 0.6);
      o.start(s); o.stop(s + 0.65);
    });
    navigator.vibrate?.([300, 150, 300]);
  };
  const beat = () => {
    timers.forEach((t) => {
      const left = Math.max(0, Math.ceil((t.end - Date.now()) / 1000));
      t.face.textContent = left ? clock(left) : 'Time’s up';
      if (!left && !t.done) { t.done = true; t.li.classList.add('is-up'); t.stop.textContent = 'Clear'; chime(); }
    });
    if (!timers.some((t) => !t.done)) { clearInterval(tick); tick = null; }
  };
  const start = (sec, n) => {
    audio ??= window.AudioContext ? new AudioContext() : null; audio?.resume();
    const li = document.createElement('li'), name = document.createElement('span'), face = document.createElement('b'), stop = document.createElement('button');
    name.textContent = `Step ${n}`; face.setAttribute('aria-live', 'off'); stop.type = 'button'; stop.textContent = 'Stop';
    li.append(name, face, stop); running.append(li);
    const t = { end: Date.now() + sec * 1000, li, face, stop, done: false };
    timers.push(t);
    stop.addEventListener('click', () => { timers = timers.filter((x) => x !== t); li.remove(); next.focus(); });
    tick ??= setInterval(beat, 250); beat();
  };
  const showIngs = (on) => { cookIngs.hidden = !on; ingBtn.setAttribute('aria-expanded', on); ingBtn.textContent = on ? 'Back to the step' : 'Ingredients'; };
  const show = (i, focus = true) => {
    at = Math.max(0, Math.min(list.length - 1, i)); showIngs(false);
    stepEl.innerHTML = $('.step', list[at]).innerHTML;
    nEl.textContent = `Step ${at + 1} of ${list.length}`;
    startEl.replaceChildren(...list[at].dataset.timers.split(',').filter(Boolean).map((s) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'btn'; b.textContent = `Start ${say(+s)} timer`;
      b.addEventListener('click', () => start(+s, at + 1)); return b;
    }));
    prev.disabled = at === 0; next.textContent = at === list.length - 1 ? 'Finish' : 'Next step';
    if (focus) stepEl.focus();
  };
  $('[data-cook]').addEventListener('click', () => { dialog.showModal(); show(at); keepAwake(); });
  $('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { lock?.release(); lock = null; });
  prev.addEventListener('click', () => show(at - 1));
  next.addEventListener('click', () => { if (at === list.length - 1) { at = 0; dialog.close(); } else show(at + 1); });
  ingBtn.addEventListener('click', () => showIngs(cookIngs.hidden));
  dialog.addEventListener('keydown', (ev) => {
    if (ev.target.matches('input')) return;
    if (ev.key === 'ArrowRight') show(at + 1); else if (ev.key === 'ArrowLeft') show(at - 1);
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && dialog.open) keepAwake(); });
})();
