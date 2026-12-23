"""Public site: page rendering, content settings, streaming, evidence links, the fit check, caching and the demo simulation.
Shares the live test server of test_app.py."""
import datetime
import json
import re
import shutil
import subprocess
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import requests

from app import assets, config_store, content, evidence, fit, github, mistral, pages, rag, resume, security, settings, storage, web
from tests.test_app import ALERTS, BASE, REAL_CHAT, REAL_STREAM, admin_session, post

TODAY = datetime.date(2026, 10, 9)
FIT = {"requirements": [{"name": "Python", "must": True, "met": "yes", "evidence": "Backend written in Python."},
                        {"name": "AWS", "must": True, "met": "No", "evidence": "invented"},
                        {"name": "German", "must": False, "met": "no", "evidence": ""}],
       "score": 90, "strengths": ["A", "B", "C", "D"], "gaps": ["AWS"]}


def events(response):
    return [json.loads(line[6:]) for line in response.text.split("\n\n") if line.startswith("data: ")]


class ContentTests(unittest.TestCase):
    def test_journey_puts_everything_on_one_axis(self):
        j = content.journey("2026-01 | now | Tutor | Place, France | Detail\nnot a valid line\n2030 | 2020 | Backwards | X",
                            "2025-09 | 2028 | Degree | School", "2027-03 | 2027-08 | Internship", TODAY)
        self.assertEqual(j["years"], [2025, 2026, 2027])
        self.assertEqual(j["months"], 36)
        self.assertEqual((j["slot"]["x"], j["slot"]["width"]), (26, 6))
        tutor, degree = j["groups"][0]["rows"][0], j["groups"][1]["rows"][0]
        self.assertEqual(len(j["groups"][0]["rows"]), 1)                       # bad lines are skipped, not fatal
        self.assertEqual((tutor["x"], tutor["width"], tutor["when"]), (12, 10, "Jan 2026 to now"))
        self.assertEqual((degree["x"], degree["x"] + degree["width"]), (8, 36))   # runs past the axis: drawn to its edge

    def test_empty_settings_hide_sections(self):
        self.assertIsNone(content.journey("", "", ""))
        self.assertEqual(content.skills("\n \n"), ([], []))
        self.assertEqual(content.quick_facts("no separator\nLabel:\n: value"), [])

    def test_skills_need_a_proof_to_be_listed(self):
        proven, plain = content.skills("Python | The backend.\nDocker\nC# | Taught it")
        self.assertEqual([s["id"] for s in proven], ["skill-python", "skill-c"])
        self.assertEqual(plain, ["Docker"])


class EvidenceTests(unittest.TestCase):
    """The matcher, on the real page and the 50 recorded answers of the published test report."""

    @classmethod
    def setUpClass(cls):
        data = json.loads((settings.FRONTEND_DIR / "report" / "data.json").read_text(encoding="utf-8"))
        cls.replies = {r["id"]: r for r in data["eval"]}

    def found(self, answer):
        return [s["label"] for s in pages.sources(answer)]

    def test_answers_point_at_the_section_they_are_about(self):
        self.assertEqual(self.found("He mentored more than 100 students at GoMyCode.")[0], "GoMyCode")
        self.assertIn("Xi'an Jiaotong-Liverpool University", self.found("He is at Xi'an Jiaotong-Liverpool University until February."))
        self.assertEqual(self.found(self.replies["F14"]["reply"])[0], "Warehouse Robot Traffic Simulator")    # not a skill line
        self.assertIn("Sabrine Loussaief", self.found("Sabrine Loussaief managed him and recommends him."))

    def test_vague_answers_point_nowhere(self):
        for text in ("", "I can only answer questions about Adem.", "That is not in Adem's notes, please email him.",
                     "He is a strong student with good experience and many projects."):
            self.assertEqual(self.found(text), [], text)

    def test_recorded_refusals_and_traps_stay_unlinked(self):
        for qid in ("H01", "H02", "H03", "H04", "H05"):
            self.assertEqual(self.found(self.replies[qid]["reply"]), [], qid)

    def test_every_link_target_is_on_the_page(self):
        ids = set(re.findall(r'id="([^"]+)"', requests.get(BASE + "/").text))
        for r in self.replies.values():
            for s in pages.sources(r["reply"]):
                self.assertIn(s["id"], ids)

    def test_match_limit_and_order(self):
        m = evidence.Matcher([{"id": str(i), "label": f"Name{i}", "text": f"unique{i} word"} for i in range(6)])
        self.assertEqual([s["id"] for s in m.match("name1 unique1, name2, name3 and name4")][0], "1")
        self.assertLessEqual(len(m.match("name0 name1 name2 name3 name4")), 3)


