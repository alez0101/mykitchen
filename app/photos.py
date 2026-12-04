"""Square web copies of a picture. ffmpeg re-encodes every upload, so nothing but pixels survives (no GPS, no scripts)."""
import hashlib, secrets, subprocess, tempfile, threading
from pathlib import Path

from store import Problem

MAX_PIXELS, one_at_a_time = 60_000_000, threading.Lock()  # a small file can unpack into an enormous picture

KNOWN = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png"}


def run(args):
    """ffmpeg, one picture at a time, refusing to unpack anything huge."""
    with one_at_a_time:
        try:
            return subprocess.run(["ffmpeg", "-v", "error", "-y", "-threads", "1", "-max_pixels", str(MAX_PIXELS), *args], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise Problem("That picture took too long to read. Try a smaller one.") from None


def kind_of(b):
    for sig, ext in KNOWN.items():
        if b.startswith(sig):
            return ext
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    return None


def snap(raw, data):
    """A photo someone shows the Sous Chef: whole frame, sized for Claude, nothing but pixels kept. Private to the conversation."""
    ext = kind_of(raw)
    if not ext:
        raise Problem("That picture is not a JPEG, PNG or WebP. Take a screenshot of it and send that.")
    out = Path(data) / "chef_photos"; out.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = secrets.token_hex(12)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / f"in.{ext}"; f.write_bytes(raw)
        r = run(["-protocol_whitelist", "file", "-i", str(f), "-vf", "scale='min(1568,iw)':'min(1568,ih)':force_original_aspect_ratio=decrease",
                            "-map_metadata", "-1", "-frames:v", "1", "-q:v", "4", f"{t}/o.jpg"])
        if r.returncode or not Path(t, "o.jpg").exists():
            raise Problem("That picture could not be read. Try taking it again.")
        (out / f"{name}.jpg").write_bytes(Path(t, "o.jpg").read_bytes())
    return name


def share(out, name):
    """The wide JPEG that Facebook, Messages and friends show beside a link."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(out / f"{name}-1200.webp"), "-vf", "scale=600:600,pad=1200:630:300:15:color=0xF0EBE4",
                    "-frames:v", "1", "-q:v", "3", str(out / f"{name}-share.jpg")], check=True, capture_output=True, timeout=60)


def store(src, slug, data, name=None):
    raw = Path(src).read_bytes() if isinstance(src, (str, Path)) else src
    ext = kind_of(raw)
    if not ext:
        raise Problem("That picture is not a JPEG, PNG or WebP. On an iPhone, take a screenshot of it or share it as JPEG.")
    name = name or f"{slug[:60].strip('-')}-{hashlib.sha1(raw).hexdigest()[:10]}"
    out = Path(data) / "photos"; out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / f"in.{ext}"; f.write_bytes(raw)
        for w in (1200, 640):
            r = run(["-protocol_whitelist", "file", "-i", str(f), "-vf", f"crop='min(iw,ih)':'min(iw,ih)',scale={w}:{w}:flags=lanczos",
                                "-map_metadata", "-1", "-frames:v", "1", "-c:v", "libwebp", "-quality", "84", f"{t}/{w}.webp"])
            if r.returncode:
                raise Problem("That picture could not be read. Try saving it again as a JPEG.")
        for w in (1200, 640):
            (out / f"{name}-{w}.webp").write_bytes(Path(f"{t}/{w}.webp").read_bytes())
        share(out, name)
    return name
