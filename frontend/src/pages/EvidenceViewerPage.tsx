import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowUpRight,
  Calendar,
  Clock,
  ExternalLink,
  GitBranch,
  History,
  Tag,
  User,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import { ErrorPanel } from '../components/ErrorPanel';
import { EvidenceQuote } from '../components/EvidenceQuote';
import { CardSkeleton } from '../components/LoadingSkeleton';
import { SourceChip } from '../components/SourceChip';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';
import type { DocumentHighlight, DocumentPage } from '../types/api';
import { formatEventDate, formatLabel, formatSourcePlatform, formatTimestamp } from '../utils/format';

function renderHighlightedText(
  text: string,
  highlight: DocumentHighlight | null,
  baseOffset = 0,
): ReactNode {
  if (!highlight) return text;
  const relStart = highlight.char_start - baseOffset;
  const relEnd = highlight.char_end - baseOffset;

  if (relEnd <= 0 || relStart >= text.length || relEnd <= relStart) {
    return text;
  }

  const safeStart = Math.max(0, relStart);
  const safeEnd = Math.min(text.length, relEnd);

  return (
    <>
      {text.slice(0, safeStart)}
      <mark
        data-testid="evidence-highlight"
        className="rounded-sm bg-accent-soft px-1 py-0.5 text-ink ring-1 ring-accent-border"
      >
        {text.slice(safeStart, safeEnd)}
      </mark>
      {text.slice(safeEnd)}
    </>
  );
}

