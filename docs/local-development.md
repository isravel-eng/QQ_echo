# Local Development Guide (Windows PowerShell)

## 1. Setup
```powershell
# Verify tools
.\scripts\preflight.ps1

# Create local .env (never commit .env)
Copy-Item .env.example .env

# Install reproducible Python dependencies (Windows/Linux Python 3.12)
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .\ai_engine

# Start local PostgreSQL 17 + pgvector on 127.0.0.1:5433
docker compose up -d db
docker compose ps

# Apply migrations (0001_initial + 0002_rls_hardening) & seed synthetic Orion / Atlas / Nova corpus
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_demo.py
```

## 2. Run Backend + Frontend Locally
**Backend (Terminal 1):**
```powershell
$env:PYTHONPATH = ".;ai_engine"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
Health endpoints: `http://127.0.0.1:8000/health`, `http://127.0.0.1:8000/ready`, OpenAPI docs: `http://127.0.0.1:8000/docs`.

**Frontend (Terminal 2):**
```powershell
cd frontend
Copy-Item .env.example .env.local -ErrorAction SilentlyContinue
npm.cmd ci
npm.cmd run dev
```
Open `http://localhost:5173`.

## 3. Seeded Demo Accounts (`AUTH_MODE=demo` — local/development only)
Click any seeded quick-fill account button on `http://localhost:5173/login`, or enter credentials manually:
- Admin: `admin@echo.demo` / `echo-demo-2026` (full access including Audit Logs & restricted Orion addendum)
- Analyst: `analyst@echo.demo` / `echo-demo-2026` (uploads, discoveries, restricted Orion addendum)
- Viewer: `viewer@echo.demo` / `echo-demo-2026` (read-only; denied access to restricted Orion addendum & Audit Logs)

### Safe Local Demo Login Recovery (No DB Deletion / No Table Drops)
If demo login fails on an existing local database (e.g., stale password hash or pending migration), run these non-destructive commands using your active `DATABASE_URL`:
```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_demo.py
```
`seed_demo.py` is idempotent: it repairs password hashes to `echo-demo-2026`, reactivates demo accounts, restores exact `admin`/`analyst`/`viewer` roles in the seeded organization, and removes stray cross-org demo memberships without deleting documents or dropping tables.

## 4. Optional Live Gemini Developer API (Synthetic Data Only)
1. Install the optional SDK: `.\.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-gemini.txt`.
2. Create a key in Google AI Studio.
3. Verify available models via `list_available_gemini_models(api_key)` (never guess a model ID).
4. Set `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=<key>`, and `GEMINI_MODEL=<verified-model-id>` in `.env` (backend only — never in `frontend/`).
