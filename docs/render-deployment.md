# Render Deployment Runbook (Free Tier — Manual Approval Required)

> **Important:** Nothing has been deployed automatically. Review Render Free limitations and database expiry below before creating any remote resources.

## Architecture on Render (`render.yaml`)
- **Frontend (`echo-frontend`)**: Render **Static Site** (global CDN, no-cost tier). Build: `npm ci && npm run build`, Publish: `dist`, SPA rewrite `/* -> /index.html`.
- **Backend (`echo-api`)**: One Render **Web Service** (Docker, region `singapore`, plan `free`, single Uvicorn worker, binds `0.0.0.0:$PORT`, `/health` probe). Runs the durable PostgreSQL-backed in-process job worker — **no paid Background Worker, no Cron Job, no paid persistent disk**.
- **Database (provisioned manually by human)**:
  - **Recommended (>30 day demo)**: External **Neon Free** PostgreSQL 17 with `pgvector` (select Singapore region if available). Check live Neon Free quotas in your dashboard.
  - **Short-lived option (<=30 days)**: **Render Postgres Free** (1 GB cap, **expires 30 days after creation**, no automated backups — see `infra/runbooks/database-backup-restore.md`).

## Render Free Limitations & Measured Memory Profile
- **512 MB RAM / 0.1 CPU**: Measured locally on Python 3.12 with lazy-loaded FastEmbed ONNX (`sentence-transformers/all-MiniLM-L6-v2`, single worker, `INSTALL_GEMINI=false`):
  - FastAPI cold import / boot RSS: **`163.9 MB`** (`2.35s`, embedding model NOT loaded at startup)
  - RSS after first lazy FastEmbed inference (cached model): **`303.3 MB`** (`684.6 ms` first embed; `0.08 ms` cached)
  - Full 7-doc evaluation script RSS: **`333.4 MB`**
  - **Measured Adaption + Isolation Forest footprint (Python 3.12 CPU, no PyTorch)**:
    - Baseline process RSS: **`165.5 MB`**
    - After lazy Isolation Forest `.joblib` load & inference (`74.3 ms` cold): **`184.1 MB`** (`+18.6 MB`)
    - After `adaption==0.20.0` SDK + Stack verification + 4 live Responses API/GitHub calls + OAuth discovery: **`186.2 MB`** (`+2.1 MB` SDK overhead)
    - Observed live latencies: Stack Ask Memory `~2.4–4.5s`, Anomaly Explanation `~3.2s`, Read-only GitHub Connector `~3.6–4.2s`, Isolation Forest warm inference `~14 ms`.
  - **Headroom caveat:** Although steady-state RSS (~303–334 MB with FastEmbed MiniLM + Isolation Forest + Adaption SDK) fits within 512 MB, first-ever HuggingFace ONNX model download (~90 MB) after a cold redeploy or concurrent large PDF extraction can temporarily spike closer to 400–460 MB. Keep `--workers 1`, `EMBEDDING_BATCH_SIZE=8`, and `MAX_UPLOAD_SIZE_MB=5`.
- **Idle spin-down & cold start**: Spins down after 15 minutes of inactivity; first request after spin-down takes ~45–60 seconds.
- **Ephemeral filesystem**: Uploaded original files are persisted in PostgreSQL `document_blobs` (`BYTEA`, 5 MB cap) so they survive restarts/redeploys.
- **750 free instance-hours / workspace / month**.
- **PostgreSQL RLS role note**: Migration `0002_rls_hardening` enables `FORCE ROW LEVEL SECURITY`, so non-superuser table-owner logins on Neon Free or Render Postgres Free enforce fail-closed tenant isolation. Confirm `SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;` returns `f | f`.

## Provisioning the Supplied Isolation Forest Model Artifact (No Paid Disk, Not Committed to Git)
- `ai_engine/models/anomaly/metadata.json` (22 KB, containing the SHA-256 checksum, thresholds, and 794 calibration scores) is tracked in Git and copied into the Docker image.
- `ai_engine/models/anomaly/isolation_forest_pipeline.joblib` (1.14 MB) is intentionally gitignored.
- To provision the artifact safely for Render Free (no paid persistent disk):
  1. Host the verified `.joblib` binary at a private HTTPS release asset or signed object-storage URL.
  2. Set `ECHO_ANOMALY_MODEL_PATH` in Render Dashboard if placing it outside `/app/ai_engine/models/anomaly/isolation_forest_pipeline.joblib`.
  3. Provision and SHA-256 verify before starting Uvicorn (e.g. in an approved private image build step or startup wrapper):
     ```bash
     python scripts/provision_anomaly_model.py --url "$ECHO_ANOMALY_MODEL_URL"
     python scripts/provision_anomaly_model.py --verify-only
     ```
  4. Runtime memory impact: the model is loaded lazily on first anomaly evaluation (`~1.14 MB` on disk, `~14 ms` per CPU inference; zero PyTorch/Transformers overhead). If not provisioned, Echo logs the explicit reason and transparently serves `rules_baseline_fallback` without crashing or silently substituting another model.

## Non-Deploy Pre-Flight Validation
Validate `render.yaml` and `backend/Dockerfile` locally without creating any Render resources:
```powershell
.\.venv\Scripts\python.exe scripts/validate_render_blueprint.py
docker build -f backend/Dockerfile -t echo-api:audit .
```

