# Project Echo — Frontend

React 19 + TypeScript + Vite 8 + Tailwind CSS v4 frontend for **Project Echo**, an AI-powered Organizational Memory System.

The frontend is strictly a REST client of the Echo Backend (`VITE_API_BASE_URL`). It never connects to PostgreSQL, object storage credentials, or private model endpoints, and never fabricates metrics, connectors, or citations.

## Quick Start

```bash
cd frontend
npm ci
cp .env.example .env.local   # Set VITE_API_BASE_URL (default: http://localhost:8000/api/v1)
npm run dev
```

On Windows PowerShell where `npm.ps1` may be restricted by execution policy, use `npm.cmd` (for example `npm.cmd ci`, `npm.cmd run dev`).

### Environment Variables

Only public build-time URL variables are used (zero secrets in `VITE_*`):

| Variable | Required | Default | Notes |
|---|---|---|---|
| `VITE_API_BASE_URL` | No (recommended in staging/prod) | `http://localhost:8000/api/v1` | Public Backend API base URL. Never store tokens, API keys, or DB strings in `VITE_*`. |
| `VITE_NEON_AUTH_URL` | Production (`AUTH_MODE=neon`) | `""` (Demo mode locally) | Public Neon Managed Better Auth endpoint URL. Leave blank for local `AUTH_MODE=demo`. |

### Deployment (Render Static Site)

- **Build command:** `npm ci && npm run build`
- **Publish directory:** `frontend/dist`
- **SPA rewrite rule:** `/* -> /index.html` (status `200`)
- **Env vars:** `VITE_API_BASE_URL`, `VITE_NEON_AUTH_URL`

## Scripts

| Script | Command | Purpose |
|---|---|---|
| `dev` | `vite` | Local development server (`http://localhost:5173`) |
| `typecheck` | `tsc --noEmit` | Strict TypeScript type checking |
| `lint` | `eslint . --max-warnings 0` | ESLint with zero-warning policy |
| `test` | `vitest` | Unit & integration tests (Vitest + Testing Library + MSW) |
| `build` | `tsc --noEmit && vite build` | Type-checked production static bundle in `dist/` |
| `test:dist` | `vitest run src/test/dist-secrets.test.ts` | Scans `dist/` to verify zero leaked secret identifiers |

## Design System & Theme Tokens

Defined via Tailwind CSS v4 `@theme` in `src/index.css` using an understated executive-editorial palette:

| Token | Value | Role |
|---|---|---|
| `--color-canvas` | `#F7F6F3` | Warm alabaster application background |
| `--color-surface` | `#FFFFFF` | Crisp primary card and panel surface |
| `--color-surface-recessed` | `#F2F0EB` | Quoted evidence passages, table headers, formulas |
| `--color-border` | `#E6E4DF` | Hairline structural borders |
| `--color-sidebar` | `#111827` | Deep charcoal-ink navigation anchor |
| `--color-ink` / `--color-ink-secondary` / `--color-ink-muted` | `#111827` / `#4B5563` / `#6B7280` | Text hierarchy |
| `--color-accent` / `--color-accent-hover` | `#0F766E` / `#115E59` | Single restrained signature architectural teal |
| Semantic status chips | Sage `#166534`, Ochre `#92400E`, Crimson `#991B1B`, Slate `#334155` | Desaturated status badges and alert panels only |

Typography pairs `@fontsource-variable/inter` (UI chrome, tables, forms) with `@fontsource-variable/source-serif-4` (page titles, KPI numerals, and historical evidence quotes) and `tabular-nums` on every metric, date, and score.

## Routes & Backend API Dependency Table

All schemas strictly match `docs/contracts/shared-contracts.md`:

