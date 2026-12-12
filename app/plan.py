"""The week's dinners: which dish on which night, one shopping list for all of them, and what can be done on a prep day.
Everything here reads recipes and returns plain data. Nothing here writes."""
import datetime as dt, re
from fractions import Fraction

from store import today
from text import lines, minutes, plain

DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
TAGS = {"": "A usual night", "quick": "Quick night", "late": "Late dinner", "leftovers": "Leftovers", "out": "Eating out"}
TAG_HELP = {"quick": "30 minutes or less", "late": "Something that waits or reheats", "leftovers": "Nothing to cook", "out": "Nothing to cook"}
QUICK = 30


# ---------- weeks ----------
def week_of(d):
    """Weeks start on Sunday, so the weekend's prep day comes first."""
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def parse_week(s):
    try:
        d = dt.date.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return d if d == week_of(d) and dt.date(2000, 1, 1) < d < dt.date(2100, 1, 1) else None


def this_week():
    return week_of(today())


def dates(week):
    return [week + dt.timedelta(days=i) for i in range(7)]


def week_name(week):
    end = week + dt.timedelta(days=6)
    return f"{week:%B} {week.day} to {'' if end.month == week.month else f'{end:%B} '}{end.day}"


def blank():
    return {"days": [{"tag": "", "meals": [], "note": ""} for _ in range(7)], "prep_day": 0, "extras": "", "note": ""}


# ---------- what a dish is like ----------
def mins(r):
    return minutes(r["total_time"] or r["active_time"])


def batch(r):
    """Makes enough for a second night: serves six or more, says so, or is a pot of something."""
    n = [int(x) for x in re.findall(r"\d+", r["serves"] or "")]
    return bool((n and max(n) >= 6) or re.search(r"leftover", f'{r["serves"]} {r["notes"]}', re.I)
                or re.search(r"\b(soup|chili|stew|casserole|lasagna|curry|pot roast|bake)\b", r["title"], re.I))


def waits(r):
    """Can be ready when you get in late: a slow cooker, a pot that holds, or something that reheats."""
    return bool(re.search(r"crock-?pot|slow[- ]cooker|instant pot|pressure cooker|\bsoup\b|\bchili\b|\bstew\b|reheat|keep warm|make[- ]ahead|meal[- ]prep",
                          f'{r["title"]} {r["steps"]} {r["notes"]} {" ".join(r["gear"])}', re.I))


def fits(r, tag):
    if tag == "quick":
        return (mins(r) or 999) <= QUICK
    if tag == "late":
        return waits(r) or (mins(r) or 999) <= QUICK
    return True


# ---------- reading ingredient lines ----------
FR = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}
NUM = r"\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?"
UNITS = {"cup": "cup", "cups": "cup", "c": "cup", "tbsp": "tbsp", "tbs": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp", "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp",
         "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb", "oz": "oz", "ounce": "oz", "ounces": "oz", "g": "g", "kg": "kg", "ml": "ml", "l": "l",
         "can": "can", "cans": "can", "clove": "clove", "cloves": "clove", "package": "package", "packages": "package", "pkg": "package", "packet": "packet", "packets": "packet",
         "bag": "bag", "bags": "bag", "stalk": "stalk", "stalks": "stalk", "bunch": "bunch", "bunches": "bunch", "jar": "jar", "jars": "jar", "box": "box", "boxes": "box",
         "slice": "slice", "slices": "slice", "stick": "stick", "sticks": "stick", "head": "head", "heads": "head", "pint": "pint", "pints": "pint", "quart": "quart", "quarts": "quart", "inch": "inch", "inches": "inch"}
SIZES = r"(?:large|medium|small|big|whole)"
QTY = re.compile(rf"^~?\s*(?:about\s+)?(?P<q>{NUM})(?:\s*(?:–|-|to)\s*(?P<q2>{NUM}))?\s*(?:\((?P<paren>[^)]*)\)\s*)?(?:(?P<u>[A-Za-z]+)\.?(?![\w-]))?", re.I)
LEAD = re.compile(r"^(?:optional:\s*|a\s+|an\s+|(?:splash|squeeze|pinch|zest|handful|dash|drizzle|sprinkle|juice)\s+of\s+)+", re.I)
DROP = re.compile(r"\b(?:to taste|to finish|for serving|for topping|for garnish|if you (?:want|like)|as needed|optional|divided|plus more|at the end|after|before|in (?:a |the )?(?:saucepan|pan|pot|bowl))\b.*$", re.I)
WORDS = re.compile(rf"^(?:{SIZES}|fresh|ripe|sliced|chopped|diced|minced|grated|cold|granulated|refrigerated|bulk|pre-cooked|precooked|unsalted|salted|boneless|skinless|extra[- ]virgin|jarred|dried|ground|fine|kosher)\s+", re.I)


