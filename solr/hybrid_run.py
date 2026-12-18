"""Setup E: hybrid retrieval = Reciprocal Rank Fusion (RRF) of lexical setup B and dense retrieval.

Lexical side : the Boolean + synonym query of solr/eval/config/queries_b (Configuration B).
Dense side   : kNN on the `embedding` field, with the NATURAL-LANGUAGE query of
               solr/eval/config/queries_a (same input as the semantic Configuration C).
Fusion       : score(d) = sum over rankings of  w / (k + rank(d)),  k = 60.

The top DEPTH documents of each side are fused and the top ROWS documents are kept.
Results are printed and written to solr/eval/runs/<name>/<query id>.json (default name: E),
which solr/judgements.py then pools as a new setup.

IMPORTANT: the query embeddings must come from the same model AND the same document-vector
recipe as Configuration C (all-MiniLM-L6-v2, chunked + mean-pooled + L2-normalised). If the index
holds other vectors, the dense side of E will not match Configuration C.

Usage: python solr/hybrid_run.py [rows] [--name E] [--w-dense 1.0] [--w-lex 1.0] [--depth 50] [--k 60]
"""
import argparse
import json
import urllib.request
from pathlib import Path

from sentence_transformers import SentenceTransformer

CORE = "http://127.0.0.1:8983/solr/pri/select"
CONFIG = Path(__file__).parent / "eval" / "config"
RUNS = Path(__file__).parent / "eval" / "runs"

parser = argparse.ArgumentParser()
parser.add_argument("rows", nargs="?", type=int, default=20)
parser.add_argument("--name", default="E")
parser.add_argument("--w-dense", type=float, default=1.0)
parser.add_argument("--w-lex", type=float, default=1.0)
parser.add_argument("--depth", type=int, default=50)
parser.add_argument("--k", type=int, default=60)
args = parser.parse_args()


def solr(body):
    request = urllib.request.Request(
        CORE, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)["response"]


def lexical_search(body):
    body = dict(body)
    body["limit"] = args.depth
    body["fields"] = "id, title, score"
    return solr(body)["docs"]


def dense_search(text, flt, model):
    vector = model.encode(text, normalize_embeddings=True).tolist()
    body = {
        "query": f"{{!knn f=embedding topK={args.depth}}}{json.dumps(vector)}",
        "fields": "id, title, score",
        "limit": args.depth,
    }
    if flt:
        body["filter"] = flt  # pre-filter, same temporal constraint as the lexical side
    return solr(body)["docs"]


def rrf(lexical, dense):
    fused = {}
    for name, ranking, weight in (("lexical", lexical, args.w_lex), ("dense", dense, args.w_dense)):
        for rank, doc in enumerate(ranking, 1):
            entry = fused.setdefault(
                doc["id"],
                {"id": doc["id"], "title": doc["title"], "score": 0.0,
                 "rank_lexical": None, "rank_dense": None},
            )
            entry["score"] += weight / (args.k + rank)
            entry[f"rank_{name}"] = rank
    return sorted(fused.values(), key=lambda d: -d["score"])


def main():
    model = SentenceTransformer("all-MiniLM-L6-v2")
    out = RUNS / args.name
    out.mkdir(parents=True, exist_ok=True)

    for lex_file in sorted((CONFIG / "queries_b").glob("*.json")):
        qid = lex_file.stem
        lex_body = json.loads(lex_file.read_text(encoding="utf-8"))
        nl_file = CONFIG / "queries_a" / f"{qid}.json"
        nl_text = json.loads(nl_file.read_text(encoding="utf-8"))["query"] if nl_file.exists() else lex_body["query"]

        lexical = lexical_search(lex_body)
        dense = dense_search(nl_text, lex_body.get("filter"), model)
        hybrid = rrf(lexical, dense)[: args.rows]

        (out / f"{qid}.json").write_text(json.dumps(hybrid, indent=2, ensure_ascii=False), encoding="utf-8")

        print(f"\n{qid} | setup {args.name} | dense input: {nl_text}")
        for rank, d in enumerate(hybrid, 1):
            print(f"  {rank:2}. {d['title']}  [id {d['id']}]  ({d['score']:.4f})  "
                  f"[B: {d['rank_lexical']}, C: {d['rank_dense']}]")


if __name__ == "__main__":
    main()