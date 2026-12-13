"""Local search API for Wikipedia Disaster Search. Place beside rerank.py."""
import sys
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Literal
from urllib.parse import quote

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
SOLR_DIR = ROOT / "solr"

sys.path.insert(0, str(SOLR_DIR))

from rerank import MODEL as CROSS_MODEL, QUESTIONS, rerank

SOLR = os.getenv('SOLR_URL', 'http://localhost:8983/solr/pri').rstrip('/')
DEVICE = os.getenv('MODEL_DEVICE') or None
DENSE_MODEL = os.getenv(
    'DENSE_MODEL',
    'sentence-transformers/all-MiniLM-L6-v2'
)
FIELDS = (
    "id,title,text,score,"
    "page_id,revision_id,wikidata_id,"
    "year,date,start_date,end_date,"
    "location,location_id,coordinates,"
    "deaths,injured,missing,"
    "deaths_text,injured_text,missing_text,"
    "casualties,damages"
)
MODEL_LOCK = Lock()

app = FastAPI(title='Wikipedia Disaster Search', version='0.1.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
    allow_methods=['GET', 'POST'],
    allow_headers=['Content-Type'],
)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    method: Literal['lexical', 'semantic', 'D1', 'D2', 'D3'] = 'lexical'
    lexical_query: str | None = Field(default=None, max_length=500)
    year_from: int | None = Field(default=None, ge=-9999, le=9999)
    year_to: int | None = Field(default=None, ge=-9999, le=9999)
    limit: int = Field(default=20, ge=1, le=20)
    query_id: int | None = Field(default=None, ge=1, le=5)
    location: str | None = Field(default=None, max_length=200)
    min_deaths: int | None = Field(default=None, ge=0)
    min_injured: int | None = Field(default=None, ge=0)
    min_missing: int | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def validate_request(self):
        self.query = self.query.strip()
        if not self.query:
            raise ValueError('Query cannot be blank')
        if self.lexical_query is not None:
            self.lexical_query = self.lexical_query.strip()
            if not self.lexical_query:
                raise ValueError('Lexical query cannot be blank')
        if any('{!' in s for s in (self.query, self.lexical_query or '')):
            raise ValueError('Solr local parameters are not accepted in search text')
        if self.year_from is not None and self.year_to is not None and self.year_from > self.year_to:
            raise ValueError('year_from must be <= year_to')
        if self.query_id is not None and self.query != QUESTIONS[self.query_id - 1]:
            raise ValueError('query_id must match the corresponding evaluation question')
        if self.query_id is not None and (self.lexical_query is not None or self.year_from is not None or self.year_to is not None):
            raise ValueError('Evaluation queries use their saved lexical expression and filters; omit overrides')
        if self.query_id is not None and any(
            value is not None for value in [
                self.location,
                self.min_deaths,
                self.min_injured,
                self.min_missing
            ]
        ):
            raise ValueError(
                'Metadata filters are only available in free search'
            )
        
        return self


def solr_search(payload):
    try:
        response = requests.post(f'{SOLR}/select', json=payload, timeout=120)
        response.raise_for_status()
        return response.json()['response']['docs']
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise HTTPException(502, 'Solr search failed; check the core and its schema') from exc


def lexical_config(qid=1):
    path = SOLR_DIR / "eval/config/queries_b" / f"{qid:04d}.json"

    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"Configuration error: {path}: {exc}", flush=True)

        raise HTTPException(
            503,
            f"Missing or invalid lexical configuration: {path.name}"
        ) from exc


def filters(req):
    if req.query_id is not None:
        if req.query_id == 3:
            return ['year:[1980 TO 2000]']
        return []

    result = []

    if req.year_from is not None or req.year_to is not None:
        start = '*' if req.year_from is None else req.year_from
        end = '*' if req.year_to is None else req.year_to

        result.append(f'year:[{start} TO {end}]')

    if req.location and req.location.strip():
        location = json.dumps(
            req.location.strip(),
            ensure_ascii=False
        )
        result.append(f'location:{location}')

    for field, value in [
        ('deaths', req.min_deaths),
        ('injured', req.min_injured),
        ('missing', req.min_missing)
    ]:
        if value is not None:
            result.append(f'{field}:[{value} TO *]')

    return result


