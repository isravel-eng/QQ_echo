# Project Echo — System Architecture (Render-First)

## Component Flow

```mermaid
flowchart LR
  C["Ag1-Ag4 Connectors / Activepieces (local)"] -->|"POST /api/v1/ingestion/events (HMAC/secret)"| API
  FE["React 19 + TS SPA (Render Static Site)"] -->|"HTTPS REST /api/v1 + Bearer JWT"| API["FastAPI echo-api (Render Free Web Service, Singapore)"]
  API -->|"enqueue (202)"| Q[("ingestion_jobs table")]
  W["In-process single-concurrency worker (SKIP LOCKED)"] -->|"claim & process"| Q
  W -->|"pure typed calls"| AI["ai_engine (FastEmbed MiniLM ONNX 384-d + rules + RRF + discovery + evolution)"]
  API -->|"search / ask"| AI
  AI -.optional synthetic only.-> GEM["Gemini Developer API (google-genai)"]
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
4. **Anomaly Signals (No External Model Artifact Loaded)**: Windowed numerical features (`event_date`-bounded 30-day windows, deterministic incident signature repeat ratio, observed prior-window average without fabricating baselines) feed `rules-baseline-v1.1` plus optional experimental Isolation Forest only when `>= 8` historical windows exist. No separately trained external anomaly-model artifact is present or loaded.
5. **Read-Only Intelligence**: Echo can emit a non-executable `ActionProposal` with evidence, but never executes operational/recovery changes.
