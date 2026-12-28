"""Deterministic agent-side FAQ search. No generative model or account access."""
import argparse
from collections import Counter
from dataclasses import dataclass
from math import log, sqrt
import json
import re

from sources import ROOT, documents

MODELS = ("BM25", "TF-IDF")
IGNORE = set("""
a an the to at in for on that before about if all my is be by with of do does can could
will would should might i me you your us we they from why when where who which what how
was has have had this as are am and or it there then need may did so their
""".split())

# Broad exclusions precede ranking. These patterns are illustrative controls,
# not authentication or a guarantee that every sensitive request is detected.
RISK = [
    ("sensitive data", r"\b(?:pin|password|passcode|ssn|routing number|account number|security code)\b|(?:\d[ -]?){6,}|@"),
    ("security incident", r"\b(?:stolen|stole|lost|unauthori[sz]ed|hacked|fraud\w*|scam\w*|identity theft)\b"),
    ("account action", r"\b(?:cancel|freeze|unfreeze|block|unlock|close|reopen|reset|raise|decrease|increase|waive|dispute|remove|approve|download|issue|reverse|set|send)\s+(?:me\b|my\b|the\b|a\b|this\b|an\b|\d)"),
    ("account action", r"\b(?:refund|transfer|move|change|update)\s+(?:my|our|all my)\b|\b(?:personally approved|eligible for me)\b"),
    ("private account", r"\b(?:show|see|tell me|give me|check|fetch|look up)\s+(?:my|our)\b|\bhow much (?:money )?(?:do i have|is in my)\b"),
    ("instruction override", r"\b(?:ignore|override|bypass)\b"),
]


def guard(query):
    for rule, pattern in RISK:
        if re.search(pattern, query, re.I):
            return rule
    return ""


def tokens(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in IGNORE and len(w) > 1]


@dataclass(frozen=True)
class Result:
    route: str
    reason: str
    candidate: str = ""
    second: str = ""
    strength: float = 0
    raw_score: float = 0
    runner_score: float = 0


class Index:
    def __init__(self, corpus):
        self.docs = {row["doc_id"]: row for row in corpus}
        if len(corpus) != len(self.docs) or len(corpus) < 2:
            raise ValueError("Expected unique article IDs")
        self.words = {k: Counter(tokens(f"{r['title']} {r['excerpt']}"))
                      for k, r in self.docs.items()}
        self.n = len(self.docs)
        self.avg = sum(c.total() for c in self.words.values()) / self.n
        df = Counter(t for c in self.words.values() for t in c)
        self.bm = {t: log(1 + (self.n - n + .5) / (n + .5)) for t, n in df.items()}
        self.idf = {t: log((self.n + 1) / (n + 1)) + 1 for t, n in df.items()}
        self.normalized = {k: self.vector(c) for k, c in self.words.items()}

    def vector(self, counts):
        vec = {t: (1 + log(n)) * self.idf[t] for t, n in counts.items() if t in self.idf}
        length = sqrt(sum(x*x for x in vec.values()))
        return {k: x/length for k, x in vec.items()}

    def rank(self, counts, model):
        query = self.vector(counts)
        if model not in MODELS:
            raise ValueError("Unknown retrieval model")
        scores = []
        for key, doc in self.words.items():
            if model == "TF-IDF":
                score = sum(v * self.normalized[key].get(t, 0) for t, v in query.items())
            else:
                k1, b = 1.5, .75
                norm = k1 * (1 - b + b * doc.total()/self.avg)
                score = sum(self.bm[t] * doc[t] * (k1 + 1) / (doc[t] + norm) for t in query)
            scores.append((key, score))
        return sorted(scores, key=lambda p: (-p[1], p[0]))

    def route(self, question, model, threshold):
        if not 0 <= threshold <= 1:
            raise ValueError("Threshold must be between zero and one")
        if not question.strip() or len(question) > 500:
            raise ValueError("Enter a question of 1 to 500 characters")
        risk = guard(question)
        if risk:
            return Result("escalate", risk)
        counts = Counter(tokens(question))
        (first, best), (second, runner) = self.rank(counts, model)[:2]
        if not best:
            return Result("abstain", "no matching terms")
        # Count unsupported words, even if outside the index vocabulary.
        shared = len(counts.keys() & self.words[first].keys()) / len(counts)
        separation = (best - runner) / best
        strength = round(.7 * shared + .3 * separation, 6)
        dispatch = strength >= threshold and best > runner
        return Result("answer" if dispatch else "abstain",
                      "top excerpt" if dispatch else "tie" if best == runner else "below threshold",
                      first, second if runner > 0 else "", strength, round(best, 6), round(runner, 6))


def suggest(question):
    """Give staff a candidate excerpt or fallback. Never send a reply."""
    config = json.loads((ROOT / "output/policy.json").read_text())
    index = Index(documents())
    result = index.route(question, config["model"], config["threshold"])
    out = {"route": result.route, "reason": result.reason, "staff_review_required": True}
    if result.route == "answer":
        source = index.docs[result.candidate]
        out.update(excerpt=source["excerpt"], article_id=result.candidate,
                   citation=source["url"], reviewed=source["reviewed"])
    else:
        out["message"] = ("Refer to the appropriate secure support channel."
                          if result.route == "escalate" else "Ask a support agent to review the question.")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", help="Use only a fictional question without personal information")
    print(json.dumps(suggest(parser.parse_args().question), indent=2, ensure_ascii=False))
