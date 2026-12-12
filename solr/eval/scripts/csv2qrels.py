import csv
from pathlib import Path
from collections import defaultdict

judgments = defaultdict(dict)

with open("judgments.csv", encoding="utf-8-sig") as file:
    for row in csv.DictReader(file):
        qid = f"{int(row['query'].lower().removeprefix('q')):04d}"
        doc_id = row["doc_id"].strip()
        relevance = int(row["relevance"])

        if relevance not in (0, 1):
            raise ValueError(f"Invalid relevance: {relevance}")

        previous = judgments[qid].get(doc_id)

        if previous is not None and previous != relevance:
            raise ValueError(
                f"Conflicting judgments: {qid}, {doc_id}"
            )

        judgments[qid][doc_id] = relevance

output = Path("config/qrels_m3")
output.mkdir(parents=True, exist_ok=True)

for qid, documents in sorted(judgments.items()):
    relevant = sorted(
        doc_id
        for doc_id, relevance in documents.items()
        if relevance == 1
    )

    (output / f"{qid}.txt").write_text(
        "".join(f"{doc_id}\n" for doc_id in relevant)
    )

    print(f"Q{qid}: {len(relevant)}/{len(documents)} relevant")

print("Total judged:", sum(map(len, judgments.values())))
print("Total relevant:", sum(
    sum(d.values()) for d in judgments.values()
))