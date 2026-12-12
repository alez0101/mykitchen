"""The week's plan, the shopping list and the prep day, as pages."""
import datetime as dt

import plan as P
from pages import choice, field, page, tag, wrap, NAME
from store import KINDS, today
from text import e, inline, short_time


def _when(i, week):
    d = week + dt.timedelta(days=i)
    return f"{P.DAYS[i]}", f"{d:%b} {d.day}"


def tonight(st):
    """For the home page: what is planned tonight, if anything."""
    t = today()
    d, v, recipes = P.load(st, P.week_of(t))
    if not v:
        return ""
    i = (t.weekday() + 1) % 7
    day = d["days"][i]
    dishes = [recipes[s] for s in day["meals"] if s in recipes]
    if not dishes and not day["tag"] and not day["note"]:
        return ""
    what = ", ".join(f'<a href="/recipes/{r["slug"]}/">{e(r["title"])}</a>' for r in dishes) or e(day["note"]) or P.TAGS[day["tag"]]
    return (f'<section class="sec sec--s tonight"><div class="container"><p class="tonight__line"><span class="tonight__k">Tonight</span> {what}'
            f'{f""" <span class="tag tag--{day["tag"]}">{P.TAGS[day["tag"]]}</span>""" if day["tag"] else ""}</p>'
            f'<a class="link" href="/plan/{P.week_of(t).isoformat()}/">The whole week</a></div></section>')


