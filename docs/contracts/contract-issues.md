# Contract Conflict Resolutions (C1–C12)

All twelve cross-team contract discrepancies identified during pre-implementation review are resolved consistently across `ai_engine/`, `backend/`, and `frontend/`:

| ID | Conflict | Implemented Resolution |
|---|---|---|
| C1 | `/projects` & `project_id` referenced without a `projects` table | Added `projects` table with FK from `source_documents`, `knowledge_units`, `decisions`, `events`, `anomaly_events`. |
| C2 | AI emits one run-level ID for many candidates vs public `discovery_id` per candidate | Public `discovery_id` maps 1:1 to `discovery_candidates.id`; grouped runs stored separately in `discovery_runs` (`discovery_run_id`). |
| C3 | `event_id` overloaded between connector webhook events and timeline events | Timeline `events.id` is canonical UUID `event_id`; connectors use `Idempotency-Key` + `external_id`. |
| C4 | Canonical `source_reference` & `access_permissions` location | Structured page/section/offsets stored in `knowledge_units.metadata` JSONB + URL on `source_documents`; permissions enforced via `document_acl`. |
| C5 | Timeline uses `source_document_id` vs `document_id` | Preserved `source_document_id` consistently on `/timeline` and documented in `shared-contracts.md` & `openapi.yaml`. |
| C6 | AI similarity filters vs public search filters | AI accepts the superset (`project_id`, `project_ids`, `source_types`, `knowledge_types`, `date_from`, `date_to`, `date_before`). |
| C7 | Platform `source_type` vs semantic `knowledge_type` | Separated cleanly: `source_type` (`gmail|outlook|teams|drive|onedrive|sharepoint|upload|manual|webhook`) vs 9 `knowledge_type` classes. |
| C8 | Missing UI fields (decision owner, job chunk count, source errors/counts) | Added `decisions.owner_user_id`, computed `knowledge_units_count` in job responses, `sources.last_error`/`account`, and computed `documents_processed`. |
| C9 | AI citation `quote` vs public API `snippet` | Backend verifies verbatim `quote` against stored `KnowledgeUnit.content` and serializes it as `snippet`. |
| C10 | Single `similarity_score` vs multi-signal components | `similarity_score` is normalized fused score in `[0,1]`; individual components exposed under `score_components`. |
| C11 | Unverified Gemini model ID / SDK flags | Configurable `GEMINI_API_KEY` + `GEMINI_MODEL` via `google-genai` Developer API; `list_available_gemini_models()` checks live API; defaults to `LLM_PROVIDER=mock`. |
| C12 | Unspecified OAuth connector routes | Zero invented OAuth routes; external connectors report honest `not_configured` status until explicitly configured. |
