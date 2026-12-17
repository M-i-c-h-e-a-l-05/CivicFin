"""Small SQLite persistence layer for CivicFin's initial deployment."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
 id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
 filename TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 status TEXT NOT NULL, storage_path TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provenance (
 document_id TEXT PRIMARY KEY REFERENCES documents(id), channel TEXT NOT NULL,
 source_id TEXT, source_url TEXT, received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_records (
 id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
 status TEXT NOT NULL, reason TEXT NOT NULL, checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_chunks (
 id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
 chunk_index INTEGER NOT NULL, text TEXT NOT NULL, start_page INTEGER NOT NULL,
 end_page INTEGER NOT NULL, page_numbers TEXT NOT NULL,
 verification_status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_verified ON document_chunks(verification_status, document_id);
CREATE TABLE IF NOT EXISTS audit_logs (
 id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES users(id),
 action TEXT NOT NULL, object_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS queries (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 question TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_owner_created
 ON documents(owner_id, created_at DESC);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
