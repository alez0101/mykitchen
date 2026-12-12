"""Recipes and equipment in one SQLite file. Every change keeps the version before it."""
import datetime as dt, json, re, sqlite3, threading
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal, Optional

from config import TZ
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

KINDS = {"breakfast": "Breakfast", "dinner": "Dinner", "sides": "Sides and snacks", "baking": "Baking"}
STATUS = {"tested": "Tested", "tweaks": "Needs tweaks", "untested": "Untested", "open": "No verdict yet"}


def today():
    return dt.datetime.now(TZ).date()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def slugify(s):
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", s.lower().replace("’", "'"))).strip("-")[:80].strip("-")


class Problem(Exception):
    """Something the person or agent can fix. The message is shown to them as is."""


class Doc(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def newlines(cls, v):
        return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v.replace("\r\n", "\n").replace("\r", "\n")) if isinstance(v, str) else v


class Recipe(Doc):
    title: str = Field(min_length=2, max_length=120)
    kind: Literal["breakfast", "dinner", "sides", "baking"]
    status: Literal["tested", "tweaks", "untested", "open"] = "untested"
    description: str = Field("", max_length=600)
    serves: str = Field("", max_length=120)
    active_time: str = Field("", max_length=80)
    total_time: str = Field("", max_length=80)
    source: str = Field("", max_length=300)
    last_made: Optional[dt.date] = None
    ingredients: str = Field(min_length=2, max_length=8000)
    equipment: str = Field("", max_length=3000)
    steps: str = Field(min_length=2, max_length=16000)
    next_time: str = Field("", max_length=1500)
    notes: str = Field("", max_length=16000)
    gear: list[str] = Field(default_factory=list, max_length=30)
    photo: str = Field("", max_length=120, pattern=r"^[a-z0-9-]*$")
    shared: bool = True


class Equipment(Doc):
    name: str = Field(min_length=2, max_length=100)
    size: str = Field("", max_length=120)
    note: str = Field("", max_length=300)
    position: int = 999


class KitchenNote(Doc):
    """A quirk of the kitchen, or a shelf of makes and models."""
    type: Literal["quirk", "shelf"]
    title: str = Field(min_length=2, max_length=120)
    body: str = Field("", max_length=12000)
    position: int = 999


class PlanDay(Doc):
    tag: Literal["", "quick", "late", "leftovers", "out"] = ""
    meals: list[Annotated[str, Field(max_length=100)]] = Field(default_factory=list, max_length=4)
    note: str = Field("", max_length=200)


class Plan(Doc):
    """One week of dinners, Sunday first. The slug is that Sunday's date."""
    days: list[PlanDay] = Field(min_length=7, max_length=7)
    prep_day: int = Field(0, ge=0, le=6)
    extras: str = Field("", max_length=3000)
    note: str = Field("", max_length=1500)


MODELS = {"recipe": Recipe, "equipment": Equipment, "note": KitchenNote, "plan": Plan}

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, slug TEXT NOT NULL, doc TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
  version INTEGER NOT NULL, updated_at TEXT NOT NULL, who TEXT NOT NULL, via TEXT NOT NULL, PRIMARY KEY (kind, slug));
CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, kind TEXT NOT NULL, slug TEXT NOT NULL,
  who TEXT NOT NULL, via TEXT NOT NULL, action TEXT NOT NULL, summary TEXT NOT NULL, before TEXT, after TEXT NOT NULL, version INTEGER NOT NULL, cook_id INTEGER);