def week(st, wk, me, eb, note="", og_list=None):
    d, version, recipes = P.load(st, wk)
    t = today()
    warn, prep = P.warnings(d, recipes), P.prep(d, recipes, wk)
    thaw = {}
    for x in prep["thaw"]:
        thaw.setdefault(x["day"], []).append(x["text"])
    used = {s for x in d["days"] for s in x["meals"]}
    rows = []
    for i, day in enumerate(d["days"]):
        name, date = _when(i, wk)
        dishes = "".join(f'<li><a href="/recipes/{r["slug"]}/"><span class="day__dish">{e(r["title"])}</span></a><span class="day__time num">{e(short_time(r))}</span>{"" if r["status"] == "tested" else tag(r["status"])}{"<span class=by> In the archive</span>" if r["archived"] else ""}</li>'
                         for r in (recipes[s] for s in day["meals"] if s in recipes))
        bits = []
        if day["tag"] == "leftovers" and not day["meals"]:
            got = P.leftovers_from(d, recipes, i)
            bits.append(f'<p class="day__line">{e(day["note"]) if day["note"] else "Leftovers"}{f""". From {e(got[0]["title"])} on {P.DAYS[got[1]]}.""" if got and got[0]["title"] not in day["note"] else ""}</p>')
        elif day["note"]:
            bits.append(f'<p class="day__line">{inline(day["note"])}</p>')
        if not day["meals"] and day["tag"] in ("", "quick", "late"):
            ideas = P.suggest(recipes, day["tag"], used, 3)
            bits.append('<p class="day__line day__empty">Nothing planned yet.' + (f' Ideas: {", ".join(f"""<a href="/recipes/{r["slug"]}/">{e(r["title"])}</a>""" for r in ideas)}.' if ideas else "") + "</p>")
        bits += [f'<p class="day__warn">{e(w)}</p>' for w in warn.get(i, [])]
        bits += [f'<p class="day__ahead"><span class="day__k">Tonight</span> {e(x)}.</p>' for x in thaw.get(i, [])]
        if i == prep["day"] and prep["jobs"]:
            bits.append(f'<p class="day__ahead"><span class="day__k">Prep day</span> <a href="#prep">{len(prep["jobs"])} {"job" if len(prep["jobs"]) == 1 else "jobs"} to get ahead</a>.</p>')
        today_ = wk + dt.timedelta(days=i) == t
        rows.append(f'<li class="day{" is-today" if today_ else ""}"{" aria-current=date" if today_ else ""}><div class="day__when"><span class="day__name">{name}</span><span class="day__date num">{date}{" · today" if today_ else ""}</span>'
                    f'{f"""<span class="tag tag--{day["tag"]}">{P.TAGS[day["tag"]]}</span>""" if day["tag"] else ""}</div>'
                    f'<div class="day__what">{f"<ul class=day__dishes>{dishes}</ul>" if dishes else ""}{"".join(bits)}</div></li>')
    groups = P.groceries(d, recipes, wk)
    shop = ""
    for g in groups:
        items = "".join(f'<li><label class="ing"><input type="checkbox" name="{e(it["key"])}"><span><span class="buy__name">{e(it["name"])}</span>{f""" <span class="buy__amt num">{e(it["amount"])}</span>""" if it["amount"] else ""}{" <span class=by>optional</span>" if it["optional"] else ""}'
                        f'{f"""<span class="buy__for">{e(", ".join(it["for"]))}</span>""" if it["for"] else ""}</span></label></li>' for it in g["items"])
        shop += f'<section class="buy__aisle{" buy__aisle--cupboard" if g["aisle"].startswith("Check") else ""}"><h3>{e(g["aisle"])}</h3><ul class="ings">{items}</ul></section>'
    jobs = ""
    for j in prep["jobs"]:
        sub = "".join(f"<li>{e(x)}</li>" for x in j.get("list", []))
        jobs += f'<li><p class="row__name">{e(j["text"])}</p>{f"<ul class=notes>{sub}</ul>" if sub else ""}{f"""<p class="by">For {e(", ".join(j["for"]))}</p>""" if j["for"] else ""}</li>'
    prev, nxt = wk - dt.timedelta(days=7), wk + dt.timedelta(days=7)
    edit = eb + f"/plan/{wk.isoformat()}"
    acts = f'<a class="btn btn--main" href="{edit}/edit">{"Plan the week" if not version else "Change the plan"}</a>'
    if eb == "" and any(not x["meals"] and x["tag"] in ("", "quick", "late") for x in d["days"]):
        acts += f'<form method="post" action="/plan/{wk.isoformat()}/fill"><button class="btn" type="submit">Fill the empty nights</button></form>'
    if eb == "" and not version and P.load(st, prev)[1]:
        acts += f'<form method="post" action="/plan/{wk.isoformat()}/repeat"><button class="btn" type="submit">Start from last week</button></form>'
    pname = P.DAYS[prep["day"]]
    return page(f"The week of {P.week_name(wk)}, {NAME}", "Dinners for the week, one shopping list, and what to do ahead.", f"""
<header class="container rhead rhead--plan"><div class="rhead__text">
<p class="weeknav"><a class="link" href="/plan/{prev.isoformat()}/" rel="prev">Week before</a>{"" if wk == P.week_of(t) else f'<a class="link" href="/plan/">This week</a>'}<a class="link" href="/plan/{nxt.isoformat()}/" rel="next">Week after</a></p>
<h1 class="display-s">Dinners, {e(P.week_name(wk))}</h1>
{f'<p class="lead">{inline(d["note"])}</p>' if d["note"] else '<p class="lead">Mark the quick nights, the late ones and a leftovers night, then shop once.</p>'}
{f'<div class="slip stock slip--alone" role="status"><p>{e(note)}</p></div>' if note else ""}
<div class="acts">{acts}</div></div></header>
<section class="sec sec--week" id="week"><div class="container"><ul class="week">{"".join(rows)}</ul></div></section>
<section class="sec band" id="prep"><div class="container"><div class="headrow"><h2>{pname} prep</h2><p class="lead">{"Get these done on " + pname + " and the week cooks itself faster." if prep["jobs"] else ("Nothing to get ahead on for these dinners. Notes like “make ahead” or “freezes well” in a recipe show up here." if used else "Nothing to get ahead on yet. Plan some dinners first.")}</p></div>
{f'<ul class="rows rows--prep">{jobs}</ul>' if jobs else ""}</div></section>
<section class="sec" id="shop" data-shop="{wk.isoformat()}"><div class="container"><div class="headrow"><h2>Shopping list</h2>
<div class="acts">{'<button class="btn" type="button" data-copylist>Copy the list</button><button class="link link--btn" type="button" data-untick hidden>Clear the ticks</button>' if groups else ""}</div></div>
<p class="by" role="status" data-copied></p>
{f"""<form class="sendlist" method="post" action="/plan/{wk.isoformat()}/send" data-sendlist><input type="hidden" name="have" value="">
<button class="btn btn--main" type="submit">Send to OurGroceries</button><span class="seg"><input type="checkbox" name="cupboard" id="og-cupboard" value="1"><label class="quick" for="og-cupboard">Include the cupboard</label></span>
<span class="by">Goes to your {e(og_list)} list. Ticked items stay behind, and anything already there isn’t added twice.</span></form>""" if og_list and groups and eb == "" else ""}
{f'<div class="buy">{shop}</div>' if shop else '<p class="lead">Plan a dinner and its ingredients land here, added up.</p>'}
<p class="aside">Amounts are added up when the units match. Tick what you already have; ticks stay on this device.</p>
</div></section>
""", me, "plan", eb)


