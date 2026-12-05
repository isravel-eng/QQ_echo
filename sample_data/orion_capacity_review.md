# Sample Upload — Project Orion Capacity Review

Owner: Priya Nair
Date: 2026-07-18

## Executive Summary
Following the June 5 connection pool incident (IR-204), Project Orion maintained steady PostgreSQL connection utilization below 28% after deploying PgBouncer in transaction pooling mode with SQLAlchemy pool_size=5 and pool_pre_ping=True.

## Key Lessons
- Avoid unpooled direct PostgreSQL connections during rolling deployments.
- Enforce statement_timeout=30s on long-running export queries to prevent connection leaks.
- Monitor PgBouncer pool saturation alerts before scaling worker replicas.
