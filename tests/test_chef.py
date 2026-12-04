"""The Sous Chef against a stand-in for Anthropic: who may use it, that it can't save, money, and failures. venv/bin/python tests/test_chef.py"""
import json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent; PY = sys.executable; tmp = tempfile.mkdtemp(); P = "http://localhost:9899"; GOOD = "sk-ant-api03-GOOD-test"
env = {**os.environ, "KITCHEN_DATA": tmp, "KITCHEN_URL": P, "KITCHEN_HOME_PORT": "9898", "KITCHEN_PORT": "9899", "KITCHEN_CHEF_BASE": "http://127.0.0.1:9897"}
subprocess.run([PY, ROOT / "tests/fixture.py", tmp], check=True)
fake = subprocess.Popen([PY, ROOT / "tests/fake_claude.py", "9897", tmp + "/calls"]); srv = subprocess.Popen([PY, ROOT / "app/server.py"], env=env)
n = [0, 0]
def ok(name, v, extra=""):
    n[0 if v else 1] += 1
    if not v: print("FAIL", name, str(extra)[:600])
class C:
    def __init__(s, who=None, pin=None):
        s.h = httpx.Client(base_url=P, timeout=40, headers={"origin": P}); s.c = None
        if who:
            L = subprocess.run([PY, ROOT / "app/manage.py", "link", who], env=env, capture_output=True, text=True).stdout.strip()
            r = s.h.post(L, data={"pin": pin, "pin2": pin}); s.c = re.search(r"__Host-kitchen=([^;]+)", r.headers["set-cookie"])[1]; s.h.headers["cookie"] = f"__Host-kitchen={s.c}"
    def get(s, u): return s.h.get(u)
    def post(s, u, **d): return s.h.post(u, data=d)
    def ask(s, text, cid=None, recipe=""):
        r = s.post(f"/chef/{cid}/say" if cid else "/chef", say=text, recipe=recipe)
        if r.status_code != 303: return None, r.text
        cid = int(r.headers["location"].rsplit("/", 1)[1]); live = s.get(f"/chef/{cid}/live").text
        return cid, s.get(f"/chef/{cid}/thread").text, live
