"""CivicFin API entry point. User uploads are always quarantined."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from backend.app.database.store import Database
from backend.app.retrieval.pdf_downloader import DownloadedPDF, MAX_DOWNLOAD_SIZE, PDF_SIGNATURE, download_pdf
from backend.app.retrieval.secure_storage import SecureDocumentStorage, SecureStorageError
from backend.app.retrieval.pipeline import RetrievalPipelineError, retrieve_and_ingest
from backend.app.retrieval.safe_transport import SafeHTTPClient, SafeTransportError
from backend.app.security.auth import create_session, hash_password, hash_session_token, verify_csrf_session, verify_password
from backend.app.security.rate_limit import LoginRateLimiter
from backend.app.verification.models import DocumentChannel, SourceRecord
from backend.app.verification.provenance import ProvenanceRecord, calculate_file_hash, create_provenance_record
from backend.app.verification.verifier import verify_document
from backend.app.verification.source_registry import SourceRegistry
from backend.app.verification.models import VerificationStatus
from backend.app.retrieval.url_validator import validate_source_url
from backend.app.ingestion.pdf_extractor import PDFExtractionError, extract_pdf
from backend.app.ingestion.chunker import chunk_document
from backend.app.rag.vector_index import VerifiedVectorIndex, VectorIndexError
from backend.app.rag.provider import LLMProviderError, OpenAICompatibleProvider
from backend.app.rag.evidence import build_citations, detect_conflicts, evidence_is_sufficient, salary_question_clarification, validate_generated_claims
import hmac
from urllib.parse import quote


DATA_DIR = Path(os.getenv("CIVICFIN_DATA_DIR", "./data"))
DATABASE = Database(os.getenv("DATABASE_PATH", str(DATA_DIR / "civicfin.sqlite3")))
STORAGE = SecureDocumentStorage(os.getenv("DOCUMENT_STORAGE_PATH", str(DATA_DIR / "documents")))
VECTOR_INDEX = VerifiedVectorIndex(DATABASE, os.getenv("FAISS_INDEX_DIR", str(DATA_DIR / "indexes")), os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"), model_revision=os.getenv("EMBEDDING_MODEL_REVISION", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"))
def configured_answer_provider():
    endpoint = os.getenv("LLM_BASE_URL")
    api_key = os.getenv("LLM_API_KEY")
    model = os.getenv("LLM_MODEL")
    if not any((endpoint, api_key, model)):
        return None
    if not all((endpoint, api_key, model)):
        raise RuntimeError("LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL must be configured together")
    return OpenAICompatibleProvider(endpoint, api_key, model)


ANSWER_PROVIDER = configured_answer_provider()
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
app = FastAPI(title="CivicFin", version="0.1.0")
logger = logging.getLogger("civicfin.retrieval")
LOGIN_LIMITER = LoginRateLimiter()
COOKIE_SECURE = os.getenv("APP_ENV", "development").lower() == "production"
DUMMY_PASSWORD_HASH = hash_password("unusable-civicfin-dummy-password")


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


async def current_user(request: Request) -> int:
    token = request.cookies.get("civicfin_session")
    if not token:
        raise HTTPException(401, "Authentication required")
    token_hash = hash_session_token(token)
    session = None
    with DATABASE.connect() as db:
        session = db.execute("SELECT user_id,csrf_hash,expires_at,revoked_at FROM sessions WHERE token_hash=?", (token_hash,)).fetchone()
    now = datetime.now(timezone.utc)
    if session is None or session["revoked_at"] is not None or datetime.fromisoformat(session["expires_at"]) <= now:
        raise HTTPException(401, "Invalid or expired token")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf_cookie = request.cookies.get("civicfin_csrf")
        csrf_header = request.headers.get("x-csrf-token")
        if not verify_csrf_session(csrf_cookie, csrf_header, session["csrf_hash"]):
            raise HTTPException(403, "CSRF validation failed")
    user_id = session["user_id"]
    return user_id


async def require_role(role: str, user_id: int = Depends(current_user)) -> int:
    with DATABASE.connect() as db:
        row = db.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None or row["role"] not in ({"admin", "reviewer"} if role == "reviewer" else {role}):
        raise HTTPException(403, "Insufficient permissions")
    return user_id


async def admin_user(user_id: int = Depends(current_user)) -> int:
    return await require_role("admin", user_id)


async def reviewer_user(user_id: int = Depends(current_user)) -> int:
    return await require_role("reviewer", user_id)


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
    except sqlite3.IntegrityError as exc:
        # SQLite's uniqueness constraint prevents account enumeration races.
        if "UNIQUE constraint failed: users.email" in str(exc):
            raise HTTPException(409, "Account already exists") from exc
        raise
    return {"user_id": user_id}


@app.post("/api/auth/login")
async def login(credentials: Credentials, request: Request, response: Response) -> dict[str, object]:
    client_ip = request.client.host if request.client else "unknown"
    if not LOGIN_LIMITER.allow(client_ip):
        raise HTTPException(429, "Too many login attempts; try again later")
    with DATABASE.connect() as db:
        row = db.execute("SELECT id,password_hash,role FROM users WHERE email=?", (str(credentials.email).lower(),)).fetchone()
    valid = verify_password(credentials.password, row["password_hash"] if row else DUMMY_PASSWORD_HASH)
    if row is None or not valid:
        raise HTTPException(401, "Invalid email or password")
    if row["password_hash"].startswith("scrypt$"):
        with DATABASE.connect() as db:
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(credentials.password), row["id"]))
    LOGIN_LIMITER.reset(client_ip)
    token, csrf, token_hash, csrf_hash, expires = create_session()
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        db.execute("INSERT INTO sessions(user_id,token_hash,csrf_hash,created_at,expires_at) VALUES(?,?,?,?,?)", (row["id"], token_hash, csrf_hash, now, expires.isoformat()))
        db.execute("INSERT INTO audit_logs(actor_id,action,created_at) VALUES(?,?,?)", (row["id"], "user.login", now))
    response.set_cookie("civicfin_session", token, httponly=True, secure=COOKIE_SECURE, samesite="lax", max_age=1800, path="/")
    response.set_cookie("civicfin_csrf", csrf, httponly=False, secure=COOKIE_SECURE, samesite="lax", max_age=1800, path="/")
    return {"user_id": row["id"], "role": row["role"], "expires_at": expires.isoformat()}


@app.post("/api/auth/refresh")
async def refresh_session(request: Request, response: Response, user_id: int = Depends(current_user)) -> dict[str, str]:
    old_token = request.cookies.get("civicfin_session")
    if not old_token:
        raise HTTPException(401, "Authentication required")
    token, csrf, token_hash, csrf_hash, expires = create_session()
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        db.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL", (now, hash_session_token(old_token)))
        db.execute("INSERT INTO sessions(user_id,token_hash,csrf_hash,created_at,expires_at) VALUES(?,?,?,?,?)", (user_id, token_hash, csrf_hash, now, expires.isoformat()))
        db.execute("INSERT INTO audit_logs(actor_id,action,created_at) VALUES(?,?,?)", (user_id, "user.session_refresh", now))
    response.set_cookie("civicfin_session", token, httponly=True, secure=COOKIE_SECURE, samesite="lax", max_age=1800, path="/")
    response.set_cookie("civicfin_csrf", csrf, httponly=False, secure=COOKIE_SECURE, samesite="lax", max_age=1800, path="/")
    return {"expires_at": expires.isoformat()}


@app.post("/api/auth/logout", status_code=204)
async def logout(request: Request, response: Response, user_id: int = Depends(current_user)) -> Response:
    token = request.cookies.get("civicfin_session")
    if token:
        with DATABASE.connect() as db:
            db.execute("UPDATE sessions SET revoked_at=? WHERE token_hash=? AND user_id=? AND revoked_at IS NULL", (datetime.now(timezone.utc).isoformat(), hash_session_token(token), user_id))
            db.execute("INSERT INTO audit_logs(actor_id,action,created_at) VALUES(?,?,?)", (user_id, "user.logout", datetime.now(timezone.utc).isoformat()))
    response.delete_cookie("civicfin_session", path="/", secure=COOKIE_SECURE, httponly=True, samesite="lax")
    response.delete_cookie("civicfin_csrf", path="/", secure=COOKIE_SECURE, httponly=False, samesite="lax")
    response.status_code = 204
    return response


@app.get("/api/users/me")
async def user_profile(user_id: int = Depends(current_user)) -> dict:
    with DATABASE.connect() as db:
        row = db.execute("SELECT id,email,role,created_at FROM users WHERE id=?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(401, "Authentication required")
    return dict(row)


@app.get("/api/admin/audit-logs")
async def audit_logs(user_id: int = Depends(admin_user), limit: int = 100) -> list[dict]:
    if limit < 1 or limit > 500:
        raise HTTPException(422, "Invalid result limit")
    with DATABASE.connect() as db:
        rows = db.execute("SELECT id,actor_id,action,object_id,created_at FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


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
            db.execute("INSERT INTO provenance(document_id,channel,received_at) VALUES(?,?,?)", (provenance.document_id, provenance.channel.value, provenance.received_at.isoformat()))
            db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at) VALUES(?,?,?,?)", (provenance.document_id, verification.status.value, verification.reason, verification.checked_at.isoformat()))
            db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "document.upload", provenance.document_id, now))
        return {"id": provenance.document_id, "filename": filename, "sha256": sha, "size": size, "status": verification.status.value, "reason": verification.reason}
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


@app.get("/api/documents")
async def list_documents(user_id: int = Depends(current_user)) -> list[dict]:
    expire_due_documents()
    with DATABASE.connect() as db:
        rows = db.execute("SELECT id,filename,sha256,size,status,created_at FROM documents WHERE owner_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return [dict(row) for row in rows]


def expire_due_documents() -> None:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        due = db.execute("SELECT id FROM documents WHERE status='verified' AND expires_at IS NOT NULL AND expires_at<=?", (now,)).fetchall()
        for row in due:
            db.execute("UPDATE documents SET status='expired' WHERE id=? AND status='verified'", (row["id"],))
            db.execute("UPDATE document_chunks SET verification_status='expired' WHERE document_id=?", (row["id"],))
            db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at) VALUES(?,?,?,?)", (row["id"], "expired", "Document validity period elapsed.", now))
            db.execute("INSERT INTO audit_logs(action,object_id,created_at) VALUES(?,?,?)", ("document.expire", row["id"], now))


@app.get("/api/admin/verification/pending")
async def pending_verification(reviewer_id: int = Depends(reviewer_user)) -> list[dict]:
    with DATABASE.connect() as db:
        rows = db.execute("SELECT d.id,d.owner_id,d.filename,d.sha256,d.size,d.created_at,p.channel FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.status='quarantined' ORDER BY d.created_at", ()).fetchall()
    return [dict(row) for row in rows]


class ReviewDecision(BaseModel):
    reason: str = Field(min_length=8, max_length=1000)
    source_url: str = Field(min_length=1, max_length=2048)
    expires_at: datetime | None = None


def _delete_blob_if_unreferenced(document_id: str, digest: str, path: Path, quarantine: bool) -> bool:
    """Delete one content-addressed blob only when no other row points to it."""
    with DATABASE.connect() as db:
        references = db.execute("SELECT COUNT(*) FROM documents WHERE storage_path=? AND id<>?", (str(path), document_id)).fetchone()[0]
    if references:
        return False
    STORAGE.delete(digest, quarantine=quarantine)
    return True


def _rollback_document_approval(row: sqlite3.Row, document_id: str, reviewer_id: int, reason: str, approved_at: str, now: str) -> None:
    """Restore quarantine eligibility and invalidate any partial vector mapping."""
    with DATABASE.connect() as db:
        updated = db.execute("UPDATE documents SET status='quarantined',storage_path=?,expires_at=?,reviewed_at=NULL,reviewer_id=NULL WHERE id=? AND status='verified' AND reviewer_id=?", (row["storage_path"], row["expires_at"], document_id, reviewer_id))
        if updated.rowcount != 1:
            raise RuntimeError("Approval state changed before rollback could be applied")
        db.execute("UPDATE document_chunks SET verification_status='quarantined' WHERE document_id=?", (document_id,))
        db.execute("DELETE FROM embedding_maps WHERE chunk_id IN (SELECT id FROM document_chunks WHERE document_id=?)", (document_id,))
        db.execute("UPDATE provenance SET channel=?,source_id=?,source_url=? WHERE document_id=?", (row["channel"], row["source_id"], row["source_url"], document_id))
        db.execute("DELETE FROM document_reviews WHERE document_id=? AND reviewer_id=? AND decision='approved' AND created_at=?", (document_id, reviewer_id, approved_at))
        db.execute("DELETE FROM verification_records WHERE document_id=? AND reviewer_id=? AND status='verified' AND checked_at=?", (document_id, reviewer_id, approved_at))
        db.execute("INSERT INTO document_reviews(document_id,reviewer_id,decision,reason,evidence_url,created_at) VALUES(?,?,?,?,?,?)", (document_id, reviewer_id, "promotion_failed", reason[:1000], row["source_url"], now))
        db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at,reviewer_id,evidence_url) VALUES(?,?,?,?,?,?)", (document_id, "quarantined", reason[:1000], now, reviewer_id, row["source_url"]))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.approval_rollback", document_id, now))


@app.post("/api/admin/documents/{document_id}/approve")
async def approve_document(document_id: str, decision: ReviewDecision, request: Request, reviewer_id: int = Depends(reviewer_user)) -> dict:
    with DATABASE.connect() as db:
        row = db.execute("SELECT d.*,p.channel,p.source_id,p.source_url FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.id=?", (document_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Document not found")
    if row["owner_id"] == reviewer_id:
        raise HTTPException(403, "Reviewers cannot approve their own documents")
    if row["status"] != VerificationStatus.QUARANTINED.value or row["channel"] != DocumentChannel.USER_UPLOAD.value:
        raise HTTPException(409, "Only quarantined user uploads can be reviewed here")
    expires_at = decision.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None or expires_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "Expiry must be a future timezone-aware timestamp")
        expires_at = expires_at.astimezone(timezone.utc)
    else:
        # Require periodic revalidation by default; reviewers can choose a
        # shorter explicit validity period for time-sensitive guidance.
        expires_at = datetime.now(timezone.utc) + timedelta(days=180)
    downloaded = None
    trusted = None
    database_promoted = False
    keep_trusted_on_failure = False
    cleanup_pending = False
    response_payload = None
    try:
        source = validate_source_url(decision.source_url, REGISTRY)
        async with SafeHTTPClient(REGISTRY) as client:
            downloaded = await download_pdf(client, decision.source_url)
        actual_hash = calculate_file_hash(downloaded.path)
        if not hmac.compare_digest(actual_hash, row["sha256"]):
            raise HTTPException(422, "Official source document does not match the quarantined upload")
        official_provenance = ProvenanceRecord(document_id=document_id, channel=DocumentChannel.OFFICIAL_RETRIEVAL, original_filename=row["filename"], file_hash=actual_hash, received_at=datetime.now(timezone.utc), source_id=source.source_id, original_url=decision.source_url, final_url=decision.source_url)
        result = verify_document(official_provenance, downloaded.path, REGISTRY)
        if result.status != VerificationStatus.VERIFIED:
            raise HTTPException(422, "Independent source verification failed")

        # Parse and validate the independently retrieved bytes before trusted
        # storage or any database/index promotion occurs.
        extracted = extract_pdf(downloaded.path)
        if extracted.file_hash != actual_hash or extracted.total_pages != len(extracted.pages) or not extracted.pages:
            raise HTTPException(422, "Official PDF extraction did not match the verified document")
        extracted.document_id = document_id
        chunks = chunk_document(extracted)
        if not chunks or any(not chunk.page_numbers or min(chunk.page_numbers) < 1 or max(chunk.page_numbers) > extracted.total_pages for chunk in chunks):
            raise HTTPException(422, "Official PDF did not produce valid page-grounded text")
        for chunk in chunks:
            chunk.verification_status = VerificationStatus.VERIFIED.value

        trusted = STORAGE.store(downloaded)
        if not hmac.compare_digest(calculate_file_hash(trusted.path), actual_hash):
            raise HTTPException(422, "Trusted document failed post-storage integrity validation")
        try:
            downloaded.path.unlink()
            downloaded = None
        except FileNotFoundError:
            downloaded = None
        except OSError:
            cleanup_pending = True
            with DATABASE.connect() as db:
                db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.download_cleanup_pending", document_id, datetime.now(timezone.utc).isoformat()))
        now = datetime.now(timezone.utc).isoformat()
        with DATABASE.connect() as db:
            updated = db.execute("UPDATE documents SET status='verified',storage_path=?,reviewed_at=?,reviewer_id=?,expires_at=? WHERE id=? AND status='quarantined'", (str(trusted.path), now, reviewer_id, expires_at.isoformat() if expires_at else None, document_id))
            if updated.rowcount != 1:
                raise HTTPException(409, "Document status changed during review")
            db.execute("UPDATE provenance SET channel=?,source_id=?,source_url=? WHERE document_id=?", (DocumentChannel.OFFICIAL_RETRIEVAL.value, source.source_id, official_provenance.original_url, document_id))
            db.execute("INSERT INTO document_reviews(document_id,reviewer_id,decision,reason,evidence_url,created_at) VALUES(?,?,?,?,?,?)", (document_id, reviewer_id, "approved", decision.reason, official_provenance.original_url, now))
            db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at,reviewer_id,evidence_url) VALUES(?,?,?,?,?,?)", (document_id, "verified", decision.reason, now, reviewer_id, official_provenance.original_url))
            for chunk in chunks:
                inserted = db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET text=excluded.text,start_page=excluded.start_page,end_page=excluded.end_page,page_numbers=excluded.page_numbers,verification_status='verified' WHERE document_chunks.document_id=excluded.document_id", (chunk.chunk_id, document_id, chunk.chunk_index, chunk.text, chunk.start_page, chunk.end_page, json.dumps(chunk.page_numbers), "verified"))
                if inserted.rowcount != 1:
                    raise sqlite3.IntegrityError("Document chunk identifier collision")
            db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.approve", document_id, now))
        database_promoted = True
        try:
            VECTOR_INDEX.index_user(row["owner_id"])
        except Exception as exc:
            rollback_at = datetime.now(timezone.utc).isoformat()
            try:
                _rollback_document_approval(row, document_id, reviewer_id, "Approval was reverted because trusted indexing failed.", now, rollback_at)
                database_promoted = False
                try:
                    VECTOR_INDEX.rebuild(row["owner_id"])
                except Exception as rebuild_error:
                    with DATABASE.connect() as db:
                        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.index_cleanup_failed", document_id, datetime.now(timezone.utc).isoformat()))
                    raise HTTPException(503, "Index cleanup failed after approval rollback; retrieval remains unavailable until rebuild") from rebuild_error
            except HTTPException:
                raise
            except Exception as rollback_error:
                keep_trusted_on_failure = True
                raise HTTPException(503, "Indexing failed and approval rollback could not be confirmed") from rollback_error
            raise HTTPException(503, "Document approval was rolled back because indexing failed") from exc

        try:
            _delete_blob_if_unreferenced(document_id, row["sha256"], STORAGE.quarantine_root / row["sha256"][:2] / f"{row['sha256']}.pdf", quarantine=True)
        except (OSError, SecureStorageError):
            cleanup_pending = True
            with DATABASE.connect() as db:
                db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.quarantine_cleanup_pending", document_id, datetime.now(timezone.utc).isoformat()))
        response_payload = {"id": document_id, "status": "verified", "source_id": source.source_id, "sha256": actual_hash, "chunk_count": len(chunks), "indexed": True, "cleanup_pending": cleanup_pending, "reviewer_id": reviewer_id}
        return response_payload
    except HTTPException:
        raise
    except (OSError, ValueError, PDFExtractionError, RetrievalPipelineError, SafeTransportError, SecureStorageError, sqlite3.Error) as exc:
        raise HTTPException(422, "Unable to verify document against an approved official source") from exc
    finally:
        if downloaded is not None:
            try:
                downloaded.path.unlink(missing_ok=True)
            except OSError:
                cleanup_pending = True
                if response_payload is not None:
                    response_payload["cleanup_pending"] = True
                with DATABASE.connect() as db:
                    db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.download_cleanup_pending", document_id, datetime.now(timezone.utc).isoformat()))
        if trusted is not None and not database_promoted and not keep_trusted_on_failure:
            try:
                _delete_blob_if_unreferenced(document_id, trusted.sha256, trusted.path, quarantine=False)
            except FileNotFoundError:
                pass
            except (OSError, SecureStorageError, sqlite3.Error) as cleanup_error:
                with DATABASE.connect() as db:
                    db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.trusted_cleanup_failed", document_id, datetime.now(timezone.utc).isoformat()))
                raise HTTPException(500, "Promotion failed and trusted-file cleanup could not be confirmed") from cleanup_error


class Rejection(BaseModel):
    reason: str = Field(min_length=8, max_length=1000)


@app.post("/api/admin/documents/{document_id}/reject")
async def reject_document(document_id: str, decision: Rejection, reviewer_id: int = Depends(reviewer_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        row = db.execute("SELECT owner_id,status FROM documents WHERE id=?", (document_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found")
        if row["owner_id"] == reviewer_id:
            raise HTTPException(403, "Reviewers cannot review their own documents")
        if row["status"] != "quarantined":
            raise HTTPException(409, "Only quarantined documents can be rejected")
        db.execute("UPDATE documents SET status='rejected',reviewed_at=?,reviewer_id=? WHERE id=?", (now, reviewer_id, document_id))
        db.execute("INSERT INTO document_reviews(document_id,reviewer_id,decision,reason,created_at) VALUES(?,?,?,?,?)", (document_id, reviewer_id, "rejected", decision.reason, now))
        db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at,reviewer_id) VALUES(?,?,?,?,?)", (document_id, "rejected", decision.reason, now, reviewer_id))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.reject", document_id, now))
    return {"id": document_id, "status": "rejected", "reason": decision.reason}


@app.post("/api/admin/documents/{document_id}/revoke")
async def revoke_document(document_id: str, decision: Rejection, reviewer_id: int = Depends(reviewer_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        row = db.execute("SELECT status FROM documents WHERE id=?", (document_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found")
        if row["status"] != "verified":
            raise HTTPException(409, "Only verified documents can be revoked")
        db.execute("UPDATE documents SET status='revoked',reviewed_at=?,reviewer_id=? WHERE id=?", (now, reviewer_id, document_id))
        db.execute("UPDATE document_chunks SET verification_status='revoked' WHERE document_id=?", (document_id,))
        db.execute("INSERT INTO document_reviews(document_id,reviewer_id,decision,reason,created_at) VALUES(?,?,?,?,?)", (document_id, reviewer_id, "revoked", decision.reason, now))
        db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at,reviewer_id) VALUES(?,?,?,?,?)", (document_id, "revoked", decision.reason, now, reviewer_id))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (reviewer_id, "document.revoke", document_id, now))
    return {"id": document_id, "status": "revoked", "reason": decision.reason}


@app.get("/api/dashboard/stats")
async def dashboard_stats(user_id: int = Depends(current_user)) -> dict:
    expire_due_documents()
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


class ReportRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    answer_id: int = Field(gt=0)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Report title cannot be blank")
        return value


class SettingsRequest(BaseModel):
    notifications: bool
    compact_view: bool


@app.get("/api/settings")
async def get_settings(user_id: int = Depends(current_user)) -> dict:
    with DATABASE.connect() as db:
        rows = db.execute("SELECT setting_key,setting_value FROM user_settings WHERE user_id=?", (user_id,)).fetchall()
    values = {row["setting_key"]: json.loads(row["setting_value"]) for row in rows}
    return {"notifications": values.get("notifications", False), "compact_view": values.get("compact_view", False)}


@app.put("/api/settings")
async def update_settings(payload: SettingsRequest, user_id: int = Depends(current_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        for key, value in payload.model_dump().items():
            db.execute("INSERT INTO user_settings(user_id,setting_key,setting_value,updated_at) VALUES(?,?,?,?) ON CONFLICT(user_id,setting_key) DO UPDATE SET setting_value=excluded.setting_value,updated_at=excluded.updated_at", (user_id, key, json.dumps(value), now))
        db.execute("INSERT INTO audit_logs(actor_id,action,created_at) VALUES(?,?,?)", (user_id, "user.settings.update", now))
    return payload.model_dump()


def report_record(row: sqlite3.Row) -> dict:
    snapshot = json.loads(row["snapshot"])
    return {"id": row["id"], "title": row["title"], "answer_id": row["answer_id"], "created_at": row["created_at"], **snapshot}


@app.get("/api/reports")
async def list_reports(user_id: int = Depends(current_user)) -> list[dict]:
    with DATABASE.connect() as db:
        rows = db.execute("SELECT id,title,answer_id,snapshot,created_at FROM reports WHERE user_id=? ORDER BY id DESC LIMIT 100", (user_id,)).fetchall()
    return [report_record(row) for row in rows]


@app.post("/api/reports", status_code=201)
async def create_report(payload: ReportRequest, user_id: int = Depends(current_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        answer = db.execute("SELECT a.id,a.answer,a.sufficient_evidence,a.conflict_detected,q.question FROM assistant_answers a JOIN queries q ON q.id=a.query_id WHERE a.id=? AND a.user_id=? AND q.user_id=?", (payload.answer_id, user_id, user_id)).fetchone()
        if answer is None:
            raise HTTPException(404, "Grounded answer not found")
        if not answer["sufficient_evidence"]:
            raise HTTPException(422, "Reports require an answer supported by sufficient verified evidence")
        citations = db.execute("SELECT c.chunk_id,c.document_id,d.filename,c.pages,c.publisher,c.source_url,c.verification_status FROM citations c JOIN documents d ON d.id=c.document_id JOIN document_chunks ch ON ch.id=c.chunk_id WHERE c.answer_id=? AND d.status='verified' AND c.verification_status='verified' AND (d.expires_at IS NULL OR d.expires_at>?) ORDER BY c.id", (payload.answer_id, now)).fetchall()
        if not citations:
            raise HTTPException(422, "The answer has no currently verified citations")
        snapshot = {"question": answer["question"], "answer": answer["answer"], "conflict_detected": bool(answer["conflict_detected"]), "citations": [{**dict(item), "pages": json.loads(item["pages"])} for item in citations]}
        cursor = db.execute("INSERT INTO reports(user_id,title,answer_id,snapshot,created_at) VALUES(?,?,?,?,?)", (user_id, payload.title, payload.answer_id, json.dumps(snapshot), now))
        report_id = cursor.lastrowid
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "report.create", str(report_id), now))
        row = db.execute("SELECT id,title,answer_id,snapshot,created_at FROM reports WHERE id=? AND user_id=?", (report_id, user_id)).fetchone()
    return report_record(row)


@app.get("/api/reports/{report_id}")
async def get_report(report_id: int, user_id: int = Depends(current_user)) -> dict:
    with DATABASE.connect() as db:
        row = db.execute("SELECT id,title,answer_id,snapshot,created_at FROM reports WHERE id=? AND user_id=?", (report_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Report not found")
    return report_record(row)


@app.post("/api/documents/retrieve", status_code=201)
async def retrieve_document(payload: RetrievalRequest, user_id: int = Depends(current_user)) -> dict:
    try:
        async with SafeHTTPClient(REGISTRY) as client:
            result = await retrieve_and_ingest(payload.url, client, REGISTRY, STORAGE)
    except (ValueError, RetrievalPipelineError, SafeTransportError) as exc:
        # Keep user-facing errors generic, but emit exception classes (not URLs,
        # document content, headers, or provider secrets) for operator diagnosis.
        chain = []
        cause = exc
        while cause is not None and len(chain) < 5:
            chain.append(type(cause).__name__)
            cause = cause.__cause__ or cause.__context__
        logger.warning("Official retrieval failed; exception_chain=%s", " -> ".join(chain))
        # Never expose network or parser exception details to callers.
        raise HTTPException(422, "Document retrieval or verification failed") from exc
    provenance = result.provenance
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        default_expiry = (datetime.now(timezone.utc) + timedelta(days=180)).isoformat() if result.is_trusted else None
        db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)", (provenance.document_id, user_id, provenance.original_filename, provenance.file_hash, result.stored_document.size, result.verification.status.value, str(result.stored_document.path), now, default_expiry))
        db.execute("INSERT INTO provenance(document_id,channel,source_id,source_url,received_at) VALUES(?,?,?,?,?)", (provenance.document_id, provenance.channel.value, provenance.source_id, provenance.original_url, provenance.received_at.isoformat()))
        db.execute("INSERT INTO verification_records(document_id,status,reason,checked_at) VALUES(?,?,?,?)", (provenance.document_id, result.verification.status.value, result.verification.reason, result.verification.checked_at.isoformat()))
        if result.is_trusted:
            for chunk in result.chunks:
                db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", (chunk.chunk_id, provenance.document_id, chunk.chunk_index, chunk.text, chunk.start_page, chunk.end_page, json.dumps(chunk.page_numbers or []), chunk.verification_status))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "document.retrieve", provenance.document_id, now))
    indexed = False
    if result.is_trusted:
        try:
            VECTOR_INDEX.index_user(user_id)
            indexed = True
        except VectorIndexError:
            indexed = False
    return {"id": provenance.document_id, "status": result.verification.status.value, "reason": result.verification.reason, "source_id": provenance.source_id, "sha256": provenance.file_hash, "indexed": indexed, "chunk_count": len(result.chunks)}


@app.get("/api/documents/{document_id}")
async def get_document(document_id: str, user_id: int = Depends(current_user)) -> dict:
    expire_due_documents()
    with DATABASE.connect() as db:
        row = db.execute("SELECT d.id,d.filename,d.sha256,d.size,d.status,d.created_at,p.channel,p.source_id,p.source_url FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.id=? AND d.owner_id=?", (document_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Document not found")
    result = dict(row)
    with DATABASE.connect() as db:
        result["verification_history"] = [dict(item) for item in db.execute("SELECT status,reason,checked_at,reviewer_id,evidence_url FROM verification_records WHERE document_id=? ORDER BY id", (document_id,)).fetchall()]
        result["review_history"] = [dict(item) for item in db.execute("SELECT reviewer_id,decision,reason,evidence_url,created_at FROM document_reviews WHERE document_id=? ORDER BY id", (document_id,)).fetchall()]
    return result


@app.get("/api/documents/{document_id}/download")
async def download_document(document_id: str, user_id: int = Depends(current_user)) -> Response:
    expire_due_documents()
    with DATABASE.connect() as db:
        row = db.execute("SELECT d.filename,d.sha256,d.status,p.channel FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.id=? AND d.owner_id=?", (document_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Document not found")
    digest = row["sha256"]
    is_quarantined = row["channel"] == DocumentChannel.USER_UPLOAD.value and row["status"] != "verified"
    try:
        content = STORAGE.read(digest, quarantine=is_quarantined)
    except (OSError, ValueError, SecureStorageError) as exc:
        raise HTTPException(410, "Document content is unavailable or failed integrity validation") from exc
    filename = quote(row["filename"], safe="")
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}", "X-Content-Type-Options": "nosniff"})


@app.delete("/api/documents/{document_id}", status_code=204)
async def delete_document(document_id: str, user_id: int = Depends(current_user)) -> Response:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        row = db.execute("SELECT d.sha256,d.status,p.channel,d.storage_path FROM documents d LEFT JOIN provenance p ON p.document_id=d.id WHERE d.id=? AND d.owner_id=?", (document_id, user_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found")
        db.execute("UPDATE documents SET status='revoked' WHERE id=?", (document_id,))
        db.execute("UPDATE document_chunks SET verification_status='revoked' WHERE document_id=?", (document_id,))
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "document.delete", document_id, now))
        references = db.execute("SELECT COUNT(*) FROM documents WHERE storage_path=? AND id<>?", (row["storage_path"], document_id)).fetchone()[0]
    if references == 0:
        quarantine = "/quarantine/" in row["storage_path"]
        try:
            STORAGE.delete(row["sha256"], quarantine=quarantine)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, SecureStorageError) as exc:
            raise HTTPException(500, "Document access was revoked, but secure file cleanup failed") from exc
    return Response(status_code=204)


@app.get("/api/search")
async def search_documents(q: str, user_id: int = Depends(current_user), limit: int = 20, mode: str = "lexical") -> list[dict]:
    if mode == "semantic":
        expire_due_documents()
        try:
            return VECTOR_INDEX.search(user_id, q, limit)
        except ValueError as exc:
            raise HTTPException(422, "Invalid query or result limit") from exc
        except VectorIndexError as exc:
            raise HTTPException(503, "Semantic search is unavailable") from exc
    if mode != "lexical":
        raise HTTPException(422, "Unsupported search mode")
    return await _search(q, user_id, limit)


async def _search(q: str, user_id: int, limit: int) -> list[dict]:
    expire_due_documents()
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
        rows = db.execute(f"SELECT c.id,c.document_id,d.filename,d.expires_at,p.source_id,p.source_url,c.text,c.start_page,c.end_page,c.page_numbers FROM document_chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN provenance p ON p.document_id=d.id WHERE {where} AND c.verification_status='verified' AND d.status='verified' AND d.owner_id=? ORDER BY c.document_id,c.chunk_index LIMIT ?", params).fetchall()
    return [dict(row) for row in rows]


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


def persist_answer(query_id: int, user_id: int, payload: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        cursor = db.execute("INSERT INTO assistant_answers(query_id,user_id,answer,sufficient_evidence,conflict_detected,generation_mode,created_at) VALUES(?,?,?,?,?,?,?)", (query_id, user_id, payload["answer"], int(payload["sufficient_evidence"]), int(payload["conflict_detected"]), payload.get("generation_mode", "abstained"), now))
        answer_id = cursor.lastrowid
        for citation in payload.get("citations", []):
            db.execute("INSERT INTO citations(answer_id,chunk_id,document_id,pages,publisher,source_url,verification_status) VALUES(?,?,?,?,?,?,?)", (answer_id, citation["chunk_id"], citation["document_id"], json.dumps(citation["pages"]), citation.get("publisher"), citation.get("source_url"), citation["verification_status"]))
    return {**payload, "answer_id": answer_id}


@app.post("/api/assistant/ask")
async def ask(question: Question, user_id: int = Depends(current_user)) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with DATABASE.connect() as db:
        cursor = db.execute("INSERT INTO queries(user_id,question,created_at) VALUES(?,?,?)", (user_id, question.question, now))
        query_id = cursor.lastrowid
        db.execute("INSERT INTO audit_logs(actor_id,action,object_id,created_at) VALUES(?,?,?,?)", (user_id, "assistant.query", str(query_id), now))
    try:
        evidence = VECTOR_INDEX.search(user_id, question.question, 8)
    except VectorIndexError as exc:
        raise HTTPException(503, "Semantic retrieval is unavailable") from exc
    if not evidence:
        return persist_answer(query_id, user_id, {"answer": "I don’t have enough verified evidence in your available documents to answer this question.", "sufficient_evidence": False, "conflict_detected": False, "claims": [], "citations": []})
    sources = {source.source_id: {"publisher": source.publisher} for source in REGISTRY.list_sources()}
    source_context = {source.source_id: source for source in REGISTRY.list_sources()}
    contextual_evidence = []
    for item in evidence:
        contextual = dict(item)
        source = source_context.get(item.get("source_id"))
        if source:
            contextual["publisher"] = source.publisher
            contextual["issuer"] = source.publisher
            contextual["jurisdiction"] = source.jurisdiction
        contextual_evidence.append(contextual)
    evidence = contextual_evidence
    citations = build_citations(evidence, sources)
    evidence_by_chunk = {item["id"]: item for item in evidence}
    citation_by_chunk = {item["chunk_id"]: item for item in citations}
    conflicts = detect_conflicts(evidence)
    if not evidence_is_sufficient(evidence) or not citations:
        return persist_answer(query_id, user_id, {"answer": "Retrieved passages could not be validated as current, verified, page-grounded evidence, so I’m abstaining.", "sufficient_evidence": False, "conflict_detected": bool(conflicts), "conflicts": conflicts, "claims": [], "citations": citations})
    if conflicts:
        return persist_answer(query_id, user_id, {
            "answer": "Different values were found in the retrieved sources. Their scheme applicability, issuer, dates, or policy context do not establish which value applies, so I’m not drawing a definitive conclusion.",
            "sufficient_evidence": False,
            "conflict_detected": True,
            "conflicts": conflicts,
            "claims": [],
            "citations": citations,
            "generation_mode": "conflict_abstention",
        })
    clarification = salary_question_clarification(question.question, evidence)
    if clarification:
        citation = citation_by_chunk.get(clarification["chunk_id"])
        if citation is not None:
            return persist_answer(query_id, user_id, {
                "answer": clarification["answer"],
                "sufficient_evidence": False,
                "conflict_detected": False,
                "claims": [],
                "citations": [citation],
                "generation_mode": "clarification",
            })
    if ANSWER_PROVIDER is None:
        return persist_answer(query_id, user_id, {
            "answer": "No configured answer-generation provider is available. I can’t determine whether these passages fully answer the question; the verified passages are shown for review.",
            "sufficient_evidence": False,
            "conflict_detected": bool(conflicts),
            "conflicts": conflicts,
            "claims": [],
            "evidence": [item["text"] for item in evidence],
            "citations": citations,
            "generation_mode": "extractive_only",
        })
    try:
        generated = await ANSWER_PROVIDER.answer(question.question, [{"chunk_id": item["id"], "document": item["filename"], "pages": json.loads(item["page_numbers"]), "text": item["text"]} for item in evidence])
    except LLMProviderError:
        generated = {"insufficient": True, "claims": []}
    claims = validate_generated_claims(generated, evidence)
    if claims is None:
        return persist_answer(query_id, user_id, {
            "answer": "No retrieved passage could be validated as relevant support for a reliable answer. Add or retrieve a relevant verified document, then ask again.",
            "sufficient_evidence": False,
            "conflict_detected": bool(conflicts),
            "conflicts": conflicts,
            "claims": [],
            # Retrieval candidates are not answer citations. In particular,
            # do not present unrelated nearest-neighbor passages as evidence
            # when the provider abstains or claim validation fails.
            "citations": [],
            "generation_mode": "abstained",
        })
    resolved_claims = []
    for claim in claims:
        valid_citations = [citation_by_chunk[cid] for cid in claim["citation_chunk_ids"] if cid in citation_by_chunk and cid in evidence_by_chunk]
        if not valid_citations:
            return persist_answer(query_id, user_id, {"answer": "The generated response did not pass citation validation, so CivicFin is abstaining.", "sufficient_evidence": False, "conflict_detected": bool(conflicts), "conflicts": conflicts, "claims": [], "citations": citations, "generation_mode": "citation_validation_failed"})
        resolved_claims.append({"text": claim["text"], "type": claim["type"], "citations": valid_citations})
    answer = "\n\n".join(claim["text"] for claim in resolved_claims)
    if conflicts:
        answer = "Conflicting verified passages were found. Review the cited statements and source details before relying on a conclusion.\n\n" + answer
    return persist_answer(query_id, user_id, {"answer": answer, "sufficient_evidence": True, "conflict_detected": bool(conflicts), "conflicts": conflicts, "claims": resolved_claims, "citations": citations, "generation_mode": "provider_grounded"})


@app.get("/api/assistant/history")
async def assistant_history(user_id: int = Depends(current_user), limit: int = 20) -> list[dict]:
    if limit < 1 or limit > 100:
        raise HTTPException(422, "Invalid result limit")
    with DATABASE.connect() as db:
        rows = db.execute("SELECT q.id AS query_id,q.question,q.created_at AS queried_at,a.id AS answer_id,a.answer,a.sufficient_evidence,a.conflict_detected,a.generation_mode,a.created_at AS answered_at FROM queries q LEFT JOIN assistant_answers a ON a.query_id=q.id WHERE q.user_id=? ORDER BY q.id DESC LIMIT ?", (user_id, limit)).fetchall()
        results = [dict(row) for row in rows]
        for item in results:
            if item["answer_id"] is None or item["generation_mode"] in {"abstained", "citation_validation_failed"}:
                item["citations"] = []
            else:
                item["citations"] = [{**dict(citation), "pages": json.loads(citation["pages"])} for citation in db.execute("SELECT c.chunk_id,c.document_id,d.filename,c.pages,c.publisher,c.source_url,c.verification_status FROM citations c JOIN documents d ON d.id=c.document_id WHERE c.answer_id=? ORDER BY c.id", (item["answer_id"],)).fetchall()]
    return results
