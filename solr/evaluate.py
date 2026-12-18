"""Evaluate retrieval setups with the manual judgments in solr/eval/judgments.csv.

Metrics (per query, then averaged over queries), computed on the top-N documents each setup
contributed to the judged pool (usually N = 20):
  P@5, P@10, P@20, AP/MAP, MRR, mean 11-point interpolated precision   (relevant = grade >= 1)
  strict P@10 / MAP (grade == 2) and nDCG@10 / nDCG@20 are added when the file has graded judgments.
Recall is measured relative to the judged pool (R = relevant documents of the query in the pool).
Documents without a grade count as NOT relevant (a warning is printed).

Usage:
  python solr/evaluate.py --setups B,SEMANTIC,E        # any rank_<NAME> columns of the CSV
  python solr/evaluate.py --setups B,C,E --csv path/to/judgments.csv

Outputs (solr/eval/results/): summary.md, summary.csv, per_query.csv, tables.tex (paper-style
LaTeX tables), pr_curves_mean.png, pr_curves_per_query.png.
"""
import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent
OUT_DIR = HERE / "eval" / "results"
LEVELS = [i / 10 for i in range(11)]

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
        sys.exit(f"No column rank_{s}. Available: " + ", ".join(c[5:] for c in columns if c.startswith("rank_")))

by_query = defaultdict(list)
for r in rows:
    by_query[r["query_id"]].append(r)


def grade(row):
    v = (row.get("relevance") or "").strip()
    return int(v) if v in ("0", "1", "2") else 0


GRADED = any(grade(r) == 2 for r in rows)

for qid in sorted(by_query):
    n = sum(1 for r in by_query[qid]
            if not (r.get("relevance") or "").strip()
            and any((r.get(f"rank_{s}") or "").strip() for s in SETUPS))
    if n:
        print(f"WARNING: query {qid} has {n} ungraded documents (counted as not relevant)")


def ranked(q_rows, s):
    got = [(int(r[f"rank_{s}"]), grade(r)) for r in q_rows if (r.get(f"rank_{s}") or "").strip()]
    return [g for _, g in sorted(got)]


def p_at(g, k, t=1):
    return sum(1 for x in g[:k] if x >= t) / k


def ap(g, total, t=1):
    hits, acc = 0, 0.0
    for i, x in enumerate(g, 1):
        if x >= t:
            hits += 1
            acc += hits / i
    return acc / total if total else 0.0


def mrr(g):
    for i, x in enumerate(g, 1):
        if x >= 1:
            return 1.0 / i
    return 0.0


def dcg(g, k):
    return sum(x / math.log2(i + 1) for i, x in enumerate(g[:k], 1))


def ndcg(g, ideal, k):
    best = dcg(ideal, k)
    return dcg(g, k) / best if best else 0.0


def curve(g, total):
    pts, hits = [], 0
    for i, x in enumerate(g, 1):
        if x >= 1:
            hits += 1
            pts.append((hits / total, hits / i))
    return [max([p for r, p in pts if r >= lv - 1e-9], default=0.0) for lv in LEVELS]


per_query, curves, skipped = [], defaultdict(dict), []
for qid in sorted(by_query):
    q = by_query[qid]
    allg = sorted((grade(r) for r in q), reverse=True)
    rel, strict = sum(1 for x in allg if x >= 1), sum(1 for x in allg if x >= 2)
    if rel == 0:
        skipped.append(qid)
        continue
    for s in SETUPS:
        g = ranked(q, s)
        c = curve(g, rel)
        curves[s][qid] = c
        per_query.append({
            "query_id": qid, "setup": s, "retrieved": len(g),
            "P@5": p_at(g, 5), "P@10": p_at(g, 10), "P@20": p_at(g, 20),
            "AP": ap(g, rel), "MRR": mrr(g), "11pt": sum(c) / len(c),
            "P@10_strict": p_at(g, 10, 2), "AP_strict": ap(g, strict, 2) if strict else 0.0,
            "nDCG@10": ndcg(g, allg, 10), "nDCG@20": ndcg(g, allg, 20),
        })
for qid in skipped:
    print(f"WARNING: query {qid} has no relevant document in the pool, skipped")
if not per_query:
    sys.exit("Nothing to evaluate: fill the relevance column first.")

METRICS = ["P@5", "P@10", "P@20", "AP", "MRR", "11pt", "P@10_strict", "AP_strict", "nDCG@10", "nDCG@20"]
summary = {s: {m: sum(r[m] for r in per_query if r["setup"] == s) / len(curves[s]) for m in METRICS} for s in SETUPS}
qids = sorted({r["query_id"] for r in per_query})
OUT_DIR.mkdir(parents=True, exist_ok=True)