def _num(s):
    s = s.strip()
    if " " in s:
        a, b = s.split(None, 1)
        return Fraction(a) + Fraction(b)
    return Fraction(s).limit_denominator(16) if "." in s else Fraction(s)


def _one(word):
    w = word.lower()
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith("oes") and len(w) > 4:
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3:
        return w[:-1]
    return w


def _clean(name):
    n = re.sub(r"\([^)]*\)?", "", name)
    n = DROP.sub("", re.split(r",| — | - |;", n)[0])
    a, *b = re.split(r"\s+or\s+", n)
    # "flour or corn tortillas" is tortillas; "honey or brown sugar" is honey.
    n = f"{a} {b[0].split()[-1]}" if b and len(a.split()) == 1 and len(b[0].split()) > 1 and b[0].split()[-1].endswith("s") else a
    n = LEAD.sub("", n.strip())
    for _ in range(3):
        n = WORDS.sub("", n.strip())
    n = re.sub(r"^of\s+", "", n.strip(), flags=re.I)
    return " ".join(n.split()).strip(" .:*")


def key(name):
    ws = name.lower().split()
    return " ".join(ws[:-1] + [_one(ws[-1])]) if ws else ""


def read_line(raw):
    """One ingredient line to pieces: [(name, amount, unit, text, raw)]. amount is a Fraction, or None when there isn't a plain one."""
    s = plain(raw.removeprefix("- ")).strip()
    for a, b in FR.items():
        s = re.sub(rf"(\d){a}", rf"\1 {b}", s).replace(a, b)
    out = []
    s = re.sub(r"\([^)]*\)?", "", s)
    for part in re.split(r"\s+\+\s+|\s+&\s+(?=\d)", s):
        part = LEAD.sub("", part.strip()).strip()
        if not part:
            continue
        m = QTY.match(part)
        amount = unit = None
        text = ""
        if m and m.end() > 0:
            rest = part[m.end():].strip()
            u = (m["u"] or "").lower()
            if u in UNITS:
                unit = UNITS[u]
            elif u and re.fullmatch(SIZES, u, re.I):
                pass
            elif u:
                rest = f"{m['u']} {rest}".strip()
            if m["q2"]:
                text = f"{amount_text(_num(m['q']), None)}–{amount_text(_num(m['q2']), unit)}"
            else:
                amount = _num(m["q"])
            name = rest
        else:
            bits = [b.strip() for b in part.split(",")]
            name, amount, unit = bits[0], None, None
            for b in bits[1:2]:
                m2 = QTY.match(b)
                if m2 and m2.end() > 0:
                    u = (m2["u"] or "").lower()
                    if m2["q2"]:
                        text = f"{amount_text(_num(m2['q']), None)}–{amount_text(_num(m2['q2']), UNITS.get(u))}"
                    else:
                        amount, unit = _num(m2["q"]), UNITS.get(u)
                        if u and u not in UNITS and not re.fullmatch(SIZES, u, re.I):
                            text, amount = b, None
        name = _clean(name)
        both = re.split(r"\s+and\s+", name)
        if len(both) == 2 and all(CUPBOARD.match(x) for x in both):  # "Italian seasoning and garlic salt"
            out += [(x, None, None, "", part) for x in both]
        elif len(name) >= 2 and unit != "inch":
            out.append((name, amount, unit, text, part))
    return out


def amount_text(q, unit):
    whole, frac = divmod(q, 1)
    glyph = {Fraction(1, 2): "½", Fraction(1, 4): "¼", Fraction(3, 4): "¾", Fraction(1, 3): "⅓", Fraction(2, 3): "⅔", Fraction(1, 8): "⅛"}
    if frac == 0:
        n = str(whole)
    elif frac in glyph:
        n = (str(whole) if whole else "") + glyph[frac]
    else:
        n = f"{float(q):.2f}".rstrip("0").rstrip(".")
    if not unit:
        return n
    plural = unit if q <= 1 or unit in ("tbsp", "tsp", "oz", "g", "kg", "ml", "l", "lb") else {"box": "boxes", "bunch": "bunches"}.get(unit, unit + "s")
    return f"{n} {plural}"


