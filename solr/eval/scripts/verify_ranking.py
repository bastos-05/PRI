import csv
from pathlib import Path

expected = {}
actual = {}

with open("judgments.csv", encoding="utf-8-sig") as file:
    for row in csv.DictReader(file):
        config = row["config"].strip().upper()
        qid = int(row["query"].lower().removeprefix("q"))
        rank = int(row["rank"])

        expected[config, qid, rank] = row["doc_id"].strip()

for config in ("A", "B"):
    path = Path(f"run_{config.lower()}.txt")

    for line in path.read_text().splitlines():
        qid, _, doc_id, rank, score, _ = line.split()

        actual[config, int(qid), int(rank)] = doc_id

differences = 0

for key in sorted(expected.keys() | actual.keys()):
    old = expected.get(key)
    new = actual.get(key)

    if old != new:
        print(f"{key}: expected={old}, actual={new}")
        differences += 1

print(f"Expected results: {len(expected)}")
print(f"Actual results:   {len(actual)}")
print(f"Differences:      {differences}")

if differences:
    print("FAIL: Rankings have changed.")
    raise SystemExit(1)

print("PASS: Rankings match exactly.")