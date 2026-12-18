# CivicFin

CivicFin is a source-verified financial information platform for Indian public financial documents. It provides authenticated document upload and quarantine, approved-source retrieval, reviewer verification, verified-document indexing and search, evidence-grounded assistant responses with page citations, persisted assistant history, reports and user preferences.

## Repository status

- The React/Vite frontend is connected to the FastAPI service for accounts, documents, dashboard statistics, sources, review workflows, evidence search, assistant history, reports and settings.
- Semantic embeddings and per-user FAISS indexes are persisted. Only verified, non-expired documents are eligible for retrieval.
- The optional LLM integration requires deployment-supplied configuration. Without it, the assistant abstains from a synthesized conclusion and can show retrieved evidence for review.
- Reports are saved from answers that have sufficient evidence and currently verified citations. They can be exported as plain text.
- The frontend uses live API data in these workflows; it does not substitute demo records for backend failures.

## Backend setup

Use Python 3.11 or newer, create a virtual environment, then install dependencies:

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Configure paths for `DATABASE_PATH`, `CIVICFIN_DATA_DIR`, `DOCUMENT_STORAGE_PATH`, and `FAISS_INDEX_DIR`. Authentication uses opaque, revocable sessions stored as hashes in SQLite; production must run behind HTTPS so session cookies use the `Secure` attribute. The pinned embedding model is downloaded from Hugging Face on first semantic-index operation; provide network access during setup or pre-cache that model revision. SQLite creates and performs limited additive schema upgrades on startup; a general migration runner is not yet provided. Start the API with:

```sh
uvicorn backend.app.main:app --reload
```

Health check: `GET /health`. OpenAPI docs are available at `/docs` in development.

Approved sources are configured at deployment through the `CIVICFIN_SOURCES_JSON` environment variable, as a JSON array of `SourceRecord` fields, for example:

```json
[{"source_id":"rbi","publisher":"Reserve Bank of India","domains":["rbi.org.in"],"jurisdiction":"India","description":"Official RBI website","active":true}]
```

Each configured domain should be reviewed before activation. A source domain alone does not establish the authenticity or current applicability of every document it hosts. New accounts receive the ordinary user role; an operator must provision reviewer or administrator roles through a controlled database operation.

## Frontend setup

Use Node.js 22 or newer:

```sh
cd frontend
npm ci
npm run dev
```

Set `VITE_API_BASE_URL` when the API is not served from the same origin. Build and lint with `npm run build` and `npm run lint`.

For the guided local hackathon demo with the official PM-KISAN source configured, see [`docs/HACKATHON_DEMO.md`](docs/HACKATHON_DEMO.md). Start its backend with `./scripts/run_demo_backend.sh`; the frontend Vite server proxies API requests to it.

## Tests

From the repository root:

```sh
pytest -q
```

Security boundaries and threat assumptions are documented in [`docs/SECURITY.md`](docs/SECURITY.md) and [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md). The single-instance setup and scale-out blockers are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Security boundaries and known limitations

- User uploads are quarantined. Upload metadata and hashes do not prove publisher authenticity; review requires an independent retrieval from an approved source and exact SHA-256 equality.
- Reviewer approval of an upload requires retrieval from a configured approved source and an exact SHA-256 match before trusted promotion. Approved records expire after 180 days by default unless the reviewer supplies a shorter explicit expiry.
- Trusted chunks are embedded with a pinned Sentence Transformers model and stored in per-user persistent FAISS indexes. Expired and revoked chunks are excluded; index consistency is checked and rebuilt when needed.
- Semantic embedding work currently runs in the API process; use a separate worker for production workloads.
- Set `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` together to enable the optional OpenAI-compatible answer provider. With no provider configured, the assistant abstains from synthesizing and shows verified passages. Provider output is limited to cited claims; citations are checked against retrieved chunk IDs and page metadata.
- Contradiction detection currently flags differing values for a small set of labeled metrics (income limits, age limits, benefit amounts, and interest rates). It is a warning heuristic, not complete policy-conflict analysis.
- Sessions use opaque random tokens in HttpOnly cookies, with only token hashes stored in SQLite; state-changing requests also require a session-bound CSRF token. Passwords use Argon2id.
- Login throttling is process-local and is not suitable for multiple workers without a shared limiter.
- SQLite performs initial schema creation and limited additive upgrades; a general migration runner and backup tooling are not yet provided.
- There is no self-service role administration or first-account administrator bootstrap. Provision privileged roles through a controlled operator process. Audit history is restricted to administrators.
- Semantic embedding work currently runs in the API process; production workloads should move to a resource-limited worker.
- Conflict detection covers a small set of labeled financial metrics and is a warning heuristic, not comprehensive policy analysis.
- Reports currently export as text, not PDF. The application does not claim OWASP compliance.
