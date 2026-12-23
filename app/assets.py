"""Static files with safe caching. Scripts and styles are served under /static/v-<hash of all of them>/, so the relative
imports inside a module carry the same hash: a deploy can never mix a new script with an old one from a browser cache."""
import hashlib
import re

from starlette.responses import HTMLResponse
from starlette.staticfiles import StaticFiles

from . import settings

CODE = ("js/*.js", "css/*.css", "report/*.js", "report/*.css")
WEEK = "public, max-age=604800"
_build = {"key": None, "id": ""}


def build_id():
    files = sorted(f for pattern in CODE for f in settings.FRONTEND_DIR.glob(pattern))
    key = tuple((str(f), f.stat().st_mtime_ns) for f in files)
    if _build["key"] != key:
        digest = hashlib.sha256()
        for f in files:
            digest.update(f.name.encode() + b"\0" + f.read_bytes())
        _build.update(key=key, id=digest.hexdigest()[:10])
    return _build["id"]


def asset(path):
    return f"/static/v-{build_id()}/{path}"


def html_file(name, **headers):
    """A page from frontend/ with its script and style links pointed at the current build."""
    text = (settings.FRONTEND_DIR / name).read_text(encoding="utf-8")
    text = re.sub(r'(src|href)="/static/([\w/-]+\.(?:js|css))"', lambda m: f'{m.group(1)}="{asset(m.group(2))}"', text)
    return HTMLResponse(text, headers={"Cache-Control": "no-cache", **headers})


class Assets(StaticFiles):
    async def get_response(self, path, scope):
        stamp = re.match(r"v-([0-9a-f]{10})[/\\]", path)
        response = await super().get_response(path[stamp.end():] if stamp else path, scope)
        if stamp and stamp.group(1) == build_id():
            policy = "public, max-age=31536000, immutable"
        elif re.search(r"\.(woff2|svg|png|jpe?g|webp)$", path):
            policy = WEEK
        else:
            policy = "no-cache"          # keep a copy, but ask whether it changed
        response.headers["Cache-Control"] = policy
        return response