def lexical_search(req, depth):
    payload = lexical_config(req.query_id or 1)
    if req.query_id is None:
        payload['query'] = req.lexical_query or req.query
        payload.pop('filter', None)
        payload.get('params', {}).pop('fq', None)
        if filters(req):
            payload['filter'] = filters(req)
    payload.update(limit=depth, offset=0, fields=FIELDS)
    for key in ('rows', 'start', 'fl'):
        payload.get('params', {}).pop(key, None)
    return solr_search(payload)


@lru_cache(maxsize=1)
def dense_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(DENSE_MODEL, device=DEVICE)


@lru_cache(maxsize=1)
def cross_model():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(CROSS_MODEL, max_length=512, device=DEVICE)


def semantic_search(req):
    with MODEL_LOCK:
        vector = dense_model().encode(req.query, normalize_embeddings=True, convert_to_numpy=True).tolist()
    payload = {
        'query': '{!knn f=embedding topK=' + str(req.limit) + '}' + json.dumps(vector, separators=(',', ':')),
        'fields': FIELDS, 'limit': req.limit,
        'params': {'sort': 'score desc,id asc'},
    }
    if filters(req):
        payload['filter'] = filters(req)
    return solr_search(payload)


def present(doc, rank, method, source=None):
    source = source if source is not None else doc
    text = ' '.join(source.get('text', '').split())
    return {
        'id': str(doc['id']), 'rank': rank, 'title': doc['title'],
        'score': doc['score'], 'years': source.get('year', []),
        'locations': source.get('location', []),
        'url': 'https://en.wikipedia.org/?curid=' + quote(str(doc['id']), safe=''),
        'snippet': text[:350] + ('…' if len(text) > 350 else ''),
        'best_passage': doc.get('best_passage'),
        'best_passage_score': doc.get('best_passage_score'),
        'lexical_rank': doc.get('lexical_rank'),
        'lexical_score': doc.get('lexical_score'),
        'passage_count': doc.get('passage_count'),
        'dates': source.get('date', []),
        'start_dates': source.get('start_date', []),
        'end_dates': source.get('end_date', []),

        'location_ids': source.get('location_id', []),
        'coordinates': source.get('coordinates', []),

        'deaths': source.get('deaths'),
        'injured': source.get('injured'),
        'missing': source.get('missing'),

        'deaths_text': source.get('deaths_text', []),
        'injured_text': source.get('injured_text', []),
        'missing_text': source.get('missing_text', []),

        'casualties': source.get('casualties', []),
        'damages': source.get('damages', []),

        'wikidata_id': source.get('wikidata_id'),
        'revision_id': source.get('revision_id'),
    }


@app.get('/health')
def health():
    # Liveness; does not load models or require Solr.
    return {'status': 'ok'}


@app.get('/queries')
def queries():
    return [{'id': i, 'query': q} for i, q in enumerate(QUESTIONS, 1)]


@app.post('/search')
def search(req: SearchRequest):
    start = perf_counter()
    candidates = None
    try:
        if req.method == 'lexical':
            docs = lexical_search(req, req.limit)
            results = [present(doc, rank, req.method) for rank, doc in enumerate(docs, 1)]
        elif req.method == 'semantic':
            docs = semantic_search(req)
            results = [present(doc, rank, req.method) for rank, doc in enumerate(docs, 1)]
        else:
            docs = lexical_search(req, 100)
            candidates = len(docs)
            sources = {str(doc['id']): doc for doc in docs}
            if docs:
                with MODEL_LOCK:
                    rankings = rerank(cross_model(), req.query, docs, req.limit, 32)
                results = [present(doc, rank, req.method, sources[str(doc['id'])])
                           for rank, doc in enumerate(rankings[req.method], 1)]
            else:
                results = []
    except ImportError as exc:
        raise HTTPException(503, 'Install sentence-transformers in the API environment') from exc
    except ValueError as exc:
        if str(exc) == 'Query and passage exceed 512 tokens':
            raise HTTPException(422, 'Query too long for cross-encoder passage scoring') from exc
        raise
    return {
        'query': req.query, 'method': req.method,
        'latency_ms': round((perf_counter() - start) * 1000, 2),
        'candidate_count': candidates, 'count': len(results), 'results': results,
    }