calls = lambda: [json.loads(l) for l in Path(tmp, "calls").read_text().splitlines()]
try:
    for _ in range(100):
        try: httpx.get(P + "/healthz"); httpx.get("http://127.0.0.1:9897/x"); break
        except httpx.HTTPError: time.sleep(0.1)
    v = C()
    for u in ("/chef", "/chef/1", "/chef/1/thread", "/chef/1/live"): ok(f"visitor {u}", v.get(u).status_code == 401)
    ok("visitor cannot ask", v.post("/chef", say="hi").status_code == 401); t = v.get("/").text + v.get("/recipes/italian-meatball-soup/").text; ok("visitor sees no chef", "Sous Chef" not in t and "/chef" not in t)
    ok("home door has none", httpx.get("http://127.0.0.1:9898/chef").status_code == 404 and "Sous Chef" not in httpx.get("http://127.0.0.1:9898/recipes/italian-meatball-soup/").text)
    a, d = C("sam", "482915"), C("robin", "730164")
    ok("pin first", "Your PIN" in a.get("/chef").text and a.post("/chef", say="hi").status_code == 403); r = a.post("/unlock", pin="482915", to="/chef?recipe=italian-meatball-soup"); ok("back to the recipe", r.headers["location"] == "/chef?recipe=italian-meatball-soup"); d.post("/unlock", pin="730164")
    # ---- key and limit: Sam only
    ok("closed without key", "isn’t set up" in a.get("/chef").text and a.post("/chef", say="hi").status_code == 400)
    ok("robin has no key form", "/you/chefkey" not in d.get("/you").text and d.post("/you/chefkey", key=GOOD).status_code == 404 and d.post("/you/cheflimit", limit="99").status_code == 404)
    ok("nonsense key", a.post("/you/chefkey", key="hello").status_code == 400); ok("wrong key", "didn’t accept" in a.post("/you/chefkey", key="sk-ant-api03-nope").text and not Path(tmp, "anthropic_key").exists())
    for kk, say in (("sk-ant-admin01-x", "different kind"), ("sk-ant-oat01-x", "different kind"), ("sk-ant-usr-MASKED-abc", "hidden"), ("sk-ant-usr-ORG", "single workspace"), ("sk-ant-usr-ROLE", "role in its workspace")): ok("key " + kk, say in a.post("/you/chefkey", key=kk).text and not Path(tmp, "anthropic_key").exists())
    ok("personal key accepted", a.post("/you/chefkey", key="sk-ant-usr-GOOD").status_code == 303)
    ok("key saved", a.post("/you/chefkey", key=f" {GOOD}\n").status_code == 303); k = Path(tmp, "anthropic_key"); ok("key file private", k.read_text() == GOOD and oct(k.stat().st_mode)[-3:] == "600")
    ok("key never shown", GOOD not in a.get("/you").text); ok("bad limit", a.post("/you/cheflimit", limit="900").status_code == 400)
    # ---- a new recipe
    cid, th, live = a.ask("I have chicken and 30 minutes"); ok("streams", "event: text" in live and "event: doing" in live and "event: end" in live, live)
    ok("draft shown", "Skillet Chicken &amp; Spinach" in th and "Save it to the book" in th and "Watch the simmer" in th, th); ok("draft escaped", "<b>weeknight" not in th); ok("avoid warned", "Robin avoids black pepper" in th, th)
    q = calls()[-1]; b = q["body"]; ok("request shape", b["model"] == "claude-opus-5-5" and b["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in q["beta"] and b["output_config"]["effort"] == "medium" and b["cache_control"] and b["stream"], {x: b[x] for x in b if x not in ("system", "messages", "tools")})
    ok("knows the kitchen", all(x in b["system"] for x in ("cooktop", "Robin avoids black pepper", "italian-meatball-soup", "No open flame"))); ok("no way to write", {x["name"] for x in b["tools"]} == {"search_recipes", "get_recipe", "propose_recipe"})
    ok("thinking goes back whole", b["messages"][1]["content"][0].get("signature") == "sig1", b["messages"][1]); ok("tool told about pepper", "black pepper" in str(b["messages"][2]))
    ok("nothing saved yet", a.get("/recipes/skillet-chicken-spinach/").status_code == 404); did = re.search(rf"/chef/{cid}/draft/(\d+)", th)[1]
    ok("robin can't open or save sam's", d.get(f"/chef/{cid}").status_code == 404 and d.get(f"/chef/{cid}/thread").status_code == 404 and d.get(f"/chef/{cid}/live").status_code == 404 and d.post(f"/chef/{cid}/draft/{did}", **{"as": "new"}).status_code == 404)
    r = a.post(f"/chef/{cid}/draft/{did}", **{"as": "new"}); ok("saved by tap", r.status_code == 303 and r.headers["location"] == "/recipes/skillet-chicken-spinach/"); t = a.get("/recipes/skillet-chicken-spinach/").text; ok("untested, credited", "tag--untested" in t and "Sam through the Sous Chef" in t)
    ok("second tap is harmless", a.post(f"/chef/{cid}/draft/{did}", **{"as": "new"}).headers["location"] == "/recipes/skillet-chicken-spinach/"); a.ask("thanks", cid); ok("it hears about the save", "now the recipe skillet-chicken-spinach" in str([m for m in calls()[-1]["body"]["messages"] if m["role"] == "user"][-2:]))
    ok("history only grows", calls()[-1]["body"]["messages"][:3] == b["messages"][:3] and calls()[-1]["body"]["system"] == b["system"])
    # ---- changing one
    cid, th, _ = a.ask("Double it", recipe="italian-meatball-soup"); ok("recipe handed over", "We are talking about this recipe" in str(calls()[-3]["body"]["messages"][0])); ok("diff", "<del>Olive oil, 2 tbsp</del>" in th and "<ins>Olive oil, 4 tbsp</ins>" in th and "<ins>One more carrot</ins>" in th and "Update the recipe" in th, th)
    ok("only my words shown", "We are talking about" not in th); did = re.search(rf"/chef/{cid}/draft/(\d+)", th)[1]; r = a.post(f"/chef/{cid}/draft/{did}", **{"as": "change"}); t = a.get("/recipes/italian-meatball-soup/").text
    ok("updated", r.status_code == 303 and "One more carrot" in t and "Olive oil, 4 tbsp" in t and "Last made" in t); ok("verdict reset", "rhead" in t and "tag--open" in t.split("</header>")[1]); cg = re.search(r'/undo/(\d+)', a.get("/changes").text)[1]; a.post(f"/undo/{cg}"); t = a.get("/recipes/italian-meatball-soup/").text; ok("undo", "One more carrot" not in t and "tag--tested" in t.split("</header>")[1])
    cid, th, _ = a.ask("Double it", recipe="italian-meatball-soup"); did = re.search(rf"/chef/{cid}/draft/(\d+)", th)[1]; db = sqlite3.connect(tmp + "/kitchen.db")
    v0 = re.search(r'name="version" value="(\d+)"', a.get("/recipes/italian-meatball-soup/edit").text)[1]; db.execute("UPDATE records SET version=version+1 WHERE slug='italian-meatball-soup'"); db.commit()
    ok("stale draft refused", a.post(f"/chef/{cid}/draft/{did}", **{"as": "change"}).status_code == 400 and "has changed since" in a.get(f"/chef/{cid}/thread").text); ok("copy still fine", a.post(f"/chef/{cid}/draft/{did}", **{"as": "new"}).headers["location"] == "/recipes/italian-meatball-soup-2/")
    # ---- it gets things wrong
    ok("must read first", "Call get_recipe for it first" in a.ask("blind change")[1]); ok("bad gear bounced", "no such equipment" in a.ask("badgear")[1]); ok("search", "Found 2" in a.ask("search eggs")[1] or "Found" in a.ask("search eggs")[1])
    th = a.ask("salt?")[1]; ok("reply escaped", "<script>alert" not in th and "<strong>helps</strong>" in th, th); ok("refusal", "can’t help with that" in a.ask("refuse")[1]); c0 = len(calls()); ok("no endless loop", "round in circles" in a.ask("loop")[1] and len(calls()) - c0 == 7, len(calls()) - c0)
    ok("no credit", "out of credit" in a.ask("nocredit")[1]); s0 = db.execute("SELECT sum(dollars) FROM chef_spend").fetchone()[0]; cid, th, _ = a.ask("dropline please"); s1 = db.execute("SELECT sum(dollars) FROM chef_spend").fetchone()[0]; ok("dropped line", "msg--chef" not in th and "err" in th and s1 - s0 > 0.3, (th, s1 - s0)); ok("recovers after", "Salt it" in a.ask("ok and salt?", cid)[1])
    # ---- photos
    import base64 as b64
    png = (ROOT / "samples/plates/one-bowl-brownies.jpg").read_bytes(); big = Path(tmp, "big.jpg"); subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", ROOT / "samples/plates/one-bowl-brownies.jpg", "-vf", "scale=3000:2000", "-metadata", "comment=GPS-SECRET", big], check=True)
    def show(u, say, *pics, **k): return a.h.post(u, data={"say": say, **k}, files=[("pics", (f"p{i}.jpg", x, "image/jpeg")) for i, x in enumerate(pics)])
    r = show("/chef", "What can I make?", png, big.read_bytes()); c = int(r.headers["location"].rsplit("/", 1)[1]); a.get(f"/chef/{c}/live"); th = a.get(f"/chef/{c}/thread").text; m = calls()[-1]["body"]["messages"][0]["content"]
    ok("photos reach claude", [x["type"] for x in m] == ["image", "image", "text"] and "2 photo" in th, [x["type"] for x in m]); j = b64.b64decode(m[1]["source"]["data"]); w = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height:format_tags", "-of", "csv=p=0", "-i", "-"], input=j, capture_output=True).stdout.decode()
    ok("shrunk and stripped", w.startswith("1568,1045") and b"GPS-SECRET" not in j and "SECRET" not in w, w); ns = re.findall(rf'src="/chef/{c}/photo/([0-9a-f]+)"', th); ok("shown back", len(ns) == 2 and a.get(f"/chef/{c}/photo/{ns[0]}").headers["content-type"] == "image/jpeg")
    ok("photos private", d.get(f"/chef/{c}/photo/{ns[0]}").status_code == 404 and v.get(f"/chef/{c}/photo/{ns[0]}").status_code == 401 and a.get(f"/chef/{c}/photo/..%2f..%2fanthropic_key").status_code == 404 and a.get(f"/chef/1/photo/{ns[0]}").status_code == 404)
    show(f"/chef/{c}/say", "draft it", png); a.get(f"/chef/{c}/live"); q = calls()[-1]["body"]["messages"]; ok("photo to draft", "Save it to the book" in a.get(f"/chef/{c}/thread").text); ok("same bytes again", q[0]["content"] == m)
    r = show("/chef", "", png); c2 = int(r.headers["location"].rsplit("/", 1)[1]); a.get(f"/chef/{c2}/live"); ok("photo alone is enough", "What do you make of this?" in str(calls()[-1]["body"]["messages"][0]) and "A photo" in a.get(f"/chef/{c2}").text)
    F = lambda: len(list(Path(tmp, "chef_photos").glob("*"))); f0 = F(); ok("nothing at all", a.post("/chef", say=" ").status_code == 400); ok("four is too many", show("/chef", "x", png, png, png, png).status_code == 400); ok("not a picture", show("/chef", "x", b"#EXTM3U\nfile:///etc/passwd").status_code == 400); ok("one bad of two", show("/chef", "x", png, b"nope").status_code == 400); ok("too long with photo", show("/chef", "x" * 4001, png).status_code == 400); ok("no strays left", F() == f0, (f0, F()))
    r = show("/chef", "and this?", png, recipe="italian-meatball-soup"); c3 = int(r.headers["location"].rsplit("/", 1)[1]); a.get(f"/chef/{c3}/live"); ok("photo with a recipe", "We are talking about" in calls()[-1]["body"]["messages"][0]["content"][1]["text"]); a.post(f"/chef/{c}/remove"); ok("photos go with the conversation", not any(Path(tmp, "chef_photos", x + ".jpg").exists() for x in ns))
    # ---- one at a time, limits
    r = a.post("/chef", say="slow answer"); c = int(r.headers["location"].rsplit("/", 1)[1]); ok("busy", "still answering" in a.post(f"/chef/{c}/say", say="more").text and 'data-busy="1"' in a.get(f"/chef/{c}").text); ok("catch up later", "Salt it" in a.get(f"/chef/{c}/live").text.replace('"}\n\nevent: text\ndata: {"text": "', "") and "Salt it" in a.get(f"/chef/{c}/thread").text)
    ok("too long", a.post("/chef", say="x" * 4001).status_code == 400); one = db.execute("SELECT dollars FROM chef_spend ORDER BY id LIMIT 1").fetchone()[0]; ok("cost sum", abs(one - (1000 * 4 + 500 * 20 + 2000 * 5 + 5000 * .2) / 1e6) < 1e-9, one)
    a.post("/you/cheflimit", limit="1"); db.execute("INSERT INTO chef_spend (month,person,chat,dollars,usage,at) SELECT month,'sam',0,0.9,'{}',at FROM chef_spend LIMIT 1"); db.commit(); c0 = len(calls()); ok("limit stops it", "spending limit" in a.get("/chef").text and a.post("/chef", say="hi").status_code == 400 and len(calls()) == c0)
    a.post("/you/cheflimit", limit="50"); sp = db.execute("SELECT sum(dollars) FROM chef_spend").fetchone()[0]; cid = a.ask("salt")[0]; db.execute("UPDATE chats SET system=system || ? WHERE id=?", ("x" * 900000, cid)); db.commit(); a.post("/you/cheflimit", limit=f"{sp + 1.5:.2f}"); c0 = len(calls()); th = a.ask("and more?", cid)[1]; ok("a huge conversation is priced first", "could go past" in th and len(calls()) == c0, (th[-300:], len(calls()) - c0)); a.post("/you/cheflimit", limit="50")
    a.post("/you/person", who="Kit"); K = C("kit", "918273"); K.post("/unlock", pin="918273"); kc = K.ask("salt")[0]; r = K.post("/chef", say="slow one"); ok("not while it's answering", a.post("/you/person/kit/remove").status_code == 400 and K.get("/chef").status_code == 200); K.get(r.headers["location"] + "/live"); ok("removed with conversations", a.post("/you/person/kit/remove").status_code == 303 and not db.execute("SELECT 1 FROM chats WHERE person='kit'").fetchone() and not db.execute("SELECT 1 FROM chat_log WHERE chat=?", (kc,)).fetchone())
    cid = a.ask("salt")[0]; a.post(f"/chef/{cid}/remove"); ok("deleted", a.get(f"/chef/{cid}").status_code == 404 and not db.execute("SELECT 1 FROM chat_log WHERE chat=?", (cid,)).fetchone())
    ok("key not in database", GOOD not in "\n".join(db.iterdump())); a.post("/you/chefoff"); ok("switched off", not k.exists() and a.post("/chef", say="hi").status_code == 400)
    # ---- someone else pays: the limit is in the settings, and the owner's page can't touch it or the key
    srv.terminate(); srv.wait(10); env["KITCHEN_CHEF_LIMIT"] = "3"; srv = subprocess.Popen([PY, ROOT / "app/server.py"], env=env)
    for _ in range(100):
        try: httpx.get(P + "/healthz"); break
        except httpx.HTTPError: time.sleep(0.1)
    cli = lambda key: subprocess.run([PY, ROOT / "app/manage.py", "chef-key"], env=env, input=key, capture_output=True, text=True)
    t = a.get("/you").text; ok("hosted: no forms", "of $3.00" in t and "not switched on yet" in t and "/you/chef" not in t, t[-900:]); ok("hosted: says who", "whoever runs this kitchen’s server can add." in a.get("/chef").text)
    ok("hosted: bad key refused", cli("sk-ant-api03-nope").returncode == 1 and not k.exists()); r = cli(GOOD + "\n"); ok("hosted: key from the server", r.returncode == 0 and "up to $3" in r.stdout and GOOD not in r.stdout + r.stderr and k.read_text() == GOOD and oct(k.stat().st_mode)[-3:] == "600", r)
    for w, f in (("cheflimit", {"limit": "99"}), ("chefkey", {"key": "sk-ant-usr-GOOD"}), ("chefoff", {})): ok("hosted: owner can't " + w, a.post("/you/" + w, **f).status_code == 404)
    ok("hosted: untouched", k.read_text() == GOOD and "of $3.00" in a.get("/you").text); db.execute("DELETE FROM chef_spend"); db.commit(); ok("hosted: works", "Salt it" in (a.ask("salt")[1] or "")); db.execute("INSERT INTO chef_spend (month,person,chat,dollars,usage,at) SELECT month,'sam',0,2.9,'{}',at FROM chef_spend LIMIT 1"); db.commit(); ok("hosted: limit holds", a.post("/chef", say="hi").status_code == 400 and "whoever runs" in a.get("/chef").text); cli(""); ok("hosted: erased", not k.exists())
    ok("hosted: silly limit refused", subprocess.run([PY, ROOT / "app/server.py"], env={**env, "KITCHEN_CHEF_LIMIT": "lots"}, capture_output=True, timeout=20).returncode == 1)
finally:
    srv.terminate(); fake.kill(); srv.wait(10); shutil.rmtree(tmp, ignore_errors=True)
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(bool(n[1]))
