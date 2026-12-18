import importlib
import base64
import hashlib
import sqlite3
import stat

import httpx2
import pytest
import hashlib


def load_app(tmp_path, monkeypatch):
    monkeypatch.setenv("CIVICFIN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "db.sqlite3"))
    monkeypatch.setenv("DOCUMENT_STORAGE_PATH", str(tmp_path / "documents"))
    monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-with-sufficient-entropy")
    import backend.app.main as main
    return importlib.reload(main)


@pytest.mark.anyio
async def test_registration_login_and_authenticated_upload(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        response = await client.post("/api/auth/register", json={"email": "user@example.in", "password": "long-test-password"})
        assert response.status_code == 201
        response = await client.post("/api/auth/login", json={"email": "user@example.in", "password": "long-test-password"})
        assert response.status_code == 200
        headers = {"X-CSRF-Token": client.cookies.get("civicfin_csrf"), "Content-Type": "application/pdf"}
        uploaded = await client.post("/api/documents/upload", content=b"%PDF-1.7\ndata", headers=headers)
        assert uploaded.status_code == 201
        assert uploaded.json()["status"] == "quarantined"
        assert (await client.get("/api/documents")).json()[0]["id"] == uploaded.json()["id"]


def test_database_file_is_owner_only_and_symlinks_are_rejected(tmp_path):
    from backend.app.database.store import Database

    path = tmp_path / "private.sqlite3"
    Database(path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    link = tmp_path / "linked.sqlite3"
    link.symlink_to(path)
    with pytest.raises(ValueError, match="symbolic link"):
        Database(link)


def test_audit_log_records_are_append_only(tmp_path):
    from backend.app.database.store import Database

    database = Database(tmp_path / "audit.sqlite3")
    with database.connect() as db:
        cursor = db.execute("INSERT INTO audit_logs(action,created_at) VALUES(?,?)", ("test.event", "now"))
        audit_id = cursor.lastrowid
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with database.connect() as db:
            db.execute("UPDATE audit_logs SET action='changed' WHERE id=?", (audit_id,))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        with database.connect() as db:
            db.execute("DELETE FROM audit_logs WHERE id=?", (audit_id,))


def test_legacy_scrypt_passwords_verify_for_safe_argon2_upgrade():
    from backend.app.security.auth import hash_password, verify_password

    salt = b"legacy-password-salt"
    value = hashlib.scrypt(b"legacy-password", salt=salt, n=2**14, r=8, p=1)
    encoded = "scrypt$" + base64.urlsafe_b64encode(salt).rstrip(b"=").decode() + "$" + base64.urlsafe_b64encode(value).rstrip(b"=").decode()
    assert verify_password("legacy-password", encoded)
    assert not verify_password("wrong-password", encoded)
    assert hash_password("legacy-password").startswith("$argon2id$")


@pytest.mark.anyio
async def test_upload_auth_signature_and_owner_scoping(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        assert (await client.post("/api/documents/upload", content=b"%PDF-", headers={"Content-Type":"application/pdf"})).status_code == 401
        for email in ("one@example.in", "two@example.in"):
            await client.post("/api/auth/register", json={"email": email, "password": "long-test-password"})
        await client.post("/api/auth/login", json={"email":"one@example.in", "password":"long-test-password"})
        h1 = {"X-CSRF-Token": client.cookies.get("civicfin_csrf"), "Content-Type": "application/pdf"}
        no_csrf = await client.post("/api/documents/upload", content=b"%PDF-1.7\ndata", headers={"Content-Type":"application/pdf"})
        assert no_csrf.status_code == 403
        invalid = await client.post("/api/documents/upload", content=b"not a PDF", headers=h1)
        assert invalid.status_code == 415
        document = await client.post("/api/documents/upload", content=b"%PDF-1.7\ndata", headers=h1)
        await client.post("/api/auth/logout", headers={"X-CSRF-Token": client.cookies.get("civicfin_csrf")})
        await client.post("/api/auth/login", json={"email":"two@example.in", "password":"long-test-password"})
        h2 = {}
        assert (await client.get(f"/api/documents/{document.json()['id']}", headers=h2)).status_code == 404


@pytest.mark.anyio
async def test_session_rotation_and_logout_revoke_old_session(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"session@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"session@example.in", "password":"long-test-password"})
        old_session = client.cookies.get("civicfin_session")
        csrf = client.cookies.get("civicfin_csrf")
        refreshed = await client.post("/api/auth/refresh", headers={"X-CSRF-Token":csrf})
        assert refreshed.status_code == 200
        new_session = client.cookies.get("civicfin_session")
        assert new_session != old_session
        new_csrf = client.cookies.get("civicfin_csrf")
        assert (await client.get("/api/users/me", headers={"Cookie": f"civicfin_session={old_session}"})).status_code == 401
        assert (await client.post("/api/auth/logout", headers={"X-CSRF-Token":new_csrf})).status_code == 204
        assert (await client.get("/api/users/me")).status_code == 401


@pytest.mark.anyio
async def test_login_rate_limit(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"limit@example.in", "password":"long-test-password"})
        for _ in range(5):
            assert (await client.post("/api/auth/login", json={"email":"limit@example.in", "password":"wrong-password"})).status_code == 401
        limited = await client.post("/api/auth/login", json={"email":"limit@example.in", "password":"long-test-password"})
        assert limited.status_code == 429


@pytest.mark.anyio
async def test_admin_audit_route_is_role_protected(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"role@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"role@example.in", "password":"long-test-password"})
        assert (await client.get("/api/admin/audit-logs")).status_code == 403
        with main.DATABASE.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE email=?", ("role@example.in",))
        response = await client.get("/api/admin/audit-logs")
        assert response.status_code == 200
        assert response.json()


@pytest.mark.anyio
async def test_reviewer_rejection_and_owner_download_delete(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"owner@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"owner@example.in", "password":"long-test-password"})
        upload = await client.post("/api/documents/upload", content=b"%PDF-1.7\nuser document", headers={"Content-Type":"application/pdf", "X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        document_id = upload.json()["id"]
        assert (await client.get(f"/api/documents/{document_id}/download")).content.startswith(b"%PDF-")
        await client.post("/api/auth/register", json={"email":"reviewer@example.in", "password":"long-test-password"})
        with main.DATABASE.connect() as db:
            db.execute("UPDATE users SET role='reviewer' WHERE email=?", ("reviewer@example.in",))
        await client.post("/api/auth/logout", headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        await client.post("/api/auth/login", json={"email":"reviewer@example.in", "password":"long-test-password"})
        approved = await client.post(f"/api/admin/documents/{document_id}/approve", json={"reason":"I checked it", "source_url":"https://unknown.gov/document.pdf"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert approved.status_code == 422
        rejected = await client.post(f"/api/admin/documents/{document_id}/reject", json={"reason":"Document authenticity could not be established"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert rejected.status_code == 200
        await client.post("/api/auth/logout", headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        await client.post("/api/auth/login", json={"email":"owner@example.in", "password":"long-test-password"})
        detail = await client.get(f"/api/documents/{document_id}")
        assert detail.json()["status"] == "rejected"
        assert detail.json()["review_history"][0]["decision"] == "rejected"
        deleted = await client.delete(f"/api/documents/{document_id}", headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert deleted.status_code == 204
        assert (await client.get(f"/api/documents/{document_id}/download")).status_code == 410


@pytest.mark.anyio
async def test_approval_requires_exact_official_source_hash_and_indexes_pages(tmp_path, monkeypatch):
    import json
    import pymupdf
    from backend.app.retrieval.pdf_downloader import DownloadedPDF

    monkeypatch.setenv("CIVICFIN_SOURCES_JSON", json.dumps([{"source_id":"test-source","publisher":"Test Official Publisher","domains":["test.gov.in"],"jurisdiction":"India","description":"Test source"}]))
    main = load_app(tmp_path, monkeypatch)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72,72), "Verified scheme eligibility requires annual income evidence.")
    official_path = tmp_path / "official.pdf"
    doc.save(official_path)
    doc.close()
    content = official_path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()

    download_data = {"content": content}

    async def fake_download(client, url, temp_dir=None):
        path = tmp_path / "retrieved.pdf"
        path.write_bytes(download_data["content"])
        return DownloadedPDF(path=path, size=path.stat().st_size, sha256=hashlib.sha256(download_data["content"]).hexdigest())

    monkeypatch.setattr(main, "download_pdf", fake_download)
    monkeypatch.setattr(main.VECTOR_INDEX, "index_user", lambda user_id: 1)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"citizen@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"citizen@example.in", "password":"long-test-password"})
        uploaded = await client.post("/api/documents/upload", content=content, headers={"Content-Type":"application/pdf", "X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        document_id = uploaded.json()["id"]
        await client.post("/api/auth/register", json={"email":"reviewer@example.in", "password":"long-test-password"})
        with main.DATABASE.connect() as db:
            db.execute("UPDATE users SET role='reviewer' WHERE email=?", ("reviewer@example.in",))
        await client.post("/api/auth/logout", headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        await client.post("/api/auth/login", json={"email":"reviewer@example.in", "password":"long-test-password"})
        download_data["content"] = b"%PDF-1.7\nDifferent official document"
        mismatch = await client.post(f"/api/admin/documents/{document_id}/approve", json={"reason":"Attempt mismatch", "source_url":"https://test.gov.in/other.pdf"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert mismatch.status_code == 422
        with main.DATABASE.connect() as db:
            assert db.execute("SELECT status FROM documents WHERE id=?", (document_id,)).fetchone()[0] == "quarantined"
        download_data["content"] = content
        approved = await client.post(f"/api/admin/documents/{document_id}/approve", json={"reason":"Hash matched independently retrieved official PDF", "source_url":"https://test.gov.in/scheme.pdf"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "verified"
        await client.post("/api/auth/logout", headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        await client.post("/api/auth/login", json={"email":"citizen@example.in", "password":"long-test-password"})
        results = await client.get("/api/search", params={"q":"eligibility income"})
        assert results.status_code == 200
        assert results.json()[0]["start_page"] == 1


@pytest.mark.anyio
async def test_expired_verified_documents_are_excluded_from_search(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"expiry@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"expiry@example.in", "password":"long-test-password"})
        with main.DATABASE.connect() as db:
            cursor = db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?)", ("expired-id", 1, "old.pdf", "a"*64, 1, "verified", "/unused", "2020-01-01T00:00:00+00:00", "2020-01-02T00:00:00+00:00"))
            db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", ("expired-id:0", "expired-id", 0, "scheme eligibility", 1, 1, "[1]", "verified"))
        response = await client.get("/api/search", params={"q":"eligibility"})
        assert response.json() == []
        with main.DATABASE.connect() as db:
            assert db.execute("SELECT status FROM documents WHERE id='expired-id'").fetchone()[0] == "expired"


@pytest.mark.anyio
async def test_semantic_search_uses_authorized_vector_index(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"semantic@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"semantic@example.in", "password":"long-test-password"})
        monkeypatch.setattr(main.VECTOR_INDEX, "search", lambda user_id, query, limit: [{"document_id":"verified-doc","start_page":2}] if user_id == 1 and query == "scheme" else [])
        response = await client.get("/api/search", params={"q":"scheme", "mode":"semantic"})
        assert response.status_code == 200
        assert response.json()[0]["start_page"] == 2


@pytest.mark.anyio
async def test_assistant_abstains_without_provider_and_binds_citations(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"ask@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"ask@example.in", "password":"long-test-password"})
        with main.DATABASE.connect() as db:
            db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", ("doc",1,"scheme.pdf","a"*64,1,"verified","/unused","now"))
            db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", ("doc:0","doc",0,"Annual income limit is ₹2,00,000.",1,1,"[1]","verified"))
        evidence = {"id":"doc:0","document_id":"doc","filename":"scheme.pdf","text":"Annual income limit is ₹2,00,000.","start_page":1,"end_page":1,"page_numbers":"[1]","source_id":"source","source_url":"https://gov.in/scheme.pdf"}
        monkeypatch.setattr(main.VECTOR_INDEX, "search", lambda *args: [evidence])
        monkeypatch.setattr(main, "ANSWER_PROVIDER", None)
        response = await client.post("/api/assistant/ask", json={"question":"What is the income limit?"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert response.status_code == 200
        assert response.json()["sufficient_evidence"] is False
        assert response.json()["citations"][0]["chunk_id"] == "doc:0"

        class FakeProvider:
            async def answer(self, question, passages):
                return {"insufficient":False,"claims":[{"text":"The income limit is ₹2,00,000.","citations":["doc:0"]}]}

        monkeypatch.setattr(main, "ANSWER_PROVIDER", FakeProvider())
        grounded = await client.post("/api/assistant/ask", json={"question":"What is the income limit?"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert grounded.status_code == 200
        assert grounded.json()["sufficient_evidence"] is True
        assert grounded.json()["claims"][0]["citations"][0]["chunk_id"] == "doc:0"
        history = await client.get("/api/assistant/history")
        assert history.status_code == 200
        assert history.json()[0]["citations"][0]["chunk_id"] == "doc:0"
        assert history.json()[0]["citations"][0]["filename"] == "scheme.pdf"
        assert history.json()[0]["citations"][0]["pages"] == [1]

        class FabricatedProvider:
            async def answer(self, question, passages):
                return {"insufficient":False,"claims":[{"text":"Fabricated claim","citations":["invented:2"]}]}

        monkeypatch.setattr(main, "ANSWER_PROVIDER", FabricatedProvider())
        fabricated = await client.post("/api/assistant/ask", json={"question":"What is the income limit?"}, headers={"X-CSRF-Token":client.cookies.get("civicfin_csrf")})
        assert fabricated.json()["sufficient_evidence"] is False
        assert fabricated.json()["generation_mode"] == "abstained"


@pytest.mark.anyio
async def test_reports_require_current_grounded_citations_and_are_user_scoped(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"reporter@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"reporter@example.in", "password":"long-test-password"})
        user_id = 1
        with main.DATABASE.connect() as db:
            db.execute("INSERT INTO documents(id,owner_id,filename,sha256,size,status,storage_path,created_at) VALUES(?,?,?,?,?,?,?,?)", ("report-doc", user_id, "scheme.pdf", "a"*64, 1, "verified", "/unused", "now"))
            db.execute("INSERT INTO document_chunks(id,document_id,chunk_index,text,start_page,end_page,page_numbers,verification_status) VALUES(?,?,?,?,?,?,?,?)", ("report-doc:0", "report-doc", 0, "Benefit eligibility evidence.", 4, 4, "[4]", "verified"))
            cursor = db.execute("INSERT INTO queries(user_id,question,created_at) VALUES(?,?,?)", (user_id, "What is the eligibility?", "now"))
            query_id = cursor.lastrowid
            cursor = db.execute("INSERT INTO assistant_answers(query_id,user_id,answer,sufficient_evidence,conflict_detected,generation_mode,created_at) VALUES(?,?,?,?,?,?,?)", (query_id, user_id, "The document states eligibility conditions.", 1, 0, "provider_grounded", "now"))
            answer_id = cursor.lastrowid
            db.execute("INSERT INTO citations(answer_id,chunk_id,document_id,pages,publisher,source_url,verification_status) VALUES(?,?,?,?,?,?,?)", (answer_id, "report-doc:0", "report-doc", "[4]", "Official publisher", "https://example.gov.in/scheme.pdf", "verified"))
            cursor = db.execute("INSERT INTO queries(user_id,question,created_at) VALUES(?,?,?)", (user_id, "Unsupported?", "now"))
            weak_query = cursor.lastrowid
            db.execute("INSERT INTO assistant_answers(query_id,user_id,answer,sufficient_evidence,conflict_detected,generation_mode,created_at) VALUES(?,?,?,?,?,?,?)", (weak_query, user_id, "Insufficient evidence", 0, 0, "abstained", "now"))
            weak_id = db.execute("SELECT id FROM assistant_answers WHERE query_id=?", (weak_query,)).fetchone()[0]
        csrf = {"X-CSRF-Token":client.cookies.get("civicfin_csrf")}
        refused = await client.post("/api/reports", json={"title":"Unsupported", "answer_id":weak_id}, headers=csrf)
        assert refused.status_code == 422
        saved = await client.post("/api/reports", json={"title":"Eligibility findings", "answer_id":answer_id}, headers=csrf)
        assert saved.status_code == 201
        assert saved.json()["citations"][0]["pages"] == [4]
        assert (await client.get(f"/api/reports/{saved.json()['id']}")).json()["answer"] == "The document states eligibility conditions."
        await client.post("/api/auth/register", json={"email":"other@example.in", "password":"long-test-password"})
        await client.post("/api/auth/logout", headers=csrf)
        await client.post("/api/auth/login", json={"email":"other@example.in", "password":"long-test-password"})
        assert (await client.get(f"/api/reports/{saved.json()['id']}")).status_code == 404


@pytest.mark.anyio
async def test_settings_are_persistent_and_user_scoped(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        await client.post("/api/auth/register", json={"email":"prefs@example.in", "password":"long-test-password"})
        await client.post("/api/auth/login", json={"email":"prefs@example.in", "password":"long-test-password"})
        csrf = {"X-CSRF-Token":client.cookies.get("civicfin_csrf")}
        assert (await client.get("/api/settings")).json() == {"notifications":False,"compact_view":False}
        update = await client.put("/api/settings", json={"notifications":True,"compact_view":True}, headers=csrf)
        assert update.status_code == 200
        assert (await client.get("/api/settings")).json() == {"notifications":True,"compact_view":True}