# ---------- aisles ----------
CUPBOARD = re.compile(r"^(?:(?:sea |table |garlic )?salt|(?:black |white )?pepper|salt and pepper|(?:olive|vegetable|canola|neutral|sesame|avocado) oil|oil|cooking spray|(?:cold |warm |hot )?water|ice|"
                      r"(?:brown |powdered |white )?sugar|(?:all-purpose |bread |self-rising )?flour|baking (?:soda|powder)|vanilla(?: extract)?|cornstarch|"
                      r"(?:smoked )?paprika|cumin|chili powder|chilli powder|garlic powder|onion powder|oregano|basil|thyme|cinnamon|nutmeg|italian seasoning|cayenne|red pepper flakes|bay lea(?:f|ves)|"
                      r"(?:white |rice |apple cider |balsamic )?vinegar|soy sauce|worcestershire sauce|honey|maple syrup|ketchup|mustard|mayonnaise|hot sauce|sriracha)$", re.I)
AISLES = (
    ("Frozen", re.compile(r"\bfrozen\b", re.I)),
    ("Pantry and cans", re.compile(r"\b(soup|broth|stock|canned|beans|fried onions|salsa|pasta|noodles|rice|bouillon)\b", re.I)),
    ("Fruit and vegetables", re.compile(r"\b(onions?|garlic|limes?|lemons?|carrots?|celery|lettuce|cilantro|parsley|basil leaves|avocados?|bananas?|strawberr\w*|blueberr\w*|raspberr\w*|berries|oranges?|ginger|"
                                        r"bell peppers?|mini peppers?|peppers|jalape\w*|potato\w*|tomato\w*|spinach|broccoli|zucchini|mushrooms?|scallions?|green onions?|apples?|cucumbers?|cabbage|kale|herbs?|corn on)\b", re.I)),
    ("Meat and fish", re.compile(r"\b(chicken|beef|pork|sausage|bacon|turkey|meatballs?|ham|steak|mince|salmon|shrimp|fish|tuna|chorizo|pepperoni)\b", re.I)),
    ("Dairy and eggs", re.compile(r"\b(eggs?|milk|cream|cheese|cheddar|mozzarella|parmesan|butter|yogh?urt|buttermilk|half-and-half|crescent|ricotta|feta)\b", re.I)),
    ("Bread and tortillas", re.compile(r"\b(tortillas?|bread|buns?|rolls?|pitas?|naan|bagels?|english muffins?)\b", re.I)),
)
ORDER = ["Fruit and vegetables", "Meat and fish", "Dairy and eggs", "Bread and tortillas", "Frozen", "Pantry and cans", "Check the cupboard first"]


def aisle(name, raw):
    if CUPBOARD.match(name):
        return "Check the cupboard first"
    for a, rx in AISLES:
        if rx.search(name if a != "Frozen" else raw):
            return a
    return "Pantry and cans"


# ---------- the plan, read ----------
def meals(plan, recipes):
    """[(day index, date, recipe)] in order, for the dishes that still exist."""
    out = []
    for i, d in enumerate(plan["days"]):
        for s in d["meals"]:
            if s in recipes:
                out.append((i, None, recipes[s]))
    return out


def groceries(plan, recipes, week):
    """One list for the week. Same item, same unit: added up. Otherwise the amounts are listed side by side."""
    items = {}
    for i, _, r in meals(plan, recipes):
        when = DAYS[i][:3]
        for l in lines(r["ingredients"]):
            if l.startswith(("# ", "> ")):
                continue
            for name, q, unit, text, raw in read_line(l):
                k = key(name)
                it = items.setdefault(k, {"name": name[:1].upper() + name[1:], "aisle": aisle(name, raw), "sums": {}, "other": [], "for": [], "optional": False})
                if q is not None:
                    it["sums"][unit] = it["sums"].get(unit, 0) + q
                elif text:
                    it["other"].append(text)
                tag = f'{r["title"]} ({when})'
                if tag not in it["for"]:
                    it["for"].append(tag)
                it["optional"] = it["optional"] or bool(re.search(r"\boptional\b", l, re.I))
    out = {a: [] for a in ORDER}
    for k, it in sorted(items.items()):
        parts = [amount_text(q, u) for u, q in it["sums"].items()] + it["other"]
        out[it["aisle"]].append({"key": k, "name": it["name"], "amount": " + ".join(parts), "for": it["for"], "optional": it["optional"] and len(it["for"]) == 1})
    extras = [x.strip().removeprefix("- ") for x in plan["extras"].split("\n") if x.strip()]
    res = [{"aisle": a, "items": v} for a, v in out.items() if v]
    if extras:
        res.insert(0, {"aisle": "Also on the list", "items": [{"key": "x-" + key(x), "name": x, "amount": "", "for": [], "optional": False} for x in extras]})
    return res


