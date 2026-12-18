# Final evaluation: PASS

6 configurations; 5 queries; top 20; 303 judged pairs.
Unjudged: 0 occurrences (0 in top 20). See unjudged.csv for document IDs and ranks.
Frozen reference ranks checked: 600; historical metric values checked: 612 (four-decimal tolerance).
Optional pytrec_eval cross-check: 0 values; available: False.

## Methodology

Explicit TREC ranks define order; only ranks 1–20 contribute. All configurations use every query in the common qrels.
P@k = relevant hits in the first k / k. AP = sum of precision at relevant ranks through rank 20 / all relevant documents in that query's judged pool (not min(pool size, 20)).
MAP is the unweighted mean of AP across queries. RR is 1 / first relevant rank within the top 20 (zero if none); MRR is its query mean.
Recall denominators use the entire common judged pool. This is pool-relative recall, not exhaustive collection recall. AP/MAP also depend on that pool; adding judgments requires rerunning every configuration.
11-point precision uses max precision at observed recall >= each level 0.0, 0.1, ..., 1.0, or zero when unreachable. Curves average these values across queries. It is not AP or a continuous AUC.
Unjudged documents are U; top-20 U blocks all metric/plot publication. Queries with no relevant judgments have AP/recall/PR zero and remain in macro means.

## Errors

None.

## Warnings

None.
