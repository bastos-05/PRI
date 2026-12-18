"""Shared, lossless TREC validation and frozen-ranking verification."""
import argparse
import csv
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


def natural_key(value):
    return tuple((1, int(p)) if p.isdigit() else (0, p.lower(), p)
                 for p in re.split(r"(\d+)", str(value)))


@dataclass(frozen=True)
class Entry:
    doc: str
    rank: int
    score: float


def load_qrels(path):
    """Reject duplicate/conflicting judgments rather than overwriting them."""
    qrels, errors = {}, []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            q, _, doc, value = line.split()
            value = int(value)
            if value not in (0, 1):
                raise ValueError("expected binary relevance 0 or 1")
            if doc in qrels.get(q, {}):
                raise ValueError(f"duplicate/conflicting qrels pair {q}/{doc}")
            qrels.setdefault(q, {})[doc] = value
        except ValueError as exc:
            errors.append(f"{path}:{number}: {exc}")
    if not qrels:
        errors.append(f"{path}: no judgments")
    return qrels, errors


def load_run(path):
    """Keep every row: dictionaries keyed by doc would conceal duplicates."""
    ranking, errors, tags = defaultdict(list), [], set()
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            q, _, doc, rank, score, tag = line.split()
            entry = Entry(doc, int(rank), float(score))
            if entry.rank < 1 or not math.isfinite(entry.score):
                raise ValueError("rank must be positive and score must be finite")
            ranking[q].append(entry)
            tags.add(tag)
        except ValueError as exc:
            errors.append(f"{path}:{number}: {exc}")
    if len(tags) > 1:
        errors.append(f"{path}: multiple run tags: {sorted(tags)}")
    if not ranking:
        errors.append(f"{path}: empty run")
    return {q: sorted(rows, key=lambda row: row.rank) for q, rows in ranking.items()}, errors


def validate_run(name, ranking, queries, depth=20):
    errors, warnings = [], []
    for q in sorted(set(queries) - ranking.keys(), key=natural_key):
        errors.append(f"{name}/Q{q}: missing query")
    for q in sorted(ranking.keys() - set(queries), key=natural_key):
        errors.append(f"{name}/Q{q}: query absent from common qrels")
    for q, rows in ranking.items():
        label = f"{name}/Q{q}"
        if len({r.doc for r in rows}) != len(rows):
            errors.append(f"{label}: duplicate documents")
        if [r.rank for r in rows] != list(range(1, len(rows) + 1)):
            errors.append(f"{label}: invalid ranks; expected consecutive unique ranks starting at 1")
        if len(rows) < depth:
            errors.append(f"{label}: depth {len(rows)} is below required {depth}")
        elif len(rows) > depth:
            warnings.append(f"{label}: depth {len(rows)}; only ranks 1–{depth} evaluated")
        if any(a.score <= b.score for a, b in zip(rows, rows[1:])):
            warnings.append(f"{label}: scores tied or inconsistent with ranks; explicit ranks take precedence")
    return errors, warnings


def compare_reference(path, runs):
    """Compare only configurations present in the reference; permit new runs."""
    expected, errors = {}, []
    with Path(path).open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            config = row["config"].strip()
            if config not in runs:
                continue
            q = str(int(row["query"].lower().removeprefix("q")))
            key = config, q, int(row["rank"])
            if key in expected:
                errors.append(f"{path}: duplicate reference rank {key}")
            expected[key] = row["doc_id"].strip()
    for (config, q, rank), doc in expected.items():
        found = [r.doc for r in runs[config].get(q, []) if r.rank == rank]
        if found != [doc]:
            errors.append(f"{config}/Q{q}/rank {rank}: reference={doc}, run={found}")
    return len(expected), errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=Path("judgments.csv"))
    parser.add_argument("--runs-dir", type=Path, help="Discover all *.trec runs")
    args = parser.parse_args()
    paths = sorted(args.runs_dir.glob("*.trec")) if args.runs_dir else sorted(Path.cwd().glob("run_*.txt"))
    runs, errors = {}, []
    for path in paths:
        name = path.stem if args.runs_dir else path.stem.removeprefix("run_").upper()
        runs[name], issues = load_run(path)
        errors.extend(issues)
        issues, _ = validate_run(name, runs[name], runs[name])
        errors.extend(issues)
    if not paths:
        errors.append("No runs found")
    count, issues = compare_reference(args.reference, runs)
    errors.extend(issues)
    if not count:
        errors.append("No reference ranks matched the discovered configurations")
    print(f"Compared {count} frozen ranks across {len(runs)} runs")
    print("\n".join(errors) if errors else "PASS: Rankings match exactly.")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
