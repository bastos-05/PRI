"""Run multi-vector passage retrieval against the `pri_chunks` Solr core.

Encodes the 5 natural-language evaluation queries with `all-MiniLM-L6-v2`
(matching Setup C), retrieves the top-K passages via Solr kNN (with the Q3
year filter), and aggregates passage scores per article (`parent_id`) under
three variants for ablation:
  - MV1 (MaxP):      maximum passage score
  - MV2 (Top3Mean):  mean of up to the top 3 passage scores
  - MV3 (MeanAll):   mean of all retrieved passage scores for the article

Saves JSON runs (matching `runs/cross_encoder/*.json`) and TREC run files
(`*.trec`) to `solr/eval/runs/multi_vector/`.

Usage:
    python solr/multivector_run.py
    python solr/multivector_run.py --top-k 400 --limit 20
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean
from time import perf_counter

import requests
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent.parent
LOCAL_MODEL = ROOT / "models" / "all-MiniLM-L6-v2"
MODEL = str(LOCAL_MODEL) if LOCAL_MODEL.exists() else "sentence-transformers/all-MiniLM-L6-v2"

CORE = "http://localhost:8983/solr/pri_chunks/select"
QUESTIONS = [
    "Which bridges collapsed while they were still under construction?",
    "Which train crashes were caused by signalling failures?",
    "What major oil spills happened between 1980 and 2000?",
    "Which dams failed and flooded towns or villages downstream?",
    "Which train crashes were caused by bridge collapses?",
]


def search_chunks(session, vector, top_k, qid, exclude_lists=False):
    vec_str = json.dumps(vector, separators=(",", ":"))
    payload = {
        "query": f"{{!knn f=embedding topK={top_k}}}{vec_str}",
        "fields": "id,parent_id,chunk_index,title,chunk_text,score",
        "limit": top_k,
        "params": {"sort": "score desc,id asc"},
    }
    fq = []
    if qid == 3:
        fq.append("year:[1980 TO 2000]")
    if exclude_lists:
        fq.append('-title:"List of"')
        fq.append('-title:"Lists of"')
    if fq:
        payload["filter"] = fq
    res = session.post(CORE, json=payload, timeout=120)
    res.raise_for_status()
    return res.json()["response"]["docs"]


def aggregate(chunk_docs, limit):
    grouped = defaultdict(list)
    for doc in chunk_docs:
        grouped[str(doc["parent_id"])].append(doc)

    variants = {"MV1": [], "MV2": [], "MV3": []}
    for parent_id, parts in grouped.items():
        parts.sort(key=lambda d: (-float(d["score"]), int(d["chunk_index"])))
        scores = [float(d["score"]) for d in parts]
        best = parts[0]

        base = {
            "id": parent_id,
            "title": best["title"],
            "matched_chunks": len(parts),
            "best_chunk_index": int(best["chunk_index"]),
            "best_passage": best.get("chunk_text", ""),
            "best_passage_score": float(best["score"]),
        }
        variants["MV1"].append({**base, "score": scores[0]})
        variants["MV2"].append({**base, "score": mean(scores[:3])})
        variants["MV3"].append({**base, "score": mean(scores)})

    for name in variants:
        variants[name].sort(key=lambda d: (-d["score"], -d["best_passage_score"], d["id"]))
        variants[name] = variants[name][:limit]
    return variants


def load_known_qrels(path):
    known = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 4:
                known.add((int(parts[0]), parts[2]))
    return known


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--top-k", type=int, default=400, help="Number of chunks to retrieve per query")
    parser.add_argument("--limit", type=int, default=20, help="Final top articles per query")
    parser.add_argument("--exclude-lists", action="store_true", help="Filter out Wikipedia 'List(s) of' aggregator pages")
    parser.add_argument("--device", default=None)
    parser.add_argument("--output", type=Path, default=ROOT / "solr/eval/runs/multi_vector")
    args = parser.parse_args()

    model = SentenceTransformer(MODEL, device=args.device)
    session = requests.Session()
    known = load_known_qrels(ROOT / "solr/eval/runs/final/qrels.txt")

    outputs = {name: {} for name in ("MV1", "MV2", "MV3")}
    for qid, query in enumerate(QUESTIONS, 1):
        t0 = perf_counter()
        vector = model.encode(query, normalize_embeddings=True, convert_to_numpy=True).tolist()
        chunk_docs = search_chunks(session, vector, args.top_k, qid, exclude_lists=args.exclude_lists)
        ranked = aggregate(chunk_docs, args.limit)
        dt_ms = (perf_counter() - t0) * 1000
        unique_docs = len({str(d["parent_id"]) for d in chunk_docs})
        print(f"\nQ{qid}: {query} ({len(chunk_docs)} chunks -> {unique_docs} unique docs, {dt_ms:.1f} ms)")
        for name in ("MV1", "MV2", "MV3"):
            outputs[name][str(qid)] = {"response": {"docs": ranked[name]}}
            unjudged = sum(1 for d in ranked[name] if (qid, str(d["id"])) not in known)
            top3 = " | ".join(d["title"] for d in ranked[name][:3])
            print(f"  {name} (unjudged in top {args.limit}: {unjudged}): {top3}")

    args.output.mkdir(parents=True, exist_ok=True)
    for name, run in outputs.items():
        json_path = args.output / f"{name}.json"
        json_path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        trec_path = args.output / f"{name}.trec"
        lines = []
        for qid in range(1, 6):
            for rank, doc in enumerate(run[str(qid)]["response"]["docs"], 1):
                lines.append(f"{qid} Q0 {doc['id']} {rank} {doc['score']:.6f} {name}")
        trec_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Saved: {json_path} and {trec_path}")


if __name__ == "__main__":
    main()
