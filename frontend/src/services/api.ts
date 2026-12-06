import type {
  ApiEnvelope,
  AskRequest,
  AskResponse,
  AuditLogItem,
  AuthMeResponse,
  AuthPermissionsResponse,
  ConversationResponse,
  DashboardAnomalyExplanation,
  DashboardSummary,
  DecisionDetail,
  DecisionItem,
  DemoUsersResponse,
  DiscoveryDetail,
  DiscoveryFeedbackRequest,
  DiscoveryItem,
  DiscoverySort,
  DiscoveryStatus,
  DocumentContentResponse,
  DocumentDetail,
  HealthResponse,
  IngestionJob,
  JobStatus,
  KnowledgeDetail,
  KnowledgeType,
  LoginRequest,
  LoginResponse,
  PaginatedList,
  ProjectsResponse,
  ReadyResponse,
  RelatedKnowledgeResponse,
  SearchRequest,
  SearchResponse,
  SourcesResponse,
  SourceType,
  TimelineItem,
  UploadDocumentResponse,
  ValidationErrorDetail,
  VisibilityLevel,
} from '../types/api';

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '');

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ValidationErrorDetail[];
  readonly requestId: string | undefined;
  readonly retryAfter: number | undefined;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: ValidationErrorDetail[];
    requestId?: string;
    retryAfter?: number;
  }) {
    super(params.message);
    this.name = 'ApiError';
    this.status = params.status;
    this.code = params.code;
    this.details = params.details ?? [];
    this.requestId = params.requestId;
    this.retryAfter = params.retryAfter;
  }
}

export type AuthTokenProvider = (opts?: { forceRefresh?: boolean }) => Promise<string | null>;

let activeToken: string | null = null;
let tokenProvider: AuthTokenProvider | null = null;
const unauthorizedListeners = new Set<() => void>();

export function setAuthToken(token: string | null): void {
  activeToken = token;
}

export function setTokenProvider(provider: AuthTokenProvider | null): void {
  tokenProvider = provider;
}

export function getAuthToken(): string | null {
  return activeToken;
}

export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    listener();
  }
}

function parseRetryAfter(headerValue: string | null): number | undefined {
  if (!headerValue) return undefined;
  const seconds = Number(headerValue);
  if (!Number.isNaN(seconds) && Number.isFinite(seconds) && seconds >= 0) {
    return Math.ceil(seconds);
  }
  const dateMs = Date.parse(headerValue);
  if (!Number.isNaN(dateMs)) {
    const diffSeconds = Math.ceil((dateMs - Date.now()) / 1000);
    return diffSeconds > 0 ? diffSeconds : 1;
  }
  return undefined;
}

function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      sp.set(key, String(value));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

function defaultMessageForStatus(status: number): string {
  switch (status) {
    case 400:
      return 'The request could not be processed. Please review your input.';
    case 401:
      return 'Your session is missing or expired. Please sign in again.';
    case 403:
      return 'You do not have permission to access this resource.';
    case 404:
      return 'The requested record could not be found or is unavailable.';
    case 409:
      return 'This action conflicts with the current record state.';
    case 422:
      return 'One or more fields failed validation.';
    case 429:
      return 'Too many requests. Please wait briefly before trying again.';
    default:
      return status >= 500
        ? 'An unexpected server error occurred. Please retry in a moment.'
        : 'The request failed.';
  }
}

