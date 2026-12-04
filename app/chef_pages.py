"""The Sous Chef's pages. Same card stock, same faces."""
import difflib, json

import config
from pages import NAME, choice, field, page, tag, when
from store import KINDS
from text import bullets, conflicts, e, ingredients, inline, lines, plain, steps

IDEAS = ["I have chicken thighs, spinach and 30 minutes", "A make-ahead breakfast for the week", "Something new for the air fryer", "A dessert for a potluck of 20"]
FOR_RECIPE = ["Double it", "Make it faster", "Make it milder for kids", "I’m missing an ingredient", "Make it in the air fryer"]
NAMES = {"title": "Name", "kind": "Shelf", "description": "In a line or two", "serves": "Serves", "active_time": "Hands-on time", "total_time": "Start to finish", "ingredients": "Ingredients",
         "steps": "Method", "next_time": "Next time", "notes": "Notes", "equipment": "Equipment to get out", "gear": "From our kitchen", "source": "Where it came from"}


def composer(action, placeholder, closed, slug="", ideas=()):
    if closed:
        return f'<p class="err" role="status">{e(closed)}</p>'
    chips = "".join(f'<button class="chip" type="button" data-idea>{e(i)}</button>' for i in ideas)
    return f"""<form class="ask" method="post" action="{action}" enctype="multipart/form-data" data-ask>
<input type="hidden" name="recipe" value="{e(slug)}"><label class="visually-hidden" for="say">Message to the Sous Chef</label>
<textarea id="say" name="say" rows="2" maxlength="4000" placeholder="{e(placeholder)}"></textarea><button class="btn btn--main" type="submit">Send</button>
<div class="ask__pics"><input class="visually-hidden" id="pics" name="pics" type="file" accept="image/*" multiple><label class="chip" for="pics">Add a photo</label><ul class="pics" data-pics></ul></div>
<p class="err" role="alert" data-ask-err hidden></p></form>{f'<div class="chips" data-ideas>{chips}</div>' if chips else ''}"""


def start(chef, st, me, recipe=None, err=""):
    closed = chef.why_closed()
    past = "".join(f'<li><a href="/chef/{c["id"]}"><span class="row__name">{e(c["title"])}</span><span class="row__next">{when(c["updated"])}</span><span></span></a></li>' for c in chef.chats(me["person"]))
    if recipe:
        head = f'<h1 class="display-s">What should change about {e(recipe["title"])}?</h1><p class="lead">It reads the recipe and your notes, then shows you a draft. You decide what gets saved.</p>'
        box = composer("/chef", "Less salt, and enough for eight", closed, recipe["slug"], FOR_RECIPE)
    else:
        head = '<h1 class="display-s">What should we cook up?</h1><p class="lead">Tell the Sous Chef what you have, or what you’re in the mood for. Or show it: a photo of the fridge, a dish that went wrong, a recipe card.</p>'
        box = composer("/chef", "What’s in the fridge? Type it, or add a photo", closed, "", IDEAS)
    return page(f"Sous Chef, {NAME}", "Craft and adjust recipes.", f"""<section class="container paper chef">{head}{f'<p class="err" role="alert">{e(err)}</p>' if err else ''}{box}
{f'<h2 class="h-sub">Earlier</h2><ul class="rows">{past}</ul>' if past and not recipe else ''}</section>""", me, "chef", scripts=("chef",))


def _diff(old, new):
    """Line by line, with what went and what came in."""
    a, b, out = lines(old), lines(new), []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            same = a[i1:i2]
            out += [f"<li>{inline(x.lstrip('#>- '))}</li>" for x in same]
        else:
            out += [f'<li class="gone"><span class="visually-hidden">Taken out: </span><del>{inline(x.lstrip("#>- "))}</del></li>' for x in a[i1:i2]]
            out += [f'<li class="came"><span class="visually-hidden">Put in: </span><ins>{inline(x.lstrip("#>- "))}</ins></li>' for x in b[j1:j2]]
    return f'<ul class="diff">{"".join(out)}</ul>'


def draft(st, pub, d, cid):
    doc, base = json.loads(d["doc"]), st.get("recipe", d["base"]) if d["base"] else None
    warn = "".join(f'<p class="draft__warn">{e(w)} avoids {e(x)}, and this has it.</p>' for w, x in conflicts(doc, st.household()))
    gear = {g["slug"]: g["name"] for g in st.all("equipment")}
    if d["saved"]:
        acts = f'<p class="draft__done">Saved. <a href="/recipes/{d["saved"]}/">Open the recipe</a></p>'
    elif d["base"] and (not base or base["archived"] or base["version"] != d["version"]):
        acts = '<p class="draft__done">The recipe has changed since this draft. Ask for it again to get a fresh one.</p>'
    elif d["base"]:
        acts = f'<form class="acts" method="post" action="/chef/{cid}/draft/{d["id"]}"><button class="btn btn--main" name="as" value="change">Update the recipe</button><button class="btn" name="as" value="new">Save as a new one</button></form>'
    else:
        acts = f'<form class="acts" method="post" action="/chef/{cid}/draft/{d["id"]}"><button class="btn btn--main" name="as" value="new">Save it to the book</button></form>'
    if d["base"] and base and not d["saved"] and base["version"] == d["version"]:
        show = lambda k, v: "\n".join(gear.get(x, x) for x in v) if k == "gear" else KINDS[v] if k == "kind" else str(v or "")
        body = "".join(f"<h4>{n}</h4>{_diff(show(k, base[k]), show(k, doc[k]))}" for k, n in NAMES.items() if doc.get(k) != base[k])
        if base["status"] != "untested" and (doc["ingredients"], doc["steps"]) != (base["ingredients"], base["steps"]):
            body += '<p class="by">Updating it sets the result back to “No verdict yet”, since nobody has made this version.</p>'
    else:
        facts = "".join(f"<div><dt>{n}</dt><dd>{e(plain(doc[k]))}</dd></div>" for k, n in (("serves", "Serves"), ("active_time", "Hands on"), ("total_time", "Start to finish")) if doc.get(k))
        body = f'<p>{inline(doc["description"])}</p>{f"<dl class=facts>{facts}</dl>" if facts else ""}<h4>Ingredients</h4>{_plain_ings(doc["ingredients"])}<h4>Method</h4>{steps(doc["steps"])}'
        body += "".join(f"<h4>{NAMES[k]}</h4>{bullets(doc[k])}" for k in ("next_time", "notes") if doc.get(k))
    return f'<article class="draft stock"><header><h3>{e(doc["title"])}</h3><p class="by">{e(d["why"])}</p></header>{warn}{body}{acts}</article>'


