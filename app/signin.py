"""Two ways in from the front page, neither of them a password: a passkey, or a code approved on a device that is already in."""
import hashlib, hmac, json, re, secrets, struct, time
from urllib.parse import urlparse

import webauthn
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement

import config
from auth import UNLOCK_TTL, h
from store import Problem, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS passkeys (id TEXT PRIMARY KEY, person TEXT NOT NULL, key BLOB NOT NULL, count INTEGER NOT NULL, label TEXT NOT NULL, created TEXT NOT NULL, used TEXT);
CREATE TABLE IF NOT EXISTS knocks (hash TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, label TEXT NOT NULL, person TEXT, expires REAL NOT NULL);
"""
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # nothing that looks like something else
KNOCK_TTL, ASK_TTL = 600, 300


class SignIn:
    def __init__(self, st, people):
        self.st, self.people, self.spent, self.salt = st, people, {}, secrets.token_bytes(32)  # spent: challenges already answered
        st.db.executescript(SCHEMA)
        self.rp, self.origin = urlparse(config.URL).hostname, config.URL

    # ---------- a code, approved elsewhere ----------
    def knock(self, label):
        """The new device gets a secret to keep and a code to show."""
        s, t = secrets.token_urlsafe(32), time.time()
        with self.st.tx() as db:
            db.execute("DELETE FROM knocks WHERE expires<?", (t,))
            db.execute("DELETE FROM knocks WHERE person IS NULL AND hash IN (SELECT hash FROM knocks ORDER BY expires DESC LIMIT -1 OFFSET 19999)")
            while True:
                code = "".join(secrets.choice(LETTERS) for _ in range(8))
                if not db.execute("SELECT 1 FROM knocks WHERE code=?", (code,)).fetchone():
                    break
            db.execute("INSERT INTO knocks (hash,code,label,expires) VALUES (?,?,?,?)", (h(s), code, label[:80], t + KNOCK_TTL))
        return s

    def waiting(self, secret):
        return self.st.one("SELECT * FROM knocks WHERE hash=? AND expires>?", h(secret), time.time()) if secret else None

    def by_code(self, code):
        code = re.sub(r"[^A-Z0-9]", "", code.upper())
        k = self.st.one("SELECT * FROM knocks WHERE code=? AND person IS NULL AND expires>?", code, time.time())
        if not k:
            raise Problem("No device is showing that code. Codes last ten minutes; check it, or get a new one there.")
        return k

    def approve(self, code, pid):
        with self.st.tx() as db:
            k = self.by_code(code)
            db.execute("UPDATE knocks SET person=? WHERE hash=? AND person IS NULL", (pid, k["hash"]))
        return k["label"]

    def enter(self, secret):
        """Once approved, the waiting device trades its secret for a cookie, once."""
        with self.st.tx() as db:
            k = self.waiting(secret)
            if not k or not k["person"] or not self.people.person(k["person"]):
                return None
            db.execute("DELETE FROM knocks WHERE hash=?", (k["hash"],))
            return self.people.add_device(k["person"], k["label"])

    # ---------- passkeys ----------
    def _sign(self, head, pid):
        return hmac.new(self.salt, head + (pid or "").encode(), hashlib.sha256).digest()

    def _ask(self, pid=None):
        """A challenge we can recognise later without storing it, so strangers asking for thousands can't push out anyone else's."""
        head = secrets.token_bytes(16) + struct.pack(">d", time.time() + ASK_TTL)
        return head + self._sign(head, pid)

    def _answer(self, cred, pid=None):
        """The challenge this answers, taken out so it works once."""
        try:
            c = base64url_to_bytes(json.loads(base64url_to_bytes(cred["response"]["clientDataJSON"]))["challenge"])
            good = len(c) == 56 and hmac.compare_digest(c[24:], self._sign(c[:24], pid)) and struct.unpack(">d", c[16:24])[0] > time.time() and c not in self.spent
        except (KeyError, TypeError, ValueError, AttributeError):
            good = False
        if not good:
            raise Problem("That took too long. Try again.")
        return c

    def _spend(self, c):
        """Called once an answer has checked out, inside the write lock."""
        t = time.time()
        self.spent = {k: v for k, v in self.spent.items() if v > t}
        if c in self.spent:
            raise Problem("That took too long. Try again.")
        self.spent[c] = t + ASK_TTL

    def keys(self, pid):
        return self.st.q("SELECT * FROM passkeys WHERE person=? ORDER BY created", pid)

    def new_options(self, pid):
        p = self.people.person(pid)
        return webauthn.options_to_json(webauthn.generate_registration_options(
            rp_id=self.rp, rp_name=config.NAME, user_name=p["name"], user_display_name=p["name"], user_id=secrets.token_bytes(32), challenge=self._ask(pid),
            authenticator_selection=AuthenticatorSelectionCriteria(resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(k["id"])) for k in self.keys(pid)]))

    def add_key(self, me, cred, label):
        pid = me["person"]
        want = self._answer(cred, pid)
        try:
            v = webauthn.verify_registration_response(credential=cred, expected_challenge=want, expected_rp_id=self.rp, expected_origin=self.origin, require_user_verification=True)
        except Exception as ex:  # noqa: BLE001 - the library raises several kinds for a bad answer
            print("passkey refused", type(ex).__name__, flush=True)
            raise Problem("That passkey couldn’t be checked. Try again.") from None
        with self.st.tx() as db:
            # The device may have been removed, or locked again, while this was on its way.
            if not db.execute("SELECT 1 FROM devices WHERE id=? AND person=? AND unlocked>?", (me["id"], pid, time.time())).fetchone():
                raise Problem("This device isn’t signed in any more.")
            if len(self.keys(pid)) >= 20:
                raise Problem("That’s a lot of passkeys. Remove one first.")
            self._spend(want)
            if db.execute("INSERT OR IGNORE INTO passkeys (id,person,key,count,label,created) VALUES (?,?,?,?,?,?)", (bytes_to_base64url(v.credential_id), pid, v.credential_public_key, v.sign_count, label[:80], now())).rowcount != 1:
                raise Problem("That passkey is already here.")

    def get_options(self):
        return webauthn.options_to_json(webauthn.generate_authentication_options(rp_id=self.rp, challenge=self._ask(), user_verification=UserVerificationRequirement.REQUIRED))

    def use_key(self, cred, label, me=None):
        """Checks a passkey. A fingerprint or screen lock came with it, so it counts as the PIN too. -> a new cookie, or None if this device was already in."""
        want = self._answer(cred)
        k = self.st.one("SELECT * FROM passkeys WHERE id=?", str(cred.get("id", "")))
        if not k or not self.people.person(k["person"]):
            raise Problem("This kitchen doesn’t know that passkey. It may have been removed.")
        try:
            v = webauthn.verify_authentication_response(credential=cred, expected_challenge=want, expected_rp_id=self.rp, expected_origin=self.origin, credential_public_key=k["key"],
                                                        credential_current_sign_count=k["count"], require_user_verification=True)
        except Exception as ex:  # noqa: BLE001
            print("passkey refused", type(ex).__name__, flush=True)
            raise Problem("That passkey couldn’t be checked. Try again.") from None
        with self.st.tx() as db:
            if db.execute("UPDATE passkeys SET count=?, used=? WHERE id=?", (v.new_sign_count, now(), k["id"])).rowcount != 1:
                raise Problem("That passkey was just removed.")
            self._spend(want)
            same = me is not None and me["person"] == k["person"] and db.execute("SELECT 1 FROM devices WHERE id=?", (me["id"],)).fetchone() is not None
            cookie = None if same else self.people.add_device(k["person"], label)
            db.execute("UPDATE devices SET unlocked=? WHERE " + ("id=?" if same else "hash=?"), (time.time() + UNLOCK_TTL, me["id"] if same else h(cookie)))
        return cookie

    def remove_key(self, kid, pid):
        with self.st.tx() as db:
            db.execute("DELETE FROM passkeys WHERE id=? AND person=?", (kid, pid))
