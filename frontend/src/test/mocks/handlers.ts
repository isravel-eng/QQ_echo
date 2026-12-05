/**
 * MOCKED TEST FIXTURES — Vitest / MSW ONLY (never bundled in production app)
 *
 * Synthetic Orion / Atlas scenario records strictly matching docs/contracts/shared-contracts.md.
 */
import { http, HttpResponse } from 'msw';
import type {
  ApiEnvelope,
  AskResponse,
  AuditLogItem,
  AuthMeResponse,
  AuthPermissionsResponse,
  DashboardAnomalyExplanation,
  DashboardSummary,
  DecisionDetail,
  DecisionItem,
  DemoUsersResponse,
  DiscoveryDetail,
  DiscoveryItem,
  DocumentContentResponse,
  DocumentDetail,
  IngestionJob,
  KnowledgeDetail,
  LoginResponse,
  PaginatedList,
  ProjectsResponse,
  RelatedKnowledgeResponse,
  SearchResponse,
  SourcesResponse,
  TimelineItem,
  UploadDocumentResponse,
} from '../../types/api';

export const API = 'http://localhost:8000/api/v1';

export const IDS = {
  org: '11111111-1111-4111-8111-111111111111',
  userAnalyst: '22222222-2222-4222-8222-222222222222',
  projectOrion: '33333333-3333-4333-8333-333333333331',
  projectAtlas: '33333333-3333-4333-8333-333333333332',
  docOrion: '44444444-4444-4444-8444-444444444441',
  docAtlas: '44444444-4444-4444-8444-444444444442',
  knowledgeOrion: '55555555-5555-4555-8555-555555555551',
  knowledgeAtlas: '55555555-5555-4555-8555-555555555552',
  knowledgeRelated: '55555555-5555-4555-8555-555555555553',
  discovery1: '66666666-6666-4666-8666-666666666661',
  discoveryRun1: '66666666-6666-4666-8666-666666666699',
  decision1: '77777777-7777-4777-8777-777777777771',
  decisionPrev: '77777777-7777-4777-8777-777777777770',
  decisionConflict: '77777777-7777-4777-8777-777777777772',
  job1: '88888888-8888-4888-8888-888888888881',
  conversation1: '99999999-9999-4999-8999-999999999991',
  message1: '99999999-9999-4999-8999-999999999992',
};

export function ok<T>(data: T, requestId = 'req-test-0001'): ApiEnvelope<T> {
  return {
    success: true,
    data,
    meta: { request_id: requestId, timestamp: '2026-12-05T10:30:00Z' },
    error: null,
  };
}

export function fail(
  code: string,
  message: string,
  details: Array<{ field: string; message: string }> = [],
  requestId = 'req-err-0001',
): ApiEnvelope<null> {
  return {
    success: false,
    data: null,
    meta: { request_id: requestId, timestamp: '2026-12-05T10:30:00Z' },
    error: { code, message, details },
  };
}

export const MOCK_ME: AuthMeResponse = {
  user: {
    id: IDS.userAnalyst,
    email: 'analyst@echo.demo',
    name: 'Elena Rostova',
    role: 'analyst',
  },
  organization: {
    id: IDS.org,
    name: 'Trivora Systems (Synthetic Demo)',
  },
  mode: {
    auth_mode: 'demo',
    demo_mode: true,
    llm_provider: 'adaption',
    llm_live: true,
    llm_model: 'stack/project-echo-memory',
    llm_target_type: 'stack',
    adaption_github_connector_enabled: true,
    adaption_mcp_oauth_enabled: false,
    embedding_provider: 'fastembed',
    embedding_model: 'all-MiniLM-L6-v2',
    embedding_dimension: 384,
  },
};

export const MOCK_PERMISSIONS: AuthPermissionsResponse = {
  role: 'analyst',
  permissions: ['documents:read', 'documents:upload', 'discoveries:feedback', 'ask:query'],
};

