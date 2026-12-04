"""Who is asking. People: an added device (one-time link) plus a PIN to change things. Agents: OAuth, or a key made on the Connections page."""
import hashlib, hmac, json, os, re, secrets, time
from urllib.parse import urlparse

from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError, OAuthAuthorizationServerProvider,
                                      RefreshToken, RegistrationError, TokenError, construct_redirect_uri)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from store import Problem, now, slugify

READ, WRITE = "kitchen", "kitchen:write"
LINK_TTL, UNLOCK_TTL = 24 * 3600, 90 * 86400
ACCESS_TTL, REFRESH_TTL, GRACE = 3600, 60 * 86400, 60
TRIES, LOCK = 5, 15 * 60
REDIRECT_HOSTS = {"claude.ai", "claude.com"}


def h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def pin_hash(pin, salt=None):
    salt = salt or os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


class People:
    def __init__(self, st):
        self.st = st

    def person(self, pid):
        return self.st.one("SELECT * FROM people WHERE id=?", pid)

    def add(self, name, owner=False):
        name = " ".join(name.split())
        pid = slugify(name)
        if not 1 <= len(name) <= 40 or not pid:
            raise Problem("Give them a name, up to 40 characters.")
        if self.person(pid):
            raise Problem(f"There is already someone called {name}. Add a last initial.")
        with self.st.tx() as db:
            db.execute("INSERT INTO people (id,name,owner) VALUES (?,?,?)", (pid, name, int(owner)))
        return pid

    def remove(self, pid):
        """Takes away every way in. What they cooked and changed stays in the history under their name."""
        p = self.person(pid)
        if not p or p["owner"]:
            raise Problem("The owner can't be removed." if p else "No such person.")
        with self.st.tx() as db:
            for g in db.execute("SELECT id FROM grants WHERE person=?", (pid,)).fetchall():
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (g["id"],)); db.execute("DELETE FROM oauth_tokens WHERE grant_id=?", (g["id"],))
            for t in ("devices", "links", "passkeys", "knocks"):
                db.execute(f"DELETE FROM {t} WHERE person=?", (pid,))
            db.execute("DELETE FROM people WHERE id=?", (pid,))

    def make_link(self, pid):
        if not self.person(pid):
            raise Problem(f"No person called {pid}.")
        t = secrets.token_urlsafe(32)
        with self.st.tx() as db:
            db.execute("DELETE FROM links WHERE expires<? OR used=1", (time.time(),))
            db.execute("INSERT INTO links (hash,person,expires) VALUES (?,?,?)", (h(t), pid, time.time() + LINK_TTL))
        return t

    def link(self, t):
        r = self.st.one("SELECT * FROM links WHERE hash=? AND used=0 AND expires>?", h(t), time.time())
        return self.person(r["person"]) if r else None

    def join(self, t, label):
        with self.st.tx() as db:
            p = self.link(t)
            if not p or db.execute("UPDATE links SET used=1 WHERE hash=? AND used=0", (h(t),)).rowcount != 1:
                raise Problem("That link has been used or has run out. Ask for a new one.")
            return self.add_device(p["id"], label)

    def add_device(self, pid, label):
        d = secrets.token_urlsafe(32)
        with self.st.tx() as db:
            db.execute("INSERT INTO devices (hash,person,label,created,seen) VALUES (?,?,?,?,?)", (h(d), pid, label[:80], now(), now()))
        return d

    def device(self, token):
        if not token:
            return None
        d = self.st.one("SELECT d.*, p.name, p.owner, p.pin IS NOT NULL AS has_pin FROM devices d JOIN people p ON p.id=d.person WHERE d.hash=?", h(token))
        if d and d["seen"][:10] != now()[:10]:
            with self.st.tx() as db:
                db.execute("UPDATE devices SET seen=? WHERE id=?", (now(), d["id"]))
        return d

    def set_pin(self, pid, pin, old=None, keep=None):
        """`keep` is the device it was changed on; every other one has to enter the new PIN."""
        if not re.fullmatch(r"\d{6}", pin) or len(set(pin)) < 3 or pin in "01234567890" or pin in "09876543210":
            raise Problem("Choose six digits that are not all in a row or nearly all the same.")
        if self.person(pid)["pin"]:
            self.check_pin(pid, old or "")
        with self.st.tx() as db:
            db.execute("UPDATE people SET pin=?, fails=0, locked_until=0 WHERE id=?", (pin_hash(pin), pid)); db.execute("UPDATE devices SET unlocked=0 WHERE person=? AND id IS NOT ?", (pid, keep))

    def check_pin(self, pid, pin):
        ok, msg = False, None
        with self.st.tx() as db:
            p = self.person(pid)
            if p["locked_until"] > time.time():
                msg = "Too many wrong tries. Wait 15 minutes, then try again."
            elif p["pin"] and hmac.compare_digest(pin_hash(pin, bytes.fromhex(p["pin"].split(":")[0])), p["pin"]):
                ok = True
                db.execute("UPDATE people SET fails=0 WHERE id=?", (pid,))
            else:
                f = p["fails"] + 1
                db.execute("UPDATE people SET fails=?, locked_until=? WHERE id=?", (0 if f >= TRIES else f, time.time() + LOCK if f >= TRIES else 0, pid))
                msg = "That is not your PIN."
        if not ok:
            raise Problem(msg)

    def unlock(self, device_id, pid, pin):
        was = self.person(pid)["pin"]
        self.check_pin(pid, pin)
        with self.st.tx() as db:  # only if the PIN just checked is still the PIN
            db.execute("UPDATE devices SET unlocked=? WHERE id=? AND EXISTS (SELECT 1 FROM people WHERE id=? AND pin=?)", (time.time() + UNLOCK_TTL, device_id, pid, was))

    def remove_device(self, device_id, pid):
        with self.st.tx() as db:
            db.execute("DELETE FROM devices WHERE id=? AND person=?", (device_id, pid))

    def set_avoids(self, pid, text):
        items = list(dict.fromkeys(" ".join(l.lower().split()) for l in text.splitlines() if l.strip()))
        if len(items) > 30 or any(len(i) > 60 or len(i) < 2 for i in items):
            raise Problem("Keep it to 30 things, a few words each.")
        with self.st.tx() as db:
            db.execute("UPDATE people SET avoids=? WHERE id=?", (json.dumps(items, ensure_ascii=False), pid))

    def new_key(self, pid, name, write):
        name = " ".join(name.split())[:40]
        if not name:
            raise Problem("Give the agent a name, like Hermes.")
        k = "kitchen_" + secrets.token_urlsafe(32)
        with self.st.tx() as db:
            db.execute("INSERT INTO grants (person,name,client_id,scopes,key_hash,created) VALUES (?,?,?,?,?,?)",
                       (pid, name, "key", f"{READ} {WRITE}" if write else READ, h(k), now()))
        return k

    def revoke(self, grant_id, pid):
        with self.st.tx() as db:
            if db.execute("UPDATE grants SET revoked=1 WHERE id=? AND person=?", (grant_id, pid)).rowcount:
                db.execute("DELETE FROM oauth_tokens WHERE grant_id=?", (grant_id,))


