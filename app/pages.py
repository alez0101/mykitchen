"""The pages. Same design as before; the words now come from the database."""
import datetime as dt, json
from urllib.parse import quote

import config
from config import TZ
from store import KINDS, STATUS, today
from text import bullets, conflicts, e, ingredients, inline, lines, minutes, note_sections, plain, short_time, steps

NAME = config.NAME
BOOT = "document.documentElement.classList.add('js');"
WORDS = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen Twenty".split()
ver = "0"
custom = (config.CUSTOM / "custom.css").exists()


def w(n):
    return WORDS[n] if n < len(WORDS) else str(n)


def day(s, year=False):
    d = dt.date.fromisoformat(s[:10])
    return f"{d:%B} {d.day}" + (f", {d.year}" if year else "")


def when(iso):
    d = dt.datetime.fromisoformat(iso).astimezone(TZ)
    return f"{d:%B} {d.day}, {d.hour % 12 or 12}:{d:%M} {'am' if d.hour < 12 else 'pm'}"


def tag(st):
    return f'<span class="tag tag--{st}">{STATUS[st]}</span>'


def plate(title, img, sizes, eager=False):
    if not img:
        return f'<span class="plate plate--blank" aria-hidden="true"><span>{e(title)}</span></span>'
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<span class="plate"><img src="/img/{img}-640.webp" srcset="/img/{img}-640.webp 640w, /img/{img}-1200.webp 1200w" '
            f'sizes="{sizes}" width="1200" height="1200" alt="{e(title)}" {load} decoding="async"></span>')


def page(title, desc, body, me=None, cls="", edit_base="", bare=False, anon=False, head="", scripts=()):
    here = lambda k: ' aria-current="page"' if cls == k else ""
    right = f'<nav class="mast__me" aria-label="You"><a href="/you"{here("you")}>{e(me["name"])}</a></nav>' if me else "" if cls == "signin" else f'<nav class="mast__me" aria-label="You"><a href="{edit_base}/signin">Sign in</a></nav>'
    nav = "" if bare else f'<nav aria-label="Main"><a href="/#recipes"{here("home")}>Recipes</a>{"" if anon else f"""<a href="/plan/"{here("plan")}>This week</a><a href="/kitchen/"{here("kitchen")}>Equipment</a>"""}{f"""<a href="/chef"{here("chef")}>Sous Chef</a>""" if me else ""}</nav>'
    foot = "" if bare else f'<p class="foot__note">{e(config.FOOTER)}{"" if anon else f""" <a href="{edit_base}/changes">See what changed</a>"""}</p>'
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="#f0ebe4">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
{head}<link rel="icon" href="/static/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/static/icon.png">
<link rel="manifest" href="/site.webmanifest">
<link rel="stylesheet" href="/static/cookbook.css?v={ver}">{f"""<link rel="stylesheet" href="/custom/custom.css?v={ver}">""" if custom else ""}
<script>{BOOT}</script>
</head>
<body class="{cls}">
<a class="skip" href="#main">Skip to content</a>
<header class="mast"><div class="container mast__row">
{nav or '<span></span>'}
<a class="wordmark" href="/">{e(NAME)}</a>
{right}
</div></header>
<main id="main">
{body}
</main>
<footer class="foot"><div class="container foot__row"><p class="foot__mark">{e(NAME)}</p>{foot}</div></footer>
<script src="/static/cookbook.js?v={ver}" defer></script>{"".join(f"""<script src="/static/{x}.js?v={ver}" defer></script>""" for x in scripts)}
</body>
</html>
"""


def og(title, desc, url, img):
    """What a shared link looks like in a message or a post."""
    i = f'<meta property="og:image" content="{e(img)}">\n<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n' if img else ""
    return f'<link rel="canonical" href="{e(url)}">\n<meta property="og:type" content="article">\n<meta property="og:site_name" content="{e(NAME)}">\n<meta property="og:title" content="{e(title)}">\n<meta property="og:description" content="{e(desc)}">\n<meta property="og:url" content="{e(url)}">\n<meta name="twitter:card" content="summary_large_image">\n{i}'


def jsonld(d, url, img):
    """Recipe apps (Paprika, Mealie, Apple Notes) read this to import the recipe from its link."""
    iso = lambda s: f"PT{minutes(s)}M" if minutes(s) else None
    o = {"@context": "https://schema.org", "@type": "Recipe", "name": d["title"], "description": plain(d["description"]), "url": url, "image": [img] if img else None,
         "recipeYield": plain(d["serves"]), "prepTime": iso(d["active_time"]) if d["total_time"] else None, "totalTime": iso(d["total_time"] or d["active_time"]), "recipeCategory": KINDS[d["kind"]],
         "recipeIngredient": [plain(l.removeprefix("- ")) for l in lines(d["ingredients"]) if l[:2] not in ("# ", "> ")],
         "recipeInstructions": [{"@type": "HowToStep", "text": plain(l.removeprefix("- "))} for l in lines(d["steps"]) if not l.startswith("> ")]}
    return f'<script type="application/ld+json">{json.dumps({k: v for k, v in o.items() if v}, ensure_ascii=False).replace("<", chr(92) + "u003c")}</script>\n'


def home(st, has_kitchen, me, eb, pub=None, base=""):
    """pub: set for a visitor who is not signed in. They get the recipes and nothing about the household."""
    ds, gear = st.all("recipe"), st.all("equipment")
    if pub:
        ds, gear = [v for v in map(pub.view, ds) if v], []
    tested = [d for d in ds if d["status"] == "tested"]
    made = [d for d in tested if d["last_made"]]
    best = made or tested or ds  # newest cooking first, even when a visitor is not told the date
    lead = next((d for d in best if d["kind"] == "dinner" and d["photo"]), None) or next((d for d in best if d["photo"]), None) or next(iter(best), None)
    pool = tested if len(tested) > 1 else ds
    pick = [{"n": d["title"], "u": f'/recipes/{d["slug"]}/', "i": d["photo"], "t": short_time(d), "m": f'Last made {day(d["last_made"])}' if d["last_made"] else STATUS[d["status"]]} for d in pool]
    cards = "".join(f"""<li class="dish" data-kind="{d['kind']}" data-status="{d['status']}" data-min="{minutes(d['total_time'] or d['active_time']) or 999}" data-find="{e(f"{d['title']} {KINDS[d['kind']]} {plain(d['ingredients'])}".lower())}">
