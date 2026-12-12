"""Sign-in, connector and misuse checks against a throwaway copy of the app. Run: venv/bin/python tests/test_security.py"""
import base64, hashlib, json, os, re, secrets, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import httpx

ROOT = Path(__file__).resolve().parent.parent; PY = sys.executable
tmp = tempfile.mkdtemp(); P = "http://localhost:9899"; HOME = "http://127.0.0.1:9898"
env = {**os.environ, "KITCHEN_DATA": tmp, "KITCHEN_URL": P, "KITCHEN_HOME_PORT": "9898", "KITCHEN_PORT": "9899"}
subprocess.run([PY, ROOT / "tests/fixture.py", tmp], check=True)
srv = subprocess.Popen([PY, ROOT / "app/server.py"], env=env)
n = [0, 0]
def ok(name, v, extra=""):
    n[0 if v else 1] += 1
    if not v: print("FAIL", name, extra)
link = lambda who: subprocess.run([PY, ROOT / "app/manage.py", "link", who], env=env, capture_output=True, text=True).stdout.strip()
class C:
    """A browser: one cookie, same-site posts."""
    def __init__(s): s.c = None; s.h = httpx.Client(follow_redirects=False, timeout=30)
    def _k(s): return {"cookie": f"__Host-kitchen={s.c}"} if s.c else {}
    def get(s, u, **k): return s.h.get(P + u, headers=s._k(), **k)
    def post(s, u, d=None, origin=P, **k):
        r = s.h.post(P + u, data=d or {}, headers={**s._k(), **({"origin": origin} if origin else {})}, **k)
        if m := re.search(r"__Host-kitchen=([^;]+)", r.headers.get("set-cookie", "")): s.c = m[1]
        return r
