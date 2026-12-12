"""The week's plan: reading ingredients, the shopping list, prep day, filling nights, the pages and the assistant tools. Run: venv/bin/python tests/test_plan.py"""
import datetime as dt, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent; PY = sys.executable
tmp = tempfile.mkdtemp(); P = "http://localhost:9899"; HOME = "http://127.0.0.1:9898"
env = {**os.environ, "KITCHEN_DATA": tmp, "KITCHEN_URL": P, "KITCHEN_HOME_PORT": "9898", "KITCHEN_PORT": "9899", "KITCHEN_OURGROCERIES_URL": "http://127.0.0.1:9897"}
n = [0, 0]
def ok(name, v, extra=""):
    n[0 if v else 1] += 1
    if not v: print("FAIL", name, str(extra)[:600])

# ---------- the parts, without a server ----------
os.environ["KITCHEN_DATA"] = tmp; sys.path.insert(0, str(ROOT / "app"))
import plan as P_
from fractions import Fraction as F
ok("week starts Sunday", P_.week_of(dt.date(2026, 12, 12)) == dt.date(2026, 12, 6) and P_.week_of(dt.date(2026, 12, 13)) == dt.date(2026, 12, 13))
ok("only Sundays are weeks", P_.parse_week("2026-12-13") and not P_.parse_week("2026-12-14") and not P_.parse_week("nope") and not P_.parse_week("1900-01-07"))
ok("week name", P_.week_name(dt.date(2026, 12, 27)) == "December 27 to January 2" and P_.week_name(dt.date(2026, 12, 13)) == "December 13 to 19")
cases = {
    "2 large eggs": [("eggs", F(2), None)], "Eggs, 5 large": [("Eggs", F(5), None)], "1½ cups milk": [("milk", F(3, 2), "cup")],
    "Olive oil, 2 tbsp": [("Olive oil", F(2), "tbsp")], "2 cloves garlic, minced (or 1/2 tsp garlic powder)": [("garlic", F(2), "clove")],
    "Garlic, 3 cloves, minced": [("Garlic", F(3), "clove")], "Salt + pepper": [("Salt", None, None), ("pepper", None, None)],
    "12 small flour or corn tortillas": [("flour tortillas", F(12), None)], "2 Tbsp honey or brown sugar": [("honey", F(2), "tbsp")],
    "Zest of 1 orange (optional)": [("orange", F(1), None)], "1 package (9 oz) cooked chicken thighs": [("cooked chicken thighs", F(1), "package")],
    "~3 inches of water in saucepan": [], "Shredded cheese": [("Shredded cheese", None, None)], "1.5 cups shredded cheddar": [("shredded cheddar", F(3, 2), "cup")],
}
for line, want in cases.items():
    got = [(a, b, c) for a, b, c, _, _ in P_.read_line(line)]
    ok(f"reads {line!r}", got == want, got)
ok("range kept as text", P_.read_line("7–9 cups broth")[0][3] == "7–9 cups")
ok("amounts", P_.amount_text(F(3, 2), "cup") == "1½ cups" and P_.amount_text(F(1, 4), "tsp") == "¼ tsp" and P_.amount_text(F(14), None) == "14" and P_.amount_text(F(2), "box") == "2 boxes")
ok("aisles", [P_.aisle(x, x) for x in ("salt", "frozen spinach", "carrots", "chicken thighs", "eggs", "flour tortillas", "chicken broth", "cream of mushroom soup")]
   == ["Check the cupboard first", "Frozen", "Fruit and vegetables", "Meat and fish", "Dairy and eggs", "Bread and tortillas", "Pantry and cans", "Pantry and cans"])

R = lambda slug, title, ing, **k: {"slug": slug, "title": title, "kind": k.get("kind", "dinner"), "status": k.get("status", "tested"), "serves": k.get("serves", "4"), "total_time": k.get("t", "25 min"), "active_time": "",
                                  "ingredients": ing, "steps": k.get("steps", "Cook it."), "notes": k.get("notes", ""), "next_time": "", "gear": k.get("gear", []), "last_made": k.get("made"), "archived": False}
