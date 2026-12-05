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
5. `detect_anomaly(payload: AnomalyInput) -> AnomalyResult`
   - Numerical windowed aggregates only. Transparent rules baseline + experimental Scikit-learn `IsolationForest` (runs only when `>= 8` historical windows supplied).
6. `analyze_memory_evolution(new_record: KnowledgeStatement, prior_records: list[KnowledgeStatement]) -> MemoryEvolutionResult`
   - Distinguishes explicit `supersedes` (`conflict_detected=False`) from opposing-directive `contradicts` (`conflict_detected=True`, `requires_human_review=True`), plus `resolved_by`, `caused_by`, `related_to`. Never overwrites history.
7. `generate_answer(question: str, context: list[ContextItem], conversation_state=None, settings=None, provider=None) -> GroundedAnswer`
   - Single orchestrator (`MockLLMProvider` default; optional `GeminiDeveloperAPIProvider`). Hardened against prompt injection, validates citations verbatim against supplied context, falls back safely on LLM timeout/quota/malformed JSON.