export const MOCK_DEMO_USERS: DemoUsersResponse = {
  items: [
    {
      email: 'admin@echo.demo',
      name: 'Admin User',
      role: 'admin',
      password_hint: 'echo-demo-2026',
    },
    {
      email: 'analyst@echo.demo',
      name: 'Elena Rostova',
      role: 'analyst',
      password_hint: 'echo-demo-2026',
    },
    {
      email: 'viewer@echo.demo',
      name: 'Read-Only Viewer',
      role: 'viewer',
      password_hint: 'echo-demo-2026',
    },
  ],
  notice: 'Seeded synthetic demo accounts for local/development evaluation only.',
};

export const MOCK_PROJECTS: ProjectsResponse = {
  items: [
    { id: IDS.projectOrion, name: 'Project Orion', status: 'archived', created_at: '2026-01-10T00:00:00Z' },
    { id: IDS.projectAtlas, name: 'Project Atlas', status: 'active', created_at: '2026-09-01T00:00:00Z' },
  ],
};

export const MOCK_DASHBOARD: DashboardSummary = {
  documents_processed: 42,
  knowledge_units: 318,
  discoveries_pending: 3,
  active_sources: 2,
  ingestion_status: {
    queued: 1,
    processing: 0,
    completed: 40,
    failed: 1,
    skipped: 0,
  },
  recent_activity: [
    {
      type: 'discovery',
      title: 'PgBouncer connection pool exhaustion matched Orion postmortem',
      at: '2026-12-05T09:45:00Z',
      resource_type: 'discovery',
      resource_id: IDS.discovery1,
    },
    {
      type: 'decision',
      title: 'Adopt transaction-mode pooling with bounded checkout timeout',
      at: '2026-12-04T16:20:00Z',
      resource_type: 'decision',
      resource_id: IDS.decision1,
    },
  ],
  anomalies: [
    {
      anomaly_id: 'aaaa1111-1111-4111-8111-111111111111',
      project_id: IDS.projectAtlas,
      project: 'Project Atlas',
      is_anomaly: true,
      severity: 'high',
      anomaly_score: 0.9987,
      primary_predictor: 'isolation_forest',
      calibrated_percentile: 0.9987,
      raw_anomaly_score: 0.181966,
      raw_threshold: 0.097918,
      percentile_threshold: 0.97,
      feature_window: '30d',
      window_start: '2026-11-05T09:00:00Z',
      window_end: '2026-12-05T09:00:00Z',
      baseline_status: 'sufficient_history',
      model_status: 'loaded',
      model_unavailable_reason: null,
      training_data_type: 'synthetic_demo_only',
      input_features: {
        incident_count: 15,
        previous_incident_average: 2.0,
        repeated_issue_ratio: 0.67,
        unresolved_incidents: 5,
        decision_reversal_count: 2,
      },
      rules_baseline: {
        is_anomaly: true,
        score: 0.72,
        severity: 'high',
        reason_codes: ['incident_frequency_spike', 'high_repeated_issue_ratio'],
        model_version: 'rules-baseline-v1.1',
        baseline_status: 'sufficient_history',
      },
      reason_codes: [
        'isolation_forest_threshold_exceeded',
        'incident_frequency_spike',
        'high_repeated_issue_ratio',
      ],
      method: 'isolation_forest_primary',
      model_version: 'echo-isolation-forest-synthetic-v1.0.0',
      requires_human_review: true,
      review_status: 'pending_review',
      score_note:
        'anomaly_score is the empirical percentile of the raw anomaly score against held-out normal calibration scores; it is not a probability.',
      related_documents: [
        {
          document_id: IDS.docAtlas,
          knowledge_id: IDS.knowledgeAtlas,
          title: 'Atlas Checkout Latency & Connection Pool Exhaustion Alert',
          knowledge_type: 'incident',
          event_date: '2026-12-04T14:00:00Z',
        },
      ],
      llm_explanation: null,
      created_at: '2026-12-05T09:00:00Z',
    },
  ],
  generated_at: '2026-12-05T10:30:00Z',
};

