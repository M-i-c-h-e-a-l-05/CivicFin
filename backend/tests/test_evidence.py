from backend.app.rag.evidence import build_citations, detect_conflicts, validate_generated_claims


def passage(chunk="doc:0", doc="doc", text="Annual income limit is ₹2,00,000.", pages="[1]"):
    return {"id": chunk, "document_id": doc, "filename": f"{doc}.pdf", "text": text, "start_page": 1, "end_page": 2, "page_numbers": pages, "source_id": "gov", "source_url": "https://example.gov/scheme.pdf"}


def test_citations_are_bound_to_real_chunk_and_valid_page_metadata():
    citations = build_citations([passage()], {"gov": {"publisher": "Official publisher"}})
    assert citations == [{"chunk_id":"doc:0","document_id":"doc","document":"doc.pdf","publisher":"Official publisher","source_url":"https://example.gov/scheme.pdf","pages":[1],"verification_status":"verified"}]
    assert build_citations([passage(pages="[99]")], {}) == []


def test_generated_claims_reject_fabricated_or_missing_citations():
    valid = {"claims":[{"text":"The limit is ₹2 lakh.","citations":["doc:0"]}]}
    assert validate_generated_claims(valid, [passage()]) is not None
    assert validate_generated_claims({"claims":[{"text":"Unsupported statement","citations":["fake:99"]}]}, [passage()]) is None
    assert validate_generated_claims({"claims":[{"text":"Unsupported statement","citations":[]}]}, [passage()]) is None
    assert validate_generated_claims({"claims":[{"text":"Unsupported statement","citations":[{}]}]}, [passage()]) is None


def test_conflicting_values_are_reported_with_both_passage_references():
    first = passage(text="The annual income limit is ₹2,00,000.")
    second = passage("other:0", "other", "The annual income limit is ₹3,00,000.")
    conflicts = detect_conflicts([first, second])
    assert len(conflicts) == 1
    assert conflicts[0]["metric"] == "income_limit"
    assert {entry["document_id"] for entry in conflicts[0]["statements"]} == {"doc", "other"}
