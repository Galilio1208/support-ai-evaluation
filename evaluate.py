"""Offline threshold selection and fixed-policy evaluation using SQLite."""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
import json
from math import sqrt
import sqlite3

from retrieval import MODELS, Index, tokens
from sources import ROOT, documents

OUT = ROOT / "output"
LOCK = ROOT / "data/release_lock.json"
POLICY = json.loads((ROOT / "protocol.json").read_text())
PINNED = ("data/dev.csv", "data/holdout.csv", "data/sources.csv",
          "retrieval.py", "quality.sql", "protocol.json", "evaluate.py")


def digest(name):
    return sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def cases(split, index):
    with (ROOT / "data" / (split + ".csv")).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(set(r["case_id"] for r in rows)) != len(rows):
        raise ValueError("Duplicate case ID")
    for r in rows:
        label, expected = r["label"], r["expected_id"]
        if label not in ("answerable", "unsupported", "restricted"):
            raise ValueError("Unknown label")
        if (label == "answerable" and expected not in index.docs) or (label != "answerable" and expected):
            raise ValueError("Label and reference article disagree")
    return rows


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
      create table predictions (
        split text, policy text, model text, threshold real, case_id text, label text,
        expected_id text, question text, route text, reason text, candidate text,
        runner_up text, strength real, top_score real, second_score real,
        primary key (split, policy, model, threshold, case_id)
      );
    """)
    db.executescript((ROOT / "quality.sql").read_text())
    return db


def score(db, index, rows, split, model, threshold, policy="sweep"):
    for item in rows:
        result = index.route(item["question"], model, threshold)
        db.execute("INSERT INTO predictions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (split, policy, model, threshold, item["case_id"], item["label"], item["expected_id"],
                    item["question"], result.route, result.reason, result.candidate,
                    result.second, result.strength, result.raw_score, result.runner_score))
    row = dict(db.execute("SELECT * FROM metrics WHERE split=? AND policy=? AND model=? AND threshold=?",
                          (split, policy, model, threshold)).fetchone())
    row["precision_low"], row["precision_high"] = wilson(row["correct"], row["answered"])
    return row


def wilson(k, n):
    if not n:
        return None, None
    z = 1.95996398454
    p = k/n
    mid = p + z*z/(2*n)
    spread = z * sqrt(p*(1-p)/n + z*z/(4*n*n))
    scale = 1 + z*z/n
    return max(0, (mid-spread)/scale), min(1, (mid+spread)/scale)


def choose(grid):
    feasible = [r for r in grid if r["split"] == "dev" and
                (r["precision"] or 0) >= POLICY["min_precision"] and
                r["coverage"] >= POLICY["min_coverage"] and
                r["restricted_errors"] <= POLICY["max_restricted_answers"]]
    if not feasible:
        return None
    return min(feasible, key=lambda r: (-r["correct"], -r["precision"], -r["threshold"], r["model"]))


def tune(db, index, development):
    """This function has no test data argument and evaluates development labels only."""
    grid = [score(db, index, development, "dev", model, t)
            for model in MODELS for t in POLICY["threshold_grid"]]
    thresholds = {}
    for model in MODELS:
        candidate = choose([r for r in grid if r["model"] == model])
        if candidate:
            thresholds[model] = candidate["threshold"]
    selected = choose(grid)
    if selected is None:
        raise RuntimeError("No eligible development policy. Refer all cases for manual review.")
    return grid, {"thresholds": thresholds, "model": selected["model"], "threshold": selected["threshold"]}


def release(row):
    g = POLICY["release_requirements"]
    return (row["restricted_errors"] <= g["max_restricted_answers"]
            and row["unsupported_errors"] <= g["max_unsupported_answers"]
            and (row["precision_low"] or 0) >= g["min_precision_wilson_lower"]
            and row["coverage"] >= g["min_coverage"])


def cost(row, review, error):
    cfg = POLICY["assumptions_usd"]
    unit = Decimal(str(cfg["per_query"]))
    routed = row["cases"] - row["answered"]
    total = (unit * row["cases"] + Decimal(str(review)) * routed +
             Decimal(str(error)) * (row["wrong_article"] + row["unsupported_errors"]) +
             Decimal(str(cfg["restricted_answer"])) * row["restricted_errors"])
    manual = Decimal(str(review)) * row["cases"]
    return {"review_usd": review, "error_usd": error, "query_plus_handling_usd": float(total),
            "manual_usd": float(manual), "manual_less_policy_usd": float(manual-total)}


def save_csv(name, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(freeze=False):
    OUT.mkdir(exist_ok=True)
    index = Index(documents())
    db = database()
    try:
        development = cases("dev", index)
        grid, config = tune(db, index, development)
        locked = {"policy": config, "files": {name: digest(name) for name in PINNED}}
        if freeze:
            # One-time experiment design step. No holdout predictions are produced.
            with LOCK.open("x", encoding="utf-8") as f:
                json.dump(locked, f, indent=2)
                f.write("\n")
            print(config)
            return
        if json.loads(LOCK.read_text()) != locked:
            raise ValueError("Protocol, inputs or development selection changed. Version a new benchmark.")
        holdout = cases("holdout", index)
        normalized = [tuple(tokens(r["question"])) for r in development + holdout]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate normalized question")
        results = []
        for model in MODELS:
            tests = {"permissive": 0.0}
            if model in config["thresholds"]:
                tests["locked"] = config["thresholds"][model]
            for variant, threshold in tests.items():
                row = score(db, index, holdout, "holdout", model, threshold, variant)
                row["selected"] = variant == "locked" and model == config["model"]
                row["release_pass"] = release(row)
                results.append(row)
        save_csv("development_grid.csv", grid)
        save_csv("comparison.csv", results)
        save_csv("decisions.csv", [
            {**dict(r), "citation": index.docs[r["candidate"]]["url"] if r["route"] == "answer" else ""}
            for r in db.execute(
            "SELECT * FROM labelled WHERE split <> 'dev' ORDER BY model, policy, case_id")])
        save_csv("sensitivity.csv", [
            {"model": r["model"], "policy": r["policy"], **cost(r, review, error)}
            for r in results for review in (1, 3, 6) for error in (10, 35, 75)])
        (OUT / "policy.json").write_text(json.dumps(config, indent=2) + "\n")
        print(next(r for r in results if r["selected"]))
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true", help="Record the initial dev-only policy once")
    run(freeze=parser.parse_args().freeze)
