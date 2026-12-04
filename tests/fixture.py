"""An invented household for the tests: Sam (owner), Robin, two children, sixteen dishes. python tests/fixture.py <data dir>"""
import os, subprocess, sys
from pathlib import Path

D = Path(sys.argv[1]); D.mkdir(parents=True, exist_ok=True); os.environ["KITCHEN_DATA"] = str(D)
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "app"))
import photos
from auth import People
from store import Store

st = Store(D / "kitchen.db"); pe = People(st)
pe.add("Sam", owner=True); pe.add("Robin")
with st.tx() as db:
    db.execute("UPDATE people SET avoids=? WHERE id='robin'", ('["black pepper", "teriyaki sauce"]',))
st.set_setting("private_words", "Pip\nJuno\nRobin\nInitech")
who = ("import", "the tests")
for i, (n, s, t) in enumerate((("Cooktop", "5 elements", "Runs a bit hot"), ("Oven", "4.4 cu ft", ""), ("Microwave", "1000W", ""), ("Crock-Pot", "5 qt", ""), ("KitchenAid mixer", "4.5 qt", ""))):
    st.create("equipment", {"name": n, "size": s, "note": t, "position": i}, *who)
st.create("note", {"type": "quirk", "title": "No open flame", "body": "Electric range.", "position": 0}, *who)
st.create("note", {"type": "shelf", "title": "Small appliances", "body": "- **Mixer** 4.5 qt", "position": 0}, *who)


def plate(slug, hue):
    f = D / "x.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={hue}:s=1254x1254", "-frames:v", "1", str(f)], check=True)
    p = photos.store(f, slug, D); f.unlink(); return p


def dish(title, kind, status, ing, steps, photo=None, made=None, **k):
    slug = title.lower().replace(" ", "-")
    st.create("recipe", {"title": title, "kind": kind, "status": status, "ingredients": ing, "steps": steps, "last_made": made, "photo": plate(slug, photo) if photo else "", **k}, *who)


dish("Italian Meatball Soup", "dinner", "tested", "Olive oil, 2 tbsp\nCarrots, 2 medium\nBroth, 8 cups\nFrozen meatballs, 1 lb\nTubetti, 1 cup dry\nFrozen spinach, 1 cup\nSalt and pepper, to taste", "Soften the carrots, 6 min.\nSimmer everything 10 to 15 min.", "olive", "2026-01-21", description="A quick soup.", serves="4", total_time="25 min", gear=["cooktop"])
dish("Perfect Poached Egg", "breakfast", "open", "1 egg\nVinegar", "Simmer the water.\nSlide the egg in.", "gold", "2026-01-18", total_time="8 min", notes="## Notes\n- Timing: 3:00 = runny | 3:30 = slightly jammy (Robin’s preference) | 4:00 = mostly set", gear=["cooktop"])
dish("Crockpot Lasagna Soup", "dinner", "tested", "1 frozen lasagna\n7 cups broth", "Cook on high for 3 hours.", "brown", total_time="3 hr", source="[Example Cooks](https://cooks.example.com/) — shared by Robin", notes="## Notes\n- **Field-tested 2026-01-24 (Initech cook-off, well received).** Use six cups.", gear=["crock-pot"])
dish("Asian-Glazed Chicken", "dinner", "tested", "Chicken thighs\nSoy sauce", "Glaze it, 4 min.", "orange", active_time="15 min", notes="## Notes\n- Finish with sriracha for heat. Keep mild for Pip & Juno.")
dish("Microwave Popcorn", "sides", "tested", "1/4 cup kernels\n1 tsp butter\nSalt", "Add the kernels.\nMicrowave on high for 2:10.\nTip into a bowl.", "ivory", total_time="3 min", gear=["microwave"])
dish("Mini Banana Strawberry Bread", "baking", "untested", "2 bananas\n1 cup flour\n2 eggs", "Bake 35 min.", "pink", total_time="1 hr", gear=["oven"])
dish("Strawberry Poke Cake", "baking", "untested", "# Cake\nFlour\n# Topping\nStrawberries", "Bake 30 to 35 min.\nChill 2 hr.", "red", total_time="3 hr")
dish("Skillet Frittata", "breakfast", "tested", "12 eggs\n1 lb spinach", "Bake 15 min.", "green", total_time="40 min")
for t, k, s in (("Baked Donuts", "baking", "untested"), ("Breakfast Pizza", "breakfast", "tested"), ("Soft-Boiled Eggs", "breakfast", "tweaks"), ("Green Bean Casserole", "sides", "open"), ("Cream Cheese Pinwheels", "sides", "tweaks"), ("Potato Rounds", "sides", "tested"), ("Black Beans", "sides", "tested"), ("Fajita Peppers", "sides", "tweaks")):
    dish(t, k, s, "One thing\nAnother thing", "Cook 10 min.", total_time="30 min")
