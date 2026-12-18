# Deployment guide

This describes a conservative single-instance deployment. The repository does not currently include production container orchestration, a migration runner, or automated backup tooling.

## Configuration

1. Use a supported Python version (3.11+) and Node.js 22+.
2. Install backend dependencies from `requirements.txt`; install frontend dependencies with `npm ci` in `frontend/`.
3. Copy `.env.example` to a private environment file or configure equivalent secret-manager variables.
4. Set `APP_ENV=production`, persistent paths for the database, documents and FAISS indexes, and a reviewed source registry.
5. Configure `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` together only if using an OpenAI-compatible provider. The three values must either all be present or all absent.
6. Keep `VITE_API_BASE_URL` free of secrets. Prefer serving the frontend and API through the same HTTPS origin.

## Start and verify

```sh
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Place a TLS-enabled reverse proxy in front of the API and static frontend. Do not expose the development server or `/docs` publicly without an explicit operational decision. Check `GET /health` after startup. Build frontend assets with:

```sh
cd frontend
npm ci
npm run build
```

## Privileged role provisioning

Registration creates only ordinary users. Provision reviewer/admin access using a controlled maintenance process with the API stopped or a verified backup and a least-privilege operator account. Do not provide role changes through public registration or trust client-supplied role fields. Record the operator action outside the database audit trail as well.

## Operations

- Run one application worker while login rate limiting and index coordination are process-local.
- Persist and restrict access to SQLite, document storage, FAISS index files and embedding model cache. Verify file permissions after deployment.
- Back up the database and associated document/index data together. Test restoration to a separate environment before relying on backups.
- Monitor process health, disk usage, model availability, provider failures and HTTP error rates through the hosting platform. Avoid logging credentials, cookies, full financial documents or unnecessary query content.
- Rotate provider credentials using the secret manager and restart/reload the service according to the platform's process model.
- Run backend tests and frontend build/lint before each release. Review dependency scan output and resolve high-severity issues before deployment.

## Scale-out blockers

Before multiple API workers or instances, replace process-local login throttling with a shared store, coordinate per-user FAISS writes, isolate PDF parsing and embedding jobs, define database migration/backup automation, and configure explicit cross-origin cookie and CSRF behavior if frontend and API origins differ.