CHOP = re.compile(r"\b(diced|chopped|minced|sliced|grated|cubed|julienned|zested|crushed|shredded)\b", re.I)
GROUP = re.compile(r"^#\s+(.*\b(?:sauce|slurry|dressing|marinade|glaze|rub|filling|topping|soak|spice mix)\b.*)$", re.I)
AHEAD = re.compile(r"[^.\n]*\b(?:make[- ]ahead|ahead of time|day ahead|night before|overnight|up to \d+ days?|keeps? (?:for )?(?:up to )?\d+|freezes? well|meal[- ]prep|reheats? well)\b[^.\n]*\.?", re.I)
RICE = re.compile(r"\b(?:white |brown |jasmine |basmati )?rice\b(?!\s*vinegar)", re.I)


def prep(plan, recipes, week):
    """What can be done on the prep day for the dinners after it, and what needs moving to the fridge the night before."""
    p, jobs, thaw = plan["prep_day"], {}, []

    def add(kind, text, r, i):
        j = jobs.setdefault((kind, text), {"kind": kind, "text": text, "for": []})
        t = f'{r["title"]} ({DAYS[i][:3]})'
        if t not in j["for"]:
            j["for"].append(t)

    for i, _, r in meals(plan, recipes):
        group = ""
        for l in lines(r["ingredients"]):
            if l.startswith("# "):
                group = l[2:].strip()
                if i >= p and (m := GROUP.match(l)):
                    add("mix", f"Mix the {plain(m[1]).split('(')[0].strip().lower()} and keep it in a jar in the fridge", r, i)
                continue
            if l.startswith("> "):
                continue
            for name, _, _, _, raw in read_line(l):
                a = aisle(name, raw)
                if re.search(r"\bthaw(?:ed)?\b", raw, re.I) and i > 0:
                    thaw.append({"day": i - 1, "text": f"Move the {name.lower()} to the fridge to thaw for {r['title']} tomorrow"})
                if i < p:
                    continue
                if CHOP.search(raw) and a in ("Fruit and vegetables", "Meat and fish") and not re.search(r"\b(rotisserie|pre-?cooked|frozen)\b", raw, re.I):
                    add("chop", "Chop and bag: " + name.lower(), r, i)
                if RICE.search(name) and a == "Pantry and cans" and re.search(r"for serving|cooked", raw, re.I):
                    add("cook", "Cook a pot of rice. It keeps four days in the fridge", r, i)
        if i >= p:
            if r["kind"] == "breakfast" and batch(r):
                add("cook", f"Make {r['title']} for the week's breakfasts", r, i)
            for m in AHEAD.finditer(f'{r["notes"]}\n{r["next_time"]}\n{r["steps"]}'):
                s = plain(m[0].strip(" -*#")).strip()
                if 12 < len(s) < 240:
                    add("tip", s, r, i)
    # One line per job kind where it reads better: chop everything in one go.
    chop = [j for j in jobs.values() if j["kind"] == "chop"]
    rest = [j for j in jobs.values() if j["kind"] != "chop"]
    if chop:
        by_dish = {}
        for j in chop:
            for f in j["for"]:
                by_dish.setdefault(f, []).append(j["text"].removeprefix("Chop and bag: "))
        rest.insert(0, {"kind": "chop", "text": "Chop and bag the vegetables and meat", "for": [], "list": [f"{', '.join(v)} for {k}" for k, v in by_dish.items()]})
    order = {"chop": 0, "mix": 1, "cook": 2, "tip": 3}
    rest.sort(key=lambda j: order[j["kind"]])
    return {"day": p, "jobs": rest, "thaw": thaw}


def warnings(plan, recipes):
    """Per day: where the dish doesn't suit the night."""
    out = {}
    for i, d in enumerate(plan["days"]):
        for s in d["meals"]:
            r = recipes.get(s)
            if not r:
                continue
            t = mins(r)
            if d["tag"] == "quick" and (t or 999) > QUICK:
                out.setdefault(i, []).append(f'{r["title"]} takes {"longer than we know" if not t else f"{t} min"}. Swap it, or do part of it on the prep day.')
            if d["tag"] == "late" and not fits(r, "late"):
                out.setdefault(i, []).append(f'{r["title"]} needs cooking right before you eat. Something that waits would suit a late night better.')
            if d["tag"] in ("leftovers", "out"):
                out.setdefault(i, []).append(f'This night is marked {TAGS[d["tag"]].lower()}, but {r["title"]} is on it too.')
    return out


