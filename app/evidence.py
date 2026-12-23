"""Links an answer to the part of the page it is about, so visitors can check it.

Plain word matching, weighted by how rare a word is across the page's sections. No model call and no change to the
chat prompt: a name like "GoMyCode" or "Telegram" points at one section, a word like "project" at none."""
import math
import re
import unicodedata
from collections import Counter

NAMED = 5.0              # the answer says the section's name ("CY Tech", "GoMyCode")
MIN_SCORE = 4.5          # a named section, or at least two rare words together
KEEP = 0.45              # drop sections scoring under this share of the best one
LIMIT = 3
STOP = set("""the and for with that this from his her him was were are has have had can not but you your who what when where which
how why about into than then them they their there here also more most over such each any all its it's one two only just
adem ben halima kitsune agent student students engineering experience project projects skills work working worked built answer answers question questions recruiter notes email
build using used use based including include includes strong like well new first both between through during
les des une est dans pour avec sur par qui que son ses aux pas plus ont été il elle""".split())


def fold(text):
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def words(text):
    out = set()
    for w in re.findall(r"[a-z][a-z0-9+#*]*|\d[\d.,/%]*", fold(text)):
        w = w.rstrip(".,/")
        w = w[:-1] if len(w) > 4 and w.endswith("s") else w
        if (len(w) >= 3 or w in ("a*", "c#", "c1")) and w not in STOP:
            out.add(w)
    return out


class Matcher:
    """sections: [{"id", "label", "text"}], plus "named_only" (match only when the answer says the name) and "minor" (listed
    after the others)."""

    def __init__(self, sections):
        self.sections = [{**s, "words": words(s["label"] + " " + s["text"]), "name": self._name(s["label"])}
                         for s in sections]
        seen = Counter(w for s in self.sections for w in s["words"])
        self.weight = {w: math.log((len(self.sections) + 1) / c) for w, c in seen.items()}

    @staticmethod
    def _name(label):
        return re.compile(r"(?<!\w)" + re.escape(fold(label)) + r"(?!\w)")

    def match(self, answer, limit=LIMIT):
        said, plain = words(answer), fold(answer)
        scored = []
        for s in self.sections:
            named = bool(s["name"].search(plain))
            if s.get("named_only") and not named:
                continue
            score = sum(self.weight[w] for w in said & s["words"]) + (NAMED if named else 0)
            if score >= MIN_SCORE:
                scored.append((score, s))
        scored.sort(key=lambda x: -x[0])
        kept = [s for score, s in scored[:limit] if score >= KEEP * scored[0][0]]
        kept.sort(key=lambda s: bool(s.get("minor")))      # the page scrolls to the first one: a project beats a one-line skill
        return [{"id": s["id"], "label": s["label"]} for s in kept]