<a href="/recipes/{d['slug']}/">{plate(d['title'], d['photo'], '(min-width: 60rem) 300px, 46vw')}<span class="dish__text"><h3>{e(d['title'])}</h3><span class="dish__meta"><span class="num">{e(short_time(d))}</span>{tag(d['status'])}</span></span></a></li>""" for d in ds)

    def seg(name, legend, opts):
        r = "".join(f'<input type="radio" name="{name}" id="{name}-{k or "all"}" value="{k}"{" checked" if not k else ""}><label for="{name}-{k or "all"}">{v}</label>' for k, v in opts)
        return f'<fieldset class="seg"><legend class="visually-hidden">{legend}</legend>{r}</fieldset>'

    def nxt(d):
        if d["next_time"]:
            t = plain(lines(d["next_time"])[0].removeprefix("- "))
            cut = t.find(". ", 20)
            return t if len(t) <= 90 or cut < 0 else t[:cut + 1]
        return "Made, but nobody wrote down a verdict." if d["last_made"] else "Cook it, then give it a verdict."
    todo = sorted([d for d in ds if d["status"] != "tested"], key=lambda d: ["tweaks", "untested", "open"].index(d["status"]))
    rows = "".join(f'<li><a href="/recipes/{d["slug"]}/"><span class="row__name">{e(d["title"])}</span><span class="row__next">{e(nxt(d))}</span>{tag(d["status"])}</a></li>' for d in todo)
    n = {g["slug"]: sum(g["slug"] in d["gear"] for d in ds) for g in gear}
    used = sorted([g for g in gear if n[g["slug"]]], key=lambda g: -n[g["slug"]])[:5]
    grows = "".join(f'<li><span class="row__name">{e(g["name"])}</span><span class="row__next">{e(g["note"])}</span><span class="num row__count">{n[g["slug"]]} {"recipe" if n[g["slug"]] == 1 else "recipes"}</span></li>' for g in used)
    deal = f"""<div class="deal" data-deal aria-live="polite">
<span class="stock deal__under" aria-hidden="true"></span><span class="stock deal__under deal__under--2" aria-hidden="true"></span>
<a class="stock deal__card" href="/recipes/{lead['slug']}/">{plate(lead['title'], lead['photo'], '(min-width: 60rem) 560px, 92vw', eager=True)}
<span class="deal__label"><span class="deal__name">{e(lead['title'])}</span><span class="deal__time num">{e(short_time(lead))}</span><span class="deal__made">{'Last made ' + day(lead['last_made']) if lead['last_made'] else STATUS[lead['status']]}</span></span></a>
</div>""" if lead else ""
    still = f'<div class="kit__print stock">{plate("The kitchen counter", "kitchen", "(min-width: 60rem) 500px, 92vw")}</div>' if has_kitchen else ""
    return page(NAME, "Everything we cook at home, how each dish turned out, and what is in the kitchen.", f"""
<section class="hero"><div class="container hero__grid">
<div class="hero__text">
<h1>What are we making tonight?</h1>
<p class="lead">{f"{w(len(ds))} {"dish" if len(ds) == 1 else "dishes"} we cook at home, and how each turned out." if ds else "Nothing in the book yet."}</p>
<div class="acts">{'<button class="btn" type="button" data-pick>Pick one for us</button>' if len(pool) > 1 else ""}<a class="link" href="#recipes">See every recipe</a></div>
</div>
{deal}
</div></section>
{"" if pub else __import__("plan_pages").tonight(st)}
<script type="application/json" id="pick-data">{json.dumps(pick).replace('<', chr(92) + 'u003c')}</script>

<section class="sec" id="recipes"><div class="container">
<div class="headrow"><h2>Every recipe so far</h2>
<div class="find"><label for="q">Find a dish or an ingredient</label><input id="q" name="q" type="search" autocomplete="off" placeholder="spinach, eggs, soup"></div></div>
<form class="filters" data-filters>
{seg('kind', 'Kind of dish', [('', 'All'), *KINDS.items()])}
{seg('status', 'How it turned out', [('', 'Any result'), *STATUS.items()])}
<div class="seg"><input type="checkbox" name="quick" id="quick" value="1"><label class="quick" for="quick">30 minutes or less</label></div>
</form>
<div class="countrow"><p class="count" role="status" data-count></p>{'' if pub else f'<a class="link" href="{eb}/recipes/new">Add a recipe</a>'}</div>
<ul class="dishes" data-dishes>{cards}</ul>
<div class="empty" data-empty hidden><p>Nothing matches all of that.</p><button class="btn" type="button" data-clear>Show every recipe</button></div>
</div></section>

{f'''<section class="sec band" id="next"><div class="container">
<div class="headrow"><h2>Still getting these right</h2><p class="lead">{w(len(tested))} {"dish is" if len(tested) == 1 else "dishes are"} tested. These are waiting on a first run, or another go.</p></div>
<ul class="rows">{rows}</ul>
</div></section>''' if todo else ''}