class FitTests(unittest.TestCase):
    def setUp(self):
        security.limiter.hits.clear()

    def test_missing_must_haves_cap_the_score(self):
        r = fit.parse(json.dumps(FIT))
        self.assertEqual((r["score"], r["missing"], r["capped"]), (70, 1, True))        # the nice-to-have does not count
        self.assertEqual(r["requirements"][1]["evidence"], "")                          # no evidence for a "no"
        self.assertEqual(len(r["strengths"]), 3)
        self.assertIn("**Fit score: 70/100** (capped: 1 must-have requirement not met)", fit.to_markdown(r))
        two = dict(FIT, requirements=FIT["requirements"] + [{"name": "Go", "met": "no"}])
        self.assertEqual(fit.parse(json.dumps(two))["score"], 55)
        self.assertEqual(fit.parse(json.dumps(dict(FIT, score=40)))["score"], 40)       # a cap never raises a score

    def test_unusable_model_output_is_refused(self):
        for raw in ("", "sorry", "[]", "{}", '{"requirements": [], "score": 5}', '{"requirements": ["x"], "score": 5}',
                    '{"requirements": [{"name": "x", "met": "yes"}], "score": "high"}', "null"):
            self.assertIsNone(fit.parse(raw), raw)
        self.assertIsNotNone(fit.parse("```json\n" + json.dumps(FIT) + "\n```"))

    def test_endpoint_returns_the_report_with_evidence_links(self):
        with mock.patch.object(mistral, "chat", return_value=json.dumps(FIT)) as chat:
            r = post(requests.Session(), "/api/agent", {"action": "fit", "jd": "Python and AWS"}).json()
        self.assertTrue(chat.call_args.kwargs["json_mode"])
        self.assertEqual(r["report"]["score"], 70)
        self.assertIn("Fit score: 70/100", r["output"])

    def test_endpoint_survives_a_model_that_ignores_the_format(self):
        r = post(requests.Session(), "/api/agent", {"action": "fit", "jd": "Python"})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()["report"])


class StreamTests(unittest.TestCase):
    def setUp(self):
        security.limiter.hits.clear()

    def test_answer_arrives_in_pieces_then_sources(self):
        with mock.patch.object(mistral, "chat_stream", return_value=iter(["He taught at ", "GoMyCode", " in Tunisia."])):
            r = post(requests.Session(), "/api/chat/stream", {"message": "Where did he teach?"})
        self.assertTrue(r.headers["content-type"].startswith("text/event-stream"))
        self.assertNotIn("content-encoding", r.headers)                      # compression would hold the pieces back
        got = events(r)
        self.assertEqual([e["text"] for e in got[:-1]], ["He taught at ", "GoMyCode", " in Tunisia."])
        self.assertEqual(got[-1]["sources"][0]["label"], "GoMyCode")
        logs = admin_session().get(BASE + "/api/admin/overview").json()["chat_logs"]
        self.assertTrue(any(x["bot"] == "He taught at GoMyCode in Tunisia." for x in logs))

    def test_pieces_are_not_held_back(self):
        def slow(*a, **k):
            yield "first"
            time.sleep(1.2)
            yield "second"
        with mock.patch.object(mistral, "chat_stream", side_effect=slow):
            start = time.time()
            r = post(requests.Session(), "/api/chat/stream", {"message": "hi"}, stream=True)
            first = next(r.iter_content(chunk_size=None))
            self.assertLess(time.time() - start, 1.0)
            self.assertIn(b"first", first)
            r.close()

    def test_failure_before_and_during_the_answer(self):
        with mock.patch.object(mistral, "chat_stream", side_effect=mistral.MistralError("down")):
            self.assertEqual(post(requests.Session(), "/api/chat/stream", {"message": "hi"}).status_code, 502)

        def breaks(*a, **k):
            yield "Half an ans"
            raise mistral.MistralError("cut")
        with mock.patch.object(mistral, "chat_stream", side_effect=breaks):
            got = events(post(requests.Session(), "/api/chat/stream", {"message": "hi"}))
        self.assertEqual(got[0], {"text": "Half an ans"})
        self.assertIn("error", got[-1])

    def test_same_protections_as_the_plain_endpoint(self):
        s = requests.Session()
        self.assertEqual(post(s, "/api/chat/stream", {"message": " "}).status_code, 400)
        self.assertEqual(s.post(BASE + "/api/chat/stream", data="{}", headers={"Content-Type": "text/plain"}).status_code, 415)
        self.assertEqual(s.post(BASE + "/api/chat/stream", json={"message": "x"}, headers={"Origin": "https://evil.example"}).status_code, 403)
        security.limiter.hits.clear()
        codes = [post(s, p, {"message": "hi"}).status_code for p in ["/api/chat", "/api/chat/stream"] * 11]
        self.assertEqual((codes[:20], codes[-1]), ([200] * 20, 429))          # one shared limit, not two


