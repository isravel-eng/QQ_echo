# AGENTS.md — Project Echo Working Rules

- **Architecture boundaries**:
  - `ai_engine/` is a pure callable Python package returning typed Pydantic results. It NEVER writes directly to PostgreSQL.
  - `backend/` is the single integration authority: REST `/api/v1`, auth/RBAC, SQL-level ACL + PostgreSQL RLS, Alembic migrations, durable PostgreSQL job queue (`ingestion_jobs` + `SELECT ... FOR UPDATE SKIP LOCKED`), citation validation, audit logging.
  - `frontend/` calls Backend REST APIs only via `VITE_API_BASE_URL`. Zero secrets in `VITE_*` variables or client bundles.
  - Connectors (Ag1–Ag4) normalize external events into `POST /api/v1/ingestion/events`. They are NOT independent LLM agents.
  - Echo is read-only organizational intelligence. Never execute recovery or infrastructure mutations.
- **Hosting target**: Render Free (1 Static Site + 1 Web Service in Singapore) + provider-neutral PostgreSQL 17 with `pgvector` (Docker locally, Neon Free or Render Postgres Free remotely). No Google Cloud / Azure / AWS / Redis / Kubernetes / paid Render workers.
- **Preserved specs**: Keep `docs/prompts/*.txt` intact. Keep `docs/contracts/shared-contracts.md` and `docs/contracts/openapi.yaml` synchronized with Backend routes.
- **Honesty rules**: Never fabricate connected OAuth sources, citations, or test results. Clearly label `mock` vs `live` AI mode.
