


    
  
import argparse
import numpy as np
import requests
from sentence_transformers import SentenceTransformer

MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
DIMENSION = 384
CHUNK_SIZE = 192
OVERLAP = 32
TITLE_SIZE = 32


def chunks(tokenizer, title, text):
    title_ids = tokenizer.encode(title, add_special_tokens=False, verbose=False)
    prefix = tokenizer.decode(title_ids[:TITLE_SIZE], skip_special_tokens=True)
    ids = tokenizer.encode(text, add_special_tokens=False, verbose=False)
    if not ids:
        return [prefix] if prefix.strip() else []
    result = []
    for start in range(0, len(ids), CHUNK_SIZE - OVERLAP):
        part = tokenizer.decode(ids[start:start + CHUNK_SIZE], skip_special_tokens=True)
        result.append(f'{prefix}\n{part}')
        if start + CHUNK_SIZE >= len(ids):
            break
    return result


def embed_documents(model, documents, batch_size):
    passages, spans = [], []
    for doc in documents:
        parts = chunks(model.tokenizer, doc['title'], doc['text'])
        if not parts:
            raise ValueError(f'Empty article: {doc["id"]}')
        spans.append((len(passages), len(passages) + len(parts)))
        passages.extend(parts)
    embeddings = model.encode(passages, batch_size=batch_size,
                              normalize_embeddings=True, convert_to_numpy=True,
                              show_progress_bar=False)
    updates = []
    for doc, (start, end) in zip(documents, spans):
        vector = embeddings[start:end].mean(axis=0)
        norm = np.linalg.norm(vector)
        if vector.shape != (DIMENSION,) or not np.isfinite(vector).all() or norm == 0:
            raise ValueError(f'Invalid vector: {doc["id"]}')
        updates.append({'id': doc['id'], '_version_': doc['_version_'],
                        'embedding': {'set': (vector / norm).tolist()}})
    return updates


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--limit', type=int, help='Maximum new documents to embed')
    mode.add_argument('--all', action='store_true', help='Embed all remaining documents')
    parser.add_argument('--core', default='http://localhost:8983/solr/pri')
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--page-size', type=int, default=32)
    parser.add_argument('--device', default=None)
    args = parser.parse_args()
    if (args.limit is not None and args.limit < 1) or min(args.batch_size, args.page_size) < 1:
        parser.error('Sizes must be positive')
    core = args.core.rstrip('/')
    session = requests.Session()

    def get(path, params=None):
        response = session.get(core + path, params=params, timeout=120)
        response.raise_for_status()
        return response.json()

    def post(path, payload):
        response = session.post(core + path, json=payload, timeout=600)
        if not response.ok:
            print(response.text)
        response.raise_for_status()

    field = get('/schema/fields/embedding')['field']
    field_type = get('/schema/fieldtypes/' + field['type'])['fieldType']
    if (field.get('stored') is not True or field.get('indexed') is not True
            or int(field_type.get('vectorDimension', 0)) != DIMENSION
            or field_type.get('similarityFunction') != 'cosine'):
        raise ValueError('Expected a stored, indexed 384-dimensional cosine vector field')
    model = SentenceTransformer(MODEL, device=args.device)
    if model.get_sentence_embedding_dimension() != DIMENSION:
        raise ValueError('Unexpected embedding dimension')

    cursor = '*'
    processed = skipped = 0
    while True:
        result = get('/select', {'q': '*:*', 'sort': 'id asc', 'cursorMark': cursor,
                                 'rows': args.page_size, 'fl': 'id,title,text,_version_,embedding', 'wt': 'json'})
        docs = result['response']['docs']
        if not docs:
            break
        pending = [doc for doc in docs if not doc.get('embedding')]
        skipped += len(docs) - len(pending)
        if args.limit is not None:
            pending = pending[:args.limit - processed]
        if pending:
            updates = embed_documents(model, pending, args.batch_size)
            post('/update', updates)
            processed += len(updates)
            print(f'Embedded: {processed} | Already indexed: {skipped} | Last ID: {pending[-1]["id"]}', flush=True)
        next_cursor = result['nextCursorMark']
        if next_cursor == cursor or (args.limit is not None and processed >= args.limit):
            break
        cursor = next_cursor
    post('/update?commit=true', {})
    print(f'Done. New embeddings: {processed}; skipped: {skipped}')


if __name__ == '__main__':
    main()