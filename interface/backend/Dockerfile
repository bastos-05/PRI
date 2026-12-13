FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

COPY interface/backend/requirements-search.txt .

RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements-search.txt

COPY interface/backend/ ./interface/backend/
COPY solr/rerank.py ./solr/rerank.py
COPY solr/eval/config/ ./solr/eval/config/

WORKDIR /app/interface/backend

EXPOSE 8000

CMD ["uvicorn", "search_api:app", "--host", "0.0.0.0", "--port", "8000"]