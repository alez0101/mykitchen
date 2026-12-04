/* Sous Chef: suggestions, live answers, and catching up after the phone was locked. */
(() => {
  const $ = (s) => document.querySelector(s), form = $('[data-ask]'), box = $('#say'), chat = $('[data-chat]');
  if (box) {
    document.querySelectorAll('[data-idea]').forEach((b) => b.addEventListener('click', () => { box.value = b.textContent; box.focus(); }));
    box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(pointer: fine)').matches) { e.preventDefault(); form.requestSubmit(); } });
  }
  /* Photos: shrunk here first, which also turns an iPhone's HEIC into a JPEG and drops the location */
  const input = $('#pics'), list = $('[data-pics]'), err = $('[data-ask-err]'), btn = form?.querySelector('button[type=submit]');
  let pics = [];
  const fail = (t) => { err.textContent = t; err.hidden = !t; };
  const shrink = async (file) => {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' }), draw = (max) => {
      const k = Math.min(1, max / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
      const x = c.getContext('2d'); x.fillStyle = 'white'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height); return c;
    };
    const blob = await new Promise((ok) => draw(1568).toBlob(ok, 'image/jpeg', 0.86)); if (!blob) throw new Error('encode');
    return { blob, thumb: draw(240).toDataURL('image/jpeg', 0.7) };
  };
  const paint = () => list?.replaceChildren(...pics.map((p, i) => {
    const li = document.createElement('li'), b = document.createElement('button'); b.type = 'button'; b.textContent = 'Remove'; b.setAttribute('aria-label', `Remove photo ${i + 1}`);
    if (p.thumb) { const im = new Image(); im.src = p.thumb; im.alt = `Photo ${i + 1}`; li.append(im); } else li.append(p.blob.name);
    b.addEventListener('click', () => { pics.splice(i, 1); paint(); }); li.append(b); return li;
  }));
  input?.addEventListener('change', async () => {
    const files = [...input.files]; input.value = ''; fail('');
    if (pics.length + files.length > 3) fail('Three photos at a time, so I kept the first ones.');
    btn.disabled = true;
    for (const f of files.slice(0, 3 - pics.length)) { try { pics.push(await shrink(f)); } catch { pics.push({ blob: f }); } }  // can't open it here: let the server try
    paint(); btn.disabled = !!es; box.focus();
  });
  const send = async () => {
    const d = new FormData(); d.append('say', box.value.trim()); d.append('recipe', form.recipe.value); pics.forEach((p, i) => d.append('pics', p.blob, p.blob.name || `photo-${i + 1}.jpg`));
    btn.disabled = true; fail('');
    let r; try { r = await fetch(form.action, { method: 'POST', body: d, headers: { accept: 'application/json' } }); } catch { r = null; }
    const j = r ? await r.json().catch(() => null) : null;
    if (r?.ok && j) { box.value = ''; pics = []; paint(); return j; }
    fail(j?.error || (r ? 'Reload the page, then send it again.' : 'No connection. Try again.')); btn.disabled = false; return null;
  };
  let es = null;
  if (!chat) {
    form?.addEventListener('submit', async (e) => { e.preventDefault(); if (btn.disabled) return; const j = await send(); if (j) location.href = j.to; });
    window.addEventListener('pageshow', () => { if (btn) btn.disabled = false; }); return;
  }
  const id = chat.dataset.chat, thread = $('[data-thread]'), live = $('[data-live]'), doing = $('[data-doing]');
  const say = (t) => { doing.hidden = !t; doing.textContent = t || ''; };
  const near = () => innerHeight + scrollY > document.body.scrollHeight - 700;
  const load = async () => { const r = await fetch(`/chef/${id}/thread`); if (r.ok) thread.innerHTML = await r.text(); live.hidden = true; live.textContent = ''; };
  const follow = () => {
    es?.close(); if (btn) btn.disabled = true; live.textContent = ''; live.hidden = true; say('Thinking');
    es = new EventSource(`/chef/${id}/live`);
    // A dropped connection reconnects by itself and replays from the top, so start clean each time.
    es.addEventListener('open', () => { live.textContent = ''; live.hidden = true; });
    es.addEventListener('text', (e) => { const stick = near(); live.hidden = false; live.textContent += JSON.parse(e.data).text; say(''); if (stick) live.scrollIntoView({ block: 'end' }); });
    es.addEventListener('doing', (e) => say(JSON.parse(e.data).text));
    es.addEventListener('part', async () => { const n = thread.querySelectorAll('.draft').length; await load(); const d = thread.querySelectorAll('.draft'); if (d.length > n) d[d.length - 1].scrollIntoView({ block: 'start' }); });
    es.addEventListener('end', async () => { es.close(); es = null; await load(); say(''); if (btn) btn.disabled = false; });
  };
  form?.addEventListener('submit', async (e) => {
    e.preventDefault(); if (btn.disabled) return;
    if (await send()) { await load(); doing.scrollIntoView({ block: 'end' }); follow(); }
  });
  if (chat.dataset.busy === '1') follow();
  else thread.lastElementChild?.scrollIntoView({ block: 'nearest' });
})();
