"""Owner console endpoints. Every one requires the admin role."""
import datetime
import re

from . import gallery, github, profile, quotes, rag, resume, settings, telegram, testimonials, videos
from .config_store import EDITABLE, load_config, save_config
from .family_api import SARA_HISTORY
from .security import clean_text
from .storage import read_json, read_text, write_json, write_text
from .web import CHAT_LOGS, LIVE, api


@api(roles=("admin",), methods=("GET",))
def h_admin_overview(ctx, body):
    a = read_json("analytics.json", {})
    for k in ("total_visits", "messages_sent", "cv_downloads", "cover_letters_generated"):
        a.setdefault(k, 0)
    a.setdefault("companies_logged", [])
    rooms = read_json(LIVE, {})
    return {"analytics": a, "live_rooms": [
        {"vid": vid, "company": r.get("company"), "messages": r.get("messages", [])[-50:]} for vid, r in rooms.items()],
        "chat_logs": list(reversed(read_json(CHAT_LOGS, [])[-300:])),
        "env": {"telegram": bool(settings.TELEGRAM_TOKEN and settings.TELEGRAM_CHAT_ID),
                "mistral": bool(settings.MISTRAL_API_KEY), "mistral_medium": bool(settings.MISTRAL_MEDIUM_KEY),
                "private1_enabled": bool(settings.SARA_PASSPHRASE), "private2_enabled": bool(settings.EGI_PASSPHRASE)}}


@api(roles=("admin",), methods=("GET",))
def h_admin_config_get(ctx, body):
    cfg = load_config()
    return {k: cfg[k] for k in EDITABLE}


@api(roles=("admin",), limit=30, window=60)
def h_admin_config_put(ctx, body):
    cfg = load_config()
    for k, typ in EDITABLE.items():
        if k not in body:
            continue
        v = body[k]
        if typ is bool:
            v = bool(v)
        elif typ is int:
            try:
                v = max(2, min(60, int(v)))
            except (TypeError, ValueError):
                continue
        else:
            v = clean_text(v, 6000 if k.endswith(("prompt", "_lines", "_list")) else 1000)
            if k == "status_color" and not (len(v) == 7 and v.startswith("#")):
                continue
            if k.endswith("_url") and v and not v.startswith("https://"):
                continue                      # blocks javascript:/data: links
            if k == "email" and v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
                continue
        cfg[k] = v
    save_config(cfg)
    return {"ok": True}


@api(roles=("admin",), methods=("GET",))
def h_admin_testimonials_get(ctx, body):
    return {"testimonials": testimonials.current()}


@api(roles=("admin",), limit=20, window=60)
def h_admin_testimonials_put(ctx, body):
    items = testimonials.clean(body.get("testimonials"))
    cfg = load_config()
    cfg["testimonials"] = items
    save_config(cfg)
    return {"ok": True, "testimonials": items}


@api(roles=("admin",), methods=("GET",))
def h_admin_projects_get(ctx, body):
    return {"cards": load_config().get("projects_cards", [])}


@api(roles=("admin",), limit=20, window=60)
def h_admin_projects_put(ctx, body):
    cards = github.clean_cards(body.get("cards"))
    cfg = load_config()
    cfg["projects_cards"] = cards
    save_config(cfg)
    return {"ok": True, "cards": cards}


@api(roles=("admin",), methods=("GET",))
def h_admin_sara_photos_get(ctx, body):
    return {"photos": gallery.current()}


@api(roles=("admin",), limit=20, window=60)
def h_admin_sara_photos_put(ctx, body):
    return {"ok": True, "photos": gallery.save(body.get("photos"))}


@api(roles=("admin",), limit=10, window=300)
def h_admin_sara_photo_upload(ctx, body):
    import base64
    try:
        raw = base64.b64decode(str(body.get("image_b64", "")), validate=True)
    except Exception:
        return {"error": "Invalid upload"}, 400
    try:
        photo_id = gallery.save_upload(raw)
    except ValueError as e:
        return {"error": str(e)}, 422
    return {"ok": True, "id": photo_id}


@api(roles=("admin",), methods=("GET",))
def h_admin_sara_quotes_get(ctx, body):
    return {"quotes": quotes.current()}


@api(roles=("admin",), limit=20, window=60)
def h_admin_sara_quotes_put(ctx, body):
    cfg = load_config()
    cfg["sara_quotes"] = quotes.clean(body.get("quotes"))
    save_config(cfg)
    return {"ok": True, "quotes": cfg["sara_quotes"]}


@api(roles=("admin",), methods=("GET",))
def h_admin_family_videos_get(ctx, body):
    return {"videos": videos.current_with_status()}