def leftovers_from(plan, recipes, i):
    """For a leftovers night, the batch dish it is most likely eating."""
    for j in range(i - 1, max(-1, i - 4), -1):
        for s in plan["days"][j]["meals"]:
            if s in recipes and batch(recipes[s]):
                return recipes[s], j
    return None


def suggest(recipes, tag, used=(), n=4):
    """Dinners that suit a night, the ones not made for a while first."""
    pool = [r for r in recipes.values() if r["kind"] == "dinner" and not r["archived"] and r["slug"] not in used and fits(r, tag)]
    rank = {"tested": 0, "tweaks": 1, "open": 1, "untested": 2}
    pool.sort(key=lambda r: (rank[r["status"]], r["last_made"] or "", r["title"].lower()))
    return pool[:n]


def fill(plan, recipes):
    """Fill the empty nights. Never changes a night that has a dish, and only marks a leftovers night when there is a batch dish before it.
    Returns the new plan and what it did, in words."""
    days = [dict(d, meals=list(d["meals"])) for d in plan["days"]]
    used = {s for d in days for s in d["meals"]}
    said = []
    free = lambda i: 0 <= i < 7 and not days[i]["meals"] and days[i]["tag"] in ("", "quick", "late")
    if not any(d["tag"] == "leftovers" for d in days):
        planned = next(((i, recipes[s]) for i, d in enumerate(days) for s in d["meals"] if s in recipes and batch(recipes[s]) and free(i + 1) and days[i + 1]["tag"] == ""), None)
        if not planned:
            for r in suggest(recipes, "", used, 20):
                if batch(r):
                    i = next((i for i in range(0, 5) if free(i) and days[i]["tag"] == "" and free(i + 1) and days[i + 1]["tag"] == ""), None)
                    if i is not None:
                        days[i]["meals"].append(r["slug"]); used.add(r["slug"])
                        said.append(f"{DAYS[i]}: {r['title']}, a big batch")
                        planned = (i, r)
                    break
        if planned:
            i, r = planned
            days[i + 1].update(tag="leftovers", note=days[i + 1]["note"] or f"Leftover {r['title']}")
            said.append(f"{DAYS[i + 1]}: leftovers")
    for i in sorted(range(7), key=lambda i: ["quick", "late", ""].index(days[i]["tag"]) if days[i]["tag"] in ("quick", "late", "") else 3):  # the nights with the fewest dishes that suit them first
        d = days[i]
        if free(i):
            got = suggest(recipes, d["tag"], used, 1)
            if got:
                d["meals"].append(got[0]["slug"]); used.add(got[0]["slug"])
                said.append(f"{DAYS[i]}: {got[0]['title']}")
    said.sort(key=lambda x: DAYS.index(x.split(":")[0]))
    left = [DAYS[i] for i in range(7) if free(i)]
    return {**plan, "days": days}, said, left


# ---------- reading and describing a saved week ----------
FIELDS = ("days", "prep_day", "extras", "note")


def load(st, week):
    """The week's plan, its version (0 when nobody has planned it), and every recipe by slug, archived ones too."""
    cur = st.get("plan", week.isoformat())
    d = blank() if not cur or cur["archived"] else {k: cur[k] for k in FIELDS}
    recipes = {r["slug"]: r for a in (False, True) for r in st.all("recipe", a)}
    return d, (cur["version"] if cur else 0), recipes


CUPBOARD_AISLE = "Check the cupboard first"


def to_send(groups, have=(), cupboard=False):
    """[(name, note)] for an outside shopping list: what isn't ticked, the cupboard only if asked."""
    return [(it["name"], it["amount"]) for g in groups if cupboard or g["aisle"] != CUPBOARD_AISLE for it in g["items"] if it["key"] not in have]


def describe(old, new):
    if all(not d["meals"] and not d["tag"] and not d["note"] for d in old["days"]) and any(d["meals"] or d["tag"] or d["note"] for d in new["days"]):
        bits = ["Planned the week"]
    else:
        ch = [DAYS[i] for i in range(7) if old["days"][i] != new["days"][i]]
        bits = [f"Changed {', '.join(ch)}"] if ch else []
    bits += [w for k, w in (("prep_day", "the prep day"), ("extras", "the extra shopping"), ("note", "the note")) if old[k] != new[k]]
    return "; ".join(bits) or "No change"
