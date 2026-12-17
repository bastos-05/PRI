"""Index passage-level (multi-vector) embeddings into the `pri_chunks` Solr core.

Uses the exact same model and chunking parameters as `load_embeddings.py`
(all-MiniLM-L6-v2, 192 tokens, overlap 32, 32-token title prefix), but stores
each passage as its own document in `pri_chunks` instead of averaging chunks.

Usage:
    python solr/load_chunks.py --limit 200
    python solr/load_chunks.py --all
"""
import argparse
import time
from pathlib import Path

import numpy as np
import requests
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parent.parent
LOCAL_MODEL = ROOT / "models" / "all-MiniLM-L6-v2"
MODEL = str(LOCAL_MODEL) if LOCAL_MODEL.exists() else "sentence-transformers/all-MiniLM-L6-v2"

DIMENSION = 384
CHUNK_SIZE = 192
OVERLAP = 32
TITLE_SIZE = 32


def chunks(tokenizer, title, text):
    title_ids = tokenizer.encode(title, add_special_tokens=False)
    prefix = tokenizer.decode(title_ids[:TITLE_SIZE], skip_special_tokens=True)
    ids = tokenizer.encode(text or "", add_special_tokens=False)
    if not ids:
        return [prefix] if prefix.strip() else []
    result = []
    for start in range(0, len(ids), CHUNK_SIZE - OVERLAP):
        part = tokenizer.decode(ids[start:start + CHUNK_SIZE], skip_special_tokens=True)
        result.append(f"{prefix}\n{part}")
        if start + CHUNK_SIZE >= len(ids):
            break
    return result


def build_chunk_docs(model, articles, batch_size):
    passages, meta = [], []
    for doc in articles:
        parts = chunks(model.tokenizer, doc["title"], doc.get("text", ""))
        if not parts:
            continue
        years = doc.get("year") or []
        for idx, passage in enumerate(parts):
            passages.append(passage)
            meta.append((str(doc["id"]), idx, doc["title"], passage, years))

    if not passages:
        return []

    embeddings = model.encode(
        passages,
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )

    docs = []
    for (parent_id, idx, title, passage, years), vec in zip(meta, embeddings):
        if vec.shape != (DIMENSION,) or not np.isfinite(vec).all():
            raise ValueError(f"Invalid vector for {parent_id}#{idx}")
        item = {
            "id": f"{parent_id}#{idx}",
            "parent_id": parent_id,
            "chunk_index": idx,
            "title": title,
            "chunk_text": passage,
            "embedding": vec.tolist(),
        }
        if years:
            item["year"] = years
        docs.append(item)
    return docs


def already_indexed(session, target_core, parent_ids):
    if not parent_ids:
        return set()
    fq = "parent_id:(" + " OR ".join(f'"{pid}"' for pid in parent_ids) + ")"
    res = session.get(
        f"{target_core}/select",
        params={"q": "chunk_index:0", "fq": fq, "fl": "parent_id", "rows": len(parent_ids), "wt": "json"},
        timeout=60,
    )
    res.raise_for_status()
    return {str(d["parent_id"]) for d in res.json()["response"]["docs"]}


def post_chunks(session, target_core, chunk_docs, upload_batch=1000):
    for i in range(0, len(chunk_docs), upload_batch):
        res = session.post(f"{target_core}/update", json=chunk_docs[i:i + upload_batch], timeout=600)
        if not res.ok:
            print(res.text)
        res.raise_for_status()


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--limit", type=int, help="Maximum new articles to chunk and index")
    mode.add_argument("--all", action="store_true", help="Chunk and index all remaining articles")
    parser.add_argument("--source-core", default="http://localhost:8983/solr/pri")
    parser.add_argument("--target-core", default="http://localhost:8983/solr/pri_chunks")
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--page-size", type=int, default=200)
    parser.add_argument("--device", default=None)
    parser.add_argument("--clear", action="store_true", help="Clear pri_chunks before indexing")
    args = parser.parse_args()

    source_core = args.source_core.rstrip("/")
    target_core = args.target_core.rstrip("/")
    session = requests.Session()

    if args.clear:
        session.post(f"{target_core}/update?commit=true", json={"delete": {"query": "*:*"}}, timeout=120).raise_for_status()
        print("Cleared pri_chunks.")

    model = SentenceTransformer(MODEL, device=args.device)
    print(f"Model: {MODEL} | Device: {model.device}", flush=True)

    started = time.perf_counter()
    cursor = "*"
    articles_done = chunks_done = skipped = 0

    while True:
        res = session.get(
            f"{source_core}/select",
            params={
                "q": "*:*",
                "sort": "id asc",
                "cursorMark": cursor,
                "rows": args.page_size,
                "fl": "id,title,text,year",
                "wt": "json",
            },
            timeout=120,
        )
        res.raise_for_status()
        data = res.json()
        docs = data["response"]["docs"]
        if not docs:
            break

        done_ids = already_indexed(session, target_core, [str(d["id"]) for d in docs])
        pending = [d for d in docs if str(d["id"]) not in done_ids]
        skipped += len(docs) - len(pending)

        if args.limit is not None:
            pending = pending[: args.limit - articles_done]

        if pending:
            chunk_docs = build_chunk_docs(model, pending, args.batch_size)
            post_chunks(session, target_core, chunk_docs)
            articles_done += len(pending)
            chunks_done += len(chunk_docs)
            elapsed = time.perf_counter() - started
            rate = chunks_done / elapsed if elapsed else 0.0
            print(
                f"Articles: {articles_done} (+{skipped} skipped) | Chunks: {chunks_done} "
                f"| {rate:.0f} chunks/s | Elapsed: {elapsed:.1f}s",
                flush=True,
            )

        next_cursor = data["nextCursorMark"]
        if next_cursor == cursor or (args.limit is not None and articles_done >= args.limit):
            break
        cursor = next_cursor

    session.post(f"{target_core}/update?commit=true", json={}, timeout=600).raise_for_status()
    total_s = time.perf_counter() - started
    print(f"Done! New articles: {articles_done}, chunks: {chunks_done}, skipped: {skipped} in {total_s:.1f}s")


if __name__ == "__main__":
    main()