export const MOCK_DISCOVERY: DiscoveryItem = {
  discovery_id: IDS.discovery1,
  discovery_run_id: IDS.discoveryRun1,
  trigger_knowledge_id: IDS.knowledgeAtlas,
  trigger: {
    knowledge_id: IDS.knowledgeAtlas,
    document_id: IDS.docAtlas,
    title: 'Atlas Checkout Latency & Connection Pool Exhaustion Alert',
    project: 'Project Atlas',
    project_id: IDS.projectAtlas,
    event_date: '2026-12-04T14:00:00Z',
    snippet: 'Atlas API workers exhausted PostgreSQL connections during peak load, causing 503 timeouts.',
  },
  knowledge_id: IDS.knowledgeOrion,
  document_id: IDS.docOrion,
  title: 'Orion Connection-Pool Exhaustion Postmortem & PgBouncer Mitigation',
  historical_project: 'Project Orion',
  historical_project_id: IDS.projectOrion,
  relevance_score: 0.91,
  overlooked_score: 0.74,
  score_components: {
    semantic_similarity: 0.89,
    keyword_score: 0.84,
    entity_overlap: 0.75,
    relationship_score: 0.62,
  },
  discovery_reason: [
    'High semantic overlap with PostgreSQL connection-pool exhaustion',
    'Cross-project match from archived Project Orion',
    'Shared infrastructure entities: PostgreSQL, PgBouncer',
  ],
  historical_outcome: 'resolved',
  historical_date: '2026-06-05T10:00:00Z',
  source_reference: {
    title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
    page: 4,
    section: 'Mitigation & Pool Sizing',
    url: 'https://archive.example.invalid/orion-postmortem',
    char_start: 120,
    char_end: 268,
  },
  snippet:
    'Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion under 3x traffic spikes.',
  status: 'candidate',
  requires_review: true,
  feedback: null,
  reviewer_id: null,
  feedback_at: null,
  created_at: '2026-12-05T09:45:00Z',
};

export const MOCK_DISCOVERY_DETAIL: DiscoveryDetail = {
  ...MOCK_DISCOVERY,
  trigger_content:
    'Project Atlas experienced repeated 503 responses at 14:00 UTC when API pods held idle PostgreSQL sessions across long external HTTP calls.',
  historical_content:
    'In June 2026, Project Orion suffered identical pool exhaustion. Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 resolved the incident permanently.',
  explanation:
    'Project Atlas exhibits the same PostgreSQL connection pool exhaustion signature resolved six months earlier in Project Orion.',
  scoring: {
    weights: {
      semantic_similarity: 0.45,
      keyword_score: 0.25,
      entity_overlap: 0.2,
      relationship_score: 0.1,
    },
    formula: '0.45*semantic + 0.25*keyword + 0.20*entity + 0.10*relationship',
    overlooked_formula: '0.50*cross_project_distance + 0.30*low_recent_access + 0.20*age_decay',
    note: 'Ranking scores in [0, 1]; not statistical probabilities.',
  },
};

export const MOCK_KNOWLEDGE: KnowledgeDetail = {
  knowledge_id: IDS.knowledgeOrion,
  document_id: IDS.docOrion,
  project_id: IDS.projectOrion,
  project: 'Project Orion',
  knowledge_type: 'incident',
  content:
    'Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion under 3x traffic spikes.',
  chunk_index: 2,
  event_date: '2026-06-05T10:00:00Z',
  valid_from: '2026-06-05T10:00:00Z',
  valid_to: null,
  status: 'current',
  supersedes_id: null,
  superseded_by_id: null,
  source_reference: {
    title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
    page: 4,
    section: 'Mitigation & Pool Sizing',
    url: 'https://archive.example.invalid/orion-postmortem',
    char_start: 35,
    char_end: 169,
  },
  entities: [
    { name: 'PostgreSQL', type: 'technology' },
    { name: 'PgBouncer', type: 'infrastructure' },
    { name: 'Project Orion', type: 'project' },
  ],
  document: {
    document_id: IDS.docOrion,
    title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
    source_type: 'upload',
    author: 'Marcus Vance',
    source_url: 'https://archive.example.invalid/orion-postmortem',
  },
  version_history: [
    {
      knowledge_id: IDS.knowledgeOrion,
      status: 'current',
      event_date: '2026-06-05T10:00:00Z',
      valid_from: '2026-06-05T10:00:00Z',
      valid_to: null,
      supersedes_id: null,
    },
  ],
  created_at: '2026-12-01T08:00:00Z',
};

