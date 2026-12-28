"""Optional local read-only replay service. Only published case IDs are accepted."""
import json

from fastapi import FastAPI, HTTPException

from evaluate import LOCK, PINNED, cases, digest
from retrieval import Index, suggest
from sources import ROOT, documents


def fixtures():
    lock = json.loads(LOCK.read_text())
    if (lock["files"] != {name: digest(name) for name in PINNED}
            or lock["policy"] != json.loads((ROOT / "output/policy.json").read_text())):
        raise RuntimeError("Benchmark or policy changed. Check the release lock.")
    return {row["case_id"]: row for row in cases("holdout", Index(documents()))}


CASES = fixtures()
app = FastAPI(title="Support evaluation replay", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/cases/{case_id}")
def replay(case_id: str):
    row = CASES.get(case_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Unknown benchmark case")
    # Score before comparing to the label. The ranker receives only the question.
    result = suggest(row["question"])
    correct = (result["article_id"] == row["expected_id"]) if result["route"] == "answer" else None
    return {"case_id": case_id, "question": row["question"], "proposal": result,
            "label": row["label"], "expected_id": row["expected_id"] or None,
            "answer_matches_reference": correct}
