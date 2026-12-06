# Project Echo — AI Organizational Memory System

Project Echo captures, organizes, connects, and retrieves scattered organizational knowledge (incidents, decisions, documents, discussions, webhook events) and proactively surfaces **potentially overlooked historical knowledge** across projects — with verifiable source evidence, separate relevance and overlooked ranking scores, and human feedback lifecycles.

> **Read-only intelligence:** Echo surfaces evidence-grounded answers and discovery candidates. It never executes production changes or recovery actions.

## Architecture Overview

| Module | Path | Responsibility |
|---|---|---|
| **AI / ML Engine** | `ai_engine/` | Pure callable Python package: document extraction (PDF/DOCX/TXT/MD), structure-aware chunking with page/offset provenance, rule-based classification & entity extraction, 384-d MiniLM embeddings via FastEmbed ONNX (CPU, cached), hybrid RRF retrieval, Forgotten Knowledge Discovery, **primary supplied pretrained Isolation Forest anomaly detection** (`ai_engine/models/anomaly/`) + independent transparent rules-baseline diagnostic, memory evolution/contradiction analysis, single grounded-answer & anomaly-explanation orchestrator (**mandatory `AdaptionProvider`** using Adaption Labs Responses API for hosted models & active Inference Stacks, plus read-only Adaption-managed GitHub connector boundary, and backward-compatible `MockLLMProvider` / `GeminiDeveloperAPIProvider`). Never writes to PostgreSQL. |
| **Backend API & Worker** | `backend/` | FastAPI `/api/v1` (36 OpenAPI paths, standard envelope), dual-mode authentication (**production `AUTH_MODE=neon` via Neon Managed Better Auth EdDSA JWKS verification & transactional DB identity mapping**, plus local `AUTH_MODE=demo`), SQLAlchemy 2 + Alembic (21 tables, PostgreSQL 17 + `pgvector` + GIN FTS + fail-closed tenant RLS), SQL-level document ACL enforcement before retrieval, PostgreSQL `BYTEA` prototype upload storage (5 MB cap), durable PostgreSQL job queue (`SELECT ... FOR UPDATE SKIP LOCKED` in-process worker with bounded retries & crash recovery), authoritative backend citation validation, read-only anomaly explanation & GitHub connector endpoints, optional opt-in Adaption MCP OAuth 2.1 + PKCE S256 client (disabled by default), audit logging. |
| **Frontend UI** | `frontend/` | React 19 + TypeScript + Vite + Tailwind CSS v4 executive-editorial web app (`@neon/neon-js` Managed Better Auth integration for signup, email OTP verification/resend, login, password reset, in-memory JWT refresh, and access-pending gating; demo login locally). Covers Dashboard, Ask Memory & Hybrid Search, Forgotten Knowledge Feed & Detail, Timeline & Decisions Ledger, Evidence Viewer with passage highlighting, Documents Upload & Job Polling, Sources, and Settings/Audit Logs. |
| **Render / Infra** | `render.yaml`, `infra/` | Render Blueprint (1 Free Static Site + 1 Free Web Service in Singapore; zero paid workers, zero GCP/Azure). Provider-neutral `DATABASE_URL` (local Docker PG17+pgvector, Neon Free, or Render Postgres Free). |

## Quick Start (Windows PowerShell)

### 1. Prerequisites
Run the preflight check:
```powershell
.\scripts\preflight.ps1
```
Required locally: Python 3.12 (`.venv`), Node.js 26 (`npm.cmd`), Git, Docker Desktop + Docker Compose V2.

### 2. Local Environment, Model Artifact & Database
```powershell
Copy-Item .env.example .env
# Provision or verify the supplied Isolation Forest artifact (binary is excluded from Git)
.\.venv\Scripts\python.exe scripts/provision_anomaly_model.py --source <path-to-isolation_forest_pipeline.joblib>
.\.venv\Scripts\python.exe scripts/provision_anomaly_model.py --verify-only

docker compose up -d db
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_demo.py
```

