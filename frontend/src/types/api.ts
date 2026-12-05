/**
 * Project Echo — Frontend API Types
 * Frozen 1:1 mirror of docs/contracts/shared-contracts.md
 */

export type KnowledgeType =
  | 'email'
  | 'meeting_note'
  | 'decision'
  | 'incident'
  | 'project_update'
  | 'technical_discussion'
  | 'report'
  | 'other'
  | 'unknown';

export type SourceType =
  | 'gmail'
  | 'outlook'
  | 'teams'
  | 'drive'
  | 'onedrive'
  | 'sharepoint'
  | 'upload'
  | 'manual'
  | 'webhook';

export type ConnectorStatus = 'not_configured' | 'connected' | 'syncing' | 'error';

export type JobStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'skipped';

export type JobStage =
  | 'validation'
  | 'extraction'
  | 'deduplication'
  | 'classification'
  | 'chunking'
  | 'embedding'
  | 'discovery'
  | 'storage'
  | 'completed';

export type DiscoveryStatus =
  | 'candidate'
  | 'surfaced'
  | 'confirmed_useful'
  | 'dismissed'
  | 'resolved';

export type FeedbackStatus = 'surfaced' | 'confirmed_useful' | 'dismissed' | 'resolved';

export type AnswerConfidence = 'supported' | 'partial' | 'insufficient';

export type RelationshipType =
  | 'related_to'
  | 'supersedes'
  | 'contradicts'
  | 'caused_by'
  | 'resolved_by'
  | 'discussed_in'
  | 'owned_by';

export type HistoricalOutcome =
  | 'resolved'
  | 'unresolved'
  | 'superseded'
  | 'contradicted'
  | 'unknown';

export type UserRole = 'admin' | 'analyst' | 'viewer';

export type VisibilityLevel = 'organization' | 'restricted';

export type DiscoverySort = 'relevance' | 'overlooked' | 'recent';

// Envelope & Error Types

export interface ApiMeta {
  request_id: string;
  timestamp: string;
}

export interface ValidationErrorDetail {
  field: string;
  message: string;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: ValidationErrorDetail[];
}

export interface ApiEnvelope<T> {
  success: boolean;
  data: T | null;
  meta: ApiMeta;
  error: ApiErrorBody | null;
}

export interface PaginatedList<T> {
  items: T[];
  next_cursor: string | null;
}

// Auth

export interface UserSummary {
  id: string;
  email: string;
  name: string;
  role: UserRole;
}

export interface OrganizationSummary {
  id: string;
  name: string;
}

export interface DeploymentMode {
  auth_mode: string;
  demo_mode: boolean;
  llm_provider: string;
  llm_live: boolean;
  llm_model: string | null;
  llm_target_type?: 'stack' | 'hosted_model' | 'mock' | null;
  adaption_github_connector_enabled?: boolean;
  adaption_mcp_oauth_enabled?: boolean;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimension: number;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  user: UserSummary;
}

export interface DemoUserOption {
  email: string;
  name: string;
  role: UserRole;
  password_hint: string;
}

export interface DemoUsersResponse {
  items: DemoUserOption[];
  notice: string;
}

export interface AuthMeResponse {
  user: UserSummary;
  organization: OrganizationSummary;
  mode: DeploymentMode;
}

export interface AuthPermissionsResponse {
  role: UserRole;
  permissions: string[];
}

// Reference

export interface ProjectItem {
  id: string;
  name: string;
  status: string;
  created_at: string;
}

export interface ProjectsResponse {
  items: ProjectItem[];
}

export interface SourceItem {
  id: string;
  source_type: SourceType;
  name: string;
  status: ConnectorStatus;
  last_sync_at: string | null;
  last_error: string | null;
  documents_processed: number;
  account: string | null;
  note: string | null;
}

export interface SourcesResponse {
  items: SourceItem[];
}

// Ingestion

export interface UploadDocumentResponse {
  job_id: string;
  document_id: string;
  status: 'queued';
  deduplicated: boolean;
}

export interface IngestionJob {
  job_id: string;
  document_id: string;
  document_title: string | null;
  status: JobStatus;
  stage: JobStage | string | null;
  progress: number | null;
  attempts: number;
  error: string | null;
  knowledge_units_count: number | null;
  created_at: string;
  updated_at: string;
}

// Discovery

export interface DiscoveryTrigger {
  knowledge_id: string;
  document_id: string;
  title: string;
  project: string | null;
  project_id: string | null;
  event_date: string | null;
  snippet: string;
}

export interface ScoreComponents {
  semantic_similarity: number;
  keyword_score: number;
  entity_overlap: number;
  relationship_score: number;
  rrf_score?: number;
}

export interface SourceReference {
  title: string | null;
  page: number | null;
  section: string | null;
  url: string | null;
  char_start: number | null;
  char_end: number | null;
}

