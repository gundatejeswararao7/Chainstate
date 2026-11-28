from __future__ import annotations

import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")


def main() -> None:
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        raise RuntimeError("DATABASE_URL is not set in .env")

    sql_path = ROOT_DIR / "infra" / "supabase" / "schema.sql"
    sql = sql_path.read_text(encoding="utf-8")

    conn = psycopg2.connect(db_url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
            )
            tables = [row[0] for row in cur.fetchall()]
        print("Supabase migration complete. Public tables:", tables)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