class FakeMistral(BaseHTTPRequestHandler):
    """Speaks the documented wire format, so the client is tested without the real API."""
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeMistral.seen.append(body)
        prompt = body["messages"][-1]["content"]
        self.send_response(500 if prompt == "fail" else 200)
        self.end_headers()
        if prompt == "fail":
            return
        if not body.get("stream"):
            self.wfile.write(json.dumps({"choices": [{"message": {"content": " whole "}}]}).encode())
            return
        for piece in ({"role": "assistant", "content": ""}, {"content": "Bonj"}, {"content": "our\u2028é"}, {}):
            self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": piece}]}, ensure_ascii=False).encode() + b"\n\n")
        self.wfile.write(b"data: not json\n\n" if prompt == "garbage" else b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


class WireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeMistral)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.patch = mock.patch.object(settings, "MISTRAL_BASE", f"http://127.0.0.1:{cls.server.server_port}/v1")
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def test_stream_parsing(self):
        self.assertEqual(list(REAL_STREAM([{"role": "user", "content": "x"}])), ["Bonj", "our\u2028é"])
        self.assertTrue(FakeMistral.seen[-1]["stream"])

    def test_stream_errors(self):
        with self.assertRaises(mistral.MistralError):                        # refused before anything is sent to the visitor
            REAL_STREAM([{"role": "user", "content": "fail"}])
        with self.assertRaises(mistral.MistralError):
            list(REAL_STREAM([{"role": "user", "content": "garbage"}]))

    def test_json_mode(self):
        self.assertEqual(REAL_CHAT([{"role": "user", "content": "x"}], json_mode=True), "whole")
        self.assertEqual(FakeMistral.seen[-1]["response_format"], {"type": "json_object"})
        REAL_CHAT([{"role": "user", "content": "x"}])
        self.assertNotIn("response_format", FakeMistral.seen[-1])


