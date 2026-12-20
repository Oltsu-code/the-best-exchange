import sqlite3
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
ROOT_DIR = DB_DIR.parent
DB_PATH = ROOT_DIR / "data" / "main.db"
SCHEMA_PATH = DB_DIR / "schema.sql"


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")   # SQLite ignores foreign keys unless this is set per connection
    conn.execute("PRAGMA journal_mode = WAL;")  # readers don't block the writer, so lookups work during a match
    return conn


def init_db() -> None:
    # safe to run on every start: schema.sql only uses CREATE TABLE IF NOT EXISTS
    with get_conn() as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
