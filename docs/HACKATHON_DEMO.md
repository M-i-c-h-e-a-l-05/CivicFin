# CivicFin Hackathon Demo

This local demo allowlists exact hosts for the official PM-KISAN portal, RBI, SEBI, the Department of Financial Services, and PIB. It does not seed invented users, statistics, documents or answers. Demo records are stored separately in `data/demo/` and are excluded from Git. Allowlisting a publisher host permits URL validation; each retrieval still performs TLS, destination, response and PDF checks, and the host alone does not prove that every document is authentic or current.

## Start CivicFin

From the repository root, use two terminals.

Terminal 1:

```sh
source civicfin_env/bin/activate
./scripts/run_demo_backend.sh
```

Wait for the API to start. Check `http://127.0.0.1:8000/health` and confirm it returns `{"status":"ok"}`.

Terminal 2:

```sh
cd frontend
npm run dev
```

Open the local Vite URL, normally `http://localhost:5173`. The development server proxies `/api` and `/health` requests to FastAPI, so the browser uses the real backend.

The first semantic indexing operation may download the pinned Sentence Transformers model. Allow time and network access for that first run. Do not start multiple API workers for this local demo.

## Demo sequence

1. Register a new account with a valid email and a password of at least 12 characters, then sign in.
2. On the dashboard, point out that document and source totals come from the logged-in account's API data. The PM-KISAN card is an explicitly labeled public reference brief, not a claim that its PDF is already in the CivicFin index.
3. Open **Documents** and choose **Retrieve & verify**. The prefilled URL points to the official PM-KISAN administrative subdomain's [operational guidelines revised 21 June 2019](https://fw.pmkisan.gov.in/Documents/Revised%20Operational%20Guidelines%20-%20PM-Kisan%20Scheme.pdf#page=2). The main `pmkisan.gov.in` endpoint currently presents an incomplete TLS chain, so CivicFin must reject it. The demo uses the first-party `fw.pmkisan.gov.in` copy, whose TLS chain and PDF response were verified. CivicFin checks the configured source, downloads the document through the secure retrieval path, verifies it, extracts page-aware text and attempts indexing. Show the returned status, SHA-256 and chunk count. State clearly that this retrieved copy is revised June 2019, not the March 2020 revision.
4. On **Source Verification**, show the approved publisher list. The demo launcher configures exact domains for RBI (including its `www` host), SEBI, DFS and the official PMJDY portal, PIB (including its static-document host), and PM-KISAN; it does not use wildcard subdomains. Each selected URL still needs to be a directly reachable HTTPS PDF and pass CivicFin's retrieval checks.
5. Upload a separate PDF to show the other trust path. It should remain quarantined; do not describe it as trusted merely because it has a government logo or filename.
6. Open **Analysis** and search for a phrase in the retrieved guidelines, such as `6000 per year` or `landholding farmer families`. Show the passage and page reference.
7. Ask the assistant a question directly supported by the document, for example: “What annual amount does the PM-KISAN guideline describe, and how is it paid?” Show the cited page and the evidence status.
8. Ask a question the document cannot establish, such as whether a specific person is eligible without their land-record and exclusion details. CivicFin should abstain or explain what evidence is missing.
9. If the assistant returned a sufficiently supported answer, create a report and show its citations and history.

To demonstrate another scheme, retrieve the official PMJDY continuation document from `https://www.pmjdy.gov.in/files/E-Documents/Continuation_of_PMJDY.pdf`, then ask about the RuPay accident cover or overdraft. This document describes policy changes from 2018, so present those dates and limits as stated in that document; do not treat it as a current individual eligibility determination. The official [DFS PMJDY page](https://www.financialservices.gov.in/pradhan-mantri-jan-dhan-yojana-pmjdy) summarizes the scheme, but the assistant can cite only documents that have actually been retrieved, verified and indexed for the logged-in account.

The June 2019 guidelines describe ₹6,000 per year for eligible landholding farmer families, paid in three equal instalments, and list exclusion conditions. The document does not establish an individual applicant's eligibility. For current status, point judges to the [official PM-KISAN portal](https://pmkisan.gov.in/).

## LLM configuration

LLM setup is optional. Without a provider, the assistant can retrieve and show verified passages but deliberately abstains from synthesizing an answer. The demo launcher can prompt for a **newly rotated** Groq key without echoing it or saving it. It configures Groq's OpenAI-compatible endpoint and `openai/gpt-oss-20b` model for that process run. Current Groq documentation lists the endpoint and model support for JSON output [here](https://console.groq.com/docs/openai), [here](https://console.groq.com/docs/model/openai/gpt-oss-20b), and [here](https://console.groq.com/docs/structured-outputs).

Alternatively, configure all three values in the backend process environment before starting it:

```sh
export LLM_BASE_URL='https://api.groq.com/openai/v1'
export LLM_API_KEY='your-provider-key'
export LLM_MODEL='openai/gpt-oss-20b'
```

Check Groq's current model availability, account limits and data-retention terms before sending user questions or document excerpts. Keep the key in the backend environment only; never add it to a `VITE_*` variable, frontend code, Git, a screenshot or a judge-facing slide. Restart the backend after configuration. The app rejects partial configuration.

## Reset the local demo

Stop the backend, then remove `data/demo/` to clear demo accounts, documents, indexes and reports. This deletes the local demo records. Do not point this instruction at a directory containing data you need.

## Honest demo boundaries

- The PM-KISAN source and PDF are real. Their retrieval, verification and indexing must succeed live before presenting search as an indexed CivicFin result.
- User-uploaded PDFs remain quarantined unless independently verified through the review workflow.
- The reference brief on the dashboard is a source-linked example; it is not a live personalized eligibility decision.
- Without an LLM provider, describe the assistant as evidence retrieval with abstention, not as a configured generative chatbot.
- This is a local single-process hackathon demo, not a production deployment. Do not use real personal financial documents or sensitive identity information.
