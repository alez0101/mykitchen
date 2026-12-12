"""Two doors to one kitchen.
The main door: visitors read the public recipes, an added device sees everything, the PIN changes it, /mcp needs a token.
The home door (off unless home_port is set): a read-only copy of everything, with no sign-in, for a trusted home network."""
import asyncio, base64, contextlib, hashlib, hmac, json, re, secrets, signal
import datetime as dt
from urllib.parse import quote, urlparse

import uvicorn
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool as bg
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import chef_pages, config, pages, photos, plan, plan_pages, samples, tools
from chef import Chef
from ourgroceries import OurGroceries
from painter import Painter
from signin import SignIn
from public import Public
from auth import READ, WRITE, People, Provider
from store import Problem, Store

ROOT, DATA, PUBLIC = config.ROOT, config.DATA, config.URL
COOKIE, WAIT = "__Host-kitchen", "__Host-kitchen-wait"
MAX_BODY = 16_000_000
WEB = "the web page"

st = Store(DATA / "kitchen.db")
people, provider = People(st), Provider(st, PUBLIC)
st.pub = pub = Public(st)
chef = Chef(st, DATA)
og = OurGroceries(DATA)
signin, painter = SignIn(st, people), Painter(st, pub, DATA)
pages.ver = hashlib.sha1(b"".join((ROOT / "static" / f).read_bytes() for f in ("cookbook.css", "cookbook.js", "chef.js", "signin.js", "tokens.css", "base.css")) + ((config.CUSTOM / "custom.css").read_bytes() if pages.custom else b"")).hexdigest()[:8]
has_kitchen = (DATA / "photos/kitchen-640.webp").exists()
BOOT = base64.b64encode(hashlib.sha256(pages.BOOT.encode()).digest()).decode()
mcp = FastMCP(config.NAME, instructions=tools.INSTRUCTIONS, stateless_http=True, json_response=True, log_level="WARNING", auth_server_provider=provider,
              auth=AuthSettings(issuer_url=PUBLIC, resource_server_url=PUBLIC + "/mcp", required_scopes=[READ], validate_token_resource=True,
                                client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=[READ, WRITE], default_scopes=[READ, WRITE]),
                                revocation_options=RevocationOptions(enabled=True)),
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=[urlparse(PUBLIC).netloc], allowed_origins=[PUBLIC, "https://claude.ai", "https://claude.com"]))
tools.register(mcp, st, PUBLIC, pub, provider, painter)


def people_exist():
    return st.one("SELECT 1 FROM people LIMIT 1") is not None


setup_token = "" if people_exist() else secrets.token_urlsafe(24)  # printed at start, new each time, dead once someone lives here