def rpc(tok, method, params=None, **hd):
    return httpx.post(P + "/mcp", timeout=30, headers={"accept": "application/json, text/event-stream", "content-type": "application/json", **({"authorization": f"Bearer {tok}"} if tok else {}), **hd},
                      json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
def call(tok, tool, **a):
    r = rpc(tok, "tools/call", {"name": tool, "arguments": a}).json()["result"]
    t = r["content"][0]["text"] if r["content"] else ""
    return (r.get("isError", False), t if r.get("isError") else json.loads(t))
try:
    for _ in range(100):
        try: httpx.get(P + "/healthz"); break
        except httpx.HTTPError: time.sleep(0.1)
    # ---- a stranger
    s = C()
    for u in ("/kitchen/", "/plan/", "/plan/2026-12-13/", "/plan/2026-12-13/edit", "/recipes/microwave-popcorn/history", "/recipes/microwave-popcorn/made", "/kitchen/cooktop/edit", "/img/kitchen-640.webp", "/changes", "/you", "/connect?req=x", "/recipes/new", "/nope", "/recipes/microwave-popcorn/edit"):
        r = s.get(u); ok(f"stranger {u}", r.status_code == 401 and not re.search("popcorn|cooktop", re.sub(r'href="/signin[^"]*"', "", r.text), re.I), r.status_code)
    GONE = re.compile(r"Pip\b|Juno|Robin\b|Initech|avoids|>Equipment<|/kitchen/|KitchenAid|/edit|/history|/made\"|/changes|We made this|Last changed", re.I)
    t = s.get("/"); slugs = set(re.findall(r'href="/recipes/([a-z0-9-]+)/"', t.text)); ok("visitor home", t.status_code == 200 and len(slugs) >= 14 and not GONE.search(t.text), GONE.findall(t.text)[:5])
    for x in slugs:
        t = s.get(f"/recipes/{x}/"); ok(f"visitor reads {x}", t.status_code == 200 and not GONE.search(t.text) and 'og:title' in t.text, (t.status_code, GONE.findall(t.text)[:5]))
        ld = json.loads(re.search(r'ld\+json">(.*?)</script>', t.text)[1]); ok(f"importable {x}", ld["recipeIngredient"] and ld["recipeInstructions"] and ("image" not in ld or s.get(ld["image"][0].replace(P, "")).headers["content-type"] == "image/jpeg"))
    t = s.get("/recipes/perfect-poached-egg/").text; ok("cut cleanly", "3:30 = slightly jammy | 4:00" in t)
    t = s.get("/recipes/crockpot-lasagna-soup/").text; ok("credit kept, name cut", "cooks.example.com" in t and "Field-tested 2026-01-24" in t and "Initech" not in t)
    t = s.get("/recipes/asian-glazed-chicken/").text; ok("sentence cut", "sriracha for heat." in t and "Keep mild" not in t)
    ok("stranger post", s.post("/recipes/microwave-popcorn/archive").status_code == 401)
    ok("stranger mcp", rpc(None, "tools/list").status_code == 401 and "resource_metadata" in rpc(None, "tools/list").headers.get("www-authenticate", ""))
    ok("bad token", rpc("kitchen_nope", "tools/list").status_code == 401)
    ok("wrong host", httpx.get("http://127.0.0.1:9899/healthz").status_code == 421)
    ok("bad join", s.get("/join/abc").status_code == 410)
    h = s.get("/").headers; ok("headers", "frame-ancestors 'none'" in h["content-security-policy"] and "noindex" in h["x-robots-tag"])
    # ---- home door: reads, never writes
    ok("home reads", httpx.get(HOME + "/recipes/microwave-popcorn/").status_code == 200)
    for m, u in (("POST", "/recipes/microwave-popcorn/archive"), ("GET", "/you"), ("GET", "/recipes/new"), ("POST", "/mcp"), ("GET", "/changes"), ("POST", "/undo/1"), ("POST", "/register"), ("GET", "/plan/2026-12-13/edit"), ("POST", "/plan/2026-12-13/fill")):
        r = httpx.request(m, HOME + u, headers={"origin": P}, follow_redirects=True); ok(f"home refuses {m} {u}", r.status_code in (403, 404, 405), r.status_code)
    # ---- adding devices
    L = link("sam").replace(P, ""); a = C()
    ok("link page", a.get(L).status_code == 200 and a.get(L).status_code == 200)
    ok("weak pin", a.post(L, {"pin": "123456", "pin2": "123456"}).status_code == 400 and a.c is None)
    ok("pins differ", a.post(L, {"pin": "482915", "pin2": "482916"}).status_code == 400)
    r = a.post(L, {"pin": "482915", "pin2": "482915"}); sc = r.headers.get("set-cookie", "")
    ok("joined", r.status_code == 303 and a.c and all(x in sc for x in ("Secure", "HttpOnly", "SameSite=lax")), sc)
    ok("link works once", C().get(L).status_code == 410)
    ok("device reads", a.get("/recipes/microwave-popcorn/").status_code == 200)
    ok("edit asks pin", "Your PIN" in a.get("/recipes/microwave-popcorn/edit").text)
    ok("post needs pin", a.post("/recipes/microwave-popcorn/archive").status_code == 403)
    ok("cross-site post", a.post("/unlock", {"pin": "482915"}, origin="https://evil.example").status_code == 403 and a.post("/unlock", {"pin": "482915"}, origin=None).status_code == 403)
    ok("wrong pin", a.post("/unlock", {"pin": "000001"}).status_code == 403)
    ok("open redirect", a.post("/unlock", {"pin": "482915", "to": "//evil.example/x"}).headers.get("location") == "/")
    ok("unlocked", "Save" in a.get("/recipes/microwave-popcorn/edit").text)
    # ---- editing
    V = lambda u: int(re.search(r'name="version" value="(\d+)"', a.get(u).text)[1])
    f = dict(title="Microwave Popcorn", kind="sides", status="tested", ingredients="1/4 cup kernels\n<script>alert(1)</script>\n[x](javascript:alert(1))\n[y](https://a.example/\"onmouseover=1)", steps="Pop it for 3 min", description="", notes="", version=V("/recipes/microwave-popcorn/edit"))
    ok("edit saves", a.post("/recipes/microwave-popcorn/edit", f).status_code == 303)
    t = a.get("/recipes/microwave-popcorn/").text
    ok("escaped", "<script>alert" not in t and 'href="javascript' not in t and "onmouseover=1\"" not in t and "&lt;script&gt;" in t)
    ok("stale edit refused", a.post("/recipes/microwave-popcorn/edit", {**f, "steps": "Other"}).status_code == 400)
    ok("bad file", a.post("/recipes/microwave-popcorn/edit", {**f, "version": V("/recipes/microwave-popcorn/edit")}, files={"photo_file": ("a.jpg", b"#EXTM3U\nfile:///etc/passwd", "image/jpeg")}).status_code == 400)
    img = (ROOT / "samples/plates/overnight-oats.jpg").read_bytes()
    ok("photo", a.post("/recipes/microwave-popcorn/edit", {**f, "version": V("/recipes/microwave-popcorn/edit")}, files={"photo_file": ("a.jpg", img, "image/jpeg")}).status_code == 303)
    m = re.search(r'/img/([a-z0-9-]+-640\.webp)', a.get("/recipes/microwave-popcorn/").text)[1]; ok("photo served", a.get("/img/" + m).headers["content-type"] == "image/webp")
    ok("img traversal", a.get("/img/..%2f..%2fkitchen.db").status_code == 404)
    old = [f.name for f in Path(tmp, "photos").glob("microwave-popcorn-*-640.webp") if f.name != m]; ok("old photo closed", old and all(C().get("/img/" + o).status_code == 401 for o in old), old)
    # ---- keeping one private
    z = {**f, "shared": "0", "version": V("/recipes/microwave-popcorn/edit")}; ok("set private", a.post("/recipes/microwave-popcorn/edit", z).status_code == 303)
    ok("private is gone for visitors", s.get("/recipes/microwave-popcorn/").status_code == 401 and "microwave-popcorn" not in s.get("/").text and s.get("/img/" + m).status_code == 401)
    ok("household still sees it", "Only your household" in a.get("/recipes/microwave-popcorn/").text)
    z = {**f, "shared": "1", "steps": "Pop it for Juno", "version": V("/recipes/microwave-popcorn/edit")}; a.post("/recipes/microwave-popcorn/edit", z); ok("a name in the method keeps it private", s.get("/recipes/microwave-popcorn/").status_code == 401 and "mentions Juno" in a.get("/recipes/microwave-popcorn/").text)
    z = {**f, "shared": "1", "version": V("/recipes/microwave-popcorn/edit")}; a.post("/recipes/microwave-popcorn/edit", z); ok("public again", s.get("/recipes/microwave-popcorn/").status_code == 200)
    # ---- keys for agents
    key = re.search(r"Bearer (kitchen_[\w-]+)", a.post("/you/key", {"name": "Helper", "write": "1"}).text)[1]
    ro = re.search(r"Bearer (kitchen_[\w-]+)", a.post("/you/key", {"name": "Reader", "write": "0"}).text)[1]
    tl = rpc(key, "tools/list").json()["result"]["tools"]; names = {x["name"] for x in tl}
    ok("tools", len(tl) == 15 and not any("delete" in x for x in names) and all(x.get("annotations") for x in tl), names)
    ok("agent told it is public", call(key, "get_recipe", slug="italian-meatball-soup")[1]["public"] is True); e_, r = call(key, "search_recipes", query="spinach"); ok("search", not e_ and r["count"] == 2, r)
    e_, r = call(key, "get_recipe", slug="italian-meatball-soup"); ver = r["version"]; ok("get + conflict", r["household_conflicts"] == ["Robin avoids black pepper"] and "photo" not in r, r.get("household_conflicts"))
    ok("read-only key reads", not call(ro, "list_equipment")[0])
    for t_, ar in (("update_recipe", dict(slug="italian-meatball-soup", version=ver, serves="6")), ("archive_recipe", dict(slug="italian-meatball-soup")), ("log_cooked", dict(slug="italian-meatball-soup")), ("undo_change", dict(change_id=1)), ("add_recipe", dict(title="Zz", kind="dinner", ingredients="aa", steps="bb")), ("save_equipment", dict(name="Wok")), ("archive_equipment", dict(slug="cooktop"))):
        e_, r = call(ro, t_, **ar); ok(f"read-only cannot {t_}", e_ and "only read" in r, r)
    e_, r = call(key, "update_recipe", slug="italian-meatball-soup", version=ver, serves="6"); ok("update", not e_ and r["serves"] == "6" and r["who_changed_it"] == "Sam via Helper" and "tubetti" in r["ingredients"].lower(), r)
    ok("stale version", call(key, "update_recipe", slug="italian-meatball-soup", version=ver, serves="9")[0])
    ok("missing recipe", call(key, "get_recipe", slug="nope")[0]); ok("bad gear", call(key, "update_recipe", slug="italian-meatball-soup", version=ver + 1, gear=["flamethrower"])[0])
    e_, r = call(key, "log_cooked", slug="mini-banana-strawberry-bread", verdict="tested", note="Kids loved it"); ok("cooked", r["status"] == "tested" and r["cooked"][0]["who"] == "Sam" and r["last_made"], r)
    ok("future date", call(key, "log_cooked", slug="mini-banana-strawberry-bread", date="2099-01-01")[0])
    cid = call(key, "list_changes", slug="mini-banana-strawberry-bread")[1]["changes"][0]["id"]
    ok("undo", not call(key, "undo_change", change_id=cid)[0]); r = call(key, "get_recipe", slug="mini-banana-strawberry-bread")[1]; ok("undone fully", r["status"] == "untested" and not r["cooked"] and r["last_made"] is None, r)
    e_, r = call(key, "add_recipe", title="Teriyaki Salmon", kind="dinner", ingredients="2 salmon fillets\nTeriyaki sauce", steps="Bake 12 min"); ok("add", not e_ and r["status"] == "untested" and r["household_conflicts"] == ["Robin avoids teriyaki sauce"], r)
    ok("duplicate", call(key, "add_recipe", title="Teriyaki salmon", kind="dinner", ingredients="aa", steps="bb")[0])
    ok("archive", not call(key, "archive_recipe", slug="teriyaki-salmon")[0] and call(key, "search_recipes", query="teriyaki")[1]["count"] == 0)
    ok("unarchive", call(key, "archive_recipe", slug="teriyaki-salmon", restore=True)[1]["slug"] == "teriyaki-salmon")
    e_, r = call(key, "set_avoids", name="robin", avoids=["Black pepper", "teriyaki sauce", "Mushrooms"]); ok("agent sets someone's avoids", not e_ and r == {"name": "Robin", "avoids": ["black pepper", "teriyaki sauce", "mushrooms"]}, r)
    ok("agent: who?", "No one here" in call(key, "set_avoids", name="Nobody", avoids=[])[1]); ok("read-only cannot set_avoids", "only read" in call(ro, "set_avoids", name="Robin", avoids=[])[1])
    ok("agent: silly list", call(key, "set_avoids", name="Robin", avoids=["x"])[0] and "mushrooms" in str(call(key, "get_household")[1]))
    gid = re.search(r"/you/agent/(\d+)/remove", a.get("/you").text)[1]  # newest = Reader
    # ---- Robin is separate from Sam
    d = C(); d.post(link("robin").replace(P, ""), {"pin": "730164", "pin2": "730164"}); d.post("/unlock", {"pin": "730164"})
    ok("robin sees no keys of sam", "Helper" not in d.get("/you").text); d.post(f"/you/agent/{gid}/remove"); ok("robin cannot revoke sam", rpc(ro, "tools/list").status_code == 200)
    a.post(f"/you/agent/{gid}/remove"); ok("revoked", rpc(ro, "tools/list").status_code == 401)
    # ---- anyone signed in keeps everyone's avoids up to date
    t = d.get("/you").text; ok("robin sees sam's list", 'name="avoids-sam"' in t and 'name="avoids-robin"' in t and t.index("avoids-robin") < t.index("avoids-sam"))
    r = d.post("/you/avoids", {"person": "sam", "avoids-sam": "Cilantro\ncilantro\nolives"}); ok("robin edits sam's", r.status_code == 303 and r.headers["location"] == "/you#avoids-sam" and "cilantro\nolives" in a.get("/you").text, r.status_code)
    ok("no such person", d.post("/you/avoids", {"person": "zed", "avoids-zed": "x y"}).status_code == 404)
    ok("too long refused", d.post("/you/avoids", {"person": "sam", "avoids-sam": "a"}).status_code == 400 and "olives" in a.get("/you").text)
    ok("strangers cannot", C().post("/you/avoids", {"person": "sam", "avoids-sam": "zz"}).status_code in (401, 403) and "zz" not in a.get("/you").text)
    ok("cross-site refused", d.post("/you/avoids", {"person": "sam", "avoids-sam": "beets"}, origin="https://evil.example").status_code in (400, 403) and "beets" not in a.get("/you").text)
    ok("old form still works", d.post("/you/avoids", {"avoids": "black pepper\nteriyaki sauce"}).status_code == 303 and "Robin avoids black pepper" in str(call(key, "get_recipe", slug="italian-meatball-soup")[1]["household_conflicts"]))
    # ---- OAuth, the way claude.ai does it
    md = httpx.get(P + "/.well-known/oauth-protected-resource/mcp").json(); ok("resource metadata", md["resource"] == P + "/mcp", md)
    am = httpx.get(P + "/.well-known/oauth-authorization-server").json(); ok("as metadata", am["code_challenge_methods_supported"] == ["S256"], am)
    cb = "https://claude.ai/api/mcp/auth_callback"; reg = lambda u: httpx.post(am["registration_endpoint"], json={"client_name": "Claude <b>", "redirect_uris": [u], "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})
    for u in ("https://evil.example/cb", "https://claude.ai.evil.example/cb", "http://claude.ai/cb", "https://claude.ai@evil.example/cb", "https://claude.ai:8443/cb"): ok(f"refuse redirect {u}", reg(u).status_code == 400)
    cl = reg(cb).json(); vf = secrets.token_urlsafe(48); ch = base64.urlsafe_b64encode(hashlib.sha256(vf.encode()).digest()).rstrip(b"=").decode()
    def start(**x): return httpx.get(am["authorization_endpoint"], params={"response_type": "code", "client_id": cl["client_id"], "redirect_uri": cb, "code_challenge": ch, "code_challenge_method": "S256", "state": "st8", "scope": "kitchen kitchen:write", "resource": P + "/mcp", **x})
    ok("other resource refused", "/connect" not in start(resource="https://other.example/mcp").headers.get("location", "")); ok("other redirect refused", start(redirect_uri="https://claude.ai/other").status_code == 400)
    loc = start().headers["location"].replace(P, ""); rid = parse_qs(urlparse(loc).query)["req"][0]
    ok("consent needs device", C().get(loc).status_code == 401); pg = d.get(loc); ok("consent page", "Claude &lt;b&gt;" in pg.text and "claude.ai" in pg.text and "https://claude.ai" in pg.headers["content-security-policy"])
    ok("consent needs pin", d.post("/connect", {"req": rid, "say": "yes", "write": "1", "pin": "111222"}).status_code == 400)
    r = d.post("/connect", {"req": rid, "say": "yes", "write": "1", "pin": "730164"}); q = parse_qs(urlparse(r.headers["location"]).query); ok("code back", r.headers["location"].startswith(cb) and q["state"] == ["st8"])
    tok = lambda **x: httpx.post(am["token_endpoint"], data={"client_id": cl["client_id"], **x})
    ok("pkce", tok(grant_type="authorization_code", code=q["code"][0], redirect_uri=cb, code_verifier="x" * 50).status_code == 400)
    T = tok(grant_type="authorization_code", code=q["code"][0], redirect_uri=cb, code_verifier=vf).json(); ok("tokens", "access_token" in T, T)
    ok("code once", tok(grant_type="authorization_code", code=q["code"][0], redirect_uri=cb, code_verifier=vf).status_code == 400)
    e_, r = call(T["access_token"], "update_recipe", slug="perfect-poached-egg", version=1, status="tested"); ok("oauth write as Robin", not e_ and r["who_changed_it"].startswith("Robin via Claude"), r)
    T2 = tok(grant_type="refresh_token", refresh_token=T["refresh_token"]).json(); ok("refresh", "access_token" in T2)
    db = sqlite3.connect(tmp + "/kitchen.db"); db.execute("UPDATE oauth_tokens SET spent=spent-999 WHERE spent IS NOT NULL"); db.commit()
    ok("stolen refresh ends it", tok(grant_type="refresh_token", refresh_token=T["refresh_token"]).status_code == 400 and rpc(T2["access_token"], "tools/list").status_code == 401)
    rid = parse_qs(urlparse(start().headers["location"]).query)["req"][0]; ok("say no", "access_denied" in d.post("/connect", {"req": rid, "say": "no"}).headers["location"])
    # ---- found by an outside review, December 2026
    import concurrent.futures as cf
    def fresh(write="1"):
        rid = parse_qs(urlparse(start().headers["location"]).query)["req"][0]; q = parse_qs(urlparse(d.post("/connect", {"req": rid, "say": "yes", "write": write, "pin": "730164"}).headers["location"]).query)
        return tok(grant_type="authorization_code", code=q["code"][0], redirect_uri=cb, code_verifier=vf).json()
    F = fresh(); A2 = [tok(grant_type="refresh_token", refresh_token=F["refresh_token"]).json() for _ in range(2)]; ok("two refreshes, one line", A2[0]["refresh_token"] == A2[1]["refresh_token"]); ok("rotated again", "access_token" in tok(grant_type="refresh_token", refresh_token=A2[0]["refresh_token"]).json())
    F = fresh(); N = tok(grant_type="refresh_token", refresh_token=F["refresh_token"], scope="kitchen").json(); ok("narrowed token can't write", N["scope"] == "kitchen" and "only read" in call(N["access_token"], "archive_recipe", slug="black-beans")[1] and not call(N["access_token"], "list_equipment")[0], N)
    F = fresh(); rv = httpx.post(am["revocation_endpoint"], data={"token": F["access_token"], "client_id": cl["client_id"], "token_type_hint": "access_token", "client_secret": ""}); ok("revoking really revokes", rv.status_code == 200 and rpc(F["access_token"], "tools/list").status_code == 401, rv.text)
    wait = start().headers["location"]
    with cf.ThreadPoolExecutor(8) as ex: codes = list(ex.map(lambda i: reg(cb).status_code, range(330)))
    ok("a flood can't shut the door", set(codes) == {201} and db.execute("SELECT count(*) FROM oauth_clients").fetchone()[0] <= 300 and d.get(wait.replace(P, "")).status_code == 200, set(codes))
    def add(t, **k): return call(key, "add_recipe", title=t, kind="sides", ingredients="aa", steps="bb", **k)[1]
    r = add("Nice Soup (for Juno)"); ok("name in brackets in a title", not r["public"] and s.get(f"/recipes/{r['slug']}/").status_code == 401 and "Nice Soup" not in s.get("/").text, r.get("why_not_public"))
    r = add("Junos Toast Juno"); r = call(key, "update_recipe", slug=r["slug"], version=r["version"], title="Plain Toast")[1]; ok("name left in the address", not r["public"] and "web address" in r["why_not_public"] and s.get(f"/recipes/{r['slug']}/").status_code == 401, r)
    ok("no dates for visitors", "January" not in s.get("/recipes/italian-meatball-soup/").text and "Last made" not in s.get("/").text and "January" in a.get("/recipes/italian-meatball-soup/").text)
    a.post("/you/words", {"words": "Pip\nJuno\nRobin\nInitech\nLee Ann"}); r = add("Pie for Lee  Ann"); ok("two spaces don't hide a name", not r["public"], r); r = add("Lee-Ann Style Pie"); ok("nor a hyphen in the address", not r["public"], r)
    L = link("robin").replace(P, ""); ok("HEAD spends nothing", s.h.head(P + L).status_code == 405 and C().get(L).status_code == 200)
    im = re.search(r'/img/[\w-]+-640\.webp', a.get("/recipes/italian-meatball-soup/").text)[0]; g1 = a.get(im); ok("pictures are asked for each time", "no-cache" in g1.headers["cache-control"] and a.h.get(P + im, headers={**a._k(), "if-none-match": g1.headers["etag"]}).status_code == 304)
    bomb = Path(tmp, "bomb.png"); subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=white:s=12000x12000", "-frames:v", "1", bomb], check=True); ok("picture bomb", a.post("/recipes/microwave-popcorn/edit", {**f, "version": V("/recipes/microwave-popcorn/edit")}, files={"photo_file": ("b.png", bomb.read_bytes(), "image/png")}).status_code == 400, bomb.stat().st_size)
    d2 = C(); d2.post(link("robin").replace(P, "")); d2.post("/unlock", {"pin": "730164"}); ok("second device unlocked", "Save" in d2.get("/recipes/black-beans/edit").text); ok("pin changed", d.post("/you/pin", {"old": "730164", "pin": "640173"}).status_code == 303 and "Save" in d.get("/recipes/black-beans/edit").text); ok("other devices ask again", "Your PIN" in d2.get("/recipes/black-beans/edit").text); d.post("/you/pin", {"old": "640173", "pin": "730164"})
    old = link("robin").replace(P, ""); rp = subprocess.run([PY, ROOT / "app/manage.py", "reset-pin", "robin"], env=env, capture_output=True, text=True).stdout.split()[0].replace(P, ""); ok("old link dies with a reset", C().get(old).status_code == 410 and "Your PIN" in d.get("/recipes/black-beans/edit").text); d3 = C(); d3.post(rp, {"pin": "730164", "pin2": "730164"}); d.post("/unlock", {"pin": "730164"}); ok("new PIN set", "Save" in d.get("/recipes/black-beans/edit").text)
    dump = "\n".join(db.iterdump()); ok("no secrets at rest", not any(x in dump for x in (key, T["access_token"], T2["refresh_token"], a.c, "482915", "730164")))
    # ---- the owner's tools
    ok("only the owner has them", "Words that stay private" in a.get("/you").text and "Words that stay private" not in d.get("/you").text)
    for u, b in (("/you/person", {"who": "Mallory"}), ("/you/words", {"words": ""}), ("/you/person/sam/remove", {}), ("/you/link", {"person": "sam"})): ok(f"robin can't {u}", d.post(u, b).status_code == 404, d.post(u, b).status_code)
    ok("own device link is fine", "/join/" in d.post("/you/link", {"person": "robin"}).text); r = a.post("/you/person", {"who": "Kit"}); L = re.search(re.escape(P) + r"(/join/[\w-]+)", r.text)[1]; k = C(); ok("kit joins", k.post(L, {"pin": "918273", "pin2": "918273"}).status_code == 303 and k.get("/kitchen/").status_code == 200)
    ok("no second Kit", a.post("/you/person", {"who": "kit"}).status_code == 400); k.post("/unlock", {"pin": "918273"}); kk = re.search(r"Bearer (kitchen_[\w-]+)", k.post("/you/key", {"name": "Bot", "write": "1"}).text)[1]; ok("kit's bot works", not call(kk, "list_equipment")[0])
    a.post("/you/person/kit/remove"); ok("kit is out, bot too", k.get("/kitchen/").status_code == 401 and rpc(kk, "tools/list").status_code == 401); ok("owner stays", a.post("/you/person/sam/remove").status_code == 400)
    ok("words change at once", a.post("/you/words", {"words": "Pip\nJuno\nRobin\nInitech\nsriracha"}).status_code == 303 and "sriracha" not in s.get("/recipes/asian-glazed-chicken/").text and "sriracha" in a.get("/recipes/asian-glazed-chicken/").text)
    ok("a quirk added, edited, removed", a.post("/kitchen/notes/new", {"type": "quirk", "title": "Tiny sink", "body": "Soak in the pot."}).status_code == 303 and "Tiny sink" in a.get("/kitchen/").text); nv = re.search(r'name="version" value="(\d+)"', a.get("/kitchen/notes/tiny-sink/edit").text)[1]
    a.post("/kitchen/notes/tiny-sink/edit", {"title": "Tiny sink", "body": "Use the tub.", "version": nv}); ok("edited", "Use the tub" in a.get("/kitchen/").text); a.post("/kitchen/notes/tiny-sink/archive"); ok("gone", "Tiny sink" not in a.get("/kitchen/").text)
    ok("no setup once someone lives here", C().get("/setup/anything").status_code == 401 and C().get("/setup/").status_code == 401)
    # ---- PIN lockout, device removal
    for _ in range(5): d.post("/unlock", {"pin": "111222"})
    ok("locked out", "Too many" in d.post("/unlock", {"pin": "730164"}).text); ok("sam not locked", a.post("/unlock", {"pin": "482915"}).status_code == 303)
    did = re.search(r"/you/device/(\d+)/remove", a.get("/you").text)[1]; a.post(f"/you/device/{did}/remove"); ok("removed device is out", a.get("/kitchen/").status_code == 401)
    srv.terminate(); ok("clean stop", srv.wait(10) in (0, -15))
finally:
    srv.kill(); shutil.rmtree(tmp, ignore_errors=True)
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(bool(n[1]))
