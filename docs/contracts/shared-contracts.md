# Project Echo - Shared Contracts (frozen for the Render build)

Source of truth for field names: `docs/prompts/*.txt` + the master prompt. Conflicts C1-C12 are resolved in `contract-issues.md`.
The generated OpenAPI document (`docs/contracts/openapi.yaml`, produced by `backend/scripts/export_openapi.py`) is authoritative for exact schemas; this file is the human-readable summary the frontend was built against.

## Conventions
- Base path `/api/v1`. All JSON routes return the envelope (health endpoints are the documented exception).
- UUID ids everywhere. Timestamps are UTC ISO-8601 ending in `Z`.
- `created_at` = when Echo stored a record. `event_date` = when the underlying event happened.
- Auth: `Authorization: Bearer <jwt>` (demo mode: `POST /auth/login`). Organization is derived from the token, never from client input.
- Lists: `limit` (max 100, default 20) + opaque `cursor`; response `{items:[...], next_cursor}`.
- Embeddings are never returned by any route.
- Error codes: `BAD_REQUEST 400`, `UNAUTHENTICATED 401`, `FORBIDDEN 403`, `NOT_FOUND 404`, `CONFLICT 409`, `VALIDATION_ERROR 422` (`details[]` = `{field,message}`), `RATE_LIMITED 429` (+`Retry-After`), `INTERNAL_ERROR 500`.
- 403 and 404 for ACL-restricted documents are deliberately indistinguishable (`NOT_FOUND`) for resources the user cannot see; `FORBIDDEN` is used for role-gated routes (e.g. audit logs).

## Enums
- `knowledge_type`: email, meeting_note, decision, incident, project_update, technical_discussion, report, other, unknown
- `source_type`: gmail, outlook, teams, drive, onedrive, sharepoint, upload, manual, webhook
- connector `status`: not_configured, connected, syncing, error
- job `status`: queued, processing, completed, failed, skipped; `stage`: validation, extraction, deduplication, classification, chunking, embedding, discovery, storage, completed
- discovery `status`: candidate, surfaced, confirmed_useful, dismissed, resolved
- answer `confidence`: supported, partial, insufficient
- `relationship_type`: related_to, supersedes, contradicts, caused_by, resolved_by, discussed_in, owned_by
- `historical_outcome`: resolved, unresolved, superseded, contradicted, unknown
- roles: admin, analyst, viewer

## Routes (data payloads inside the envelope)

### Auth
- `POST /auth/login` `{email,password}` -> `{access_token, token_type:"bearer", expires_in, user}` (demo only)
- `GET /auth/demo-users` -> `{items:[{email,name,role,password_hint}], notice}` (404 outside demo mode)
- `GET /auth/me` -> `{user:{id,email,name,role}, organization:{id,name}, mode:{auth_mode,demo_mode,llm_provider,llm_live,llm_model,llm_target_type,adaption_github_connector_enabled,adaption_mcp_oauth_enabled,embedding_provider,embedding_model,embedding_dimension}}`
- `GET /auth/permissions` -> `{role, permissions:[string]}`

### Reference
- `GET /projects` -> `{items:[{id,name,status,created_at}]}`
- `GET /sources` -> `{items:[{id,source_type,name,status,last_sync_at,last_error,documents_processed,account,note}]}` (one entry per platform; unconfigured ones are `not_configured`, never fabricated)

