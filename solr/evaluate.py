"""Evaluate the retrieval setups using the manual judgments in solr/eval/judgments.csv.

By default only setups A, B, C and D are compared (lexical A/B, dense C, hybrid D), i.e. WITHOUT
the cross-encoder. Pick other setups with --setups, e.g. to add the cross-encoder later:
    python solr/evaluate.py --setups A,B,C,D,CROSS_ENCODER

Metrics (per query, then averaged over queries):
  P@5, P@10          relevant = grade >= 1 (lenient) and grade == 2 (strict)
  AP / MAP           same two definitions; R = number of relevant documents in the judged pool
  nDCG@10, nDCG@20   graded gain (0/1/2), ideal ranking taken from all judged documents of the query
  Precision-recall   11-point interpolated curve, averaged over queries

Only the top-N documents that each setup contributed to the pool carry a rank, so every metric is
computed on those top-N (usually 20). Documents without a grade count as not relevant (a warning
is printed): finish the judging before trusting the numbers.

Outputs go to solr/eval/results/: summary.md, summary.csv, per_query.csv, pr_curves_mean.png,
pr_curves_per_query.png.

Usage: python solr/evaluate.py [--setups A,B,C,D] [--csv path]
"""
import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
OUT_DIR = HERE / "eval" / "results"
RECALL_LEVELS = [i / 10 for i in range(11)]

parser = argparse.ArgumentParser()
parser.add_argument("--setups", default="A,B,C,D")
parser.add_argument("--csv", default=str(HERE / "eval" / "judgments.csv"))
args = parser.parse_args()
SETUPS = [s.strip().upper() for s in args.setups.split(",") if s.strip()]

with open(args.csv, newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    columns = reader.fieldnames
    rows = list(reader)

for s in SETUPS:
    if f"rank_{s}" not in columns:
        sys.exit(f"No column rank_{s} in {args.csv}. Available: "
                 + ", ".join(c[5:] for c in columns if c.startswith("rank_")))

by_query = defaultdict(list)
for r in rows:
    by_query[r["query_id"]].append(r)


def grade(row):
    value = (row.get("relevance") or "").strip()
    return int(value) if value in ("0", "1", "2") else 0


# warn about ungraded documents that appear in the selected setups
ungraded = defaultdict(int)
for r in rows:
    if not (r.get("relevance") or "").strip():
        if any((r.get(f"rank_{s}") or "").strip() for s in SETUPS):
            ungraded[r["query_id"]] += 1
for qid, n in sorted(ungraded.items()):
    print(f"WARNING: query {qid} has {n} ungraded documents (counted as not relevant)")


def ranked_grades(query_rows, setup):
    ranked = [(int(r[f"rank_{setup}"]), grade(r)) for r in query_rows if (r.get(f"rank_{setup}") or "").strip()]
    return [g for _, g in sorted(ranked)]


def precision_at(grades, k, threshold):
    top = grades[:k]
    return sum(1 for g in top if g >= threshold) / k


def average_precision(grades, total_relevant, threshold):
    if total_relevant == 0:
        return 0.0
    hits, total = 0, 0.0
    for i, g in enumerate(grades, 1):
        if g >= threshold:
            hits += 1
            total += hits / i
    return total / total_relevant


def dcg(grades, k):
    return sum(g / math.log2(i + 1) for i, g in enumerate(grades[:k], 1))


def ndcg(grades, ideal, k):
    best = dcg(ideal, k)
    return dcg(grades, k) / best if best > 0 else 0.0


def pr_curve(grades, total_relevant, threshold):
    """11-point interpolated precision at recall 0.0, 0.1, ..., 1.0."""
    points, hits = [], 0
    for i, g in enumerate(grades, 1):
        if g >= threshold:
            hits += 1
            points.append((hits / total_relevant, hits / i))
    curve = []
    for level in RECALL_LEVELS:
        candidates = [p for r, p in points if r >= level - 1e-9]
        curve.append(max(candidates) if candidates else 0.0)
    return curve


per_query = []          # list of dicts
curves = defaultdict(dict)  # curves[setup][qid] = list of 11 values (lenient)
skipped = []
for qid in sorted(by_query):
    q_rows = by_query[qid]
    all_grades = sorted((grade(r) for r in q_rows), reverse=True)
    relevant = sum(1 for g in all_grades if g >= 1)
    strict = sum(1 for g in all_grades if g >= 2)
    if relevant == 0:
        skipped.append(qid)
        continue
    for s in SETUPS:
        g = ranked_grades(q_rows, s)
        per_query.append({
            "query_id": qid, "setup": s, "retrieved": len(g),
            "P@5": precision_at(g, 5, 1), "P@10": precision_at(g, 10, 1),
            "P@5_strict": precision_at(g, 5, 2), "P@10_strict": precision_at(g, 10, 2),
            "AP": average_precision(g, relevant, 1),
            "AP_strict": average_precision(g, strict, 2),
            "nDCG@10": ndcg(g, all_grades, 10), "nDCG@20": ndcg(g, all_grades, 20),
        })
        curves[s][qid] = pr_curve(g, relevant, 1)
for qid in skipped:
    print(f"WARNING: query {qid} has no relevant document in the pool, skipped")
if not per_query:
    sys.exit("Nothing to evaluate: grade the documents in the relevance column first.")

METRICS = ["P@5", "P@10", "P@5_strict", "P@10_strict", "AP", "AP_strict", "nDCG@10", "nDCG@20"]
summary = {}
for s in SETUPS:
    rs = [r for r in per_query if r["setup"] == s]
    summary[s] = {m: sum(r[m] for r in rs) / len(rs) for m in METRICS}
    summary[s]["queries"] = len(rs)

OUT_DIR.mkdir(parents=True, exist_ok=True)

with (OUT_DIR / "per_query.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["query_id", "setup", "retrieved"] + METRICS)
    w.writeheader()
    for r in per_query:
        w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})

