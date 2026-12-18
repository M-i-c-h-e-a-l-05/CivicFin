from datetime import datetime, timedelta, timezone

from backend.app.rag.evidence import (
    build_citations,
    detect_conflicts,
    evidence_is_sufficient,
    salary_question_clarification,
    validate_generated_claims,
)


def passage(chunk="doc:0", doc="doc", text="Annual income limit is ₹2,00,000.", pages="[1]", **extra):
    return {
        "id": chunk,
        "document_id": doc,
        "filename": f"{doc}.pdf",
        "text": text,
        "start_page": 1,
        "end_page": 2,
        "page_numbers": pages,
        "source_id": "gov",
        "source_url": "https://example.gov/scheme.pdf",
        "document_status": "verified",
        "chunk_status": "verified",
        "expires_at": None,
        **extra,
    }


def direct_claim(text="The income limit is ₹2 lakh.", citations=None):
    return {"insufficient": False, "claims": [{"type": "direct", "text": text, "citations": citations or ["doc:0"]}]}


def comparable_context(**extra):
    return {"scheme_id": "scheme-alpha", "publisher": "Finance Department", "jurisdiction": "India", **extra}


def test_citations_require_current_verified_passages_and_canonical_pages():
    citation = build_citations([passage()], {"gov": {"publisher": "Official publisher"}})
    assert citation == [{"chunk_id":"doc:0","document_id":"doc","document":"doc.pdf","publisher":"Official publisher","source_url":"https://example.gov/scheme.pdf","pages":[1],"verification_status":"verified"}]
    assert build_citations([passage(pages="[99]")], {}) == []
    assert build_citations([passage(pages="[1,1]")], {}) == []
    assert build_citations([passage(document_status="revoked")], {}) == []
    assert build_citations([passage(chunk_status="expired")], {}) == []


def test_evidence_sufficiency_rejects_stale_unverified_and_bad_page_data():
    now = datetime.now(timezone.utc)
    assert evidence_is_sufficient([passage()], now)
    assert not evidence_is_sufficient([passage(document_status="revoked")], now)
    assert not evidence_is_sufficient([passage(expires_at=(now - timedelta(seconds=1)).isoformat())], now)
    assert not evidence_is_sufficient([passage(expires_at="not-a-date")], now)
    assert not evidence_is_sufficient([passage(pages="[]")], now)


def test_claim_validation_requires_real_relevant_citation_and_direct_type():
    assert validate_generated_claims(direct_claim(), [passage()]) == [{"text": "The income limit is ₹2 lakh.", "type": "direct", "citation_chunk_ids": ["doc:0"]}]
    assert validate_generated_claims(direct_claim(citations=["fake:99"]), [passage()]) is None
    assert validate_generated_claims(direct_claim("The scheme serves every household with ₹8 lakh.") , [passage()]) is None
    assert validate_generated_claims(direct_claim("Applicants must own three acres of land."), [passage()]) is None
    assert validate_generated_claims({"insufficient": True, "claims": [{"type":"direct", "text":"The limit is ₹2 lakh.", "citations":["doc:0"]}]}, [passage()]) is None
    assert validate_generated_claims({"claims": [{"type":"direct", "text":"The limit is ₹2 lakh.", "citations":["doc:0"]}]}, [passage()]) is None


def test_salary_query_clarifies_against_verified_scheme_assistance_passage():
    evidence = passage(text="Under the Scheme an amount of Rs.6000/- per year is released directly to eligible farmer families.")
    result = salary_question_clarification("what is the yearly salary", [evidence])
    assert result["chunk_id"] == "doc:0"
    assert "salary figure" in result["answer"]
    assert "Rs.6000/- per year" in result["passage"]
    assert salary_question_clarification("what is the yearly benefit", [evidence]) is None
    actual_salary = passage(text="The salary is ₹30,000 per month.")
    assert salary_question_clarification("what is the yearly salary", [evidence, actual_salary]) is None


def test_claim_validation_rejects_expired_revoked_and_inaccurate_citation_pages():
    now = datetime.now(timezone.utc)
    claim = direct_claim()
    assert validate_generated_claims(claim, [passage(document_status="expired")], now) is None
    assert validate_generated_claims(claim, [passage(document_status="revoked")], now) is None
    assert validate_generated_claims(claim, [passage(expires_at=(now - timedelta(days=1)).isoformat())], now) is None
    assert validate_generated_claims(claim, [passage(pages="[3]")], now) is None


def test_claim_validation_requires_factual_numbers_and_eligibility_terms_in_evidence():
    assert validate_generated_claims(direct_claim("Annual income limit is ₹2,00,000."), [passage()])
    assert validate_generated_claims(direct_claim("Annual income limit is ₹2,00,001."), [passage()]) is None
    condition = passage(text="Applicants must be resident farmers and submit land ownership records.")
    assert validate_generated_claims(direct_claim("Applicants must be resident farmers and submit land ownership records."), [condition])
    assert validate_generated_claims(direct_claim("All applicants are eligible without land records."), [condition]) is None
    positive = passage(text="Applicants are eligible when they submit verified identity records.")
    assert validate_generated_claims(direct_claim("Applicants are not eligible when they submit verified identity records."), [positive]) is None


