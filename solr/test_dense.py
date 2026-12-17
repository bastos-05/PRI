import requests
from sentence_transformers import SentenceTransformer

SOLR = "http://localhost:8983/solr/pri"

model = SentenceTransformer("all-MiniLM-L6-v2")

queries = [
    "accidents caused by pilot mistakes",
    "explosions at chemical plants",
    "Bhopal disaster causes and consequences",
]

for q in queries:
    vector = model.encode(q, normalize_embeddings=True).tolist()
    response = requests.post(
        f"{SOLR}/select",
        data={
            "q": f"{{!knn f=embedding topK=10}}{vector}",
            "fl": "id,title,score",
            "rows": 10,
        },
        timeout=60,
    )
    response.raise_for_status()

    print(f"\n== {q}")
    for doc in response.json()["response"]["docs"]:
        print(f"{doc['score']:.3f}  {doc['title']}")