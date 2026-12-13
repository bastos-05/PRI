import argparse
import json
from pathlib import Path
from sentence_transformers import SentenceTransformer

MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
QUESTIONS = [
    'Which bridges collapsed while they were still under construction?',
    'Which train crashes were caused by signalling failures?',
    'What major oil spills happened between 1980 and 2000?',
    'Which dams failed and flooded towns or villages downstream?',
    'Which train crashes were caused by bridge collapses?',
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'eval/config/queries_semantic')
    parser.add_argument('--device', default=None)
    args = parser.parse_args()
    model = SentenceTransformer(MODEL, device=args.device)
    vectors = model.encode(QUESTIONS, normalize_embeddings=True, convert_to_numpy=True)
    args.output.mkdir(parents=True, exist_ok=True)
    for number, vector in enumerate(vectors, start=1):
        query = {'query': '{!knn f=embedding topK=20}' + json.dumps(vector.tolist(), separators=(',', ':')),
                 'fields': 'id,title,score', 'limit': 20, 'params': {'sort': 'score desc,id asc'}}
        if number == 3:
            query['filter'] = ['year:[1980 TO 2000]']
        path = args.output / f'{number:04d}.json'
        path.write_text(json.dumps(query, indent=2) + '\n', encoding='utf-8')
        print(path)


if __name__ == '__main__':
    main()
