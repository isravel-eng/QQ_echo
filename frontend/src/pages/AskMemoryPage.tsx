import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowUpRight,
  Loader2,
  MessageSquareText,
  RotateCcw,
  Search,
  Send,
  Sparkles,
} from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router';
import { CitationCard } from '../components/CitationCard';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { ScoreBar } from '../components/ScoreBar';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import type {
  AskResponse,
  KnowledgeType,
  SearchResultItem,
  SourceType,
} from '../types/api';
import { formatLabel, formatScore, formatSourcePlatform } from '../utils/format';

interface AskTurn {
  question: string;
  response: AskResponse;
}

const KNOWLEDGE_TYPE_OPTIONS: KnowledgeType[] = [
  'incident',
  'decision',
  'meeting_note',
  'report',
  'technical_discussion',
  'project_update',
  'email',
  'other',
];

const SOURCE_TYPE_OPTIONS: SourceType[] = [
  'upload',
  'gmail',
  'outlook',
  'teams',
  'drive',
  'onedrive',
  'sharepoint',
  'webhook',
  'manual',
];

export function AskMemoryPage() {
  const [activeMode, setActiveMode] = useState<'ask' | 'search'>('ask');

  // Shared filters
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  // Ask Memory state
  const [question, setQuestion] = useState('');
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<AskTurn[]>([]);
  const [askFieldError, setAskFieldError] = useState<string | null>(null);
  const [askError, setAskError] = useState<unknown>(null);
  const [isAsking, setIsAsking] = useState(false);

  // Hybrid Search state
  const [searchQuery, setSearchQuery] = useState('');
  const [searchSourceType, setSearchSourceType] = useState<SourceType | ''>('');
  const [searchKnowledgeType, setSearchKnowledgeType] = useState<KnowledgeType | ''>('');
  const [searchResults, setSearchResults] = useState<SearchResultItem[] | null>(null);
  const [searchFieldError, setSearchFieldError] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<unknown>(null);
  const [isSearching, setIsSearching] = useState(false);

  const projectsQuery = useQuery({
    queryKey: ['projects'],
    queryFn: ({ signal }) => api.getProjects(signal),
  });

  const submitQuestion = async (rawQuestion: string) => {
    if (isAsking) return;
    const trimmed = rawQuestion.trim();
    if (trimmed.length < 3) {
      setAskFieldError('Enter a question of at least 3 characters.');
      return;
    }

    setAskFieldError(null);
    setAskError(null);
    setIsAsking(true);

    try {
      const response = await api.askMemory({
        conversation_id: conversationId,
        question: trimmed,
        filters: {
          project_ids: selectedProjectId ? [selectedProjectId] : [],
          date_from: dateFrom || null,
          date_to: dateTo || null,
        },
      });
      setConversationId(response.conversation_id);
      setTurns((prev) => [...prev, { question: trimmed, response }]);
      setQuestion('');
    } catch (err) {
      setAskError(err);
    } finally {
      setIsAsking(false);
    }
  };

  const handleAskSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitQuestion(question);
  };

  const handleResetConversation = () => {
    setConversationId(null);
    setTurns([]);
    setAskError(null);
    setAskFieldError(null);
  };

  const handleSearchSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSearching) return;

    const trimmed = searchQuery.trim();
    if (trimmed.length < 2) {
      setSearchFieldError('Enter a search query of at least 2 characters.');
      return;
    }

    setSearchFieldError(null);
    setSearchError(null);
    setIsSearching(true);

    try {
      const response = await api.searchMemory({
        query: trimmed,
        filters: {
          project_ids: selectedProjectId ? [selectedProjectId] : [],
          source_types: searchSourceType ? [searchSourceType] : [],
          knowledge_types: searchKnowledgeType ? [searchKnowledgeType] : [],
          date_from: dateFrom || null,
          date_to: dateTo || null,
        },
        limit: 20,
      });
      setSearchResults(response.results);
    } catch (err) {
      setSearchError(err);
    } finally {
      setIsSearching(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
        <div>
          <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
            Grounded Retrieval
          </p>
          <h1 className="editorial-heading mt-1 text-2xl sm:text-3xl font-semibold text-ink">
            Ask Organizational Memory
          </h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Query historical incidents, technical decisions, and reports with mandatory source citations.
          </p>
        </div>

        {/* Mode Tabs */}
        <div
          role="tablist"
          aria-label="Query mode"
          className="inline-flex rounded border border-border bg-surface-recessed p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === 'ask'}
            onClick={() => setActiveMode('ask')}
            className={`inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-medium ${
              activeMode === 'ask'
                ? 'bg-surface text-ink shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            }`}
          >
            <MessageSquareText className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Ask Memory
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeMode === 'search'}
            onClick={() => setActiveMode('search')}
            className={`inline-flex items-center gap-1.5 rounded-sm px-3 py-1.5 text-xs font-medium ${
              activeMode === 'search'
                ? 'bg-surface text-ink shadow-xs'
                : 'text-ink-secondary hover:text-ink'
            }`}
          >
            <Search className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
            Hybrid Search
          </button>
        </div>
      </div>

      {/* Shared Scope Filters */}
      <section aria-label="Retrieval scope filters" className="card-surface rounded-md p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label htmlFor="ask-project" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              Project scope
            </label>
            <select
              id="ask-project"
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="">All accessible projects</option>
              {projectsQuery.data?.items.map((proj) => (
                <option key={proj.id} value={proj.id}>
                  {proj.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="ask-date-from" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              Event date from
            </label>
            <input
              id="ask-date-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="ask-date-to" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
              Event date to
            </label>
            <input
              id="ask-date-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink tabular-nums"
            />
          </div>

          {activeMode === 'search' && (
            <>
              <div>
                <label htmlFor="search-source-type" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
                  Source platform
                </label>
                <select
                  id="search-source-type"
                  value={searchSourceType}
                  onChange={(e) => setSearchSourceType(e.target.value as SourceType | '')}
                  className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
                >
                  <option value="">All platforms</option>
                  {SOURCE_TYPE_OPTIONS.map((st) => (
                    <option key={st} value={st}>
                      {formatSourcePlatform(st)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="search-knowledge-type" className="block text-[11px] font-medium text-ink-muted uppercase tracking-wide">
                  Knowledge type
                </label>
                <select
                  id="search-knowledge-type"
                  value={searchKnowledgeType}
                  onChange={(e) => setSearchKnowledgeType(e.target.value as KnowledgeType | '')}
                  className="mt-1 block w-full rounded border border-border-strong bg-surface px-2.5 py-1.5 text-xs text-ink"
                >
                  <option value="">All types</option>
                  {KNOWLEDGE_TYPE_OPTIONS.map((kt) => (
                    <option key={kt} value={kt}>
                      {formatLabel(kt)}
                    </option>
                  ))}
                </select>
              </div>
            </>
          )}
        </div>
      </section>

      {activeMode === 'ask' ? (
        <div className="space-y-6">
          {/* Ask Memory Composer */}
          <form onSubmit={handleAskSubmit} className="card-surface rounded-md p-5 space-y-3" noValidate>
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="ask-question-input" className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
                Research Question
              </label>
              {conversationId && (
                <button
                  type="button"
                  onClick={handleResetConversation}
                  className="inline-flex items-center gap-1 text-xs text-ink-muted hover:text-ink"
                >
                  <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                  New thread
                </button>
              )}
            </div>

            <textarea
              id="ask-question-input"
              rows={3}
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value);
                if (askFieldError) setAskFieldError(null);
              }}
              placeholder="e.g. What did we learn from previous database connection pool failures in Project Orion?"
              className="block w-full rounded border border-border-strong bg-surface px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-muted focus:border-accent"
            />

            {askFieldError && (
              <p role="alert" className="text-xs font-medium text-crimson-text">
                {askFieldError}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <p className="text-xs text-ink-muted">
                Answers are grounded strictly in records you are authorized to access.
              </p>
              <button
                type="submit"
                disabled={isAsking}
                className="inline-flex items-center gap-2 rounded bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50"
              >
                {isAsking ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} aria-hidden="true" />
                    Searching memory...
                  </>
                ) : (
                  <>
                    <Send className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                    Ask Memory
                  </>
                )}
              </button>
            </div>
          </form>

          {askError !== null && (
            <ErrorPanel
              error={askError}
              title="Unable to answer question"
              onRetry={() => {
                if (question.trim()) void submitQuestion(question);
              }}
            />
          )}

          {/* Conversation Thread */}
          {turns.length === 0 ? (
            <EmptyState
              icon={<Sparkles className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
              title="Query the institutional archive"
              description="Ask about prior incidents, architectural trade-offs, or project postmortems. Every claim links directly to its original source passage."
              action={
                <button
                  type="button"
                  onClick={() =>
                    setQuestion(
                      'What did we learn from previous database connection pool failures?',
                    )
                  }
                  className="rounded border border-border-strong bg-surface px-3.5 py-2 text-xs font-medium text-ink hover:border-accent hover:text-accent"
                >
                  Try sample: database connection pool failures
                </button>
              }
            />
          ) : (
            <div className="space-y-6" aria-label="Conversation answers">
              {turns.map((turn) => {
                const { response } = turn;
                const effectiveConfidence = response.insufficient_evidence
                  ? 'insufficient'
                  : response.confidence;

                return (
                  <article
                    key={response.message_id}
                    className="card-surface rounded-md overflow-hidden"
                  >
                    {/* User question header */}
                    <div className="border-b border-border bg-surface-recessed px-5 py-3.5">
                      <p className="text-[11px] font-medium tracking-wider text-ink-muted uppercase">
                        Question
                      </p>
                      <h2 className="editorial-heading mt-0.5 text-base font-semibold text-ink">
                        {turn.question}
                      </h2>
                    </div>

                    <div className="p-5 space-y-5">
                      {/* Confidence & Provider badges */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            status={effectiveConfidence}
                            label={`Confidence: ${formatLabel(effectiveConfidence)}`}
                          />
                          <StatusBadge
                            status={response.provider.mode === 'live' && !response.provider.fallback_used ? 'live' : 'mock'}
                            label={`PROVIDER: ${response.provider.name.split('->')[0].toUpperCase()}`}
                            tone={response.provider.mode === 'live' && !response.provider.fallback_used ? 'accent' : 'ochre'}
                          />
                          <StatusBadge
                            status={response.provider.fallback_used ? 'warning' : response.provider.mode}
                            label={
                              response.provider.fallback_used
                                ? 'FALLBACK (EXTRACTIVE)'
                                : response.provider.mode === 'live'
                                  ? 'LIVE INFERENCE'
                                  : 'MOCK MODE'
                            }
                            tone={
                              response.provider.fallback_used
                                ? 'ochre'
                                : response.provider.mode === 'live'
                                  ? 'sage'
                                  : 'slate'
                            }
                          />
                          {response.provider.model && (
                            <span
                              className="rounded-sm border border-border bg-surface-recessed px-2 py-0.5 font-mono text-[11px] text-ink-secondary"
                              title={response.provider.target_type === 'stack' ? 'Adaption Inference Stack' : 'Model ID'}
                            >
                              {response.provider.model}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-3 text-[11px] text-ink-muted tabular-nums">
                          {response.provider.usage && (
                            <span>
                              Tokens:{' '}
                              {response.provider.usage.input_tokens ?? response.provider.usage.prompt_tokens ?? '—'} in ·{' '}
                              {response.provider.usage.output_tokens ?? '—'} out ·{' '}
                              {response.provider.usage.total_tokens ?? '—'} total
                            </span>
                          )}
                          {response.provider.note && <span>{response.provider.note}</span>}
                        </div>
                      </div>

                      {/* Explicit Fallback / API Error Status Banner */}
                      {response.provider.fallback_used && (
                        <div
                          role="status"
                          className="flex items-start gap-2.5 rounded border border-ochre-border bg-ochre-bg px-4 py-2.5 text-xs text-ochre-text"
                        >
                          <AlertTriangle
                            className="mt-0.5 h-4 w-4 shrink-0"
                            strokeWidth={1.5}
                            aria-hidden="true"
                          />
                          <div>
                            <p className="font-semibold">Live LLM fallback active</p>
                            <p className="mt-0.5 text-ink-secondary">
                              {response.provider.fallback_reason ??
                                'Live provider was unavailable; deterministic extractive response returned.'}
                            </p>
                          </div>
                        </div>
                      )}

                      {/* Explicit Insufficient Evidence Banner */}
                      {response.insufficient_evidence && (
                        <div
                          role="alert"
                          className="flex items-start gap-2.5 rounded border border-crimson-border bg-crimson-bg px-4 py-3 text-xs text-crimson-text"
                        >
                          <AlertTriangle
                            className="mt-0.5 h-4 w-4 shrink-0"
                            strokeWidth={1.5}
                            aria-hidden="true"
                          />
                          <div>
                            <p className="font-semibold">Insufficient supporting evidence</p>
                            <p className="mt-0.5 text-ink-secondary">
                              The retrieved records do not contain enough grounded evidence to
                              answer this question reliably. Broaden your filters or upload the
                              relevant source documents.
                            </p>
                          </div>
                        </div>
                      )}

                      {/* Answer body */}
                      <div className="prose-sm max-w-none text-sm leading-relaxed text-ink whitespace-pre-line">
                        {response.answer}
                      </div>

                      {/* Citations */}
                      <div className="space-y-2.5 border-t border-border pt-4">
                        <h3 className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
                          Supporting Citations ({response.citations.length})
                        </h3>
                        {response.citations.length === 0 ? (
                          <p className="text-xs text-ink-muted">
                            No source citations were attached to this response.
                          </p>
                        ) : (
                          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                            {response.citations.map((citation, idx) => (
                              <CitationCard
                                key={`${citation.knowledge_id}-${idx}`}
                                citation={citation}
                                index={idx}
                              />
                            ))}
                          </div>
                        )}
                      </div>

                      {/* Follow-up Suggestions */}
                      {response.follow_up_suggestions.length > 0 && (
                        <div className="space-y-2 border-t border-border pt-4">
                          <h3 className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
                            Suggested follow-ups
                          </h3>
                          <div className="flex flex-wrap gap-2">
                            {response.follow_up_suggestions.map((suggestion) => (
                              <button
                                key={suggestion}
                                type="button"
                                disabled={isAsking}
                                onClick={() => void submitQuestion(suggestion)}
                                className="rounded-sm border border-border-strong bg-canvas px-3 py-1.5 text-left text-xs text-ink-secondary hover:border-accent hover:bg-accent-soft hover:text-accent disabled:opacity-50"
                              >
                                {suggestion}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        /* Hybrid Search Mode */
        <div className="space-y-6">
          <form onSubmit={handleSearchSubmit} className="card-surface rounded-md p-5 space-y-3" noValidate>
            <label htmlFor="hybrid-search-input" className="block text-xs font-semibold tracking-wider text-ink-muted uppercase">
              Hybrid Keyword + Semantic Search
            </label>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                id="hybrid-search-input"
                type="search"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  if (searchFieldError) setSearchFieldError(null);
                }}
                placeholder="Search terms, error codes, components, or concepts (e.g. PgBouncer pool exhaustion)"
                className="flex-1 rounded border border-border-strong bg-surface px-3.5 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-accent"
              />
              <button
                type="submit"
                disabled={isSearching}
                className="inline-flex items-center justify-center gap-2 rounded bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50"
              >
                {isSearching ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.5} aria-hidden="true" />
                    Searching...
                  </>
                ) : (
                  <>
                    <Search className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                    Run Hybrid Search
                  </>
                )}
              </button>
            </div>
            {searchFieldError && (
              <p role="alert" className="text-xs font-medium text-crimson-text">
                {searchFieldError}
              </p>
            )}
          </form>

          {searchError !== null && (
            <ErrorPanel error={searchError} title="Hybrid search failed" />
          )}

          {searchResults === null ? (
            <EmptyState
              icon={<Search className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />}
              title="Inspect ranked memory chunks directly"
              description="Hybrid search combines vector similarity, full-text keyword matching, entity overlap, and graph relationships with transparent score breakdowns."
            />
          ) : searchResults.length === 0 ? (
            <EmptyState
              title="No matching knowledge records"
              description="No authorized records matched your query and filters. Try broader keywords or clear date/project filters."
            />
          ) : (
            <div className="space-y-4" aria-label="Hybrid search results">
              <p className="text-xs text-ink-muted tabular-nums">
                Showing {searchResults.length} ranked{' '}
                {searchResults.length === 1 ? 'record' : 'records'}
              </p>
              {searchResults.map((item) => (
                <article key={item.knowledge_id} className="card-surface rounded-md p-5 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={item.knowledge_type} tone="slate" />
                        {item.project && (
                          <span className="text-xs font-medium text-ink-secondary">
                            {item.project}
                          </span>
                        )}
                      </div>
                      <h3 className="editorial-heading text-base font-semibold text-ink">
                        <Link
                          to={`/evidence/${item.knowledge_id}`}
                          className="hover:text-accent"
                        >
                          {item.title}
                        </Link>
                      </h3>
                    </div>

                    <Link
                      to={`/evidence/${item.knowledge_id}`}
                      className="inline-flex items-center gap-1 rounded border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent"
                    >
                      Inspect Evidence
                      <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
                    </Link>
                  </div>

                  <EvidenceQuote
                    quote={item.content_snippet}
                    title={item.source.document_title}
                    project={item.project}
                    eventDate={item.event_date}
                    page={item.source.page}
                    section={item.source.section}
                  />

                  <div className="grid grid-cols-1 gap-4 border-t border-border pt-3 sm:grid-cols-2">
                    <ScoreBar
                      label="Combined ranking score"
                      score={item.similarity_score}
                    />
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs tabular-nums">
                      <div className="flex justify-between">
                        <dt className="text-ink-muted">Semantic</dt>
                        <dd className="font-medium text-ink">
                          {formatScore(item.score_components.semantic_similarity)}
                        </dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-ink-muted">Keyword</dt>
                        <dd className="font-medium text-ink">
                          {formatScore(item.score_components.keyword_score)}
                        </dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-ink-muted">Entity overlap</dt>
                        <dd className="font-medium text-ink">
                          {formatScore(item.score_components.entity_overlap)}
                        </dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-ink-muted">Relationship</dt>
                        <dd className="font-medium text-ink">
                          {formatScore(item.score_components.relationship_score)}
                        </dd>
                      </div>
                    </dl>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