{'' if pub or not used else f'''<section class="sec" id="kitchen"><div class="container kit">
{still}
<div class="kit__text"><h2>What we cook with most</h2>
<ul class="rows rows--kit">{grows}</ul>
<a class="link" href="/kitchen/">See all the equipment</a></div>
</div></section>'''}
""", me, "home", eb, anon=bool(pub), head=og(NAME, "The dishes we cook at home, and how each turned out.", base + "/", f"{base}/img/{lead['photo']}-share.jpg" if lead and lead["photo"] else "") if base else "")


def recipe(st, d, me, eb, pub=None, base="", paints=False):
    why = None if pub else (st.pub.why_not(d) if base else None)
    household = [] if pub else st.household()
    everyone = st.all("recipe")
    if pub:
        d, everyone = pub.view(d), [v for v in map(pub.view, everyone) if v]
    facts = [("Serves", d["serves"]), ("Hands on", d["active_time"]), ("Start to finish", d["total_time"]),
             ("Last made", day(d["last_made"], True) if d["last_made"] else "Not yet" if d["status"] == "untested" else ""), ("From", d["source"])]
    dl = "".join(f"<div><dt>{k}</dt><dd>{inline(v)}</dd></div>" for k, v in facts if v)
    hand = f'<div class="slip stock"><h2>Next time</h2>{bullets(d["next_time"])}</div>' if d["next_time"] else ""
    for who, what in conflicts(d, household):
        hand += f'<div class="slip stock"><h2>For {e(who)}</h2><p>{"Leave out the black pepper, or put it on the table." if what == "black pepper" else f"This one has {e(what)}, which {e(who)} avoids."}</p></div>'
    rest = "".join(f'<section class="more"><h2>{e(t)}</h2><div>{bullets(b)}</div></section>' for t, b in note_sections(d["notes"]))
    cooks = [] if pub else st.cooks(d["slug"])
    if cooks:
        rest += '<section class="more"><h2>Times we made it</h2><div><ul class="notes">' + "".join(
            f'<li><strong>{day(c["date"], True)}, {e(c["who"])}</strong>{". " + STATUS[c["verdict"]] if c["verdict"] else ""}{". " + inline(c["note"]) if c["note"] else ""}</li>' for c in cooks[:20]) + "</ul></div></section>"
    gear = [g for g in (st.get("equipment", s) for s in d["gear"]) if g and not g["archived"]]
    eq = ""
    if d["equipment"] or gear:
        eq = f'<div class="eq"><h2>Equipment</h2>{bullets(d["equipment"]) or bullets(chr(10).join("- " + g["name"] for g in gear))}<a class="link" href="/kitchen/">See all the equipment</a></div>'
    same = [x for x in everyone if x["kind"] == d["kind"] and x["slug"] != d["slug"]]
    sib = "".join(f'<li><a href="/recipes/{x["slug"]}/"><span class="row__name">{e(x["title"])}</span><span class="row__next num">{e(short_time(x))}</span>{tag(x["status"])}</a></li>' for x in same)
    arch = f'<div class="container"><div class="slip stock slip--alone"><h2>In the archive</h2><p>This recipe is off the shelf. <a href="{eb}/recipes/{d['slug']}/history">Bring it back</a> from its history.</p></div></div>' if d["archived"] else ""
    by = "" if pub or d["who"] == "import" else f'<p class="by">Last changed by {e(d["who"])}{"" if d["via"] == "the web page" else " through " + e(d["via"])}, {when(d["updated_at"])}</p>'
    url, img = f"{base}/recipes/{d['slug']}/", f"{base}/img/{d['photo']}-share.jpg" if d["photo"] else ""
    about = plain(d["description"])[:200] or f"How we make {d['title']}."
    share = f'<button class="btn" type="button" data-share="{e(url)}" data-title="{e(d["title"])}">Share it</button>' if base and not why else ""
    tools = ""
    if not pub:
        tools = f'<a class="btn" href="{eb}/recipes/{d["slug"]}/made">We made this</a><a class="link" href="{eb}/recipes/{d["slug"]}/edit">Edit the recipe</a>{f"""<a class="link" href="/chef?recipe={d["slug"]}">Ask the Sous Chef</a>""" if me else ""}{f"""<a class="link" href="/recipes/{d["slug"]}/paint">Paint a picture</a>""" if me and paints else ""}<a class="link" href="{eb}/recipes/{d["slug"]}/history">History</a>'
    seen = "" if pub or not base else f'<p class="by">{"Only your household can see this one. " + e(why) if why else "Anyone with the link can see this recipe. They don’t see equipment, who avoids what, or the times you made it."}</p>'
    return page(f'{d["title"]}, {NAME}', about[:150], f"""
{arch}<article data-recipe="{d['slug']}">
<header class="container rhead">
<div class="rhead__text"><h1 class="display-s">{e(d['title'])}</h1>
<p class="rhead__desc">{inline(d['description'])}</p>
<div class="acts"><button class="btn" type="button" data-cook>Start cooking</button>{share}{tag(d['status'])}</div><p class="by" role="status" data-shared></p>
<dl class="facts">{dl}</dl></div>
<div class="rhead__print stock">{plate(d['title'], d['photo'], '(min-width: 60rem) 600px, 92vw', eager=True)}{f"""<p class="by by--plate"><a class="link" href="/recipes/{d["slug"]}/paint">Paint a picture of it</a></p>""" if me and paints and not d["photo"] else ""}</div>
</header>
{f'<div class="container slips">{hand}</div>' if hand else ''}
<div class="container work">
<div class="work__ings" data-ings><h2>Ingredients</h2>{ingredients(d['ingredients'])}
<button class="link link--btn" type="button" data-untick hidden>Clear the ticks</button>{eq}</div>
<div class="work__steps" data-steps><h2>Method</h2>{steps(d['steps'])}</div>
</div>
{f'<div class="band"><div class="container mores">{rest}</div></div>' if rest else ''}
</article>
{"" if pub else f'''<section class="sec sec--s"><div class="container"><div class="acts acts--after">{tools}</div>{seen}{by}</div></section>'''}
{f'<section class="sec sec--s"><div class="container"><h2>More {KINDS[d["kind"]].lower()}</h2><ul class="rows">{sib}</ul></div></section>' if sib else ''}
<dialog class="cook" data-cookmode aria-label="Cooking {e(d['title'])}">
<div class="cook__top"><p class="cook__name">{e(d['title'])}</p><button class="btn" type="button" data-close>Done cooking</button></div>
<div class="cook__body"><p class="cook__n num" data-n></p><div class="cook__step" data-step tabindex="-1"></div><div class="cook__timers" data-start></div></div>
<ul class="cook__running" data-running aria-live="polite"></ul>
<div class="cook__nav"><button class="btn" type="button" data-prev>Back</button><button class="btn btn--quiet" type="button" data-showings aria-expanded="false">Ingredients</button><button class="btn btn--main" type="button" data-next>Next step</button></div>
<div class="cook__ings" data-cookings hidden></div>
</dialog>
""", me, "recipe", eb, anon=bool(pub), head=og(d["title"], about, url, img) + jsonld(d, url, img) if base and not why else "")


def kitchen(st, has_kitchen, me, eb):
    ds, notes = st.all("recipe"), st.all("note")
    tr = "".join(f'<tr><th scope="row">{e(g["name"])}</th><td class="num">{e(g["size"])}</td><td>{e(g["note"])}</td><td>'
                 + ", ".join(f'<a href="/recipes/{d["slug"]}/">{e(d["title"])}</a>' for d in ds if g["slug"] in d["gear"])
                 + f'</td><td class="gear__edit"><a href="{eb}/kitchen/{g["slug"]}/edit" aria-label="Edit {e(g["name"])}">Edit</a></td></tr>' for g in st.all("equipment"))
    rules = "".join(f'<li><h3>{inline(n["title"])}</h3><p>{inline(n["body"])}</p><a class="link" href="{eb}/kitchen/notes/{n["slug"]}/edit" aria-label="Edit {e(n["title"])}">Edit</a></li>' for n in notes if n["type"] == "quirk")
    full = "".join(f'<details class="shelf"><summary><h3>{e(n["title"])}</h3></summary>{bullets(n["body"])}<p><a class="link" href="{eb}/kitchen/notes/{n["slug"]}/edit">Edit</a></p></details>' for n in notes if n["type"] == "shelf")
    pr = f'<div class="rhead__print stock">{plate("A stand mixer, a skillet and a slow cooker on the counter", "kitchen", "(min-width: 60rem) 600px, 92vw", eager=True)}</div>' if has_kitchen else ""
    return page(f"Equipment, {NAME}", "What is in our kitchen, how big it is, and what it will not do.", f"""
