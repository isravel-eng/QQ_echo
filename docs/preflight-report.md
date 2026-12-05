# Project Echo — Preflight Report

Verified on Windows PowerShell 5.1 (`c:\Users\israv\Downloads\QQ_Echo`).

| Check | Status | Observed Version / Details |
|---|---|---|
| Git | PASS | `git version 2.56.1.windows.1` (existing repo on `main`, remote `origin`) |
| Python 3.12 (`.venv`) | PASS | `Python 3.12.10` inside `.venv\Scripts\python.exe` |
| Node.js | PASS | `v26.13.1` |
| npm | PASS | `11.20.0` via `npm.cmd` (`npm.ps1` blocked by system ExecutionPolicy; use `npm.cmd`) |
| Docker Engine | PASS | `29.9.3 (linux)` |
| Docker Compose V2 | PASS | `Docker Compose version v5.7.1` |
| Local PostgreSQL 17 + pgvector | PASS | Container `echo-db` (`pgvector/pgvector:pg17`), PostgreSQL `17.12`, `pgvector 0.8.7`, bound `127.0.0.1:5433` (Windows blocks host port `5432`) |
| FastEmbed MiniLM ONNX | PASS | `sentence-transformers/all-MiniLM-L6-v2` (384 dims, 0.09 GB ONNX model verified locally) |
| Local `psql` client (optional) | N/A | Not installed on Windows host; `docker exec echo-db psql` used instead |

### Optional External Credentials (Not Local Build Blockers)
- Render account / GitHub connection — needed only when human explicitly approves deployment.
- External PostgreSQL `DATABASE_URL` (Neon Free in Singapore or Render Postgres Free) — needed only for remote deployment.
- `GEMINI_API_KEY` + verified `GEMINI_MODEL` — optional; local/demo defaults to `LLM_PROVIDER=mock` (extractive).
- External OAuth apps (Gmail, Outlook, Teams, Drive, OneDrive, SharePoint) — optional; displayed honestly as `not_configured`.
