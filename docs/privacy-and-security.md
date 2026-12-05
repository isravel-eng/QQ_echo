# Privacy, Security & Safety Boundaries

1. **Synthetic Data Only on Free-Tier LLMs**: Google's Gemini Developer API free tier may use submitted prompts to improve Google products. Use ONLY synthetic demo data (Orion/Atlas/Nova) with a free-tier key. Never submit confidential emails, customer PII, credentials, or real company documents to a free-tier model.
2. **Authentication Separation**:
   - Local/demo uses `AUTH_MODE=demo` with PBKDF2-HMAC-SHA256 hashed passwords, short-lived HS256 JWTs, and a persistent UI `ModeBanner` making it impossible to confuse with production OIDC.
   - Connector webhooks (`POST /api/v1/ingestion/events`) use scoped `X-Echo-Signature` (HMAC-SHA256) or `X-Echo-Webhook-Secret` — never employee bearer tokens.
3. **Defense-in-Depth Authorization & Fail-Closed PostgreSQL RLS**:
   - Organization scope is derived exclusively from the verified JWT, never from client body parameters. Every repository/API query explicitly filters by `organization_id`.
   - SQL-level `authorized_document_clause` filters documents BEFORE pgvector cosine distance, PostgreSQL FTS, Ask Memory, Discovery, Timeline, and Evidence Viewer queries.
   - Migration `0002_rls_hardening` enforces **fail-closed PostgreSQL Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`)** on all 16 direct tenant-owned tables plus 2 child tables (`knowledge_entities`, `messages`), with both `USING` and `WITH CHECK` requiring `organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')`.
   - Tenant context is set per transaction via `set_config('app.current_organization_id', :org, true)` and explicitly cleared via `RESET app.current_organization_id` on SQLAlchemy pool `checkin`, preventing context leakage across pooled connections.
   - **Honest PostgreSQL role caveat:** PostgreSQL superusers (including the default `echo` superuser in local `docker-compose.yml`) ALWAYS bypass RLS regardless of `FORCE ROW LEVEL SECURITY`. On Render Postgres / Neon Free where the application role is a non-superuser table owner (`rolsuper=false, rolbypassrls=false`), `FORCE ROW LEVEL SECURITY` enforces fail-closed isolation. Automated tests (`backend/tests/test_rls_isolation.py`) prove fail-closed enforcement using a dedicated `NOSUPERUSER NOBYPASSRLS` PostgreSQL role (`echo_rls_app`).
   - Unauthorized document reads return `404 NOT_FOUND` to avoid leaking restricted resource existence.
4. **Prompt Injection & Citation Integrity**:
   - Source documents/emails are treated strictly as untrusted data (`<untrusted_evidence>`), injection directives are detected and stripped from quotes, and Backend verifies every citation's `knowledge_id`, `document_id`, ACL, and exact substring match against PostgreSQL before returning it.
5. **Upload Safety**: Validates extension (`.pdf`, `.docx`, `.txt`, `.md`), MIME type, binary magic signature, max size (`5 MB`), and sanitizes filenames against path traversal. Uploaded files are never executed.
6. **Secret Hygiene**: `.env` is gitignored; `VITE_API_BASE_URL` is the only frontend env var (verified by automated `dist-secrets.test.ts` scan).
7. **Read-Only Guarantee**: Echo never executes recovery commands or infrastructure mutations.
