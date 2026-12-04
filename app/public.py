"""What someone who is not signed in may see of a recipe. Cuts household details from prose; if one sits in the title, ingredients or
method, where a cut could spoil the dish, the whole recipe stays private until somebody rewords it."""
import re

from store import slugify


class Public:
    def __init__(self, st):
        self.st, self._for, self._rx = st, None, None

    def words(self):
        return [w for w in self.st.setting("private_words").split("\n") if w]

    def set_words(self, text):
        ws = list(dict.fromkeys(" ".join(l.split()) for l in text.splitlines() if l.strip()))
        if len(ws) > 200 or any(not 2 <= len(w) <= 60 for w in ws):
            raise ValueError("Keep it to 200 words or names, each 2 to 60 characters.")
        self.st.set_setting("private_words", "\n".join(ws))

    @property
    def rx(self):
        raw = self.st.setting("private_words")
        if raw != self._for or self._rx is None:
            self._rx = re.compile(r"(?<!\w)(?:" + "|".join(re.sub(r"(?:\\ )+", r"\\s+", re.sub("['’]", "['’]", re.escape(w))) for w in self.words()) + r")(?!\w)" if raw else r"(?!)", re.I); self._for = raw
        return self._rx

    def _brackets(self, s):
        return re.sub(r"\s*\(([^()]*)\)", lambda m: "" if self.rx.search(m[1]) else m[0], s)

    def prose(self, s):
        out = []
        for l in s.split("\n"):
            if self.rx.search(l):
                l = self._brackets(l)
                mark = re.match(r"^(?:- |> |## )?", l)[0]
                keep = [p for p in re.split(r"(?<=[.!?])\s+(?=[A-Z*\"“])", l[len(mark):]) if not self.rx.search(p)]
                body = " ".join(keep).strip()
                if not body or body.count("**") % 2:
                    continue
                l = mark + body
            out.append(l)
        return "\n".join(out).strip()

    def source(self, s):
        return re.split(r"\s+[—–-]\s+", s)[0] if self.rx.search(s) and not self.rx.search(re.split(r"\s+[—–-]\s+", s)[0]) else "" if self.rx.search(s) else s

    def why_not(self, d):
        """None if the public may see it, else the reason, for the household."""
        if d["archived"]:
            return "It is in the archive."
        if not d["shared"]:
            return "It is set to private."
        for k, n in (("title", "name"), ("ingredients", "ingredients"), ("steps", "method")):
            if m := self.rx.search(d[k] if k == "title" else self._brackets(d[k])):
                return f"The {n} mentions {m[0]}. Take that out and it will show."
        for w in self.words():
            if (s := slugify(w)) and f"-{s}-" in f"-{d['slug']}-":
                return f"Its web address still says {w}. Add it again under the new name, then archive this one."
        return None

    def view(self, d):
        if self.why_not(d):
            return None
        o = dict(d)
        for k in ("description", "next_time", "notes"):
            o[k] = self.prose(d[k])
        for k in ("ingredients", "steps", "serves", "active_time", "total_time"):
            o[k] = self._brackets(d[k])
        for k in ("serves", "active_time", "total_time"):
            o[k] = "" if self.rx.search(o[k]) else o[k]
        o.update(source=self.source(d["source"]), last_made=None, equipment="", gear=[], who="", via="")
        return o
