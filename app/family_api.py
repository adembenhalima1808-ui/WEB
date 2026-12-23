"""The two private family areas: page copy, chat, tools, photos, videos and mood pings."""
import datetime
import re

from starlette.responses import FileResponse, JSONResponse

from . import gallery, mistral, quotes, rag, settings, videos
from .config_store import load_config
from .security import clean_text, limiter
from .storage import read_json, read_text, update_json
from .web import FAMILY, Ctx, api, comm_post, log_chat, sanitize_history

SARA_HISTORY = "sara_history.json"
FAMILY_BG = {"sara": "Background: Adem's beloved wife.",
             "egi": "Background: Sara's sister and Adem's sister-in-law."}

FAMILY_UI = {
    "sara": {
        "theme": "a", "name": "Sara", "icon": "\U0001F496",
        "title": "Sara's Private Dashboard", "role_line": "Partner in Crime", "location": "Right beside you",
        "intro": "Welcome to your personal space. Adem built this so you can bypass the professional stuff.",
        "radar_title": "Sara's Vibe Matrix", "caption": "Best Husband in the World",
        "badge": "DEDICATED TO SARA", "badge_sub": "Always by your side",
        "tabs": ["Talk to Me", "Wife Utilities", "Direct Comm-Link"], "chat_title": "Chat Interface",
        "placeholder": "Talk to me bestie...", "avatars": ["\U0001F98A", "\U0001F469\u200D\U0001F4BB"],
        "prompts": ["Tell me a funny story about Adem.", "Who is right in our argument?",
                    "Do you think Adem is annoying sometimes?"],
        "sass_trigger": {"label": "She\u2019s getting sassy \U0001F624",
                         "text": "ok you are being sassy, i might have to ask adem to fix you"},
        "radar": {"categories": ["Patience (with Adem)", "Roasting Skills", "Being Right", "Making Adem Smile",
                                 "Stubbornness", "Support"], "scores": [95, 85, 100, 100, 90, 100]},
        "tools_title": "Wife Utilities",
        "tools": [
            {"id": "judge", "heading": "Settle an Argument", "label": "Judge Us", "input": "area",
             "placeholder": "What are you two arguing about right now?", "result": "Verdict:"},
            {"id": "sweet", "heading": "Send a Sweet Note", "label": "Say Something Sweet", "input": None,
             "placeholder": "", "result": "For You:"}],
        "challenge": {"icon": "\U0001F496", "title": "Verification Required",
                      "prompt": "What do I like about you the most?", "hint": "(Hint: The answer is everything)",
                      "button": "Verify", "cancel": "Abort", "denied": "ACCESS DENIED."},
        "welcome": {"title": "Authentication Accepted: Welcome, Sara", "lines": ["Syncing profiles...", "Neural Link Established."]},
    },
    "egi": {
        "theme": "b", "name": "Egi", "icon": "\U0001F608",
        "title": "The Loser's Lounge", "role_line": "Sara's Sister", "location": "In Adem's Shadow",
        "intro": "Welcome to the roast room, Egi. Try not to cry.",
        "caption": "Sara's Sister",
        "badge": "EGI DETECTED", "badge_sub": "Far superior to you",
        "tabs": ["Roast Session", "Reality Check", "Direct Comm-Link"], "chat_title": "The Roast Box",
        "placeholder": "Say something dumb...", "avatars": ["\U0001F608", "\U0001F921"],
        "prompts": ["Am I the favorite?", "Roast me.", "Tell me a joke about me."],
        "tools_title": "Reality Check",
        "tools": [
            {"id": "roast", "heading": "Request a Custom Roast", "label": "Roast Me", "input": "line",
             "placeholder": "What did you do today that deserves to be mocked?", "result": "Your roast:"},
            {"id": "better", "heading": "Why Adem Wins", "label": "Why is Adem better?", "input": None,
             "placeholder": "", "result": "The facts:"}],
        "challenge": {"icon": "\U0001F608", "title": "Vibe Check Required",
                      "prompt": "Admit who the superior family member is:", "hint": "(Hint: Starts with A)",
                      "button": "Admit Defeat", "cancel": "Abort", "denied": "ACCESS DENIED: Say his name."},
        "welcome": {"title": "Authentication Accepted: Welcome, Egi",
                    "lines": ["Loading sarcasm modules...", "Link Established. Prepare to be roasted."]},
    },
}


def family_secret(role):
    return {"sara": settings.SARA_PASSPHRASE, "egi": settings.EGI_PASSPHRASE}.get(role, "")


def norm_answer(s):
    return re.sub(r"\s+", " ", clean_text(s, 200)).lower()


def sara_history():
    return read_json(SARA_HISTORY, [])


