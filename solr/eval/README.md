# Final comparative evaluation

From the repository root, regenerate **all** final artifacts with:

```bash
bash solr/eval/evaluate.sh --final
```

This works without a running Solr server. It reads the frozen `runs/final/*.trec`
files and the single `runs/final/qrels.txt`; it never queries retrieval systems or
rewrites runs, scores, ranks, configurations or judgments. Configuration labels
come from filenames; neither labels nor the number of runs/queries are hardcoded.
Existing non-final `evaluate.sh` usage is unchanged.

Python 3.10+ and the existing NumPy/Matplotlib dependencies are required. No new
packages are introduced. To select the project's environment:

```bash
PYTHON=.venv/bin/python bash solr/eval/evaluate.sh --final
```

The default is `python3`. `pytrec_eval` is optional: when available, the pipeline
cross-checks its metrics against it; otherwise it uses the existing pure-Python
metric implementation. `validation.json` records whether that cross-check ran.

## Artifacts

All generated files go in `results/final/`:

| File | Contents |
| --- | --- |
| `assessments.csv`, `assessments.tex` | One rank-ordered R/N/U sequence per query/configuration, with explicit U counts; CSV also includes R/N counts and depth |
| `assessments_compact.tex` | Space-saving alternative: one row per configuration, queries in columns, all 20 R/N/U positions retained |
| `relevance_heatmap.pdf`, `.png` | All 20 rank positions, grouped by query and configuration; blue R, light-gray N, orange hatched U |
| `ranked_assessments.csv` | Individual document IDs, explicit ranks and R/N/U assessments for the top 20 |
| `unjudged.csv` | Every unjudged occurrence, with document ID, rank, query, configuration and whether it is in the top 20; header-only when none exist |
| `per_query_metrics.csv` | P@5, P@10, P@20, AP, RR, pool-relative recall@20 and relevant-pool size |
| `aggregate_metrics.csv` | Query means: P@5, P@10, P@20, MAP, MRR and pool-relative recall@20 |
| `comparison.tex` | Comparison table with best scores, including ties, in bold |
| `interpolated_precision.csv` | Eleven mean interpolated precision values per configuration, underlying the PR plot |
| `precision_recall.pdf`, `.png` | Macro-averaged 11-point interpolated precision–recall comparison |
| `ap_per_query.pdf`, `.png` | Grouped AP comparison by query |
| `validation.json`, `validation.md` | Checks, errors/warnings, depth/pool counts, methodology, reference and historical comparisons; JSON includes input SHA-256 hashes |

CSV metrics retain full floating-point precision; the comparison table displays
three decimals. Bold best values and ties are selected using unrounded metrics.
Plots use consistent configuration colors, distinct markers/lines or hatches,
embedded PDF fonts, and 300-dpi PNGs. PR/AP figures are 7 inches wide for a
two-column spanning `figure*`; keep them at `\textwidth` to retain readable labels.
The heatmap is 3.4 inches wide for a single-column `figure` at `\columnwidth`,
with 7–8 pt rank/run labels. Its height grows with the number of runs and queries;
long run labels automatically switch it to 7 inches (use `figure*` in that case).
The aggregate comparison now fits a single-column `table`. The compact relevance
table spans both columns at 8 pt, with six data rows for the current six runs.
Additional queries split into column blocks instead of shrinking the type; long
run labels reduce the number of queries per block. Use either the compact table
or heatmap in the main report; the original row-per-query table is still available.
LaTeX tables need `\usepackage{booktabs}`; figures need
`\usepackage{graphicx}`. For example, with paths relative to your report:

```latex
\input{../solr/eval/results/final/comparison.tex}
% Alternative to the relevance heatmap:
% \input{../solr/eval/results/final/assessments_compact.tex}
\begin{figure}[t]
  \centering
  \includegraphics[width=\columnwidth]{../solr/eval/results/final/relevance_heatmap.pdf}
  \caption{Top-20 relevance by query and retrieval configuration.}
\end{figure}
\begin{figure*}[t]
  \centering
  \includegraphics[width=\textwidth]{../solr/eval/results/final/precision_recall.pdf}
  \caption{Mean 11-point interpolated precision against pool-relative recall,
           using the top 20 retrieved documents and common final judgments.}
\end{figure*}
```

