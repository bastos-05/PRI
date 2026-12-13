# Wikipedia Disaster Search — frontend

Place this directory at `interface/frontend` in the PRI repository. Start the existing FastAPI backend on `127.0.0.1:8000`. Then run:

```sh
npm install
npm run dev
```

Open http://localhost:5173. The Vite development proxy rewrites `/api/*` to the backend without the `/api` prefix. No backend changes are needed. `npm run build` type-checks and builds the frontend. The proxy is development-only; production hosting must provide a corresponding reverse-proxy route.

Experimental mode uses exact questions from `GET /queries`, passing the selected `query_id` without overriding Boolean expressions or dates. Free search allows optional Boolean expressions and temporal filters. Comparison makes two sequential requests to avoid concurrent model workloads. Cancel stops the browser request but may not interrupt inference on the server. Scores across methods are not directly comparable.

The classic search layout uses retrieval-method tabs, compact date filters and expandable result details. Selecting a method after a search runs the current query with that method; use Search to apply changed filters or run a comparison. Editing an experimental question switches to free search. Scores are not probabilities, and the result count is the number returned, not the total number of matches.
