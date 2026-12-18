"""Analytical metric checks and end-to-end validation/extension regressions."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from trec_eval_py import RECALL_LEVELS, evaluate_ranked
from verify_ranking import Entry, load_qrels, load_run, validate_run


class MetricTests(unittest.TestCase):
    def test_pool_denominator_and_interpolation(self):
        # Two of three relevant documents retrieved at ranks 2 and 4.
        values = evaluate_ranked({"a": 0, "b": 1, "c": 0, "d": 1, "outside": 1},
                                 ["a", "b", "c", "d"], require_judged=True)
        self.assertAlmostEqual(values["map"], 1 / 3)
        self.assertEqual(values["recip_rank"], .5)
        self.assertEqual(values["P_5"], .4)
        self.assertEqual(values["P_10"], .2)
        self.assertEqual(values["P_20"], .1)
        self.assertAlmostEqual(values["recall_20"], 2 / 3)
        for level in RECALL_LEVELS:
            self.assertEqual(values[f"iprec_at_recall_{level}"], .5 if float(level) <= .6 else 0)

    def test_ap_denominator_is_not_capped_at_twenty(self):
        rels = {str(i): 1 for i in range(40)}
        values = evaluate_ranked(rels, list(rels)[:20], require_judged=True)
        self.assertEqual(values["map"], .5)
        self.assertEqual(values["recall_20"], .5)

    def test_unjudged_is_not_nonrelevant(self):
        with self.assertRaisesRegex(ValueError, "unjudged"):
            evaluate_ranked({"known": 0}, ["unknown"], require_judged=True)

    def test_zero_relevant_and_zero_hits(self):
        for rels in ({"a": 0}, {"a": 0, "outside": 1}):
            self.assertTrue(all(v == 0 for v in evaluate_ranked(rels, ["a"], require_judged=True).values()))


class ValidationTests(unittest.TestCase):
    def test_duplicates_invalid_ranks_missing_and_unknown_queries(self):
        rows = [Entry("same", 1, 2), Entry("same", 1, 1)]
        errors, _ = validate_run("new", {"unexpected": rows}, ["expected"])
        for text in ("duplicate documents", "invalid ranks", "missing query", "absent from common qrels", "below required"):
            self.assertTrue(any(text in e for e in errors), text)

    def test_parsing_preserves_duplicate_documents_and_rejects_bad_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.trec"
            path.write_text("1 Q0 x 2 1 tag\n1 Q0 x 1 2 tag\n1 Q0 y 3 nan tag\n")
            run, errors = load_run(path)
            self.assertEqual([r.rank for r in run["1"]], [1, 2])
            self.assertEqual(len(run["1"]), 2)
            self.assertTrue(errors)

    def test_duplicate_conflicting_and_nonbinary_qrels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "qrels.txt"
            path.write_text("1 0 d 1\n1 0 d 0\n1 0 e 2\n")
            _, errors = load_qrels(path)
            self.assertEqual(len(errors), 2)

    def test_score_ties_warn_but_preserve_explicit_ranks(self):
        rows = [Entry(str(i), i, 1) for i in range(1, 21)]
        errors, warnings = validate_run("new", {"q": rows}, ["q"])
        self.assertFalse(errors)
        self.assertTrue(any("scores tied" in w for w in warnings))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.output = self.root / "output"
        self.qrels = self.runs / "qrels.txt"
        self.qrels.write_text("".join(f"{q} 0 d{i} {int(i <= 2)}\n" for q in ("topic2", "topic10") for i in range(1, 22)))
        self.write_run("new_model", 20)

    def write_run(self, name, depth, reverse=False):
        rows = [f"{q} Q0 d{i} {i} {30-i} arbitrary_tag\n" for q in ("topic2", "topic10") for i in range(1, depth+1)]
        (self.runs / f"{name}.trec").write_text("".join(reversed(rows) if reverse else rows))

    def execute(self, success):
        process = subprocess.run([sys.executable, str(SCRIPTS / "evaluate_final.py"),
                                  "--runs-dir", str(self.runs), "--output", str(self.output)],
                                 capture_output=True, text=True)
        self.assertEqual(process.returncode, 0 if success else 1, process.stdout + process.stderr)
        return json.loads((self.output / "validation.json").read_text())

    def rows(self, name):
        with (self.output / name).open(newline="") as file:
            return list(csv.DictReader(file))

    def test_discovery_cutoff_rank_order_and_exported_figures(self):
        self.write_run("hybrid_extra", 21, reverse=True)
        # Rank 21 is unknown; it must be reported but must not block top-20 metrics.
        self.qrels.write_text("".join(line for line in self.qrels.read_text().splitlines(True) if " d21 " not in line))
        report = self.execute(True)
        self.assertEqual(report["configurations"], ["hybrid_extra", "new_model"])
        self.assertEqual(report["queries"], ["topic2", "topic10"])
        self.assertEqual(report["unjudged_occurrences"], 2)
        self.assertEqual(report["unjudged_top20_occurrences"], 0)
        self.assertTrue(any("Inconsistent retrieval depths" in w for w in report["warnings"]))
        self.assertTrue(all(r["sequence"] == "RR" + "N" * 18 for r in self.rows("assessments.csv")))
        self.assertTrue(all(float(r["AP"]) == 1 for r in self.rows("per_query_metrics.csv")))
        self.assertEqual(len(self.rows("interpolated_precision.csv")), 22)
        for name in ("ap_per_query", "precision_recall", "relevance_heatmap"):
            self.assertTrue((self.output / f"{name}.pdf").read_bytes().startswith(b"%PDF"))
            self.assertTrue((self.output / f"{name}.png").read_bytes().startswith(b"\x89PNG"))
        self.assertIn(r"hybrid\_extra", (self.output / "comparison.tex").read_text())
        compact = (self.output / "assessments_compact.tex").read_text()
        self.assertIn(r"hybrid\_extra", compact)
        self.assertEqual(compact.count(r"\texttt{RR" + "N" * 18 + "}"), 4)
        self.assertIn(r"\textbf{1.000}", (self.output / "comparison.tex").read_text())

    def test_unjudged_withholds_metrics_and_removes_stale_outputs(self):
        self.output.mkdir()
        for name in ("aggregate_metrics.csv", "comparison.tex", "precision_recall.pdf"):
            (self.output / name).write_text("stale output")
        (self.output / "user-notes.txt").write_text("keep")
        self.qrels.write_text("".join(line for line in self.qrels.read_text().splitlines(True) if " d1 " not in line))
        report = self.execute(False)
        self.assertEqual(report["unjudged_top20_occurrences"], 2)
        self.assertEqual(len(self.rows("unjudged.csv")), 2)
        self.assertTrue(all(r["sequence"].startswith("UR") for r in self.rows("assessments.csv")))
        self.assertFalse((self.output / "aggregate_metrics.csv").exists())
        self.assertFalse((self.output / "comparison.tex").exists())
        self.assertFalse((self.output / "precision_recall.pdf").exists())
        self.assertTrue((self.output / "user-notes.txt").exists())
        # Assessment visualization remains available without publishing metrics.
        self.assertTrue((self.output / "relevance_heatmap.pdf").exists())
        self.assertIn(r"\texttt{UR", (self.output / "assessments_compact.tex").read_text())

    def test_missing_query_and_short_run_fail(self):
        self.write_run("new_model", 19)
        path = self.runs / "new_model.trec"
        path.write_text("".join(line for line in path.read_text().splitlines(True) if line.startswith("topic2 ")))
        report = self.execute(False)
        self.assertTrue(any("missing query" in e for e in report["errors"]))
        self.assertTrue(any("below required" in e for e in report["errors"]))
        self.assertFalse((self.output / "aggregate_metrics.csv").exists())
        self.assertFalse((self.output / "relevance_heatmap.pdf").exists())

    def test_relevant_document_at_rank_twenty_one_is_excluded(self):
        self.write_run("new_model", 21)
        self.qrels.write_text("".join(f"{q} 0 d{i} {int(i == 21)}\n"
                                     for q in ("topic2", "topic10") for i in range(1, 22)))
        self.execute(True)
        for row in self.rows("per_query_metrics.csv"):
            self.assertEqual(float(row["AP"]), 0)
            self.assertEqual(float(row["RR"]), 0)
            self.assertEqual(float(row["pool_recall@20"]), 0)
            self.assertEqual(int(row["depth"]), 20)

    def test_no_runs_fail(self):
        (self.runs / "new_model.trec").unlink()
        report = self.execute(False)
        self.assertTrue(any("No .trec runs" in e for e in report["errors"]))


if __name__ == "__main__":
    unittest.main()