export const MOCK_DOCUMENT: DocumentDetail = {
  document_id: IDS.docOrion,
  title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
  source_type: 'upload',
  source_name: 'Manual Upload',
  author: 'Marcus Vance',
  source_url: 'https://archive.example.invalid/orion-postmortem',
  mime_type: 'application/pdf',
  event_date: '2026-06-05T10:00:00Z',
  project_id: IDS.projectOrion,
  project: 'Project Orion',
  processing_status: 'completed',
  content_hash: 'sha256-abcdef123456',
  version: 1,
  supersedes_document_id: null,
  knowledge_units_count: 6,
  created_at: '2026-12-01T08:00:00Z',
};

export const MOCK_DOCUMENT_CONTENT: DocumentContentResponse = {
  document_id: IDS.docOrion,
  mime_type: 'application/pdf',
  filename: 'orion-q2-postmortem.pdf',
  text: 'Section 4 Mitigation & Pool Sizing: Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion under 3x traffic spikes. Follow-up load tests verified stability.',
  pages: [
    {
      page: 4,
      text: 'Section 4 Mitigation & Pool Sizing: Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion under 3x traffic spikes. Follow-up load tests verified stability.',
      char_start: 0,
      char_end: 211,
    },
  ],
  highlight: {
    page: 4,
    char_start: 36,
    char_end: 170,
  },
};

export const MOCK_RELATED: RelatedKnowledgeResponse = {
  items: [
    {
      knowledge_id: IDS.knowledgeRelated,
      document_id: IDS.docAtlas,
      title: 'Atlas Checkout Latency & Connection Pool Exhaustion Alert',
      project: 'Project Atlas',
      relationship_type: 'related_to',
      confidence: 0.88,
      requires_human_review: false,
      snippet: 'Atlas API workers hit max PostgreSQL connections during peak checkout load.',
      event_date: '2026-12-04T14:00:00Z',
    },
  ],
};

export const MOCK_ASK_RESPONSE: AskResponse = {
  conversation_id: IDS.conversation1,
  message_id: IDS.message1,
  answer:
    'In Project Orion (June 2026), connection-pool exhaustion was resolved by switching PgBouncer to transaction pooling and capping per-pod connection pools to 8.',
  confidence: 'supported',
  insufficient_evidence: false,
  citations: [
    {
      knowledge_id: IDS.knowledgeOrion,
      document_id: IDS.docOrion,
      title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
      page: 4,
      section: 'Mitigation & Pool Sizing',
      snippet:
        'Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion under 3x traffic spikes.',
      project: 'Project Orion',
      event_date: '2026-06-05T10:00:00Z',
    },
  ],
  follow_up_suggestions: [
    'What pool checkout timeout was set after the Orion postmortem?',
  ],
  provider: {
    name: 'adaption',
    mode: 'live',
    model: 'stack/project-echo-memory',
    target_type: 'stack',
    note: 'Live inference via Adaption Inference Stack (stack/project-echo-memory -> gemma-4-26b-a4b-it).',
    fallback_used: false,
    fallback_reason: null,
    usage: {
      input_tokens: 413,
      prompt_tokens: 413,
      output_tokens: 185,
      total_tokens: 598,
    },
  },
};

