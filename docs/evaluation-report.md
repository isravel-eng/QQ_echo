# Project Echo — AI Evaluation Report (Measured Results)

All metrics below were measured directly on the synthetic Orion / Atlas / Nova corpus (`ai_engine/fixtures/demo_corpus/corpus.json`, 7 documents) using real `FastEmbed` ONNX CPU (`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions) and `MockLLMProvider`. **No numbers are fabricated.**

Command executed:
```powershell
$env:PYTHONPATH = "ai_engine"
.\.venv\Scripts\python.exe ai_engine/evaluation/evaluate.py
```

## Measured Metrics

| Metric | Measured Value | Notes |
|---|---|---|
| Embedding model & dim | `sentence-transformers/all-MiniLM-L6-v2` (384-d, ONNX CPU) | Verified 384 finite L2-normalized floats |
| Cold embedding latency (7 chunks, cached model on disk) | `893.69 ms` | First-ever HF Hub download took ~110s |
| Cached embedding latency (7 chunks) | `0.08 ms` | LRU cache keyed by `(sha256, revision)` |
| Evaluation process RSS (before -> after FastEmbed load) | `128.4 MB -> 333.4 MB` (`+205.0 MB`) | Fits within Render Free 512 MB RAM ceiling |
| FastAPI app RSS (boot -> after first lazy FastEmbed call) | `163.9 MB -> 303.3 MB` (`boot 2346 ms`, `embed 685 ms`) | Lazy model load keeps startup lean |
| Rule-based classification accuracy | `5 / 7` (`71.43%`) | Uncalibrated rules baseline; uncertain cases set `needs_review=True` |
| Forgotten Knowledge Discovery **Hit@1 (Atlas -> Orion)** | **100% (`true`)** | Top match: `Project Orion` IR-204 |
| Top match `relevance_score` | `0.5678` | `S=0.694`, `K=0.2218`, `E=0.8173`, `G=0.5167` |
| Top match `overlooked_score` | `0.5451` | Distinct from `relevance_score`; age alone never flags a record |
| False discovery rate on unrelated Project Nova | `0%` (`false`) | Nova Safari rendering bug excluded below threshold |
| False discovery rate on unrelated negative query | `0` candidates | Ergonomics budget query returned empty candidate list |
| ACL exclusion during discovery | `1` restricted doc excluded | Orion Restricted Audit Addendum excluded for viewer |
| Citation validity rate | `3 / 3` (`100%`) | Every citation verified verbatim against stored chunk text |
| Memory evolution: ADR-029 vs ADR-014 | `supersedes` (`conflict=False`) | Preserves ADR-014 as historically valid |
| Memory evolution: ADR-031 vs ADR-029 | `contradicts` (`requires_human_review=True`) | Flags opposing PgBouncer/pool_size directive for human review |
| Anomaly rules baseline (`rules-baseline-v1.1`, simulated spike) | `is_anomaly=True`, `score=0.7926`, `severity=high` | Windowed `event_date` features + deterministic repeat signatures; returns `insufficient_history` when no prior comparison window exists; Isolation Forest skipped unless `>= 8` windows exist; **no separately trained external anomaly artifact is placed or loaded** |

## Known Limitations
- Weights (`0.45 / 0.25 / 0.15 / 0.15`) are initial configurable proposals calibrated on the small synthetic corpus, not empirically validated on production enterprise logs.
- Rule-based classification achieved 5/7 on the tiny synthetic corpus because the restricted audit report contained incident terminology (`IR-204`, `outage`); production deployments can pass `hinted_type` or tune thresholds.
- Live Gemini reasoning is disabled by default (`LLM_PROVIDER=mock`); `MockLLMProvider` produces deterministic extractive answers.
