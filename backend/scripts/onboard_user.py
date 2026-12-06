"""Administrator-controlled onboarding CLI for granting organization membership to verified Neon users.

Security posture:
- Never runs automatically during signup.
- Default role is `viewer` (never auto-grants `admin`; admin assignment requires explicit `--role admin`).
- Refuses to overwrite an existing `external_subject` unless explicitly matching.
- Records an audit log entry under the target organization's RLS tenant context.

Example:
    python -m backend.scripts.onboard_user \
        --email alice@company.com \
        --name "Alice Patel" \
        --organization-id 11111111-1111-4111-8111-111111111111 \
        --role analyst
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "ai_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "ai_engine"))

from backend.app.database.models import Membership, Organization, User  # noqa: E402
from backend.app.database.session import session_scope, set_tenant_context  # noqa: E402
from backend.app.services.audit import record_audit  # noqa: E402

ALLOWED_ROLES = ("viewer", "analyst", "admin")


def onboard_user(
    *,
    email: str,
    name: str,
    organization_id: UUID,
    role: str = "viewer",
    external_subject: str | None = None,
) -> dict[str, str]:
    norm_email = email.strip().lower()
    if not norm_email or "@" not in norm_email:
        raise ValueError("A valid email address is required.")
    if role not in ALLOWED_ROLES:
        raise ValueError(f"Invalid role '{role}'. Allowed roles: {', '.join(ALLOWED_ROLES)}")

    clean_sub = external_subject.strip() if external_subject and external_subject.strip() else None

    with session_scope() as db:
        org = db.get(Organization, organization_id)
        if org is None:
            raise ValueError(f"Organization {organization_id} does not exist.")

        if clean_sub:
            sub_owner = db.scalar(select(User).where(User.external_subject == clean_sub))
            if sub_owner is not None and sub_owner.email != norm_email:
                raise ValueError(
                    f"external_subject '{clean_sub}' is already linked to a different user ({sub_owner.email})."
                )

        user = db.scalar(select(User).where(User.email == norm_email))
        if user is None:
            user = User(
                email=norm_email,
                name=name.strip() or norm_email,
                external_subject=clean_sub,
                password_hash=None,
                is_active=True,
            )
            db.add(user)
            db.flush()
        else:
            if clean_sub:
                if user.external_subject and user.external_subject != clean_sub:
                    raise ValueError(
                        f"User {norm_email} is already linked to external_subject '{user.external_subject}'."
                    )
                user.external_subject = clean_sub
            if name.strip():
                user.name = name.strip()
            user.is_active = True
            db.flush()

        membership = db.scalar(
            select(Membership).where(
                Membership.organization_id == org.id,
                Membership.user_id == user.id,
            )
        )
        if membership is None:
            membership = Membership(organization_id=org.id, user_id=user.id, role=role)
            db.add(membership)
        else:
            membership.role = role
        db.flush()

        set_tenant_context(db, org.id)
        record_audit(
            db,
            organization_id=org.id,
            actor_id=None,
            action="admin_onboard_user",
            resource_type="membership",
            resource_id=membership.id,
            metadata={
                "email": user.email,
                "role": membership.role,
                "external_subject_bound": bool(user.external_subject),
            },
        )

        return {
            "user_id": str(user.id),
            "email": user.email,
            "organization_id": str(org.id),
            "organization_name": org.name,
            "role": membership.role,
            "external_subject": user.external_subject or "(will link on first verified Neon login)",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Onboard a verified user into a Project Echo organization.")
    parser.add_argument("--email", required=True, help="Verified email address of the user.")
    parser.add_argument("--name", required=True, help="Display name for the user.")
    parser.add_argument("--organization-id", required=True, help="Target organization UUID.")
    parser.add_argument(
        "--role",
        default="viewer",
        choices=ALLOWED_ROLES,
        help="Organization role (defaults to least-privilege 'viewer').",
    )
    parser.add_argument(
        "--external-subject",
        default=None,
        help="Optional Neon Auth JWT `sub` UUID. If omitted, safely links on first verified login.",
    )
    args = parser.parse_args()

    result = onboard_user(
        email=args.email,
        name=args.name,
        organization_id=UUID(args.organization_id),
        role=args.role,
        external_subject=args.external_subject,
    )
    print("Onboarded user successfully:")
    for k, v in result.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
