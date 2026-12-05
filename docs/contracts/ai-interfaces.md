# AI Engine Callable Interfaces (`ai_engine`)

Backend imports these 7 typed functions directly (in-process). `ai_engine` never writes to PostgreSQL.

1. `process_document(document: NormalizedDocument, settings=None) -> DocumentAnalysis`
   - Deterministic normalize -> classify (9 classes, returns `unknown` + `needs_review=True` when uncertain) -> entities -> outcome -> structure-aware chunking (500–800 tokens with exact `char_start..char_end`, page, section).
2. `embed_texts(texts: list[str], settings=None) -> list[list[float]]`
   - Exactly 384 finite L2-normalized floats per input in identical order. FastEmbed ONNX CPU (`sentence-transformers/all-MiniLM-L6-v2`), batched (8), cached by `(sha256, model_revision)`. Rejects empty input with `EmbeddingInputError`.
3. `search_historical(request: SimilarityRequest, authorized_scope: AuthorizedScope, settings=None, query_embedding=None) -> SearchMatches`
   - Defense-in-depth ACL filter -> metadata filter -> semantic + keyword + entity + relationship -> deterministic RRF (`k=60`).
4. `discover(trigger_knowledge: TriggerKnowledge, authorized_historical_candidates: list[KnowledgeCandidate], settings=None, now=None) -> DiscoveryResult`
   - Cross-project Forgotten Knowledge Discovery with separate `relevance_score` (`0.45*S + 0.25*K + 0.15*E + 0.15*G`) and `overlooked_score` (relevance-gated cross-project + exposure + reuse + age factors). Age alone never flags a record.
5. `detect_anomaly(payload: AnomalyInput, settings=None, *, model_path=None) -> AnomalyResult`
   - Numerical windowed aggregates only; never touches PostgreSQL.
   - Primary predictor: Project Echo's supplied pretrained Scikit-learn `IsolationForest` (`ai_engine/models/anomaly/isolation_forest_pipeline.joblib` + `metadata.json`, configurable via `ECHO_ANOMALY_MODEL_PATH`), lazily loaded & cached by `ai_engine/ai_engine/anomaly/model_loader.py` with SHA-256, schema, 5-feature order, and dependency version checks.
   - Strict 5-feature adapter (`to_model_feature_input` in `features.py`) passes exact order `[incident_count, previous_incident_average, repeated_issue_ratio, unresolved_incidents, decision_reversal_count]` (never passes the 6-d rules vector with `spike_ratio`). Missing `previous_incident_average` marks `insufficient_history` and skips ML inference without substituting zero.
   - Computes `raw_anomaly_score = -decision_function(X)[0]`, compares against `metadata.raw_anomaly_threshold` (`0.097918`), and produces `calibrated_percentile` against `normal_reference_raw_scores_sorted` (empirical anomaly percentile, **not** a probability of failure).
   - Evaluates `rules-baseline-v1.1` independently in `AnomalyResult.rules_baseline` (zero weighted averaging). On unavailable model errors (`AnomalyModelError`), reports `model_status="unavailable"` + `model_unavailable_reason` and retains `method="rules_baseline_fallback"` without substituting another ML model.
6. `analyze_memory_evolution(new_record: KnowledgeStatement, prior_records: list[KnowledgeStatement]) -> MemoryEvolutionResult`
   - Distinguishes explicit `supersedes` (`conflict_detected=False`) from opposing-directive `contradicts` (`conflict_detected=True`, `requires_human_review=True`), plus `resolved_by`, `caused_by`, `related_to`. Never overwrites history.
7. `generate_answer(question: str, context: list[ContextItem], conversation_state=None, settings=None, provider=None) -> GroundedAnswer`
   - Single orchestrator supporting `AdaptionProvider` (`LLM_PROVIDER=adaption`, official `adaption` Responses API for hosted models or `stack:<slug>`/`stack/<slug>`, `store=False`, `output_text`, token usage), `MockLLMProvider` (`LLM_PROVIDER=mock`, tests/offline), and optional `GeminiDeveloperAPIProvider` (`LLM_PROVIDER=gemini`).
   - Missing credentials or invalid `ADAPTION_MODEL` raises `LLMConfigurationError` explicitly (never silently falls back to Mock). Runtime API timeouts/quotas/malformed JSON fall back deterministically with `fallback_used=True` and `fallback_reason`. Hardened against prompt injection and validates citations verbatim.
8. `explain_anomaly(anomaly: AnomalyResult, evidence: list[ContextItem], *, project_name=None, settings=None, provider=None) -> AnomalyExplanation`
   - Read-only, evidence-grounded LLM explanation of an authoritative Isolation Forest prediction. Never calculates or overrides `is_anomaly`, `raw_anomaly_score`, `calibrated_percentile`, or `severity`, and never describes the anomaly percentile as a probability of failure.
9. `verify_adaption_target(...)` & `inspect_github_readonly(...)` (`ai_engine.reasoning.adaption_stack`)
   - Verifies active Adaption Inference Stacks / hosted models and executes strictly read-only (`allowed_tools={"read_only": True}`) GitHub queries using Adaption's existing connected GitHub OAuth connector (`server_label="github"`) without storing GitHub tokens in Echo.
