"""Persistent, user-isolated FAISS indexes for verified document chunks."""
from __future__ import annotations

import hashlib
import os
import stat
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.database.store import Database


class VectorIndexError(RuntimeError):
    """Raised when embeddings or the persistent vector index cannot be used."""


class VerifiedVectorIndex:
    def __init__(self, database: Database, index_dir: str | Path, model_name: str, model: Any = None, model_revision: str | None = None):
        if not model_name or len(model_name) > 200:
            raise ValueError("Invalid embedding model name")
        self.database = database
        self.index_dir = Path(index_dir).expanduser().absolute()
        self.model_name = model_name
        self.model_revision = model_revision
        self.model_key = f"{model_name}@{model_revision}" if model_revision else model_name
        if self.index_dir.is_symlink():
            raise VectorIndexError("Vector index directory cannot be a symlink")
        self.index_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.index_dir, 0o700)
        self._model: Any = model
        self._faiss: Any = None
        self._lock = threading.RLock()

    def _load_libraries(self) -> None:
        if self._faiss is not None:
            return
        try:
            import faiss
        except ImportError as exc:
            raise VectorIndexError("Install faiss-cpu to enable semantic search") from exc
        self._faiss = faiss
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name, revision=self.model_revision)
            except (ImportError, OSError, RuntimeError, ValueError) as exc:
                raise VectorIndexError("Embedding model could not be loaded; verify model configuration and network access") from exc

    @staticmethod
    def _vector_id(user_id: int, chunk_id: str) -> int:
        digest = hashlib.sha256(f"{user_id}:{chunk_id}".encode()).digest()
        return int.from_bytes(digest[:8], "big") & ((1 << 63) - 1)

    def _path(self, user_id: int) -> Path:
        if not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("Invalid user id")
        return self.index_dir / f"user_{user_id}.faiss"

    def _eligible_chunks(self, user_id: int) -> list[dict]:
        now = datetime.now(timezone.utc).isoformat()
        with self.database.connect() as db:
            rows = db.execute(
                "SELECT c.id,c.text FROM document_chunks c JOIN documents d ON d.id=c.document_id "
                "WHERE d.owner_id=? AND d.status='verified' AND c.verification_status='verified' "
                "AND (d.expires_at IS NULL OR d.expires_at>?) ORDER BY c.document_id,c.chunk_index",
                (user_id, now),
            ).fetchall()
        return [dict(row) for row in rows]

    def _mapping(self, user_id: int) -> list[dict]:
        with self.database.connect() as db:
            rows = db.execute("SELECT vector_id,chunk_id,model_name FROM embedding_maps WHERE user_id=? ORDER BY vector_id", (user_id,)).fetchall()
        return [dict(row) for row in rows]

    def rebuild(self, user_id: int) -> int:
        with self._lock:
            self._load_libraries()
            chunks = self._eligible_chunks(user_id)
            ids = [self._vector_id(user_id, chunk["id"]) for chunk in chunks]
            if len(set(ids)) != len(ids):
                raise VectorIndexError("Deterministic vector identifier collision")
            if chunks:
                try:
                    vectors = self._model.encode(
                        [chunk["text"] for chunk in chunks],
                        convert_to_numpy=True,
                        normalize_embeddings=True,
                        show_progress_bar=False,
                    )
                    vectors = np.asarray(vectors, dtype=np.float32)
                    if vectors.ndim != 2 or vectors.shape[0] != len(chunks) or not np.isfinite(vectors).all():
                        raise VectorIndexError("Embedding model returned invalid vectors")
                    dimension = int(vectors.shape[1])
                    index = self._faiss.IndexIDMap2(self._faiss.IndexFlatIP(dimension))
                    index.add_with_ids(vectors, np.asarray(ids, dtype=np.int64))
                except VectorIndexError:
                    raise
                except Exception as exc:
                    raise VectorIndexError("Unable to generate or index document embeddings") from exc
            else:
                dimension = int(self._model.get_sentence_embedding_dimension())
                index = self._faiss.IndexIDMap2(self._faiss.IndexFlatIP(dimension))

            path = self._path(user_id)
            fd, temp_name = tempfile.mkstemp(prefix=f".user_{user_id}_", suffix=".tmp", dir=self.index_dir)
            os.close(fd)
            try:
                self._faiss.write_index(index, temp_name)
                os.chmod(temp_name, 0o600)
                with open(temp_name, "rb") as saved:
                    os.fsync(saved.fileno())
                os.replace(temp_name, path)
                directory_fd = os.open(self.index_dir, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            finally:
                try:
                    os.unlink(temp_name)
                except FileNotFoundError:
                    pass

            now = datetime.now(timezone.utc).isoformat()
            with self.database.connect() as db:
                db.execute("DELETE FROM embedding_maps WHERE user_id=?", (user_id,))
                db.executemany(
                    "INSERT INTO embedding_maps(user_id,vector_id,chunk_id,model_name,indexed_at) VALUES(?,?,?,?,?)",
                    [(user_id, vector_id, chunk["id"], self.model_key, now) for vector_id, chunk in zip(ids, chunks, strict=True)],
                )
                db.execute(
                    "INSERT INTO vector_index_metadata(user_id,model_name,dimension,vector_count,updated_at) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(user_id) DO UPDATE SET model_name=excluded.model_name,dimension=excluded.dimension,vector_count=excluded.vector_count,updated_at=excluded.updated_at",
                    (user_id, self.model_key, dimension, len(chunks), now),
                )
            return len(chunks)

    def index_user(self, user_id: int) -> int:
        """Incrementally add newly eligible chunks; rebuild if metadata is stale."""
        with self._lock:
            self._load_libraries()
            expected = self._eligible_chunks(user_id)
            expected_by_id = {chunk["id"]: chunk for chunk in expected}
            mappings = self._mapping(user_id)
            mapped_ids = {row["chunk_id"] for row in mappings}
            path = self._path(user_id)
            with self.database.connect() as db:
                metadata = db.execute("SELECT model_name,dimension,vector_count FROM vector_index_metadata WHERE user_id=?", (user_id,)).fetchone()
            index = None
            if path.is_file() and not path.is_symlink() and metadata is not None and metadata["model_name"] == self.model_key and metadata["vector_count"] == len(mappings) and all(row["model_name"] == self.model_key for row in mappings):
                try:
                    index = self._faiss.read_index(str(path))
                    if index.ntotal != len(mappings) or index.d != metadata["dimension"]:
                        index = None
                except Exception:
                    index = None
            if mapped_ids - set(expected_by_id):
                index = None
            if index is None:
                return self.rebuild(user_id)
            missing = [chunk for chunk in expected if chunk["id"] not in mapped_ids]
            if not missing:
                return len(expected)
            new_ids = [self._vector_id(user_id, chunk["id"]) for chunk in missing]
            if len(set(new_ids)) != len(new_ids) or set(new_ids).intersection(row["vector_id"] for row in mappings):
                raise VectorIndexError("Deterministic vector identifier collision")
            try:
                vectors = np.asarray(self._model.encode([chunk["text"] for chunk in missing], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
                if vectors.shape != (len(missing), index.d) or not np.isfinite(vectors).all():
                    raise VectorIndexError("Embedding model returned invalid vectors")
                index.add_with_ids(vectors, np.asarray(new_ids, dtype=np.int64))
            except VectorIndexError:
                raise
            except Exception as exc:
                raise VectorIndexError("Unable to incrementally embed verified chunks") from exc
            fd, temp_name = tempfile.mkstemp(prefix=f".user_{user_id}_", suffix=".tmp", dir=self.index_dir)
            os.close(fd)
            try:
                self._faiss.write_index(index, temp_name)
                os.chmod(temp_name, 0o600)
                with open(temp_name, "rb") as saved:
                    os.fsync(saved.fileno())
                os.replace(temp_name, path)
                now = datetime.now(timezone.utc).isoformat()
                with self.database.connect() as db:
                    db.executemany("INSERT INTO embedding_maps(user_id,vector_id,chunk_id,model_name,indexed_at) VALUES(?,?,?,?,?)", [(user_id, vector_id, chunk["id"], self.model_key, now) for vector_id, chunk in zip(new_ids, missing, strict=True)])
                    db.execute("UPDATE vector_index_metadata SET vector_count=?,updated_at=? WHERE user_id=?", (index.ntotal, now, user_id))
            finally:
                try:
                    os.unlink(temp_name)
                except FileNotFoundError:
                    pass
            return len(expected)

    def _load_or_rebuild(self, user_id: int):
        self.index_user(user_id)
        self._load_libraries()
        expected = self._eligible_chunks(user_id)
        mappings = self._mapping(user_id)
        path = self._path(user_id)
        metadata = None
        with self.database.connect() as db:
            metadata = db.execute("SELECT model_name,dimension,vector_count FROM vector_index_metadata WHERE user_id=?", (user_id,)).fetchone()
        valid = (
            path.is_file() and not path.is_symlink() and metadata is not None
            and metadata["model_name"] == self.model_key
            and metadata["vector_count"] == len(expected) == len(mappings)
            and {row["chunk_id"] for row in mappings} == {row["id"] for row in expected}
            and all(row["model_name"] == self.model_key for row in mappings)
        )
        if valid:
            try:
                index = self._faiss.read_index(str(path))
                valid = index.ntotal == len(expected) and index.d == metadata["dimension"]
            except Exception:
                valid = False
        if not valid:
            self.rebuild(user_id)
            index = self._faiss.read_index(str(path))
            mappings = self._mapping(user_id)
        return index, mappings

    def search(self, user_id: int, query: str, limit: int = 8) -> list[dict]:
        if not query.strip() or len(query) > 1000 or limit < 1 or limit > 50:
            raise ValueError("Invalid semantic search query or limit")
        with self._lock:
            index, mappings = self._load_or_rebuild(user_id)
            if index.ntotal == 0:
                return []
            try:
                vector = np.asarray(self._model.encode([query], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
                if vector.shape != (1, index.d) or not np.isfinite(vector).all():
                    raise VectorIndexError("Query embedding does not match the index")
                scores, vector_ids = index.search(vector, min(index.ntotal, max(limit * 10, limit)))
            except VectorIndexError:
                raise
            except Exception as exc:
                raise VectorIndexError("Unable to search the semantic index") from exc
        ids = [int(value) for value in vector_ids[0] if value >= 0]
        if not ids:
            return []
        id_map = {row["vector_id"]: row["chunk_id"] for row in mappings}
        chunk_ids = [id_map[value] for value in ids if value in id_map]
        if not chunk_ids:
            return []
        placeholders = ",".join("?" for _ in chunk_ids)
        now = datetime.now(timezone.utc).isoformat()
        with self.database.connect() as db:
            rows = db.execute(
                f"SELECT c.id,c.document_id,d.filename,d.status AS document_status,c.verification_status AS chunk_status,d.expires_at,p.source_id,p.source_url,c.text,c.start_page,c.end_page,c.page_numbers "
                f"FROM document_chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN provenance p ON p.document_id=d.id "
                f"WHERE c.id IN ({placeholders}) AND d.owner_id=? AND d.status='verified' "
                "AND c.verification_status='verified' AND (d.expires_at IS NULL OR d.expires_at>?)",
                (*chunk_ids, user_id, now),
            ).fetchall()
        records = {row["id"]: dict(row) for row in rows}
        # Repeated retrievals can create separate document records for the
        # same content. Do not let duplicate passages crowd out distinct
        # evidence in the top-k results.
        results = []
        seen_passages: set[str] = set()
        for chunk_id in chunk_ids:
            record = records.get(chunk_id)
            if record is None:
                continue
            normalized_text = " ".join(record["text"].casefold().split())
            passage_key = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()
            if passage_key in seen_passages:
                continue
            seen_passages.add(passage_key)
            results.append(record)
            if len(results) >= limit:
                break
        return results
