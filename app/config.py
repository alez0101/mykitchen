"""Settings. Defaults, then <data>/config.toml, then KITCHEN_* environment variables."""
import os, tomllib
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("KITCHEN_DATA", ROOT / "data"))
_file = DATA / "config.toml"
_c = tomllib.loads(_file.read_text()) if _file.exists() else {}


def _get(k, default):
    return os.environ.get("KITCHEN_" + k.upper(), _c.get(k, default))


NAME = str(_get("name", "MyKitchen"))
URL = str(_get("url", "http://localhost:8799")).rstrip("/")
HOUSEHOLD = str(_get("household", ""))  # one or two sentences the Sous Chef is told about who it cooks for
FOOTER = str(_get("footer", ""))
HOST, PORT = str(_get("host", "127.0.0.1")), int(_get("port", 8799))
HOME_HOST, HOME_PORT = str(_get("home_host", "127.0.0.1")), int(_get("home_port", 0))  # 0: no read-only home door
REDIRECTS = {str(k): str(v) for k, v in _c.get("redirects", {}).items()}  # old recipe slug -> new one
CHEF_LIMIT = str(_get("chef_limit", "")).strip()  # dollars a month. Set: the key and the limit belong to whoever runs the server, not the owner's page
IMAGE_COMMAND = str(_get("image_command", ""))  # makes a picture: gets the description on stdin and a path to write as its last argument. Empty: no painting
IMAGE_STYLE = str(_get("image_style", ""))
IMAGE_DAILY, IMAGE_TIMEOUT = int(_get("image_daily", 10)), int(_get("image_timeout", 600))
CUSTOM = DATA / "custom"  # custom.css and anything it uses, for a theme of your own

try:
    TZ = ZoneInfo(str(_get("timezone", "UTC")))
except (ZoneInfoNotFoundError, ValueError):
    raise SystemExit(f"timezone: no such zone as {_get('timezone', '')!r}. Use one like Europe/Paris.") from None
if CHEF_LIMIT:
    try:
        ok = 0 <= float(CHEF_LIMIT) <= 100
    except ValueError:
        ok = False
    if not ok:
        raise SystemExit(f"chef_limit: {CHEF_LIMIT!r} must be dollars a month, from 0 to 100.")
_u = urlparse(URL)
if not (_u.scheme == "https" or (_u.scheme == "http" and _u.hostname in ("localhost", "127.0.0.1"))) or not _u.netloc or _u.path:
    raise SystemExit(f"url: {URL!r} must be https://your.address with no path (or http://localhost:PORT to try it out). Sign-in does not work over plain http.")
