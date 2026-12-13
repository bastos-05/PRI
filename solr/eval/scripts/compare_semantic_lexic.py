import csv
import json

with open("judgments.csv", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    fields = reader.fieldnames
    rows = list(reader)

def key(query, doc_id):
    return (
        int(str(query).lower().removeprefix("q")),
        str(doc_id)
    )

known = {}

for row in rows:
    k = key(row["query"], row["doc_id"])
    relevance = row["relevance"].strip()

    if relevance not in ("0", "1"):
        raise ValueError(f"Invalid relevance: {k}")

    if k in known and known[k] != relevance:
        raise ValueError(f"Conflicting judgments: {k}")

    known[k] = relevance

with open("semantic_results.json") as f:
    results = json.load(f)

reused = 0
pending = 0

for qid, result in results.items():
    for rank, doc in enumerate(
        result["response"]["docs"], start=1
    ):
        relevance = known.get(key(qid, doc["id"]), "")

        rows.append({
            "query": f"q{int(qid):02d}",
            "config": "C",
            "rank": rank,
            "doc_id": doc["id"],
            "title": doc["title"],
            "relevance": relevance
        })

        if relevance:
            reused += 1
        else:
            pending += 1

with open("judgments_extended.csv", "w", newline="",
          encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)

print(f"Reused judgments: {reused}")
print(f"Pending judgments: {pending}")