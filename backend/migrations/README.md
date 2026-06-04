# Database Migrations

SQL migrations are plain PostgreSQL scripts applied in lexical order.

## Files

- `0001_core_domain_tables.sql` — baseline domain tables
- `0002_pipeline_control_tables.sql` — pipeline/approval/provenance/job tables

## Apply manually

```bash
psql "$DATABASE_URL" -f backend/migrations/0001_core_domain_tables.sql
psql "$DATABASE_URL" -f backend/migrations/0002_pipeline_control_tables.sql
```

## Apply with helper script

```bash
python backend/scripts/apply_migrations.py
```

The script reads `DATABASE_URL` from environment.
