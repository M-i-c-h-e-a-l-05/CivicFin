# OWASP control mapping — CivicFin

**Assessment status:** implementation evidence mapping, not an independent audit or compliance claim. Status refers only to the controls and tests listed here. `Partial` means a control exists but coverage, operational support, or independent validation is incomplete. `Missing` means no adequate implementation/test evidence was found in this repository.

Assessment date: 2026-12-18. References: [OWASP Top 10:2025](https://top10.owasp.org/), [OWASP API Security Top 10:2023](https://api-security.owasp.org/editions/2023/en/0x00-header/), [OWASP ASVS 5.0.0](https://asvs.owasp.org/), and [OWASP GenAI LLM Top 10:2026](https://genai.owasp.org/top-10-for-llm-applications-2026/). Cheat sheet references are linked in the relevant rows.

## OWASP Top 10:2025

| Category / control | CivicFin implementation | Source files | Test evidence | Status | Remaining remediation |
|---|---|---|---|---|---|
| A01 Broken Access Control | Auth dependencies, role checks, document/report/history ownership filters | `backend/app/main.py` | `backend/tests/test_api.py` owner and role cases | Partial | Add negative tests for every privileged route; UI role-aware navigation is not a substitute. |
| A02 Security Misconfiguration | Environment configuration and deployment guidance; secure cookie flag in production | `.env.example`, `docs/DEPLOYMENT.md`, `backend/app/main.py` | `backend/tests/test_api.py` session cases | Partial | Add production startup configuration validation, security headers and reviewed CORS policy. |
| A03 Software Supply Chain Failures | npm lockfile; bounded Python dependency ranges | `frontend/package-lock.json`, `requirements.txt` | No automated vulnerability scan currently configured | Missing | Add reproducible Python lock, CI dependency scans, secret scan and static analysis. |
| A04 Cryptographic Failures | Argon2id password hashing, SHA-256 content integrity, opaque token hashes | `backend/app/security/auth.py`, `backend/app/verification/provenance.py` | `backend/tests/test_api.py`, `backend/tests/test_provenance.py` | Partial | Add secret/key lifecycle, backup encryption and cryptographic configuration review. |
| A05 Injection | Parameterized SQL; provider JSON parsing; untrusted evidence is data in a separate message | `backend/app/main.py`, `backend/app/rag/provider.py`, `backend/app/rag/evidence.py` | `backend/tests/test_api.py`, `backend/tests/test_rag_provider.py`, `backend/tests/test_evidence.py` | Partial | Expand output encoding/XSS tests and adversarial prompt-injection regression cases. |
| A06 Insecure Design | Quarantine-first upload, independent source retrieval, parse-before-promotion, compensating rollback and abstention-oriented evidence checks | `backend/app/main.py`, `backend/app/rag/evidence.py`, `docs/THREAT_MODEL.md` | `backend/tests/test_api.py`, `backend/tests/test_evidence.py` | Partial | Host-level cleanup failures and concurrent multi-worker promotion are not fully recoverable; parser isolation and shared quotas are absent. |
| A07 Authentication Failures | Argon2id, opaque expiring sessions, CSRF, refresh/logout revocation, process-local login throttling | `backend/app/security/auth.py`, `backend/app/security/rate_limit.py`, `backend/app/main.py` | `backend/tests/test_api.py` | Partial | Distributed rate limiting, registration abuse protection, password change/session invalidation and MFA are absent. |
| A08 Software or Data Integrity Failures | SHA-256 source comparison; verified-only index filters; approval compensation on indexing failure; append-only SQLite audit triggers | `backend/app/verification/`, `backend/app/rag/vector_index.py`, `backend/app/database/store.py`, `backend/app/main.py` | `backend/tests/test_provenance.py`, `backend/tests/test_vector_index.py`, `backend/tests/test_api.py` | Partial | Host DB administrators can alter records; add independent immutable audit sink and multi-process promotion coordination. |
| A09 Security Logging and Alerting Failures | Audit records for selected account, document, query and report operations; admin-only read endpoint | `backend/app/main.py`, `backend/app/database/store.py` | `backend/tests/test_api.py` audit tests | Partial | Failed-auth/authorization and indexing failures are not comprehensively audited; no alerting/retention integration. |
| A10 Mishandling of Exceptional Conditions | Controlled transport/parser/provider errors, bounded network calls and cleanup paths | `backend/app/retrieval/`, `backend/app/rag/provider.py`, `backend/app/main.py` | `backend/tests/test_safe_transport.py`, `backend/tests/test_pdf_downloader.py`, `backend/tests/test_rag_provider.py` | Partial | Add promotion failure injection and isolate CPU/memory-heavy parsing/embedding. |

## OWASP API Security Top 10:2023

| Category / control | CivicFin implementation | Source files | Test evidence | Status | Remaining remediation |
|---|---|---|---|---|---|
| API1 Broken Object Level Authorization | Owner filters on private document/report/history APIs | `backend/app/main.py` | `backend/tests/test_api.py` cross-user tests | Partial | Add cross-user checks for every identifier-based route and source/review records. |
| API2 Broken Authentication | Session cookie, Argon2id, expiry, CSRF, revocation and login throttling | `backend/app/security/`, `backend/app/main.py` | `backend/tests/test_api.py` | Partial | Shared rate limiter and registration abuse controls remain missing. |
| API3 Broken Object Property Level Authorization | Request models constrain writable fields; role is not user writable | `backend/app/main.py` | `backend/tests/test_api.py` role and schema cases | Partial | Add explicit mass-assignment tests across all endpoints and response property review. |
| API4 Unrestricted Resource Consumption | Upload/query/download/provider response bounds and network timeouts | `backend/app/main.py`, `backend/app/retrieval/`, `backend/app/rag/provider.py` | `backend/tests/test_pdf_downloader.py`, `backend/tests/test_api.py` | Partial | Add global per-account quotas, parser limits, request-body/server limits and provider budget controls. |
| API5 Broken Function Level Authorization | Reviewer/admin dependencies protect review and audit routes | `backend/app/main.py` | `backend/tests/test_api.py` privileged-route tests | Partial | Add negative coverage for every privileged action and source administration route if introduced. |
| API6 Unrestricted Access to Sensitive Business Flows | Login throttling and reviewer restrictions; no public source-write API | `backend/app/security/rate_limit.py`, `backend/app/main.py` | `backend/tests/test_api.py` | Partial | Add distributed abuse controls for registration, uploads, retrieval and assistant requests. |
| API7 Server Side Request Forgery | Source allowlist, HTTPS, DNS/IP validation, redirect controls and bounded transport | `backend/app/retrieval/url_validator.py`, `safe_resolver.py`, `safe_transport.py` | `backend/tests/test_ssrf_integration.py`, `test_safe_resolver.py`, `test_safe_transport.py` | Partial | Add additional deployment egress restrictions and IPv6/DNS rebinding coverage as acceptance review. |
| API8 Security Misconfiguration | Safe cookie defaults and documented operator settings | `backend/app/main.py`, `docs/DEPLOYMENT.md` | Session and transport tests | Partial | Add CORS/security-header/startup configuration checks and CI configuration scans. |
| API9 Improper Inventory Management | FastAPI OpenAPI lists routes | `backend/app/main.py` | No route inventory assertion | Partial | Add route inventory test and deployment API exposure policy. |
| API10 Unsafe Consumption of APIs | HTTPS provider, bounded timeouts/body, JSON schema checks; secure PDF transport | `backend/app/rag/provider.py`, `backend/app/retrieval/` | `backend/tests/test_rag_provider.py`, `test_safe_transport.py` | Partial | Test timeout/oversize/malformed provider responses and document promotion failures. |

## OWASP ASVS 5.0.0 control areas

This project has not performed a requirement-by-requirement ASVS verification. The following are area-level mappings only; no ASVS level is asserted.

| Control area | Implementation evidence | Tests | Status | Remaining remediation |
|---|---|---|---|---|
| Authentication and session management | Argon2id, opaque cookie sessions, CSRF, expiry and revocation | `backend/tests/test_api.py` | Partial | Password change/session invalidation, shared throttling, MFA and detailed ASVS verification are missing. |
| Authorization | Role dependencies and owner-scoped SQL queries | `backend/tests/test_api.py` | Partial | Build a complete permission matrix and test every route/object property. |
| Input validation and encoding | Pydantic request models, query/file limits, output JSON validation | `backend/app/main.py`, `backend/app/rag/provider.py` | Partial | Add systematic API fuzzing and frontend XSS/output tests. |
| Cryptography and data protection | Argon2id, SHA-256 integrity and restrictive DB/storage permissions | `backend/app/security/auth.py`, `backend/app/retrieval/secure_storage.py` | Partial | Key management, encryption-at-rest policy and backup controls need deployment implementation. |
| File handling | PDF signature/size limits, quarantine, generated names, secure storage | `backend/app/main.py`, `backend/app/retrieval/secure_storage.py` | Partial | Parser sandbox/resource limits and malware scanning are absent. |
| Communications security | HTTPS retrieval, TLS verification, secure production cookies | `backend/app/retrieval/safe_transport.py`, `backend/app/main.py` | Partial | Production reverse-proxy/TLS configuration and cross-origin review required. |
| Error handling and logging | Controlled error messages; selected append-only audit events | `backend/app/main.py`, `backend/app/database/store.py` | Partial | Complete security-event coverage, redaction review, monitoring and alerting are missing. |
| Data integrity and business logic | Verification records, hash comparison, expiry, citation mapping | `backend/app/verification/`, `backend/app/rag/evidence.py` | Partial | Independent security review and stage-by-stage failure recovery tests remain. |

## OWASP Cheat Sheets

| Guidance | CivicFin control and tests | Status | Remaining remediation |
|---|---|---|---|
| [Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) | Generic login error, Argon2id, session revocation and throttling; `backend/tests/test_api.py` | Partial | Distributed throttling, registration abuse protection and MFA. |
| [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) | HttpOnly/Secure production cookie, SameSite, CSRF, expiry and rotation; `backend/tests/test_api.py` | Partial | Reauthentication for sensitive actions and full production cookie review. |
| [File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html) | PDF signature/size checks, quarantine, generated storage key; `backend/tests/test_api.py`, `test_secure_storage.py` | Partial | Parser isolation and malware scanning. |
| [SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html) | Allowlist, DNS/IP validation, redirect checks and safe transport; SSRF test modules | Partial | Add deployment-level egress firewall and full IPv6/rebinding test cases. |
| [Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) | Append-only SQLite audit rows and admin-only access; `backend/tests/test_api.py` | Partial | Central log shipping, event coverage, retention, alerting and sensitive-field audit. |
| [Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) | Argon2id with legacy scrypt upgrade; `backend/tests/test_api.py` | Partial | Verify deployment parameters against chosen threat/performance profile; add password-change flow. |

## OWASP GenAI LLM Top 10:2026

| Category | CivicFin implementation | Source files / tests | Status | Remaining remediation |
|---|---|---|---|---|
| LLM01 Prompt Injection | Retrieved text placed as untrusted JSON evidence; no tools are exposed | `backend/app/rag/provider.py`, `backend/tests/test_rag_provider.py` | Partial | Add adversarial prompt-injection tests against supported providers and answer content. |
| LLM02 Sensitive Information Disclosure | Per-user evidence search and server-side provider credential | `backend/app/main.py`, `backend/app/rag/provider.py` | Partial | Add provider data-retention review, redaction policy and leakage tests. |
| LLM03 Excessive Agency | Provider has no tools/actions; output is validated before display | `backend/app/rag/provider.py`, `backend/app/rag/evidence.py` | Implemented for current no-tool design | Reassess if tool use or automated actions are introduced. |
| LLM04 Supply Chain | Embedding revision is pinned; npm lockfile exists | `.env.example`, `frontend/package-lock.json` | Partial | Python lock, dependency scanning and model artifact integrity process. |
| LLM05 Data and Model Poisoning | Quarantine and reviewer/source hash verification gate trusted index | `backend/app/main.py`, `backend/app/verification/` | Partial | Review workflow recovery and model/source update governance. |
| LLM06 Unbounded Consumption | Request, provider response, timeout and retrieval limits | `backend/app/main.py`, `backend/app/rag/provider.py` | Partial | Per-user quotas, token/cost budgets, parser/embedding isolation and distributed throttling. |
| LLM07 Misinformation | Conservative claim support, page citations, conflict warnings and abstention | `backend/app/rag/evidence.py`, `backend/tests/test_evidence.py` | Partial | Lexical validation is heuristic; require human evaluation and broader adversarial entailment testing. |
| LLM08 Hidden Context Exposure | No tools; user-scoped retrieval; system prompt is not returned | `backend/app/rag/provider.py`, `backend/app/main.py` | Partial | Add prompt/context extraction and cross-user leakage tests. |
| LLM09 Vector and Embedding Weaknesses | Per-user FAISS index, verified-only chunk eligibility, integrity rebuild | `backend/app/rag/vector_index.py`, `backend/tests/test_vector_index.py` | Partial | Relevance calibration, tamper-resistant index artifacts and vector poisoning evaluation. |
| LLM10 Improper Output Handling | Provider JSON and citations validated before answer persistence | `backend/app/rag/provider.py`, `backend/app/rag/evidence.py` | Partial | Add malformed/oversized/provider timeout tests and output rendering security review. |

## Phase 1 evidence-validation results

Phase 1 strengthens claim validation by requiring current verified document/chunk state, valid extracted page references, explicit `direct` claim type, matching factual numeric values, and conservative content-term coverage. Any detected conflict in a claim's cited passages rejects that claim. The assistant abstains if context-aware conflict analysis returns a conflict, applicability difference, potentially outdated pair, or unresolved numeric difference.

Tests: `backend/tests/test_evidence.py` covers fabricated and irrelevant citations, unsupported amounts and conditions, stale/revoked records, page errors, distinct financial years/categories, unresolved context and publication/effective-date differences. `backend/tests/test_api.py` covers the RAG API path. These tests establish regression evidence for these cases only; they do not establish general claim entailment or OWASP compliance.

## Phase 2 document-promotion results

Reviewer approval now independently retrieves and hashes the official PDF, verifies the approved source association, extracts/chunks before trusted storage, validates extracted page ranges, writes verified metadata/chunks transactionally, and requires indexing success. Index failure reverts the document and chunks to quarantine, removes per-user mappings, attempts an index rebuild, and deletes only trusted blobs with no other document references. A quarantine cleanup failure is audited and returned as `cleanup_pending`; it does not expose the quarantined object. Failure-injection tests cover extraction, chunking, trusted storage, database transaction and indexing failures, plus quarantine cleanup failure.

This is process-local coordination. A database or filesystem failure during compensating rollback can still require operator recovery; the route retains the trusted file when it cannot confirm database rollback, to avoid leaving a verified database record pointing at a deleted file. Do not scale the current promotion flow across workers without a shared promotion lock and durable cleanup/reconciliation worker.
