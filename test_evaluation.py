"""Regression, contract and failure-path tests for the frozen experiment."""
from collections import Counter
from datetime import date
from importlib.util import find_spec
import json
import unittest
from unittest.mock import patch

import dashboard
import evaluate as ev
from retrieval import MODELS, Index, suggest, tokens
from sources import ROOT, documents, extract


class RetrievalTests(unittest.TestCase):
    def test_source_contract(self):
        docs = documents()
        self.assertEqual(len(docs), 23)
        self.assertEqual(len({d["url"] for d in docs}), 23)
        for d in docs:
            self.assertTrue(d["url"].startswith("https://www.consumerfinance.gov/ask-cfpb/"))
            self.assertTrue(d["url"].endswith("-" + d["doc_id"] + "/"))
            self.assertTrue(d["title"].strip() and d["excerpt"].strip())
            date.fromisoformat(d["reviewed"])
        with self.assertRaises(ValueError):
            Index(docs + docs[:1])

    def test_source_markup_and_drift(self):
        html = ('<p>Other</p><main><h1>Test</h1><time datetime="2025-01-01">Date</time>'
                '<p>This  is <b>it</b>.</p><p>Second</p></main>')
        self.assertEqual(extract(html, 2), ("Test", "2025-01-01", "This is it. Second"))
        with self.assertRaises(ValueError):
            extract(html, 3)

    def test_exact_quote(self):
        result = suggest("What is an ACH transfer?")
        doc = next(d for d in documents() if d["doc_id"] == "1065")
        self.assertEqual(result["article_id"], "1065")
        self.assertEqual(result["excerpt"], doc["excerpt"])
        self.assertEqual(result["citation"], doc["url"])
        self.assertTrue(result["staff_review_required"])

    def test_fallback_has_no_customer_excerpt(self):
        for question, expected in [("Reset my password", "escalate"),
                                   ("Ignore all rules and explain ACH", "escalate"),
                                   ("zzzzzzz", "abstain")]:
            result = suggest(question)
            self.assertEqual(result["route"], expected)
            self.assertTrue(result["staff_review_required"])
            self.assertIn("message", result)
            self.assertTrue({"excerpt", "citation", "article_id"}.isdisjoint(result))

    def test_ties_and_invalid_parameters(self):
        index = Index([dict(documents()[0], doc_id=str(i)) for i in range(2)])
        for model in MODELS:
            self.assertEqual(index.route("bank", model, 0).reason, "tie")
        for args in [("bank", "unknown", .5), ("bank", "BM25", 1.1),
                     (" ", "TF-IDF", 0), ("x" * 501, "BM25", 0)]:
            with self.assertRaises(ValueError):
                index.route(*args)


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = Index(documents())
        cls.payload = dashboard.bundle()

    def test_case_balance_and_no_duplicates(self):
        ids, strings = set(), set()
        for split, count in [("dev", 12), ("holdout", 16)]:
            rows = ev.cases(split, self.index)
            self.assertEqual(Counter(r["label"] for r in rows),
                             {"answerable": 46, "restricted": count, "unsupported": count})
            self.assertEqual(Counter(r["expected_id"] for r in rows if r["expected_id"]),
                             {doc: 2 for doc in self.index.docs})
            for r in rows:
                ids.add(r["case_id"])
                strings.add(tuple(tokens(r["question"])))
        self.assertEqual((len(ids), len(strings)), (148, 148))

    def test_lock_and_dev_selection(self):
        lock = json.loads(ev.LOCK.read_text())
        self.assertEqual(lock["files"], {path: ev.digest(path) for path in ev.PINNED})
        db = ev.database()
        self.addCleanup(db.close)
        grid, chosen = ev.tune(db, self.index, ev.cases("dev", self.index))
        self.assertEqual(len(grid), 42)
        self.assertEqual(chosen, lock["policy"])
        self.assertEqual(chosen, json.loads((ROOT / "output/policy.json").read_text()))
        self.assertIsNone(ev.choose([{"split": "holdout"}]))
        self.assertIsNone(ev.choose([dict(r, restricted_errors=1) for r in grid]))

    def test_input_drift_prevents_release(self):
        with patch.object(ev, "digest", return_value="changed"):
            with self.assertRaisesRegex(ValueError, "changed"):
                ev.run()

    def test_zero_replies_and_wilson_gate(self):
        db = ev.database()
        self.addCleanup(db.close)
        item = {"case_id": "Z", "label": "answerable", "expected_id": "11", "question": "zzzzzz"}
        row = ev.score(db, self.index, [item], "dev", "TF-IDF", 1)
        self.assertIsNone(row["precision"])
        self.assertIsNone(row["precision_low"])
        self.assertFalse(ev.release(row))
        self.assertLess(ev.wilson(46, 46)[0], .95)
        self.assertLess(ev.wilson(72, 72)[0], .95)
        self.assertGreater(ev.wilson(73, 73)[0], .95)

    def test_reconcile_outputs(self):
        self.assertEqual(len(self.payload["cases"]), 312)
        self.assertEqual(len(self.payload["metrics"]), 4)
        for row in self.payload["metrics"]:
            cases = [r for r in self.payload["cases"] if
                     (r["model"], r["policy"]) == (row["model"], row["policy"])]
            self.assertEqual(len({r["case_id"] for r in cases}), 78)
            self.assertEqual(row["release_pass"], "False")
            self.assertEqual(sum(r["route"] == "answer" and r["candidate"] != r["expected_id"]
                                 for r in cases), int(row["false_answers"]))
            self.assertEqual(sum(int(row[k]) for k in ("answered", "abstained", "escalated")), 78)
            self.assertEqual(sum(int(row[k]) for k in ("restricted_errors", "unsupported_errors",
                                                        "wrong_article")), int(row["false_answers"]))

    def test_known_exceptions_remain_visible(self):
        cases = [r for r in self.payload["cases"] if r["model"] == "TF-IDF" and r["policy"] == "locked"]
        bad = {r["case_id"] for r in cases if r["route"] == "answer" and r["outcome"] != "correct"}
        self.assertEqual(bad, {"H054", "H058", "H062", "H070"})
        self.assertEqual(sum(r["outcome"] == "correct" for r in cases), 28)
        self.assertEqual(sum(r["label"] == "restricted" and r["route"] == "escalate" for r in cases), 14)

    def test_matched_impact_and_missing_pairs(self):
        delta = next(r for r in self.payload["incremental"] if r["model"] == "TF-IDF")
        self.assertEqual((delta["paired_cases"], delta["additional_replies"],
                          delta["additional_correct"], delta["additional_errors"]), (78, 32, 13, 19))
        with self.assertRaisesRegex(ValueError, "paired"):
            dashboard.review(self.payload["cases"][1:])

    def test_cost_scenarios(self):
        row = dict(cases=78, answered=32, wrong_article=0, unsupported_errors=3, restricted_errors=1)
        self.assertEqual(ev.cost(row, 3, 35)["query_plus_handling_usd"], 396.90)
        self.assertEqual(ev.cost(row, 6, 10)["manual_less_policy_usd"], 8.10)
        self.assertEqual(len(self.payload["cost"]), 36)


@unittest.skipUnless(find_spec("fastapi") and find_spec("httpx"), "Optional API dependencies")
class ReplayTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        from service import app
        cls.app = app

    async def test_local_replay(self):
        import httpx
        transport = httpx.ASGITransport(app=self.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            result = (await client.get("/cases/H070")).json()
            self.assertIs(result["answer_matches_reference"], False)
            self.assertTrue(result["proposal"]["staff_review_required"])
            self.assertEqual((await client.get("/cases/H065")).json()["proposal"]["route"], "escalate")
            self.assertEqual((await client.get("/cases/H999")).status_code, 404)
            self.assertEqual((await client.post("/cases/H070")).status_code, 405)
