# CivicFin

CivicFin is an early source-verified financial information platform for Indian public financial documents. Its current backend supports account registration and login, quarantined PDF uploads, approved-source PDF retrieval, verification metadata, verified-text search, and an extractive evidence response. It is not yet a complete RAG or production deployment.

## Repository status

- `feature/secure-retrieval` contains the secure ingestion foundation and initial API.
- `feature/frontend-development` supplied the React/Vite UI, now integrated into this branch and connected for accounts, documents, dashboard statistics, source listing, evidence search, and assistant queries.
- Reports, document review/approval, user roles, expiry handling, semantic embeddings, FAISS, LLM answer generation, conflict detection, and persistent settings remain unimplemented.
- The frontend has no production mock data in the connected flows. Reports and settings show explicit unavailable states.

## Backend setup

Use Python 3.11 or newer, create a virtual environment, then install dependencies:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set a unique random `JWT_SECRET_KEY` before use. Configure paths for `DATABASE_PATH`, `CIVICFIN_DATA_DIR`, and `DOCUMENT_STORAGE_PATH`. The SQLite database schema initializes on startup; migrations are not yet provided. Start the API with:

```sh
uvicorn backend.app.main:app --reload
```

Health check: `GET /health`. OpenAPI docs are available at `/docs` in development.

Approved sources are configured by an administrator through the `CIVICFIN_SOURCES_JSON` environment variable, as a JSON array of `SourceRecord` fields, for example:

```json
[{"source_id":"rbi","publisher":"Reserve Bank of India","domains":["rbi.org.in"],"jurisdiction":"India","description":"Official RBI website","active":true}]
```

Each configured domain should be reviewed before activation. A source domain alone does not establish the authenticity or current applicability of every document it hosts.

## Frontend setup

Use Node.js 22 or newer:

```sh
cd frontend
npm ci
npm run dev
```

Set `VITE_API_BASE_URL` when the API is not served from the same origin. Build and lint with `npm run build` and `npm run lint`.

## Tests

From the repository root:

```sh
pytest -q
```

## Security boundaries and known limitations

- User uploads are quarantined. Upload metadata and hashes do not prove publisher authenticity.
- Only documents verified through approved-source retrieval enter the current verified chunk search.
- Retrieved text is returned extractively; there is no LLM generation or contradiction evaluator yet.
- Bearer tokens use a custom HMAC format and are stored by the frontend in browser local storage. This is a prototype security tradeoff; production should use a reviewed auth library and secure, HttpOnly cookie sessions or equivalent controls.
- The current SQLite layer has no migration runner, role model, rate limiting, or backup tooling.
- No claim of OWASP compliance is made.
