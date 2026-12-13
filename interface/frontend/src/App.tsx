import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { getQuestions, methods, search } from './api';
import type { Method, Question, Result, SearchRequest, SearchResponse } from './api';

const label = (method: Method) => methods.find(m => m.value === method)!.label;
const score = (value: number) => value.toFixed(4);
const tabs: { value: Method; text: string }[] = [
  { value: 'lexical', text: 'Lexical (B)' },
  { value: 'semantic', text: 'Semantic (C)' },
  { value: 'D1', text: 'First passage (D1)' },
  { value: 'D2', text: 'Max pooling (D2)' },
  { value: 'D3', text: 'Top-3 mean (D3)' },
];

function SearchIcon() {
  return <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true"><circle cx="10.8" cy="10.8" r="6.6"/><path d="m16 16 4.5 4.5" strokeLinecap="round"/></svg>;
}

function Brand() {
  return <div className="brand"><svg viewBox="0 0 48 48" width="40" height="40" aria-hidden="true"><circle cx="24" cy="24" r="23" fill="#2768d5"/><g fill="none" stroke="white" strokeWidth="1.7"><circle cx="24" cy="24" r="14"/><ellipse cx="24" cy="24" rx="6.5" ry="14"/><path d="M10 24h28M13 16h22M13 32h22"/></g><path d="M27 27l-5 8h7l-4 9 12-13h-7l4-7z" fill="white" stroke="#2768d5" strokeWidth="1.3" strokeLinejoin="round"/></svg><span><strong>Disaster Search</strong><small>Wikipedia · PRI</small></span></div>;
}

