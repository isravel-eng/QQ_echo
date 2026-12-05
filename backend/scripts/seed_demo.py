"""Deterministic idempotent seed script for the synthetic Orion / Atlas / Nova demo scenario.

Safe to re-run repeatedly: repairs the documented demo credentials, preserves seeded users/projects,
and processes queued documents idempotently so the full demo is ready immediately.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ai_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "ai_engine"))

from backend.app.config import Settings, get_settings  # noqa: E402
from backend.app.database.models import Membership, Organization, Project, User  # noqa: E402
from backend.app.database.session import session_scope, set_tenant_context  # noqa: E402
from backend.app.integrations.connectors import ensure_default_sources  # noqa: E402
from backend.app.security import hash_password  # noqa: E402
from backend.app.workers import PostgresJobDispatcher, drain_pending_jobs  # noqa: E402

CORPUS_PATH = ROOT / "ai_engine" / "fixtures" / "demo_corpus" / "corpus.json"
DEMO_ORG_ID = UUID("11111111-1111-4111-8111-111111111111")
DEMO_PASSWORD = "echo-demo-2026"

DEMO_USERS = [
    ("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1", "admin@echo.demo", "Priya Nair (Admin)", "admin"),
    ("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2", "analyst@echo.demo", "Arjun Das (Analyst)", "analyst"),
    ("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3", "viewer@echo.demo", "Meera Iyer (Viewer)", "viewer"),
]
DEMO_USER_EMAILS = tuple(email for _, email, _, _ in DEMO_USERS)


def seed_demo(db: Session, settings: Settings | None = None) -> dict:
    cfg = settings or get_settings()
    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))

    org_id = UUID(corpus["organization"]["id"])
    org = db.get(Organization, org_id)
    if org is None:
        org = Organization(id=org_id, name=corpus["organization"]["name"])
        db.add(org)
        db.flush()

    set_tenant_context(db, org.id)

    user_ids: dict[str, UUID] = {}
    for uid_s, email, name, role in DEMO_USERS:
        uid = UUID(uid_s)
        norm_email = email.strip().lower()
        user = db.get(User, uid) or db.scalar(select(User).where(User.email == norm_email))
        if user is None:
            user = User(id=uid, email=norm_email, name=name, password_hash=hash_password(DEMO_PASSWORD), is_active=True)
            db.add(user)
            db.flush()
        else:
            # Keep the password advertised by /auth/demo-users and the UI quick-fill
            # synchronized even when an older seed already created this account.
            user.email = norm_email
            user.name = name
            user.password_hash = hash_password(DEMO_PASSWORD)
            user.is_active = True
            db.flush()
        user_ids[role] = user.id

        # Keep demo users scoped exclusively to the seeded demo organization (no duplicate cross-org memberships).
        db.execute(
            delete(Membership).where(
                Membership.user_id == user.id,
                Membership.organization_id != org.id,
            )
        )
        mem = db.scalar(
            select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
        )
        if mem is None:
            db.add(Membership(organization_id=org.id, user_id=user.id, role=role))
            db.flush()
        else:
            mem.role = role
            db.flush()

    for p in corpus["projects"]:
        pid = UUID(p["id"])
        if db.get(Project, pid) is None:
            db.add(Project(id=pid, organization_id=org.id, name=p["name"], status=p["status"]))
    db.flush()

    sources = ensure_default_sources(db, org.id)
    dispatcher = PostgresJobDispatcher()
    enqueued = 0
    for doc in corpus["documents"]:
        src = sources[doc["source_type"]]
        vis = doc.get("visibility", "organization")
        allowed_uids = [user_ids["admin"], user_ids["analyst"]] if vis == "restricted" else None
        allowed_roles = ["admin", "analyst"] if vis == "restricted" else None
        ev_date = datetime.fromisoformat(doc["event_date"].replace("Z", "+00:00"))
        res = dispatcher.enqueue_document(
            db,
            organization_id=org.id,
            source_id=src.id,
            idempotency_key=f"seed:{doc['external_id']}",
            title=doc["title"],
            content="\f".join(p["text"] for p in doc["pages"]),
            mime_type="text/markdown",
            external_id=doc["external_id"],
            author=doc["author"],
            source_url=doc["source_url"],
            event_date=ev_date,
            project_id=UUID(doc["project_id"]),
            pages=doc["pages"],
            visibility=vis,
            allowed_user_ids=allowed_uids,
            allowed_roles=allowed_roles,
            hinted_type=doc.get("expected_type"),
            extra_metadata={"seed_key": doc["key"]},
            max_attempts=cfg.max_job_attempts,
        )
        if not res.deduplicated:
            enqueued += 1
        db.commit()
        # Process each document in chronological order so Orion/ADRs exist before Atlas triggers discovery!
        drain_pending_jobs(db, settings=cfg, limit=10)
        # Re-establish transaction-local tenant context after commit inside drain_pending_jobs.
        set_tenant_context(db, org.id)

    return {"organization_id": str(org.id), "enqueued": enqueued, "documents_in_corpus": len(corpus["documents"])}


if __name__ == "__main__":
    with session_scope() as session:
        summary = seed_demo(session)
    print(json.dumps(summary, indent=2))