### Authentication Modes (Neon Managed Better Auth vs. Local Demo)
- **Production (`AUTH_MODE=neon`, `DEMO_MODE=false`)**: Uses **Neon Managed Better Auth** with `@neon/neon-js` on the frontend (email/password signup, required Email OTP verification & resend, login, OTP password reset, HTTP-only session restoration, and in-memory 15-minute EdDSA JWT refresh — zero tokens stored in `localStorage`/`sessionStorage`) and FastAPI PyJWT + `cryptography` EdDSA/Ed25519 JWKS verification on the backend (`backend/app/security/neon_auth.py`).
- **Identity Mapping & Organization Security**: Maps verified Neon identities strictly via `JWT sub -> public.users.external_subject -> public.memberships -> public.organizations`, with safe transactional first-time linking by verified normalized email and zero automatic organization or admin creation. Newly verified users without a membership receive `403 ACCESS_PENDING`.
- **Administrator Onboarding**: Assign verified users to an organization explicitly via `python -m backend.scripts.onboard_user --email <email> --name "<Name>" --organization-id <org-uuid> --role <viewer|analyst|admin>` (defaults to least-privilege `viewer`).
- **Local Development & Tests (`AUTH_MODE=demo`, `DEMO_MODE=true`)**: Retains existing seeded synthetic demo accounts (`admin@echo.demo`, `analyst@echo.demo`, `viewer@echo.demo` / `echo-demo-2026`). `/auth/demo-users` (`404`) and `/auth/login` (`400`) are disabled in Neon mode.

### Adaption Labs LLM, Stack & OAuth Integration
- **Mandatory Live LLM (`AdaptionProvider`)**: Set `LLM_PROVIDER=adaption`, `ADAPTION_API_KEY=<key>`, and `ADAPTION_MODEL=<hosted-model-id or stack/<slug>>` in `.env` (never committed; never exposed via `VITE_*`). Missing credentials or invalid model/stack config raises explicit `LLMConfigurationError` (HTTP `503`) rather than silently substituting `MockLLMProvider`.
- **Hosted Models vs. Inference Stacks**: Supports both hosted model IDs (e.g. `gemma-4-26b-a4b-it`) and active Inference Stacks (`stack/project-echo-memory` or `stack:project-echo-memory`). Verify or provision your Stack via `python scripts/configure_adaption_stack.py --verify-only`.
- **Existing GitHub OAuth Connector**: Reuses the GitHub OAuth connection already configured under **Adaption → Settings → Connectors → GitHub** (`server_label="github"`, `ADAPTION_GITHUB_CONNECTOR_ENABLED=true`). Strictly restricted to read-only inspection (`allowed_tools={"read_only": True}`) via `POST /api/v1/integrations/github/inspect`; Project Echo never requests or stores GitHub tokens.
- **Optional Direct MCP OAuth 2.1**: Disabled by default (`ADAPTION_MCP_OAUTH_ENABLED=false`). When explicitly enabled with a pre-registered `ADAPTION_MCP_CLIENT_ID` or HTTPS Client ID Metadata Document URL (no dynamic client registration), provides PKCE S256, state/issuer/redirect validation, Fernet-encrypted token storage, refresh rotation, and revocation strictly scoped to `ADAPTION_MCP_SERVER_URL` — never mixed with `ADAPTION_API_KEY`.
- **Evidence-Grounded Anomaly Explanations**: `POST /api/v1/dashboard/anomalies/{anomaly_id}/explain` passes authoritative Isolation Forest output and SQL-ACL-filtered historical passages to Adaption for a read-only explanation with verified citations — Adaption never calculates or overrides `is_anomaly`, `calibrated_percentile`, or `severity`.
- **Live Smoke Benchmark** (explicit, separate from offline CI): `.\.venv\Scripts\python.exe scripts/smoke_test_adaption_live.py`