<header class="container rhead"><div class="rhead__text"><h1>What’s in the kitchen</h1>
<p class="lead">How big it is, what it’s good at, and what it won’t do.</p>
<div class="acts"><a class="btn" href="#all">See the list</a><a class="link" href="#rules">Read the quirks</a></div></div>{pr}</header>
<section class="sec" id="all"><div class="container"><div class="headrow"><h2>The whole list</h2><p><a class="link" href="{eb}/kitchen/new">Add something</a></p></div>
<table class="gear"><thead><tr><th scope="col">Item</th><th scope="col">Size</th><th scope="col">Worth knowing</th><th scope="col">Used for</th><th scope="col"><span class="visually-hidden">Edit</span></th></tr></thead><tbody>{tr}</tbody></table>
</div></section>
<section class="sec band" id="rules"><div class="container"><div class="headrow"><h2>What this kitchen won’t do</h2><p><a class="link" href="{eb}/kitchen/notes/new?type=quirk">Add a quirk</a></p></div>{f"<ul class=rules>{rules}</ul>" if rules else "<p class=lead>Nothing yet. An oven that runs hot, no open flame, a tiny freezer: the Sous Chef works around whatever is here.</p>"}</div></section>
<section class="sec"><div class="container"><div class="headrow"><h2>Makes, models and parts</h2><p><a class="link" href="{eb}/kitchen/notes/new?type=shelf">Add a list</a></p></div>{f"<div class=shelves>{full}</div>" if full else ""}</div></section>
""", me, "kitchen", eb)


# ---------- forms ----------
def wrap(title, lead, inner, me=None, bare=False, err="", cls="", eb="", head="", scripts=()):
    er = f'<p class="err" role="alert">{e(err)}</p>' if err else ""
    return page(f"{title}, {NAME}", title, f'<section class="container paper"><h1 class="display-s">{e(title)}</h1>{f"<p class=lead>{lead}</p>" if lead else ""}{er}{inner}</section>', me, cls, eb, bare, head=head, scripts=scripts)


def field(name, label, val="", help_="", kind="text", rows=0, **at):
    extra = "".join(f' {k.replace("_", "-")}="{e(str(v))}"' if v is not True else f" {k}" for k, v in at.items() if v not in (None, False))
    d = f' aria-describedby="{name}-h"' if help_ else ""
    box = f'<textarea id="{name}" name="{name}" rows="{rows}"{d}{extra}>\n{e(val or "")}</textarea>' if rows else f'<input id="{name}" name="{name}" type="{kind}" value="{e(str(val or ""))}"{d}{extra}>'
    return f'<div class="f"><label for="{name}">{label}</label>{box}{f"<p class=f__help id={name}-h>{help_}</p>" if help_ else ""}</div>'


def choice(name, legend, opts, cur):
    return f'<fieldset class="f"><legend>{legend}</legend><div class="seg">' + "".join(
        f'<input type="radio" name="{name}" id="{name}-{k}" value="{k}"{" checked" if k == cur else ""}><label for="{name}-{k}">{v}</label>' for k, v in opts.items()) + "</div></fieldset>"


def recipe_form(st, d, me, err="", new=False):
    g = "".join(f'<input type="checkbox" name="gear" id="g-{x["slug"]}" value="{x["slug"]}"{" checked" if x["slug"] in (d.get("gear") or []) else ""}><label for="g-{x["slug"]}">{e(x["name"])}</label>' for x in st.all("equipment"))
    v = lambda k: d.get(k) or ""
    back = "/" if new else f"/recipes/{d['slug']}/"
    return wrap("Add a recipe" if new else f"Edit {d['title']}", "", f"""
