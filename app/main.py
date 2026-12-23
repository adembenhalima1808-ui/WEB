"""Kitsune web app: Starlette API + static frontend.

Security model (replaces the Streamlit version's URL-flag admin check):
  * Roles live ONLY in server-side sessions created after real authentication.
  * Admin = ADMIN_PASSWORD + a one-time code delivered by Telegram (5 min, 5 tries).
  * Family areas = per-person passphrase from environment variables.
  * Every state-changing request must be same-origin JSON; cookies are SameSite=Strict + HttpOnly.
  * Nothing the browser sends in a URL, header or body can grant a role.
"""
import contextlib
import logging
import threading

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.routing import Mount, Route

from . import admin_api, auth_api, derja_api, family_api, pages, public_api, rag, security, settings
from .assets import Assets, html_file
from .config_store import load_config

log = logging.getLogger("kitsune")


def page(name, **headers):
    async def handler(request):
        return await anyio.to_thread.run_sync(lambda: html_file(name, **headers))
    return handler


def site_role(request):
    role = security.session_role(request.session.get("sid"))
    return None if role == "labeler" else role


signed_in = page("door.html")        # also the maintenance screen, so it must stay indexable at /


async def home(request):
    """The public page, unless this visitor is signed in (their own area) or the site is under maintenance."""
    role = site_role(request)
    if role or await anyio.to_thread.run_sync(lambda: load_config()["maintenance_mode"]):
        return await signed_in(request)
    return await anyio.to_thread.run_sync(pages.home)


async def projects(request):
    return await anyio.to_thread.run_sync(pages.all_projects)


def warm_up():
    """Fill the caches in the background so the first visitor does not wait for GitHub or the embeddings."""
    for job in (lambda: pages.projects(load_config(), wait=True), rag.warm_up):
        try:
            job()
        except Exception as e:
            log.warning("Warm-up step failed: %s", e)


@contextlib.asynccontextmanager
async def lifespan(app):
    threading.Thread(target=warm_up, daemon=True).start()
    yield


class Compress(GZipMiddleware):
    """gzip for everything except the live chat stream, which must not sit in a compression buffer."""

    async def __call__(self, scope, receive, send):
        if scope.get("path") == "/api/chat/stream":
            return await self.app(scope, receive, send)
        await super().__call__(scope, receive, send)