@api(roles=("admin",), limit=20, window=60)
def h_admin_family_videos_put(ctx, body):
    return {"ok": True, "videos": videos.save(body.get("videos"))}


@api(roles=("admin",), limit=10, window=300)
def h_admin_family_video_upload(ctx, body):
    import base64
    try:
        raw = base64.b64decode(str(body.get("video_b64", "")), validate=True)
    except Exception:
        return {"error": "Invalid upload"}, 400
    try:
        video_id = videos.save_upload(raw)
    except ValueError as e:
        return {"error": str(e)}, 422
    return {"ok": True, "id": video_id}


@api(roles=("admin",), limit=10, window=60)
def h_admin_tg_test(ctx, body):
    return {"delivered": telegram.send_alert("Test alert from the admin panel.")}


@api(roles=("admin",), limit=10, window=60)
def h_admin_tg_clear(ctx, body):
    return {"cleared": telegram.clear_webhooks()}


@api(roles=("admin",), methods=("GET",))
def h_admin_brain_get(ctx, body):
    return {"text": rag.brain_text()}


@api(roles=("admin",), limit=20, window=60)
def h_admin_brain_put(ctx, body):
    text = str(body.get("text", ""))[:200000]
    if not text.strip():
        return {"error": "Brain cannot be empty"}, 400
    write_text(rag.BRAIN, text)
    rag.clear_cache()
    return {"ok": True}


@api(roles=("admin",), limit=20, window=60)
def h_admin_brain_append(ctx, body):
    text = str(body.get("text", "")).strip()[:100000]
    if not text:
        return {"error": "Nothing to append"}, 400
    stamp = datetime.datetime.now().strftime("%Y-%m-%d")
    write_text(rag.BRAIN, rag.brain_text() + f"\n\n--- NEW KNOWLEDGE INJECTED ON {stamp} ---\n{text}")
    rag.clear_cache()
    return {"ok": True}


# Keyed by the same "private1"/"private2" terms the frontend already uses for these areas (not "sara"/"egi" -
# those names must never appear in frontend JS, per the public-leak security test).
FAMILY_BRAIN_FILE = {"private1": "sara_brain.txt", "private2": "egi_brain.txt"}


@api(roles=("admin",), methods=("GET",))
def h_admin_family_brain_get(ctx, body):
    name = FAMILY_BRAIN_FILE.get(ctx.query.get("area"))
    if not name:
        return {"error": "Unknown area"}, 400
    return {"text": read_text(name, "")}


@api(roles=("admin",), limit=20, window=60)
def h_admin_family_brain_put(ctx, body):
    name = FAMILY_BRAIN_FILE.get(body.get("area"))
    if not name:
        return {"error": "Unknown area"}, 400
    write_text(name, str(body.get("text", ""))[:200000])
    return {"ok": True}


@api(roles=("admin",), limit=10, window=60)
def h_admin_clear_cache(ctx, body):
    rag.clear_cache()
    resume.clear_cache()
    github.clear_cache()
    return {"ok": True}


@api(roles=("admin",), limit=10, window=60)
def h_admin_wipe_sara(ctx, body):
    write_json(SARA_HISTORY, [])
    return {"ok": True}


@api(roles=("admin",), limit=5, window=300)
def h_admin_resume(ctx, body):
    import base64
    try:
        raw = base64.b64decode(str(body.get("pdf_b64", "")), validate=True)
    except Exception:
        return {"error": "Invalid upload"}, 400
    if not raw.startswith(b"%PDF") or len(raw) > 5_000_000:
        return {"error": "Please upload a PDF under 5 MB."}, 400
    try:
        profile.publish_pdf(raw, bool(body.get("use_for_chat")))
    except ValueError as e:
        return {"error": str(e)}, 422
    return {"ok": True}


@api(roles=("admin",), limit=10, window=60)
def h_admin_resume_reset(ctx, body):
    profile.reset_pdf()
    return {"ok": True}


@api(roles=("admin",), limit=30, window=60)
def h_admin_profile(ctx, body):
    return profile.status()


@api(roles=("admin",), limit=20, window=60)
def h_admin_profile_yaml(ctx, body):
    text = str(body.get("yaml", ""))
    try:
        if body.get("publish"):
            return {"ok": True, "preview": profile.publish_yaml(text)}
        return {"ok": True, "preview": profile.yaml_preview(text)}
    except ValueError as e:
        return {"error": str(e)}, 422


@api(roles=("admin",), limit=6, window=300)
def h_admin_profile_draft(ctx, body):
    return profile.draft()


@api(roles=("admin",), limit=20, window=60)
def h_admin_profile_apply(ctx, body):
    changed = profile.apply(body)
    if not changed:
        return {"error": "Nothing to apply: every field was empty or unchecked."}, 400
    return {"ok": True, "changed": changed}
