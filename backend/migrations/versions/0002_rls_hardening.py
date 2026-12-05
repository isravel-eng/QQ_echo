"""Harden PostgreSQL RLS to fail-closed with FORCE ROW LEVEL SECURITY and child-table coverage.

Revision ID: 0002_rls_hardening
Revises: 0001_initial
Create Date: 2026-12-05

Changes:
- Replaces fail-open policies on all 16 direct tenant-owned tables with strict fail-closed
  USING + WITH CHECK policies requiring `app.current_organization_id` to match `organization_id`.
- Enables FORCE ROW LEVEL SECURITY so non-superuser table owners (such as Render Postgres and
  Neon default database users) cannot accidentally bypass RLS.
- Adds fail-closed RLS + FORCE ROW LEVEL SECURITY on tenant-scoped child tables
  `knowledge_entities` and `messages`.
- Note: PostgreSQL superusers (e.g. local Docker `echo`) always bypass RLS by PostgreSQL design;
  production/test verification should use a non-superuser role with `NOBYPASSRLS`.
"""

from __future__ import annotations

from alembic import op

revision = "0002_rls_hardening"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

DIRECT_TENANT_TABLES = (
    "projects",
    "sources",
    "source_documents",
    "document_blobs",
    "document_acl",
    "knowledge_units",
    "entities",
    "relationships",
    "decisions",
    "events",
    "discovery_runs",
    "discovery_candidates",
    "anomaly_events",
    "ingestion_jobs",
    "conversations",
    "audit_logs",
)


def upgrade() -> None:
    for table in DIRECT_TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON {table} "
            f"USING (organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')) "
            f"WITH CHECK (organization_id::text = NULLIF(current_setting('app.current_organization_id', true), ''))"
        )

    # Indirect child table: knowledge_entities -> knowledge_units.organization_id
    op.execute("DROP POLICY IF EXISTS tenant_isolation_knowledge_entities ON knowledge_entities")
    op.execute("ALTER TABLE knowledge_entities ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_entities FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_knowledge_entities ON knowledge_entities "
        "USING (EXISTS ("
        "  SELECT 1 FROM knowledge_units ku "
        "  WHERE ku.id = knowledge_entities.knowledge_id "
        "    AND ku.organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')"
        ")) "
        "WITH CHECK (EXISTS ("
        "  SELECT 1 FROM knowledge_units ku "
        "  WHERE ku.id = knowledge_entities.knowledge_id "
        "    AND ku.organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')"
        "))"
    )

    # Indirect child table: messages -> conversations.organization_id
    op.execute("DROP POLICY IF EXISTS tenant_isolation_messages ON messages")
    op.execute("ALTER TABLE messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE messages FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation_messages ON messages "
        "USING (EXISTS ("
        "  SELECT 1 FROM conversations c "
        "  WHERE c.id = messages.conversation_id "
        "    AND c.organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')"
        ")) "
        "WITH CHECK (EXISTS ("
        "  SELECT 1 FROM conversations c "
        "  WHERE c.id = messages.conversation_id "
        "    AND c.organization_id::text = NULLIF(current_setting('app.current_organization_id', true), '')"
        "))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation_messages ON messages")
    op.execute("ALTER TABLE messages NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE messages DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS tenant_isolation_knowledge_entities ON knowledge_entities")
    op.execute("ALTER TABLE knowledge_entities NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE knowledge_entities DISABLE ROW LEVEL SECURITY")

    for table in reversed(DIRECT_TENANT_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{table} ON {table} "
            f"USING (current_setting('app.current_organization_id', true) IS NULL "
            f"OR current_setting('app.current_organization_id', true) = '' "
            f"OR organization_id::text = current_setting('app.current_organization_id', true))"
        )
