#!/usr/bin/env python3
"""Export frozen, judged rankings to TREC format without re-querying Solr."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('csv', type=Path)
parser.add_argument('--output', type=Path, default=Path('runs/final'))
args = parser.parse_args()
qrels = {}
runs = defaultdict(list)
with args.csv.open(newline='', encoding='utf-8-sig') as f:
    for row in csv.DictReader(f):
        q = str(int(row['query'].lower().removeprefix('q')))
        d = row['doc_id'].strip()
        c = row['config'].strip()
        rank = int(row['rank'])
        rel = int(row['relevance'])
        if rel not in (0, 1):
            raise ValueError(f'Invalid relevance: {row}')
        if (q, d) in qrels and qrels[q, d] != rel:
            raise ValueError(f'Conflicting judgments: {q}, {d}')
        qrels[q, d] = rel
        runs[c, q].append((rank, d))
configs = sorted({c for c, q in runs})
queries = sorted({q for c, q in runs}, key=int)
for c in configs:
    for q in queries:
        ranking = sorted(runs[c, q])
        if [r for r, d in ranking] != list(range(1, 21)):
            raise ValueError(f'Expected ranks 1–20: {c}/{q}')
        if len({d for r, d in ranking}) != 20:
            raise ValueError(f'Duplicate documents: {c}/{q}')
args.output.mkdir(parents=True, exist_ok=True)
with (args.output / 'qrels.txt').open('w', encoding='utf-8') as f:
    for (q, d), rel in sorted(qrels.items(), key=lambda item: (int(item[0][0]), item[0][1])):
        f.write(f'{q} 0 {d} {rel}\n')
for c in configs:
    with (args.output / f'{c}.trec').open('w', encoding='utf-8') as f:
        for q in queries:
            for rank, d in sorted(runs[c, q]):
                # Strictly decreasing synthetic scores preserve the recorded ranking.
                f.write(f'{q} Q0 {d} {rank} {21-rank} {c}\n')
print(f'{len(qrels)} judged pairs; {sum(qrels.values())} relevant')
for q in queries:
    values = [v for (qid, d), v in qrels.items() if qid == q]
    print(f'Q{int(q)}: {sum(values)}/{len(values)} relevant')
print(f'{len(configs)} runs exported to {args.output}')
