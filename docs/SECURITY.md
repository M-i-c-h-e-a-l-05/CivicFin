# Security controls and limitations

CivicFin uses layered controls for document authenticity, access control, network retrieval and evidence generation. This document records implemented controls and known gaps; it is not an OWASP certification or a claim of ASVS conformance.

## Implemented controls

- Passwords are hashed with Argon2id. Browser sessions use random opaque tokens; only SHA-256 token hashes are stored. Logout and refresh revoke the prior session. State-changing cookie-authenticated requests require a session-bound CSRF token.
- API handlers enforce authentication, reviewer/admin roles where required, and owner scoping for private documents, reports and assistant history. User uploads enter quarantine.
- Uploads are streamed with a 20 MiB limit, signature checked, assigned generated storage keys, hashed, and stored behind a storage abstraction. Storage rejects symlinks and checks integrity on access.
- Official retrieval requires a configured source, HTTPS URL validation, safe DNS/IP resolution, bounded redirects and timeouts, TLS verification, streaming size limits, and PDF signature checks.
- Reviewer promotion independently retrieves the document from an approved source and requires exact SHA-256 equality. It extracts and validates page-grounded chunks before trusted storage, writes verified state transactionally, then indexes; indexing failure compensates back to quarantine and removes per-user vector mappings. Blob deletion checks whether another document references the content-addressed path. Trusted documents expire by default and can be revoked. Expired/revoked evidence is excluded from retrieval.
- Semantic indexes are per user and persisted with chunk mappings. Retrieved document text is passed to the answer provider as evidence data. Generated citations must map to current verified chunks and canonical extracted page metadata. Direct claims are checked with conservative term, qualifier and numeric matching; this is not general natural-language entailment verification and may abstain on valid paraphrases.
- SQL values are parameterized. Query text is bounded. Login attempts are throttled per client process.
- Audit records are append-only through SQLite triggers for ordinary application connections. Sensitive database files are created with owner-only permissions.

## Operator requirements

- Terminate TLS in the deployment platform or a trusted reverse proxy. Set `APP_ENV=production` so session cookies receive `Secure`. Serve frontend and API on one origin where possible; otherwise configure a reviewed CORS and cookie deployment explicitly before exposing the service.
- Keep the database, document storage, FAISS indexes, backups and model cache on private persistent storage. Restrict host access and encrypt disks/backups according to deployment policy.
- Keep LLM credentials in the server environment or secret manager. Never place them in `VITE_*` variables or frontend code.
- Review each source domain and publisher before adding it to `CIVICFIN_SOURCES_JSON`. Source allowlisting does not prove every page or document is authentic or current.
- Provision reviewer/admin roles through a controlled operator process. Registration does not grant privileges.
- Run a single API worker with the current process-local login limiter. Do not horizontally scale until the limiter has shared state and index writes are coordinated.
- Back up the SQLite database and storage together, and periodically verify restore procedures. No automated backup/restore service is included.

## Known limitations

- SQLite append-only triggers deter accidental or application-level mutation, but a host/database administrator can alter the database or drop triggers. Use external, access-controlled log shipping or immutable storage when stronger audit guarantees are required.
- Promotion and content-addressed cleanup are coordinated within one API process. Concurrent multi-worker approvals and automated orphan reconciliation are not implemented. If the database cannot confirm a compensation transaction, the service retains the trusted file to avoid breaking a possibly committed verified record; an operator must reconcile the document state and storage.
- Login throttling is process-local and can be bypassed by distributing requests across workers or instances.
- PDF extraction and embedding run in the application process. Production deployments should isolate parsing and model inference with CPU, memory and wall-clock limits.
- Conflict detection covers a few labeled numeric metrics and compares available scheme, issuer, jurisdiction, financial-year, applicant-category, policy-version and date context. Missing context produces unresolved warnings; this is a heuristic, not comprehensive policy analysis or source-precedence resolution.
- An optional OpenAI-compatible provider is configured by environment variables. Provider availability, retention and privacy depend on the chosen service and its contract.
- No malware-scanning service, automated database migration runner, key rotation workflow, or production monitoring integration is included.
- No OWASP compliance claim is made. A deployment owner must conduct a security review against its concrete environment and data requirements.

## Security regression checks

Run `pytest -q`. Existing regression suites cover URL validation, DNS/IP restrictions, redirects, download limits, storage path handling, authentication, CSRF, role checks, ownership, document verification, citation validation, and append-only audit records. Review `backend/tests/` for the current test scope; tests do not prove absence of vulnerabilities.
