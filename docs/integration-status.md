# Project Echo — Integration Status

Honest per-capability status verified against the actual codebase and test runs:

| Area / Requirement | Status | Notes / Evidence |
|---|---|---|
| Monorepo layout, `.gitignore`, `.env.example`, `docker-compose.yml`, `constraints.txt`, `scripts/` | `implemented` + `tested` | Cross-platform Python 3.12 constraints shared by local dev, CI, and Docker; PG 17.12 + pgvector 0.8.7 on `127.0.0.1:5433` |
| AI Engine (`ai_engine/`): extraction, chunking, classification, entities, FastEmbed MiniLM 384-d + cache, hybrid RRF, Forgotten Knowledge Discovery, windowed anomaly features (`rules-baseline-v1.1` + experimental IF), memory evolution, grounded orchestrator | `implemented` + `tested` | `15/15` AI unit/acceptance tests + real FastEmbed ONNX evaluation (`Orion Hit@1: true`, `Nova false positive: false`, `citation validity: 3/3`) |
| Separately trained external anomaly model artifact | `not_placed` (out of scope) | Intentionally not present or loaded; rules baseline + experimental IF (`>= 8` windows) remain active |
| Backend API (`backend/`): 29 OpenAPI paths, standard envelope, Alembic `0001_initial` + `0002_rls_hardening`, SQL ACLs, fail-closed `FORCE ROW LEVEL SECURITY` on 18 tenant tables, BYTEA 5 MB upload store, atomic 2-tx + SAVEPOINT durable PostgreSQL worker | `implemented` + `tested` | `26/26` Backend tests (`test_backend_api`, `test_worker_transactions`, `test_rls_isolation` under non-superuser `echo_rls_app`, `test_anomaly_features`, `test_config_and_render`); disposable-DB Alembic cycle verified |
| Frontend (`frontend/`): React 19 + TS + Vite + Tailwind v4 executive-editorial UI (11 routes, all UI states, quick-fill demo login, ScoreBars, Evidence Viewer highlighting, non-optimistic discovery feedback, backoff job polling, ModeBanner) | `implemented` + `tested` | `npm ci`, `typecheck`, `lint` (0 warnings), `31/31` Vitest+MSW tests, `vite build`, and `dist-secrets` scan passed |
| Seeded synthetic Orion / Atlas / Nova demo scenario & repair | `implemented` + `tested` | `backend/scripts/seed_demo.py` idempotently repairs demo passwords (`echo-demo-2026`), roles, and org scoping |
| Optional Gemini Developer API (`GeminiDeveloperAPIProvider`) | `implemented` (`not_configured` locally) | Separated into `requirements-gemini.txt` / `ai_engine[gemini]`; defaults to `LLM_PROVIDER=mock` |
| Demo Authentication (`AUTH_MODE=demo`) | `mocked` (local/demo only) | Clearly labelled in UI & API; PBKDF2 + HS256 JWT; production OIDC not configured |
| External OAuth Connectors (Gmail, Outlook, Teams, Drive, OneDrive, SharePoint) | `not_configured` | Adapter interfaces & honest `not_configured` UI status; requires real OAuth apps & consent |
| Activepieces / Webhook Ingestion (`POST /api/v1/ingestion/events`) | `implemented` + `tested` | HMAC-SHA256 / shared secret + idempotency + versioning tested; Activepieces runs locally optionally |
| Docker & Render Deployment Prep (`render.yaml`, `backend/Dockerfile`, runbooks) | `implemented` + `tested` (`pending` human deployment approval) | `docker build` & `scripts/validate_render_blueprint.py` passed; Free tier only (Singapore API + Static Site); **NOT deployed** |
| GitHub Actions CI (`.github/workflows/ci.yml`) | `implemented` + `tested` | Latest pushed `origin/main` (`a728212`, Run `#47544769603`) green on both `python-tests` and `frontend-tests`; new hardening commits ready locally on `main` |
