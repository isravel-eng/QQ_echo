# Database Backup & Restore Runbook

Render Postgres Free expires **30 days after creation** and includes **no automatic backups**. Export a dump regularly before resetting or migrating databases.

## Export (Local Docker)
```powershell
docker exec echo-db pg_dump -U echo -d echo_db -Fc > echo_backup.dump
```

## Export (Remote Neon or Render Postgres — requires `pg_dump` or Docker container)
```powershell
docker run --rm -e PGPASSWORD="<db-password>" pgvector/pgvector:pg17 `
  pg_dump -h "<host>" -U "<user>" -d "<dbname>" --sslmode=require -Fc > echo_remote.dump
```

## Restore
```powershell
docker run --rm -i -e PGPASSWORD="<db-password>" pgvector/pgvector:pg17 `
  pg_restore -h "<host>" -U "<user>" -d "<dbname>" --clean --if-exists --no-owner < echo_remote.dump
```
After restoring, verify `SELECT extversion FROM pg_extension WHERE extname = 'vector';` and run `alembic -c backend/alembic.ini current`.
