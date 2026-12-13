


    
  
import argparse
import json
import math
from pathlib import Path
from statistics import mean
from time import perf_counter

import requests

ROOT = Path(__file__).resolve().parent
SOLR = 'http://localhost:8983/solr/pri/select'
MODEL = 'cross-encoder/ms-marco-MiniLM-L6-v2'
QUESTIONS = [
    'Which bridges collapsed while they were still under construction?',
    'Which train crashes were caused by signalling failures?',
    'What major oil spills happened between 1980 and 2000?',
    'Which dams failed and flooded towns or villages downstream?',
    'Which train crashes were caused by bridge collapses?',
]


def retrieve(qid, depth):
    path = ROOT / 'eval/config/queries_b' / f'{qid:04d}.json'
    payload = json.loads(path.read_text())
    payload.update(limit=depth, offset=0, fields='id,title,text,score')
    for key in ('rows', 'start', 'fl'):
        payload.get('params', {}).pop(key, None)
    response = requests.post(SOLR, json=payload, timeout=120)
    response.raise_for_status()
    return response.json()['response']['docs']


def passages(tokenizer, query, title, text):
    def encode(s):
        return tokenizer.encode(s, add_special_tokens=False, verbose=False)

    prefix = tokenizer.decode(encode(title)[:32], skip_special_tokens=True)
    tokens = encode(text)
    parts = []
    for start in range(0, max(1, len(tokens)), 160):
        body = tokenizer.decode(tokens[start:start + 192], skip_special_tokens=True)
        passage = (prefix + '\n' + body).strip()
        if len(encode(query)) + len(encode(passage)) + tokenizer.num_special_tokens_to_add(pair=True) > 512:
            raise ValueError('Query and passage exceed 512 tokens')
        parts.append(passage)
        if start + 192 >= len(tokens):
            break
    return parts


def rerank(model, query, docs, limit, batch_size):
    pairs, spans = [], []
    for doc in docs:
        parts = passages(model.tokenizer, query, doc['title'], doc['text'])
        spans.append((len(pairs), len(pairs) + len(parts)))
        pairs.extend((query, part) for part in parts)

    print(f'  {len(docs)} candidates, {len(pairs)} query-passage pairs', flush=True)
    scores = [float(s) for s in model.predict(pairs, batch_size=batch_size, show_progress_bar=True)] if pairs else []
    if len(scores) != len(pairs) or not all(math.isfinite(s) for s in scores):
        raise ValueError('Invalid cross-encoder scores')

    runs = {name: [] for name in ('D1', 'D2', 'D3')}
    for rank, (doc, (start, end)) in enumerate(zip(docs, spans), 1):
        values = scores[start:end]
        best = max(range(len(values)), key=values.__getitem__)
        variants = {'D1': (values[0], 0), 'D2': (values[best], best),
                    'D3': (mean(sorted(values, reverse=True)[:3]), best)}
        for name, (score, evidence) in variants.items():
            runs[name].append({
                'id': doc['id'], 'title': doc['title'], 'score': score,
                'lexical_score': doc['score'], 'lexical_rank': rank,
                'passage_count': len(values), 'best_passage': pairs[start + evidence][1],
                'best_passage_score': values[evidence],
            })

    for name in runs:
        runs[name].sort(key=lambda d: (-d['score'], d['lexical_rank']))
        runs[name] = runs[name][:limit]
    return runs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--query-id', type=int, choices=range(1, 6))
    parser.add_argument('--depth', type=int, default=100)
    parser.add_argument('--limit', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=32)
    parser.add_argument('--device', default=None)
    parser.add_argument('--output', type=Path, default=ROOT / 'eval/runs/cross_encoder')
    args = parser.parse_args()
    if not 1 <= args.limit <= args.depth or args.batch_size < 1:
        parser.error('Require 1 <= limit <= depth and batch-size >= 1')

    from sentence_transformers import CrossEncoder
    model = CrossEncoder(MODEL, max_length=512, device=args.device)
    print(f'Model: {MODEL}; device: {model.device}')
    output = {name: {} for name in ('D1', 'D2', 'D3')}
    for qid in [args.query_id] if args.query_id else range(1, 6):
        start = perf_counter()
        query = QUESTIONS[qid - 1]
        print(f'Q{qid}: {query}', flush=True)
        docs = retrieve(qid, args.depth)
        rankings = rerank(model, query, docs, args.limit, args.batch_size)
        for name, ranked in rankings.items():
            output[name][str(qid)] = {'response': {'docs': ranked}}
            print(f'  {name}: ' + ' | '.join(d['title'] for d in ranked[:3]))
        print(f'  Combined runtime: {perf_counter() - start:.2f}s', flush=True)

    args.output.mkdir(parents=True, exist_ok=True)
    for name, run in output.items():
        path = args.output / f'{name}.json'
        path.write_text(json.dumps(run, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
        print(path)


if __name__ == '__main__':
    main()