export function EvidenceViewerPage() {
  const { knowledgeId = '' } = useParams<{ knowledgeId: string }>();
  const navigate = useNavigate();

  const knowledgeQuery = useQuery({
    queryKey: ['knowledge', knowledgeId],
    enabled: Boolean(knowledgeId),
    queryFn: ({ signal }) => api.getKnowledge(knowledgeId, signal),
  });

  const documentId = knowledgeQuery.data?.document_id;

  const documentQuery = useQuery({
    queryKey: ['document', documentId],
    enabled: Boolean(documentId),
    queryFn: ({ signal }) => api.getDocument(documentId!, signal),
  });

  const contentQuery = useQuery({
    queryKey: ['document-content', documentId, knowledgeId],
    enabled: Boolean(documentId),
    queryFn: ({ signal }) => api.getDocumentContent(documentId!, knowledgeId, signal),
  });

  const relatedQuery = useQuery({
    queryKey: ['knowledge-related', knowledgeId],
    enabled: Boolean(knowledgeId) && knowledgeQuery.isSuccess,
    queryFn: ({ signal }) => api.getRelatedKnowledge(knowledgeId, signal),
  });

  if (knowledgeQuery.isPending) {
    return <CardSkeleton count={3} />;
  }

  if (knowledgeQuery.isError) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent cursor-pointer"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Go back
        </button>
        <ErrorPanel
          error={knowledgeQuery.error}
          onRetry={() => void knowledgeQuery.refetch()}
        />
      </div>
    );
  }

  const knowledge = knowledgeQuery.data;
  if (!knowledge) return null;

  const doc = documentQuery.data;
  const content = contentQuery.data;
  const relatedItems = relatedQuery.data?.items ?? [];

  const renderDocumentPages = (pages: DocumentPage[], highlight: DocumentHighlight | null) => (
    <div className="space-y-4">
      {pages.map((pageObj) => (
        <div
          key={pageObj.page}
          className="rounded-xl border border-border bg-canvas p-5 space-y-3"
        >
          <div className="flex items-center justify-between border-b border-border pb-2 text-xs tabular-nums text-ink-muted">
            <span className="font-semibold text-ink-secondary">Page {pageObj.page}</span>
            <span className="font-mono text-[11px]">
              Chars {pageObj.char_start}–{pageObj.char_end}
            </span>
          </div>
          <div className="evidence-serif text-[15px] leading-7 text-ink whitespace-pre-wrap">
            {renderHighlightedText(pageObj.text, highlight, pageObj.char_start)}
          </div>
        </div>
      ))}
    </div>
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-secondary hover:text-accent transition-colors cursor-pointer"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Back
        </button>
        <span className="font-mono text-xs text-ink-muted">
          Knowledge ID: {knowledge.knowledge_id}
        </span>
      </div>

      {/* Document & Provenance Header */}
      <header className="card-surface rounded-xl p-6 space-y-5">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={knowledge.knowledge_type} tone="slate" />
            <StatusBadge status={knowledge.status} showDot />
            {knowledge.project && (
              <span className="rounded-md border border-accent-border bg-accent-soft px-2.5 py-0.5 text-xs font-medium text-accent">
                {knowledge.project}
              </span>
            )}
          </div>

          <h1 className="editorial-heading text-[26px] sm:text-[30px] font-semibold leading-tight text-ink">
            {doc?.title ?? knowledge.document.title}
          </h1>
        </div>

        <dl className="grid grid-cols-1 gap-4 border-t border-border pt-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <dt className="text-ink-muted font-medium">Source platform</dt>
            <dd className="font-semibold text-ink">
              {formatSourcePlatform(doc?.source_type ?? knowledge.document.source_type)}
              {doc?.source_name ? ` (${doc.source_name})` : ''}
            </dd>
          </div>

          <div className="space-y-1">
            <dt className="text-ink-muted font-medium">Author</dt>
            <dd className="inline-flex items-center gap-1.5 font-semibold text-ink">
              <User className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
              {doc?.author ?? knowledge.document.author ?? 'Not recorded'}
            </dd>
          </div>

          <div className="space-y-1">
            <dt className="text-ink-muted font-medium">Event date</dt>
            <dd className="inline-flex items-center gap-1.5 font-semibold tabular-nums text-ink">
              <Calendar className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
              {formatEventDate(knowledge.event_date ?? doc?.event_date)}
            </dd>
          </div>

          <div className="space-y-1">
            <dt className="text-ink-muted font-medium">Recorded in Echo</dt>
            <dd className="inline-flex items-center gap-1.5 font-medium tabular-nums text-ink-secondary">
              <Clock className="h-3.5 w-3.5 text-ink-muted" strokeWidth={1.75} aria-hidden="true" />
              {formatTimestamp(knowledge.created_at)}
            </dd>
          </div>
        </dl>

        {(doc?.source_url ?? knowledge.document.source_url) && (
          <div className="pt-1">
            <a
              href={(doc?.source_url ?? knowledge.document.source_url)!}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-accent hover:underline"
            >
              Open original external source
              <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            </a>
          </div>
        )}
      </header>

      {/* Main 2-column Intelligence Reader + Sticky Metadata Rail */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left 8 cols: Cited passage & full source document */}
        <div className="space-y-6 lg:col-span-8">
          <section
            aria-label="Cited knowledge passage"
            className="card-surface rounded-xl p-5 sm:p-6 space-y-3.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold text-ink-secondary">
                Cited Knowledge Passage (Chunk #{knowledge.chunk_index})
              </h2>
              {knowledge.source_reference.char_start !== null &&
                knowledge.source_reference.char_end !== null && (
                  <span className="font-mono text-xs text-ink-muted tabular-nums">
                    Offset {knowledge.source_reference.char_start}–
                    {knowledge.source_reference.char_end}
                  </span>
                )}
            </div>

            <EvidenceQuote
              quote={knowledge.content}
              sourceType={knowledge.document.source_type}
              title={knowledge.source_reference.title ?? knowledge.document.title}
              project={knowledge.project}
              eventDate={knowledge.event_date}
              ingestedDate={knowledge.created_at}
              page={knowledge.source_reference.page}
              section={knowledge.source_reference.section}
            />
          </section>

          {/* Full Document Content with Accessible Highlight */}
          <section
            aria-label="Full source document"
            className="card-surface rounded-xl p-5 sm:p-6 space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3.5">
              <div>
                <h2 className="editorial-heading text-lg font-semibold text-ink">
                  Source Document Preview
                </h2>
                {content && (
                  <p className="text-xs text-ink-muted mt-0.5">
                    {content.filename} · {content.mime_type}
                  </p>
                )}
              </div>
              {content?.highlight && (
                <span className="rounded-md border border-accent-border bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent">
                  Cited span highlighted
                  {content.highlight.page !== null ? ` (p. ${content.highlight.page})` : ''}
                </span>
              )}
            </div>

            {contentQuery.isPending ? (
              <CardSkeleton count={1} />
            ) : contentQuery.isError ? (
              <ErrorPanel
                error={contentQuery.error}
                title="Unable to load document content"
                onRetry={() => void contentQuery.refetch()}
              />
            ) : content ? (
              content.pages.length > 0 ? (
                renderDocumentPages(content.pages, content.highlight)
              ) : (
                <div className="rounded-xl border border-border bg-canvas p-5 evidence-serif text-[15px] leading-7 text-ink whitespace-pre-wrap">
                  {renderHighlightedText(content.text, content.highlight, 0)}
                </div>
              )
            ) : null}
          </section>
        </div>

        {/* Right 4 cols: Sticky Metadata & Relationships Rail */}
        <aside className="space-y-5 lg:col-span-4 lg:sticky lg:top-24 lg:self-start">
          {/* Extracted Entities */}
          <section aria-label="Extracted entities" className="card-surface rounded-xl p-5 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-ink">
              <Tag className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
              <span>Entities ({knowledge.entities.length})</span>
            </div>
            {knowledge.entities.length === 0 ? (
              <p className="text-xs text-ink-muted">No entities extracted for this chunk.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {knowledge.entities.map((entity, idx) => (
                  <span
                    key={`${entity.name}-${idx}`}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-canvas px-2.5 py-1 text-xs text-ink"
                  >
                    <span className="font-medium">{entity.name}</span>
                    <span className="text-[10px] font-medium uppercase tracking-wider text-ink-muted">
                      {entity.type}
                    </span>
                  </span>
                ))}
              </div>
            )}
          </section>

          {/* Version & Supersession History */}
          <section
            aria-label="Version and supersession history"
            className="card-surface rounded-xl p-5 space-y-3"
          >
            <div className="flex items-center gap-2 text-xs font-semibold text-ink">
              <History className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
              <span>Version &amp; Supersession History</span>
            </div>

            {knowledge.superseded_by_id && (
              <div className="rounded-lg border border-ochre-border bg-ochre-bg px-3.5 py-2.5 text-xs text-ochre-text">
                This record was superseded.{' '}
                <Link
                  to={`/evidence/${knowledge.superseded_by_id}`}
                  className="font-semibold underline"
                >
                  Open newer version
                </Link>
              </div>
            )}

            {knowledge.supersedes_id && (
              <div className="rounded-lg border border-border bg-canvas px-3.5 py-2.5 text-xs text-ink-secondary">
                Supersedes earlier record.{' '}
                <Link
                  to={`/evidence/${knowledge.supersedes_id}`}
                  className="font-semibold text-accent hover:underline"
                >
                  Inspect predecessor
                </Link>
              </div>
            )}

            {knowledge.version_history.length === 0 ? (
              <p className="text-xs text-ink-muted">Single recorded version.</p>
            ) : (
              <ol className="space-y-3 border-l-2 border-border pl-3.5">
                {knowledge.version_history.map((ver) => {
                  const isCurrentView = ver.knowledge_id === knowledge.knowledge_id;
                  return (
                    <li key={ver.knowledge_id} className="space-y-1 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <StatusBadge status={ver.status} />
                        <span className="tabular-nums text-ink-muted">
                          {formatEventDate(ver.event_date)}
                        </span>
                      </div>
                      {isCurrentView ? (
                        <span className="block font-semibold text-ink">Current view</span>
                      ) : (
                        <Link
                          to={`/evidence/${ver.knowledge_id}`}
                          className="block font-semibold text-accent hover:underline"
                        >
                          View version {ver.knowledge_id.slice(0, 8)}
                        </Link>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
          </section>

          {/* Related Memories */}
          <section aria-label="Related memories" className="card-surface rounded-xl p-5 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-ink">
              <GitBranch className="h-3.5 w-3.5 text-accent" strokeWidth={1.75} aria-hidden="true" />
              <span>Related Memories ({relatedItems.length})</span>
            </div>

            {relatedQuery.isPending ? (
              <p className="text-xs text-ink-muted">Loading related memories...</p>
            ) : relatedQuery.isError ? (
              <ErrorPanel error={relatedQuery.error} title="Could not load related records" />
            ) : relatedItems.length === 0 ? (
              <p className="text-xs text-ink-muted">
                No linked memories recorded for this knowledge unit.
              </p>
            ) : (
              <div className="space-y-3">
                {relatedItems.map((rel) => (
                  <Link
                    key={`${rel.knowledge_id}-${rel.relationship_type}`}
                    to={`/evidence/${rel.knowledge_id}`}
                    className="group block rounded-xl border border-border bg-canvas p-3.5 space-y-2 hover:border-accent transition-colors"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <StatusBadge
                        status={rel.relationship_type}
                        label={formatLabel(rel.relationship_type)}
                      />
                      {rel.requires_human_review && (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ochre-text">
                          <AlertTriangle className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                          Review
                        </span>
                      )}
                    </div>
                    <div className="flex items-start justify-between gap-1.5 text-xs font-semibold text-ink group-hover:text-accent transition-colors">
                      <span>{rel.title}</span>
                      <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-ink-muted group-hover:text-accent" strokeWidth={1.75} aria-hidden="true" />
                    </div>
                    <p className="text-xs leading-relaxed text-ink-secondary line-clamp-2">
                      {rel.snippet}
                    </p>
                    <SourceChip project={rel.project} eventDate={rel.event_date} />
                  </Link>
                ))}
              </div>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
