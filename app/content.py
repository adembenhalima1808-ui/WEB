"""Turns the owner's plain-text settings (one item per line, fields split by "|") into page sections.

A line that does not parse is skipped, never fatal: a typo in the console must not take the public page down."""
import datetime
import re
import unicodedata

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_DATE = re.compile(r"(\d{4})(?:-(0[1-9]|1[0-2]))?")


def slug(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:48] or "item"


def _lines(text):
    return [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]


def quick_facts(text):
    out = []
    for line in _lines(text)[:6]:
        label, sep, value = line.partition(":")
        if sep and label.strip() and value.strip():
            out.append({"label": label.strip()[:30], "value": value.strip()[:120]})
    return out


def skills(text):
    """-> (skills with a proof, plain skill names)"""
    proven, plain = [], []
    for line in _lines(text)[:40]:
        name, _, proof = (p.strip() for p in line.partition("|"))
        if name and proof:
            proven.append({"id": "skill-" + slug(name), "name": name[:60], "proof": proof[:300]})
        elif name:
            plain.append(name[:60])
    return proven, plain


def _month(value, today, end):
    """Month index (year * 12 + month) and a label. A bare year covers all of it."""
    if value.lower() in ("now", "present", "today"):
        return today.year * 12 + today.month - 1, "now"
    m = _DATE.fullmatch(value)
    if not m:
        return None, ""
    year, month = int(m.group(1)), m.group(2)
    if month:
        return year * 12 + int(month) - 1, f"{MONTHS[int(month) - 1]} {year}"
    return year * 12 + (11 if end else 0), str(year)


def _span(line, today):
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 3 or not parts[2]:
        return None
    start, start_label = _month(parts[0], today, end=False)
    stop, stop_label = _month(parts[1], today, end=True)
    if start is None or stop is None or stop < start:
        return None
    parts += [""] * (5 - len(parts))
    return {"start": start, "stop": stop, "when": f"{start_label} to {stop_label}", "ongoing": stop_label == "now",
            "title": parts[2][:120], "place": parts[3][:120], "detail": parts[4][:500]}


def journey(experience, education, open_slot, today=None):
    """Work, studies and the open internship slot on one shared time axis.

    x and width are months from the start of the axis, ready to be used as SVG units."""
    today = today or datetime.date.today()
    slot = next(filter(None, (_span(ln, today) for ln in _lines(open_slot)[:1])), None)
    groups = []
    for key, title, text in (("work", "Work", experience), ("studies", "Studies", education)):
        rows = [r for r in (_span(ln, today) for ln in _lines(text)[:12]) if r]
        if rows:
            groups.append({"key": key, "title": title, "rows": rows})
    spans = [r for g in groups for r in g["rows"]]
    if not spans:
        return None
    first = min(r["start"] for r in spans) // 12
    # The axis stops at the end of the slot's year: anything running later is drawn to the edge.
    last = (slot["stop"] if slot else max(r["stop"] for r in spans)) // 12
    origin, months = first * 12, (last - first + 1) * 12
    for r in spans + ([slot] if slot else []):
        r["x"] = max(0, r["start"] - origin)
        r["width"] = max(1, min(r["stop"] + 1 - origin, months) - r["x"])
        r["id"] = slug(f"{r['place'].split(',')[0] or r['title']}")
    return {"groups": groups, "slot": slot, "months": months, "years": list(range(first, last + 1)),
            "today": min(max(today.year * 12 + today.month - 1 - origin, 0), months)}
