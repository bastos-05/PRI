"""Pool the top results of every setup for every query into one CSV for manual judging.
Setups A, B... are run against Solr from config/queries_*; setups C, D... (dense / hybrid)
are read from eval/runs/<SETUP>/<query id>.json, written by hybrid_run.py.
Existing relevance grades in judgments.csv are kept (matched by query id, query text and doc id);
a timestamped backup (judgments.csv.<time>.bak) is written before every run.
If a setup exists both in config/queries_<X> and in eval/runs/<X>, the run files win.
Pass `--qrels` to export relevant doc_ids (1 or 2) from judgments.csv to config/qrels/.
"""
import csv
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

CORE = "http://127.0.0.1:8983/solr/pri/select"
SNIPPET = 400
CONFIG = Path(__file__).parent / "eval" / "config"
RUNS = Path(__file__).parent / "eval" / "runs"
OUT = Path(__file__).parent / "eval" / "judgments.csv"

if "--qrels" in sys.argv:
    with OUT.open("r", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    (CONFIG / "qrels").mkdir(parents=True, exist_ok=True)
    for qid in sorted({r["query_id"] for r in rows}):
        rel = [r["doc_id"] for r in rows if r["query_id"] == qid and r["relevance"].strip() in ("1", "2")]
        (CONFIG / "qrels" / f"{qid}.txt").write_text("\n".join(rel) + ("\n" if rel else ""), encoding="utf-8")
        print(f"{qid}.txt: {len(rel)} relevant docs")
    raise SystemExit(0)

ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 20 # how many results to take per query and setup


def solr(body):
    req = urllib.request.Request(
        CORE, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["response"]["docs"]


# keep the grades already given
old_grades = {}
if OUT.exists():
    with OUT.open("r", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("relevance") or "").strip():
                old_grades[(r["query_id"], r["query"], r["doc_id"])] = r["relevance"].strip()
    shutil.copy(OUT, OUT.with_name(f"{OUT.name}.{time.strftime('%Y%m%d-%H%M%S')}.bak"))

run_setups = sorted(d for d in RUNS.iterdir() if d.is_dir()) if RUNS.exists() else []
run_names = {d.name.upper() for d in run_setups}
all_config = sorted(d for d in CONFIG.glob("queries_*") if d.is_dir())
solr_setups = [d for d in all_config if d.name.split("_", 1)[1].upper() not in run_names]
for d in all_config:
    if d not in solr_setups:
        print(f"Skipping config/{d.name}: eval/runs/{d.name.split('_', 1)[1].upper()} is used instead")
names = [d.name.split("_", 1)[1].upper() for d in solr_setups] + [d.name.upper() for d in run_setups]
query_ids = sorted({f.stem for d in solr_setups for f in d.glob("*.json")})

rows = []
kept = 0
for qid in query_ids:
    pool = {}
    query_text = ""

    def add(docs, name):
        for rank, d in enumerate(docs[:ROWS], 1):
            entry = pool.setdefault(d["id"], {
                "query_id": qid,
                "query": query_text,
                "doc_id": d["id"],
                "title": d["title"],
                "url": f"https://en.wikipedia.org/?curid={d['id']}",
                "snippet": " ".join((d.get("text") or "").split())[:SNIPPET],
                **{f"rank_{n}": "" for n in names},
                "relevance": "",
            })
            entry[f"rank_{name}"] = rank

    for setup_dir in solr_setups:
        name = setup_dir.name.split("_", 1)[1].upper()
        path = setup_dir / f"{qid}.json"
        if not path.exists():
            continue
        body = json.loads(path.read_text(encoding="utf-8"))
        if not query_text:  # the first setup gives the query text
            query_text = body["query"]
        body["fields"] = "id, title, score, text"
        body["limit"] = ROWS
        add(solr(body), name)

    for run_dir in run_setups:
        path = run_dir / f"{qid}.json"
        if path.exists():
            add(json.loads(path.read_text(encoding="utf-8")), run_dir.name.upper())

    # documents that only came from a run file have no snippet yet
    missing = [e["doc_id"] for e in pool.values() if not e["snippet"]]
    if missing:
        fetched = solr({"query": "*:*", "filter": "id:(" + " ".join(missing) + ")",
                        "fields": "id, text", "limit": len(missing)})
        for d in fetched:
            pool[d["id"]]["snippet"] = " ".join((d.get("text") or "").split())[:SNIPPET]

    for e in pool.values():
        grade = old_grades.get((qid, query_text, e["doc_id"]))
        if grade:
            e["relevance"] = grade
            kept += 1

    rows.extend(sorted(pool.values(), key=lambda e: min(
        (e[f"rank_{n}"] for n in names if e[f"rank_{n}"] != ""), default=999)))
    ungraded = sum(1 for e in pool.values() if not e["relevance"])
    print(f"{qid}: {len(pool)} unique documents, {ungraded} still to judge | {query_text}")

OUT.parent.mkdir(parents=True, exist_ok=True)
with OUT.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
print(f"\nWrote {len(rows)} rows to {OUT} ({kept} existing grades kept)")