export interface DiscoveryItem {
  discovery_id: string;
  discovery_run_id: string;
  trigger_knowledge_id: string;
  trigger: DiscoveryTrigger;
  knowledge_id: string;
  document_id: string;
  title: string;
  historical_project: string | null;
  historical_project_id: string | null;
  relevance_score: number;
  overlooked_score: number;
  score_components: ScoreComponents;
  discovery_reason: string[];
  historical_outcome: HistoricalOutcome;
  historical_date: string | null;
  source_reference: SourceReference;
  snippet: string;
  status: DiscoveryStatus;
  requires_review: boolean;
  feedback: string | null;
  reviewer_id: string | null;
  feedback_at: string | null;
  created_at: string;
}

export interface DiscoveryScoringInfo {
  weights: Record<string, number>;
  formula: string;
  overlooked_formula: string;
  note: string;
}

export interface DiscoveryDetail extends DiscoveryItem {
  trigger_content: string;
  historical_content: string;
  explanation: string;
  scoring: DiscoveryScoringInfo;
}

export interface DiscoveryFeedbackRequest {
  status: FeedbackStatus;
  feedback?: string;
}

// Knowledge & Documents

export interface KnowledgeEntity {
  name: string;
  type: string;
}

export interface KnowledgeDocumentSummary {
  document_id: string;
  title: string;
  source_type: SourceType;
  author: string | null;
  source_url: string | null;
}

export interface KnowledgeVersionItem {
  knowledge_id: string;
  status: string;
  event_date: string | null;
  valid_from: string | null;
  valid_to: string | null;
  supersedes_id: string | null;
}

export interface KnowledgeDetail {
  knowledge_id: string;
  document_id: string;
  project_id: string | null;
  project: string | null;
  knowledge_type: KnowledgeType;
  content: string;
  chunk_index: number;
  event_date: string | null;
  valid_from: string | null;
  valid_to: string | null;
  status: string;
  supersedes_id: string | null;
  superseded_by_id: string | null;
  source_reference: SourceReference;
  entities: KnowledgeEntity[];
  document: KnowledgeDocumentSummary;
  version_history: KnowledgeVersionItem[];
  created_at: string;
}

export interface RelatedKnowledgeItem {
  knowledge_id: string;
  document_id: string;
  title: string;
  project: string | null;
  relationship_type: RelationshipType;
  confidence: number | null;
  requires_human_review: boolean;
  snippet: string;
  event_date: string | null;
}

export interface RelatedKnowledgeResponse {
  items: RelatedKnowledgeItem[];
}

export interface DocumentDetail {
  document_id: string;
  title: string;
  source_type: SourceType;
  source_name: string | null;
  author: string | null;
  source_url: string | null;
  mime_type: string;
  event_date: string | null;
  project_id: string | null;
  project: string | null;
  processing_status: string;
  content_hash: string;
  version: number;
  supersedes_document_id: string | null;
  knowledge_units_count: number;
  created_at: string;
}

export interface DocumentPage {
  page: number;
  text: string;
  char_start: number;
  char_end: number;
}

export interface DocumentHighlight {
  page: number | null;
  char_start: number;
  char_end: number;
}

export interface DocumentContentResponse {
  document_id: string;
  mime_type: string;
  filename: string;
  text: string;
  pages: DocumentPage[];
  highlight: DocumentHighlight | null;
}

// Search & Ask

export interface SearchFilters {
  project_ids?: string[];
  source_types?: SourceType[];
  knowledge_types?: KnowledgeType[];
  date_from?: string | null;
  date_to?: string | null;
}

export interface SearchRequest {
  query: string;
  filters?: SearchFilters;
  limit?: number;
  cursor?: string | null;
}

export interface SearchResultSource {
  document_id: string;
  document_title: string;
  page: number | null;
  section: string | null;
}

export interface SearchResultItem {
  knowledge_id: string;
  document_id: string;
  title: string;
  project: string | null;
  content_snippet: string;
  similarity_score: number;
  score_components: ScoreComponents;
  source: SearchResultSource;
  event_date: string | null;
  knowledge_type: KnowledgeType;
}

export interface SearchResponse {
  results: SearchResultItem[];
  next_cursor: string | null;
}

export interface AskFilters {
  project_ids?: string[];
  date_from?: string | null;
  date_to?: string | null;
}

export interface AskRequest {
  conversation_id: string | null;
  question: string;
  filters?: AskFilters;
}

export interface AskCitation {
  knowledge_id: string;
  document_id: string;
  title: string;
  page: number | null;
  section: string | null;
  snippet: string;
  project: string | null;
  event_date: string | null;
}

export interface LLMTokenUsage {
  input_tokens?: number;
  prompt_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
}

export interface AskProviderInfo {
  name: string;
  mode: 'mock' | 'live';
  model: string | null;
  target_type?: 'stack' | 'hosted_model' | 'mock' | null;
  note: string | null;
  fallback_used?: boolean;
  fallback_reason?: string | null;
  usage?: LLMTokenUsage | null;
}