| Route | Page | Backend APIs Consumed |
|---|---|---|
| `/login` | `LoginPage` | `GET /auth/demo-users`, `POST /auth/login` |
| `/` | `DashboardPage` | `GET /projects`, `GET /dashboard/summary` |
| `/ask` | `AskMemoryPage` | `GET /projects`, `POST /ask`, `POST /search` |
| `/discoveries` | `DiscoveryFeedPage` | `GET /projects`, `GET /discoveries`, `PATCH /discoveries/{discovery_id}/feedback` |
| `/discoveries/:discoveryId` | `DiscoveryDetailPage` | `GET /discoveries/{discovery_id}`, `PATCH /discoveries/{discovery_id}/feedback` |
| `/timeline` | `TimelinePage` | `GET /projects`, `GET /timeline`, `GET /decisions` |
| `/decisions/:decisionId` | `DecisionDetailPage` | `GET /decisions/{decision_id}` |
| `/evidence/:knowledgeId` | `EvidenceViewerPage` | `GET /knowledge/{id}`, `GET /documents/{document_id}`, `GET /documents/{document_id}/content?knowledge_id={id}`, `GET /knowledge/{id}/related` |
| `/documents` | `DocumentsPage` | `GET /projects`, `POST /documents/upload`, `GET /ingestion/jobs`, `GET /ingestion/jobs/{job_id}` |
| `/sources` | `SourcesPage` | `GET /sources` |
| `/settings` | `SettingsPage` | `GET /auth/me`, `GET /auth/permissions`, `GET /audit-logs` |
| Shared shell | `AuthContext` / `Layout` | `GET /auth/me`, `GET /auth/permissions` |

## Key Behavioral Safeguards

- **Non-optimistic feedback:** Discovery feedback (`Confirm Useful` / `Dismiss`) only updates card status from the server's `PATCH /discoveries/{id}/feedback` response. Dismiss requires explicit confirmation via an accessible modal `ConfirmDialog`.
- **Transparent scoring:** `relevance_score` and `overlooked_score` are always displayed separately with accessible tooltips stating *"Ranking score (0–1), not a probability."* Candidates (`overlooked_score >= 0.45`) are labelled **"Potentially overlooked knowledge"**.
- **Grounded answers:** When `insufficient_evidence=true`, the UI renders an explicit warning banner and never labels confidence as `supported`.
- **Event vs. ingestion timestamps:** `event_date` and `created_at` are displayed distinctly across Timeline, Evidence Viewer, and Source Chips.
- **Honest connectors & runtime disclosure:** `ModeBanner` persists in the header when `demo_mode=true` or `llm_live=false`. Unconfigured connectors render `not_configured` with zero fabricated OAuth buttons.
- **Exponential backoff polling:** Active ingestion jobs poll `GET /ingestion/jobs/{job_id}` at `1s -> 2s -> 4s -> 8s` (capped) and halt immediately upon terminal status (`completed`, `failed`, `skipped`).

## Verification Results

All automated checks were run and verified locally against mocked MSW fixtures (`src/test/mocks/handlers.ts` — clearly isolated to test code):

- `npm.cmd run typecheck`: passed (`tsc --noEmit`, 0 errors)
- `npm.cmd run lint`: passed (`eslint . --max-warnings 0`, 0 errors, 0 warnings)
- `npm.cmd run test -- --run`: passed (4 test files, 29 tests passed)
  - `src/test/api.test.ts` (7 tests): 401/403/404/409/422/429 (`Retry-After`)/500 error mapping
  - `src/test/pages.test.tsx` (18 tests): rendering, loading, empty, success, error, insufficient-evidence, non-optimistic feedback, ConfirmDialog, citation navigation, timeline query filters, ACL 404/403 states
  - `src/test/upload-and-a11y.test.tsx` (3 tests): upload format/5 MB validation, fake-timer exponential backoff polling (`1s -> 2s -> 4s`), semantic landmarks, skip link, Escape-closable mobile drawer
  - `src/test/dist-secrets.test.ts` (1 test): zero occurrences of `GEMINI_API_KEY`, `JWT_SECRET`, `DATABASE_URL`, `WEBHOOK_SECRET`, or `echo_dev_password` in `frontend/dist`
- `npm.cmd run build`: passed (`tsc --noEmit && vite build`)
- `npm.cmd run test:dist`: passed (1/1)

Playwright end-to-end smoke spec for live backend integration is available in `e2e/smoke.spec.ts`.