def redirect_ok(uri):
    u = urlparse(str(uri))
    if u.username or u.password or u.fragment:
        return False
    return (u.scheme == "https" and u.hostname in REDIRECT_HOSTS and u.port in (None, 443)) or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))


class Provider(OAuthAuthorizationServerProvider):
    def __init__(self, st, public):
        self.st, self.public, self.resource = st, public, public + "/mcp"
        self.recent = {}  # spent refresh token -> what it was swapped for, for a minute, so two requests at once get one answer

    def _put(self, db, type_, grant, doc, ttl):
        t = secrets.token_urlsafe(32)
        db.execute("INSERT INTO oauth_tokens (hash,type,grant_id,doc,expires) VALUES (?,?,?,?,?)", (h(t), type_, grant, json.dumps(doc), time.time() + ttl))
        return t

    def _tok(self, t, type_):
        return self.st.one("SELECT t.*, g.scopes, g.client_id, g.person FROM oauth_tokens t JOIN grants g ON g.id=t.grant_id WHERE t.hash=? AND t.type=? AND t.expires>? AND g.revoked=0",
                           h(t), type_, time.time())

    async def get_client(self, client_id):
        r = self.st.one("SELECT doc FROM oauth_clients WHERE id=?", client_id)
        return OAuthClientInformationFull.model_validate_json(r["doc"]) if r else None

    async def register_client(self, info):
        if not info.redirect_uris or not all(redirect_ok(u) for u in info.redirect_uris):
            raise RegistrationError("invalid_redirect_uri", "Only Claude and apps on your own computer can connect this way. Other agents use a key.")
        with self.st.tx() as db:
            idle = "id NOT IN (SELECT client_id FROM grants WHERE revoked=0) AND id NOT IN (SELECT client_id FROM oauth_pending WHERE expires>?)"
            db.execute(f"DELETE FROM oauth_clients WHERE created<? AND {idle}", (time.time() - 86400, time.time()))
            # Anyone may register, so a flood must not shut the door: past 300 the oldest idle ones make room.
            db.execute(f"DELETE FROM oauth_clients WHERE id IN (SELECT id FROM oauth_clients WHERE {idle} ORDER BY created LIMIT max(0, (SELECT count(*) FROM oauth_clients) - 299))", (time.time(),))
            db.execute("INSERT INTO oauth_clients VALUES (?,?,?)", (info.client_id, info.model_dump_json(), time.time()))

    async def authorize(self, client, params: AuthorizationParams):
        if params.resource and str(params.resource).rstrip("/") not in (self.resource, self.public):
            raise AuthorizeError("invalid_request", "That is a different server's address.")
        rid = secrets.token_urlsafe(24)
        with self.st.tx() as db:
            db.execute("DELETE FROM oauth_pending WHERE expires<?", (time.time(),))
            db.execute("DELETE FROM oauth_pending WHERE id IN (SELECT id FROM oauth_pending ORDER BY expires DESC LIMIT -1 OFFSET 199)")
            db.execute("INSERT INTO oauth_pending VALUES (?,?,?,?)", (rid, client.client_id, params.model_dump_json(), time.time() + 900))
        return f"{self.public}/connect?req={rid}"

    def pending(self, rid):
        r = self.st.one("SELECT * FROM oauth_pending WHERE id=? AND expires>?", rid, time.time())
        if not r:
            return None
        c = OAuthClientInformationFull.model_validate_json(self.st.one("SELECT doc FROM oauth_clients WHERE id=?", r["client_id"])["doc"])
        return c, AuthorizationParams.model_validate_json(r["params"])

    def finish(self, rid, person, write):
        """The person said yes (write is True or False) or no (None). Returns where to send the browser."""
        with self.st.tx() as db:
            got = self.pending(rid)
            if not got or not db.execute("DELETE FROM oauth_pending WHERE id=?", (rid,)).rowcount:
                raise Problem("That request has run out. Start again from the app.")
            c, p = got
            if write is None:
                return construct_redirect_uri(str(p.redirect_uri), error="access_denied", state=p.state)
            g = db.execute("INSERT INTO grants (person,name,client_id,scopes,created) VALUES (?,?,?,?,?)",
                           (person, (c.client_name or "An app")[:40], c.client_id, f"{READ} {WRITE}" if write else READ, now())).lastrowid
            code = self._put(db, "code", g, {"challenge": p.code_challenge, "uri": str(p.redirect_uri), "explicit": p.redirect_uri_provided_explicitly}, 300)
            return construct_redirect_uri(str(p.redirect_uri), code=code, state=p.state)

    async def load_authorization_code(self, client, code):
        r = self._tok(code, "code")
        if not r or r["client_id"] != client.client_id:
            return None
        d = json.loads(r["doc"])
        return AuthorizationCode(code=code, scopes=r["scopes"].split(), expires_at=r["expires"], client_id=r["client_id"], code_challenge=d["challenge"],
                                 redirect_uri=d["uri"], redirect_uri_provided_explicitly=d["explicit"], resource=self.resource)

    def _issue(self, db, grant, scopes):
        """`scopes` is what this access token may do; it can be less than the grant when the app asked for less."""
        a, r = self._put(db, "access", grant, {"scopes": scopes}, ACCESS_TTL), self._put(db, "refresh", grant, {}, REFRESH_TTL)
        db.execute("DELETE FROM oauth_tokens WHERE expires<?", (time.time(),))
        return OAuthToken(access_token=a, token_type="Bearer", expires_in=ACCESS_TTL, refresh_token=r, scope=scopes)

    async def exchange_authorization_code(self, client, code):
        with self.st.tx() as db:
            r = self._tok(code.code, "code")
            if not r or not db.execute("DELETE FROM oauth_tokens WHERE hash=?", (h(code.code),)).rowcount:
                raise TokenError("invalid_grant", "That code has been used.")
            return self._issue(db, r["grant_id"], r["scopes"])

    async def load_refresh_token(self, client, token):
        r = self._tok(token, "refresh")
        if not r or r["client_id"] != client.client_id:
            return None
        return RefreshToken(token=token, client_id=r["client_id"], scopes=r["scopes"].split(), expires_at=int(r["expires"]))

    async def exchange_refresh_token(self, client, token, scopes):
        stolen, key = False, h(token.token)
        self.recent = {k: v for k, v in self.recent.items() if v[0] > time.time() - GRACE}
        with self.st.tx() as db:
            r = self._tok(token.token, "refresh")
            if not r:
                raise TokenError("invalid_grant", "Connect again.")
            have = r["scopes"].split(); want = " ".join(s for s in have if s in (scopes or have))
            if r["spent"] and r["spent"] >= time.time() - GRACE:
                if (want, key) in self.recent:
                    return self.recent[want, key][1]  # the same successor, never a second line of tokens
                raise TokenError("invalid_grant", "That was just refreshed. Use the newer token.")
            if r["spent"]:  # an old token coming back means someone copied it
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (r["grant_id"],)); stolen = True
            else:
                db.execute("UPDATE oauth_tokens SET spent=? WHERE hash=?", (time.time(), key))
                out = self._issue(db, r["grant_id"], want)
        if not stolen:
            self.recent[want, key] = (time.time(), out)
        if stolen:
            raise TokenError("invalid_grant", "Connect again.")
        return out

    def grant_of(self, token):
        """-> (grant, scopes, expires) or Nones"""
        if token.startswith("kitchen_"):
            g = self.st.one("SELECT * FROM grants WHERE key_hash=? AND revoked=0", h(token))
            return (g, g["scopes"].split(), None) if g else (None, None, None)
        r = self._tok(token, "access")
        if not r:
            return None, None, None
        return self.st.one("SELECT * FROM grants WHERE id=?", r["grant_id"]), json.loads(r["doc"]).get("scopes", r["scopes"]).split(), int(r["expires"])

    async def load_access_token(self, token):
        g, scopes, exp = self.grant_of(token)
        if not g:
            return None
        if (g["used"] or "")[:13] != now()[:13]:
            with self.st.tx() as db:
                db.execute("UPDATE grants SET used=? WHERE id=?", (now(), g["id"]))
        return AccessToken(token=token, client_id=g["client_id"], scopes=scopes, expires_at=exp, resource=self.resource)

    async def revoke_token(self, token):
        r = self.st.one("SELECT grant_id FROM oauth_tokens WHERE hash=?", h(token.token))
        if r:
            with self.st.tx() as db:
                db.execute("UPDATE grants SET revoked=1 WHERE id=?", (r["grant_id"],)); db.execute("DELETE FROM oauth_tokens WHERE grant_id=?", (r["grant_id"],))