export const MOCK_ANOMALY_EXPLANATION: DashboardAnomalyExplanation = {
  anomaly_id: 'aaaa1111-1111-4111-8111-111111111111',
  project_id: IDS.projectAtlas,
  summary:
    'The primary Isolation Forest model flagged Project Atlas at the 99.9th calibrated anomaly percentile (threshold 97.0th pct) due to a 7.5x incident spike and repeated PostgreSQL connection pool failures.',
  confidence: 'supported',
  insufficient_evidence: false,
  citations: [
    {
      knowledge_id: IDS.knowledgeAtlas,
      document_id: IDS.docAtlas,
      title: 'Atlas Checkout Latency & Connection Pool Exhaustion Alert',
      page: 1,
      section: null,
      snippet: 'Atlas API workers exhausted PostgreSQL connections during peak load, causing 503 timeouts.',
      project: 'Project Atlas',
      event_date: '2026-12-04T14:00:00Z',
    },
  ],
  follow_up_suggestions: ['Review PgBouncer transaction pooling mitigation from Project Orion'],
  provider: {
    name: 'adaption',
    mode: 'live',
    model: 'stack/project-echo-memory',
    target_type: 'stack',
    note: 'Live inference via Adaption Inference Stack (stack/project-echo-memory -> gemma-4-26b-a4b-it).',
    fallback_used: false,
    fallback_reason: null,
    usage: {
      input_tokens: 510,
      output_tokens: 140,
      total_tokens: 650,
    },
  },
  warnings: [],
  immutable_prediction_note:
    'Explanation generated by read-only LLM reasoning; primary anomaly status, score, calibrated percentile, and severity remain strictly authoritative from Isolation Forest.',
  generated_at: '2026-12-05T10:35:00Z',
};

export const MOCK_SEARCH_RESPONSE: SearchResponse = {
  results: [
    {
      knowledge_id: IDS.knowledgeOrion,
      document_id: IDS.docOrion,
      title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
      project: 'Project Orion',
      content_snippet:
        'Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion.',
      similarity_score: 0.91,
      score_components: {
        semantic_similarity: 0.89,
        keyword_score: 0.84,
        entity_overlap: 0.75,
        relationship_score: 0.62,
        rrf_score: 0.88,
      },
      source: {
        document_id: IDS.docOrion,
        document_title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
        page: 4,
        section: 'Mitigation & Pool Sizing',
      },
      event_date: '2026-06-05T10:00:00Z',
      knowledge_type: 'incident',
    },
  ],
  next_cursor: null,
};

export const MOCK_TIMELINE: PaginatedList<TimelineItem> = {
  items: [
    {
      event_id: 'evt-1',
      title: 'Atlas Checkout Connection Pool Exhaustion',
      event_type: 'incident',
      project_id: IDS.projectAtlas,
      project: 'Project Atlas',
      event_date: '2026-12-04T14:00:00Z',
      created_at: '2026-12-05T08:10:00Z',
      status: 'current',
      knowledge_id: IDS.knowledgeAtlas,
      source_document_id: IDS.docAtlas,
      relationship: {
        relationship_type: 'related_to',
        related_knowledge_id: IDS.knowledgeOrion,
        rationale: 'Matches earlier Orion PgBouncer mitigation',
        requires_human_review: true,
      },
    },
    {
      event_id: 'evt-2',
      title: 'Orion Database Pool Exhaustion Postmortem',
      event_type: 'incident',
      project_id: IDS.projectOrion,
      project: 'Project Orion',
      event_date: '2026-06-05T10:00:00Z',
      created_at: '2026-12-01T08:00:00Z',
      status: 'resolved',
      knowledge_id: IDS.knowledgeOrion,
      source_document_id: IDS.docOrion,
      relationship: null,
    },
  ],
  next_cursor: null,
};

export const MOCK_DECISIONS: PaginatedList<DecisionItem> = {
  items: [
    {
      decision_id: IDS.decision1,
      title: 'Adopt PgBouncer Transaction Pooling Across Services',
      statement:
        'All Python backend services must connect through PgBouncer in transaction pooling mode with max 8 connections per pod.',
      rationale: 'Prevents connection starvation observed during Project Orion load spikes.',
      decision_date: '2026-06-12T00:00:00Z',
      status: 'current',
      owner: { id: IDS.userAnalyst, name: 'Elena Rostova' },
      project_id: IDS.projectOrion,
      project: 'Project Orion',
      knowledge_id: IDS.knowledgeOrion,
      supersedes_id: IDS.decisionPrev,
      superseded_by_id: null,
    },
  ],
  next_cursor: null,
};