### Ingestion
- `POST /ingestion/events` header `Idempotency-Key`, auth `X-Echo-Webhook-Secret` (or `X-Echo-Signature: sha256=<hmac>`); body per Team 2 section 4 (`event_id, source_id?, source_type, document{external_id,title,content,mime_type,source_url,author,event_date,project_id,storage_uri}, access{visibility,allowed_user_ids}`) -> `202 {job_id, document_id, status:"queued", deduplicated:boolean}`
- `POST /documents/upload` multipart (`file`, `project_id?`, `knowledge_type?`, `event_date?`, `visibility?`=organization|restricted) -> `202` same shape. Types: pdf, docx, txt, md. Max 5 MB.
- `GET /ingestion/jobs?status=&limit=&cursor=` -> `{items:[Job], next_cursor}`
- `GET /ingestion/jobs/{job_id}` -> `Job`
- `Job` = `{job_id, document_id, document_title, status, stage, progress:null, attempts, error, knowledge_units_count, created_at, updated_at}` (`progress` is null unless genuinely measured)

### Discovery
- `DiscoveryItem` = `{discovery_id, discovery_run_id, trigger_knowledge_id, trigger:{knowledge_id,document_id,title,project,project_id,event_date,snippet}, knowledge_id, document_id, title, historical_project, historical_project_id, relevance_score, overlooked_score, score_components:{semantic_similarity,keyword_score,entity_overlap,relationship_score}, discovery_reason:[string], historical_outcome, historical_date, source_reference:{title,page,section,url,char_start,char_end}, snippet, status, requires_review, feedback, reviewer_id, feedback_at, created_at}`
- `GET /discoveries?status=&project_id=&sort=relevance|overlooked|recent&limit=&cursor=` -> `{items:[DiscoveryItem], next_cursor}`
- `GET /discoveries/{discovery_id}` -> `DiscoveryItem & {trigger_content, historical_content, explanation, scoring:{weights,formula,overlooked_formula,note}}`
- `PATCH /discoveries/{discovery_id}/feedback` `{status, feedback?}` -> `DiscoveryItem` (status in surfaced|confirmed_useful|dismissed|resolved; invalid transitions -> 409)
- Scores are ranking scores in [0,1], NOT probabilities.

### Knowledge and documents
- `GET /knowledge/{id}` -> `{knowledge_id, document_id, project_id, project, knowledge_type, content, chunk_index, event_date, valid_from, valid_to, status, supersedes_id, superseded_by_id, source_reference, entities:[{name,type}], document:{document_id,title,source_type,author,source_url}, version_history:[{knowledge_id,status,event_date,valid_from,valid_to,supersedes_id}], created_at}`
- `GET /knowledge/{id}/related` -> `{items:[{knowledge_id,document_id,title,project,relationship_type,confidence,requires_human_review,snippet,event_date}]}`
- `GET /documents/{id}` -> `{document_id,title,source_type,source_name,author,source_url,mime_type,event_date,project_id,project,processing_status,content_hash,version,supersedes_document_id,knowledge_units_count,created_at}`
- `GET /documents/{id}/content` -> `{document_id,mime_type,filename,text,pages:[{page,text,char_start,char_end}],highlight:null|{page,char_start,char_end}}` (`?knowledge_id=` fills `highlight`)

### Search / Ask
- `POST /search` `{query, filters:{project_ids,source_types,knowledge_types,date_from,date_to}, limit, cursor}` -> `{results:[{knowledge_id,document_id,title,project,content_snippet,similarity_score,score_components:{semantic_similarity,keyword_score,entity_overlap,relationship_score,rrf_score},source:{document_id,document_title,page,section},event_date,knowledge_type}], next_cursor}`
- `POST /ask` `{conversation_id, question, filters:{project_ids,date_from,date_to}}` -> `{conversation_id, message_id, answer, confidence, insufficient_evidence, citations:[{knowledge_id,document_id,title,page,section,snippet,project,event_date}], follow_up_suggestions:[string], provider:{name,mode:"mock"|"live",model,target_type,note,fallback_used,fallback_reason,usage}}` (`503 LLM_CONFIGURATION_ERROR` if `LLM_PROVIDER=adaption` is missing credentials/model)
- `GET /conversations/{id}` -> `{conversation_id, messages:[{id,role,content,citations,created_at}]}`