rs = {r["slug"]: r for r in (
    R("soup", "Meatball Soup", "Carrots, 2 medium, diced\nBroth, 8 cups\nFrozen spinach, 1 cup, thawed\n2 large eggs\nSalt, to taste", serves="6", notes="## Notes\n- Freezes well for up to 3 months."),
    R("stir", "Chicken Stir-Fry", "1 lb chicken, cubed\n7 cups broth\n# Sauce\n2 tbsp soy sauce\nWhite rice, for serving\nEggs, 3 large", t="20 min", made="2026-01-01"),
    R("roast", "Sunday Roast", "1 roast\nPotatoes, 2 lb", t="3 hr", made="2025-01-01"),
    R("tacos", "Slow Cooker Tacos", "2 lb chicken thighs\n12 small flour or corn tortillas", t="6 hr", gear=["crock-pot"], status="untested"),
    R("oats", "Overnight Oats", "1 cup oats", kind="breakfast"))}
wk = dt.date(2026, 12, 13)
pl = P_.blank(); pl["days"][1]["meals"] = ["soup"]; pl["days"][3]["meals"] = ["stir"]; pl["days"][3]["tag"] = "quick"; pl["days"][4]["meals"] = ["roast"]; pl["days"][4]["tag"] = "quick"
pl["days"][5]["tag"] = "leftovers"; pl["days"][5]["meals"] = ["tacos"]; pl["extras"] = "Milk\n- paper towels"
g = {x["aisle"]: {i["name"]: i for i in x["items"]} for x in P_.groceries(pl, rs, wk)}
ok("eggs added up", g["Dairy and eggs"]["Eggs"]["amount"] == "5" and g["Dairy and eggs"]["Eggs"]["for"] == ["Meatball Soup (Mon)", "Chicken Stir-Fry (Wed)"], g.get("Dairy and eggs"))
ok("broth added up", g["Pantry and cans"]["Broth"]["amount"] == "15 cups", g["Pantry and cans"])
ok("extras first", list(g)[0] == "Also on the list" and "paper towels" in g["Also on the list"] and "Milk" in g["Also on the list"])
ok("cupboard last", list(g)[-1] == "Check the cupboard first" and "Salt" in g["Check the cupboard first"])
w = P_.warnings(pl, rs)
ok("quick night warns about a long dish", any("Sunday Roast takes 180 min" in x for x in w.get(4, [])) and 3 not in w, w)
ok("leftovers night with a dish warns", any("marked leftovers" in x for x in w.get(5, [])), w)
pr = P_.prep(pl, rs, wk); kinds = [j["kind"] for j in pr["jobs"]]; texts = " | ".join(j["text"] for j in pr["jobs"])
ok("prep: chop, sauce, rice, tip", kinds[0] == "chop" and "mix" in kinds and "cook" in kinds and "tip" in kinds and "Mix the sauce" in texts and "rice" in texts and "Freezes well" in texts, pr)
ok("prep: chop list names dishes", any("carrots for Meatball Soup (Mon)" in x for x in pr["jobs"][0]["list"]) and any("chicken for Chicken Stir-Fry (Wed)" in x for x in pr["jobs"][0]["list"]), pr["jobs"][0])
ok("thaw the night before", pr["thaw"] == [{"day": 0, "text": "Move the frozen spinach to the fridge to thaw for Meatball Soup tomorrow"}], pr["thaw"])
pl2 = P_.blank(); pl2["prep_day"] = 3; pl2["days"][1]["meals"] = ["stir"]
ok("prep skips dinners before the prep day", not P_.prep(pl2, rs, wk)["jobs"])
ok("late suits the slow cooker", P_.fits(rs["tacos"], "late") and not P_.fits(rs["roast"], "late") and P_.fits(rs["stir"], "quick") and not P_.fits(rs["roast"], "quick"))
ok("ideas: tested first, oldest first", [r["slug"] for r in P_.suggest(rs, "")] == ["soup", "roast", "stir", "tacos"], [r["slug"] for r in P_.suggest(rs, "")])
f0 = P_.blank(); f0["days"][2]["tag"] = "quick"; f0["days"][6]["tag"] = "out"; f0["days"][0]["meals"] = ["roast"]
new, said, left = P_.fill(f0, rs)
ok("fill keeps what is there", new["days"][0]["meals"] == ["roast"] and new["days"][6] == f0["days"][6], new["days"])
ok("fill puts a batch dish before a leftovers night, not on a quick one", new["days"][3]["meals"] == ["soup"] and new["days"][2]["tag"] == "quick" and new["days"][4]["tag"] == "leftovers" and new["days"][4]["note"] == "Leftover Meatball Soup", (new["days"], said))
ok("fill: quick night gets a quick dish", new["days"][2]["meals"] == ["stir"], new["days"][2])
ok("fill: no repeats, tells what is left", sorted(s for d in new["days"] for s in d["meals"]) == ["roast", "soup", "stir", "tacos"] and left == ["Friday"] and said[0].startswith("Monday"), (new["days"], left, said))
ok("fill did not touch the input", f0["days"][1]["meals"] == [])
lo = P_.leftovers_from(new, rs, 4); ok("leftovers from", lo and lo[0]["slug"] == "soup" and lo[1] == 3)
ok("describe", P_.describe(P_.blank(), pl).startswith("Planned the week") and P_.describe(pl, {**pl, "prep_day": 2}) == "the prep day")