@api(roles=("sara", "egi"), methods=("GET",))
def h_family_state(ctx, body):
    hour = datetime.datetime.now().hour
    ui = dict(FAMILY_UI[ctx.role])
    for k in ("challenge", "welcome"):
        ui.pop(k, None)
    if ctx.role == "sara":
        ui["history"] = sara_history()
        ui["photos"] = gallery.current()
        ui["quotes"] = quotes.current()
        ui["moods"] = sorted(MOODS)
        ui["greeting"] = ("{g}, Sara.\n\nWelcome back to your private access level. Ask me anything, tell me if "
                          "Adem's being annoying, or just say hi. What's on your mind?")
    else:
        ui["history"] = []
        ui["greeting"] = ("{g}.\n\nI am Adem's highly advanced AI agent. He built me because he's a genius, something "
                          "you wouldn't know much about.\n\nGo ahead, ask me something. I'll try to use small words "
                          "so you can understand.")
    # Egi drops the videos (with a reveal moment she picks); Sara only ever watches the result,
    # same countdown-then-player either side, so both read the same list straight from disk.
    ui["videos"] = videos.current_with_status()
    ui["videos_editable"] = ctx.role == "egi"
    if ctx.role == "sara":
        g = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    else:
        g = "Ugh, morning" if hour < 12 else "Whatever, afternoon" if hour < 18 else "Look who it is, evening"
    ui["greeting"] = ui["greeting"].format(g=g)
    ui["role"] = ctx.role
    return ui


@api(roles=("sara", "egi"), limit=30, window=60, public_maintenance=True)
def h_family_chat(ctx, body):
    msg = clean_text(body.get("message"), 1500)
    if not msg:
        return {"error": "Empty message"}, 400
    cfg = load_config()
    persona = cfg["private1_persona_prompt"] if ctx.role == "sara" else cfg["private2_persona_prompt"]
    hist = sara_history() if ctx.role == "sara" else sanitize_history(body.get("history"))
    ctxt = f"Company Name: {FAMILY[ctx.role]}\n{FAMILY_BG[ctx.role]}"
    brain_file = "sara_brain.txt" if ctx.role == "sara" else "egi_brain.txt"
    notes = read_text(brain_file, "")
    # private areas keep their own persona and personal memory, never the recruiter CV/brain
    reply = rag.answer(msg, hist, ctxt, persona, include_cv=False, guardrails=False,
                       context_docs=[notes] if notes else [], recruiter_facts=False)
    if ctx.role == "sara":
        def _do(h):
            h.extend([{"role": "user", "content": msg}, {"role": "assistant", "content": reply}])
            del h[:-200]
        update_json(SARA_HISTORY, [], _do)
    log_chat(FAMILY[ctx.role], msg, reply)
    return {"reply": reply}


FAMILY_TOOLS = {
    "sara": {
        "judge": ("Act as a playful judge between Adem and wife Sara. Arguing about: '{t}'. Assign a Rightness "
                  "Percentage totaling 100%. Usually lean towards taking Sara's side.", True),
        "sweet": ("Write a short, sweet message from Adem to Sara. Don't be cheesy.", False),
    },
    "egi": {
        "roast": ("You are Adem's AI. Sara's sister and Adem's sister-in-law, Egi, just admitted: '{t}'. Write a "
                  "hilarious, sarcastic 3-sentence roast. Remind her she's the lesser family member.", True),
        "better": ("You are Adem's AI. Write a funny, arrogant list of 3 undeniable reasons why Adem is the smarter, "
                   "better, and favorite family member compared to his sister-in-law (Sara's sister) Egi.", False),
    },
}


@api(roles=("sara", "egi"), limit=15, window=60, public_maintenance=True)
def h_family_tool(ctx, body):
    spec = FAMILY_TOOLS[ctx.role].get(body.get("tool"))
    if not spec:
        return {"error": "Unknown tool"}, 400
    template, needs_text = spec
    t = clean_text(body.get("text"), 800)
    if needs_text and not t:
        return {"error": "Please write something first."}, 400
    out = mistral.chat([{"role": "user", "content": template.format(t=t)}], model=mistral.MEDIUM,
                       temperature=0.7, heavy=True)
    log_chat(FAMILY[ctx.role], f"[{body.get('tool')} tool] {t}", out)
    return {"output": out}


@api(roles=("sara",), limit=10, window=300)
def h_private1_photo_add(ctx, body):
    """Sara adding her own picture to the timeline, no owner-console trip needed."""
    import base64
    try:
        raw = base64.b64decode(str(body.get("image_b64", "")), validate=True)
    except Exception:
        return {"error": "Invalid upload"}, 400
    try:
        photo_id = gallery.save_upload(raw)
    except ValueError as e:
        return {"error": str(e)}, 422
    entry = {"id": photo_id, "caption": clean_text(body.get("caption"), 400),
             "place": clean_text(body.get("place"), 80), "date": clean_text(body.get("date"), 7)}
    photos = gallery.save(gallery.current() + [entry])
    return {"ok": True, "photos": photos}


