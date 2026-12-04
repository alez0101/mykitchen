"""A few sample recipes and tools, so a new kitchen is not empty."""
import json

import config, photos


def load(st, data):
    d = json.loads((config.ROOT / "samples/samples.json").read_text()); n = 0
    with st.tx():
        for kind in ("equipment", "note", "recipe"):
            for i, x in enumerate(d[kind]):
                x = dict(x); slug = x.pop("slug")
                if st.get(kind, slug):
                    continue
                if kind != "recipe":
                    x["position"] = i
                elif (p := config.ROOT / f"samples/plates/{slug}.jpg").exists():
                    x["photo"] = photos.store(p, slug, data)
                st.create(kind, x, "MyKitchen", "the samples", slug=slug); n += 1
    return f"Added {n} samples."