### Timeline / decisions / dashboard / audit
- `GET /timeline?project_id=&from=&to=&event_type=&limit=&cursor=` -> `{items:[{event_id,title,event_type,project_id,project,event_date,created_at,status,knowledge_id,source_document_id,relationship:null|{relationship_type,related_knowledge_id,rationale,requires_human_review}}], next_cursor}`
- `GET /decisions?status=&project_id=&limit=&cursor=` -> `{items:[Decision], next_cursor}`; `Decision` = `{decision_id,title,statement,rationale,decision_date,status,owner:null|{id,name},project_id,project,knowledge_id,supersedes_id,superseded_by_id}`
- `GET /decisions/{id}` -> `Decision & {previous_decision:null|Decision, superseding_decision:null|Decision, evidence:[{knowledge_id,document_id,title,snippet}], conflicts:[{relationship_type,other_decision_id,other_title,explanation,requires_human_review}]}`
- `GET /dashboard/summary?project_id=&source_type=&date_from=&date_to=` -> `{documents_processed,knowledge_units,discoveries_pending,active_sources,ingestion_status:{queued,processing,completed,failed,skipped},recent_activity:[{type,title,at,resource_type,resource_id}],anomalies:[{anomaly_id,project_id,project,is_anomaly,severity,anomaly_score,primary_predictor,calibrated_percentile,raw_anomaly_score,raw_threshold,percentile_threshold,feature_window,window_start,window_end,baseline_status,model_status,model_unavailable_reason,training_data_type,input_features,rules_baseline:{is_anomaly,score,severity,reason_codes,model_version,baseline_status}|null,reason_codes,method,model_version,requires_human_review,review_status,score_note,related_documents:[{document_id,knowledge_id,title,knowledge_type,event_date}],llm_explanation:object|null,created_at}],generated_at}` (`calibrated_percentile` is an empirical anomaly percentile vs. held-out normal scores, NOT a probability; `related_documents` and `llm_explanation` are strictly filtered by SQL document ACL; no model file paths, OAuth tokens, or raw embeddings are exposed)
- `POST /dashboard/anomalies/{anomaly_id}/explain` -> `{anomaly_id,project_id,summary,confidence,insufficient_evidence,citations,follow_up_suggestions,provider,warnings,immutable_prediction_note,generated_at}` (read-only LLM explanation; never alters Isolation Forest prediction fields)
- `GET /integrations/adaption/status?verify_live=false` -> non-secret Adaption LLM, Stack, GitHub connector, and MCP OAuth status
- `POST /integrations/github/inspect` `{question}` -> read-only GitHub inspection via Adaption's existing managed GitHub OAuth connector (`allowed_tools={read_only:true}`; destructive intents rejected `422`)
- `GET /integrations/adaption-mcp/status`, `POST /integrations/adaption-mcp/authorize`, `GET /integrations/adaption-mcp/callback`, `POST /integrations/adaption-mcp/revoke` -> optional direct Adaption MCP OAuth 2.1 + PKCE S256 endpoints (disabled `403` by default when `ADAPTION_MCP_OAUTH_ENABLED=false`; never return raw tokens)
- `GET /audit-logs?limit=&cursor=` (admin) -> `{items:[{id,actor_id,actor_email,action,resource_type,resource_id,outcome,created_at,metadata}], next_cursor}`

### Health (no envelope)
- `GET /health` -> `{"status":"healthy","service":"echo-api","version":"1.0.0"}`
- `GET /ready` -> `{"status":"ready"|"not_ready","database":bool,"pgvector":bool,"migrations":bool,"worker":{"enabled":bool,"running":bool}}` (never calls the LLM)

## Demo users (seeded, synthetic, demo mode only)
- `admin@echo.demo` / `analyst@echo.demo` / `viewer@echo.demo`; password for all: `echo-demo-2026` (development only).
- The `viewer` cannot read a restricted Orion postmortem addendum (used to prove ACL enforcement).
