import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowUpRight,
  Filter,
  MessageSquareText,
  RotateCcw,
  Search,
  Send,
  Sparkles,
} from 'lucide-react';
import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link } from 'react-router';
import { CitationCard } from '../components/CitationCard';
import { EmptyState } from '../components/EmptyState';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { ScoreBar } from '../components/ScoreBar';
import { StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { FilterToolbar, SegmentedControl } from '../components/ui/FilterToolbar';
import { PageHeader } from '../components/ui/PageHeader';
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

  const activeFilterCount = [
    selectedProjectId,
    dateFrom,
    dateTo,
    activeMode === 'search' ? searchSourceType : '',
    activeMode === 'search' ? searchKnowledgeType : '',
  ].filter(Boolean).length;

  const selectedProjectName = projectsQuery.data?.items.find(
    (p) => p.id === selectedProjectId,
  )?.name;

  const clearScope = () => {
    setSelectedProjectId('');
    setDateFrom('');
    setDateTo('');
    setSearchSourceType('');
    setSearchKnowledgeType('');
  };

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

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault();
      void submitQuestion(question);
    }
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
      <PageHeader
        eyebrow="Grounded Intelligence Research"
        title="Ask Organizational Memory"
        description="Query historical incidents, technical decisions, and project postmortems with mandatory evidence citations."
        actions={
          <SegmentedControl
            label="Query mode"
            value={activeMode}
            onChange={setActiveMode}
            options={[
              {
                value: 'ask',
                label: 'Ask Memory',
                icon: <MessageSquareText className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />,
              },
              {
                value: 'search',
                label: 'Hybrid Search',
                icon: <Search className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />,
              },
            ]}
          />
        }
      />

      {/* Shared Retrieval Scope Toolbar */}
      <FilterToolbar label="Retrieval scope filters">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
              <Filter className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
              Retrieval scope
            </span>
            <span className="rounded-md border border-border bg-canvas px-2 py-0.5 text-xs text-ink-secondary">
              {selectedProjectName ? selectedProjectName : 'All accessible projects'}
              {activeFilterCount > (selectedProjectId ? 1 : 0)
                ? ` · +${activeFilterCount - (selectedProjectId ? 1 : 0)} filter${
                    activeFilterCount - (selectedProjectId ? 1 : 0) === 1 ? '' : 's'
                  }`
                : ''}
            </span>
          </div>
          {activeFilterCount > 0 && (
            <button
              type="button"
              onClick={clearScope}
              className="text-xs font-medium text-accent hover:underline cursor-pointer"
            >
              Reset scope
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <div>
            <label htmlFor="ask-project" className="block text-xs font-medium text-ink-secondary">
              Project scope
            </label>
            <select
              id="ask-project"
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="echo-control-compact mt-1"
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
            <label htmlFor="ask-date-from" className="block text-xs font-medium text-ink-secondary">
              Event date from
            </label>
            <input
              id="ask-date-from"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="echo-control-compact mt-1 tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="ask-date-to" className="block text-xs font-medium text-ink-secondary">
              Event date to
            </label>
            <input
              id="ask-date-to"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="echo-control-compact mt-1 tabular-nums"
            />
          </div>

          {activeMode === 'search' && (
            <>
              <div>
                <label
                  htmlFor="search-source-type"
                  className="block text-xs font-medium text-ink-secondary"
                >
                  Source platform
                </label>
                <select
                  id="search-source-type"
                  value={searchSourceType}
                  onChange={(e) => setSearchSourceType(e.target.value as SourceType | '')}
                  className="echo-control-compact mt-1"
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
                <label
                  htmlFor="search-knowledge-type"
                  className="block text-xs font-medium text-ink-secondary"
                >
                  Knowledge type
                </label>
                <select
                  id="search-knowledge-type"
                  value={searchKnowledgeType}
                  onChange={(e) => setSearchKnowledgeType(e.target.value as KnowledgeType | '')}
                  className="echo-control-compact mt-1"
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
      </FilterToolbar>

      {activeMode === 'ask' ? (
        <div className="space-y-6">
          {/* Question Composer */}
          <form onSubmit={handleAskSubmit} className="card-surface rounded-xl p-5 sm:p-6 space-y-3.5" noValidate>
            <div className="flex items-center justify-between gap-2">
              <label htmlFor="ask-question-input" className="text-sm font-semibold text-ink">
                Research Question
              </label>
              {conversationId && (
                <button
                  type="button"
                  onClick={handleResetConversation}
                  className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-recessed hover:text-ink cursor-pointer"
                >
                  <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  New thread
                </button>
              )}
            </div>

            <textarea
              id="ask-question-input"
              rows={3}
              value={question}
              onKeyDown={handleComposerKeyDown}
              onChange={(e) => {
                setQuestion(e.target.value);
                if (askFieldError) setAskFieldError(null);
              }}
              placeholder="e.g. What did we learn from previous database connection pool failures in Project Orion?"
              className="echo-input resize-y py-3 text-[15px] leading-relaxed"
            />

            {askFieldError && (
              <p role="alert" className="text-xs font-medium text-crimson-text">
                {askFieldError}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <p className="text-xs text-ink-muted">
                Strictly grounded in records authorized for your role · Press Ctrl+Enter to submit
              </p>
              <Button
                type="submit"
                variant="primary"
                size="md"
                loading={isAsking}
                iconLeft={<Send className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
              >
                {isAsking ? 'Searching memory...' : 'Ask Memory'}
              </Button>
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
              icon={<Sparkles className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
              title="Query the institutional archive"
              description="Ask about prior incidents, architectural trade-offs, or project postmortems. Every claim links directly to its original source passage."
              action={
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() =>
                    setQuestion(
                      'What did we learn from previous database connection pool failures?',
                    )
                  }
                >
                  Try sample: database connection pool failures
                </Button>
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
                    className="card-surface rounded-xl overflow-hidden"
                  >
                    {/* Question Header */}
                    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border bg-canvas px-5 py-4 sm:px-6">
                      <div className="space-y-1 min-w-0">
                        <span className="text-xs font-medium text-ink-muted">Question</span>
                        <h2 className="editorial-heading text-lg font-semibold text-ink">
                          {turn.question}
                        </h2>
                      </div>
                      <StatusBadge
                        status={effectiveConfidence}
                        label={`Confidence: ${formatLabel(effectiveConfidence)}`}
                        showDot
                      />
                    </div>

                    <div className="p-5 sm:p-6 space-y-5">
                      {/* Explicit Fallback Banner */}
                      {response.provider.fallback_used && (
                        <div
                          role="status"
                          className="flex items-start gap-2.5 rounded-xl border border-ochre-border bg-ochre-bg px-4 py-3 text-xs text-ochre-text"
                        >
                          <AlertTriangle
                            className="mt-0.5 h-4 w-4 shrink-0"
                            strokeWidth={1.75}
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
                          className="flex items-start gap-2.5 rounded-xl border border-crimson-border bg-crimson-bg px-4 py-3 text-xs text-crimson-text"
                        >
                          <AlertTriangle
                            className="mt-0.5 h-4 w-4 shrink-0"
                            strokeWidth={1.75}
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

                      {/* 1. Primary Answer Prose */}
                      <div className="max-w-4xl text-[15px] leading-7 text-ink whitespace-pre-line">
                        {response.answer}
                      </div>

                      {/* 2. Compact Provider & Telemetry Strip */}
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-canvas px-4 py-2.5 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge
                            status={
                              response.provider.mode === 'live' && !response.provider.fallback_used
                                ? 'live'
                                : 'mock'
                            }
                            label={`PROVIDER: ${response.provider.name.split('->')[0].toUpperCase()}`}
                            tone={
                              response.provider.mode === 'live' && !response.provider.fallback_used
                                ? 'accent'
                                : 'ochre'
                            }
                          />
                          <StatusBadge
                            status={
                              response.provider.fallback_used ? 'warning' : response.provider.mode
                            }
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
                              className="rounded-md border border-border bg-surface px-2 py-0.5 font-mono text-[11px] text-ink-secondary"
                              title={
                                response.provider.target_type === 'stack'
                                  ? 'Adaption Inference Stack'
                                  : 'Model ID'
                              }
                            >
                              {response.provider.model}
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-3 text-[11px] text-ink-muted tabular-nums">
                          {response.provider.usage && (
                            <span>
                              Tokens:{' '}
                              {response.provider.usage.input_tokens ??
                                response.provider.usage.prompt_tokens ??
                                '—'}{' '}
                              in · {response.provider.usage.output_tokens ?? '—'} out ·{' '}
                              {response.provider.usage.total_tokens ?? '—'} total
                            </span>
                          )}
                          {response.provider.note && <span>{response.provider.note}</span>}
                        </div>
                      </div>

                      {/* 3. Supporting Citations Grid */}
                      <div className="space-y-3 border-t border-border pt-5">
                        <h3 className="text-xs font-semibold text-ink-secondary">
                          Supporting Citations ({response.citations.length})
                        </h3>
                        {response.citations.length === 0 ? (
                          <p className="text-xs text-ink-muted">
                            No source citations were attached to this response.
                          </p>
                        ) : (
                          <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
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

                      {/* 4. Follow-up Suggestions */}
                      {response.follow_up_suggestions.length > 0 && (
                        <div className="space-y-2.5 border-t border-border pt-4">
                          <h3 className="text-xs font-semibold text-ink-secondary">
                            Suggested follow-ups
                          </h3>
                          <div className="flex flex-wrap gap-2">
                            {response.follow_up_suggestions.map((suggestion) => (
                              <button
                                key={suggestion}
                                type="button"
                                disabled={isAsking}
                                onClick={() => void submitQuestion(suggestion)}
                                className="rounded-lg border border-border-strong bg-canvas px-3.5 py-2 text-left text-xs font-medium text-ink-secondary hover:border-accent hover:bg-accent-soft hover:text-accent transition-colors disabled:opacity-50 cursor-pointer"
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
          <form onSubmit={handleSearchSubmit} className="card-surface rounded-xl p-5 sm:p-6 space-y-3" noValidate>
            <label htmlFor="hybrid-search-input" className="block text-sm font-semibold text-ink">
              Hybrid Keyword + Semantic Search
            </label>
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <input
                id="hybrid-search-input"
                type="search"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  if (searchFieldError) setSearchFieldError(null);
                }}
                placeholder="Search terms, error codes, components, or concepts (e.g. PgBouncer pool exhaustion)"
                className="echo-input flex-1"
              />
              <Button
                type="submit"
                variant="primary"
                size="md"
                loading={isSearching}
                iconLeft={<Search className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />}
              >
                {isSearching ? 'Searching...' : 'Run Hybrid Search'}
              </Button>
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
              icon={<Search className="h-5 w-5 text-accent" strokeWidth={1.75} aria-hidden="true" />}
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
              <p className="text-xs font-medium text-ink-muted tabular-nums">
                Showing {searchResults.length} ranked{' '}
                {searchResults.length === 1 ? 'record' : 'records'}
              </p>
              {searchResults.map((item) => (
                <article key={item.knowledge_id} className="card-surface rounded-xl p-5 sm:p-6 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={item.knowledge_type} tone="slate" />
                        {item.project && (
                          <span className="text-xs font-medium text-ink-secondary">
                            {item.project}
                          </span>
                        )}
                      </div>
                      <h3 className="editorial-heading text-lg font-semibold text-ink">
                        <Link
                          to={`/evidence/${item.knowledge_id}`}
                          className="hover:text-accent transition-colors"
                        >
                          {item.title}
                        </Link>
                      </h3>
                    </div>

                    <Link
                      to={`/evidence/${item.knowledge_id}`}
                      className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent transition-colors"
                    >
                      Inspect Evidence
                      <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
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

                  <div className="grid grid-cols-1 gap-4 border-t border-border pt-4 sm:grid-cols-2">
                    <ScoreBar
                      label="Combined ranking score"
                      score={item.similarity_score}
                      caption="Ranking indicator in [0, 1] — not a statistical probability."
                    />
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-xl border border-border bg-canvas p-3.5 text-xs tabular-nums">
                      <div className="flex justify-between gap-2">
                        <dt className="text-ink-muted">Semantic</dt>
                        <dd className="font-semibold text-ink">
                          {formatScore(item.score_components.semantic_similarity)}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-ink-muted">Keyword</dt>
                        <dd className="font-semibold text-ink">
                          {formatScore(item.score_components.keyword_score)}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-ink-muted">Entity overlap</dt>
                        <dd className="font-semibold text-ink">
                          {formatScore(item.score_components.entity_overlap)}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-2">
                        <dt className="text-ink-muted">Relationship</dt>
                        <dd className="font-semibold text-ink">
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