## Manual Deployment Steps (Only When You Approve)
1. Provision your PostgreSQL 17 database manually (**Neon Free** in Singapore — `project-echo-db` / `echo_db` with Neon Managed Better Auth enabled: Email/Password enabled, Email verification required via OTP, Auto sign-in after verification enabled), enable `CREATE EXTENSION IF NOT EXISTS vector;`, and copy the TLS connection string (`DATABASE_URL`).
2. In Neon Console -> **Auth -> Trusted Domains**, verify `https://echo-frontend-5rfr.onrender.com` (and `http://localhost:5173` if testing locally) is listed so Neon Auth returns `Access-Control-Allow-Origin` + `Access-Control-Allow-Credentials: true`.
3. Push your verified `main` branch to GitHub (`https://github.com/isravel-eng/QQ_echo.git`).
4. In Render Dashboard -> **New + -> Blueprint** -> connect the GitHub repo -> review `render.yaml` (confirm `plan: free` on `echo-api`, `runtime: static` on `echo-frontend`, `AUTH_MODE=neon`, `DEMO_MODE=false`, zero paid workers, zero disks, zero auto-databases).
5. Set environment variables in Render Dashboard (NEVER commit secrets to Git):
   - On `echo-api`:
     - `AUTH_MODE=neon`, `DEMO_MODE=false` (set in `render.yaml`)
     - `NEON_AUTH_BASE_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth` (`sync: false`)
     - `NEON_AUTH_JWKS_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth/.well-known/jwks.json` (`sync: false`)
     - `DATABASE_URL` (TLS), `CORS_ORIGINS=https://echo-frontend-5rfr.onrender.com` (exact origin, **no trailing slash**, no wildcards)
     - `LLM_PROVIDER=adaption`, `ADAPTION_API_KEY=<secret>` (`sync: false`), `ADAPTION_MODEL=stack/project-echo-memory` (or verified hosted model ID; `sync: false`), `ADAPTION_GITHUB_CONNECTOR_ENABLED=true`, `ADAPTION_MCP_OAUTH_ENABLED=false`, `ADAPTION_MCP_SERVER_URL=https://api.prod.adaptionlabs.ai/api/v1/mcp`, and `ECHO_ANOMALY_MODEL_PATH` (if placed outside `/app/ai_engine/models/anomaly/`).
     - `JWT_SECRET_KEY` and `WEBHOOK_SECRET` auto-generate via `render.yaml`.
   - On `echo-frontend`:
     - `VITE_API_BASE_URL=https://echo-api-5rfr.onrender.com/api/v1` (`sync: false`)
     - `VITE_NEON_AUTH_URL=https://ep-ancient-frog-biys8ejd.neonauth.c-5.ap-southeast-1.aws.neon.tech/echo_db/auth` (`sync: false`)
     - **ZERO** database URLs, API keys, or private secrets in `VITE_*`!
6. Run migrations & onboard your initial administrator/organization explicitly (do NOT run `seed_demo.py` on production unless evaluating with synthetic demo data):
   ```bash
   alembic -c backend/alembic.ini upgrade head
   # Create organization if not already present, then onboard a verified Neon user:
   python -m backend.scripts.onboard_user \
     --email you@organization.com \
     --name "Your Name" \
     --organization-id <org-uuid> \
     --role admin
   ```
   Or via SQL in Neon SQL Editor:
   ```sql
   INSERT INTO public.users (id, email, name, is_active, created_at)
   VALUES (gen_random_uuid(), 'alice@organization.com', 'Alice Patel', true, now())
   ON CONFLICT (email) DO UPDATE SET is_active = true;

   INSERT INTO public.memberships (id, organization_id, user_id, role, created_at)
   SELECT gen_random_uuid(), '<org-uuid>'::uuid, u.id, 'analyst', now()
   FROM public.users u WHERE u.email = 'alice@organization.com'
   ON CONFLICT (organization_id, user_id) DO UPDATE SET role = EXCLUDED.role;
   ```
   On the user's first verified Neon login, Echo automatically and transactionally links `users.external_subject` to their verified Neon JWT `sub` and records an `auth_identity_linked` audit event.
7. **Cross-Origin Cookie Production Prerequisite (Safari / Strict Browsers)**:
   - Because `echo-frontend-5rfr.onrender.com` and `*.neonauth.*.aws.neon.tech` use different root domains, browsers that block third-party cookies (Safari ITP, Brave, Firefox Strict, Chrome Incognito) may drop Neon Auth's session cookie on refresh.
   - To guarantee first-party session restoration across all browsers, attach a custom domain under one shared parent domain (e.g. `app.yourdomain.com` on Render Static Site + reverse-proxied or custom-domain Neon Auth on `auth.yourdomain.com`) and update `VITE_NEON_AUTH_URL`, `NEON_AUTH_BASE_URL`, `NEON_AUTH_JWKS_URL`, `CORS_ORIGINS`, and Neon Trusted Domains accordingly.
8. Run manual post-deploy smoke checks (also see `infra/runbooks/database-backup-restore.md` for regular backups):
   - `GET https://echo-api-5rfr.onrender.com/health` -> `200 {"status":"healthy","service":"echo-api","version":"1.0.0"}`
   - `GET https://echo-api-5rfr.onrender.com/ready` -> `200 {"status":"ready","database":true,"pgvector":true,"migrations":true,"worker":{"enabled":true,"running":true}}`
   - `GET https://echo-api-5rfr.onrender.com/api/v1/auth/demo-users` -> `404` (confirms demo mode is disabled)
   - Verify CORS permits only `https://echo-frontend-5rfr.onrender.com` (no wildcard `*`)
   - Register a test user on `https://echo-frontend-5rfr.onrender.com/login` -> receive OTP email -> verify OTP -> confirm unapproved user sees **Organization access pending** (`403 ACCESS_PENDING`), then run `onboard_user.py` -> click **Check access again** -> confirm access to Memory Dashboard, Ask Memory, Discoveries, Evidence Viewer, and browser refresh session restoration.
