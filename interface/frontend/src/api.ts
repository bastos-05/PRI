export type Method = 'lexical' | 'semantic' | 'D1' | 'D2' | 'D3';
export const methods: { value: Method; label: string; description: string }[] = [
  { value: 'lexical', label: 'Lexical · B', description: 'BM25, Boolean queries and synonyms' },
  { value: 'semantic', label: 'Semantic · C', description: 'Dense embeddings and cosine similarity' },
  { value: 'D1', label: 'Cross-encoder · D1', description: 'First passage' },
  { value: 'D2', label: 'Cross-encoder · D2', description: 'Maximum passage score' },
  { value: 'D3', label: 'Cross-encoder · D3', description: 'Mean of the top three passage scores' },
];
export interface Question { id: number; query: string }
export interface SearchRequest {
  query: string; method: Method; limit: number; query_id?: number;
  lexical_query?: string; year_from?: number; year_to?: number;
  location?: string;
  min_deaths?: number;
  min_injured?: number;
  min_missing?: number;
}
export interface Result {
  id: string; rank: number; title: string; score: number; years: number[];
  locations: string[]; url: string; snippet: string;
  best_passage: string | null; best_passage_score: number | null;
  lexical_rank: number | null; lexical_score: number | null; passage_count: number | null;
  dates: string[];
  start_dates: string[];
  end_dates: string[];

  location_ids: string[];
  coordinates: string[];

  deaths: number | null;
  injured: number | null;
  missing: number | null;

  deaths_text: string[];
  injured_text: string[];
  missing_text: string[];

  casualties: string[];
  damages: string[];

  wikidata_id: string | null;
  revision_id: number | null;
}
export interface SearchResponse {
  query: string; method: Method; latency_ms: number; candidate_count: number | null;
  count: number; results: Result[];
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map((item: { msg?: string }) => item.msg ?? 'Invalid request').join('; ')
      : `Request failed (${response.status})`);
  }
  return data as T;
}
export const getQuestions = (signal?: AbortSignal) => request<Question[]>('/queries', { signal });
export const search = (body: SearchRequest, signal?: AbortSignal) => request<SearchResponse>('/search', {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
});
