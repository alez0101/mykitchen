/* Passkeys. Browsers without them never see the buttons. */
(() => {
  if (!window.PublicKeyCredential || !navigator.credentials?.get) return;
  document.querySelectorAll('[data-needs-passkey], [data-passkey]').forEach((el) => { el.hidden = false; });
  const bytes = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
  const text = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const post = async (url, body) => {
    const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body || {}) });
    const j = await r.json().catch(() => null);
    if (!r.ok || !j) throw new Error(j?.error || 'Reload the page and try again.');
    return j;
  };
  const list = (l) => (l || []).map((c) => ({ ...c, id: bytes(c.id) }));
  const make = async () => {
    const o = await post('/you/passkey/options');
    const c = await navigator.credentials.create({ publicKey: { ...o, challenge: bytes(o.challenge), user: { ...o.user, id: bytes(o.user.id) }, excludeCredentials: list(o.excludeCredentials) } });
    return post('/you/passkey/add', { credential: { id: c.id, rawId: text(c.rawId), type: c.type, response: { clientDataJSON: text(c.response.clientDataJSON), attestationObject: text(c.response.attestationObject) }, clientExtensionResults: {} } });
  };
  const use = async (to) => {
    const o = await post('/signin/options');
    const c = await navigator.credentials.get({ publicKey: { ...o, challenge: bytes(o.challenge), allowCredentials: list(o.allowCredentials) } }), r = c.response;
    return post('/signin/passkey', { to, credential: { id: c.id, rawId: text(c.rawId), type: c.type, response: { clientDataJSON: text(r.clientDataJSON), authenticatorData: text(r.authenticatorData), signature: text(r.signature), userHandle: r.userHandle ? text(r.userHandle) : null }, clientExtensionResults: {} } });
  };
  document.querySelectorAll('[data-passkey]').forEach((el) => {
    const b = el.querySelector('button'), err = el.querySelector('.err');
    b.addEventListener('click', async () => {
      b.disabled = true; err.hidden = true;
      try {
        const j = await (el.dataset.passkey === 'new' ? make() : use(el.dataset.to));
        if (j.to.startsWith(location.pathname + '#')) { location.hash = j.to.split('#')[1]; location.reload(); } else location.assign(j.to);
      } catch (x) {
        err.textContent = x.name === 'NotAllowedError' ? 'Nothing happened. Try again when you’re ready.' : x.name === 'InvalidStateError' ? 'This device already has a passkey here.' : x.message;
        err.hidden = false; b.disabled = false;
      }
    });
  });
})();
