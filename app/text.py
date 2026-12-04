"""Turning plain recipe lines into HTML, and reading times and dislikes out of them."""
import html, re

e = html.escape
LINK = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^\s()<>\"']{1,500})\)")


def inline(s):
    out, last = [], 0
    for m in LINK.finditer(s):
        out += [_fmt(s[last:m.start()]), f'<a href="{e(m[2])}" rel="noopener noreferrer nofollow">{_fmt(m[1])}</a>']
        last = m.end()
    return "".join(out) + _fmt(s[last:])


def _fmt(s):
    s = e(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return s.replace("'", "’")


def plain(s):
    return re.sub(r"\*\*|(?<!\w)\*|\*(?!\w)", "", LINK.sub(r"\1", s)).strip()


def lines(s):
    return [l.strip() for l in s.split("\n") if l.strip()]


def minutes(s):
    s = re.split(r"\(|incl|plus", s or "")[0]
    hr, m = re.search(r"(\d+)\s*(?:hr|hour)", s), re.search(r"(\d+)\s*min", s)
    return (int(hr[1]) * 60 if hr else 0) + (int(m[1]) if m else 0) or None


def short_time(r):
    s = r["total_time"] or r["active_time"]
    m = minutes(s)
    if not m:
        return plain(s)
    hr, x = divmod(m, 60)
    return " ".join(p for p in (f"{hr} hr" if hr else "", f"{x} min" if x else "") if p) + ("" if r["total_time"] else " hands on")


def bullets(s):
    out, open_ = [], False
    for l in lines(s):
        if l.startswith("- "):
            if not open_:
                out.append('<ul class="notes">'); open_ = True
            out.append(f"<li>{inline(l[2:])}</li>")
        else:
            if open_:
                out.append("</ul>"); open_ = False
            out.append(f"<p>{inline(l.removeprefix('> '))}</p>")
    return "\n".join(out + (["</ul>"] if open_ else []))


def ingredients(s):
    out, open_, n = [], False, 0
    for l in lines(s):
        if l.startswith(("# ", "> ")):
            if open_:
                out.append("</ul>"); open_ = False
            out.append(f"<h3>{e(plain(l[2:]))}</h3>" if l[0] == "#" else f'<p class="aside">{inline(l[2:])}</p>')
            continue
        if not open_:
            out.append('<ul class="ings">'); open_ = True
        n += 1
        out.append(f'<li><label class="ing"><input type="checkbox" name="i{n}"><span>{inline(l.removeprefix("- "))}</span></label></li>')
    return "\n".join(out + (["</ul>"] if open_ else []))


TIME = re.compile(r"(\d+)(?:\s*(?:–|-|to)\s*(\d+))?\s*(min|minutes|hr|hours?)\b")


def timers(t):
    """The low end of each range: you can add a minute, you cannot take one back."""
    seen = []
    for m in TIME.finditer(t):
        sec = int(m[1]) * (3600 if m[3].startswith("h") else 60)
        if 0 < sec <= 86400 and sec not in seen:
            seen.append(sec)
    seen = seen[:2] + [int(m[1]) * 60 + int(m[2]) for m in re.finditer(r"\b(\d{1,2}):([0-5]\d)\b(?!\s*[ap]\.?m)", t, re.I)]
    return [x for x in seen if x][:2]


def steps(s):
    items, after = [], []
    for l in lines(s):
        if l.startswith("> "):
            after.append(l[2:])
        elif l.startswith("- ") and items:
            items[-1][1].append(l[2:])
        else:
            items.append([re.sub(r"^\d+[.)] ", "", l.removeprefix("- ")), []])
    out = ['<ol class="steps">']
    for t, sub in items:
        tm = timers(plain(" ".join([t, *sub])))
        subs = '<ul class="notes">' + "".join(f"<li>{inline(x)}</li>" for x in sub) + "</ul>" if sub else ""
        out.append(f'<li data-timers="{",".join(map(str, tm))}"><div class="step"><p>{inline(t)}</p>{subs}</div></li>')
    return "\n".join(out + ["</ol>"] + [f'<p class="aside">{inline(a)}</p>' for a in after])


def note_sections(s):
    out = []
    for l in s.split("\n"):
        if l.startswith("## "):
            out.append([l[3:].strip(), []])
        elif l.strip():
            if not out:
                out.append(["Notes", []])
            out[-1][1].append(l)
    return [(t, "\n".join(b)) for t, b in out if b]


def conflicts(r, household):
    txt = f'{r["title"]} {r["ingredients"]} {r["steps"]}'.lower()
    out = []
    for p in household:
        for a in p["avoids"]:
            if a == "black pepper":
                hit = re.search(r"black pepper|salt (?:and|&|\+) pepper|salt, pepper", txt)
            else:
                hit = re.search(rf"\b{re.escape(re.sub(r' sauce$', '', a.lower()))}", txt)
            if hit:
                out.append((p["name"], a))
    return out