with (OUT_DIR / "per_query.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["query_id", "setup", "retrieved"] + METRICS)
    w.writeheader()
    for r in per_query:
        w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
with (OUT_DIR / "summary.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["setup"] + METRICS)
    for s in SETUPS:
        w.writerow([s] + [round(summary[s][m], 4) for m in METRICS])

main_cols = [("P@5", "P@5"), ("P@10", "P@10"), ("P@20", "P@20"), ("AP", "MAP"), ("MRR", "MRR"), ("11pt", "11-pt")]
extra_cols = [("P@10_strict", "P@10 strict"), ("AP_strict", "MAP strict"), ("nDCG@10", "nDCG@10"), ("nDCG@20", "nDCG@20")] if GRADED else []
cols = main_cols + extra_cols
md = ["| Setup | " + " | ".join(h for _, h in cols) + " |", "|" + "---|" * (len(cols) + 1)]
for s in SETUPS:
    md.append(f"| {s} | " + " | ".join(f"{summary[s][m]:.3f}" for m, _ in cols) + " |")
ap_md = ["| Query | " + " | ".join(SETUPS) + " |", "|" + "---|" * (len(SETUPS) + 1)]
for qid in qids:
    v = {r["setup"]: r["AP"] for r in per_query if r["query_id"] == qid}
    top = max(v.values())
    ap_md.append(f"| {qid} | " + " | ".join(f"**{v[s]:.3f}**" if v[s] == top else f"{v[s]:.3f}" for s in SETUPS) + " |")
text = (f"# Evaluation summary\n\nSetups: {', '.join(SETUPS)} | queries: {len(qids)}\n\n"
        "Relevant = grade >= 1. Mean over queries.\n\n" + "\n".join(md) +
        "\n\n## Average precision per query (best in bold)\n\n" + "\n".join(ap_md) + "\n")
(OUT_DIR / "summary.md").write_text(text, encoding="utf-8")
print(text)


def d2(x):   # paper style: 1.00 / .80
    return "1.00" if x >= 0.995 else f"{x:.2f}".lstrip("0")


def d4(x):   # .4270
    return f"{x:.4f}".lstrip("0") if x < 1 else f"{x:.4f}"


tex = ["% Table: overall effectiveness", "\\begin{table}[t]", "\\caption{Hybrid retrieval effectiveness.}",
       "\\label{tab:hybrid}", "\\begin{tabular}{l" + "c" * 6 + "}", "\\toprule",
       "Conf. & P@5 & P@10 & P@20 & MAP & MRR & 11-pt \\\\", "\\midrule"]
for s in SETUPS:
    m = summary[s]
    tex.append(f"{s} & {d2(m['P@5'])} & {d2(m['P@10'])} & {d2(m['P@20'])} & {d4(m['AP'])} & {d2(m['MRR'])} & {d4(m['11pt'])} \\\\")
tex += ["\\bottomrule", "\\end{tabular}", "\\end{table}", "",
        "% Table: AP per information need", "\\begin{table}[t]",
        "\\caption{Average Precision per information need.}", "\\label{tab:hybrid-ap}",
        "\\begin{tabular}{l" + "c" * len(SETUPS) + "}", "\\toprule", "Query & " + " & ".join(SETUPS) + " \\\\", "\\midrule"]
for i, qid in enumerate(qids, 1):
    v = {r["setup"]: r["AP"] for r in per_query if r["query_id"] == qid}
    tex.append(f"Q{i} & " + " & ".join(d4(v[s]) for s in SETUPS) + " \\\\")
tex += ["\\midrule", "MAP & " + " & ".join(d4(summary[s]["AP"]) for s in SETUPS) + " \\\\",
        "\\bottomrule", "\\end{tabular}", "\\end{table}"]
(OUT_DIR / "tables.tex").write_text("\n".join(tex) + "\n", encoding="utf-8")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4.5))
    for s in SETUPS:
        mean = [sum(curves[s][q][i] for q in curves[s]) / len(curves[s]) for i in range(11)]
        ax.plot(LEVELS, mean, marker="o", label=s)
    ax.set(xlabel="Recall", ylabel="Interpolated precision", ylim=(0, 1.05), title="Mean precision-recall curve")
    ax.grid(alpha=0.3); ax.legend(); fig.tight_layout()
    fig.savefig(OUT_DIR / "pr_curves_mean.png", dpi=150); plt.close(fig)

    ncol = min(3, len(qids)); nrow = math.ceil(len(qids) / ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(5 * ncol, 3.8 * nrow), squeeze=False)
    for ax, qid in zip(axes.flat, qids):
        for s in SETUPS:
            ax.plot(LEVELS, curves[s][qid], marker="o", markersize=3, label=s)
        ax.set(title=f"Query {qid}", ylim=(0, 1.05), xlabel="Recall", ylabel="Precision"); ax.grid(alpha=0.3)
    for ax in list(axes.flat)[len(qids):]:
        ax.axis("off")
    axes.flat[0].legend(); fig.tight_layout()
    fig.savefig(OUT_DIR / "pr_curves_per_query.png", dpi=150); plt.close(fig)
except ImportError:
    print("matplotlib missing (python -m pip install matplotlib): plots skipped")
print(f"Tables written to {OUT_DIR} (tables.tex = paper-style LaTeX)")