<form class="form" method="post" enctype="multipart/form-data">
<input type="hidden" name="version" value="{d.get('version', '')}">
{field('title', 'Name', v('title'), required=True, maxlength=120)}
{choice('kind', 'Shelf', KINDS, v('kind') or 'dinner')}
{choice('status', 'How it turned out', STATUS, v('status') or 'untested')}
{field('description', 'In a line or two', v('description'), rows=3, maxlength=600)}
<div class="f2">{field('serves', 'Serves', v('serves'))}{field('active_time', 'Hands-on time', v('active_time'), placeholder='15 min')}{field('total_time', 'Start to finish', v('total_time'), placeholder='1 hr 10 min')}{field('last_made', 'Last made', v('last_made'), kind='date', max=today().isoformat())}</div>
{field('ingredients', 'Ingredients', v('ingredients'), 'One to a line. Start a line with # to name a group, like # Sauce.', rows=12, required=True)}
{field('steps', 'Method', v('steps'), 'One step to a line, no numbers. Times like 8 min get a timer.', rows=14, required=True)}
{field('next_time', 'Next time', v('next_time'), 'What to do differently. It shows at the top of the recipe.', rows=3)}
{field('notes', 'Notes', v('notes'), 'Start a line with ## for a heading and - for a bullet.', rows=10)}
{field('equipment', 'Equipment to get out', v('equipment'), 'Start each line with -.', rows=4)}
<fieldset class="f"><legend>From our kitchen</legend><div class="seg seg--wrap">{g}</div></fieldset>
{field('source', 'Where it came from', v('source'))}
{choice('shared', 'Who can see it', {'1': 'Anyone', '0': 'Just us'}, '0' if d.get('shared') is False else '1')}
<div class="f"><label for="photo_file">{'A photo of it' if not v('photo') else 'A new photo of it'}</label><input id="photo_file" name="photo_file" type="file" accept="image/jpeg,image/png,image/webp"><p class="f__help">It gets cropped to a square.</p></div>
<div class="acts"><button class="btn btn--main" type="submit">{'Add it' if new else 'Save'}</button><a class="link" href="{back}">Cancel</a></div>
</form>""", me, err=err)


def gear_form(d, me, err="", new=False):
    arch = "" if new else f'<form class="form form--s" method="post" action="/kitchen/{d["slug"]}/archive"><button class="link link--btn" type="submit">We don’t have this any more</button></form>'
    return wrap("Add something" if new else f"Edit {d['name']}", "", f"""
<form class="form" method="post"><input type="hidden" name="version" value="{d.get('version', '')}">
{field('name', 'What it is', d.get('name'), required=True, maxlength=100)}{field('size', 'Size', d.get('size'), maxlength=120)}{field('note', 'Worth knowing', d.get('note'), maxlength=300)}
<div class="acts"><button class="btn btn--main" type="submit">{'Add it' if new else 'Save'}</button><a class="link" href="/kitchen/">Cancel</a></div></form>{arch}""", me, err=err)


def note_form(d, me, err="", new=False):
    shelf = d.get("type") == "shelf"
    arch = "" if new else f'<form class="form form--s" method="post" action="/kitchen/notes/{d["slug"]}/archive"><button class="link link--btn" type="submit">Remove this</button></form>'
    return wrap(("Add a list" if shelf else "Add a quirk") if new else f"Edit {d['title']}", "", f"""
<form class="form" method="post"><input type="hidden" name="version" value="{d.get('version', '')}"><input type="hidden" name="type" value="{'shelf' if shelf else 'quirk'}">
{field('title', 'Name of the list' if shelf else 'In a few words', d.get('title'), required=True, maxlength=120, placeholder='Small appliances' if shelf else 'The oven runs hot')}
{field('body', 'What is on it' if shelf else 'What to do about it', d.get('body'), 'Start each line with -.' if shelf else '', rows=10 if shelf else 4, maxlength=12000)}
<div class="acts"><button class="btn btn--main" type="submit">{'Add it' if new else 'Save'}</button><a class="link" href="/kitchen/">Cancel</a></div></form>{arch}""", me, err=err)


def setup(err=""):
    return wrap("Set up your kitchen", "You’ll be the owner: the one who adds people and looks after the settings.", f"""
<form class="form form--s" method="post">{field('name', 'Your first name', required=True, maxlength=40, autocomplete='given-name')}
{field('pin', 'Choose a six-digit PIN', '', 'You need it to change recipes. Reading never asks.', kind='password', inputmode='numeric', autocomplete='new-password', maxlength=6, required=True)}
{field('pin2', 'The same PIN again', kind='password', inputmode='numeric', autocomplete='new-password', maxlength=6, required=True)}
<div class="f seg"><input type="checkbox" name="samples" id="samples" value="1" checked><label for="samples">Start with a few sample recipes</label></div>
<div class="acts"><button class="btn btn--main" type="submit">Open the kitchen</button></div></form>""", bare=True, err=err)


def owner_tools(st, pub):
    rows = "".join(f'<li><div class="log"><div><p class="row__name">{e(p["name"])}</p><p class="by">{"Owner" if p["owner"] else "Can read and change recipes"}{"" if p["pin"] else ". Hasn’t opened their link yet"}</p></div>' + ('' if p["owner"] else f'<form method="post" action="/you/person/{p["id"]}/remove"><button class="link link--btn" type="submit">Remove</button></form>') + '</div></li>' for p in st.q("SELECT * FROM people ORDER BY rowid"))
    return f"""<h2 class="h-sub">People</h2><ul class="rows">{rows}</ul>
