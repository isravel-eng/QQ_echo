# Render Deployment Runbook (Free Tier — Manual Approval Required)

> **Important:** Nothing has been deployed automatically. Review Render Free limitations and database expiry below before creating any remote resources.

## Architecture on Render (`render.yaml`)
- **Frontend (`echo-frontend`)**: Render **Static Site** (global CDN, no-cost tier). Build: `npm ci && npm run build`, Publish: `dist`, SPA rewrite `/* -> /index.html`.
- **Backend (`echo-api`)**: One Render **Web Service** (Docker, region `singapore`, plan `free`, single Uvicorn worker, binds `0.0.0.0:$PORT`, `/health` probe). Runs the durable PostgreSQL-backed in-process job worker — **no paid Background Worker, no Cron Job, no paid persistent disk**.
- **Database (provisioned manually by human)**:
  - **Recommended (>30 day demo)**: External **Neon Free** PostgreSQL 17 with `pgvector` (select Singapore region if available). Check live Neon Free quotas in your dashboard.
  - **Short-lived option (<=30 days)**: **Render Postgres Free** (1 GB cap, **expires 30 days after creation**, no automated backups — see `infra/runbooks/database-backup-restore.md`).

## Render Free Limitations to Expect
- **512 MB RAM / 0.1 CPU**: FastEmbed ONNX MiniLM uses ~353 MB total RSS in our local benchmark (lazy-loaded on first embed request, not at process boot).
- **Idle spin-down & cold start**: Spins down after 15 minutes of inactivity; first request after spin-down takes ~45–60 seconds.
- **Ephemeral filesystem**: Uploaded original files are persisted in PostgreSQL `document_blobs` (`BYTEA`, 5 MB cap) so they survive restarts/redeploys.
- **750 free instance-hours / workspace / month**.

## Manual Deployment Steps (Only When You Approve)
1. Provision your PostgreSQL 17 database (Neon Free or Render Postgres Free), enable `CREATE EXTENSION IF NOT EXISTS vector;`, and copy the TLS connection string (`DATABASE_URL`).
2. Push this repository to GitHub (`https://github.com/isravel-eng/QQ_echo.git`).
3. In Render Dashboard -> **New + -> Blueprint** -> connect the GitHub repo -> review `render.yaml` (confirm `plan: free` on `echo-api` and `runtime: static` on `echo-frontend`).
4. Set secret/environment variables in Render Dashboard (NEVER commit to Git):
   - On `echo-api`: `DATABASE_URL`, `CORS_ORIGINS=https://<your-echo-frontend>.onrender.com`, and optionally `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL` (synthetic data only). `JWT_SECRET_KEY` and `WEBHOOK_SECRET` auto-generate via `render.yaml`.
   - On `echo-frontend`: `VITE_API_BASE_URL=https://<your-echo-api>.onrender.com/api/v1`.
5. Run migrations & seed once via Render Shell (or locally pointing `DATABASE_URL` at the remote DB):
   ```bash
   alembic -c backend/alembic.ini upgrade head
   python backend/scripts/seed_demo.py
   ```
6. Run post-deploy smoke checks:
   - `GET https://<api>/health` -> `200 {"status":"healthy",...}`
   - `GET https://<api>/ready` -> `200 {"status":"ready","database":true,"pgvector":true,"migrations":true,...}`
   - Verify CORS permits only `https://<frontend>`
   - Upload `sample_data/orion_capacity_review.md` and confirm it remains readable after a service restart.
