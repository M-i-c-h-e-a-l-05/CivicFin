"""CivicFin API entry point. User uploads are always quarantined."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from backend.app.database.store import Database
from backend.app.retrieval.pdf_downloader import DownloadedPDF, MAX_DOWNLOAD_SIZE, PDF_SIGNATURE
from backend.app.retrieval.secure_storage import SecureDocumentStorage
from backend.app.retrieval.pipeline import retrieve_and_ingest
from backend.app.retrieval.safe_transport import SafeHTTPClient
from backend.app.security.auth import hash_password, issue_token, read_token, verify_password
from backend.app.verification.models import DocumentChannel, SourceRecord
from backend.app.verification.provenance import create_provenance_record
from backend.app.verification.verifier import verify_document
from backend.app.verification.source_registry import SourceRegistry


DATA_DIR = Path(os.getenv("CIVICFIN_DATA_DIR", "./data"))
DATABASE = Database(os.getenv("DATABASE_PATH", str(DATA_DIR / "civicfin.sqlite3")))
STORAGE = SecureDocumentStorage(os.getenv("DOCUMENT_STORAGE_PATH", str(DATA_DIR / "documents")))
def configured_registry() -> SourceRegistry:
    registry = SourceRegistry()
    raw_sources = os.getenv("CIVICFIN_SOURCES_JSON", "[]")
    try:
        sources = json.loads(raw_sources)
    except json.JSONDecodeError as exc:
        raise RuntimeError("CIVICFIN_SOURCES_JSON must be valid JSON") from exc
    if not isinstance(sources, list):
        raise RuntimeError("CIVICFIN_SOURCES_JSON must contain a list")
    for item in sources:
        registry.register(SourceRecord(**item))
    return registry


REGISTRY = configured_registry()
TOKEN_SECRET = os.getenv("JWT_SECRET_KEY", "")
if os.getenv("APP_ENV", "development").lower() == "production":
    if len(TOKEN_SECRET.encode()) < 32 or TOKEN_SECRET.startswith("replace-"):
        raise RuntimeError("Production requires JWT_SECRET_KEY with at least 32 bytes")
elif not TOKEN_SECRET:
    TOKEN_SECRET = secrets.token_urlsafe(48)
app = FastAPI(title="CivicFin", version="0.1.0")


class Credentials(BaseModel):
    email: str
    password: str = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip().lower()
        if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email address")
        return value


async def current_user(authorization: str | None = Header(default=None)) -> int:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required")
    user_id = read_token(authorization[7:], TOKEN_SECRET)
    if user_id is None:
        raise HTTPException(401, "Invalid or expired token")
    with DATABASE.connect() as db:
        exists = db.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone()
    if not exists:
        raise HTTPException(401, "Invalid or expired token")
    return user_id


@app.get("/health")
async def health() -> dict[str, str]:
    try:
        with DATABASE.connect() as db:
            db.execute("SELECT 1")
    except OSError as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ok"}


@app.post("/api/auth/register", status_code=201)
async def register(credentials: Credentials) -> dict[str, int]:
    email = str(credentials.email).lower()
    now = datetime.now(timezone.utc).isoformat()
    try:
        with DATABASE.connect() as db:
            cursor = db.execute("INSERT INTO users(email,password_hash,created_at) VALUES(?,?,?)", (email, hash_password(credentials.password), now))
            user_id = cursor.lastrowid
            db.execute("INSERT INTO audit_logs(actor_id,action,created_at) VALUES(?,?,?)", (user_id, "user.register", now))
    except Exception as exc:
        # SQLite's uniqueness constraint prevents account enumeration races.
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(409, "Account already exists") from exc
        raise
    return {"user_id": user_id}


@app.post("/api/auth/login")
async def login(credentials: Credentials) -> dict[str, str]:
    with DATABASE.connect() as db:
        row = db.execute("SELECT id,password_hash FROM users WHERE email=?", (str(credentials.email).lower(),)).fetchone()
    if row is None or not verify_password(credentials.password, row["password_hash"]):
        raise HTTPException(401, "Invalid email or password")
    return {"access_token": issue_token(row["id"], TOKEN_SECRET), "token_type": "bearer"}


@app.post("/api/documents/upload", status_code=201)
async def upload_document(request: Request, user_id: int = Depends(current_user)) -> dict:
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/pdf":
        raise HTTPException(415, "Upload must be a PDF")
    filename = request.headers.get("x-filename", "upload.pdf").replace("\\", "/").split("/")[-1]
    filename = re.sub(r"[^A-Za-z0-9._ -]", "_", filename)[:180]
    if not filename or filename in {".", ".."}:
        raise HTTPException(400, "Invalid filename")
    fd, temp_name = tempfile.mkstemp(prefix="civicfin-upload-", suffix=".pdf")
    digest = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(fd, "wb") as output:
            async for block in request.stream():
                size += len(block)
                if size > MAX_DOWNLOAD_SIZE:
                    raise HTTPException(413, "PDF exceeds 20 MB limit")
                output.write(block)
                digest.update(block)
        path = Path(temp_name)
        with path.open("rb") as source:
            if source.read(len(PDF_SIGNATURE)) != PDF_SIGNATURE:
                raise HTTPException(415, "File does not have a PDF signature")
        if size < len(PDF_SIGNATURE):
            raise HTTPException(415, "Invalid PDF")
        sha = digest.hexdigest()
        stored = STORAGE.store_quarantined(DownloadedPDF(path, size, sha))
        provenance = create_provenance_record(str(secrets.token_hex(16)), DocumentChannel.USER_UPLOAD, stored.path, filename)
        verification = verify_document(provenance, stored.path, REGISTRY)
        now = datetime.now(timezone.utc).isoformat()
        with DATABASE.connect() as db:
            db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", (provenance.document_id, user_id, filename, sha, size, verification.status.value, str(stored.path), now))
            db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "document.upload", provenance.document_id, now))
        return {"id": provenance.document_id, "filename": filename, "sha256": sha, "size": size, "status": verification.status.value, "reason": verification.reason}
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


@app.get("/api/documents")
async def list_documents(user_id: int = Depends(current_user)) -> list[dict]:
    with DATABASE.connect() as db:
        rows = db.execute("SELECT id,filename,sha256,size,status,created_at FROM documents WHERE owner_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/dashboard/stats")
async def dashboard_stats(user_id: int = Depends(current_user)) -> dict:
    with DATABASE.connect() as db:
        counts = db.execute("SELECT status,COUNT(*) AS count FROM documents WHERE owner_id=? GROUP BY status", (user_id,)).fetchall()
        totals = {row["status"]: row["count"] for row in counts}
        recent = db.execute("SELECT id,filename,status,created_at FROM documents WHERE owner_id=? ORDER BY created_at DESC LIMIT 5", (user_id,)).fetchall()
        query_count = db.execute("SELECT COUNT(*) FROM queries WHERE user_id=?", (user_id,)).fetchone()[0]
    return {"documents": sum(totals.values()), "by_status": totals, "queries": query_count, "active_sources": len(REGISTRY.list_sources()), "recent_documents": [dict(item) for item in recent]}


@app.get("/api/sources")
async def list_sources(user_id: int = Depends(current_user)) -> list[dict]:
    return [{"source_id": source.source_id, "publisher": source.publisher, "domains": list(source.domains), "jurisdiction": source.jurisdiction, "description": source.description} for source in REGISTRY.list_sources()]


class RetrievalRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


@app.post("/api/documents/retrieve", status_code=201)
async def retrieve_document(payload: RetrievalRequest, user_id: int = Depends(current_user)) -> dict:
    try:
        async with SafeHTTPClient(REGISTRY) as client:
            result = await retrieve_and_ingest(payload.url, client, REGISTRY, STORAGE)
    except Exception as exc:
        # Never expose network or parser exception details to callers.
        raise HTTPException(422, "Document retrieval or verification failed") from exc
    provenance = result.provenance
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", (provenance.document_id, user_id, provenance.original_filename, provenance.file_hash, result.stored_document.size, result.verification.status.value, str(result.stored_document.path), now))
        db.execute("INSERT INTO provenance(document_id,channel,source_id,source_url,received_at) VALUES(?,?,?,?,?)", (provenance.document_id, provenance.channel.value, provenance.source_id, provenance.original_url, provenance.received_at.isoformat()))
        db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at) VALUES(?,?,?,?)", (provenance.document_id, result.verification.status.value, result.verification.reason, result.verification.checked_at.isoformat()))
        if result.is_trusted:
            for chunk in result.chunks:
                db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", (chunk.chunk_id, provenance.document_id, chunk.chunk_index, chunk.text, chunk.start_page, chunk.end_page, json.dumps(chunk.page_numbers or []), chunk.verification_status))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "document.retrieve", provenance.document_id, now))
    return {"id": provenance.document_id, "status": result.verification.status.value, "reason": result.verification.reason, "source_id": provenance.source_id, "sha256": provenance.file_hash, "indexed": result.is_trusted, "chunk_count": len(result.chunks)}


@app.get("/api/documents/{document_id}")
async def get_document(document_id: str, user_id: int = Depends(current_user)) -> dict:
    with DATABASE.connect() as db:
        row = db.execute("SELECT d.id,d.filename,d.sha256,d.size,d.status,d.created_at,p.channel,p.source_id,p.source_url FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.id=? AND d.owner_id=?", (document_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Document not found")
    result = dict(row)
    with DATABASE.connect() as db:
        result["verification_history"] = [dict(item) for item in db.execute("SELECT status,reason,checked_at FROM verification_records WHERE document_id=? ORDER BY id", (document_id,)).fetchall()]
    return result


@app.get("/api/search")
async def search_documents(q: str, user_id: int = Depends(current_user), limit: int = 20) -> list[dict]:
    return await _search(q, user_id, limit)


async def _search(q: str, user_id: int, limit: int) -> list[dict]:
    query = " ".join(q.split())
    if not query or len(query) > 300 or limit < 1 or limit > 50:
        raise HTTPException(422, "Invalid query or result limit")
    terms = re.findall(r"[\w-]+", query.lower())
    if not terms:
        return []
    # SQL is parameterized; all terms must match, and only verified chunks
    # from verified documents are eligible for retrieval.
    where = " AND ".join("LOWER(c.text) LIKE ?" for _ in terms)
    params = [f"%{term}%" for term in terms]
    params.extend([user_id, limit])
    with DATABASE.connect() as db:
        rows = db.execute(f"SELECT c.id,c.document_id,d.filename,c.text,c.start_page,c.end_page,c.page_numbers FROM document_chunks c JOIN documents d ON d.id=c.document_id WHERE {where} AND c.verification_status='verified' AND d.status='verified' AND d.owner_id=? ORDER BY c.document_id,c.chunk_index LIMIT ?", params).fetchall()
    return [dict(row) for row in rows]


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


@app.post("/api/assistant/ask")
async def ask(question: Question, user_id: int = Depends(current_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        cursor = db.execute("INSERT INTO queries(user_id,question,created_at) VALUES(?,?,?)", (user_id, question.question, now))
        query_id = cursor.lastrowid
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "assistant.query", str(query_id), now))
    evidence = await _search(question.question, user_id, 8)
    if not evidence:
        return {"answer": "I don’t have enough verified evidence in your available documents to answer this question.", "sufficient_evidence": False, "conflict_detected": False, "citations": []}
    # Current assistant behavior is extractive: it presents retrieved source
    # passages directly instead of allowing a model to invent a synthesis.
    citations = [{"document_id": item["document_id"], "document": item["filename"], "start_page": item["start_page"], "end_page": item["end_page"], "pages": json.loads(item["page_numbers"]), "chunk_id": item["id"]} for item in evidence]
    return {"answer": "Verified source passages relevant to your question are listed below. Review the cited pages for context.", "sufficient_evidence": True, "conflict_detected": False, "evidence": [item["text"] for item in evidence], "citations": citations}