export interface AskResponse {
  conversation_id: string;
  message_id: string;
  answer: string;
  confidence: AnswerConfidence;
  insufficient_evidence: boolean;
  citations: AskCitation[];
  follow_up_suggestions: string[];
  provider: AskProviderInfo;
}

export interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: AskCitation[];
  created_at: string;
}

export interface ConversationResponse {
  conversation_id: string;
  messages: ConversationMessage[];
}

// Timeline, Decisions, Dashboard & Audit

export interface TimelineRelationship {
  relationship_type: RelationshipType;
  related_knowledge_id: string;
  rationale: string | null;
  requires_human_review: boolean;
}

export interface TimelineItem {
  event_id: string;
  title: string;
  event_type: KnowledgeType | string;
  project_id: string | null;
  project: string | null;
  event_date: string | null;
  created_at: string;
  status: string;
  knowledge_id: string | null;
  source_document_id: string | null;
  relationship: TimelineRelationship | null;
}

export interface DecisionOwner {
  id: string;
  name: string;
}

export interface DecisionItem {
  decision_id: string;
  title: string;
  statement: string;
  rationale: string | null;
  decision_date: string | null;
  status: string;
  owner: DecisionOwner | null;
  project_id: string | null;
  project: string | null;
  knowledge_id: string | null;
  supersedes_id: string | null;
  superseded_by_id: string | null;
}

export interface DecisionEvidenceItem {
  knowledge_id: string;
  document_id: string;
  title: string;
  snippet: string;
}

export interface DecisionConflictItem {
  relationship_type: RelationshipType;
  other_decision_id: string;
  other_title: string;
  explanation: string | null;
  requires_human_review: boolean;
}

export interface DecisionDetail extends DecisionItem {
  previous_decision: DecisionItem | null;
  superseding_decision: DecisionItem | null;
  evidence: DecisionEvidenceItem[];
  conflicts: DecisionConflictItem[];
}

export interface IngestionStatusCounts {
  queued: number;
  processing: number;
  completed: number;
  failed: number;
  skipped: number;
}

export interface DashboardActivityItem {
  type: string;
  title: string;
  at: string;
  resource_type: string;
  resource_id: string;
}

export interface DashboardAnomalyRulesBaseline {
  is_anomaly: boolean;
  score: number;
  severity: string;
  reason_codes: string[];
  model_version: string;
  baseline_status: 'sufficient_history' | 'insufficient_history' | string;
}

export interface DashboardAnomalyRelatedDocument {
  document_id: string;
  knowledge_id: string | null;
  title: string;
  knowledge_type: string;
  event_date: string | null;
}

export interface DashboardAnomalyExplanation {
  anomaly_id: string;
  project_id: string;
  summary: string;
  confidence: AnswerConfidence;
  insufficient_evidence: boolean;
  citations: AskCitation[];
  follow_up_suggestions: string[];
  provider: AskProviderInfo;
  warnings: string[];
  immutable_prediction_note: string;
  generated_at: string;
}

export interface DashboardAnomalyItem {
  anomaly_id?: string;
  project_id: string;
  project: string;
  is_anomaly?: boolean;
  severity: string;
  anomaly_score: number;
  primary_predictor?: 'isolation_forest' | 'rules_baseline' | string;
  calibrated_percentile?: number | null;
  raw_anomaly_score?: number | null;
  raw_threshold?: number | null;
  percentile_threshold?: number | null;
  feature_window?: string;
  window_start?: string | null;
  window_end?: string | null;
  baseline_status?: 'sufficient_history' | 'insufficient_history' | string;
  model_status?: 'loaded' | 'skipped_insufficient_history' | 'unavailable' | string;
  model_unavailable_reason?: string | null;
  training_data_type?: string | null;
  input_features?: Record<string, number | null> | null;
  rules_baseline?: DashboardAnomalyRulesBaseline | null;
  reason_codes: string[];
  method: string;
  model_version: string;
  requires_human_review?: boolean;
  review_status?: 'pending_review' | 'no_review_required' | string;
  score_note?: string;
  related_documents?: DashboardAnomalyRelatedDocument[];
  llm_explanation?: DashboardAnomalyExplanation | null;
  created_at: string;
}

export interface DashboardSummary {
  documents_processed: number;
  knowledge_units: number;
  discoveries_pending: number;
  active_sources: number;
  ingestion_status: IngestionStatusCounts;
  recent_activity: DashboardActivityItem[];
  anomalies: DashboardAnomalyItem[];
  generated_at: string;
}

export interface AuditLogItem {
  id: string;
  actor_id: string | null;
  actor_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  created_at: string;
  metadata: Record<string, unknown> | null;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface ReadyResponse {
  status: 'ready' | 'not_ready';
  database: boolean;
  pgvector: boolean;
  migrations: boolean;
  worker: {
    enabled: boolean;
    running: boolean;
  };
}
