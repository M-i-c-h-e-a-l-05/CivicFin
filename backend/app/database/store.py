"""Small SQLite persistence layer for CivicFin's initial deployment."""
from __future__ import annotations

import sqlite3
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL, created_at TEXT NOT NULL,
 role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','reviewer','admin'))
);
CREATE TABLE IF NOT EXISTS sessions (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 token_hash TEXT NOT NULL UNIQUE, csrf_hash TEXT NOT NULL,
 created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_active ON sessions(user_id,expires_at,revoked_at);
CREATE TABLE IF NOT EXISTS documents (
 id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
 filename TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
 status TEXT NOT NULL, storage_path TEXT NOT NULL, created_at TEXT NOT NULL,
 expires_at TEXT, reviewed_at TEXT, reviewer_id INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS provenance (
 document_id TEXT PRIMARY KEY REFERENCES documents(id), channel TEXT NOT NULL,
 source_id TEXT, source_url TEXT, received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification_records (
 id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
 status TEXT NOT NULL, reason TEXT NOT NULL, checked_at TEXT NOT NULL,
 reviewer_id INTEGER REFERENCES users(id), evidence_url TEXT
);
CREATE TABLE IF NOT EXISTS document_reviews (
 id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
 reviewer_id INTEGER NOT NULL REFERENCES users(id), decision TEXT NOT NULL,
 reason TEXT NOT NULL, evidence_url TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_chunks (
 id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
 chunk_index INTEGER NOT NULL, text TEXT NOT NULL, start_page INTEGER NOT NULL,
 end_page INTEGER NOT NULL, page_numbers TEXT NOT NULL,
 verification_status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embedding_maps (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 vector_id INTEGER NOT NULL, chunk_id TEXT NOT NULL REFERENCES document_chunks(id) ON DELETE CASCADE,
 model_name TEXT NOT NULL, indexed_at TEXT NOT NULL,
 PRIMARY KEY(user_id, vector_id), UNIQUE(user_id, chunk_id)
);
CREATE TABLE IF NOT EXISTS vector_index_metadata (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 model_name TEXT NOT NULL, dimension INTEGER NOT NULL, vector_count INTEGER NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_verified ON document_chunks(verification_status, document_id);
CREATE TABLE IF NOT EXISTS audit_logs (
 id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES users(id),
 action TEXT NOT NULL, object_id TEXT, created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_logs_no_update
BEFORE UPDATE ON audit_logs BEGIN
 SELECT RAISE(ABORT, 'audit records are append-only');
END;
CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete
BEFORE DELETE ON audit_logs BEGIN
 SELECT RAISE(ABORT, 'audit records are append-only');
END;
CREATE TABLE IF NOT EXISTS queries (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 question TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assistant_answers (
 id INTEGER PRIMARY KEY, query_id INTEGER NOT NULL UNIQUE REFERENCES queries(id),
 user_id INTEGER NOT NULL REFERENCES users(id), answer TEXT NOT NULL,
 sufficient_evidence INTEGER NOT NULL, conflict_detected INTEGER NOT NULL,
 generation_mode TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS citations (
 id INTEGER PRIMARY KEY, answer_id INTEGER NOT NULL REFERENCES assistant_answers(id) ON DELETE CASCADE,
 chunk_id TEXT NOT NULL REFERENCES document_chunks(id), document_id TEXT NOT NULL REFERENCES documents(id),
 pages TEXT NOT NULL, publisher TEXT, source_url TEXT, verification_status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, answer_id INTEGER NOT NULL REFERENCES assistant_answers(id),
 snapshot TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reports_user_created ON reports(user_id,created_at DESC);
CREATE TABLE IF NOT EXISTS user_settings (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 setting_key TEXT NOT NULL, setting_value TEXT NOT NULL, updated_at TEXT NOT NULL,
 PRIMARY KEY(user_id,setting_key)
);
CREATE INDEX IF NOT EXISTS idx_answers_user_created ON assistant_answers(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_owner_created
 ON documents(owner_id, created_at DESC);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.is_symlink():
            raise ValueError("Database path must not be a symbolic link")
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
            if "role" not in columns:
                connection.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
            document_columns = {row["name"] for row in connection.execute("PRAGMA table_info(documents)")}
            for name, declaration in (("expires_at", "TEXT"), ("reviewed_at", "TEXT"), ("reviewer_id", "INTEGER REFERENCES users(id)")):
                if name not in document_columns:
                    connection.execute(f"ALTER TABLE documents ADD COLUMN {name} {declaration}")
            verification_columns = {row["name"] for row in connection.execute("PRAGMA table_info(verification_records)")}
            for name, declaration in (("reviewer_id", "INTEGER REFERENCES users(id)"), ("evidence_url", "TEXT")):
                if name not in verification_columns:
                    connection.execute(f"ALTER TABLE verification_records ADD COLUMN {name} {declaration}")
        # The database can contain emails, password hashes, queries and audit
        # records; enforce owner-only access even under a permissive umask.
        descriptor = os.open(self.path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError("Database path must be a regular file")
            os.fchmod(descriptor, 0o600)
        finally:
            os.close(descriptor)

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