def form(st, wk, d, version, me, err=""):
    _, _, recipes = P.load(st, wk)
    live = [r for r in recipes.values() if not r["archived"]]
    order = ["dinner", "sides", "breakfast", "baking"]

    def pick(name, cur):
        opts = '<option value="">Nothing</option>'
        for k in order:
            rs = sorted((r for r in live if r["kind"] == k), key=lambda r: r["title"].lower())
            if rs:
                opts += f'<optgroup label="{e(KINDS[k])}">' + "".join(f'<option value="{r["slug"]}"{" selected" if r["slug"] == cur else ""}>{e(r["title"])}{" · " + short_time(r) if short_time(r) else ""}</option>' for r in rs) + "</optgroup>"
        if cur and cur in recipes and recipes[cur]["archived"]:
            opts += f'<option value="{cur}" selected>{e(recipes[cur]["title"])} (archived)</option>'
        return f'<div class="f"><label for="{name}">{"Dinner" if name.endswith("-0") else "And"}</label><select id="{name}" name="{name}">{opts}</select></div>'

    days = ""
    for i, day in enumerate(d["days"]):
        name, date = _when(i, wk)
        n = max(2, len(day["meals"]))
        sel = "".join(pick(f"d{i}-{j}", day["meals"][j] if j < len(day["meals"]) else "") for j in range(n))
        days += f"""<fieldset class="pday"><legend>{name} <span class="num">{date}</span></legend>
{choice(f"t{i}", "What kind of night", {"": "Usual", "quick": "Quick", "late": "Late", "leftovers": "Leftovers", "out": "Eating out"}, day["tag"])}
<div class="pday__meals">{sel}</div>
{field(f"n{i}", "Note", day["note"], maxlength=200, placeholder="Swim lessons till 6, or frozen pizza")}</fieldset>"""
    prep = "".join(f'<option value="{i}"{" selected" if i == d["prep_day"] else ""}>{n}</option>' for i, n in enumerate(P.DAYS))
    return wrap(f"Plan the week of {P.week_name(wk)}", "Quick nights get dinners of 30 minutes or less. Late nights suit a slow cooker or something that reheats. A leftovers night needs nothing cooked.", f"""
<form class="form" method="post"><input type="hidden" name="version" value="{version}">
{days}
<div class="f"><label for="prep_day">Prep day</label><select id="prep_day" name="prep_day">{prep}</select><p class="f__help">The suggestions for chopping, sauces and batch cooking are for the dinners from that day on.</p></div>
{field("extras", "Also on the shopping list", d["extras"], "One thing to a line: milk, lunches, paper towels.", rows=5, maxlength=3000)}
{field("note", "A note for the week", d["note"], rows=2, maxlength=1500)}
<div class="acts"><button class="btn btn--main" type="submit">Save the week</button><a class="link" href="/plan/{wk.isoformat()}/">Cancel</a></div>
</form>""", me, err=err)


def read_form(f, d):
    """The posted form, as a plan. Fields a form doesn't send keep what they were."""
    days = []
    for i in range(7):
        meals = [str(f.get(f"d{i}-{j}", "")) for j in range(4)]
        t = str(f.get(f"t{i}", ""))
        days.append({"tag": t if t in P.TAGS else "", "meals": [m for m in meals if m], "note": str(f.get(f"n{i}", ""))})
    pd = str(f.get("prep_day", "0"))
    return {"days": days, "prep_day": int(pd) if pd.isdigit() else 0, "extras": str(f.get("extras", "")), "note": str(f.get("note", ""))}


def og_settings(og):
    c = og.settings()
    if c:
        return f"""<h2 class="h-sub" id="ourgroceries">OurGroceries</h2><p>Connected as {e(c["email"])}. The week’s shopping goes to the {e(c["list"])} list.</p>
<form class="form form--row" method="post" action="/you/ogoff"><button class="btn" type="submit">Disconnect</button></form>"""
    return f"""<h2 class="h-sub" id="ourgroceries">OurGroceries</h2><p>Connect it and the week’s page gets a button that sends the shopping list there. OurGroceries has no official way in, so this signs in as you, the way its own website does, and can stop working if they change it. The email and password are kept on this server.</p>
<form class="form form--row" method="post" action="/you/og">{field("og-email", "Email", "", kind="email", autocomplete="off", maxlength=200, required=True).replace('name="og-email"', 'name="email"')}{field("og-password", "Password", "", kind="password", autocomplete="off", maxlength=200, required=True).replace('name="og-password"', 'name="password"')}{field("og-list", "Which list", "", maxlength=100, placeholder="The first one").replace('name="og-list"', 'name="list"')}<button class="btn" type="submit">Connect</button></form>"""