function defaultCodeForStatus(status: number): string {
  switch (status) {
    case 400:
      return 'BAD_REQUEST';
    case 401:
      return 'UNAUTHENTICATED';
    case 403:
      return 'FORBIDDEN';
    case 404:
      return 'NOT_FOUND';
    case 409:
      return 'CONFLICT';
    case 422:
      return 'VALIDATION_ERROR';
    case 429:
      return 'RATE_LIMITED';
    default:
      return 'INTERNAL_ERROR';
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
  skipAuth?: boolean;
  suppressUnauthorizedEvent?: boolean;
  raw?: boolean;
  _retriedAuth?: boolean;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    formData,
    signal,
    skipAuth = false,
    suppressUnauthorizedEvent = false,
    raw = false,
    _retriedAuth = false,
  } = options;

  const headers: Record<string, string> = {
    Accept: 'application/json',
  };

  let usedToken: string | null = null;
  if (!skipAuth) {
    usedToken = tokenProvider ? await tokenProvider({ forceRefresh: _retriedAuth }) : activeToken;
    if (usedToken) {
      headers['Authorization'] = `Bearer ${usedToken}`;
    }
  }

  let requestBody: BodyInit | undefined;
  if (formData) {
    requestBody = formData;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(body);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: requestBody,
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError({
      status: 0,
      code: 'NETWORK_ERROR',
      message: 'Unable to reach the Echo API server. Verify your connection and API URL.',
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const retryAfter = parseRetryAfter(response.headers.get('Retry-After'));

  let parsed: unknown = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    // On 401 with a dynamic token provider (e.g. 15-min Neon JWT expiry), refresh once and retry
    if (response.status === 401 && !skipAuth && tokenProvider && !_retriedAuth) {
      const refreshedToken = await tokenProvider({ forceRefresh: true });
      if (refreshedToken && refreshedToken !== usedToken) {
        return apiRequest<T>(path, { ...options, _retriedAuth: true });
      }
    }

    const envelope = parsed as Partial<ApiEnvelope<unknown>> | null;
    const errorObj = envelope?.error ?? null;
    const requestId = envelope?.meta?.request_id ?? response.headers.get('X-Request-ID') ?? undefined;
    const details = Array.isArray(errorObj?.details)
      ? (errorObj.details as ValidationErrorDetail[])
      : [];

    if (response.status === 401 && !suppressUnauthorizedEvent) {
      notifyUnauthorized();
    }

    throw new ApiError({
      status: response.status,
      code: errorObj?.code || defaultCodeForStatus(response.status),
      message: errorObj?.message || defaultMessageForStatus(response.status),
      details,
      requestId,
      retryAfter,
    });
  }

  if (raw) {
    return parsed as T;
  }

  const envelope = parsed as ApiEnvelope<T> | null;
  if (!envelope || typeof envelope !== 'object' || !('success' in envelope)) {
    throw new ApiError({
      status: response.status,
      code: 'INVALID_RESPONSE',
      message: 'The server returned an unexpected response format.',
    });
  }

  if (!envelope.success) {
    const errorObj = envelope.error;
    throw new ApiError({
      status: response.status,
      code: errorObj?.code || 'INTERNAL_ERROR',
      message: errorObj?.message || 'The request did not succeed.',
      details: errorObj?.details ?? [],
      requestId: envelope.meta?.request_id,
      retryAfter,
    });
  }

  return envelope.data as T;
}

// --- Typed Endpoint Functions ---

export const api = {
  // Auth
  login(payload: LoginRequest) {
    return apiRequest<LoginResponse>('/auth/login', {
      method: 'POST',
      body: payload,
      skipAuth: true,
      suppressUnauthorizedEvent: true,
    });
  },

  getDemoUsers(signal?: AbortSignal) {
    return apiRequest<DemoUsersResponse>('/auth/demo-users', {
      skipAuth: true,
      suppressUnauthorizedEvent: true,
      signal,
    });
  },

  getMe(signal?: AbortSignal) {
    return apiRequest<AuthMeResponse>('/auth/me', { signal });
  },

  getPermissions(signal?: AbortSignal) {
    return apiRequest<AuthPermissionsResponse>('/auth/permissions', { signal });
  },

  // Reference
  getProjects(signal?: AbortSignal) {
    return apiRequest<ProjectsResponse>('/projects', { signal });
  },

  getSources(signal?: AbortSignal) {
    return apiRequest<SourcesResponse>('/sources', { signal });
  },

  // Ingestion
  uploadDocument(params: {
    file: File;
    project_id?: string;
    knowledge_type?: KnowledgeType;
    event_date?: string;
    visibility?: VisibilityLevel;
  }) {
    const formData = new FormData();
    formData.append('file', params.file);
    if (params.project_id) formData.append('project_id', params.project_id);
    if (params.knowledge_type) formData.append('knowledge_type', params.knowledge_type);
    if (params.event_date) formData.append('event_date', params.event_date);
    if (params.visibility) formData.append('visibility', params.visibility);

    return apiRequest<UploadDocumentResponse>('/documents/upload', {
      method: 'POST',
      formData,
    });
  },

  getIngestionJobs(
    params?: { status?: JobStatus | ''; limit?: number; cursor?: string | null },
    signal?: AbortSignal,
  ) {
    const qs = buildQuery({
      status: params?.status,
      limit: params?.limit,
      cursor: params?.cursor,
    });
    return apiRequest<PaginatedList<IngestionJob>>(`/ingestion/jobs${qs}`, { signal });
  },

  getIngestionJob(jobId: string, signal?: AbortSignal) {
    return apiRequest<IngestionJob>(`/ingestion/jobs/${encodeURIComponent(jobId)}`, { signal });
  },

  // Discoveries
  getDiscoveries(
    params?: {
      status?: DiscoveryStatus | '';
      project_id?: string;
      sort?: DiscoverySort;
      limit?: number;
      cursor?: string | null;
    },
    signal?: AbortSignal,
  ) {
    const qs = buildQuery({
      status: params?.status,
      project_id: params?.project_id,
      sort: params?.sort,
      limit: params?.limit,
      cursor: params?.cursor,
    });
    return apiRequest<PaginatedList<DiscoveryItem>>(`/discoveries${qs}`, { signal });
  },

  getDiscovery(discoveryId: string, signal?: AbortSignal) {
    return apiRequest<DiscoveryDetail>(`/discoveries/${encodeURIComponent(discoveryId)}`, {
      signal,
    });
  },

  submitDiscoveryFeedback(discoveryId: string, payload: DiscoveryFeedbackRequest) {
    return apiRequest<DiscoveryItem>(
      `/discoveries/${encodeURIComponent(discoveryId)}/feedback`,
      {
        method: 'PATCH',
        body: payload,
      },
    );
  },

  // Knowledge & Documents
  getKnowledge(knowledgeId: string, signal?: AbortSignal) {
    return apiRequest<KnowledgeDetail>(`/knowledge/${encodeURIComponent(knowledgeId)}`, { signal });
  },

  getRelatedKnowledge(knowledgeId: string, signal?: AbortSignal) {
    return apiRequest<RelatedKnowledgeResponse>(
      `/knowledge/${encodeURIComponent(knowledgeId)}/related`,
      { signal },
    );
  },

  getDocument(documentId: string, signal?: AbortSignal) {
    return apiRequest<DocumentDetail>(`/documents/${encodeURIComponent(documentId)}`, { signal });
  },

  getDocumentContent(documentId: string, knowledgeId?: string, signal?: AbortSignal) {
    const qs = buildQuery({ knowledge_id: knowledgeId });
    return apiRequest<DocumentContentResponse>(
      `/documents/${encodeURIComponent(documentId)}/content${qs}`,
      { signal },
    );
  },

  // Search & Ask
  searchMemory(payload: SearchRequest) {
    return apiRequest<SearchResponse>('/search', {
      method: 'POST',
      body: payload,
    });
  },

  askMemory(payload: AskRequest) {
    return apiRequest<AskResponse>('/ask', {
      method: 'POST',
      body: payload,
    });
  },

  getConversation(conversationId: string, signal?: AbortSignal) {
    return apiRequest<ConversationResponse>(
      `/conversations/${encodeURIComponent(conversationId)}`,
      { signal },
    );
  },

  // Timeline & Decisions
  getTimeline(
    params?: {
      project_id?: string;
      from?: string;
      to?: string;
      event_type?: string;
      limit?: number;
      cursor?: string | null;
    },
    signal?: AbortSignal,
  ) {
    const qs = buildQuery({
      project_id: params?.project_id,
      from: params?.from,
      to: params?.to,
      event_type: params?.event_type,
      limit: params?.limit,
      cursor: params?.cursor,
    });
    return apiRequest<PaginatedList<TimelineItem>>(`/timeline${qs}`, { signal });
  },

  getDecisions(
    params?: {
      status?: string;
      project_id?: string;
      limit?: number;
      cursor?: string | null;
    },
    signal?: AbortSignal,
  ) {
    const qs = buildQuery({
      status: params?.status,
      project_id: params?.project_id,
      limit: params?.limit,
      cursor: params?.cursor,
    });
    return apiRequest<PaginatedList<DecisionItem>>(`/decisions${qs}`, { signal });
  },

  getDecision(decisionId: string, signal?: AbortSignal) {
    return apiRequest<DecisionDetail>(`/decisions/${encodeURIComponent(decisionId)}`, { signal });
  },

  // Dashboard & Audit
  getDashboardSummary(
    params?: {
      project_id?: string;
      source_type?: SourceType | '';
      date_from?: string;
      date_to?: string;
    },
    signal?: AbortSignal,
  ) {
    const qs = buildQuery({
      project_id: params?.project_id,
      source_type: params?.source_type,
      date_from: params?.date_from,
      date_to: params?.date_to,
    });
    return apiRequest<DashboardSummary>(`/dashboard/summary${qs}`, { signal });
  },

  explainAnomaly(anomalyId: string, signal?: AbortSignal) {
    return apiRequest<DashboardAnomalyExplanation>(
      `/dashboard/anomalies/${encodeURIComponent(anomalyId)}/explain`,
      { method: 'POST', signal },
    );
  },

  getAuditLogs(params?: { limit?: number; cursor?: string | null }, signal?: AbortSignal) {
    const qs = buildQuery({
      limit: params?.limit,
      cursor: params?.cursor,
    });
    return apiRequest<PaginatedList<AuditLogItem>>(`/audit-logs${qs}`, { signal });
  },

  // Health (no envelope)
  getHealth(signal?: AbortSignal) {
    return apiRequest<HealthResponse>('/health', { skipAuth: true, raw: true, signal });
  },

  getReady(signal?: AbortSignal) {
    return apiRequest<ReadyResponse>('/ready', { skipAuth: true, raw: true, signal });
  },
};
