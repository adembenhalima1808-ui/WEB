"""Request plumbing shared by every API module: the per-request context, the @api decorator (auth, CSRF, rate limits,
maintenance, errors), chat logging and the comm-link room store."""
import datetime
import logging
import secrets
import time
from urllib.parse import urlparse

import anyio
from starlette.responses import JSONResponse, Response

from . import mistral, security, settings, telegram
from .config_store import load_config
from .security import clean_text, limiter
from .storage import update_json

log = logging.getLogger("kitsune")

CHAT_LOGS = "chat_logs.json"
LIVE = "live_chat.json"
FAMILY = {"sara": "Sara (Wife)", "egi": "Egi (Sister-in-law)"}
ALL = None


class Ctx:
    def __init__(self, request):
        self.request = request
        self.session = request.session
        self.query = request.query_params
        if "vid" not in self.session:
            self.session["vid"] = secrets.token_hex(8)
        self.vid = self.session["vid"]
        self.role = security.session_role(self.session.get("sid"))
        self.ip = client_ip(request)

    @property
    def company(self):
        return clean_text(self.session.get("company", ""), 60)

    @property
    def label(self):
        if self.role in FAMILY:
            return FAMILY[self.role]
        return self.company or "General Public"

    @property
    def site_role(self):
        """The role as the public site sees it. The labelling desk session is not a site role."""
        return None if self.role == "labeler" else self.role

    def login(self, role):
        vid = self.vid
        self.session.clear()                # new session identity on privilege change
        self.session["vid"] = vid
        self.session["sid"] = security.create_session(role)
        self.role = role

    def logout(self):
        security.destroy_session(self.session.get("sid"))
        self.session.clear()
        self.role = None


def client_ip(request):
    if settings.TRUST_PROXY:
        # Cloudflare (also in front of Render) overwrites this header, so unlike X-Forwarded-For a visitor
        # cannot fake it to slip past the login rate limits.
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def api(roles=ALL, limit=None, window=60, public_maintenance=False, methods=("POST",), bucket=None):
    """roles=None -> anyone; roles=('admin',) etc -> must be authenticated with that role.
    Handlers that share a bucket share one rate limit. A handler may return a Response to skip the JSON wrapping."""
    def deco(fn):
        async def endpoint(request):
            if request.method != "GET":
                origin = request.headers.get("origin")
                if origin and urlparse(origin).netloc != request.headers.get("host"):
                    return JSONResponse({"error": "Cross-origin request blocked"}, 403)
                if not request.headers.get("content-type", "").startswith("application/json"):
                    return JSONResponse({"error": "JSON required"}, 415)
            body = {}
            if request.method != "GET":
                try:
                    body = await request.json()
                except Exception:
                    body = {}
                if not isinstance(body, dict):
                    return JSONResponse({"error": "Bad request"}, 400)
            ctx = Ctx(request)
            if roles is not None:
                if ctx.role is None:
                    return JSONResponse({"error": "Authentication required"}, 401)
                if ctx.role not in roles:
                    return JSONResponse({"error": "Forbidden"}, 403)
            if limit and not limiter.allow(f"{bucket or fn.__name__}:{ctx.ip}", limit, window):
                return JSONResponse({"error": "Too many requests, slow down."}, 429)
            if public_maintenance:
                cfg = load_config()
                if cfg["maintenance_mode"] and ctx.role != "admin":
                    return JSONResponse({"error": "maintenance", "reason": cfg["maintenance_reason"]}, 503)
            try:
                result = await anyio.to_thread.run_sync(fn, ctx, body)
            except mistral.MistralError as e:
                log.warning("LLM error in %s: %s", fn.__name__, e)
                return JSONResponse({"error": "The AI service is unavailable right now."}, 502)
            if isinstance(result, Response):
                return result
            status = 200
            if isinstance(result, tuple):
                result, status = result
            return JSONResponse(result, status, headers={"Cache-Control": "no-store"})
        endpoint.__name__ = fn.__name__
        return endpoint
    return deco


def log_chat(label, user_msg, bot_msg):
    def _do(logs):
        logs.append({"timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "company": label,
                     "user": user_msg[:2000], "bot": bot_msg[:6000]})
        del logs[:-2000]
    update_json(CHAT_LOGS, [], _do)
    icon = "[Egi]" if label.startswith("Egi") else "[Sara]" if label.startswith("Sara") else "[Fox]"
    telegram.notify(f'{icon} {label} asked AI: "{user_msg[:300]}"')


def sanitize_history(raw):
    out = []
    if isinstance(raw, list):
        for m in raw[-8:]:
            if isinstance(m, dict) and m.get("role") in ("user", "assistant"):
                out.append({"role": m["role"], "content": clean_text(m.get("content"), 4000)})
    return out


def comm_post(vid, label, text, alert_prefix="MESSAGE FROM"):
    """Append a message to this visitor's comm-link room and page Adem, tagged so a Telegram
    reply routes back into the same room. Shared by the chat box, mood pings and memory
    comments, so a reply to any of them shows up wherever the visitor is watching."""
    def _do(d):
        room = d.setdefault(vid, {"company": label, "messages": []})
        room["company"] = label
        room["messages"].append({"role": "user", "who": label, "content": text,
                                 "timestamp": datetime.datetime.now().strftime("%H:%M:%S"), "unix_time": time.time()})
        del room["messages"][:-200]
    update_json(LIVE, {}, _do)
    telegram.notify(f"{alert_prefix} {label} [#{vid[:8]}]:\n{text}\n\n(Reply to this message to answer them)")