with (OUT_DIR / "summary.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["setup", "queries"] + ["P@5", "P@10", "P@5 strict", "P@10 strict", "MAP", "MAP strict", "nDCG@10", "nDCG@20"])
    for s in SETUPS:
        w.writerow([s, summary[s]["queries"]] + [round(summary[s][m], 4) for m in METRICS])

header = "| Setup | P@5 | P@10 | P@5 strict | P@10 strict | MAP | MAP strict | nDCG@10 | nDCG@20 |"
lines = [header, "|" + "---|" * 9]
for s in SETUPS:
    lines.append(f"| {s} | " + " | ".join(f"{summary[s][m]:.3f}" for m in METRICS) + " |")
table = "\n".join(lines)

qids = sorted({r["query_id"] for r in per_query})
ap_lines = ["| Query | " + " | ".join(SETUPS) + " |", "|" + "---|" * (len(SETUPS) + 1)]
for qid in qids:
    vals = {r["setup"]: r["AP"] for r in per_query if r["query_id"] == qid}
    best = max(vals.values())
    ap_lines.append(f"| {qid} | " + " | ".join(
        (f"**{vals[s]:.3f}**" if vals[s] == best else f"{vals[s]:.3f}") for s in SETUPS) + " |")
ap_table = "\n".join(ap_lines)

markdown = ("# Evaluation summary\n\nSetups: " + ", ".join(SETUPS) + f" | queries: {len(qids)}\n\n"
            "Lenient = grade >= 1, strict = grade 2. Mean over queries.\n\n" + table +
            "\n\n## Average precision per query (best in bold)\n\n" + ap_table + "\n")
(OUT_DIR / "summary.md").write_text(markdown, encoding="utf-8")
print(markdown)

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4.5))
    for s in SETUPS:
        mean = [sum(curves[s][q][i] for q in curves[s]) / len(curves[s]) for i in range(11)]
        ax.plot(RECALL_LEVELS, mean, marker="o", label=s)
    ax.set_xlabel("Recall"); ax.set_ylabel("Interpolated precision"); ax.set_ylim(0, 1.05)
    ax.set_title("Mean precision-recall curve"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(OUT_DIR / "pr_curves_mean.png", dpi=150); plt.close(fig)

    cols = min(3, len(qids)); n_rows = math.ceil(len(qids) / cols)
    fig, axes = plt.subplots(n_rows, cols, figsize=(5 * cols, 3.8 * n_rows), squeeze=False)
    for ax, qid in zip(axes.flat, qids):
        for s in SETUPS:
            ax.plot(RECALL_LEVELS, curves[s][qid], marker="o", markersize=3, label=s)
        ax.set_title(f"Query {qid}"); ax.set_ylim(0, 1.05); ax.grid(alpha=0.3)
        ax.set_xlabel("Recall"); ax.set_ylabel("Precision")
    for ax in list(axes.flat)[len(qids):]:
        ax.axis("off")
    axes.flat[0].legend()
    fig.tight_layout(); fig.savefig(OUT_DIR / "pr_curves_per_query.png", dpi=150); plt.close(fig)
    print(f"Plots and tables written to {OUT_DIR}")
except ImportError:
    print("matplotlib is not installed (python -m pip install matplotlib): tables written, plots skipped")