<form class="form form--row" method="post" action="/you/person">{field('who', 'Add someone', required=True, maxlength=40, placeholder='First name')}<button class="btn" type="submit">Add them</button></form>
<h2 class="h-sub">Words that stay private</h2><p>Recipes are open to anyone with the link. Text that mentions any of these is left out of what visitors see. Children’s names are a good start.</p>
<form class="form" method="post" action="/you/words">{field('words', 'One to a line', chr(10).join(pub.words()), 'If one turns up in a title, the ingredients or the method, the whole recipe stays private until you reword it.', rows=5)}<div class="acts"><button class="btn" type="submit">Save</button></div></form>"""


def made_form(d, me, err="", note=""):
    return wrap(f"We made {d['title']}", "", f"""
<form class="form" method="post">{field('date', 'When', today().isoformat(), kind='date', max=today().isoformat(), required=True)}
{choice('verdict', 'How was it?', {'tested': 'Good, keep it', 'tweaks': 'Needs tweaks', 'none': 'No verdict yet'}, 'tested')}
{field('note', 'Anything to remember', note, rows=4, maxlength=1500)}
<div class="acts"><button class="btn btn--main" type="submit">Save</button><a class="link" href="/recipes/{d['slug']}/">Cancel</a></div></form>""", me, err=err)


def changes(st, rows, me, title="What changed", d=None, err=""):
    names = {(k, r["slug"]): (r.get("title") or r.get("name")) for k in ("recipe", "equipment", "note") for a in (False, True) for r in st.all(k, a)}
    for c in rows:
        if c["kind"] == "plan":
            names[("plan", c["slug"])] = "Dinners for the week of " + dt.date.fromisoformat(c["slug"]).strftime("%B ") + str(int(c["slug"][8:]))
    latest = {}
    for c in rows:
        latest.setdefault((c["kind"], c["slug"]), c["id"])
    li = ""
    for c in rows:
        n = names.get((c["kind"], c["slug"]), c["slug"])
        who = "Imported" if c["who"] == "import" else f'{e(c["who"])}{"" if c["via"] == "the web page" else " through " + e(c["via"])}'
        cur = st.get(c["kind"], c["slug"])
        btn = f'<form method="post" action="/undo/{c["id"]}"><button class="link link--btn" type="submit">Undo</button></form>' if cur and cur["version"] == c["version"] and c["who"] != "import" else "<span></span>"
        nm = f'<a href="/recipes/{c["slug"]}/">{e(n)}</a>' if c["kind"] == "recipe" else f'<a href="/plan/{c["slug"]}/">{e(n)}</a>' if c["kind"] == "plan" else e(n)
        li += f'<li><div class="log"><div><p class="row__name">{nm}</p><p>{e(c["summary"])}</p><p class="by">{who}, {when(c["at"])}</p></div>{btn}</div></li>'
    act = ""
    if d:
        act = f'<form class="form form--s" method="post" action="/recipes/{d["slug"]}/archive"><input type="hidden" name="restore" value="{int(d["archived"])}"><div class="acts"><button class="btn" type="submit">{"Bring it back" if d["archived"] else "Move it to the archive"}</button><a class="link" href="/recipes/{d["slug"]}/">Back to the recipe</a></div></form>'
    else:
        arch = st.all("recipe", True)
        act = ('<h2 class="h-sub">In the archive</h2><ul class="rows">' + "".join(f'<li><a href="/recipes/{r["slug"]}/history"><span class="row__name">{e(r["title"])}</span><span class="row__next">Open its history to bring it back</span></a></li>' for r in arch) + "</ul>") if arch else ""
    return wrap(title, "", f'{f"<ul class=rows>{li}</ul>" if li else "<p class=lead>Nothing has changed yet.</p>"}{act}', me, err=err)


def pin_form(me, to, err=""):
    return wrap("Your PIN, please", "This device can read. Enter your PIN once to make changes on it.", f"""
<form class="form form--s" method="post" action="/unlock"><input type="hidden" name="to" value="{e(to)}">{field('pin', f'PIN for {e(me["name"])}', kind='password', inputmode='numeric', autocomplete='current-password', maxlength=6, required=True, autofocus=True)}
<div class="acts"><button class="btn btn--main" type="submit">Unlock</button></div></form><div class="form" data-needs-passkey hidden>{passkey(to, "Use a passkey instead", quiet=True)}</div>""", me, err=err, scripts=("signin",))


def join(p, err="", ok=True):
    if not ok:
        return wrap("That link has run out", "Links work once, for a day. Ask for a new one from a device that is already added.", "", bare=True).replace(NAME, "Kitchen")
    pin = "" if p["pin"] else field("pin", "Choose a six-digit PIN", "", "You need it to change recipes. Reading never asks.", kind="password", inputmode="numeric", autocomplete="new-password", maxlength=6, required=True) + field("pin2", "The same PIN again", kind="password", inputmode="numeric", autocomplete="new-password", maxlength=6, required=True)
    return wrap(f"Hello, {p['name']}", "Add this phone or computer to the kitchen. You only do this once on it.", f"""