def security_headers(app):
    async def mw(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                extra = {
                    b"content-security-policy": (b"default-src 'self'; script-src 'self'; "
                                                 b"style-src 'self'; font-src 'self'; img-src 'self' data:; "
                                                 b"connect-src 'self'; object-src 'none'; base-uri 'none'; "
                                                 b"frame-ancestors 'none'; form-action 'self'"),
                    b"x-content-type-options": b"nosniff",
                    b"referrer-policy": b"same-origin",
                    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
                }
                if settings.COOKIE_SECURE:
                    extra[b"strict-transport-security"] = b"max-age=31536000"
                message["headers"] = list(message.get("headers", [])) + list(extra.items())
            await send(message)
        await app(scope, receive, send_wrapper)
    return mw


routes = [
    Route("/", home),
    Route("/door", page("door.html", **{"X-Robots-Tag": "noindex"})),
    Route("/report", page("report/index.html")),
    Route("/projects", projects),
    Route("/api/config", public_api.h_config, methods=["GET"]),
    Route("/api/visit", public_api.h_visit, methods=["POST"]),
    Route("/api/gate", public_api.h_gate, methods=["POST"]),
    Route("/api/door", public_api.h_door, methods=["GET"]),
    Route("/api/skills", public_api.h_skills, methods=["GET"]),
    Route("/api/projects", public_api.h_projects, methods=["GET"]),
    Route("/api/testimonials", public_api.h_testimonials, methods=["GET"]),
    Route("/api/chat", public_api.h_chat, methods=["POST"]),
    Route("/api/chat/stream", public_api.h_chat_stream, methods=["POST"]),
    Route("/api/suggest", public_api.h_suggest, methods=["POST"]),
    Route("/api/agent", public_api.h_agent, methods=["POST"]),
    Route("/api/cv", public_api.h_cv, methods=["GET"]),
    Route("/api/feedback", public_api.h_feedback, methods=["POST"]),
    Route("/api/comm/send", public_api.h_comm_send, methods=["POST"]),
    Route("/api/comm/messages", public_api.h_comm_messages, methods=["GET"]),
    Route("/api/end", public_api.h_end, methods=["POST"]),
    Route("/api/auth/admin/start", auth_api.h_admin_start, methods=["POST"]),
    Route("/api/auth/admin/verify", auth_api.h_admin_verify, methods=["POST"]),
    Route("/api/auth/family", auth_api.h_family_login, methods=["POST"]),
    Route("/api/auth/logout", auth_api.h_logout, methods=["POST"]),
    Route("/api/auth/me", auth_api.h_me, methods=["GET"]),
    Route("/api/family/state", family_api.h_family_state, methods=["GET"]),
    Route("/api/family/chat", family_api.h_family_chat, methods=["POST"]),
    Route("/api/family/tool", family_api.h_family_tool, methods=["POST"]),
    Route("/api/admin/overview", admin_api.h_admin_overview, methods=["GET"]),
    Route("/api/admin/config", admin_api.h_admin_config_get, methods=["GET"]),
    Route("/api/admin/config", admin_api.h_admin_config_put, methods=["POST"]),
    Route("/api/admin/testimonials", admin_api.h_admin_testimonials_get, methods=["GET"]),
    Route("/api/admin/testimonials", admin_api.h_admin_testimonials_put, methods=["POST"]),
    Route("/api/admin/projects", admin_api.h_admin_projects_get, methods=["GET"]),
    Route("/api/admin/projects", admin_api.h_admin_projects_put, methods=["POST"]),
    Route("/api/admin/private1/photos", admin_api.h_admin_sara_photos_get, methods=["GET"]),
    Route("/api/admin/private1/photos", admin_api.h_admin_sara_photos_put, methods=["POST"]),
    Route("/api/admin/private1/photos/upload", admin_api.h_admin_sara_photo_upload, methods=["POST"]),
    Route("/api/admin/private1/quotes", admin_api.h_admin_sara_quotes_get, methods=["GET"]),
    Route("/api/admin/private1/quotes", admin_api.h_admin_sara_quotes_put, methods=["POST"]),
    Route("/api/admin/family/videos", admin_api.h_admin_family_videos_get, methods=["GET"]),
    Route("/api/admin/family/videos", admin_api.h_admin_family_videos_put, methods=["POST"]),
    Route("/api/admin/family/videos/upload", admin_api.h_admin_family_video_upload, methods=["POST"]),
    Route("/api/private1/photo/{photo_id}", family_api.h_sara_photo, methods=["GET"]),
    Route("/api/family/video/{video_id}", family_api.h_family_video, methods=["GET"]),
    Route("/api/private1/photos", family_api.h_private1_photo_add, methods=["POST"]),
    Route("/api/private2/videos", family_api.h_private2_video_add, methods=["POST"]),
    Route("/api/private2/videos/delete", family_api.h_private2_video_delete, methods=["POST"]),
    Route("/api/private1/mood", family_api.h_private1_mood, methods=["POST"]),
    Route("/api/private1/memory-comment", family_api.h_private1_memory_comment, methods=["POST"]),
    Route("/api/admin/telegram/test", admin_api.h_admin_tg_test, methods=["POST"]),
    Route("/api/admin/telegram/clear", admin_api.h_admin_tg_clear, methods=["POST"]),
    Route("/api/admin/brain", admin_api.h_admin_brain_get, methods=["GET"]),
    Route("/api/admin/brain", admin_api.h_admin_brain_put, methods=["POST"]),
    Route("/api/admin/brain/append", admin_api.h_admin_brain_append, methods=["POST"]),
    Route("/api/admin/family/brain", admin_api.h_admin_family_brain_get, methods=["GET"]),
    Route("/api/admin/family/brain", admin_api.h_admin_family_brain_put, methods=["POST"]),
    Route("/api/admin/resume", admin_api.h_admin_resume, methods=["POST"]),
    Route("/api/admin/resume/reset", admin_api.h_admin_resume_reset, methods=["POST"]),
    Route("/api/admin/profile", admin_api.h_admin_profile, methods=["GET"]),
    Route("/api/admin/profile/yaml", admin_api.h_admin_profile_yaml, methods=["POST"]),
    Route("/api/admin/profile/draft", admin_api.h_admin_profile_draft, methods=["POST"]),
    Route("/api/admin/profile/apply", admin_api.h_admin_profile_apply, methods=["POST"]),
    Route("/api/admin/clear-cache", admin_api.h_admin_clear_cache, methods=["POST"]),
    Route("/api/admin/wipe-history", admin_api.h_admin_wipe_sara, methods=["POST"]),
    Route("/derja", page("derja/index.html")),
    Route("/api/derja/login", derja_api.h_derja_login, methods=["POST"]),
    Route("/api/derja/state", derja_api.h_derja_state, methods=["GET"]),
    Route("/api/derja/add", derja_api.h_derja_add, methods=["POST"]),
    Route("/api/derja/undo", derja_api.h_derja_undo, methods=["POST"]),
    Route("/api/derja/export", derja_api.h_derja_export, methods=["GET"]),
    Mount("/static", Assets(directory=str(settings.FRONTEND_DIR), check_dir=False), name="static"),
]

app = Starlette(
    routes=routes,
    lifespan=lifespan,
    middleware=[
        Middleware(Compress, minimum_size=1000),
        Middleware(SessionMiddleware, secret_key=settings.SECRET_KEY, session_cookie="kitsune",
                   https_only=settings.COOKIE_SECURE, same_site="strict", max_age=24 * 3600),
    ],
)
app = security_headers(app)