class PageTests(unittest.TestCase):
    def setUp(self):
        security.limiter.hits.clear()

    def test_home_is_complete_without_javascript(self):
        html = requests.get(BASE + "/").text
        cfg = config_store.load_config()
        for text in (cfg["headline"], "GoMyCode", "Warehouse Robot Traffic Simulator", "Sabrine Loussaief", 'href="/api/cv"',
                     "mailto:" + cfg["email"], "application/ld+json"):
            self.assertIn(text, html)
        self.assertNotIn(" style=", html)                                     # blocked by the CSP
        self.assertEqual(html.count("<h1"), 1)
        ids = re.findall(r'\sid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        for target in re.findall(r'href="#([^"]+)"', html):
            self.assertIn(target, ids + ["fox"])
        json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))

    def test_owner_text_is_escaped(self):
        adm = admin_session()
        saved = adm.get(BASE + "/api/admin/config").json()
        evil = '</script><script>alert(1)</script>"'
        try:
            post(adm, "/api/admin/config", {"headline": evil, "intro_text": evil, "skills_list": f"{evil} | {evil}",
                                            "experience_lines": f"2024 | now | {evil} | {evil} | {evil}"})
            for path in ("/", "/projects"):
                self.assertNotIn("<script>alert(1)", requests.get(BASE + path).text)
        finally:
            post(adm, "/api/admin/config", {k: saved[k] for k in ("headline", "intro_text", "skills_list", "experience_lines")})

    def test_broken_or_empty_settings_do_not_break_the_page(self):
        adm = admin_session()
        saved = adm.get(BASE + "/api/admin/config").json()
        keys = ("skills_list", "experience_lines", "education_lines", "open_slot", "quick_facts")
        try:
            for value in ("", "|||\n2020-99 | x | y\n:::"):
                post(adm, "/api/admin/config", {k: value for k in keys})
                self.assertEqual(requests.get(BASE + "/").status_code, 200)
        finally:
            post(adm, "/api/admin/config", {k: saved[k] for k in keys})

    def test_incomplete_project_card_does_not_break_the_page(self):
        saved = config_store.load_config()["projects_cards"]
        config_store.set_value("projects_cards", [{"title": "Half a card"}, {"repo": "gone/away"}, "junk"])
        try:
            for path in ("/", "/projects"):
                r = requests.get(BASE + path)
                self.assertEqual(r.status_code, 200)
                self.assertIn("Half a card", r.text)
        finally:
            config_store.set_value("projects_cards", saved)

    def test_sections_can_be_switched_off(self):
        adm = admin_session()
        off = {"skills_enabled": False, "projects_enabled": False, "testimonials_enabled": False, "human_comm_enabled": False}
        try:
            post(adm, "/api/admin/config", off)
            html = requests.get(BASE + "/").text
            for gone in ('id="skills"', 'id="work"', "Sabrine Loussaief", 'data-comm="1"'):
                self.assertNotIn(gone, html)
            self.assertFalse(requests.get(BASE + "/api/skills").json()["enabled"])
            self.assertEqual(requests.get(BASE + "/projects").status_code, 200)
        finally:
            post(adm, "/api/admin/config", {k: True for k in off})

    def test_public_pages_do_not_link_to_the_labelling_desk(self):
        for path in ("/", "/projects", "/door"):
            self.assertNotIn("derja", requests.get(BASE + path).text.lower())

    def test_scripts_and_styles_carry_the_build_in_their_path(self):
        for path in ("/", "/projects", "/door", "/report", "/derja"):
            html = requests.get(BASE + path).text
            urls = re.findall(r'(?:src|href)="(/static/[^"]+\.(?:js|css))"', html)
            self.assertTrue(urls, path)
            for url in urls:
                self.assertTrue(url.startswith(f"/static/v-{assets.build_id()}/"), url)
                r = requests.get(BASE + url)
                self.assertEqual((r.status_code, "immutable" in r.headers["cache-control"]), (200, True), url)
        old = requests.get(BASE + "/static/v-0000000000/js/site.js")          # a tab left open across a deploy
        self.assertEqual((old.status_code, old.headers["cache-control"]), (200, "no-cache"))
        self.assertEqual(requests.get(BASE + "/static/js/util.js").headers["cache-control"], "no-cache")
        self.assertEqual(requests.get(BASE + "/static/v-0000000000/../../app/main.py").status_code, 404)

    def test_no_third_party_requests(self):
        for path in ("/", "/projects", "/door", "/report", "/derja"):
            r = requests.get(BASE + path)
            self.assertEqual(re.findall(r'<(?:script|link|img|iframe)[^>]+(?:src|href)="(?:https?:)?//(?!adem\.ben-halima\.com)[^"]+', r.text), [], path)
            self.assertNotIn("http", r.headers["content-security-policy"])

    def test_door_shows_only_what_was_opened(self):
        s = requests.Session()
        self.assertEqual(s.get(BASE + "/api/door").json(), {"stage": None})
        post(s, "/api/gate", {"text": settings.ADMIN_TRIGGER})
        self.assertEqual(s.get(BASE + "/api/door").json(), {"stage": "admin"})
        self.assertIsNone(s.get(BASE + "/api/auth/me").json()["role"])
        post(s, "/api/gate", {"text": "Acme"})
        self.assertEqual(s.get(BASE + "/api/door").json(), {"stage": None})
        self.assertEqual(requests.get(BASE + "/door").headers["x-robots-tag"], "noindex")

    def test_maintenance_replaces_the_page_but_stays_indexable(self):
        adm = admin_session()
        post(adm, "/api/admin/config", {"maintenance_mode": True})
        try:
            r = requests.get(BASE + "/")
            self.assertNotIn('id="headline"', r.text)
            self.assertNotIn("noindex", r.text + str(r.headers))
            self.assertEqual(post(requests.Session(), "/api/chat/stream", {"message": "hi"}).status_code, 503)
        finally:
            post(adm, "/api/admin/config", {"maintenance_mode": False})

    def test_visits_are_counted_once_and_only_companies_page_the_owner(self):
        count = lambda: storage.read_json("analytics.json", {}).get("total_visits", 0)
        s, before = requests.Session(), count()
        ALERTS.clear()
        for _ in range(3):
            post(s, "/api/visit")
        self.assertEqual(count(), before + 1)
        self.assertEqual(ALERTS, [])
        post(s, "/api/gate", {"text": "Acme"})
        self.assertTrue(any("Acme" in a for a in ALERTS))
        self.assertEqual(post(s, "/api/visit").json(), {"company": "Acme"})


