"""Sign-in and sign-out: owner (password + one-time code), family doors (riddle answer) and session status."""
import logging
import time

from . import security, settings, telegram
from .config_store import load_config
from .family_api import FAMILY_UI, family_secret, norm_answer
from .security import clean_text
from .web import FAMILY, api

log = logging.getLogger("kitsune")


@api(limit=5, window=600)
def h_admin_start(ctx, body):
    if not settings.ADMIN_PASSWORD:
        return {"error": "Admin login is not configured on this server."}, 503
    time.sleep(0.4)
    if not security.safe_equal(clean_text(body.get("password"), 200), settings.ADMIN_PASSWORD):
        telegram.notify(f"Failed admin login attempt from {ctx.ip}")
        return {"error": "Access denied."}, 401
    token, code = security.create_otp()
    delivered = telegram.send_alert(f"ADMIN LOGIN CODE: {code}\nValid for 5 minutes. Not you? Ignore this.")
    if not delivered:
        if settings.DEV_PRINT_OTP:
            log.warning("DEV OTP: %s", code)
        else:
            return {"error": "Could not deliver the verification code (Telegram not configured)."}, 503
    ctx.session["otp"] = token
    return {"otp_required": True}


@api(limit=10, window=600)
def h_admin_verify(ctx, body):
    token = ctx.session.get("otp")
    if not security.check_otp(token, clean_text(body.get("code"), 12)):
        return {"error": "Incorrect or expired code."}, 401
    ctx.login("admin")
    telegram.notify(f"Admin logged in from {ctx.ip}")
    return {"role": "admin"}


@api(limit=8, window=600)
def h_family_login(ctx, body):
    """Answer to the riddle shown after a special word. Must match the secret for the door that was opened."""
    role = ctx.session.get("pending")
    if role not in FAMILY_UI:
        return {"error": "Start from the front door."}, 400
    secret = family_secret(role)
    time.sleep(0.4)
    if not secret or not security.safe_equal(norm_answer(body.get("answer")), norm_answer(secret)):
        return {"error": FAMILY_UI[role]["challenge"]["denied"]}, 401
    ctx.login(role)
    ctx.session["init"] = True
    ctx.session["started"] = time.time()
    telegram.notify(f"{FAMILY[role]} just logged in")
    ui = FAMILY_UI[role]
    return {"role": role, "theme": ui["theme"], "icon": ui["icon"], **ui["welcome"]}


@api(roles=None, limit=30, window=60)
def h_logout(ctx, body):
    ctx.logout()
    return {"ok": True}


@api(roles=None, methods=("GET",))
def h_me(ctx, body):
    cfg = load_config()
    role = ctx.site_role
    return {"role": role, "init": bool(role or ctx.session.get("init")), "company": ctx.company,
            "started": ctx.session.get("started", 0), "maintenance": cfg["maintenance_mode"],
            "maintenance_reason": cfg["maintenance_reason"] if cfg["maintenance_mode"] else ""}