<form class="form form--s" method="post">{pin}<div class="acts"><button class="btn btn--main" type="submit">Add this device</button></div></form>""", bare=True, err=err)


def locked(to="/"):
    if to.startswith("/connect"):
        return wrap("Sign in here first", "This browser isn’t signed in to the kitchen. Once it is, you’ll come straight back here.", f'<div class="acts"><a class="btn" href="/signin?to={quote(to, safe="")}">Sign in</a></div>', bare=True, cls="signin")
    return wrap("This page is just for us", "The recipes are open to everyone, though.", f'<div class="acts"><a class="btn" href="/">See the recipes</a><a class="link" href="/signin?to={quote(to, safe="")}">Sign in</a></div>', bare=True, cls="signin")


def passkey(to, label="Use a passkey", quiet=False):
    return f'<div data-passkey="use" data-to="{e(to)}" hidden><button class="btn{"" if quiet else " btn--main"}" type="button">{label}</button><p class="err" role="alert" hidden></p></div>'


def signin(to, err=""):
    return wrap("Sign in", "For the people who cook here.", f"""
<div class="ways"><section data-needs-passkey hidden><h2 class="h-sub">With a passkey</h2><p>Your fingerprint, face or screen lock, if you’ve added one here before.</p>{passkey(to)}</section>
<section><h2 class="h-sub">With a device that’s already in</h2><p>This one shows a code. You type it on a phone or computer that’s signed in.</p>
<form method="post" action="/signin/code"><input type="hidden" name="to" value="{e(to)}"><button class="btn" type="submit">Get a code</button></form></section></div>
<p class="aside">Neither of those? Ask whoever looks after this kitchen for a link.</p>""", bare=True, err=err, cls="signin", scripts=("signin",))


def waiting(k, to):
    # The page asks again by itself until the code is approved. It works with scripts off.
    return wrap("Type this on your other device", "There, tap your name, then “Let another device in”.", f"""
<p class="bigcode" aria-label="{' '.join(k['code'])}">{k['code'][:4]} {k['code'][4:]}</p><p class="by" role="status">Waiting. The code lasts ten minutes.</p>
<div class="acts"><a class="link" href="/signin?to={quote(to, safe='')}">Start over</a></div>""", bare=True, cls="signin", head='<meta http-equiv="refresh" content="4">\n')


def let_in(k, me):
    return wrap("Let this device in?", "", f"""
<p class="lead">A <strong>{e(k['label'])}</strong> is showing the code <strong>{k['code'][:4]} {k['code'][4:]}</strong>. It will be signed in as {e(me['name'])}.</p>
<p class="err">Only say yes if you are holding it yourself. Nobody should ever ask you for this code or send you one.</p>
<form class="form" method="post" action="/you/letin"><input type="hidden" name="code" value="{k['code']}"><div class="acts"><button class="btn btn--main" type="submit" name="sure" value="1">Let it in</button><a class="link" href="/you">No</a></div></form>""", me)


def paint(st, d, p, left, me, err=""):
    s = p["state"] if p else ""
    if s == "painting":
        body = '<p class="lead" role="status">Painting. It takes a minute or two, and this page shows it when it’s done. You can leave and come back.</p>'
    else:
        new = ""
        if s == "ready":
            new = f"""<div class="paints"><figure class="stock">{plate("The new picture", p["photo"], "(min-width: 60rem) 440px, 92vw", eager=True)}<figcaption>New</figcaption></figure>{f'<figure class="stock">{plate("The picture now", d["photo"], "(min-width: 60rem) 440px, 92vw")}<figcaption>Now</figcaption></figure>' if d["photo"] else ''}</div>
<form class="acts" method="post"><input type="hidden" name="plate" value="{p['id']}"><button class="btn btn--main" type="submit" name="do" value="use">Use the new one</button><button class="btn" type="submit" name="do" value="drop">Throw it away</button></form>"""
        elif d["photo"]:
            new = f'<div class="paints"><figure class="stock">{plate("The picture now", d["photo"], "(min-width: 60rem) 440px, 92vw", eager=True)}<figcaption>Now</figcaption></figure></div>'
        if s == "failed":
            err = err or p["why"]
        body = f"""{new}<form class="form" method="post">{field('hint', 'Anything it should show' if s != 'ready' else 'Or try again. What should change?', p['hint'] if p and s in ('ready', 'failed') else '', 'In a blue bowl, or with the sauce on the side. Leave it empty and it goes by the recipe.', rows=3, maxlength=300)}