## Evaluation protocol

- The query set is **all queries in the common qrels**. Each run must contain
  every query. Extra queries without qrels are errors.
- Ranks, not file row order or score sorting, define the ranking. Positive,
  consecutive, unique ranks starting at 1 are required. Duplicate documents,
  malformed rows, non-finite scores, mixed run tags and duplicate/conflicting
  qrels are errors. Qrels must use binary relevance: `1` is R, `0` is N;
  missing judgments are U. Tied or rank-inconsistent scores produce warnings;
  explicit ranks remain authoritative.
- Every run/query must retrieve at least 20 documents. Deeper runs are accepted
  with warnings and truncated to ranks 1–20. Inconsistent depths are reported.
  Unjudged documents beyond rank 20 are reported but do not affect evaluation.
- **Any unjudged top-20 document blocks metrics and metric plots for the entire
  comparison.** Assessment/validation files are still exported and the command
  exits nonzero. The assessment heatmap also remains available to display U;
  structural validation errors withhold it to avoid misrepresenting rank positions.
  No U is silently converted to N. Structural validation errors
  also block metric publication. Previously generated metric/plot files are
  removed on failure so they cannot be mistaken for current results; unrelated
  files in the output directory are preserved.
- P@k is the number of relevant documents in ranks 1–k divided by k.
  AP is the sum of precision at relevant ranks through rank 20, divided by
  **all relevant documents for the query in the common judged pool**. The
  denominator is not capped at 20. MAP is the unweighted query mean of AP.
  RR is the reciprocal of the first relevant rank within the top 20, or zero;
  MRR is its unweighted query mean.
- Recall is **pool-relative**, not exhaustive collection recall. The pool may
  include relevant documents outside a configuration's top 20. AP/MAP likewise
  depend on the pool; changing common qrels requires evaluating all runs again.
  These estimates do not establish exhaustive Wikipedia recall.
- At each recall level 0.0, 0.1, …, 1.0, interpolated precision is the maximum
  observed precision at any attained recall at least that level, or zero if the
  level is unreachable. The plot averages each level equally across queries.
  The mean of eleven levels is not AP or a continuous AUC. Queries with no
  relevant judgments receive AP/recall/PR zero and a warning, and stay in means.

This preserves the existing `trec_eval_py.py` AP, P@k, RR and interpolation
formulas and the pool denominator. Unlike its legacy CLI, final evaluation is
strict about unjudged documents and uses an explicit top-20 cutoff. The legacy
CLI continues to accept its existing inputs and to use score ordering.
`prepare_trec_runs.py` is unchanged: it already validates frozen ranks and writes
strictly decreasing synthetic scores. It is not invoked during evaluation.

For the standard final directory, the pipeline also verifies frozen ranks against
`judgments_reranking_reviewed.csv` when present. New configurations absent from
that reference are allowed. Existing `*.metrics.txt` snapshots, when present,
are compared at their four-decimal precision; differences are warnings because
updated common qrels can legitimately make those snapshots stale. Snapshots are
never treated as the source of the new metrics or rewritten. A failed optional
`pytrec_eval` cross-check is an error.

## Adding retrieval configurations

Save a uniquely named `runs/final/<configuration>.trec` using six TREC fields:
`query Q0 doc_id rank score run_tag`. Use the same query IDs as the common qrels,
with at least ranks 1–20 for every query. Add judgments for new query/document
pairs to the **common** `runs/final/qrels.txt` (`query 0 doc_id relevance`). Then
rerun the single command above. Hybrid and multi-vector runs need no code change.

For isolated experiments, defaults can be overridden:

```bash
bash solr/eval/evaluate.sh --final --runs-dir /path/to/runs --output /tmp/pri-final
# qrels defaults to <runs-dir>/qrels.txt; override with --qrels FILE.
# Optional frozen CSV comparison: --reference FILE.
```

Run the regression checks and standalone frozen-ranking verifier from the root:

```bash
python3 -m unittest discover -s solr/eval/tests -v
python3 solr/eval/scripts/verify_ranking.py \
  --runs-dir solr/eval/runs/final \
  --reference solr/eval/judgments_reranking_reviewed.csv
```