export const MOCK_DECISION_DETAIL: DecisionDetail = {
  ...MOCK_DECISIONS.items[0],
  previous_decision: {
    decision_id: IDS.decisionPrev,
    title: 'Direct Per-Pod SQLAlchemy Pool Size 25',
    statement: 'Connect pods directly to PostgreSQL with pool_size=25.',
    rationale: 'Initial prototype simplicity.',
    decision_date: '2026-01-20T00:00:00Z',
    status: 'superseded',
    owner: { id: IDS.userAnalyst, name: 'Elena Rostova' },
    project_id: IDS.projectOrion,
    project: 'Project Orion',
    knowledge_id: null,
    supersedes_id: null,
    superseded_by_id: IDS.decision1,
  },
  superseding_decision: null,
  evidence: [
    {
      knowledge_id: IDS.knowledgeOrion,
      document_id: IDS.docOrion,
      title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
      snippet:
        'Switching PgBouncer to transaction pooling and capping per-pod pool size to 8 eliminated connection exhaustion.',
    },
  ],
  conflicts: [
    {
      relationship_type: 'contradicts',
      other_decision_id: IDS.decisionConflict,
      other_title: 'Atlas Session-Scoped Prepared Statements',
      explanation:
        'Prepared statements require session mode unless disabled in driver configuration.',
      requires_human_review: true,
    },
  ],
};

export const MOCK_JOBS: PaginatedList<IngestionJob> = {
  items: [
    {
      job_id: IDS.job1,
      document_id: IDS.docOrion,
      document_title: 'Orion Q2 Postmortem — Database Pool Exhaustion.pdf',
      status: 'completed',
      stage: 'completed',
      progress: null,
      attempts: 1,
      error: null,
      knowledge_units_count: 6,
      created_at: '2026-12-01T07:59:00Z',
      updated_at: '2026-12-01T08:00:00Z',
    },
  ],
  next_cursor: null,
};

export const MOCK_SOURCES: SourcesResponse = {
  items: [
    {
      id: 'src-upload',
      source_type: 'upload',
      name: 'Manual Document Upload',
      status: 'connected',
      last_sync_at: '2026-12-05T09:30:00Z',
      last_error: null,
      documents_processed: 42,
      account: 'Built-in API upload',
      note: 'Accepts PDF, DOCX, TXT, and MD up to 5 MB.',
    },
    {
      id: 'src-gmail',
      source_type: 'gmail',
      name: 'Gmail Connector (Ag1)',
      status: 'not_configured',
      last_sync_at: null,
      last_error: null,
      documents_processed: 0,
      account: null,
      note: 'Configure OAuth in Activepieces/backend to enable ingestion.',
    },
    {
      id: 'src-teams',
      source_type: 'teams',
      name: 'Microsoft Teams (Ag2)',
      status: 'not_configured',
      last_sync_at: null,
      last_error: null,
      documents_processed: 0,
      account: null,
      note: 'Awaiting tenant connector configuration.',
    },
  ],
};

export const MOCK_AUDIT_LOGS: PaginatedList<AuditLogItem> = {
  items: [
    {
      id: 'audit-1',
      actor_id: IDS.userAnalyst,
      actor_email: 'analyst@echo.demo',
      action: 'discovery.feedback',
      resource_type: 'discovery',
      resource_id: IDS.discovery1,
      outcome: 'success',
      created_at: '2026-12-05T10:00:00Z',
      metadata: { status: 'confirmed_useful' },
    },
  ],
  next_cursor: null,
};

