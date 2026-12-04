"""Command line help. python app/manage.py link <person> | people | add <name> [--owner] | reset-pin <person> | samples | kitchen-photo <file> | chef-key (asks for the key, or reads it from standard input; empty erases it)"""
import asyncio, getpass, sys
from pathlib import Path

import config, photos, samples
from auth import People
from signin import SignIn
from store import Problem, Store


def main(a):
    st = Store(config.DATA / "kitchen.db"); people = People(st); SignIn(st, people)
    match a:
        case ["link", who]:
            print(f"{config.URL}/join/{people.make_link(who)}")
        case ["people"]:
            for p in st.q("SELECT id, name, owner, pin IS NOT NULL AS pin FROM people ORDER BY rowid"):
                print(p["id"], p["name"], "owner" if p["owner"] else "", "" if p["pin"] else "(no PIN yet)", sep="\t")
        case ["add", name, *rest] if set(rest) <= {"--owner"}:
            pid = people.add(name, owner=bool(rest)); print(f"{config.URL}/join/{people.make_link(pid)}")
        case ["reset-pin", who]:
            if not people.person(who):
                raise Problem(f"No person called {who}.")
            with st.tx() as db:
                db.execute("UPDATE people SET pin=NULL, fails=0, locked_until=0 WHERE id=?", (who,)); db.execute("UPDATE devices SET unlocked=0 WHERE person=?", (who,)); db.execute("DELETE FROM links WHERE person=?", (who,)); db.execute("DELETE FROM passkeys WHERE person=?", (who,))  # or an older link could claim the new PIN
            print(f"{config.URL}/join/{people.make_link(who)}  (opening this asks for a new PIN; their passkeys are gone and can be added again)")
        case ["samples"]:
            print(samples.load(st, config.DATA))
        case ["kitchen-photo", f]:
            photos.store(Path(f), "kitchen", config.DATA, name="kitchen"); print("Done. Restart the app to see it.")
        case ["chef-key"]:
            from chef import Chef
            c = Chef(st, config.DATA); asyncio.run(c.set_key(getpass.getpass("Anthropic API key (nothing shows as you paste): ") if sys.stdin.isatty() else sys.stdin.read()))
            print(f"The Sous Chef is on, up to ${c.limit():g} a month." if c.key() else "The key is erased. The Sous Chef is off.")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Problem as ex:
        sys.exit(str(ex))
