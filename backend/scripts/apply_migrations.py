#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import asyncpg


PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = PROJECT_ROOT / "backend" / "migrations"


async def apply_migrations(database_url: str) -> None:
    conn = await asyncpg.connect(database_url)
    try:
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                migration_name TEXT PRIMARY KEY,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        rows = await conn.fetch("SELECT migration_name FROM schema_migrations")
        applied = {r["migration_name"] for r in rows}

        migration_files = sorted(p for p in MIGRATIONS_DIR.glob("*.sql") if p.is_file())

        for migration_file in migration_files:
            name = migration_file.name
            if name in applied:
                print(f"[skip] {name}")
                continue

            sql = migration_file.read_text(encoding="utf-8")
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (migration_name) VALUES ($1)",
                    name,
                )
            print(f"[applied] {name}")

        print("Migrations complete.")
    finally:
        await conn.close()


def main() -> None:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")

    asyncio.run(apply_migrations(database_url))


if __name__ == "__main__":
    main()
