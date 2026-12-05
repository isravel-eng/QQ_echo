# Project Echo — AI Organizational Memory System

Project Echo captures, organizes, connects, and retrieves scattered organizational knowledge (incidents, decisions, documents, discussions, webhook events) and proactively surfaces **potentially overlooked historical knowledge** across projects — with verifiable source evidence, separate relevance and overlooked ranking scores, and human feedback lifecycles.

> **Read-only intelligence:** Echo surfaces evidence-grounded answers and discovery candidates. It never executes production changes or recovery actions.

## Architecture Overview

| Module | Path | Responsibility |
|---|---|---|
| **AI / ML Engine** | `ai_engine/` | Pure callable Python package: document extraction (PDF/DOCX/TXT/MD), structure-aware chunking with page/offset provenance, rule-based classification & entity extraction, 384-d MiniLM embeddings via FastEmbed ONNX (CPU, cached), hybrid RRF retrieval, Forgotten Knowledge Discovery, rules + experimental Isolation Forest anomaly detection, memory evolution/contradiction analysis, single grounded-answer orchestrator (`MockLLMProvider` + optional `GeminiDeveloperAPIProvider`). Never writes to PostgreSQL. |
| **Backend API & Worker** | `backend/` | FastAPI `/api/v1` (29 paths, standard envelope, OpenAPI), SQLAlchemy 2 + Alembic (21 tables, PostgreSQL 17 + `pgvector` + GIN FTS + tenant RLS), SQL-level document ACL enforcement before retrieval, PostgreSQL `BYTEA` prototype upload storage (5 MB cap), durable PostgreSQL job queue (`SELECT ... FOR UPDATE SKIP LOCKED` in-process worker with bounded retries & crash recovery), authoritative backend citation validation, audit logging. |
| **Frontend UI** | `frontend/` | React 19 + TypeScript + Vite + Tailwind CSS v4 executive-editorial web app (warm alabaster canvas, charcoal-ink navigation, architectural teal accent, Inter + Source Serif 4). Covers Dashboard, Ask Memory & Hybrid Search, Forgotten Knowledge Feed & Detail, Timeline & Decisions Ledger, Evidence Viewer with passage highlighting, Documents Upload & Job Polling, Sources, and Settings/Audit Logs. |
| **Render / Infra** | `render.yaml`, `infra/` | Render Blueprint (1 Free Static Site + 1 Free Web Service in Singapore; zero paid workers, zero GCP/Azure). Provider-neutral `DATABASE_URL` (local Docker PG17+pgvector, Neon Free, or Render Postgres Free). |

## Quick Start (Windows PowerShell)

### 1. Prerequisites
Run the preflight check:
```powershell
.\scripts\preflight.ps1
```
Required locally: Python 3.12 (`.venv`), Node.js 26 (`npm.cmd`), Git, Docker Desktop + Docker Compose V2.

### 2. Local Environment & Database
```powershell
Copy-Item .env.example .env
docker compose up -d db
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_demo.py
```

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