CREATE INDEX IF NOT EXISTS changes_rec ON changes (kind, slug, id);
CREATE TABLE IF NOT EXISTS cooked (id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT NOT NULL, date TEXT NOT NULL, who TEXT NOT NULL, verdict TEXT, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS people (id TEXT PRIMARY KEY, name TEXT NOT NULL, avoids TEXT NOT NULL DEFAULT '[]', owner INTEGER NOT NULL DEFAULT 0, pin TEXT, fails INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS links (hash TEXT PRIMARY KEY, person TEXT NOT NULL, expires REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS devices (id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT NOT NULL UNIQUE, person TEXT NOT NULL, label TEXT NOT NULL, created TEXT NOT NULL, seen TEXT NOT NULL, unlocked REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS grants (id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT NOT NULL, name TEXT NOT NULL, client_id TEXT NOT NULL, scopes TEXT NOT NULL, key_hash TEXT UNIQUE, created TEXT NOT NULL, used TEXT, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS oauth_clients (id TEXT PRIMARY KEY, doc TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS oauth_pending (id TEXT PRIMARY KEY, client_id TEXT NOT NULL, params TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS oauth_tokens (hash TEXT PRIMARY KEY, type TEXT NOT NULL, grant_id INTEGER NOT NULL, doc TEXT NOT NULL, expires REAL NOT NULL, spent REAL);
"""


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA busy_timeout=5000;" + SCHEMA)
        self.lock = threading.RLock()
        self.depth = 0
        self._migrate()

    def _migrate(self):
        if "owner" not in {r["name"] for r in self.q("PRAGMA table_info(people)")}:
            with self.tx() as db:
                db.execute("ALTER TABLE people ADD COLUMN owner INTEGER NOT NULL DEFAULT 0")
                db.execute("UPDATE people SET owner=1 WHERE rowid=(SELECT min(rowid) FROM people)")
        if self.one("SELECT 1 FROM sqlite_master WHERE name='chef_settings'"):
            with self.tx() as db:
                db.execute("INSERT OR IGNORE INTO settings SELECT 'chef_' || k, v FROM chef_settings"); db.execute("DROP TABLE chef_settings")

    def setting(self, k, default=""):
        r = self.one("SELECT v FROM settings WHERE k=?", k)
        return r["v"] if r else default

    def set_setting(self, k, v):
        with self.tx() as db:
            db.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    def owner_name(self):
        r = self.one("SELECT name FROM people WHERE owner=1 ORDER BY rowid LIMIT 1")
        return r["name"] if r else "The owner"

    @contextmanager
    def tx(self):
        with self.lock:
            if self.depth:
                self.depth += 1
                try:
                    yield self.db
                finally:
                    self.depth -= 1
                return
            self.db.execute("BEGIN IMMEDIATE"); self.depth = 1
            try:
                yield self.db
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            finally:
                self.depth = 0

    def q(self, sql, *a):
        with self.lock:
            return self.db.execute(sql, a).fetchall()

    def one(self, sql, *a):
        with self.lock:
            return self.db.execute(sql, a).fetchone()

    # ---------- records ----------
    @staticmethod
    def _row(r):
        return {**({"shared": True} if r["kind"] == "recipe" else {}), **json.loads(r["doc"]), "slug": r["slug"], "archived": bool(r["archived"]), "version": r["version"],
                "updated_at": r["updated_at"], "who": r["who"], "via": r["via"]}

    def get(self, kind, slug):
        r = self.one("SELECT * FROM records WHERE kind=? AND slug=?", kind, slug)
        return self._row(r) if r else None

    def all(self, kind, archived=False):
        rows = [self._row(r) for r in self.q("SELECT * FROM records WHERE kind=? AND archived=?", kind, int(archived))]
        if kind == "plan":
            rows.sort(key=lambda d: d["slug"])
        elif kind == "recipe":
            rows.sort(key=lambda d: d["title"].lower())
            rows.sort(key=lambda d: d["last_made"] or "", reverse=True)
        else:
            rows.sort(key=lambda d: (d["position"], d["slug"]))
        return rows

    def check(self, kind, doc):
        try:
            d = json.loads(MODELS[kind](**doc).model_dump_json())
        except ValidationError as ex:
            raise Problem("; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in ex.errors())) from None
        if kind == "recipe":
            if d["last_made"] and d["last_made"] > today().isoformat():
                raise Problem("last_made: that date is in the future")
            known = {r["slug"] for r in self.q("SELECT slug FROM records WHERE kind='equipment'")}
            bad = [g for g in d["gear"] if g not in known]
            if bad:
                raise Problem(f"gear: no such equipment {', '.join(bad)}. Use slugs from the equipment list: {', '.join(sorted(known))}")
            d["gear"] = list(dict.fromkeys(d["gear"]))
        if kind == "plan":
            known = {r["slug"] for r in self.q("SELECT slug FROM records WHERE kind='recipe'")}
            for day in d["days"]:
                day["meals"] = list(dict.fromkeys(day["meals"]))
                if bad := [m for m in day["meals"] if m not in known]:
                    raise Problem(f"meals: no recipe called {', '.join(bad)}. Use slugs from search_recipes.")
        return d

    def _write(self, kind, slug, doc, archived, who, via, action, summary, cook_id=None):
        cur = self.one("SELECT * FROM records WHERE kind=? AND slug=?", kind, slug)
        v = (cur["version"] if cur else 0) + 1
        at, after = now(), json.dumps({"doc": doc, "archived": bool(archived)}, ensure_ascii=False)
        before = json.dumps({"doc": json.loads(cur["doc"]), "archived": bool(cur["archived"])}, ensure_ascii=False) if cur else None
        self.db.execute("INSERT INTO records VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(kind,slug) DO UPDATE SET doc=excluded.doc, archived=excluded.archived, version=excluded.version, updated_at=excluded.updated_at, who=excluded.who, via=excluded.via",
                        (kind, slug, json.dumps(doc, ensure_ascii=False), int(archived), v, at, who, via))
        self.db.execute("INSERT INTO changes (at,kind,slug,who,via,action,summary,before,after,version,cook_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (at, kind, slug, who, via, action, summary, before, after, v, cook_id))
        return self.get(kind, slug)

    def create(self, kind, doc, who, via, slug=None):
        with self.tx():
            d = self.check(kind, doc)
            name = d.get("title") or d["name"]
            slug = slug or slugify(name)
            if not slug:
                raise Problem("The name needs at least one letter or number.")
            if old := self.get(kind, slug):
                raise Problem(f"There is already one called {name} ({slug})" + (", in the archive. Restore it instead." if old["archived"] else ". Update that one, or use a different name."))
            return self._write(kind, slug, d, False, who, via, "create", f"Added {name}")

    def update(self, kind, slug, fields, version, who, via, action="update", summary=None, cook_id=None):
        """Only the fields given change. `version` must be the one the caller read, so nobody overwrites a change they never saw."""
        with self.tx():
            cur = self.get(kind, slug)
            if not cur:
                raise Problem(f"No {kind} called {slug}.")
            if cur["archived"]:
                raise Problem("That one is in the archive. Restore it before changing it.")
            if version is not None and version != cur["version"]:
                raise Problem(f"Someone changed this since you read it (it is now version {cur['version']}, you had {version}). Read it again, then redo the change.")
            old = {k: cur[k] for k in MODELS[kind].model_fields}
            new = self.check(kind, {**old, **fields})
            changed = [k for k in new if new[k] != old[k]]
            if not changed and cook_id is None:
                return cur
            return self._write(kind, slug, new, False, who, via, action, summary or "Changed " + ", ".join(k.replace("_", " ") for k in changed), cook_id)

    def archive(self, kind, slug, yes, who, via):
        with self.tx():
            cur = self.get(kind, slug)
            if not cur:
                raise Problem(f"No {kind} called {slug}.")
            if cur["archived"] == yes:
                return cur
            return self._write(kind, slug, {k: cur[k] for k in MODELS[kind].model_fields}, yes, who, via, "archive" if yes else "restore",
                               "Moved to the archive" if yes else "Brought back from the archive")

    def save_plan(self, week, fields, version, who, via, summary):
        """A week's plan. version 0 means the person saw an empty week; if someone planned it meanwhile, they are told."""
        with self.tx():
            cur = self.get("plan", week)
            if not cur:
                if version:
                    raise Problem("That week's plan has gone. Open it again.")
                from plan import blank
                return self._write("plan", week, self.check("plan", {**blank(), **fields}), False, who, via, "create", summary)
            if cur["archived"]:
                if version != cur["version"]:
                    raise Problem("Someone changed this week since you opened it. Open it again, then redo the change.")
                return self._write("plan", week, self.check("plan", {**{k: cur[k] for k in Plan.model_fields}, **fields}), False, who, via, "update", summary)
            return self.update("plan", week, fields, version, who, via, summary=summary)

    def cook(self, slug, date, verdict, note, who, via):
        with self.tx():
            cur = self.get("recipe", slug)
            if not cur or cur["archived"]:
                raise Problem(f"No recipe called {slug}.")
            if date > today():
                raise Problem("That date is in the future.")
            if len(note) > 1500:
                raise Problem("Keep the note under 1,500 characters.")
            cid = self.db.execute("INSERT INTO cooked (slug,date,who,verdict,note) VALUES (?,?,?,?,?)", (slug, date.isoformat(), who, verdict, note)).lastrowid
            f = {"last_made": max(date.isoformat(), cur["last_made"] or "")}
            if verdict:
                f["status"] = verdict
            elif cur["status"] == "untested":
                f["status"] = "open"
            return self.update("recipe", slug, f, None, who, via, "cooked", f"Made on {date:%B} {date.day}" + (f": {STATUS[verdict].lower()}" if verdict else ""), cid)

    def cooks(self, slug):
        return self.q("SELECT * FROM cooked WHERE slug=? ORDER BY date DESC, id DESC", slug)

    def changes(self, kind=None, slug=None, limit=50):
        if slug:
            return self.q("SELECT * FROM changes WHERE kind=? AND slug=? ORDER BY id DESC LIMIT ?", kind, slug, limit)
        return self.q("SELECT * FROM changes WHERE who NOT IN ('import','MyKitchen') ORDER BY id DESC LIMIT ?", limit)

    def undo(self, change_id, who, via):
        """Put a record back to how it was before one change. Only its latest change, so undo never quietly drops newer work."""
        with self.tx():
            c = self.one("SELECT * FROM changes WHERE id=?", change_id)
            if not c:
                raise Problem("No such change.")
            cur = self.get(c["kind"], c["slug"])
            if cur["version"] != c["version"]:
                raise Problem("There are newer changes to this one. Undo the newest first.")
            if c["cook_id"]:
                self.db.execute("DELETE FROM cooked WHERE id=?", (c["cook_id"],))
            b = json.loads(c["before"]) if c["before"] else {"doc": json.loads(c["after"])["doc"], "archived": True}
            return self._write(c["kind"], c["slug"], b["doc"], b["archived"], who, via, "undo", f"Undid: {c['summary']}")

    def set_avoids(self, pid, text):
        items = list(dict.fromkeys(" ".join(l.lower().split()) for l in text.splitlines() if l.strip()))
        if len(items) > 30 or any(len(i) > 60 or len(i) < 2 for i in items):
            raise Problem("Keep it to 30 things, a few words each.")
        with self.tx() as db:
            db.execute("UPDATE people SET avoids=? WHERE id=?", (json.dumps(items, ensure_ascii=False), pid))

    def household(self):
        return [{"id": p["id"], "name": p["name"], "avoids": json.loads(p["avoids"])} for p in self.q("SELECT * FROM people ORDER BY id")]