function ResultItem({ result: r }: { result: Result }) {
  const hasValue = (value: unknown) =>
    value !== null &&
    value !== undefined &&
    value !== '';

  const formatDates = (dates?: string[]) =>
    dates?.map(date => date.split('T')[0]).join(', ');

  const metadata = [
    {
      label: 'Date',
      value: r.dates?.length
        ? formatDates(r.dates)
        : r.years?.join(', ')
    },
    { label: 'Location', value: r.locations?.join(' · ') },
    { label: 'Deaths', value: r.deaths },
    { label: 'Injured', value: r.injured },
    { label: 'Missing', value: r.missing }
  ].filter(m => hasValue(m.value));

  const eventDetails = [
    { label: 'Start date', value: formatDates(r.start_dates) },
    { label: 'End date', value: formatDates(r.end_dates) },
    { label: 'Coordinates', value: r.coordinates?.join(' · ') },
    { label: 'Deaths', value: r.deaths_text?.join(' · ') },
    { label: 'Injured', value: r.injured_text?.join(' · ') },
    { label: 'Missing', value: r.missing_text?.join(' · ') },
    { label: 'Casualties', value: r.casualties?.join(' · ') },
    { label: 'Damages', value: r.damages?.join(' · ') }
  ].filter(m => hasValue(m.value));

  const technicalDetails = [
    { label: 'Document ID', value: r.id },
    { label: 'Revision ID', value: r.revision_id },
    { label: 'Rank', value: r.rank },
    { label: 'Retrieval score', value: score(r.score) },
    {
      label: 'BM25 score',
      value: r.lexical_score != null
        ? score(r.lexical_score)
        : null
    },
    {
      label: 'Passage score',
      value: r.best_passage_score != null
        ? score(r.best_passage_score)
        : null
    },
    { label: 'Passages', value: r.passage_count }
  ].filter(m => hasValue(m.value));

  return (
    <article className="result-item">
      <div
        className="result-rank"
        aria-label={`Rank ${r.rank}`}
      >
        {r.rank}.
      </div>

      <div className="result-content">
        <h3>
          <a
            href={r.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            {r.title}
          </a>
        </h3>

        <div className="source-line">
          <span className="source-tag">Wikipedia</span>

          <a
            className="result-url"
            href={r.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            {r.url}
          </a>
        </div>

        {metadata.length > 0 && (
          <div className="metadata">
            {metadata.map(m => (
              <span key={m.label}>
                <b>{m.label}:</b> {m.value}
              </span>
            ))}
          </div>
        )}

        <p className="snippet">
          {r.snippet || 'No excerpt available.'}
        </p>

        <details className="result-details">
          <summary>
            <span>
              Score: <b>{score(r.score)}</b>

              {r.lexical_rank != null && (
                <>
                  {' '}
                  <span className="meta-divider">·</span>
                  {' '}BM25 rank:{' '}
                  <b>{r.lexical_rank} → {r.rank}</b>
                </>
              )}
            </span>

            <span className="details-label">
              {r.best_passage
                ? 'Relevant passage & details'
                : 'Details'}

              <svg
                width="13"
                height="13"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                aria-hidden="true"
              >
                <path d="m4 6 4 4 4-4" />
              </svg>
            </span>
          </summary>

          <div className="detail-panel">
            {r.best_passage && (
              <>
                <h4>Highest-scoring passage</h4>
                <p className="passage-text">
                  {r.best_passage}
                </p>
              </>
            )}

            {eventDetails.length > 0 && (
              <>
                <h4>Event metadata</h4>

                <dl className="event-data">
                  {eventDetails.map(m => (
                    <div key={m.label}>
                      <dt>{m.label}</dt>
                      <dd>{m.value}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}

            <h4>Retrieval details</h4>

            <dl className="technical-data">
              {technicalDetails.map(m => (
                <div key={m.label}>
                  <dt>{m.label}</dt>
                  <dd>{m.value}</dd>
                </div>
              ))}

              {r.wikidata_id && (
                <div>
                  <dt>Wikidata</dt>
                  <dd>
                    <a
                      href={`https://www.wikidata.org/wiki/${r.wikidata_id}`}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {r.wikidata_id}
                    </a>
                  </dd>
                </div>
              )}
            </dl>
          </div>
        </details>
      </div>
    </article>
  );
}

function Results({ response }: { response: SearchResponse }) {
  return <section className="results-column" aria-label={`${label(response.method)} results`}>
    <div className="results-heading"><h2>{label(response.method)}</h2><p>{response.count} results returned <span>·</span> {(response.latency_ms / 1000).toFixed(2)} s{response.candidate_count != null && <> <span>·</span> {response.candidate_count} candidates</>}</p></div>
    {response.results.length ? response.results.map(r => <ResultItem key={r.id} result={r}/>) : <p className="empty-results">No matching documents.</p>}
  </section>;
}

export default function App() {
  const [questions, setQuestions] = useState<Question[]>([]);
  const [questionError, setQuestionError] = useState('');
  const [qid, setQid] = useState('');
  const [query, setQuery] = useState('');
  const [lexical, setLexical] = useState('');
  const [method, setMethod] = useState<Method>('lexical');
  const [compare, setCompare] = useState(false);
  const [secondary, setSecondary] = useState<Method>('D3');
  const [yearFrom, setYearFrom] = useState('');
  const [yearTo, setYearTo] = useState('');
  const [limit, setLimit] = useState(20);
  const [tools, setTools] = useState(false);
  const [busy, setBusy] = useState(false);
  const [responses, setResponses] = useState<SearchResponse[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [submitted, setSubmitted] = useState('');
  const [submittedCompare, setSubmittedCompare] = useState(false);
  const active = useRef<AbortController | null>(null);
  const [location, setLocation] = useState('');
  const [minDeaths, setMinDeaths] = useState('');
  const [minInjured, setMinInjured] = useState('');
  const [minMissing, setMinMissing] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    getQuestions(controller.signal).then(setQuestions).catch((err: Error) => {
      if (err.name !== 'AbortError') setQuestionError('Could not load experimental queries. Free search is still available.');
    });
    return () => { controller.abort(); active.current?.abort(); };
  }, []);

  const preset = qid !== '';
  const usesLexical = method !== 'semantic' || (compare && secondary !== 'semantic');
  function selectQuestion(value: string) {
    setQid(value);
    if (value) setQuery(questions.find(q => String(q.id) === value)?.query ?? '');
  }
  function editQuery(value: string) {
    setQuery(value);
    if (qid) setQid('');
  }
  async function run(selectedMethod: Method = method, compareMode: boolean = compare, secondMethod: Method = secondary) {
    if (active.current) return;
        
    const lexicalOnly = selectedMethod === 'lexical' && (!compareMode || secondMethod === 'lexical');

    const effectiveQuery = query.trim() || (lexicalOnly ? lexical.trim() : '');

    if (!effectiveQuery) {
      setErrors([lexicalOnly ? 'Enter a search query or Boolean expression.' : 'Enter a natural-language query.']);
      return;
    }

    if (!preset && [yearFrom, yearTo].some(y => y !== '' && (!Number.isInteger(Number(y)) || Number(y) < -9999 || Number(y) > 9999))) { setErrors(['Enter a valid integer year between -9999 and 9999.']); return; }
    if (!preset && yearFrom && yearTo && Number(yearFrom) > Number(yearTo)) { setErrors(['The start year must not exceed the end year.']); return; }
    if (!preset && [minDeaths, minInjured, minMissing].some(
      v => v !== '' &&
        (!Number.isInteger(Number(v)) || Number(v) < 0)
    )) {
      setErrors(['Casualty filters must be non-negative integers.']);
      return;
    }
    if (compareMode && selectedMethod === secondMethod) { setErrors(['Choose two different retrieval methods.']); return; }
    const controller = new AbortController();
    active.current = controller;
    setBusy(true); setResponses([]); setErrors([]); setSubmitted(effectiveQuery); setSubmittedCompare(compareMode);
    try {
      for (const m of compareMode ? [selectedMethod, secondMethod] : [selectedMethod]) {
        if (controller.signal.aborted) break;
        const body: SearchRequest = { query: effectiveQuery, method: m, limit };
        if (preset) body.query_id = Number(qid);
        else {
          if (m !== 'semantic' && lexical.trim()) body.lexical_query = lexical.trim();
          if (yearFrom !== '') body.year_from = Number(yearFrom);
          if (yearTo !== '') body.year_to = Number(yearTo);
          if (location.trim())
            body.location = location.trim();

          if (minDeaths !== '')
            body.min_deaths = Number(minDeaths);

          if (minInjured !== '')
            body.min_injured = Number(minInjured);

          if (minMissing !== '')
            body.min_missing = Number(minMissing);
        }
        try {
          const result = await search(body, controller.signal);
          if (!controller.signal.aborted) setResponses(old => [...old, result]);
        } catch (err) {
          if (!controller.signal.aborted) setErrors(old => [...old, `${label(m)}: ${err instanceof Error ? err.message : 'Search failed'}`]);
        }
      }
    } finally {
      if (active.current === controller) {
        if (controller.signal.aborted) setErrors(old => [...old, 'Request cancelled.']);
        active.current = null; setBusy(false);
      }
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); void run(); }
  function chooseMethod(value: Method) {
    setMethod(value); setCompare(false);
    if (submitted && query.trim()) void run(value, false);
  }
  function chooseCompare() {
    setCompare(true);
    if (method === secondary) setSecondary(method === 'lexical' ? 'semantic' : 'lexical');
    setTools(true);
  }

  return <div className="search-app">
    <header className="search-header">
      <form onSubmit={submit}>
        <div className="search-top"><Brand/><div className="search-box"><input aria-label="Search Wikipedia disasters" value={query} onChange={e => editQuery(e.target.value)} maxLength={500} disabled={busy} placeholder="Search for disasters…"/><button type="submit" disabled={busy} aria-label="Search" title="Search"><SearchIcon/></button></div><span className="course-mark">FEUP / M.EIC</span></div>
        <div className="tab-bar"><div className="header-content tab-inner"><nav aria-label="Retrieval method" className="method-tabs">{tabs.map(m => <button key={m.value} type="button" title={methods.find(x => x.value === m.value)?.description} aria-pressed={!compare && method === m.value} className={!compare && method === m.value ? 'tab active-tab' : 'tab'} disabled={busy} onClick={() => chooseMethod(m.value)}>{m.text}</button>)}<button type="button" className={compare ? 'tab active-tab' : 'tab'} aria-pressed={compare} disabled={busy} onClick={chooseCompare}>Compare</button></nav><button type="button" className={`tools-toggle ${tools ? 'tools-open' : ''}`} aria-expanded={tools} onClick={() => setTools(!tools)}>Search tools <span aria-hidden="true">▾</span></button></div></div>
        <div className="filter-bar"><div className="header-content filter-inner">
          <label className="inline-filter"><span>Query</span><select aria-label="Experimental query" disabled={busy} value={qid} onChange={e => selectQuestion(e.target.value)}><option value="">Free search</option>{questions.map(q => <option key={q.id} value={q.id}>Q{q.id} - {q.query}</option>)}</select></label>
          <label className="inline-filter"><span>From</span><input aria-label="From year" type="number" placeholder="Any year" min={-9999} max={9999} step={1} value={preset && qid === '3' ? '1980' : preset ? '' : yearFrom} disabled={busy || preset} onChange={e => setYearFrom(e.target.value)}/></label>
          <label className="inline-filter"><span>To</span><input aria-label="To year" type="number" placeholder="Any year" min={-9999} max={9999} step={1} value={preset && qid === '3' ? '2000' : preset ? '' : yearTo} disabled={busy || preset} onChange={e => setYearTo(e.target.value)}/></label>
          <label className="inline-filter"><span>Results</span><select aria-label="Number of results" disabled={busy} value={limit} onChange={e => setLimit(Number(e.target.value))}>{[5, 10, 20].map(n => <option key={n}>{n}</option>)}</select></label>
          <label className="inline-filter">
            <span>Location</span>
            <input
              type="text"
              className="location-filter"
              placeholder="Any location"
              value={preset ? '' : location}
              disabled={busy || preset}
              onChange={e => setLocation(e.target.value)}
            />
          </label>

          {[
            ['Deaths', minDeaths, setMinDeaths],
            ['Injured', minInjured, setMinInjured],
            ['Missing', minMissing, setMinMissing]
          ].map(([label, value, setter]) => (
            <label
              key={label as string}
              className="inline-filter"
            >
              <span>{label as string} ≥</span>
              <input
                type="number"
                min={0}
                step={1}
                placeholder="Any"
                value={preset ? '' : value as string}
                disabled={busy || preset}
                onChange={e =>
                  (setter as (v: string) => void)(e.target.value)
                }
              />
            </label>
          ))}
          <button type="submit" disabled={busy} className="apply-button">{busy ? 'Searching…' : compare ? 'Compare' : 'Search'}</button>
          <button
            type="button"
            className="reset-button"
            disabled={busy || preset}
            onClick={() => {
              setYearFrom('');
              setYearTo('');
              setLocation('');
              setMinDeaths('');
              setMinInjured('');
              setMinMissing('');
            }}
          >
            Clear filters
          </button>
          {busy && <button type="button" className="cancel-button" onClick={() => active.current?.abort()}>Cancel</button>}
        </div></div>
        {(tools || compare) && <div className="tools-bar"><div className="header-content tools-inner">
          {compare && <div className="comparison-selects"><label>First method<select disabled={busy} value={method} onChange={e => setMethod(e.target.value as Method)}>{methods.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}</select></label><label>Second method<select disabled={busy} value={secondary} onChange={e => setSecondary(e.target.value as Method)}>{methods.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}</select></label></div>}
          {!preset && usesLexical && <label className="boolean-field">Boolean expression <span>(optional)</span><input disabled={busy} maxLength={500} value={lexical} onChange={e => setLexical(e.target.value)} placeholder="bridge AND collapse AND construction"/><small>Can be used independently for lexical search. For cross-encoder re-ranking, it controls BM25 candidate retrieval.</small></label>}
          {preset && <p className="hint">Experimental mode uses the saved query expression and temporal constraints. Edit the search text to return to free search.</p>}
          {!preset && !usesLexical && <p className="hint">Semantic retrieval uses the natural-language query directly.</p>}
          <p className="hint">{methods.find(m => m.value === method)?.description}{compare && ` · ${methods.find(m => m.value === secondary)?.description}`}</p>
        </div></div>}
      </form>
    </header>
    <main className={`main-content ${submittedCompare ? 'comparison-layout' : ''}`}>
      {questionError && <p className="warning" role="status">{questionError}</p>}
      {errors.length > 0 && <div className="error" role="alert">{errors.map((e, i) => <p key={i}>{e}</p>)}</div>}
      {!submitted && <section className="welcome"><h1>Search disaster-related articles</h1><p>Explore the Wikipedia collection using lexical, semantic or passage-based neural retrieval.</p>{questions.length > 0 && <><h2>Try an experimental query</h2><div className="example-queries">{questions.map(q => <button key={q.id} type="button" disabled={busy} onClick={() => selectQuestion(String(q.id))}><span>Q{q.id}</span>{q.query}<span aria-hidden="true">↗</span></button>)}</div></>}</section>}
      {submitted && <div className="result-query"><p>Results for <strong>“{submitted}”</strong></p><span>Scores are specific to each retrieval method.</span></div>}
      {busy && <p role="status" className="loading"><span className="spinner"/> Searching… neural models may take longer on their first request.</p>}
      <div className={`results-grid ${submittedCompare ? 'two-columns' : ''}`}>{responses.map(r => <Results key={r.method} response={r}/>)}</div>
    </main>
    <footer className="site-footer">Wikipedia Disaster Search <span>·</span> Information Processing and Retrieval <span>·</span> FEUP</footer>
  </div>;
}