def test_claim_cannot_merge_two_conflicting_values_into_a_definitive_answer():
    first = passage(text="Annual income limit is ₹2,00,000.", **comparable_context())
    second = passage("other:0", "other", "Annual income limit is ₹3,00,000.", **comparable_context())
    claim = direct_claim("Annual income limit is ₹2,00,000 and ₹3,00,000.", ["doc:0", "other:0"])
    assert validate_generated_claims(claim, [first, second]) is None


def test_inference_uncertainty_and_malformed_claim_schema_abstain():
    for claim_type in ("inference", "uncertain", "unknown"):
        result = {"insufficient": False, "claims": [{"type": claim_type, "text": "The income limit is ₹2,00,000.", "citations": ["doc:0"]}]}
        assert validate_generated_claims(result, [passage()]) is None
    assert validate_generated_claims(["not", "an", "object"], [passage()]) is None
    assert validate_generated_claims({"insufficient": False, "claims": [{"type": "direct", "text": "   ", "citations": ["doc:0"]}]}, [passage()]) is None


def test_conflicts_require_matching_scheme_issuer_and_jurisdiction_context():
    first = passage(text="Annual income limit is ₹2,00,000.", **comparable_context())
    second = passage("other:0", "other", "Annual income limit is ₹3,00,000.", **comparable_context())
    findings = detect_conflicts([first, second])
    assert len(findings) == 1
    assert findings[0]["metric"] == "income_limit"
    assert findings[0]["status"] == "conflict"
    assert {entry["document_id"] for entry in findings[0]["statements"]} == {"doc", "other"}


def test_equivalent_amount_formats_are_not_numeric_conflicts():
    first = passage(text="Annual income limit is ₹2 lakh.", **comparable_context())
    second = passage("other:0", "other", "Annual income limit is ₹200000.", **comparable_context())
    assert detect_conflicts([first, second]) == []


def test_different_financial_years_and_applicant_categories_are_not_conflicts():
    first = passage(text="Annual income limit is ₹2,00,000.", **comparable_context(financial_year="2023-24", applicant_category="farmers"))
    fy = passage("fy:0", "fy", "Annual income limit is ₹3,00,000.", **comparable_context(financial_year="2024-25", applicant_category="farmers"))
    category = passage("cat:0", "cat", "Annual income limit is ₹4,00,000.", **comparable_context(financial_year="2023-24", applicant_category="women applicants"))
    findings = detect_conflicts([first, fy, category])
    assert findings
    assert all(item["status"] == "different_applicability" for item in findings)
    assert all("not treated as a direct contradiction" in item["explanation"] for item in findings)


def test_different_scheme_or_authority_context_is_unresolved_not_conflict():
    first = passage(text="Annual income limit is ₹2,00,000.", **comparable_context())
    other_scheme = passage("other:0", "other", "Annual income limit is ₹3,00,000.", **comparable_context(scheme_id="scheme-beta"))
    findings = detect_conflicts([first, other_scheme])
    assert len(findings) == 1
    assert findings[0]["status"] == "different_applicability"
    assert detect_conflicts([passage(text="Annual income limit is ₹2,00,000."), passage("x:0", "x", "Annual income limit is ₹3,00,000.")])[0]["status"] == "unresolved"
    other_issuer = passage("issuer:0", "issuer", "Annual income limit is ₹3,00,000.", **comparable_context(publisher="Rural Development Department"))
    assert detect_conflicts([first, other_issuer])[0]["status"] == "unresolved"


def test_effective_date_difference_is_flagged_as_potentially_outdated_not_resolved():
    older = passage(text="Annual income limit is ₹2,00,000.", **comparable_context(effective_date="2023-04-01"))
    newer = passage("new:0", "new", "Annual income limit is ₹3,00,000.", **comparable_context(effective_date="2025-04-01"))
    findings = detect_conflicts([older, newer])
    assert len(findings) == 1
    assert findings[0]["status"] == "potentially_outdated"
    assert "supersession was not independently established" in findings[0]["explanation"]
    expiring = passage("expiring:0", "expiring", "Annual income limit is ₹4,00,000.", **comparable_context(expiry_date="2025-03-31"))
    current = passage("current:0", "current", "Annual income limit is ₹5,00,000.", **comparable_context(expiry_date="2026-03-31"))
    assert detect_conflicts([expiring, current])[0]["status"] == "potentially_outdated"


def test_inferred_numeric_conflicts_are_not_silently_resolved():
    old = passage(text="Annual income limit is ₹2,00,000.", **comparable_context())
    new = passage("new:0", "new", "Annual income limit is ₹3,00,000.", **comparable_context())
    finding = detect_conflicts([old, new])[0]
    assert finding["status"] == "conflict"
    assert len(finding["statements"]) == 2