@api(roles=("egi",), limit=6, window=300)
def h_private2_video_add(ctx, body):
    """Egi dropping a video surprise for Sara, with a reveal moment she picks herself - it
    shows as a countdown on the admin panel and Sara's page until then, no owner-console trip needed."""
    import base64
    reveal_at = clean_text(body.get("reveal_at"), 24)
    if not videos.REVEAL_RE.fullmatch(reveal_at):
        return {"error": "Pick a date and time first."}, 400
    try:
        raw = base64.b64decode(str(body.get("video_b64", "")), validate=True)
    except Exception:
        return {"error": "Invalid upload"}, 400
    try:
        video_id = videos.save_upload(raw)
    except ValueError as e:
        return {"error": str(e)}, 422
    entry = {"id": video_id, "caption": clean_text(body.get("caption"), 300), "reveal_at": reveal_at}
    videos.save(videos.current() + [entry])
    return {"ok": True, "videos": videos.current_with_status()}


@api(roles=("egi",), limit=15, window=300)
def h_private2_video_delete(ctx, body):
    """Egi pulling back one of her own videos before (or after) it drops."""
    vid = clean_text(body.get("id"), 40)
    videos.save([v for v in videos.current() if v["id"] != vid])
    return {"ok": True, "videos": videos.current_with_status()}


MOODS = {"\U0001F970 Loved", "\U0001F60D Missing you", "\U0001F622 Sad", "\U0001F624 Annoyed",
         "\U0001F97A Need you", "\U0001F634 Tired", "\U0001F389 Great day", "\U0001F917 Just thinking of you"}


@api(roles=("sara",), limit=8, window=60)
def h_private1_mood(ctx, body):
    """A one-tap mood ping from the sidebar straight to Adem's phone, and into the same
    comm-link room Direct Comm-Link shows, so a reply from Telegram reaches her there."""
    mood = clean_text(body.get("mood"), 60)
    if mood not in MOODS:
        return {"error": "Pick one of the mood buttons."}, 400
    comm_post(ctx.vid, ctx.label, f"Feeling: {mood}", alert_prefix="\U0001F495 MOOD PING FROM")
    return {"ok": True}


_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"]


def _month_name(iso):
    m = re.fullmatch(r"(\d{4})-(\d{2})", iso or "")
    if not m:
        return ""
    year, month = m.groups()
    month = int(month)
    return f"{_MONTHS[month - 1]} {year}" if 1 <= month <= 12 else ""


def _memory_label(photo):
    if not photo:
        return "a memory"
    month = _month_name(photo.get("date", ""))
    bits = [b for b in (photo.get("place"), month) if b]
    return ", ".join(bits) if bits else "a memory"


@api(roles=("sara",), limit=10, window=60)
def h_private1_memory_comment(ctx, body):
    """A comment on the 'memory of the day', posted the same way as a mood ping."""
    text = clean_text(body.get("text"), 500)
    if not text:
        return {"error": "Write something first."}, 400
    photo = next((p for p in gallery.current() if p["id"] == body.get("photo_id")), None)
    comm_post(ctx.vid, ctx.label, f"On {_memory_label(photo)}: {text}", alert_prefix="\U0001F4AC MEMORY COMMENT FROM")
    return {"ok": True}


async def h_sara_photo(request):
    """Serve a stored photo. Gated to Sara and the owner, same as every other private endpoint."""
    ctx = Ctx(request)
    if ctx.role not in ("sara", "admin"):
        return JSONResponse({"error": "Forbidden"}, 403)
    if not limiter.allow(f"sara-photo:{ctx.ip}", 120, 60):
        return JSONResponse({"error": "Too many requests, slow down."}, 429)
    p = gallery.photo_path(request.path_params.get("photo_id", ""))
    if not p:
        return JSONResponse({"error": "Not found"}, 404)
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


async def h_family_video(request):
    """Serve a stored video to Sara, Egi or the owner. Sara and Egi both need its reveal moment
    to have arrived - the owner can preview early since he manages the drop from the console."""
    ctx = Ctx(request)
    if ctx.role not in ("sara", "egi", "admin"):
        return JSONResponse({"error": "Forbidden"}, 403)
    if not limiter.allow(f"family-video:{ctx.ip}", 60, 60):
        return JSONResponse({"error": "Too many requests, slow down."}, 429)
    video_id = request.path_params.get("video_id", "")
    p = videos.video_path(video_id)
    if not p:
        return JSONResponse({"error": "Not found"}, 404)
    if ctx.role != "admin":
        entry = next((v for v in videos.current() if v["id"] == video_id), None)
        if not entry or not videos.revealed(entry):
            return JSONResponse({"error": "Not revealed yet"}, 403)
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})