class ServiceTests(unittest.TestCase):
    def test_skills_are_only_ever_reordered(self):
        skills = [("Python", "a"), ("Java", "b"), ("SQL", "c")]
        resume.clear_cache()
        with mock.patch.object(mistral, "chat", return_value='{"order": ["SQL", "Rust", "SQL", "Python"]}'):
            self.assertEqual(resume.rank_skills(skills, "Acme"), ["SQL", "Python", "Java"])
        for bad in ("nope", "{}", '{"order": []}', '{"order": 3}'):
            resume.clear_cache()
            with mock.patch.object(mistral, "chat", return_value=bad):
                self.assertIsNone(resume.rank_skills(skills, "Acme"))
        self.assertIsNone(resume.rank_skills(skills, ""))

    def test_saving_one_setting_keeps_the_others(self):
        config_store.save_config({**config_store.load_config(), "title": "Fresh"})
        try:
            config_store.set_value("telegram_last_update_id", 42)
            cfg = config_store.load_config()
            self.assertEqual((cfg["title"], cfg["telegram_last_update_id"]), ("Fresh", 42))
        finally:
            config_store.set_value("title", "Adem Ben Halima")

    def test_visitor_address_cannot_be_faked_behind_cloudflare(self):
        request = mock.Mock(headers={"cf-connecting-ip": "203.0.113.7", "x-forwarded-for": "1.1.1.1, 2.2.2.2"})
        request.client.host = "10.0.0.1"
        with mock.patch.object(settings, "TRUST_PROXY", True):
            self.assertEqual(web.client_ip(request), "203.0.113.7")
            request.headers.pop("cf-connecting-ip")
            self.assertEqual(web.client_ip(request), "1.1.1.1")
        with mock.patch.object(settings, "TRUST_PROXY", False):
            self.assertEqual(web.client_ip(request), "10.0.0.1")

    def test_failed_embeddings_are_retried_later(self):
        rag.clear_cache()
        with mock.patch.object(rag, "read_json", return_value={}), mock.patch.object(rag, "write_json"):
            with mock.patch.object(mistral, "embed", side_effect=mistral.MistralError("down")) as embed:
                self.assertIsNone(rag._load_index()["vectors"])
                rag._load_index()
                self.assertEqual(embed.call_count, 1)                         # not on every question
            rag._index["retry"] = 0
            self.assertTrue(rag._load_index()["vectors"])
        rag.clear_cache()

    def test_page_does_not_wait_for_github(self):
        github.clear_cache()
        release = threading.Event()
        with mock.patch.object(github, "fetch_repo", side_effect=lambda name: release.wait(5) and None):
            start = time.time()
            self.assertEqual(requests.get(BASE + "/").status_code, 200)
            self.assertLess(time.time() - start, 2)
            release.set()
        github.clear_cache()

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_congestion_routing_beats_the_shortest_path(self):
        """The project card says so, so it has to hold, and not only for the seed shown on the page."""
        sim = (settings.FRONTEND_DIR / "js" / "traffic-sim.js").as_uri()
        js = f"import {{compare}} from {json.dumps(sim)}; console.log(JSON.stringify([7, 1, 2, 3].map(seed => compare({{seed}}))))"
        out = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        for r in json.loads(out.stdout):
            self.assertLess(r["aware"]["wait"], r["shortest"]["wait"] * 0.7)


if __name__ == "__main__":
    unittest.main()