# ---------- the app ----------
subprocess.run([PY, ROOT / "tests/fixture.py", tmp], check=True)
srv = subprocess.Popen([PY, ROOT / "app/server.py"], env=env); fog = subprocess.Popen([PY, ROOT / "tests/fake_ourgroceries.py", "9897"])
link = lambda who: subprocess.run([PY, ROOT / "app/manage.py", "link", who], env=env, capture_output=True, text=True).stdout.strip()
class C:
    def __init__(s): s.c = None; s.h = httpx.Client(follow_redirects=False, timeout=30)
    def _k(s): return {"cookie": f"__Host-kitchen={s.c}"} if s.c else {}
    def get(s, u, **k): return s.h.get(P + u, headers=s._k(), **k)
    def post(s, u, d=None, **k):
        r = s.h.post(P + u, data=d or {}, headers={**s._k(), "origin": P}, **k)
        if m := re.search(r"__Host-kitchen=([^;]+)", r.headers.get("set-cookie", "")): s.c = m[1]
        return r
def call(tok, tool, **a):
    r = httpx.post(P + "/mcp", timeout=30, headers={"accept": "application/json, text/event-stream", "content-type": "application/json", "authorization": f"Bearer {tok}"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": a}}).json()["result"]
    t = r["content"][0]["text"] if r["content"] else ""
    return (r.get("isError", False), t if r.get("isError") else json.loads(t))
try:
    for _ in range(100):
        try: httpx.get(P + "/healthz"); break
        except httpx.HTTPError: time.sleep(0.1)
    import store
    today = store.today(); wk = P_.week_of(today); W = wk.isoformat(); ti = (today.weekday() + 1) % 7
    a = C(); L = link("sam").replace(P, ""); a.post(L, {"pin": "482915", "pin2": "482915"}); a.post("/unlock", {"pin": "482915"})
    r = a.get("/plan/"); ok("this week", r.status_code == 303 and r.headers["location"] == f"/plan/{W}/", r.headers.get("location"))
    t = a.get(f"/plan/{W}/").text; ok("empty week", "Nothing planned yet" in t and "Plan the week" in t and "Fill the empty nights" in t and 'aria-current="page">This week' in t, t[:300])
    ok("not a Sunday", a.get("/plan/2026-12-14/").status_code == 404)
    form = {"version": "0", "prep_day": "0", "extras": "Milk\nPaper towels", "note": "Busy week",
            f"d{ti}-0": "italian-meatball-soup", f"t{(ti + 1) % 7}": "quick", f"d{(ti + 1) % 7}-0": "crockpot-lasagna-soup", f"t{(ti + 3) % 7}": "leftovers", f"n{(ti + 3) % 7}": "Soup again"}
    ok("edit form", "Plan the week of" in a.get(f"/plan/{W}/edit").text)
    r = a.post(f"/plan/{W}/edit", form); ok("saved", r.status_code == 303, r.text[:300])
    t = a.get(f"/plan/{W}/").text
    ok("week shows", "Italian Meatball Soup" in t and "Quick night" in t and "Crockpot Lasagna Soup takes 180 min" in t and "Soup again" in t and "Busy week" in t, t)
    ok("shopping list", "Paper towels" in t and "Frozen meatballs" in t and "Check the cupboard first" in t and 'data-shop="' + W in t)
    ok("prep", "Sunday prep" in t, re.findall(r'<h2>[^<]*prep</h2>', t))
    ok("stale save refused", a.post(f"/plan/{W}/edit", form).status_code == 400)
    ok("unknown dish refused", a.post(f"/plan/{W}/edit", {**form, "version": "1", "d0-1": "nope"}).status_code == 400)
    ok("tonight on home", "Tonight</span>" in a.get("/").text and "Italian Meatball Soup" in a.get("/").text.split("Tonight</span>")[1][:400])
    ok("visitor home has no tonight", "Tonight</span>" not in httpx.get(P + "/").text)
    dishes = t.count('class="day__dish"'); r = a.post(f"/plan/{W}/fill"); ok("fill", r.status_code == 303 and "did=1" in r.headers["location"], r.text[:300])
    t = a.get(f"/plan/{W}/?did=1").text; ok("fill says what it did", "Filled in" in t and "Asian-Glazed Chicken" in t, re.findall(r'role="status"><p>([^<]*)', t))
    t = a.get("/changes").text; ok("in what changed", "Dinners for the week of" in t and f'/plan/{W}/' in t)
    cid = int(re.findall(r'action="/undo/(\d+)"', t)[0]); ok("undo the fill", a.post(f"/undo/{cid}").status_code == 303 and a.get(f"/plan/{W}/").text.count('class="day__dish"') == dishes)
    nxt = (wk + dt.timedelta(days=7)).isoformat()
    t = a.get(f"/plan/{nxt}/").text; ok("next week offers last week", "Start from last week" in t)
    ok("repeat", a.post(f"/plan/{nxt}/repeat").status_code == 303 and "Italian Meatball Soup" in a.get(f"/plan/{nxt}/").text)
    ok("repeat only into an empty week", a.post(f"/plan/{nxt}/repeat").status_code == 400)
    ok("home door reads the week", httpx.get(f"{HOME}/plan/{W}/").status_code == 200 and "Italian Meatball Soup" in httpx.get(f"{HOME}/plan/{W}/").text and "Fill the empty nights" not in httpx.get(f"{HOME}/plan/{W}/").text)
    # OurGroceries
    ok("no button until connected", "Send to OurGroceries" not in a.get(f"/plan/{W}/").text and "Connect it and the week" in a.get("/you").text)
    r = a.post("/you/og", {"email": "cook@example.com", "password": "wrong", "list": ""}); ok("wrong password", r.status_code == 400 and "didn’t accept" in r.text, r.text[-400:])
    r = a.post("/you/og", {"email": "cook@example.com", "password": "right", "list": "Nope"}); ok("no such list", r.status_code == 400 and "Groceries, Costco." in r.text, r.status_code)
    r = a.post("/you/og", {"email": "cook@example.com", "password": "right", "list": "costco"}); ok("connected", r.status_code == 200 and "goes to your Costco list" in r.text)
    ok("login kept private", oct((Path(tmp) / "ourgroceries.json").stat().st_mode & 0o777) == "0o600" and "right" not in a.get("/you").text)
    t = a.get(f"/plan/{W}/").text; ok("button", "Send to OurGroceries" in t and "your Costco list" in t)
    ok("home door has no button", "Send to OurGroceries" not in httpx.get(f"{HOME}/plan/{W}/").text)
    r = a.post(f"/plan/{W}/send", {"have": json.dumps(["frozen meatball"])}); ok("sent", r.status_code == 303 and "sent=" in r.headers["location"], r.text[-300:])
    c2 = {i["value"]: i for i in httpx.get("http://127.0.0.1:9897/state").json()["L2"]["items"]}
    ok("items landed with amounts and aisles", c2.get("Broth", {}).get("note") == "15 cups" and c2["Broth"]["categoryId"] == "C-b" and "Paper towels" in c2, c2)
    ok("ticked and cupboard stay behind", "Frozen meatballs" not in c2 and "Salt" not in c2 and "Olive oil" not in c2, list(c2))
    ok("crossed-off comes back, no duplicates", c2["Paper towels"]["crossedOff"] is False and sum(v.startswith("Paper towels") for v in c2) == 1)
    sent = int(re.search(r"sent=(\d+)", r.headers["location"])[1]); t = a.get(r.headers["location"].split("#")[0]).text
    ok("says what it did", f"Sent {sent} items to Costco in OurGroceries" in t, re.findall(r'role="status"><p>([^<]*)', t))
    r = a.post(f"/plan/{W}/send", {"have": "[]", "cupboard": "1"}); ok("second send adds only the new", "sent=" in r.headers.get("location", "") and int(re.search(r"already=(\d+)", r.headers["location"])[1]) == sent, r.headers.get("location"))
    c2 = [i["value"] for i in httpx.get("http://127.0.0.1:9897/state").json()["L2"]["items"]]; ok("cupboard when asked", "Salt" in c2 and "Frozen meatballs" in c2 and len(c2) == len(set(c2)), c2)
    ok("disconnect", a.post("/you/ogoff").status_code == 303 and not (Path(tmp) / "ourgroceries.json").exists() and "Send to OurGroceries" not in a.get(f"/plan/{W}/").text)
    ok("send when not connected", a.post(f"/plan/{W}/send", {"have": "[]"}).status_code == 400)
    # assistants
    key = re.search(r"Bearer (kitchen_[\w-]+)", a.post("/you/key", {"name": "Helper", "write": "1"}).text)[1]
    ro = re.search(r"Bearer (kitchen_[\w-]+)", a.post("/you/key", {"name": "Reader", "write": "0"}).text)[1]
    e_, r = call(ro, "get_meal_plan"); ok("agent reads the week", not e_ and r["week"] == W and r["version"] >= 1 and any(d["meals"] for d in r["days"]) and r["shopping"] and r["url"].endswith(f"/plan/{W}/"), r)
    ok("read-only can't plan", call(ro, "plan_meals", version=r["version"], nights=[])[0])
    later = (wk + dt.timedelta(days=14)); L2 = later.isoformat()
    e_, r = call(key, "plan_meals", version=0, week=(later + dt.timedelta(days=3)).isoformat(), nights=[{"date": L2, "kind_of_night": "late", "meals": ["crockpot-lasagna-soup"], "note": "Swim till 6"}], prep_day="Saturday", extras="Bread")
    ok("agent plans", not e_ and r["week"] == L2 and r["days"][0]["meals"][0]["slug"] == "crockpot-lasagna-soup" and r["days"][0]["kind_of_night"] == "late" and r["prep_day"] == "Saturday" and r["version"] == 1, r)
    ok("agent: no warning for a slow cooker on a late night", "warnings" not in r["days"][0], r["days"][0])
    ok("agent: ideas for empty nights", r["days"][1].get("ideas"), r["days"][1])
    ok("agent: outside the week", call(key, "plan_meals", version=1, week=L2, nights=[{"date": W, "meals": []}])[0])
    ok("agent: unknown dish", call(key, "plan_meals", version=1, week=L2, nights=[{"date": L2, "meals": ["nope"]}])[0])
    ok("agent: stale version", call(key, "plan_meals", version=0, week=L2, nights=[{"date": L2, "note": "x"}])[0])
    e_, r = call(key, "list_changes"); ok("agent sees plan changes", any(c["what"] == "plan" and c["by"] == "Sam via Helper" for c in r["changes"]), r)
finally:
    srv.kill(); fog.kill(); shutil.rmtree(tmp, ignore_errors=True)
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(bool(n[1]))
