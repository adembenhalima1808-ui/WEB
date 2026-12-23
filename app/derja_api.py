"""Derja labelling desk. Hidden at /derja and linked from nowhere on the public site. Only the passphrase opens it."""
import time

import anyio
from starlette.responses import JSONResponse, Response

from . import labeler, security, settings
from .security import clean_text
from .web import Ctx, api


@api(roles=None, limit=10, window=60)
def h_derja_login(ctx, body):
    secret = settings.LABELER_PASSPHRASE
    if not secret:
        return {"error": "This page is not available."}, 403
    time.sleep(0.4)
    if not security.safe_equal(clean_text(body.get("passphrase"), 200), secret):
        return {"error": "Wrong passphrase."}, 401
    ctx.login("labeler")
    return {"ok": True}


@api(roles=("labeler",), methods=("GET",))
def h_derja_state(ctx, body):
    rows = labeler.read_rows(settings.DERJA_XLSX)
    return {"count": len(rows), "options": labeler.intent_options(rows), "summary": labeler.summary(rows),
            "recent": rows[-10:][::-1]}


@api(roles=("labeler",), limit=60, window=60)
def h_derja_add(ctx, body):
    try:
        row = labeler.add_row(settings.DERJA_XLSX, body.get("text"), body.get("intent"))
    except labeler.DuplicateError as e:
        return {"error": str(e)}, 409
    except labeler.LabelerError as e:
        return {"error": str(e)}, 400
    return {"ok": True, "row": row}


@api(roles=("labeler",), limit=30, window=60)
def h_derja_undo(ctx, body):
    try:
        labeler.undo_last(settings.DERJA_XLSX, body.get("text"))
    except labeler.LabelerError as e:
        return {"error": str(e)}, 409
    return {"ok": True}


DERJA_EXPORTS = {
    "xlsx": (labeler.export_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "messages.xlsx"),
    "jsonl": (labeler.export_jsonl, "application/x-ndjson; charset=utf-8", "messages.jsonl"),
}


async def h_derja_export(request):
    if Ctx(request).role != "labeler":
        return JSONResponse({"error": "Authentication required"}, 401)
    fmt = DERJA_EXPORTS.get(request.query_params.get("format", "xlsx"))
    if not fmt:
        return JSONResponse({"error": "Unknown format"}, 400)
    build, media_type, filename = fmt
    data = await anyio.to_thread.run_sync(build, settings.DERJA_XLSX)
    return Response(data, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})
