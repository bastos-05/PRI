#!/usr/bin/env python3
"""Regenerate the final comparison from frozen TREC runs and common qrels."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile

from trec_eval_py import RECALL_LEVELS, evaluate_ranked, pytrec_eval
from verify_ranking import compare_reference, load_qrels, load_run, natural_key, validate_run

EVAL_ROOT = Path(__file__).resolve().parents[1]
DEPTH = 20
METRICS = {"P@5": "P_5", "P@10": "P_10", "P@20": "P_20", "AP": "map", "RR": "recip_rank",
           "pool_recall@20": "recall_20"}
ARTIFACTS = ("assessments.csv", "assessments.tex", "ranked_assessments.csv", "unjudged.csv",
             "assessments_compact.tex", "relevance_heatmap.pdf", "relevance_heatmap.png",
             "per_query_metrics.csv", "aggregate_metrics.csv", "comparison.tex",
             "interpolated_precision.csv", "precision_recall.pdf", "precision_recall.png",
             "ap_per_query.pdf", "ap_per_query.png", "validation.json", "validation.md")


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def tex(value):
    escapes = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
               "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(escapes.get(c, c) for c in str(value))


def table(path, caption, label, columns, header, rows, *, wide=False):
    environment = "table*" if wide else "table"
    path.write_text("\n".join([
        f"\\begin{{{environment}}}[t]", r"\centering", r"\small",
        r"\setlength{\tabcolsep}{3pt}", f"\\caption{{{caption}}}", f"\\label{{{label}}}",
        f"\\begin{{tabular}}{{{columns}}}", r"\toprule", " & ".join(header) + r" \\",
        r"\midrule", *[" & ".join(row) + r" \\" for row in rows],
        r"\bottomrule", r"\end{tabular}", f"\\end{{{environment}}}", ""]), encoding="utf-8")


def compact_assessment_table(path, assessments, configurations, queries):
    """One row per run; split query columns into blocks instead of scaling text."""
    lookup = {(r["configuration"], r["query"]): r["sequence"] for r in assessments}
    # Budget for 20 monospaced characters at 8 pt and the longest run label.
    label_width = max(24, max((len(c) for c in configurations), default=0) * 4.2 + 4)
    per_block = max(1, min(5, int((490 - label_width) / 88)))
    lines = [r"\begin{table*}[t]", r"\centering", r"\fontsize{8}{9}\selectfont",
             r"\setlength{\tabcolsep}{2pt}",
             r"\caption{Relevance at ranks 1--20: R relevant, N non-relevant, U unjudged.}",
             r"\label{tab:final-assessments-compact}"]
    for start in range(0, len(queries), per_block):
        block = queries[start:start + per_block]
        if start:
            lines.append(r"\par\smallskip")
        lines.extend([f"\\begin{{tabular}}{{l{'l' * len(block)}}}", r"\toprule",
                      " & ".join(["Run", *[tex(f"Q{q}") for q in block]]) + r" \\", r"\midrule"])
        for config in configurations:
            cells = [tex(config)] + [r"\texttt{" + lookup.get((config, q), "--") + "}" for q in block]
            lines.append(" & ".join(cells) + r" \\")
        lines.extend([r"\bottomrule", r"\end{tabular}"])
    if any((c, q) not in lookup for c in configurations for q in queries):
        lines.append(r"\par\smallskip -- indicates a missing ranking (validation failed).")
    lines.extend([r"\end{table*}", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def audit_existing_metrics(path, metrics, warnings):
    """Historical text is rounded to four decimals and may predate new qrels."""
    if not path.exists():
        return 0
    expected = {(q, key): value for q, values in metrics.items() for key, value in values.items()}
    for key in next(iter(metrics.values())):
        expected["all", key] = sum(values[key] for values in metrics.values()) / len(metrics)
    checked, differences = 0, []
    for line in path.read_text().splitlines():
        try:
            key, q, value = line.split()
            if (q, key) in expected:
                checked += 1
                if not math.isclose(float(value), expected[q, key], abs_tol=.000050001):
                    differences.append(f"{q}/{key}")
        except ValueError:
            differences.append("malformed line")
    if differences:
        warnings.append(f"{path.name}: {len(differences)} historical metric differences; "
                        f"possibly stale after qrels changes: {', '.join(differences)}")
    return checked


def evaluate(args, output):
    paths = sorted(args.runs_dir.glob("*.trec"), key=lambda p: natural_key(p.stem))
    errors, warnings, runs, inputs = [], [], {}, paths + [args.qrels]
    qrels, issues = load_qrels(args.qrels)
    errors.extend(issues)
    queries = sorted(qrels, key=natural_key)
    if not paths:
        errors.append(f"No .trec runs found in {args.runs_dir}")
    for path in paths:
        runs[path.stem], issues = load_run(path)
        errors.extend(issues)
        issues, notices = validate_run(path.stem, runs[path.stem], queries, DEPTH)
        errors.extend(issues)
        warnings.extend(notices)
    depths = {c: {q: len(rows) for q, rows in run.items()} for c, run in runs.items()}
    if len({n for run in depths.values() for n in run.values()}) > 1:
        warnings.append("Inconsistent retrieval depths across configurations/queries; evaluation requires the same top 20")
    for q in queries:
        if not any(qrels[q].values()):
            warnings.append(f"Q{q}: no relevant documents in pool; AP and interpolated precision are zero by convention")

    reference_count = 0
    reference = args.reference
    if reference is None and args.runs_dir.resolve() == (EVAL_ROOT / "runs/final").resolve():
        reference = EVAL_ROOT / "judgments_reranking_reviewed.csv"
        if not reference.exists():
            reference = None
    if reference is not None:
        reference_count, issues = compare_reference(reference, runs)
        errors.extend(issues)
        inputs.append(reference)

    assessments, ranked_rows, unknown = [], [], []
    for config, run in runs.items():
        for q in sorted(run, key=natural_key):
            selected = [r for r in run[q] if r.rank <= DEPTH]
            sequence = []
            for row in run[q]:
                value = qrels.get(q, {}).get(row.doc)
                status = "U" if value is None else "R" if value > 0 else "N"
                item = dict(configuration=config, query=q, rank=row.rank, doc_id=row.doc, assessment=status)
                if row.rank <= DEPTH:
                    sequence.append(status)
                    ranked_rows.append(item)
                if status == "U":
                    unknown.append({**item, "in_top20": row.rank <= DEPTH})
            assessments.append(dict(configuration=config, query=q, depth=len(selected),
                                    sequence="".join(sequence), relevant=sequence.count("R"),
                                    non_relevant=sequence.count("N"), unjudged=sequence.count("U")))
    structurally_valid = not errors
    top_unknown = sum(row["in_top20"] for row in unknown)
    if top_unknown:
        errors.append(f"{top_unknown} unjudged top-20 occurrences; complete common qrels before evaluation")
    if len(unknown) > top_unknown:
        warnings.append(f"{len(unknown) - top_unknown} unjudged occurrences beyond rank 20 (excluded)")
    write_csv(output / "assessments.csv", ["configuration", "query", "depth", "sequence", "relevant", "non_relevant", "unjudged"], assessments)
    write_csv(output / "ranked_assessments.csv", ["configuration", "query", "rank", "doc_id", "assessment"], ranked_rows)
    write_csv(output / "unjudged.csv", ["configuration", "query", "rank", "doc_id", "assessment", "in_top20"], unknown)
    table(output / "assessments.tex",
          "Top-20 relevance in rank order: R relevant, N non-relevant, U unjudged. U is counted explicitly.",
          "tab:final-assessments", "lllr", ["Run", "Query", "Ranks 1--20", "U"],
          [[tex(r["configuration"]), tex(f"Q{r['query']}"), r"\texttt{" + r["sequence"] + "}", str(r["unjudged"])] for r in assessments])
    compact_assessment_table(output / "assessments_compact.tex", assessments, list(runs), queries)
    if structurally_valid:
        # An assessment visualization may show U while metrics remain blocked.
        os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
        from plot_pr import plot_assessments
        plot_assessments(assessments, list(runs), queries, output, DEPTH)

    historical_checks, backend_checks = 0, 0
    if not errors:
        metrics, per_rows, agg_rows, pr_rows = {}, [], [], []
        for path in paths:
            config = path.stem
            metrics[config] = {}
            for q in queries:
                ranked = [r.doc for r in runs[config][q][:DEPTH]]
                values = evaluate_ranked(qrels[q], ranked, require_judged=True)
                values["11pt_avg"] = sum(values[f"iprec_at_recall_{r}"] for r in RECALL_LEVELS) / 11
                metrics[config][q] = values
                per_rows.append({"configuration": config, "query": q, "depth": DEPTH,
                                 "pool_relevant": sum(qrels[q].values()),
                                 **{label: values[key] for label, key in METRICS.items()}})
            snapshot = path.with_suffix(".metrics.txt")
            historical_checks += audit_existing_metrics(snapshot, metrics[config], warnings)
            if snapshot.exists():
                inputs.append(snapshot)
            if pytrec_eval is not None:
                # Scores are synthetic here solely to preserve the explicit rank order.
                scored = {q: {r.doc: float(DEPTH - i) for i, r in enumerate(runs[config][q][:DEPTH])} for q in queries}
                backend = pytrec_eval.RelevanceEvaluator(qrels, {"map", "P", "recip_rank", "recall_20", "iprec_at_recall"}).evaluate(scored)
                for q in queries:
                    for key, value in metrics[config][q].items():
                        if key == "11pt_avg":
                            continue
                        backend_checks += 1
                        if not math.isclose(value, backend[q][key], abs_tol=1e-10):
                            errors.append(f"{config}/Q{q}/{key}: pytrec_eval cross-check mismatch")
            aggregate = {label: sum(metrics[config][q][key] for q in queries) / len(queries)
                         for label, key in METRICS.items()}
            aggregate["MAP"], aggregate["MRR"] = aggregate.pop("AP"), aggregate.pop("RR")
            agg_rows.append({"configuration": config, "queries": len(queries), "depth": DEPTH, **aggregate})
            for r in RECALL_LEVELS:
                pr_rows.append({"configuration": config, "pool_relative_recall": r,
                                "mean_interpolated_precision": sum(metrics[config][q][f"iprec_at_recall_{r}"] for q in queries) / len(queries)})
        if not errors:
            write_csv(output / "per_query_metrics.csv", ["configuration", "query", "depth", "pool_relevant", *METRICS], per_rows)
            write_csv(output / "aggregate_metrics.csv", ["configuration", "queries", "depth", "P@5", "P@10", "P@20", "MAP", "MRR", "pool_recall@20"], agg_rows)
            write_csv(output / "interpolated_precision.csv", ["configuration", "pool_relative_recall", "mean_interpolated_precision"], pr_rows)
            columns = ["P@5", "P@10", "P@20", "MAP", "MRR"]
            best = {key: max(row[key] for row in agg_rows) for key in columns}
            cells = [[tex(row["configuration"])] + [
                (r"\textbf{" + f"{row[key]:.3f}" + "}") if math.isclose(row[key], best[key], abs_tol=1e-12, rel_tol=0)
                else f"{row[key]:.3f}" for key in columns] for row in agg_rows]
            table(output / "comparison.tex",
                  f"Top-20 retrieval over {len(queries)} queries; common judged pool. Best values in bold.",
                  "tab:final-comparison", "lrrrrr", ["Run", *columns], cells)
            # Keep headless plotting/cache writes inside the generated staging directory.
            os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
            from plot_pr import plot_comparison
            plot_comparison(metrics, list(runs), queries, output)

    report = {
        "status": "FAIL" if errors else "PASS", "evaluation_depth": DEPTH,
        "configurations": list(runs), "queries": queries, "retrieval_depths": depths,
        "judged_pairs": sum(map(len, qrels.values())),
        "pool_relevant_per_query": {q: sum(qrels[q].values()) for q in queries},
        "unjudged_occurrences": len(unknown), "unjudged_top20_occurrences": top_unknown,
        "reference_ranks_checked": reference_count, "historical_metric_values_checked": historical_checks,
        "pytrec_eval_values_checked": backend_checks,
        "pytrec_eval_available": pytrec_eval is not None,
        "errors": errors, "warnings": warnings,
        "inputs_sha256": {str(p.resolve()): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
    }
    (output / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "validation.md").write_text("\n".join([
        f"# Final evaluation: {report['status']}", "",
        f"{len(runs)} configurations; {len(queries)} queries; top {DEPTH}; {report['judged_pairs']} judged pairs.",
        f"Unjudged: {len(unknown)} occurrences ({top_unknown} in top 20). See unjudged.csv for document IDs and ranks.",
        f"Frozen reference ranks checked: {reference_count}; historical metric values checked: {historical_checks} (four-decimal tolerance).",
        f"Optional pytrec_eval cross-check: {backend_checks} values; available: {pytrec_eval is not None}.", "",
        "## Methodology", "",
        "Explicit TREC ranks define order; only ranks 1–20 contribute. All configurations use every query in the common qrels.",
        "P@k = relevant hits in the first k / k. AP = sum of precision at relevant ranks through rank 20 / all relevant documents in that query's judged pool (not min(pool size, 20)).",
        "MAP is the unweighted mean of AP across queries. RR is 1 / first relevant rank within the top 20 (zero if none); MRR is its query mean.",
        "Recall denominators use the entire common judged pool. This is pool-relative recall, not exhaustive collection recall. AP/MAP also depend on that pool; adding judgments requires rerunning every configuration.",
        "11-point precision uses max precision at observed recall >= each level 0.0, 0.1, ..., 1.0, or zero when unreachable. Curves average these values across queries. It is not AP or a continuous AUC.",
        "Unjudged documents are U; top-20 U blocks all metric/plot publication. Queries with no relevant judgments have AP/recall/PR zero and remain in macro means.", "",
        "## Errors", "", *([f"- {e}" for e in errors] or ["None."]), "",
        "## Warnings", "", *([f"- {w}" for w in warnings] or ["None."]), "",
    ]), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", type=Path, default=EVAL_ROOT / "runs/final")
    parser.add_argument("--qrels", type=Path, help="Default: <runs-dir>/qrels.txt")
    parser.add_argument("--output", type=Path, default=EVAL_ROOT / "results/final")
    parser.add_argument("--reference", type=Path, help="Optional frozen ranking CSV; auto-detected for the standard final runs")
    args = parser.parse_args()
    args.qrels = args.qrels or args.runs_dir / "qrels.txt"
    args.output.mkdir(parents=True, exist_ok=True)
    # Only replace known generated files. On validation failure, remove stale
    # metrics/plots so an earlier successful comparison cannot appear current.
    with tempfile.TemporaryDirectory(prefix=".final-", dir=args.output) as directory:
        staging = Path(directory)
        try:
            report = evaluate(args, staging)
        except (OSError, ValueError, KeyError, ImportError) as exc:
            report = {"status": "FAIL", "errors": [str(exc)], "warnings": []}
            for name in ARTIFACTS:
                (staging / name).unlink(missing_ok=True)
            (staging / "validation.json").write_text(json.dumps(report, indent=2) + "\n")
            (staging / "validation.md").write_text(f"# Final evaluation: FAIL\n\n{exc}\n")
        for name in ARTIFACTS:
            source, target = staging / name, args.output / name
            if source.exists():
                source.replace(target)
            else:
                target.unlink(missing_ok=True)
    print(f"{report['status']}: final evaluation artifacts in {args.output}")
    for issue in report["errors"] + report["warnings"]:
        print(issue)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
