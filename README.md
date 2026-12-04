# MyKitchen

A recipe book for one household. You write down what you cook and how it turned out, share the recipes with anyone, and keep the rest to yourselves. An optional AI helper, the Sous Chef, drafts new recipes and adjusts old ones. You decide what gets saved.

![The home page: "What are we making tonight?" beside a recipe card](docs/home.png)

## What it does

- **Recipes** with a result: tested, needs tweaks, untested. Search by dish or ingredient, filter by time.
- **Cooking mode**: one big step at a time, timers taken from the text, ingredients to tick off.
- **Equipment and quirks**, so a recipe can be matched to the kitchen you have.
- **Sharing**: recipes are open to anyone with the link, with previews and standard recipe data that other recipe apps can import. Equipment, preferences, history and editing are not. Any recipe can be set to "Just us".
- **History**: every change shows who made it and can be undone. Nothing is deleted, only archived.
- **Sous Chef** (optional, signed-in only): ask for a dish, rework a recipe, or send a photo of ingredients or a recipe card. It uses [Claude](https://platform.claude.com) with your own API key and a monthly spending limit.
- **MCP connector**: your own AI assistants can read and edit the book, each with its own key you can revoke.

| A recipe | Cooking mode |
| --- | --- |
| ![A recipe page](docs/recipe.png) | ![One step in large type](docs/cooking.png) |

## Try it

You need Docker.

```bash
git clone https://github.com/alez0101/mykitchen && cd mykitchen
docker compose up -d
docker compose logs mykitchen   # prints a one-time setup link
```

Open the setup link, choose a PIN, and you are in. The sample recipes are made up and have not been kitchen-tested.

Without Docker: Python 3.12 or newer and `ffmpeg`, then `pip install -r requirements.txt && python app/server.py`.

## Put it on the internet

Sign-in needs **https**, so put MyKitchen behind something that provides it, such as Caddy, nginx, a Cloudflare Tunnel or Tailscale Serve, and pass the original `Host` header through. Then set the address in a `.env` file next to `compose.yml`:

```bash
KITCHEN_URL=https://kitchen.example.com
KITCHEN_NAME=The Example Kitchen
KITCHEN_TIMEZONE=America/New_York
KITCHEN_HOUSEHOLD=Two adults and a toddler. We like quick dinners.
```

`KITCHEN_HOUSEHOLD` is told to the Sous Chef and shown to nobody. Run `docker compose up -d` again after a change.

The same settings can live in `config.toml` in the data folder (`name`, `url`, `timezone`, `household`, `footer`, `port`, `host`, `home_port`, `home_host`, and a `[redirects]` table of old recipe slugs). Environment variables win.

`home_port` opens a second, **read-only door with no sign-in** that shows everything, equipment included. It is off by default. Only use it on a network you trust.

## People and sign-in

There are no passwords. Each phone or computer is added once with a one-time link, and changing anything asks for that person's six-digit PIN. Five wrong PINs lock it for 15 minutes. The owner adds and removes people on their own page (tap your name).

Also there: **words that stay private**. Text that mentions one of them is left out of what visitors see, and a recipe that has one in its title, ingredients or method stays private until you reword it. Children's names are a good start. It matches words, not meaning, so still read a recipe before you share it widely.

```bash
docker compose exec mykitchen python app/manage.py link sam        # a new device link
docker compose exec mykitchen python app/manage.py reset-pin sam   # forgotten PIN
```

## The Sous Chef

Make an API key in the [Anthropic Console](https://platform.claude.com), scoped to one workspace, and paste it on the owner's page. You pay Anthropic for what it uses. The limit starts at $10 a month and is counted by the app from what each call reports, so set a limit in the Console too if it matters.

It can search recipes, read one, and propose a draft. It has no way to save. What you type, the recipes it reads, your equipment, what people avoid and any photos you send go to Anthropic.

## Connecting an assistant

The MCP address is `https://your.address/mcp`.

- **Claude apps**: add a custom connector with that address, in a browser that is already signed in to your kitchen.
- **Anything else**: tap your name, "Make a key", and send it as `Authorization: Bearer <key>`.

Assistants can add, edit, archive and undo. They cannot delete.

## Looking after it

Everything is in the data folder: `kitchen.db`, `photos/`, and, if you use the Sous Chef, `anthropic_key` and `chef_photos/`. `./backup.sh <data folder> <backup folder>` makes a safe copy while it runs. To restore, stop the app, remove `kitchen.db-wal` and `kitchen.db-shm`, unpack the copy over the data folder, and start it.

For your own look, put a `custom.css` in `custom/` in the data folder. It loads after the built-in styles, and anything else you put in that folder is served from `/custom/`.

## Tests

```bash
python tests/test_setup.py      # a first install
python tests/test_security.py   # sign-in, sharing, the connector, misuse
python tests/test_chef.py       # the Sous Chef, against a stand-in for Anthropic (free)
```

`tests/ui.mjs` and `tests/chef_ui.mjs` are Playwright walk-throughs. The comment at the top of each says how to run it.

## Good to know

- One household per install, made for a handful of people.
- If you find a security problem, please report it privately through the repository's Security tab.
- The sample plates were painted with an AI image model.
- The look started from [Hallmark](https://github.com/nutlope/hallmark)'s Atelier theme (MIT). Fonts: Newsreader and Hanken Grotesk, both under the SIL Open Font License, with the license texts in `static/fonts`.

MIT licensed. See [LICENSE](LICENSE).
