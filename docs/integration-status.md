# Project Echo — Integration Status

Honest per-capability status as of verification run:

| Area / Requirement | Status | Notes / Evidence |
|---|---|---|
| Monorepo layout, `.gitignore`, `.env.example`, `docker-compose.yml`, `pyproject.toml`, `scripts/` | `implemented` + `tested` | `scripts/check_env.py` passed; Postgres 17.12 + pgvector 0.8.7 running locally on `127.0.0.1:5433` |
| AI Engine (`ai_engine/`): extraction, chunking, classification, entities, FastEmbed MiniLM 384-d + cache, hybrid RRF, Forgotten Knowledge Discovery, anomaly baseline + experimental IF, memory evolution, grounded orchestrator | `implemented` + `tested` | `15/15` unit/acceptance tests passed + real FastEmbed evaluation benchmark passed |
| Backend API (`backend/`): 29 OpenAPI paths, standard envelope, Alembic 21-table migration + pgvector + GIN FTS + RLS, SQL ACLs, BYTEA 5 MB upload store, durable PostgreSQL `SKIP LOCKED` job queue & worker, citation validation, audit logs | `implemented` + `tested` | `8/8` integration tests passed against real Postgres 17 + pgvector + FastEmbed; Alembic `upgrade/downgrade/upgrade` verified; live Uvicorn smoke check verified |
| Frontend (`frontend/`): React 19 + TS + Vite + Tailwind v4 executive-editorial UI (11 routes, all UI states, ScoreBars, Evidence Viewer highlighting, non-optimistic discovery feedback, backoff job polling, ModeBanner) | `implemented` + `tested` | `typecheck`, `lint`, `29/29` Vitest+MSW tests, `vite build`, and `dist-secrets` scan passed |
| Seeded synthetic Orion / Atlas / Nova demo scenario | `implemented` + `tested` | `backend/scripts/seed_demo.py` idempotent & verified live |
| Optional Gemini Developer API (`GeminiDeveloperAPIProvider`) | `implemented` (`not_configured` locally) | Code & fallback tested; defaults to `LLM_PROVIDER=mock` until human supplies `GEMINI_API_KEY` + verified `GEMINI_MODEL` |
| Demo Authentication (`AUTH_MODE=demo`) | `mocked` (dev/demo only) | Clearly labelled in UI & API; PBKDF2 + HS256 JWT; production OIDC not configured |
| External OAuth Connectors (Gmail, Outlook, Teams, Drive, OneDrive, SharePoint) | `not_configured` | Adapter interfaces & honest `not_configured` UI status implemented; requires real OAuth apps & consent |
| Activepieces / Webhook Ingestion (`POST /api/v1/ingestion/events`) | `implemented` + `tested` | HMAC-SHA256 / shared secret + idempotency + versioning tested; Activepieces runs locally optionally |
| Render Deployment Prep (`render.yaml`, `backend/Dockerfile`, runbooks) | `implemented` (`pending` human approval) | Prepared for Render Free (Static Site + 1 Web Service in Singapore); **NOT deployed** |
| CI Workflow (`.github/workflows/ci.yml`) | `implemented` (`pending` push) | Configured for ruff, pytest + pgvector, and frontend checks |
