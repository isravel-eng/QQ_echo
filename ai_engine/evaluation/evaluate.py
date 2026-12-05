"""Reproducible AI evaluation benchmark on the synthetic Orion/Atlas/Nova corpus.

Measures real metrics (never fabricated):
- Classification accuracy
- Retrieval Hit@1 / Precision@1 for Atlas -> Orion
- False discovery rate on unrelated Project Nova / unrelated query
- Citation validity rate
- Anomaly rules baseline vs experimental Isolation Forest
- Embedding latency & RSS memory delta with real FastEmbed MiniLM ONNX (384 dims)
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid5

import psutil
from ai_engine.ingestion.entities import entity_key
from ai_engine.schemas.contracts import (
    AccessPermissions,
    AnomalyFeatures,
    AnomalyInput,
    ContextItem,
    KnowledgeCandidate,
    KnowledgeStatement,
    NormalizedDocument,
    PageText,
    SourceReference,
    TriggerKnowledge,
)

from ai_engine import (
    EngineSettings,
    analyze_memory_evolution,
    clear_embedding_cache,
    detect_anomaly,
    discover,
    embed_texts,
    generate_answer,
    get_embedding_info,
    process_document,
)

CORPUS_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "demo_corpus" / "corpus.json"


def run_evaluation(provider: str = "fastembed") -> dict:
    cfg = EngineSettings(embedding_provider=provider, llm_provider="mock")
    clear_embedding_cache()
    proc = psutil.Process(os.getpid())
    rss_before_mb = proc.memory_info().rss / (1024 * 1024)

    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    org_id = UUID(corpus["organization"]["id"])
    admin_id = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1")
    viewer_id = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3")

    # 1. Classification + processing
    cls_correct = 0
    cls_total = 0
    processed = {}
    embed_inputs: list[tuple[str, int, str]] = []

    for d in corpus["documents"]:
        nd = NormalizedDocument(
            document_id=UUID(d["document_id"]),
            organization_id=org_id,
            source_type=d["source_type"],
            title=d["title"],
            content="",
            project_id=UUID(d["project_id"]),
            event_date=datetime.fromisoformat(d["event_date"].replace("Z", "+00:00")),
            pages=[PageText(**p) for p in d["pages"]],
        )
        analysis = process_document(nd, settings=cfg)
        processed[d["key"]] = (d, nd, analysis)
        cls_total += 1
        if analysis.classification.primary_type == d["expected_type"]:
            cls_correct += 1
        for ch in analysis.chunks:
            embed_inputs.append((d["key"], ch.chunk_index, f"{d['title']}\n{ch.content}"))

    # 2. Embedding latency & memory benchmark
    t0 = time.perf_counter()
    vectors = embed_texts([x[2] for x in embed_inputs], settings=cfg)
    cold_ms = (time.perf_counter() - t0) * 1000.0
    rss_after_mb = proc.memory_info().rss / (1024 * 1024)

    t1 = time.perf_counter()
    _ = embed_texts([x[2] for x in embed_inputs], settings=cfg)
    cached_ms = (time.perf_counter() - t1) * 1000.0

    vec_map = {(k, idx): vec for (k, idx, _), vec in zip(embed_inputs, vectors, strict=True)}

    # 3. Forgotten Knowledge Discovery: Atlas -> Orion vs Nova
    candidates: list[KnowledgeCandidate] = []
    atlas_trigger: TriggerKnowledge | None = None
    for key, (d, nd, analysis) in processed.items():
        ents = [entity_key(e) for e in analysis.entities]
        for ch in analysis.chunks:
            kid = uuid5(nd.document_id, f"chunk-{ch.chunk_index}")
            vec = vec_map[(key, ch.chunk_index)]
            if key == "atlas_incident" and ch.chunk_index == 0:
                atlas_trigger = TriggerKnowledge(
                    knowledge_id=kid,
                    document_id=nd.document_id,
                    organization_id=org_id,
                    project_id=nd.project_id,
                    project_name=d["project_name"],
                    title=d["title"],
                    content=ch.content,
                    knowledge_type=analysis.classification.primary_type,
                    event_date=nd.event_date,
                    entities=ents,
                    embedding=vec,
                    user_id=viewer_id,
                )
            else:
                perms = (
                    AccessPermissions(visibility="restricted", allowed_user_ids=[admin_id])
                    if d["visibility"] == "restricted"
                    else AccessPermissions(visibility="organization")
                )
                candidates.append(
                    KnowledgeCandidate(
                        knowledge_id=kid,
                        document_id=nd.document_id,
                        organization_id=org_id,
                        project_id=nd.project_id,
                        project_name=d["project_name"],
                        knowledge_type=analysis.classification.primary_type,
                        source_type=d["source_type"],
                        title=d["title"],
                        content=ch.content,
                        chunk_index=ch.chunk_index,
                        event_date=nd.event_date,
                        outcome=analysis.outcome.outcome,
                        source_reference=SourceReference(
                            title=d["title"],
                            page=ch.page,
                            section=ch.section,
                            url=d["source_url"],
                            char_start=ch.char_start,
                            char_end=ch.char_end,
                            document_id=nd.document_id,
                        ),
                        access_permissions=perms,
                        entities=ents,
                        embedding=vec,
                    )
                )

    assert atlas_trigger is not None
    disc = discover(atlas_trigger, candidates, settings=cfg)
    top = disc.candidates[0] if disc.candidates else None
    orion_hit_at_1 = bool(top and top.document_id == UUID("33333333-3333-4333-8333-333333333301"))
    nova_in_results = any(c.historical_project == "Project Nova" for c in disc.candidates)

    # Unrelated negative trigger test
    neg_trigger = TriggerKnowledge(
        knowledge_id=UUID("99999999-9999-4999-8999-999999999999"),
        document_id=UUID("99999999-9999-4999-8999-999999999998"),
        organization_id=org_id,
        title="Annual office ergonomics budget",
        content="Approved standing desk stipends and monitor arm reimbursements for remote staff.",
        user_id=viewer_id,
    )
    neg_disc = discover(neg_trigger, candidates, settings=cfg)

    # 4. Citation validity on grounded answer
    ctx = [
        ContextItem(
            knowledge_id=c.knowledge_id,
            document_id=c.document_id,
            title=c.title,
            content=c.content,
            project_name=c.project_name,
            event_date=c.event_date,
            page=c.source_reference.page,
            section=c.source_reference.section,
            rank_score=0.9 if c.project_name == "Project Orion" else 0.2,
        )
        for c in candidates
        if c.access_permissions.visibility == "organization"
    ]
    ans = generate_answer("How did Project Orion resolve the database connection pool failure?", ctx, settings=cfg)
    by_kid = {item.knowledge_id: item for item in ctx}
    valid_cites = sum(
        1 for ci in ans.citations if ci.knowledge_id in by_kid and ci.quote in by_kid[ci.knowledge_id].content
    )

    # 5. Evolution & Anomaly checks
    v1_d, v1_nd, v1_an = processed["orion_decision_v1"]
    v2_d, v2_nd, v2_an = processed["orion_decision_v2"]
    c_d, c_nd, c_an = processed["atlas_contradiction"]
    sup = analyze_memory_evolution(
        KnowledgeStatement(knowledge_id=v2_nd.document_id, content=v2_an.normalized_text, event_date=v2_nd.event_date, knowledge_type="decision"),
        [KnowledgeStatement(knowledge_id=v1_nd.document_id, content=v1_an.normalized_text, event_date=v1_nd.event_date, knowledge_type="decision")],
    )
    con = analyze_memory_evolution(
        KnowledgeStatement(knowledge_id=c_nd.document_id, content=c_an.normalized_text, event_date=c_nd.event_date, knowledge_type="decision"),
        [KnowledgeStatement(knowledge_id=v2_nd.document_id, content=v2_an.normalized_text, event_date=v2_nd.event_date, knowledge_type="decision")],
    )

    anom = detect_anomaly(
        AnomalyInput(
            organization_id=org_id,
            project_id=UUID("22222222-2222-4222-8222-222222222202"),
            window_days=30,
            features=AnomalyFeatures(
                incident_count=12, previous_incident_average=2.5, repeated_issue_ratio=0.67, unresolved_incidents=5, decision_reversal_count=2
            ),
        )
    )

    info = get_embedding_info(cfg)
    return {
        "embedding": {
            "provider": provider,
            "model": info.model,
            "revision": info.revision,
            "dimension": info.dimension,
            "chunks_embedded": len(vectors),
            "cold_ms": round(cold_ms, 2),
            "cached_ms": round(cached_ms, 2),
            "rss_before_mb": round(rss_before_mb, 1),
            "rss_after_mb": round(rss_after_mb, 1),
            "rss_delta_mb": round(rss_after_mb - rss_before_mb, 1),
        },
        "classification": {"correct": cls_correct, "total": cls_total, "accuracy": round(cls_correct / cls_total, 4)},
        "discovery": {
            "orion_hit_at_1": orion_hit_at_1,
            "top_project": top.historical_project if top else None,
            "top_relevance_score": top.relevance_score if top else None,
            "top_overlooked_score": top.overlooked_score if top else None,
            "top_components": top.score_components.model_dump() if top else None,
            "top_reasons": top.discovery_reason if top else [],
            "nova_surfaced_as_false_positive": nova_in_results,
            "acl_excluded_count": disc.excluded_unauthorized,
            "negative_query_false_discoveries": len(neg_disc.candidates),
        },
        "citation_validity": {
            "returned": len(ans.citations),
            "valid": valid_cites,
            "rate": round(valid_cites / len(ans.citations), 4) if ans.citations else 0.0,
        },
        "memory_evolution": {
            "adr029_vs_adr014": sup.relationships[0].relationship_type if sup.relationships else None,
            "adr031_vs_adr029": con.relationships[0].relationship_type if con.relationships else None,
            "adr031_requires_review": con.relationships[0].requires_human_review if con.relationships else None,
        },
        "anomaly": {
            "is_anomaly": anom.is_anomaly,
            "primary_predictor": anom.primary_predictor,
            "method": anom.method,
            "model_version": anom.model_version,
            "calibrated_percentile": anom.calibrated_percentile,
            "raw_anomaly_score": anom.raw_anomaly_score,
            "raw_threshold": anom.raw_threshold,
            "percentile_threshold": anom.percentile_threshold,
            "score": anom.anomaly_score,
            "severity": anom.severity,
            "reason_codes": anom.reason_codes,
            "rules_baseline": anom.rules_baseline.model_dump() if anom.rules_baseline else None,
        },
    }


if __name__ == "__main__":
    report = run_evaluation(os.environ.get("EMBEDDING_PROVIDER", "fastembed"))
    print(json.dumps(report, indent=2))
