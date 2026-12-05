# Project Echo — 2–3 Minute Judging Demo Script

## Preparation
1. Start Postgres (`docker compose up -d db`), Backend (`uvicorn backend.app.main:app --port 8000`), and Frontend (`npm.cmd run dev`).
2. Open `http://localhost:5173`.

## Walkthrough (2.5 minutes)
1. **Honest Demo Sign-In (15s):** Sign in as `analyst@echo.demo` (`echo-demo-2026`). Point out the subtle header chip showing **Demo Data / Mock AI Mode** — never pretending mock synthesis is a live LLM.
2. **Executive Dashboard (20s):** Show real SQL-backed metrics (`Documents Processed`, `Knowledge Units`, `Pending Discoveries`, `Active Sources`) and the rules-baseline Anomaly panel — zero hardcoded demo numbers.
3. **Core Differentiator — Forgotten Knowledge Discovery (45s):**
   - Open **Discoveries**. Show the **Project Atlas** deployment failure automatically surfacing **Project Orion Incident Report IR-204** from 6 months earlier — while unrelated **Project Nova** (Safari chart bug) is filtered out.
   - Highlight the two separate bars: **Relevance Score** and **Overlooked Score** (hover tooltip: *"Ranking score (0–1), not a probability"*), plus reason tags (`Similar technical failure`, `Shared component: postgresql, sqlalchemy`, `Previously resolved`, `Different project`).
   - Click **Compare Details** to inspect side-by-side Atlas trigger vs Orion historical record and the transparent weighted formula (`0.45*S + 0.25*K + 0.15*E + 0.15*G`).
   - Click **Inspect Evidence** to open the **Evidence Viewer**: full multi-page Orion post-mortem with the exact cited passage highlighted in serif typography, distinguishing `Event Date` (June 5) from `Ingested Date` (Dec 5).
   - Return and click **Confirm Useful** — persisted to PostgreSQL with reviewer ID and timestamp.
4. **Grounded Ask Memory & Citations (25s):**
   - Open **Ask Memory**, ask *"How did Project Orion resolve the database connection pool exhaustion?"*.
   - Show the grounded answer, confidence badge, clickable verified citations, and follow-up suggestions. Note that fabricated citations are stripped by the backend and prompt-injection payloads inside documents are ignored.
5. **Memory Evolution, Contradictions & ACL Governance (25s):**
   - Open **Timeline -> Decisions**: show **ADR-029** cleanly superseding **ADR-014** (history preserved, never overwritten) and **ADR-031** flagged as a **contradiction requiring human review**.
   - Open **Sources**: show external OAuth connectors honestly marked `not_configured` while Manual Upload and Activepieces Webhook are active.
   - (Optional) Switch to `viewer@echo.demo` to demonstrate SQL-level ACL hiding the restricted Orion SLA addendum across Search, Timeline, and Evidence Viewer.
