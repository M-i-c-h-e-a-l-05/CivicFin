import importlib

import httpx2
import pytest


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
        headers = {"Authorization": f"Bearer {response.json()['access_token']}", "Content-Type": "application/pdf"}
        uploaded = await client.post("/api/documents/upload", content=b"%PDF-1.7\ndata", headers=headers)
        assert uploaded.status_code == 201
        assert uploaded.json()["status"] == "quarantined"
        assert (await client.get("/api/documents", headers=headers)).json()[0]["id"] == uploaded.json()["id"]


@pytest.mark.anyio
async def test_upload_auth_signature_and_owner_scoping(tmp_path, monkeypatch):
    main = load_app(tmp_path, monkeypatch)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=main.app), base_url="http://test") as client:
        assert (await client.post("/api/documents/upload", content=b"%PDF-")).status_code == 401
        tokens = []
        for email in ("one@example.in", "two@example.in"):
            await client.post("/api/auth/register", json={"email": email, "password": "long-test-password"})
            tokens.append((await client.post("/api/auth/login", json={"email": email, "password": "long-test-password"})).json()["access_token"])
        h1 = {"Authorization": f"Bearer {tokens[0]}", "Content-Type": "application/pdf"}
        invalid = await client.post("/api/documents/upload", content=b"not a PDF", headers=h1)
        assert invalid.status_code == 415
        document = await client.post("/api/documents/upload", content=b"%PDF-1.7\ndata", headers=h1)
        h2 = {"Authorization": f"Bearer {tokens[1]}"}
        assert (await client.get(f"/api/documents/{document.json()['id']}", headers=h2)).status_code == 404
