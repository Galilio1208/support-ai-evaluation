"""Bundle the audited holdout outputs into a local HTML page and an SVG figure."""
import csv
from html import escape
import json
import sqlite3

from evaluate import save_csv

from sources import ROOT, documents

OUT = ROOT / "output"


def table(name):
    with (OUT / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def review(rows):
    """Pair alternatives on the same case before comparing their error counts."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        db.execute("""create table decisions(
            model, policy, case_id, label, question, expected_id, route, outcome,
            candidate, strength, primary key(model, policy, case_id))""")
        db.executemany("""insert into decisions values(
            :model, :policy, :case_id, :label, :question, :expected_id, :route,
            :outcome, :candidate, :strength)""", rows)
        db.executescript((ROOT / "review.sql").read_text())
        total, bad = db.execute("""select count(*), sum(not same_input_and_match
            or (not added and locked_route <> permissive_route)) from pairs""").fetchone()
        if bad or total*2 != len(rows):
            raise ValueError("Policy alternatives are not paired")
        routing = [dict(r) for r in db.execute("select * from routing order by model, policy, label")]
        delta = [dict(r) for r in db.execute("select * from incremental order by model")]
        return routing, delta
    finally:
        db.close()


def bundle():
    docs = {r["doc_id"]: r for r in documents()}
    metrics = table("comparison.csv")
    rows = table("decisions.csv")
    cases = {}
    for r in rows:
        key = (r["model"], r["policy"], r["case_id"])
        if key in cases:
            raise ValueError("Duplicate case result")
        cases[key] = r
        if r["route"] == "answer":
            if docs[r["candidate"]]["url"] != r["citation"]:
                raise ValueError("The selected evidence URL differs from the source")
        elif r["citation"]:
            raise ValueError("A referral must withhold its citation")
    for m in metrics:
        sub = [r for (model, policy, _), r in cases.items() if (model, policy) == (m["model"], m["policy"])]
        if (len(sub) != int(m["cases"])
                or sum(r["route"] == "answer" for r in sub) != int(m["answered"])
                or sum(r["outcome"] == "correct" for r in sub) != int(m["correct"])):
            raise ValueError("Holdout metrics differ from the case log")
    routing, delta = review(rows)
    return {"routing": routing, "incremental": delta, "sources": docs, "metrics": metrics, "cases": rows, "cost": table("sensitivity.csv"),
            "assumptions": json.loads((ROOT / "protocol.json").read_text())["assumptions_usd"]}


def figure(metrics):
    colors = {"Correct source": "#11736A", "Wrong or unsafe": "#BB4D30", "Referred": "#D7E0E6"}
    sg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="390" viewBox="0 0 1000 390" role="img" aria-labelledby="title">',
          '<title id="title">Holdout outcomes per 78 cases by retrieval method and routing policy</title>',
          '<rect width="1000" height="390" rx="14" fill="#F5F7F8"/>',
          '<g font-family="DejaVu Sans, Arial, sans-serif">']

    def text(x, y, value, size=16, ink="#203A4A", bold=False, anchor="start"):
        sg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{ink}" '
                  f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(str(value))}</text>')

    def rect(x, y, width, height, color):
        sg.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{color}"/>')

    text(32, 42, "Which questions would get a reply?", 28, bold=True)
    text(32, 73, "78 held-out questions per policy   /   Synthetic tickets matched against 23 public CFPB excerpts", 16)
    for x, (name, color) in zip([33, 238, 452], colors.items()):
        rect(x, 103, 15, 15, color)
        text(x + 23, 117, name, 15)
    text(963, 117, "Correct / replies", 15, bold=True, anchor="end")
    for i, row in enumerate(sorted(metrics, key=lambda r: (r["policy"], r["model"]), reverse=False)):
        y = 143 + 49*i
        label = row["model"] + "  ·  " + ("locked" if row["policy"] == "locked" else "permissive")
        text(32, y+21, label, 16, bold=row["selected"] == "True")
        x = 245
        replies = int(row["answered"])
        for v, color in zip([int(row["correct"]), int(row["false_answers"]),
                             int(row["cases"])-replies], colors.values()):
            width = 7.2*v
            rect(round(x, 2), y, round(width, 2), 30, color)
            if width > 22:
                text(round(x+width/2, 2), y+21, v, 15,
                     "#203A4A" if color == colors["Referred"] else "#fff", True, "middle")
            x += width
        text(963, y+21, f"{row['correct']} / {replies}", 17, bold=True, anchor="end")
    text(32, 364, "The bold policy was chosen on development data. Referred cases include abstentions and escalations.", 14)
    (OUT / "comparison.svg").write_text("\n".join(sg + ["</g></svg>"]) + "\n", encoding="utf-8")


def build():
    payload = bundle()
    figure(payload["metrics"])
    for key in ("routing", "incremental"):
        save_csv(key + ".csv", payload[key])
    template = (ROOT / "template.html").read_text(encoding="utf-8")
    encoded = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    (ROOT / "dashboard.html").write_text(template.replace("__PAYLOAD__", encoded), encoding="utf-8")


if __name__ == "__main__":
    build()
