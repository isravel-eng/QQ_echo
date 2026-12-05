"""Entity extraction: curated concept/technology lexicon + regex ids/people/projects.

Entities are keyed as ``"<type>:<normalized name>"`` (see `entity_key`) so type weights can be
applied when computing entity overlap. Concept synonyms (e.g. "pool exhausted", "QueuePool limit")
map to one canonical concept so paraphrased incidents still overlap.
"""

from __future__ import annotations

import re

from ai_engine.schemas.contracts import Entity

# canonical concept -> synonym regexes
CONCEPTS: dict[str, list[str]] = {
    "database connection pool": [
        r"connection[- ]?pools?",
        r"pool (?:was |is |got |been )?(?:fully )?(?:exhaust\w*|saturat\w*|depleted)",
        r"(?:queue)?pool limit",
        r"too many (?:client |open |database )?connections",
        r"(?:timeouts?|timed out|waiting) (?:\w+ ){0,3}(?:acquir\w+|get\w*|obtain\w*)? ?(?:a |an )?(?:database |db )?connections?",
        r"remaining connection slots",
        r"max[_ ]connections",
        r"pool[_ ]size",
        r"pool[_ ]timeout",
    ],
    "connection leak": [
        r"connections? leak\w*",
        r"leak(?:ed|ing|s)? (?:database |db )?(?:connections?|sessions?)",
        r"(?:unclosed|never closed|not closed|not released) (?:\w+ ){0,2}(?:connections?|sessions?)",
    ],
    "deployment failure": [
        r"deploy(?:ment)? (?:failed|failure|issue|problem|rollout)",
        r"failed (?:to )?deploy\w*",
        r"rollout (?:failed|stalled|issue)",
        r"release \d+(?:\.\d+)* (?:failed|rolled back)",
        r"rolled back",
    ],
    "frontend rendering": [
        r"render(?:ing)? (?:issue|bug|glitch|flicker\w*|problem)",
        r"hydration (?:mismatch|error)",
        r"layout shift",
        r"chart[s]? (?:flicker\w*|blank|not render\w*)",
        r"css (?:bug|issue|grid)",
    ],
    "retry policy": [r"retries", r"retry (?:policy|logic|limit)", r"exponential backoff"],
    "release freeze": [r"release freeze", r"code freeze", r"deployment freeze"],
    "monitoring and alerting": [r"alerts?(?:ing)?", r"pool saturation", r"dashboards?"],
}

TECHNOLOGIES = [
    "postgresql", "postgres", "pgbouncer", "sqlalchemy", "psycopg", "kubernetes", "docker", "redis",
    "kafka", "rabbitmq", "react", "safari", "chrome", "firefox", "nginx", "fastapi", "django", "flask",
    "mysql", "mongodb", "terraform", "jenkins", "github actions", "aws", "azure", "prometheus", "grafana",
    "typescript", "vite", "node.js", "webpack", "tailwind",
]
_TECH_CANON = {"postgres": "postgresql"}

_RE_PROJECT = re.compile(r"\bProject\s+([A-Z][A-Za-z0-9]+)\b")
_RE_INCIDENT_ID = re.compile(r"\b(?:INC|IR|SEV|RCA|ADR|DEC)-?\d{1,6}\b")
_RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_RE_PERSON_LABEL = re.compile(
    r"(?:Owner|Author|Reported by|Lead|Assigned to|Decided by|Prepared by|Incident commander)\s*[:\-]\s*"
    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})"
)
_RE_DECISION = re.compile(r"(?:\b(?:we|team) (?:will|have decided to|decided to|agreed to)|\bdecision:)\s+([^.\n]{10,120})", re.I)

_COMPILED = {c: [re.compile(p, re.I) for p in pats] for c, pats in CONCEPTS.items()}
_TECH_RE = [(t, re.compile(r"(?<![\w.])" + re.escape(t) + r"(?![\w])", re.I)) for t in TECHNOLOGIES]

# weights used for entity overlap (cross-project matching ignores project names / ids).
ENTITY_WEIGHTS = {"concept": 2.0, "technology": 1.5, "decision": 1.0, "person": 0.4, "project": 0.0, "incident_id": 0.0}


def entity_key(entity: Entity | tuple[str, str]) -> str:
    if isinstance(entity, tuple):
        etype, value = entity
    else:
        etype, value = entity.type, entity.normalized_value or entity.name.lower()
    return f"{etype}:{value}"


def extract_entities(text: str, title: str | None = None) -> list[Entity]:
    haystack = f"{title or ''}\n{text}"
    found: dict[str, Entity] = {}

    def add(name: str, etype: str, norm: str | None, conf: float) -> None:
        key = f"{etype}:{(norm or name).lower()}"
        if key not in found or found[key].confidence < conf:
            found[key] = Entity(name=name, type=etype, normalized_value=(norm or name).lower(), confidence=conf)

    for concept, patterns in _COMPILED.items():
        hits = sum(len(p.findall(haystack)) for p in patterns)
        if hits:
            add(concept, "concept", concept, min(0.95, 0.7 + 0.05 * hits))
    for tech, rx in _TECH_RE:
        if rx.search(haystack):
            canon = _TECH_CANON.get(tech, tech)
            add(canon, "technology", canon, 0.9)
    for m in _RE_PROJECT.finditer(haystack):
        add(f"Project {m.group(1)}", "project", f"project {m.group(1).lower()}", 0.95)
    for m in _RE_INCIDENT_ID.finditer(haystack):
        add(m.group(0).upper(), "incident_id", m.group(0).upper().lower(), 0.95)
    for m in _RE_EMAIL.finditer(haystack):
        add(m.group(0).lower(), "person", m.group(0).lower(), 0.9)
    for m in _RE_PERSON_LABEL.finditer(haystack):
        add(m.group(1), "person", m.group(1).lower(), 0.8)
    for i, m in enumerate(_RE_DECISION.finditer(haystack)):
        if i >= 3:
            break
        stmt = m.group(1).strip().rstrip(",;")
        add(stmt[:100], "decision", stmt[:100].lower(), 0.6)
    return sorted(found.values(), key=lambda e: (e.type, e.normalized_value or e.name))


def entity_overlap(a: list[str], b: list[str]) -> tuple[float, list[str]]:
    """Weighted overlap coefficient of two entity-key lists in [0,1] + shared keys."""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0, []

    def w(key: str) -> float:
        return ENTITY_WEIGHTS.get(key.split(":", 1)[0], 0.5)

    shared = sorted(sa & sb, key=lambda k: -w(k))
    num = sum(w(k) for k in shared)
    den = min(sum(w(k) for k in sa), sum(w(k) for k in sb))
    return (min(1.0, num / den) if den > 0 else 0.0), [k for k in shared if w(k) > 0]