<div class="acts"><button class="btn{'' if s == 'ready' else ' btn--main'}" type="submit" name="do" value="paint"{'' if left else ' disabled'}>{'Paint another' if s == 'ready' else 'Paint it'}</button><a class="link" href="/recipes/{d['slug']}/">Back to the recipe</a></div></form>
<p class="by">{left} left today. The dish’s name, description and ingredients go to the image service. Names on your private list don’t.</p>"""
    return wrap(f"A picture of {d['title']}", "" if s == "painting" else "Nothing changes until you choose it.", body, me, err=err, head='<meta http-equiv="refresh" content="6">\n' if s == "painting" else "")


def message(title, lead, me=None):
    return wrap(title, e(lead), '<div class="acts"><a class="btn" href="/">Back to the kitchen</a></div>', me, bare=not me)


def you(st, me, public, err="", link=None, key=None, kname="", extra="", keys=(), note=""):
    dev = "".join(f'<li><div class="log"><div><p class="row__name">{e(d["label"])}{" (this one)" if d["id"] == me["id"] else ""}</p><p class="by">Added {when(d["created"])}. Last used {when(d["seen"]).split(",")[0]}.</p></div><form method="post" action="/you/device/{d["id"]}/remove"><button class="link link--btn" type="submit">{"Sign out" if d["id"] == me["id"] else "Remove"}</button></form></div></li>' for d in st.q("SELECT * FROM devices WHERE person=? ORDER BY seen DESC, id DESC", me["person"]))
    ag = "".join(f'<li><div class="log"><div><p class="row__name">{e(g["name"])}</p><p class="by">{"Can read and make changes" if "write" in g["scopes"] else "Can only read"}. {"Last used " + when(g["used"]) if g["used"] else "Not used yet"}.</p></div><form method="post" action="/you/agent/{g["id"]}/remove"><button class="link link--btn" type="submit">Disconnect</button></form></div></li>' for g in st.q("SELECT * FROM grants WHERE person=? AND revoked=0 ORDER BY id DESC", me["person"]))
    links = "".join(f'<option value="{p["id"]}"{" selected" if p["id"] == me["person"] else ""}>{e(p["name"])}</option>' for p in st.q("SELECT id,name FROM people WHERE ? OR id=? ORDER BY name", me["owner"], me["person"]))
    made = f'<div class="slip stock slip--alone" role="status"><h2>Open this on the new device</h2><p class="code">{e(link)}</p><p>It works once, for the next 24 hours. Send it privately: whoever opens it is in.</p></div>' if link else ""
    if key:
        made = f'<div class="slip stock slip--alone" role="status"><h2>Key for {e(kname)}</h2><p>Address</p><p class="code">{e(public)}/mcp</p><p>Header</p><p class="code">Authorization: Bearer {e(key)}</p><p>This is the only time the key is shown.</p></div>'
    fam = sorted(st.household(), key=lambda p: (p["id"] != me["person"], p["name"].lower()))
    avoid = "".join(f"""<form class="form" method="post" action="/you/avoids" id="avoids-{e(p['id'])}"><input type="hidden" name="person" value="{e(p['id'])}">{field(f"avoids-{p['id']}", "You" if p["id"] == me["person"] else e(p["name"]), chr(10).join(p["avoids"]), 'One thing to a line. Recipes that use it get a note with your name on it.' if p["id"] == me["person"] else '', rows=3)}<div class="acts"><button class="btn" type="submit">Save{"" if p["id"] == me["person"] else " for " + e(p["name"])}</button></div></form>""" for p in fam)
    return wrap(me["name"], "Your assistants, your devices, and what everyone would rather not eat.", f"""{made}{f'<div class="slip stock slip--alone" role="status"><p>{e(note)}</p></div>' if note else ""}
<h2 class="h-sub">Assistants connected as you</h2>
{f'<ul class="rows">{ag}</ul>' if ag else '<p>None yet.</p>'}
<p class="aside">In the Claude app or on claude.ai, add a custom connector with the address <span class="code">{e(public)}/mcp</span>, then approve it here. Any other assistant needs a key:</p>
<form class="form form--row" method="post" action="/you/key">{field('name', 'Which assistant', '', required=True, maxlength=40, placeholder='Hermes')}{choice('write', 'It can', {'1': 'Read and change', '0': 'Only read'}, '1')}<button class="btn" type="submit">Make a key</button></form>
<h2 class="h-sub" id="devices">Devices</h2><ul class="rows">{dev}</ul>
<form class="form form--row" method="post" action="/you/letin">{field('code', 'Let another device in', placeholder='Its code, like ABCD 2345', autocomplete='off', maxlength=12, required=True)}<button class="btn" type="submit">Next</button></form>
<form class="form form--row" method="post" action="/you/link"><div class="f"><label for="person">Add a device for</label><select id="person" name="person">{links}</select></div><button class="btn" type="submit">Make a link</button></form>
<h2 class="h-sub" id="passkeys">Passkeys</h2><p>Sign in with your fingerprint, face or screen lock. It stands in for your PIN too.</p>
{'<ul class="rows">' + "".join(f'<li><div class="log"><div><p class="row__name">{e(k["label"])}</p><p class="by">Added {when(k["created"])}. {"Last used " + when(k["used"]) if k["used"] else "Not used yet"}.</p></div><form method="post" action="/you/passkey/{k["id"]}/remove"><button class="link link--btn" type="submit">Remove</button></form></div></li>' for k in keys) + '</ul>' if keys else ''}
<div class="form" data-needs-passkey hidden><div data-passkey="new" hidden><button class="btn" type="button">Add a passkey on this device</button><p class="err" role="alert" hidden></p></div></div>
{extra}
<h2 class="h-sub" id="avoids">What everyone avoids</h2>
<p>Anyone here can keep these up to date, for themselves or for each other.</p>
{avoid}
<h2 class="h-sub">Change your PIN</h2>
<form class="form form--row" method="post" action="/you/pin">{field('old', 'PIN now', kind='password', inputmode='numeric', autocomplete='current-password', maxlength=6, required=True)}{field('pin', 'New PIN', kind='password', inputmode='numeric', autocomplete='new-password', maxlength=6, required=True)}<button class="btn" type="submit">Change it</button></form>
""", me, err=err, cls="you", scripts=("signin",))


def consent(client, host, rid, me, err=""):
    return wrap("Let this app into the kitchen?", "", f"""
<p class="lead"><strong>{e(client)}</strong> wants to connect as {e(me['name'])}. It will return to <strong>{e(host)}</strong>. Only say yes if you just started this yourself.</p>
<form class="form form--s" method="post"><input type="hidden" name="req" value="{e(rid)}">
{choice('write', 'It can', {'1': 'Read and change', '0': 'Only read'}, '1')}
{field('pin', f'PIN for {e(me["name"])}', kind='password', inputmode='numeric', autocomplete='current-password', maxlength=6)}
<div class="acts"><button class="btn btn--main" type="submit" name="say" value="yes">Connect it</button><button class="btn" type="submit" name="say" value="no" formnovalidate>No</button></div></form>""", me, err=err)
