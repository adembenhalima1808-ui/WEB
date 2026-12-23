"""Server-rendered public pages. The whole profile is in the HTML, so it works for search engines, link previews and
visitors without JavaScript; the scripts only add the agent and the demos."""
import datetime
import hashlib
import json
import re

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup
from starlette.responses import HTMLResponse

from . import content, evidence, github, settings, testimonials
from .assets import asset
from .config_store import load_config

SITE = "https://adem.ben-halima.com"
FEATURED = 3             # projects on the homepage; every card is always at /projects
# Interactive figures that replace a card's cover image, by repo.
DEMOS = {"ilias-mrtd/projet--grouped": "traffic", "adembenhalima1808-ui/web": "answers",
         "adembenhalima1808-ui/customer-churn-segmentation": "segments"}

env = Environment(loader=FileSystemLoader(str(settings.ROOT / "app" / "templates")), autoescape=True,
                  trim_blocks=True, lstrip_blocks=True)
env.globals["asset"] = asset


def _month_year(iso):
    m = re.match(r"(\d{4})-(\d{2})", iso or "")
    return f"{content.MONTHS[int(m.group(2)) - 1]} {m.group(1)}" if m and 1 <= int(m.group(2)) <= 12 else ""


def projects(cfg, wait=False):
    if not cfg.get("projects_enabled", True):
        return []
    out, seen = [], set()
    for p in github.projects(cfg.get("github_url"), cfg.get("projects_repos"), cfg.get("projects_cards"), wait=wait):
        pid = "work-" + content.slug(p["title"])
        while pid in seen:
            pid += "-2"
        seen.add(pid)
        out.append({**p, "id": pid, "demo": DEMOS.get(p["repo"].lower(), ""), "updated": _month_year(p.get("pushed"))})
    return out


def people(cfg):
    if not cfg.get("testimonials_enabled", True):
        return []
    out = []
    for t in testimonials.current():
        first = re.split(r"(?<=[.!?])\s", t["text"].strip(), maxsplit=1)[0]
        out.append({**t, "id": "ref-" + content.slug(t["name"]), "lead": t.get("highlight") or first,
                    "paragraphs": [p.strip() for p in re.split(r"\n\s*\n", t["text"]) if p.strip()]})
    return out


def sections(cfg):
    """Everything on the page an answer can point at."""
    out = [{"id": p["id"], "label": p["title"], "text": " ".join(
        [p["tagline"], p["role"], *p["tech"], *(f"{x['value']} {x['label']}" for x in p["highlights"])])}
        for p in projects(cfg)[:FEATURED]]
    trip = content.journey(cfg["experience_lines"], cfg["education_lines"], cfg["open_slot"])
    for g in trip["groups"] if trip else []:
        out += [{"id": r["id"], "label": r["place"].split(",")[0] or r["title"],
                 "text": f"{r['title']} {r['place']} {r['detail']}"} for r in g["rows"]]
    if cfg.get("skills_enabled", True):
        out += [{"id": s["id"], "label": s["name"], "text": s["proof"], "minor": True} for s in content.skills(cfg["skills_list"])[0]]
    out += [{"id": t["id"], "label": t["name"], "text": t["title"], "named_only": True} for t in people(cfg)]
    facts = " ".join(f"{f['label']} {f['value']}" for f in content.quick_facts(cfg["quick_facts"]))
    out.append({"id": "facts", "label": "At a glance", "text": facts})
    return out


_matcher = {"key": None, "value": None}


def sources(answer):
    found = sections(load_config())
    key = hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()
    if _matcher["key"] != key:
        _matcher.update(key=key, value=evidence.Matcher(found))
    return _matcher["value"].match(answer)


_answers = {"mtime": None, "value": None}


def graded_answers():
    """The 50 graded questions from the published test report, for the agent's project figure."""
    file = settings.FRONTEND_DIR / "report" / "data.json"
    try:
        mtime = file.stat().st_mtime_ns
        if _answers["mtime"] != mtime:
            groups = {}
            for r in json.loads(file.read_text(encoding="utf-8"))["eval"]:
                grade = {1: "right", 0.5: "partly"}.get(r["judge"]["score"], "wrong")
                name = r["category"].split(":")[0]
                groups.setdefault(name, []).append({"id": r["id"], "question": r["question"], "grade": grade,
                                                     "reason": r["judge"]["reason"]})
            rows = sorted(groups.items(), key=lambda g: -len(g[1]))
            flat = [q for _, items in rows for q in items]
            # Shown first: the most instructive answer is one the agent did not fully get right.
            example = next((q for q in flat if q["grade"] != "right"), flat[0])
            verdict = {"right": "Correct", "partly": "Partly correct", "wrong": "Wrong"}[example["grade"]]
            _answers.update(mtime=mtime, value={
                "example": {**example, "verdict": verdict},
                "groups": [{"name": n, "questions": q} for n, q in rows], "total": len(flat),
                "right": sum(q["grade"] == "right" for q in flat), "partly": sum(q["grade"] == "partly" for q in flat),
                "wrong": sum(q["grade"] == "wrong" for q in flat)})
    except (OSError, ValueError, KeyError, IndexError):
        return None
    return _answers["value"]


def json_ld(cfg, facts):
    data = {"@context": "https://schema.org", "@type": "Person", "name": cfg["title"], "url": SITE + "/",
            "jobTitle": cfg["role_title"], "description": cfg["intro_text"], "email": "mailto:" + cfg["email"],
            "sameAs": [u for u in (cfg["linkedin_url"], cfg["github_url"]) if u],
            "affiliation": {"@type": "CollegeOrUniversity", "name": "CY Tech"},
            "knowsLanguage": [f["value"] for f in facts if f["label"].lower() == "languages"]}
    # "<" is the only character that could close the script element from inside a JSON string
    return Markup(json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))


def _html(template, status=200, **values):
    return HTMLResponse(env.get_template(template).render(**values), status, headers={"Cache-Control": "no-cache"})


def home():
    cfg = load_config()
    facts = content.quick_facts(cfg["quick_facts"])
    proven, plain = content.skills(cfg["skills_list"]) if cfg.get("skills_enabled", True) else ([], [])
    work = projects(cfg)
    return _html("home.html", cfg=cfg, site=SITE, facts=facts, work=work[:FEATURED], work_total=len(work),
                 journey=content.journey(cfg["experience_lines"], cfg["education_lines"], cfg["open_slot"]),
                 skills=proven, other_skills=plain, people=people(cfg), answers=graded_answers(),
                 json_ld=json_ld(cfg, facts), year=datetime.date.today().year)


def all_projects():
    cfg = load_config()
    return _html("projects.html", cfg=cfg, site=SITE, work=projects(cfg), answers=graded_answers(),
                 year=datetime.date.today().year)
