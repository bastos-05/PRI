"""Run setups C (dense only) and D (hybrid: lexical B + dense, fused with RRF).

The queries, filters and the lexical configuration are read from the same JSON files
as the other setups (solr/eval/config/queries_b), so every setup answers exactly the
same information needs.

Setup C: kNN search on the `embedding` field (all-MiniLM-L6-v2), same filter as B.
Setup D: Reciprocal Rank Fusion of the top DEPTH results of setup B and setup C.

Results are printed and also written to solr/eval/runs/<SETUP>/<query id>.json.

Usage: python solr/hybrid_run.py [rows]
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

from sentence_transformers import SentenceTransformer

CORE = "http://127.0.0.1:8983/solr/pri/select"
ROWS = int(sys.argv[1]) if len(sys.argv) > 1 else 20
CONFIG = Path(__file__).parent / "eval" / "config"
RUNS = Path(__file__).parent / "eval" / "runs"

LEXICAL_DIR = CONFIG / "queries_b"   # lexical side of the hybrid
DEPTH = 50                           # candidates taken from each side before fusion
RRF_K = 60                           # standard RRF constant


def solr(body):
    request = urllib.request.Request(
        CORE, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)["response"]


def embedding_text(query):
    """Strip Solr syntax (AND/OR/NOT, quotes, brackets, ~ and ^) before embedding."""
    text = re.sub(r"\b(AND|OR|NOT)\b", " ", query)
    text = re.sub(r'[()"~^+\-]', " ", text)
    return re.sub(r"\s+", " ", text).strip()


def lexical_search(body):
    body = dict(body)
    body["limit"] = DEPTH
    body["fields"] = "id, title, score"
    return solr(body)["docs"]


def dense_search(body, model):
    vector = model.encode(embedding_text(body["query"]), normalize_embeddings=True).tolist()
    dense_body = {
        "query": f"{{!knn f=embedding topK={DEPTH}}}{json.dumps(vector)}",
        "fields": "id, title, score",
        "limit": DEPTH,
    }
    if body.get("filter"):
        dense_body["filter"] = body["filter"]  # applied as a pre-filter on the kNN search
    return solr(dense_body)["docs"]


def rrf(lexical, dense):
    fused = {}
    for name, ranking in (("lexical", lexical), ("dense", dense)):
        for rank, doc in enumerate(ranking, 1):
            entry = fused.setdefault(
                doc["id"],
                {"id": doc["id"], "title": doc["title"], "score": 0.0,
                 "rank_lexical": None, "rank_dense": None},
            )
            entry["score"] += 1.0 / (RRF_K + rank)
            entry[f"rank_{name}"] = rank
    return sorted(fused.values(), key=lambda d: -d["score"])


def save(setup, query_id, docs):
    folder = RUNS / setup
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{query_id}.json").write_text(
        json.dumps(docs, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def show(query_id, setup, query, docs):
    print(f"\n{query_id} | setup {setup} | {query}")
    for rank, doc in enumerate(docs[:ROWS], 1):
        extra = ""
        if "rank_lexical" in doc:
            extra = f"  [B: {doc['rank_lexical']}, C: {doc['rank_dense']}]"
        print(f"  {rank:2}. {doc['title']}  [id {doc['id']}]  ({doc['score']:.4f}){extra}")


def main():
    model = SentenceTransformer("all-MiniLM-L6-v2")

    for query_file in sorted(LEXICAL_DIR.glob("*.json")):
        query_id = query_file.stem
        body = json.loads(query_file.read_text(encoding="utf-8"))

        lexical = lexical_search(body)
        dense = dense_search(body, model)
        hybrid = rrf(lexical, dense)

        dense_docs = [{"id": d["id"], "title": d["title"], "score": d["score"]} for d in dense]

        save("C", query_id, dense_docs[:ROWS])
        save("D", query_id, hybrid[:ROWS])

        show(query_id, "C", body["query"], dense_docs)
        show(query_id, "D", body["query"], hybrid)


if __name__ == "__main__":
    main()