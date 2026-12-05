# Project Echo — System Architecture (Render-First)

## Component Flow

```mermaid
flowchart LR
  C["Ag1-Ag4 Connectors / Activepieces (local)"] -->|"POST /api/v1/ingestion/events (HMAC/secret)"| API
  FE["React 19 + TS SPA (Render Static Site)"] -->|"HTTPS REST /api/v1 + Bearer JWT"| API["FastAPI echo-api (Render Free Web Service, Singapore)"]
  API -->|"enqueue (202)"| Q[("ingestion_jobs table")]
  W["In-process single-concurrency worker (SKIP LOCKED)"] -->|"claim & process"| Q
  W -->|"pure typed calls"| AI["ai_engine (FastEmbed MiniLM ONNX 384-d + supplied Isolation Forest + rules + RRF + discovery + evolution)"]
  API -->|"search / ask / explain"| AI
  AI -->|"Responses API (ADAPTION_API_KEY, store=False)"| ADP["Adaption Labs (Hosted Model or Active Inference Stack + Managed GitHub OAuth Connector)"]
  API -.optional opt-in OAuth 2.1 PKCE.-> MCP["Adaption MCP Server (ADAPTION_MCP_OAUTH_ENABLED=false default)"]
  AI -.optional legacy fallback.-> GEM["Gemini Developer API (google-genai)"]
  API --> DB[("PostgreSQL 17 + pgvector + GIN FTS + BYTEA blobs + RLS")]
  W --> DB
```

## Key Architectural Guarantees
1. **Single Memory Engine**: No swarm of autonomous LLM agents. Ag1–Ag4 are event normalizers feeding `POST /api/v1/ingestion/events`.
2. **Strict Module Boundaries**:
   - `ai_engine/` is pure, typed, stateless (except bounded embedding cache), and never touches PostgreSQL.
   - `backend/` owns schema/migrations, transactions, auth/RBAC, SQL-level ACLs + PostgreSQL RLS, job durability, and authoritative citation validation.
   - `frontend/` calls Backend REST APIs only and receives zero embeddings and zero secrets.
3. **Render Free Compatibility & Worker Transaction Semantics**:
   - One Web Service (single Uvicorn worker, FastEmbed ONNX CPU instead of PyTorch to stay within 512 MB RAM).
   - Durable PostgreSQL job queue (`ingestion_jobs` with per-org `SELECT ... FOR UPDATE SKIP LOCKED`, bounded retries, exponential backoff, startup recovery) — zero paid Render Background Worker or Redis required.
   - **Two-transaction + SAVEPOINT worker atomicity**:
     - *Transaction 1 (Claim)*: claims one due queued job, sets `status='processing'` and `attempts += 1`, and commits immediately so a sudden crash/restart leaves durable state for `recover_interrupted_jobs()`.
     - *Transaction 2 (Attempt)*: sets `app.current_organization_id` and executes all processing writes (`KnowledgeUnit`, `EntityRecord`, `KnowledgeEntity`, `Relationship`, `Event`, `Decision`, `DiscoveryRun`, `DiscoveryCandidateRecord`, `AnomalyEvent`, and `SourceDocument` status) inside a PostgreSQL `SAVEPOINT` (`db.begin_nested()`). Any failure rolls back the `SAVEPOINT` completely (zero partial rows survive), and the outer transaction commits only the job retry/error state (or terminal `failed` once `attempts >= max_attempts`).
   - PostgreSQL `BYTEA` prototype storage (`document_blobs`, strict 5 MB cap) behind `StorageProvider` so uploads survive Render's ephemeral filesystem restarts, with an S3-compatible adapter stub ready for post-hackathon scaling.
