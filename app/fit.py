"""Job-description fit check. The model lists requirements; the score cap and the final text are decided here."""
import json
import re

LEVELS = {"yes": "yes", "partly": "partly", "partial": "partly", "partially": "partly", "no": "no"}
CAPS = {0: 100, 1: 70}       # missing must-haves -> best possible score; two or more: 55

PROMPT = """Compare this candidate's resume and notes to the Job Description as a demanding hiring manager.
Answer ONLY with JSON in this exact shape:
{"requirements": [{"name": "short requirement", "must": true, "met": "yes | partly | no", "evidence": "the fact from the resume or notes that shows it, or an empty string"}],
 "score": 0, "strengths": ["", "", ""], "gaps": ["", ""]}
List every must-have of the job (at most 10 requirements in total, "must": false for nice-to-haves). "met" is "yes" only
when the resume or notes clearly show it. "score" is an integer out of 100. "strengths" are the 3 strongest alignments and
"gaps" the 2 most important gaps, starting with the most important missing must-have. Every text is one plain sentence at
most, without markdown."""


def cap(missing):
    return CAPS.get(missing, 55)


def cap_text(out):
    """Fallback for a free-text answer: models list the missing must-haves correctly but miscount them."""
    head = out.split("Fit Score", 1)[0]
    missing = len(re.findall(r"[–—:|-]\s*\**No\b", head))
    best = cap(missing)

    def fix(m):
        if int(m.group(2)) <= best:
            return m.group(0)
        return f"{m.group(1)}{best}/100 (capped: {missing} must-have requirement{'s' if missing > 1 else ''} not met)"
    return re.sub(r"(Fit Score:?\**:?\s*\**\s*)(\d{1,3})(?:\s*/\s*100)?[^\n]*", fix, out, count=1)


def _text(value, limit=240):
    return re.sub(r"\s+", " ", str(value or "")).replace("**", "").strip()[:limit]


def parse(raw):
    """Model output -> checked report, or None when it is not usable."""
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", str(raw).strip()).strip())
        rows = []
        for r in data["requirements"][:12]:
            met = LEVELS.get(_text(r.get("met"), 20).lower())
            if met and _text(r.get("name")):
                rows.append({"name": _text(r["name"], 120), "must": r.get("must") is not False, "met": met,
                             "evidence": _text(r.get("evidence")) if met != "no" else ""})
        said = max(0, min(100, int(data["score"])))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not rows:
        return None
    missing = sum(r["must"] and r["met"] == "no" for r in rows)
    listed = lambda key, n: [_text(x) for x in (data.get(key) if isinstance(data.get(key), list) else []) if _text(x)][:n]
    return {"requirements": rows, "score": min(said, cap(missing)), "missing": missing, "capped": said > cap(missing),
            "strengths": listed("strengths", 3), "gaps": listed("gaps", 2)}


def to_markdown(report):
    """The same report as text: for copying, for the chat's memory and for the owner's logs."""
    say = {"yes": "Yes", "partly": "Partly", "no": "No"}
    lines = [f"**Fit score: {report['score']}/100**" + (
        f" (capped: {report['missing']} must-have requirement{'s' if report['missing'] > 1 else ''} not met)"
        if report["capped"] else ""), ""]
    lines += [f"- {r['name']}{'' if r['must'] else ' (nice to have)'}: {say[r['met']]}"
              f"{'. ' + r['evidence'] if r['evidence'] else ''}" for r in report["requirements"]]
    for title, key in (("Strongest alignments", "strengths"), ("Gaps", "gaps")):
        if report[key]:
            lines += ["", f"**{title}**"] + [f"{i}. {t}" for i, t in enumerate(report[key], 1)]
    return "\n".join(lines)