export const handlers = [
  http.get(`${API}/auth/demo-users`, () => HttpResponse.json(ok(MOCK_DEMO_USERS))),

  http.post(`${API}/auth/login`, async ({ request }) => {
    const body = (await request.json()) as { email?: string; password?: string };
    if (!body.email || body.password !== 'echo-demo-2026') {
      return HttpResponse.json(fail('UNAUTHENTICATED', 'Invalid email or password.'), {
        status: 401,
      });
    }
    const payload: LoginResponse = {
      access_token: 'mock-jwt-token-for-tests',
      token_type: 'bearer',
      expires_in: 3600,
      user: MOCK_ME.user,
    };
    return HttpResponse.json(ok(payload));
  }),

  http.get(`${API}/auth/me`, () => HttpResponse.json(ok(MOCK_ME))),
  http.get(`${API}/auth/permissions`, () => HttpResponse.json(ok(MOCK_PERMISSIONS))),
  http.get(`${API}/projects`, () => HttpResponse.json(ok(MOCK_PROJECTS))),
  http.get(`${API}/sources`, () => HttpResponse.json(ok(MOCK_SOURCES))),
  http.get(`${API}/dashboard/summary`, () => HttpResponse.json(ok(MOCK_DASHBOARD))),
  http.post(`${API}/dashboard/anomalies/:anomalyId/explain`, () =>
    HttpResponse.json(ok(MOCK_ANOMALY_EXPLANATION)),
  ),

  http.get(`${API}/discoveries`, () =>
    HttpResponse.json(ok<PaginatedList<DiscoveryItem>>({ items: [MOCK_DISCOVERY], next_cursor: null })),
  ),

  http.get(`${API}/discoveries/:discoveryId`, () => HttpResponse.json(ok(MOCK_DISCOVERY_DETAIL))),

  http.patch(`${API}/discoveries/:discoveryId/feedback`, async ({ request }) => {
    const body = (await request.json()) as { status: DiscoveryItem['status']; feedback?: string };
    return HttpResponse.json(
      ok<DiscoveryItem>({
        ...MOCK_DISCOVERY,
        status: body.status,
        feedback: body.feedback ?? null,
        reviewer_id: IDS.userAnalyst,
        feedback_at: '2026-12-05T10:35:00Z',
      }),
    );
  }),

  http.get(`${API}/knowledge/:knowledgeId`, () => HttpResponse.json(ok(MOCK_KNOWLEDGE))),
  http.get(`${API}/knowledge/:knowledgeId/related`, () => HttpResponse.json(ok(MOCK_RELATED))),
  http.get(`${API}/documents/:documentId`, () => HttpResponse.json(ok(MOCK_DOCUMENT))),
  http.get(`${API}/documents/:documentId/content`, () =>
    HttpResponse.json(ok(MOCK_DOCUMENT_CONTENT)),
  ),

  http.post(`${API}/ask`, () => HttpResponse.json(ok(MOCK_ASK_RESPONSE))),
  http.post(`${API}/search`, () => HttpResponse.json(ok(MOCK_SEARCH_RESPONSE))),

  http.get(`${API}/timeline`, () => HttpResponse.json(ok(MOCK_TIMELINE))),
  http.get(`${API}/decisions`, () => HttpResponse.json(ok(MOCK_DECISIONS))),
  http.get(`${API}/decisions/:decisionId`, () => HttpResponse.json(ok(MOCK_DECISION_DETAIL))),

  http.post(`${API}/documents/upload`, () =>
    HttpResponse.json(
      ok<UploadDocumentResponse>({
        job_id: IDS.job1,
        document_id: IDS.docAtlas,
        status: 'queued',
        deduplicated: false,
      }),
      { status: 202 },
    ),
  ),

  http.get(`${API}/ingestion/jobs`, () => HttpResponse.json(ok(MOCK_JOBS))),
  http.get(`${API}/ingestion/jobs/:jobId`, () => HttpResponse.json(ok(MOCK_JOBS.items[0]))),

  http.get(`${API}/audit-logs`, () => HttpResponse.json(ok(MOCK_AUDIT_LOGS))),
];
