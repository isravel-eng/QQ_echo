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

## 3. Authentication Modes Locally

### Option A — Seeded Demo Accounts (`AUTH_MODE=demo`, default for local dev & tests)
Leave `VITE_NEON_AUTH_URL` empty in `frontend/.env.local` and set `AUTH_MODE=demo`, `DEMO_MODE=true` in `.env`.
Click any seeded quick-fill account button on `http://localhost:5173/login`, or enter credentials manually:
- Admin: `admin@echo.demo` / `echo-demo-2026` (full access including Audit Logs & restricted Orion addendum)
- Analyst: `analyst@echo.demo` / `echo-demo-2026` (uploads, discoveries, restricted Orion addendum)
- Viewer: `viewer@echo.demo` / `echo-demo-2026` (read-only; denied access to restricted Orion addendum & Audit Logs)

### Option B — Testing Neon Managed Better Auth Locally (`AUTH_MODE=neon`)
1. Ensure `http://localhost:5173` is listed under **Neon Console -> Auth -> Trusted Domains**.
2. Set in root `.env` (pointing `DATABASE_URL` at your local Docker Postgres or a non-production Neon branch):
   ```env
   AUTH_MODE=neon
   DEMO_MODE=false
   NEON_AUTH_BASE_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth
   NEON_AUTH_JWKS_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth/.well-known/jwks.json
   CORS_ORIGINS=http://localhost:5173
   ```
3. Set in `frontend/.env.local`:
   ```env
   VITE_API_BASE_URL=http://localhost:8000/api/v1
   VITE_NEON_AUTH_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth
   ```
4. Pre-provision your test email into your local organization so verified logins map to a membership:
   ```powershell
   .\.venv\Scripts\python.exe -m backend.scripts.onboard_user --email you@example.com --name "Local Tester" --organization-id 11111111-1111-4111-8111-111111111111 --role analyst
   ```
5. **Local troubleshooting**:
   - **Running pytest while `.env` points to Neon**: override `DATABASE_URL` in your shell to local Docker Postgres (`$env:DATABASE_URL='postgresql+psycopg://echo:echo_dev_password@127.0.0.1:5433/echo_db'`) so tests never touch your remote Neon database.
   - **Session resets on refresh on `http://localhost:5173`**: Safari and strict privacy browsers block `SameSite=None; Secure` cookies sent from `http://localhost` to `https://*.neon.tech`. Test in standard Chrome or use HTTPS locally.
   - **403 `ACCESS_PENDING` after OTP verification**: expected when the verified email has no `public.memberships` row yet — run `backend.scripts.onboard_user` and click **Check access again**.

### Safe Local Demo Login Recovery (No DB Deletion / No Table Drops)
If demo login fails on an existing local database (e.g., stale password hash or pending migration), run these non-destructive commands using your active `DATABASE_URL`:
```powershell
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe backend/scripts/seed_demo.py
```
`seed_demo.py` is idempotent: it repairs password hashes to `echo-demo-2026`, reactivates demo accounts, restores exact `admin`/`analyst`/`viewer` roles in the seeded organization, and removes stray cross-org demo memberships without deleting documents or dropping tables.

## 4. Configuring Adaption Labs LLM, Stack & Isolation Forest Locally
1. Stage and verify the supplied Isolation Forest binary (excluded from Git):
   ```powershell
   .\.venv\Scripts\python.exe scripts/provision_anomaly_model.py --source <path-to-isolation_forest_pipeline.joblib>
   .\.venv\Scripts\python.exe scripts/provision_anomaly_model.py --verify-only
   ```
2. Configure `.env` (gitignored — NEVER commit `.env`):
   ```env
   LLM_PROVIDER=adaption
   ADAPTION_API_KEY=<your-adaption-api-key>
   ADAPTION_MODEL=stack/project-echo-memory
   ADAPTION_GITHUB_CONNECTOR_ENABLED=true
   ADAPTION_MCP_OAUTH_ENABLED=false
   ADAPTION_MCP_SERVER_URL=https://api.prod.adaptionlabs.ai/api/v1/mcp
   ```
   - `ADAPTION_MODEL` accepts either a verified hosted model ID (e.g. `gemma-4-26b-a4b-it`) or an active Inference Stack (`stack/<slug>` or `stack:<slug>`).
   - Verify your Stack and Adaption-managed GitHub OAuth connection:
     ```powershell
     .\.venv\Scripts\python.exe scripts/configure_adaption_stack.py --verify-only
     ```
   - Run the explicit live smoke & latency/memory check:
     ```powershell
     .\.venv\Scripts\python.exe scripts/smoke_test_adaption_live.py
     ```
3. **Offline / Mock testing**: Set `LLM_PROVIDER=mock` in `.env` (or test settings) for deterministic zero-network extractive tests. Missing `ADAPTION_API_KEY` or invalid `ADAPTION_MODEL` when `LLM_PROVIDER=adaption` raises an explicit configuration error (`HTTP 503 LLM_CONFIGURATION_ERROR`) rather than silently falling back to Mock.
4. **Optional direct MCP OAuth 2.1**: Keep `ADAPTION_MCP_OAUTH_ENABLED=false` unless you specifically need direct user-delegated MCP calls. If enabling, configure a pre-registered `ADAPTION_MCP_CLIENT_ID` (or HTTPS Client ID Metadata Document URL — Adaption does not support dynamic client registration), `ADAPTION_MCP_REDIRECT_URI`, and a strong `ADAPTION_MCP_TOKEN_ENCRYPTION_KEY`.

## 5. Optional Legacy Gemini Developer API (Backward Compatibility)
1. Install the optional SDK: `.\.venv\Scripts\python.exe -m pip install -c constraints.txt -r requirements-gemini.txt`.
2. Create a key in Google AI Studio and verify models via `list_available_gemini_models(api_key)`.
3. Set `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=<key>`, and `GEMINI_MODEL=<verified-model-id>` in `.env`.
