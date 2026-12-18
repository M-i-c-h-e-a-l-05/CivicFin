# CivicFin threat model

## Assets

- User credentials, active sessions and profile data.
- Uploaded financial documents and their extracted text.
- Source registry, provenance, verification decisions and document hashes.
- Trusted document chunks, per-user vector indexes, assistant queries, answers, citations and reports.
- Audit history and LLM credentials.

## Trust boundaries

1. **Browser to API:** all request data, filenames, questions and cookies are untrusted. Authentication and CSRF checks guard protected operations.
2. **External source to retrieval service:** URLs, DNS answers, redirects, response headers and PDF bytes are untrusted until source/URL/network/file checks complete.
3. **Upload to quarantine:** user claims and PDF metadata are untrusted. Uploads remain outside trusted search until independent source retrieval and hash comparison support review approval.
4. **PDF bytes to parser:** files can exploit parsers or exhaust resources. Parsing currently runs in-process, which remains a deployment risk requiring isolation.
5. **Retrieved text to LLM:** text may contain prompt injection or misleading claims. It is evidence content and must not be treated as instructions; citation validation limits references to retrieved chunks but does not guarantee model factuality.
6. **Application process to database/storage/index:** filesystem and process administrators are privileged. SQLite triggers and file permissions do not defend against a malicious host administrator.
7. **API to external LLM provider:** questions and selected excerpts leave CivicFin when a provider is configured. Provider-side handling is outside this repository's control.

## Principal threats and controls

| Threat | Current controls | Remaining concern |
| --- | --- | --- |
| SSRF through document URL | Approved-source URL checks, HTTPS, DNS/IP checks, redirect restrictions, bounded transport | Deployment proxies/network routes must also block metadata and private service networks |
| Malicious or oversized PDF | Stream and size caps, signature validation, quarantine, secure generated storage paths | Parser is not isolated and malware scanning is not integrated |
| Fake/modified upload promoted to trusted | Independent download from allowlisted publisher and exact content hash match | Reviewer judgment and publisher authenticity remain operational responsibilities |
| Cross-user document/report/history access | User ownership filters and role dependencies | Continue adding object-level authorization regression tests for new routes |
| Account theft or CSRF | Argon2id, opaque revocable session, HttpOnly cookie, CSRF token, expiry and process-local login throttle | No MFA; shared throttling required for multi-worker deployment |
| Prompt injection or fabricated citation | Retrieved content treated as evidence; provider has bounded schema; citations checked against retrieved chunks/pages | Citation validity does not establish claim entailment; adversarial LLM testing remains limited |
| Audit tampering | Append-only SQLite triggers and restricted DB file permissions | Host administrator can modify DB or schema; external immutable log sink is absent |
| Resource exhaustion | Request/file/result limits, network timeouts, download caps | Parsing, embedding, and provider workloads need isolated workers and global quotas |
| Secret exposure | LLM key is server configuration, not frontend configuration | Production secret manager, rotation, and CI secret scanning must be supplied by operators |

## Roles and abuse cases

- A normal user may upload, view and delete their own documents, search their own verified evidence, ask questions and create reports from supported answers.
- A reviewer may review another user's quarantined upload. A reviewer cannot approve their own upload. Promotion requires independent hash equality.
- An administrator may access the audit endpoint and is included in reviewer access. Source registry is currently supplied through deployment configuration; a public source-editing API is not exposed.
- A malicious user may submit prompt-injection text, fake metadata, path-like filenames, repeated login attempts or hostile URLs. These inputs remain untrusted and must encounter the controls above.

## Review cadence

Review this model when adding network integrations, document types, roles, LLM tools, public sharing, multi-worker deployment, or changes to storage and indexing. Reassess the threat after a security incident or a material source/provider change.
