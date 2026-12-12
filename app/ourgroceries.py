"""Sending the week's shopping to an OurGroceries list.
OurGroceries has no public API. This speaks the private one its own web app uses (as the community libraries do), so it can break
if they change it. The account's email and password are kept in <data>/ourgroceries.json, readable by the app's user only."""
import json, os, re

import httpx

from store import Problem

BASE = os.environ.get("KITCHEN_OURGROCERIES_URL", "https://www.ourgroceries.com").rstrip("/")  # tests point this at a stand-in
COOKIE = "ourgroceries-auth"


def _norm(s):
    return " ".join(re.sub(r"\([^)]*\)", "", s).lower().split())


class Session:
    def __init__(self, email, password):
        self.h = httpx.Client(timeout=20, follow_redirects=False, headers={"user-agent": "MyKitchen"})
        try:
            r = self.h.post(f"{BASE}/sign-in", data={"emailAddress": email, "password": password, "action": "sign-in"})
            if COOKIE not in self.h.cookies:
                raise Problem("OurGroceries didn’t accept that email and password.")
            page = self.h.get(f"{BASE}/your-lists/").text
            m = re.search(r'g_teamId = "(.*?)";', page)
            if not m:
                raise Problem("OurGroceries signed in but its page has changed, so the kitchen can’t find your lists. The connection needs updating.")
            self.team = m[1]
        except httpx.HTTPError:
            self.h.close()
            raise Problem("Couldn’t reach OurGroceries. Try again in a minute.") from None
        except Problem:
            self.h.close()
            raise

    def close(self):
        self.h.close()

    def call(self, command, **k):
        try:
            r = self.h.post(f"{BASE}/your-lists/", json={"command": command, "teamId": self.team, **k})
            r.raise_for_status()
            return json.loads(r.text or "{}")
        except (httpx.HTTPError, ValueError):
            raise Problem("OurGroceries didn’t answer the way the kitchen expects. Nothing more was sent; try again, and if it keeps failing the connection needs updating.") from None

    def lists(self):
        d = self.call("getLists", knownLists=[])
        return [{"id": x["id"], "name": x["name"]} for x in d.get("lists") or d.get("shoppingLists") or [] if x.get("listType", "SHOPPING") == "SHOPPING"]

    def items(self, list_id):
        return (self.call("getList", listId=list_id).get("list") or {}).get("items") or []

    def add(self, list_id, value, note):
        cat = self.call("getItemCategory", itemName=value, note=note, guess=True, shareId=None, locale="en-US").get("categoryId")
        self.call("insertItem", listId=list_id, value=value, note=note, isFromRecipe=False, shareId=None, locale="en-US", **({"categoryId": cat} if cat else {}))

    def uncross(self, list_id, item_id):
        self.call("setItemCrossedOff", listId=list_id, itemId=item_id, crossedOff=False)


class OurGroceries:
    def __init__(self, data):
        self.file = data / "ourgroceries.json"

    def settings(self):
        try:
            return json.loads(self.file.read_text())
        except (OSError, ValueError):
            return None

    def on(self):
        return bool(self.settings())

    def connect(self, email, password, list_name):
        email, list_name = email.strip(), " ".join(list_name.split())
        if not email or not password:
            raise Problem("Fill in the email and password you use for OurGroceries.")
        s = Session(email, password)
        try:
            ls = s.lists()
        finally:
            s.close()
        if not ls:
            raise Problem("That OurGroceries account has no shopping lists yet. Make one in the app first.")
        pick = next((x for x in ls if x["name"].casefold() == list_name.casefold()), None) if list_name else ls[0]
        if not pick:
            raise Problem(f"There’s no list called {list_name}. Your lists: {', '.join(x['name'] for x in ls)}.")
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"email": email, "password": password, "list_id": pick["id"], "list": pick["name"]}, f)
        tmp.replace(self.file)
        return pick["name"]

    def disconnect(self):
        self.file.unlink(missing_ok=True)

    def send(self, items):
        """items: [(name, note)]. Adds what isn't already on the list, brings back what was crossed off. Returns (added, already, list name)."""
        c = self.settings()
        if not c:
            raise Problem("OurGroceries isn’t connected. The owner can connect it on their page.")
        s = Session(c["email"], c["password"])
        added = already = 0
        try:
            have = {}
            for it in s.items(c["list_id"]):
                have.setdefault(_norm(it.get("value", "")), it)
            for name, note in items:
                old = have.get(_norm(name))
                if old and not old.get("crossedOff"):
                    already += 1
                    continue
                if old:
                    s.uncross(c["list_id"], old["id"])
                else:
                    s.add(c["list_id"], name, note)
                have[_norm(name)] = {"crossedOff": False}
                added += 1
        finally:
            s.close()
        return added, already, c["list"]