4. **Primary Isolation Forest Anomaly Pipeline**:
   - **Artifact location & lazy loading**: The supplied pretrained `sklearn.ensemble.IsolationForest` (`echo-isolation-forest-synthetic-v1.0.0`, synthetic-demo calibration artifact) lives under `ai_engine/models/anomaly/isolation_forest_pipeline.joblib` (gitignored) alongside tracked `metadata.json` and `README.md`, configurable via `ECHO_ANOMALY_MODEL_PATH`. `ai_engine/ai_engine/anomaly/model_loader.py` lazily loads and caches the bundle on first inference after verifying existence, `metadata.json` schema, SHA-256 integrity, exact 5-feature estimator order, and `scikit-learn`/`numpy`/`joblib` major.minor compatibility.
   - **Feature construction**: `backend/app/workers/processor.py` (`derive_project_anomaly_features`) computes bounded 30-day `event_date` aggregates (deduplicated per `document_id`, deterministic entity/token `repeated_issue_ratio`, observed prior-window average without fabricating a baseline, windowed unresolved counts, and windowed decision reversals). `ai_engine/ai_engine/anomaly/features.py` (`to_model_feature_input`) adapts these into the exact 5-feature vector `[incident_count, previous_incident_average, repeated_issue_ratio, unresolved_incidents, decision_reversal_count]`, excluding `spike_ratio` and raising `InsufficientHistoryError` whenever `previous_incident_average is None` (never substituting `0`). Existing 6-d rules-baseline vector semantics (`to_feature_vector`) remain untouched.
   - **Prediction generation**: `ai_engine/ai_engine/anomaly/detector.py` evaluates `raw_anomaly_score = -model.decision_function(X)[0]`, determines `is_anomaly = raw_anomaly_score >= metadata.raw_anomaly_threshold` (`0.097918`), and computes `calibrated_percentile` as the empirical percentile against the 794 sorted held-out normal scores in `metadata.json` (explicitly labelled an anomaly percentile, never a probability of failure). `rules-baseline-v1.1` runs independently as an inspectable diagnostic signal with zero weighted averaging. When history is insufficient (`skipped_insufficient_history`) or the model artifact is unavailable (`rules_baseline_fallback`), Echo explicitly reports the reason and retains the rules-only result without silently substituting another model.
   - **Persistence & Dashboard delivery**: Inside `_persist_document_pipeline`'s PostgreSQL `SAVEPOINT`, `_update_project_anomaly()` persists full prediction metadata, rules-baseline diagnostics, input features, review status, and contributing `related_document_ids` into `anomaly_events` (subject to fail-closed `FORCE ROW LEVEL SECURITY`), upserting in-place on identical `(organization_id, project_id, window_start, window_end)` windows to prevent duplicates. `backend/app/services/dashboard.py` serves enriched predictions via `GET /api/v1/dashboard/summary` with `related_documents` strictly filtered by `authorized_document_clause(SourceDocument.id, auth)` (never exposing model file paths or raw embeddings), and `frontend/src/pages/DashboardPage.tsx` renders the full anomaly card with percentile, threshold, rules diagnostic, model version, feature window, reason codes, review status, and evidence links.
   - **Deployment provisioning**: `scripts/provision_anomaly_model.py` copies or downloads the `.joblib` binary over HTTPS and validates its SHA-256 against tracked `metadata.json` before atomically moving it into `ECHO_ANOMALY_MODEL_PATH` (or default `ai_engine/models/anomaly/`).
5. **Adaption Labs LLM, Stack, GitHub Connector & OAuth Separation**:
   - **Responses API (`AdaptionProvider`)**: Calls `Adaption(api_key=ADAPTION_API_KEY).responses.create(model=ADAPTION_MODEL, instructions=..., input=..., temperature=0.1, max_output_tokens=600, store=False)` and parses `response.output_text` JSON with prompt-injection isolation, strict backend citation verification, token usage recording, explicit config errors (`LLMConfigurationError`), and deterministic extractive fallback on transient API failures.
   - **Hosted Model vs. Inference Stack**: Accepts either a hosted model ID or an active Stack (`stack/<slug>` / `stack:<slug>`). For internal PostgreSQL-grounded Q&A (`Ask Memory`) and anomaly explanations (`explain_anomaly`), Stack calls pass `tools=[]` and `agentic_memory=False` so Project Echo's PostgreSQL + `pgvector` remains the sole authoritative memory and latency stays lean.
   - **Adaption-Managed GitHub OAuth Connector**: Reuses the existing GitHub connection in Adaption (`server_label="github"`, `connect="oauth"`) enabled on the Stack. Exposed strictly through read-only `inspect_github_readonly` / `POST /api/v1/integrations/github/inspect` with `allowed_tools={"read_only": True}` and upfront destructive-intent blocking; zero GitHub tokens ever touch Project Echo.
   - **Optional Direct MCP OAuth 2.1 (`backend/app/security/adaption_mcp_oauth.py`)**: Disabled by default (`ADAPTION_MCP_OAUTH_ENABLED=false`). Implements RFC 9728 + RFC 8414 discovery, PKCE S256, single-use `state`, RFC 9207 `iss` validation, exact `redirect_uri` check, Fernet-encrypted token storage, refresh-token rotation, and revocation for `ADAPTION_MCP_SERVER_URL`. Enforces strict audience separation so MCP OAuth tokens are NEVER sent to the Responses API.
6. **Read-Only Intelligence**: Echo can emit evidence-grounded answers, read-only anomaly explanations, and non-executable `ActionProposal` records, but never alters Isolation Forest scores or executes operational mutations.
