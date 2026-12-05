# Project Echo — M0 Foundation

Project Echo is an AI-powered organizational memory system. Its first demonstrable capability is **Forgotten Knowledge Discovery**: when a current issue arrives, Echo retrieves relevant historical knowledge from the same or another project, explains the match, shows source evidence, and lets an employee provide feedback.

## M0 scope

This folder contains the project foundation only:

- Shared architecture and inter-team boundaries.
- A proposed shared contract baseline and the C1–C12 resolutions.
- A 19-table PostgreSQL 17 + pgvector schema reference for the Backend team to implement through Alembic.
- AI/Backend callable interfaces and the public API surface.
- A three-document Orion–Atlas–Nova demo corpus plus optional evolution/contradiction fixtures.
- Local PostgreSQL Compose configuration, `.env.example`, `.gitignore`, and GCP project setup notes.

It does **not** contain the finished AI engine, FastAPI service, React UI, connectors, or cloud deployment. Those are the next team milestones.

## Architecture rule that must not drift

- **Backend is the integration authority**: public REST API, authentication/authorization, transactions, job lifecycle, and all production database writes.
- **AI/ML is a callable module**: typed predictions, ranking, analysis, and grounded-answer outputs. It never writes directly to production tables.
- **Frontend calls Backend APIs only**. It never connects directly to PostgreSQL, private model endpoints, or storage credentials.
- **Connectors normalize source events** and submit them to Backend. They are not autonomous LLM agents.
- Echo is read-only organizational intelligence. Recovery/execution is outside Echo and behind a separate approval boundary.

## Local setup

1. Copy these files into the existing Project Echo repository. Preserve the four original team prompt files.
2. Copy `.env.example` to `.env` and keep `.env` untracked.
3. After Docker Compose is installed, run:

   ```bash
   docker compose up -d db
   docker compose ps
   docker compose logs db
   ```

4. Check the database once `psql` is available:

   ```sql
   SELECT version();
   CREATE EXTENSION IF NOT EXISTS vector;
   SELECT extversion FROM pg_extension WHERE extname = 'vector';
   ```

The Compose file starts only a local database. It does not create cloud resources.

## Demo acceptance target

Ingest the historical Orion incident first, then the current Atlas issue. `discover()` should rank Orion above the unrelated Nova incident, return a valid source reference and exact supporting passage, and keep `relevance_score` separate from `overlooked_score`. Do not hard-code numeric scores to force this result; calibrate ranking using the evaluation corpus.

See [`docs/demo/expected_discovery.json`](docs/demo/expected_discovery.json).

## Repository structure

The agreed single-repository layout and Git branch plan are in [`docs/repository-structure.md`](docs/repository-structure.md). The original four team prompts should remain unchanged under `docs/prompts/`.

## Next milestones

- **M0:** approve/freeze these contracts, initialise Git, and verify local PostgreSQL + pgvector.
- **M1:** AI vertical slice: process the Atlas issue and retrieve/rank Orion with evidence.
- **M2:** Backend ingestion, idempotent worker, persistence, and discovery APIs.
- **M3:** Frontend Discovery Feed → Detail → Evidence Viewer → feedback.
- **M4+:** Search/Ask, broader product features, then cloud deployment after provider and cost approval.

## Cloud provider note

The current working notes and CLI setup point to Google Cloud / Vertex AI, while an older prompt-pack document mentions Azure services. This is recorded as an architecture decision to reconcile before cloud provisioning. The application contracts in this foundation are provider-neutral. GCP is the **current working assumption**, not evidence that billing is enabled or resources are deployed.