class Guard:
    """Headers on everything, a size cap, and same-site checks on every form."""
    def __init__(self, app, public):
        self.app, self.public = app, public

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        hd = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        path, machine = scope["path"], scope["path"] in ("/mcp", "/token", "/register", "/revoke", "/authorize")
        if self.public and hd.get("host") != urlparse(PUBLIC).netloc:
            return await PlainTextResponse("Wrong address", 421)(scope, receive, send)
        cap = 1_000_000 if machine else 100_000 if path.startswith(("/signin", "/join/", "/setup/", "/unlock", "/you")) else MAX_BODY
        if hd.get("content-length", "0").isdigit() and int(hd.get("content-length", "0")) > cap:
            return await PlainTextResponse("That is too big. Photos can be up to 15 MB.", 413)(scope, receive, send)
        if scope["method"] == "POST" and not machine and hd.get("origin") != PUBLIC:
            return await PlainTextResponse("That form came from somewhere else.", 403)(scope, receive, send)
        got = 0

        async def rcv():
            nonlocal got
            m = await receive()
            got += len(m.get("body", b""))
            if got > cap:
                raise RuntimeError("body too large")
            return m

        async def snd(m):
            if m["type"] == "http.response.start":
                names = {k.lower() for k, _ in m["headers"]}
                add = {"x-content-type-options": "nosniff", "referrer-policy": "same-origin", "x-robots-tag": "noindex, nofollow", "x-frame-options": "DENY",
                       "permissions-policy": "camera=(), microphone=(), geolocation=()", "cache-control": "private, no-cache",
                       "content-security-policy": f"default-src 'none'; img-src 'self' data:; style-src 'self'; font-src 'self'; manifest-src 'self'; connect-src 'self'; script-src 'self' 'sha256-{BOOT}'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}
                if self.public:
                    add["strict-transport-security"] = "max-age=31536000"
                m["headers"] = list(m["headers"]) + [(k.encode(), v.encode()) for k, v in add.items() if k.encode() not in names]
            await send(m)
        await self.app(scope, rcv, snd)


def make(public):
    eb = "" if public else PUBLIC
    routes = []

    def page(path, methods=("GET",), who="device"):
        """who: 'any', 'device' (an added device), 'edit' (an added device with the PIN entered)."""
        def deco(fn):
            async def run(req):
                me = await bg(people.device, req.cookies.get(COOKIE)) if public else None
                if public and who != "any":
                    if not me:
                        return HTMLResponse(pages.locked(back(req)), 401)
                    if who == "edit" and me["unlocked"] <= dt.datetime.now().timestamp():
                        if req.method == "GET":
                            return HTMLResponse(pages.pin_form(me, back(req)))
                        return HTMLResponse(pages.pin_form(me, "/", "Your changes were not saved: this device needs your PIN first. Go back and copy them before you continue."), 403)
                try:
                    r = await fn(req, me)
                except Problem as ex:
                    r = HTMLResponse(pages.message("That didn’t work", str(ex), me), 400)
                return HTMLResponse(r) if isinstance(r, str) else r
            route = Route(path, run, methods=list(methods))
            if "POST" in methods:
                route.methods.discard("HEAD")  # Starlette adds it, and these handlers would take it for a submission
            routes.append(route)
            return fn
        return deco

    def go(to):
        return RedirectResponse(to, 303)

    def need(kind, slug):
        d = st.get(kind, slug)
        if not d:
            raise Missing()
        return d

    @page("/", who="any")
    async def home(req, me):
        return await bg(pages.home, st, has_kitchen, me, eb, pub if public and not me else None, PUBLIC)

    @page("/kitchen/")
    async def kitchen(req, me):
        return await bg(pages.kitchen, st, has_kitchen, me, eb)

    @page("/recipes/{slug}/", who="any")
    async def recipe(req, me):
        s = req.path_params["slug"]
        if s in config.REDIRECTS:
            if public and not me and not ((r := st.get("recipe", config.REDIRECTS[s])) and not pub.why_not(r)):
                raise Missing()
            return RedirectResponse(f"/recipes/{config.REDIRECTS[s]}/", 301)
        d, anon = need("recipe", s), public and not me
        if anon and pub.why_not(d):
            raise Missing()
        return await bg(pages.recipe, st, d, me, eb, pub if anon else None, PUBLIC, painter.on())

    def week_or_404(req):
        wk = plan.parse_week(req.path_params["week"])
        if not wk:
            raise Missing()
        return wk

    @page("/plan/")
    async def plan_now(req, me):
        return go(f"/plan/{plan.this_week().isoformat()}/")

    @page("/plan/{week}/")
    async def plan_week(req, me):
        wk = week_or_404(req)
        note = ""
        q = req.query_params
        if q.get("sent", "").isdigit() and q.get("already", "").isdigit() and og.on():
            a, b = int(q["sent"]), int(q["already"])
            note = f"Sent {a} {'item' if a == 1 else 'items'} to {og.settings()['list']} in OurGroceries." + (f" {b} {'was' if b == 1 else 'were'} already there." if b else "")
        elif req.query_params.get("did") and (c := st.one("SELECT summary FROM changes WHERE kind='plan' AND slug=? ORDER BY id DESC LIMIT 1", wk.isoformat())):
            note = c["summary"]
        return await bg(plan_pages.week, st, wk, me, eb, note, (og.settings() or {}).get("list") if public else None)

    @page("/img/{name}", who="any")
    async def img(req, me):
        n = req.path_params["name"]
        f = DATA / "photos" / n
        m = re.fullmatch(r"([a-z0-9-]+)-(?:(?:640|1200)\.webp|share\.jpg)", n)
        if not m or not f.exists():
            raise Missing()
        # A visitor gets the picture a public recipe shows now, not old ones and not the kitchen.
        if public and not me and not any(d["photo"] == m[1] and not pub.why_not(d) for d in st.all("recipe")):
            raise Missing()
        return picture(req, f, "image/webp" if n.endswith("webp") else "image/jpeg")

    if public:
        FIELDS = ("title", "kind", "status", "description", "serves", "active_time", "total_time", "source", "last_made", "ingredients", "equipment", "steps", "next_time", "notes")

        async def read_recipe(req):
            f = await req.form(max_files=1, max_fields=100, max_part_size=1_000_000)
            d = {k: str(f.get(k, "")) for k in FIELDS}
            d["last_made"] = d["last_made"] or None
            d["gear"] = [str(x) for x in f.getlist("gear")]
            d["shared"] = str(f.get("shared", "1")) != "0"
            up = f.get("photo_file")
            raw = await up.read() if up is not None and getattr(up, "filename", "") else b""
            return d, raw, int(f["version"]) if str(f.get("version", "")).isdigit() else None

        @page("/recipes/new", ("GET", "POST"), "edit")
        async def new(req, me):
            if req.method == "GET":
                return pages.recipe_form(st, {}, me, new=True)
            d, raw, _ = await read_recipe(req)
            try:
                st.check("recipe", d)
                if raw:
                    d["photo"] = await bg(photos.store, raw, "dish", DATA)
                return go(f"/recipes/{st.create('recipe', d, me['name'], WEB)['slug']}/")
            except Problem as ex:
                return HTMLResponse(pages.recipe_form(st, d, me, str(ex), new=True), 400)

        @page("/recipes/{slug}/edit", ("GET", "POST"), "edit")
        async def edit(req, me):
            cur = need("recipe", req.path_params["slug"])
            if req.method == "GET":
                return pages.recipe_form(st, cur, me)
            d, raw, v = await read_recipe(req)
            try:
                if v is None:
                    raise Problem("Open the recipe again, then edit it.")
                if raw:
                    d["photo"] = await bg(photos.store, raw, cur["slug"], DATA)
                st.update("recipe", cur["slug"], d, v, me["name"], WEB)
                return go(f"/recipes/{cur['slug']}/")
            except Problem as ex:
                return HTMLResponse(pages.recipe_form(st, {**cur, **d, "title": d["title"] or cur["title"], "version": v}, me, str(ex)), 400)

        @page("/recipes/{slug}/made", ("GET", "POST"), "edit")
        async def made(req, me):
            cur = need("recipe", req.path_params["slug"])
            if req.method == "GET":
                return pages.made_form(cur, me)
            f = await req.form()
            note = str(f.get("note", "")).strip()
            try:
                try:
                    d = dt.date.fromisoformat(str(f.get("date", "")))
                except ValueError:
                    raise Problem("Pick the day you made it.") from None
                v = str(f.get("verdict", ""))
                st.cook(cur["slug"], d, v if v in ("tested", "tweaks") else None, note, me["name"], WEB)
                return go(f"/recipes/{cur['slug']}/")
            except Problem as ex:
                return HTMLResponse(pages.made_form(cur, me, str(ex), note), 400)

        @page("/plan/{week}/edit", ("GET", "POST"), "edit")
        async def plan_edit(req, me):
            wk = week_or_404(req)
            d, v, _ = plan.load(st, wk)
            if req.method == "GET":
                return plan_pages.form(st, wk, d, v, me)
            f = await req.form(max_fields=200)
            new = plan_pages.read_form(f, d)
            ver = int(str(f.get("version", "0"))) if str(f.get("version", "0")).isdigit() else 0
            try:
                st.save_plan(wk.isoformat(), new, ver, me["name"], WEB, plan.describe(d, new))
            except Problem as ex:
                return HTMLResponse(plan_pages.form(st, wk, new, ver, me, str(ex)), 400)
            return go(f"/plan/{wk.isoformat()}/")

        @page("/plan/{week}/fill", ("POST",), "edit")
        async def plan_fill(req, me):
            wk = week_or_404(req)
            d, v, recipes = plan.load(st, wk)
            new, said, left = plan.fill(d, recipes)
            if not said:
                raise Problem("There is nothing to add: every free night has a dish, or there are no dinners in the book that suit it." + (f" Still empty: {', '.join(left)}." if left else ""))
            st.save_plan(wk.isoformat(), new, v, me["name"], WEB, "Filled in " + "; ".join(said) + (f". No dinner left for {', '.join(left)}" if left else ""))
            return go(f"/plan/{wk.isoformat()}/?did=1")

        @page("/plan/{week}/send", ("POST",), "edit")
        async def plan_send(req, me):
            wk = week_or_404(req)
            f = await req.form()
            try:
                have = set(json.loads(str(f.get("have", "")) or "[]"))
            except (ValueError, TypeError):
                have = set()
            d, _, recipes = plan.load(st, wk)
            items = plan.to_send(plan.groceries(d, recipes, wk), {str(x) for x in have}, f.get("cupboard") == "1")
            if not items:
                raise Problem("Nothing to send: everything on the list is ticked.")
            a, b, _ = await bg(og.send, items)
            return go(f"/plan/{wk.isoformat()}/?sent={a}&already={b}#shop")

        @page("/plan/{week}/repeat", ("POST",), "edit")
        async def plan_repeat(req, me):
            wk = week_or_404(req)
            d, v, _ = plan.load(st, wk)
            old, ov, _ = plan.load(st, wk - dt.timedelta(days=7))
            if v and d != plan.blank() or not ov:
                raise Problem("This week already has a plan, or last week had none.")
            st.save_plan(wk.isoformat(), old, v, me["name"], WEB, "Started from last week's plan")
            return go(f"/plan/{wk.isoformat()}/?did=1")

        @page("/recipes/{slug}/history")
        async def history(req, me):
            d = need("recipe", req.path_params["slug"])
            return pages.changes(st, st.changes("recipe", d["slug"], 100), me, f"History of {d['title']}", d)

        @page("/recipes/{slug}/archive", ("POST",), "edit")
        async def archive(req, me):
            f = await req.form(); s = req.path_params["slug"]
            st.archive("recipe", s, f.get("restore") != "1", me["name"], WEB)
            return go(f"/recipes/{s}/history")

        @page("/changes")
        async def changes(req, me):
            return pages.changes(st, st.changes(limit=100), me)

        @page("/undo/{id:int}", ("POST",), "edit")
        async def undo(req, me):
            st.undo(req.path_params["id"], me["name"], WEB)
            return go("/changes")

        @page("/kitchen/new", ("GET", "POST"), "edit")
        async def gnew(req, me):
            if req.method == "GET":
                return pages.gear_form({}, me, new=True)
            f = await req.form(); d = {k: str(f.get(k, "")) for k in ("name", "size", "note")}
            try:
                st.create("equipment", d, me["name"], WEB)
                return go("/kitchen/#all")
            except Problem as ex:
                return HTMLResponse(pages.gear_form(d, me, str(ex), new=True), 400)

        @page("/kitchen/{slug}/edit", ("GET", "POST"), "edit")
        async def gedit(req, me):
            cur = need("equipment", req.path_params["slug"])
            if req.method == "GET":
                return pages.gear_form(cur, me)
            f = await req.form(); d = {k: str(f.get(k, "")) for k in ("name", "size", "note")}
            try:
                st.update("equipment", cur["slug"], d, int(str(f.get("version", "0")) or 0), me["name"], WEB)
                return go("/kitchen/#all")
            except (Problem, ValueError) as ex:
                return HTMLResponse(pages.gear_form({**cur, **d, "version": f.get("version")}, me, str(ex)), 400)

        @page("/kitchen/{slug}/archive", ("POST",), "edit")
        async def garch(req, me):
            st.archive("equipment", req.path_params["slug"], True, me["name"], WEB)
            return go("/changes")

        def signed_in(cookie, to="/"):
            r = go(to)
            r.set_cookie(COOKIE, cookie, max_age=400 * 86400, path="/", secure=True, httponly=True, samesite="lax")
            return r

        def need_note(slug):
            return need("note", slug)

        @page("/kitchen/notes/new", ("GET", "POST"), "edit")
        async def nnew(req, me):
            if req.method == "GET":
                return pages.note_form({"type": req.query_params.get("type")}, me, new=True)
            f = await req.form(); d = {k: str(f.get(k, "")) for k in ("type", "title", "body")}
            try:
                st.create("note", d, me["name"], WEB)
                return go("/kitchen/#rules")
            except Problem as ex:
                return HTMLResponse(pages.note_form(d, me, str(ex), new=True), 400)

        @page("/kitchen/notes/{slug}/edit", ("GET", "POST"), "edit")
        async def nedit(req, me):
            cur = need_note(req.path_params["slug"])
            if req.method == "GET":
                return pages.note_form(cur, me)
            f = await req.form(); d = {k: str(f.get(k, "")) for k in ("title", "body")}
            try:
                st.update("note", cur["slug"], d, int(str(f.get("version", "0")) or 0), me["name"], WEB)
                return go("/kitchen/#rules")
            except (Problem, ValueError) as ex:
                return HTMLResponse(pages.note_form({**cur, **d, "version": f.get("version")}, me, str(ex)), 400)

        @page("/kitchen/notes/{slug}/archive", ("POST",), "edit")
        async def narch(req, me):
            st.archive("note", req.path_params["slug"], True, me["name"], WEB)
            return go("/changes")

        # ---------- people ----------
        @page("/join/{token}", ("GET", "POST"), "any")
        async def join(req, me):
            t = req.path_params["token"]; p = people.link(t)
            if not p:
                return HTMLResponse(pages.join(None, ok=False), 410)
            if req.method == "GET":
                return pages.join(p)
            f = await req.form()
            try:
                if not p["pin"]:
                    if f.get("pin") != f.get("pin2"):
                        raise Problem("Those two PINs are different.")
                with st.tx():  # the PIN and the link together: a link that has just been withdrawn sets nothing
                    if not p["pin"]:
                        now_p = people.link(t)
                        if not now_p or now_p["pin"]:
                            raise Problem("That link has been used or has run out. Ask for a new one.")
                        people.set_pin(p["id"], str(f.get("pin", "")))
                    cookie = people.join(t, label(req.headers.get("user-agent", "")))
            except Problem as ex:
                return HTMLResponse(pages.join(p, str(ex)), 400)
            return signed_in(cookie)

        @page("/unlock", ("POST",))
        async def unlock(req, me):
            f = await req.form(); to = str(f.get("to", "/"))
            to = safe(to)
            try:
                await bg(people.unlock, me["id"], me["person"], str(f.get("pin", "")))
            except Problem as ex:
                return HTMLResponse(pages.pin_form(me, to, str(ex)), 403)
            return go(to)

        def you_page(me, **k):
            return pages.you(st, me, PUBLIC, keys=signin.keys(me["person"]), extra=pages.owner_tools(st, pub) + chef_pages.settings(chef) + plan_pages.og_settings(og) if me["owner"] else "", **k)

        @page("/you", who="edit")
        async def you(req, me):
            return you_page(me)

        @page("/you/{what}", ("POST",), "edit")
        async def you_do(req, me):
            f = await req.form(); what = req.path_params["what"]
            g = lambda k: str(f.get(k, ""))
            try:
                if what == "letin":
                    k = signin.by_code(g("code"))
                    if g("sure") != "1":
                        return pages.let_in(k, me)
                    return you_page(me, note=f"Done. The {signin.approve(g('code'), me['person'])} signs itself in within a few seconds.")
                if what == "link":
                    if not me["owner"] and g("person") != me["person"]:
                        raise Missing()
                    return you_page(me, link=f"{PUBLIC}/join/{people.make_link(g('person'))}")
                if what == "key":
                    return you_page(me, key=people.new_key(me["person"], g("name"), g("write") == "1"), kname=g("name"))
                if what == "pin":
                    await bg(people.set_pin, me["person"], g("pin"), g("old"), me["id"])
                elif what in ("person", "words"):
                    if not me["owner"]:
                        raise Missing()
                    if what == "person":
                        return you_page(me, link=f"{PUBLIC}/join/{people.make_link(people.add(g('who')))}")
                    try:
                        pub.set_words(g("words"))
                    except ValueError as ex:
                        raise Problem(str(ex)) from None
                elif what in ("og", "ogoff"):
                    if not me["owner"]:
                        raise Missing()
                    if what == "og":
                        name = await bg(og.connect, g("email"), g("password"), g("list"))
                        return you_page(me, note=f"Connected. The week’s shopping goes to your {name} list.")
                    og.disconnect()
                    return go("/you#ourgroceries")
                elif what in ("chefkey", "cheflimit", "chefoff"):
                    if not me["owner"] or config.CHEF_LIMIT:
                        raise Missing()
                    if what == "cheflimit":
                        chef.set_limit(g("limit"))
                    else:
                        if what == "chefkey" and not g("key").strip():
                            raise Problem("Paste the key first.")
                        await chef.set_key(g("key") if what == "chefkey" else "")
                    return go("/you#souschef")
                elif what == "avoids":
                    who = g("person") or me["person"]
                    if not people.person(who):
                        raise Missing()
                    people.set_avoids(who, g(f"avoids-{who}") if f"avoids-{who}" in f else g("avoids"))
                    return go(f"/you#avoids-{who}")
                else:
                    raise Missing()
            except Problem as ex:
                return HTMLResponse(you_page(me, err=str(ex)), 400)
            return go("/you")

        @page("/you/passkey/{kid}/remove", ("POST",), "edit")
        async def passkey_rm(req, me):
            signin.remove_key(req.path_params["kid"], me["person"])
            return go("/you#passkeys")

        @page("/signin", who="any")
        async def signin_page(req, me):
            to = safe(req.query_params.get("to", "/"))
            return go(to) if me else pages.signin(to)

        @page("/signin/code", ("POST",), "any")
        async def signin_code(req, me):
            f = await req.form(); r = go(f"/signin/wait?to={quote(safe(str(f.get('to', '/'))), safe='')}")
            r.set_cookie(WAIT, signin.knock(label(req.headers.get("user-agent", ""))), max_age=600, path="/", secure=True, httponly=True, samesite="lax")
            return r

        @page("/signin/wait", who="any")
        async def signin_wait(req, me):
            to, s = safe(req.query_params.get("to", "/")), req.cookies.get(WAIT)
            if cookie := signin.enter(s):
                r = signed_in(cookie, to); r.delete_cookie(WAIT, path="/", secure=True, httponly=True, samesite="lax")
                return r
            k = signin.waiting(s)
            return pages.waiting(k, to) if k else HTMLResponse(pages.signin(to, "That code has run out. Get a new one."), 410)

        async def answer(req, fn):
            """Passkey talk is JSON both ways."""
            try:
                return await fn(json.loads(await req.body() or b"{}"))
            except Problem as ex:
                return JSONResponse({"error": str(ex)}, 400)
            except (ValueError, TypeError, AttributeError, KeyError):
                return JSONResponse({"error": "That didn’t make sense. Reload the page and try again."}, 400)

        @page("/signin/options", ("POST",), "any")
        async def pk_options(req, me):
            return Response(signin.get_options(), media_type="application/json")

        @page("/signin/passkey", ("POST",), "any")
        async def pk_use(req, me):
            async def go_in(b):
                cookie = await bg(signin.use_key, b["credential"], label(req.headers.get("user-agent", "")), me); to = safe(str(b.get("to", "/"))); r = JSONResponse({"to": to})
                if cookie:
                    r.raw_headers += [x for x in signed_in(cookie).raw_headers if x[0] == b"set-cookie"]
                return r
            return await answer(req, go_in)

        @page("/you/passkey/options", ("POST",), "edit")
        async def pk_new(req, me):
            return Response(signin.new_options(me["person"]), media_type="application/json")

        @page("/you/passkey/add", ("POST",), "edit")
        async def pk_add(req, me):
            async def add(b):
                await bg(signin.add_key, me, b["credential"], label(req.headers.get("user-agent", "")))
                return JSONResponse({"to": "/you#passkeys"})
            return await answer(req, add)

        @page("/recipes/{slug}/paint", ("GET", "POST"), "edit")
        async def paint(req, me):
            d = need("recipe", req.path_params["slug"])
            if not painter.on() or d["archived"]:
                raise Missing()
            if req.method == "GET":
                return pages.paint(st, d, painter.last(d["slug"]), painter.left(), me)
            f = await req.form(); do = str(f.get("do", ""))
            try:
                if do == "use":
                    painter.use(d["slug"], me["name"], pid=int(str(f.get("plate", "0")) or 0) if str(f.get("plate", "0")).isdigit() else 0)
                    return go(f"/recipes/{d['slug']}/")
                if do == "drop":
                    painter.drop(d["slug"])
                else:
                    painter.start(d["slug"], me["name"], WEB, str(f.get("hint", "")))
            except Problem as ex:
                return HTMLResponse(pages.paint(st, d, painter.last(d["slug"]), painter.left(), me, str(ex)), 400)
            return go(f"/recipes/{d['slug']}/paint")

        @page("/you/person/{pid}/remove", ("POST",), "edit")
        async def person_rm(req, me):
            if not me["owner"]:
                raise Missing()
            pid = req.path_params["pid"]
            p = people.person(pid)
            if not p or p["owner"]:
                raise Problem("The owner can’t be removed." if p else "No such person.")
            if any(c["id"] in chef.turns and not chef.turns[c["id"]].done for c in chef.chats(pid, 100000)):
                raise Problem("The Sous Chef is answering them right now. Try again in a minute.")
            with st.tx():  # conversations and person go together, so nobody who gets the name later finds them
                for c in chef.chats(pid, 100000):
                    chef.remove(c["id"], pid)
                people.remove(pid)
            return go("/you")

        @page("/setup/{token}", ("GET", "POST"), "any")
        async def setup(req, me):
            if not setup_token or people_exist() or not hmac.compare_digest(req.path_params["token"].encode(), setup_token.encode()):
                raise Missing()
            if req.method == "GET":
                return pages.setup()
            f = await req.form()
            try:
                if f.get("pin") != f.get("pin2"):
                    raise Problem("Those two PINs are different.")
                with st.tx():
                    if people_exist():
                        raise Missing()
                    pid = people.add(str(f.get("name", "")), owner=True)
                    people.set_pin(pid, str(f.get("pin", "")))
                    cookie = people.join(people.make_link(pid), label(req.headers.get("user-agent", "")))
                if f.get("samples"):
                    await bg(samples.load, st, DATA)
            except Problem as ex:
                return HTMLResponse(pages.setup(str(ex)), 400)
            return signed_in(cookie)

        @page("/you/{what}/{id:int}/remove", ("POST",), "edit")
        async def you_rm(req, me):
            if req.path_params["what"] == "agent":
                people.revoke(req.path_params["id"], me["person"])
            else:
                people.remove_device(req.path_params["id"], me["person"])
            return go("/you")

        # ---------- the Sous Chef: added devices with the PIN entered, each person their own conversations ----------
        def mine(req, me):
            c = chef.chat(req.path_params["cid"], me["person"])
            if not c:
                raise Missing()
            return c

        async def asked(req):
            """The message and its photos, re-encoded."""
            f = await req.form(max_files=4, max_fields=10, max_part_size=1_000_000)
            ups = [u for u in f.getlist("pics") if getattr(u, "filename", "")]
            if len(ups) > 3:
                raise Problem("Three photos at a time, please.")
            if why := chef.why_closed():
                raise Problem(why)
            got = []
            try:
                for u in ups:
                    got.append(await bg(photos.snap, await u.read(), DATA))
            except Problem:
                unsent(got)
                raise
            return str(f.get("say", "")), str(f.get("recipe", "")), got

        def unsent(names):
            for n in names:
                (chef.photos / f"{n}.jpg").unlink(missing_ok=True)

        @page("/chef", ("GET", "POST"), "edit")
        async def chef_home(req, me):
            if req.method == "GET":
                s = req.query_params.get("recipe", "")
                r = st.get("recipe", s) if s else None
                return chef_pages.start(chef, st, me, r if r and not r["archived"] else None)
            s, pics, js = "", [], "application/json" in req.headers.get("accept", "")
            try:
                say, s, pics = await asked(req)
                cid = chef.send(me["person"], say, slug=s or None, photos=pics)
            except Problem as ex:
                unsent(pics)
                if js:
                    return JSONResponse({"error": str(ex)}, 400)
                return HTMLResponse(chef_pages.start(chef, st, me, st.get("recipe", s) if s else None, str(ex)), 400)
            return JSONResponse({"to": f"/chef/{cid}"}) if js else go(f"/chef/{cid}")

        @page("/chef/{cid:int}", who="edit")
        async def chef_chat(req, me):
            return chef_pages.chat(chef, st, pub, mine(req, me), me)

        @page("/chef/{cid:int}/say", ("POST",), "edit")
        async def chef_say(req, me):
            c, pics = mine(req, me), []
            try:
                say, _, pics = await asked(req)
                chef.send(me["person"], say, cid=c["id"], photos=pics)
            except Problem as ex:
                unsent(pics)
                if "application/json" in req.headers.get("accept", ""):
                    return JSONResponse({"error": str(ex)}, 400)
                return HTMLResponse(chef_pages.chat(chef, st, pub, c, me, str(ex)), 400)
            return JSONResponse({"ok": True}) if "application/json" in req.headers.get("accept", "") else go(f"/chef/{c['id']}")

        @page("/chef/{cid:int}/photo/{name}", who="edit")
        async def chef_photo(req, me):
            n = req.path_params["name"]
            if n not in chef.photo_names(mine(req, me)["id"]) or not (chef.photos / f"{n}.jpg").exists():
                raise Missing()
            return picture(req, chef.photos / f"{n}.jpg", "image/jpeg")

        @page("/chef/{cid:int}/thread", who="edit")
        async def chef_thread(req, me):
            return chef_pages.thread(chef, st, pub, mine(req, me)["id"])

        @page("/chef/{cid:int}/live", who="edit")
        async def chef_live(req, me):
            turn = chef.turns.get(mine(req, me)["id"])

            async def out():
                if turn:
                    async for kind, data in turn.follow():
                        yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"
                else:
                    yield "event: end\ndata: {}\n\n"
            return StreamingResponse(out(), media_type="text/event-stream", headers={"cache-control": "no-store", "x-accel-buffering": "no"})

        @page("/chef/{cid:int}/draft/{did:int}", ("POST",), "edit")
        async def chef_save(req, me):
            c = mine(req, me); f = await req.form()
            try:
                return go(f"/recipes/{chef.save(req.path_params['did'], c['id'], me, f.get('as') != 'change')}/")
            except Problem as ex:
                return HTMLResponse(chef_pages.chat(chef, st, pub, c, me, str(ex)), 400)

        @page("/chef/{cid:int}/remove", ("POST",), "edit")
        async def chef_remove(req, me):
            chef.remove(mine(req, me)["id"], me["person"])
            return go("/chef")

        @page("/connect", ("GET", "POST"))
        async def connect(req, me):
            f = await req.form() if req.method == "POST" else req.query_params
            rid = str(f.get("req", "")); got = provider.pending(rid)
            if not got:
                raise Problem("That request has run out. Start again from the app.")
            c, p = got
            u = urlparse(str(p.redirect_uri)); show = lambda err="": pages.consent(c.client_name or "An app", u.netloc, rid, me, err)
            if req.method == "GET":
                r = HTMLResponse(show())
            else:
                try:
                    if f.get("say") != "yes":
                        return go(provider.finish(rid, me["person"], None))
                    await bg(people.check_pin, me["person"], str(f.get("pin", "")))
                    return go(provider.finish(rid, me["person"], f.get("write") == "1"))
                except Problem as ex:
                    r = HTMLResponse(show(str(ex)), 400)
            # The browser follows our redirect back to the app, so the form has to be allowed to end there.
            r.headers["content-security-policy"] = f"default-src 'none'; img-src 'self' data:; style-src 'self'; font-src 'self'; manifest-src 'self'; script-src 'self' 'sha256-{BOOT}'; form-action 'self' {u.scheme}://{u.netloc}; base-uri 'none'; frame-ancestors 'none'"
            return r

    async def manifest(req):
        return JSONResponse({"name": config.NAME, "short_name": config.NAME[:12], "start_url": "/", "display": "standalone", "background_color": "#f0ebe4", "theme_color": "#f0ebe4",
                             "icons": [{"src": "/static/icon.png", "sizes": "512x512", "type": "image/png"}, {"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}]}, media_type="application/manifest+json")

    async def health(req):
        st.one("SELECT 1 FROM records")
        return JSONResponse({"ok": True})

    async def robots(req):
        return PlainTextResponse("User-agent: *\nAllow: /$\nAllow: /recipes/\nAllow: /img/\nAllow: /static/\nDisallow: /\n" if public else "User-agent: *\nDisallow: /\n")

    async def missing(req, ex):
        me = people.device(req.cookies.get(COOKIE)) if public else None
        return HTMLResponse(pages.locked(), 401) if public and not me else HTMLResponse(pages.message("Nothing here", "That page isn’t in the book.", me), 404)

    routes += [Route("/healthz", health), Route("/robots.txt", robots), Route("/site.webmanifest", manifest), Mount("/static", Static(directory=ROOT / "static"))]
    if pages.custom:
        routes.append(Mount("/custom", Static(directory=config.CUSTOM)))
    if not public:
        return Guard(Starlette(routes=routes, exception_handlers={404: missing, Missing: missing}), False)
    inner = mcp.streamable_http_app()
    app = Starlette(routes=routes + list(inner.routes), exception_handlers={404: missing, Missing: missing}, middleware=inner.user_middleware, lifespan=lambda a: mcp.session_manager.run())
    return Guard(app, True)


def picture(req, f, kind):
    """Pictures are kept by the browser but asked for every time, so losing access means losing the picture."""
    tag = f'"{f.name}"' if not f.name.startswith("kitchen-") else f'"{f.name}-{f.stat().st_mtime_ns}"'
    hd = {"cache-control": "private, no-cache", "etag": tag}
    return Response(status_code=304, headers=hd) if req.headers.get("if-none-match") == tag else FileResponse(f, media_type=kind, headers=hd)


class Missing(Exception):
    pass


class Static(StaticFiles):
    def file_response(self, *a, **k):
        r = super().file_response(*a, **k)
        r.headers["cache-control"] = "public, max-age=86400"
        return r


def safe(to):
    """Only ever back to a page of our own."""
    return to if re.fullmatch(r"/(?!/)[A-Za-z0-9/_-]*(\?(recipe|req)=[A-Za-z0-9_-]{1,100})?", to) and not to.startswith("/signin") else "/"


def back(req):
    return safe(req.url.path + (f"?{req.url.query}" if req.url.query else "")) if req.method == "GET" else "/"


def label(ua):
    dev = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Windows", "Windows computer"), ("Macintosh", "Mac"), ("CrOS", "Chromebook"), ("Linux", "Linux computer")) if k in ua), "Device")
    br = next((n for k, n in (("Edg", "Edge"), ("Firefox", "Firefox"), ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari")) if k in ua), "")
    return f"{dev}, {br}" if br else dev


async def main():
    mk = lambda app, host, port, life: uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning", access_log=False, server_header=False, lifespan=life, proxy_headers=False, timeout_graceful_shutdown=5))
    servers = [mk(make(True), config.HOST, config.PORT, "on")]
    if config.HOME_PORT:
        servers.append(mk(make(False), config.HOME_HOST, config.HOME_PORT, "off"))

    def stop():
        for s in servers:
            s.should_exit = True
    for s in servers:
        s.capture_signals = contextlib.nullcontext
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stop)
    print(f"{config.NAME} is at {PUBLIC}", flush=True)
    if not people_exist():
        print(f"Nobody lives here yet. Set it up at {PUBLIC}/setup/{setup_token}", flush=True)
    await asyncio.gather(*(s.serve() for s in servers))


if __name__ == "__main__":
    asyncio.run(main())
