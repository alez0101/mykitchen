"""A brand-new install: no data, no settings. The printed link sets it up once, and the samples make a working kitchen."""
import os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent; tmp = Path(tempfile.mkdtemp()) / "new"; P = "http://localhost:9899"; n = [0, 0]
env = {**{k: v for k, v in os.environ.items() if not k.startswith("KITCHEN_")}, "KITCHEN_DATA": str(tmp), "KITCHEN_URL": P, "KITCHEN_PORT": "9899", "KITCHEN_NAME": "The <Test> Kitchen"}
def ok(name, v, extra=""):
    n[0 if v else 1] += 1
    if not v: print("FAIL", name, str(extra)[:500])
def start(**k): return subprocess.Popen([sys.executable, "-u", ROOT / "app/server.py"], env={**env, **k}, stdout=subprocess.PIPE, text=True)
srv = start(); srv.stdout.readline(); L = re.search(r"/setup/\S+", srv.stdout.readline())[0]
h = httpx.Client(base_url=P, headers={"origin": P}, timeout=60)
try:
    for _ in range(50):
        try: h.get("/healthz"); break
        except httpx.HTTPError: time.sleep(0.1)
    r = h.get("/"); ok("empty home works", r.status_code == 200 and "Nothing in the book yet" in r.text and "The &lt;Test&gt; Kitchen" in r.text and "<Test>" not in r.text); ok("guessing fails", h.get("/setup/guess").status_code == 401)
    ok("form", "Set up your kitchen" in h.get(L).text); ok("bad pin leaves nobody", h.post(L, data={"name": "Ada", "pin": "111111", "pin2": "111111"}).status_code == 400 and "Set up your kitchen" in h.get(L).text)
    r = h.post(L, data={"name": "Ada", "pin": "482915", "pin2": "482915", "samples": "1"}); ok("set up", r.status_code == 303, r.text); c = re.search(r"__Host-kitchen=([^;]+)", r.headers["set-cookie"])[1]; ok("only once", h.get(L).status_code == 401 and h.post(L, data={"name": "Eve", "pin": "482915", "pin2": "482915"}).status_code == 401)
    h.headers["cookie"] = f"__Host-kitchen={c}"; t = h.get("/").text; ok("samples in", t.count('class="dish"') == 4 and "Four dishes" in t, t.count('class="dish"')); h.post("/unlock", data={"pin": "482915"}); ok("owner", "Words that stay private" in h.get("/you").text)
    for u in ("/kitchen/", "/recipes/one-bowl-brownies/", "/recipes/new", "/chef", "/changes", "/site.webmanifest", "/static/fonts/newsreader.woff2", "/static/fonts/hanken-400.woff2"): ok(u, h.get(u).status_code == 200, h.get(u).status_code)
    i = re.search(r"/img/[\w-]+-1200\.webp", h.get("/recipes/one-bowl-brownies/").text)[0]; ok("plate", h.get(i).status_code == 200); ok("no custom theme", h.get("/custom/custom.css").status_code == 404)
    srv.terminate(); srv.wait(10); (tmp / "custom").mkdir(); (tmp / "custom/custom.css").write_text(":root{}"); (tmp / "config.toml").write_text('name = "Other"\ntimezone = "Europe/Paris"\nfooter = "Made here."\n[redirects]\n"old-brownies" = "one-bowl-brownies"\n'); e2 = {k: v for k, v in env.items() if k != "KITCHEN_NAME"}
    srv = subprocess.Popen([sys.executable, "-u", ROOT / "app/server.py"], env=e2, stdout=subprocess.PIPE, text=True); ok("settings file", "Other is at" in srv.stdout.readline()); time.sleep(1.5); t = h.get("/").text; ok("theme and footer", "/custom/custom.css" in t and "Made here." in t and h.get("/custom/custom.css").status_code == 200); ok("redirect", h.get("/recipes/old-brownies/").headers.get("location") == "/recipes/one-bowl-brownies/"); srv.terminate(); srv.wait(10)
    for bad in ({"KITCHEN_URL": "http://192.0.2.5:8799"}, {"KITCHEN_URL": "https://x.example/path"}, {"KITCHEN_TIMEZONE": "Mars/Base"}): ok(f"refuses {bad}", subprocess.run([sys.executable, ROOT / "app/server.py"], env={**env, **bad}, capture_output=True, timeout=20).returncode == 1)
    cli = lambda *a: subprocess.run([sys.executable, ROOT / "app/manage.py", *a], env=env, capture_output=True, text=True); ok("cli", "/join/" in cli("add", "Bo").stdout and "Bo" in cli("people").stdout and "/join/" in cli("reset-pin", "ada").stdout and cli("link", "nobody").returncode == 1 and cli().returncode == 1)
finally:
    srv.kill(); shutil.rmtree(tmp.parent, ignore_errors=True)
print(f"{n[0]} passed, {n[1]} failed"); sys.exit(bool(n[1]))
