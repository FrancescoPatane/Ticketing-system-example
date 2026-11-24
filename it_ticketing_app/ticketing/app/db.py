"""SQLite persistence. Swap for PostgreSQL using schema/postgres.sql."""
import sqlite3
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "schema" / "sqlite.sql"


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: str, org_name: str) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        # TENANT-001: exactly one Organization row (id = 1, enforced by CHECK)
        conn.execute("INSERT OR IGNORE INTO organization (id, name) VALUES (1, ?)", (org_name,))
        conn.commit()
    finally:
        conn.close()