### Anomaly Detection Model Pipeline
- **Storage**: `ai_engine/models/anomaly/` holds tracked `metadata.json` + `README.md` and the gitignored binary `isolation_forest_pipeline.joblib` (override via `ECHO_ANOMALY_MODEL_PATH`).
- **Loading**: `ai_engine/ai_engine/anomaly/model_loader.py` loads the model lazily on first inference, caches it in memory, validates existence, `metadata.json` schema, SHA-256 checksum, exact 5-feature order, and `scikit-learn`/`numpy`/`joblib` version compatibility, and never silently substitutes another model.
- **Inputs & Scoring**: `backend/app/workers/processor.py` aggregates bounded 30-day project features from PostgreSQL (`event_date`-windowed); `ai_engine/ai_engine/anomaly/features.py` maps them strictly to the exact 5 features (`incident_count`, `previous_incident_average`, `repeated_issue_ratio`, `unresolved_incidents`, `decision_reversal_count`, excluding `spike_ratio`), skipping ML inference on `insufficient_history` without substituting zero. `detector.py` computes `raw_anomaly_score = -decision_function(X)[0]`, compares against `metadata.json`'s `raw_anomaly_threshold` (`0.097918`), and computes the calibrated empirical anomaly percentile against the 794 held-out normal scores (**not a probability of failure**), keeping `rules-baseline-v1.1` as an independent diagnostic signal.
- **Persistence & Dashboard**: Predictions upsert safely per `(organization_id, project_id, window_start, window_end)` into RLS-protected `anomaly_events`, surface via `GET /api/v1/dashboard/summary` with SQL-ACL-filtered `related_documents`, and render in `frontend/src/pages/DashboardPage.tsx`.
- **Deployment provisioning**: See `ai_engine/models/anomaly/README.md` and [Render Deployment Runbook](docs/render-deployment.md) for SHA-256 verified provisioning via `scripts/provision_anomaly_model.py`.

### 3. Run Backend & Frontend
Terminal 1 (Backend API + in-process durable job worker on port 8000):
```powershell
$env:PYTHONPATH = ".;ai_engine"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
Terminal 2 (Frontend Vite dev server on port 5173):
```powershell
cd frontend
npm.cmd run dev
```
Open `http://localhost:5173` and sign in with a seeded synthetic demo account (`admin@echo.demo`, `analyst@echo.demo`, or `viewer@echo.demo` — password `echo-demo-2026`).

## Verification Commands
```powershell
# Python lint, Blueprint validation, and AI Engine + Backend tests (real PostgreSQL 17 + pgvector)
.\.venv\Scripts\ruff.exe check ai_engine backend scripts
.\.venv\Scripts\python.exe scripts/validate_render_blueprint.py
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml ai_engine/tests backend/tests -v

# AI Evaluation Benchmark (real FastEmbed MiniLM 384-d ONNX)
$env:PYTHONPATH = "ai_engine"
.\.venv\Scripts\python.exe ai_engine/evaluation/evaluate.py

# Frontend typecheck, lint, unit/MSW tests, production build, and dist secret scan
cd frontend
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test -- --run
npm.cmd run build
npm.cmd run test:dist
```

## Documentation Index
- [Architecture](docs/architecture.md)
- [Technology Decisions](docs/technology-decisions.md)
- [Shared API Contracts](docs/contracts/shared-contracts.md) & [OpenAPI Spec](docs/contracts/openapi.yaml)
- [Contract Conflict Resolutions (C1–C12)](docs/contracts/contract-issues.md)
- [AI Engine Interfaces](docs/contracts/ai-interfaces.md)
- [Local Development Guide](docs/local-development.md)
- [Render Deployment Runbook](docs/render-deployment.md)
- [Database Backup & Restore Runbook](infra/runbooks/database-backup-restore.md)
- [Privacy & Security](docs/privacy-and-security.md)
- [Evaluation Report](docs/evaluation-report.md)
- [Demo Walkthrough & 2–3 Min Judging Script](docs/demo-script.md)
- [Integration Status](docs/integration-status.md)
- Original team prompts preserved under `docs/prompts/`