def _plain_ings(s):
    out, open_ = [], False
    for l in lines(s):
        if l[:2] in ("# ", "> "):
            out += (["</ul>"] if open_ else []) + [f"<h5>{e(plain(l[2:]))}</h5>" if l[0] == "#" else f'<p class="aside">{inline(l[2:])}</p>']; open_ = False
            continue
        out += ([] if open_ else ['<ul class="diff">']) + [f"<li>{inline(l.removeprefix('- '))}</li>"]; open_ = True
    return "".join(out + (["</ul>"] if open_ else []))


def thread(chef, st, pub, cid):
    out = []
    for r in chef.log(cid):
        if r["role"] == "draft":
            d = chef.draft(int(json.loads(r["content"])), cid)
            out.append(draft(st, pub, d, cid) if d else "")
        elif r["role"] == "notice":
            out.append(f'<p class="err">{e(r["shown"])}</p>')
        elif r["shown"] is not None:
            mine = r["role"] == "user"
            pics = "".join(f'<a href="/chef/{cid}/photo/{n}"><img src="/chef/{cid}/photo/{n}" alt="Photo you sent" loading="lazy"></a>' for n in chef.photos_in(json.loads(r["content"]))) if mine else ""
            txt = (f'<div class="pics">{pics}</div>' if pics else "") + ("".join(f"<p>{e(l)}</p>" for l in lines(r["shown"])) if mine else bullets(r["shown"].replace("\n#", "\n")))
            out.append(f'<div class="msg msg--{"me" if mine else "chef"}"><span class="visually-hidden">{"You" if mine else "Sous Chef"}: </span>{txt}</div>')
    return "".join(out)


def chat(chef, st, pub, c, me, err=""):
    busy = c["id"] in chef.turns and not chef.turns[c["id"]].done
    return page(f"{c['title']}, {NAME}", "Sous Chef", f"""<section class="container paper chef" data-chat="{c['id']}" data-busy="{int(busy)}">
<div class="chef__top"><a class="link" href="/chef">New conversation</a><form method="post" action="/chef/{c['id']}/remove"><button class="link link--btn" type="submit">Delete this one</button></form></div>
<h1 class="chef__title">{e(c['title'])}</h1>{f'<p class="err" role="alert">{e(err)}</p>' if err else ''}
<div class="thread" data-thread>{thread(chef, st, pub, c['id'])}</div>
<div class="msg msg--chef" data-live hidden></div><p class="by chef__doing" role="status" data-doing hidden></p>
{composer(f"/chef/{c['id']}/say", "Change something, or ask", chef.why_closed())}</section>""", me, "chef", scripts=("chef",))


def settings(chef):
    has = bool(chef.key())
    if config.CHEF_LIMIT:
        return f"""<h2 class="h-sub" id="souschef">Sous Chef</h2>
<p>{"It’s switched on." if has else "It’s not switched on yet."} Whoever runs this kitchen’s server looks after its key and its monthly limit. This month it has used ${chef.spent():.2f} of ${chef.limit():.2f}.</p>"""
    return f"""<h2 class="h-sub" id="souschef">Sous Chef</h2>
<p>{"It’s switched on." if has else "It needs an Anthropic API key to switch on. In the Anthropic Console, make a key just for this, scoped to one workspace, then paste it here. It’s kept on your own server."} This month it has used ${chef.spent():.2f} of ${chef.limit():.2f}.</p>
<form class="form form--row" method="post" action="/you/chefkey">{field('key', 'Replace the key' if has else 'Anthropic API key', kind='password', autocomplete='off', placeholder='sk-ant-…', maxlength=300, required=True)}<button class="btn" type="submit">{'Replace it' if has else 'Switch it on'}</button></form>
<form class="form form--row" method="post" action="/you/cheflimit">{field('limit', 'Most it can spend in a month, in dollars', f'{chef.limit():g}', inputmode='decimal', maxlength=6, required=True)}<button class="btn" type="submit">Set the limit</button></form>
{'<form class="form" method="post" action="/you/chefoff"><div><button class="link link--btn" type="submit">Switch it off and erase the key</button></div></form>' if has else ''}"""
