"""Evidence sufficiency heuristics, contradiction flags, and citation checks."""
from __future__ import annotations

import json
import re
from collections import defaultdict


METRIC_PATTERNS = {
    "income_limit": re.compile(r"\b(?:annual\s+)?income\s+(?:limit|threshold|ceiling|must not exceed|up to)\b[^.!?\n]{0,80}?((?:₹|rs\.?\s*)?[\d,]+(?:\.\d+)?\s*(?:lakh|lakhs|crore|crores)?)", re.I),
    "age_limit": re.compile(r"\bage\s+(?:limit|range|must be|up to|between)\b[^.!?\n]{0,60}?([\d]{1,3}(?:\s*(?:to|–|-)\s*[\d]{1,3})?)\s*(?:years?)?", re.I),
    "benefit_amount": re.compile(r"\b(?:benefit|subsidy|grant|assistance|pension)\s+(?:amount|of|is|up to)\b[^.!?\n]{0,80}?((?:₹|rs\.?\s*)?[\d,]+(?:\.\d+)?\s*(?:lakh|lakhs|crore|crores)?)", re.I),
    "interest_rate": re.compile(r"\binterest\s+rate\b[^.!?\n]{0,40}?([\d]+(?:\.\d+)?\s*%)", re.I),
}


def evidence_is_sufficient(passages: list[dict]) -> bool:
    """A conservative availability check; this is not a calibrated confidence score."""
    return bool(passages and all(isinstance(item.get("text"), str) and item["text"].strip() for item in passages))


def detect_conflicts(passages: list[dict]) -> list[dict]:
    observed: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for passage in passages:
        text = passage.get("text", "")
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            for metric, pattern in METRIC_PATTERNS.items():
                for match in pattern.finditer(sentence):
                    value = re.sub(r"\s+", " ", match.group(1).strip().lower().replace(",", ""))
                    observed[metric][value].append({
                        "document_id": passage.get("document_id"),
                        "document": passage.get("filename"),
                        "pages": _pages(passage),
                        "passage": sentence[:500],
                    })
    conflicts = []
    for metric, values in observed.items():
        if len(values) > 1:
            conflicts.append({"metric": metric, "statements": [statement for matches in values.values() for statement in matches]})
    return conflicts


def _pages(passage: dict) -> list[int]:
    try:
        value = passage.get("page_numbers", [])
        pages = json.loads(value) if isinstance(value, str) else value
        return [page for page in pages if isinstance(page, int) and page > 0]
    except (ValueError, TypeError):
        return []


def build_citations(passages: list[dict], sources: dict[str, dict]) -> list[dict]:
    citations = []
    seen = set()
    for item in passages:
        chunk_id = item.get("id")
        if not isinstance(chunk_id, str) or not chunk_id or chunk_id in seen:
            continue
        pages = _pages(item)
        if not pages or min(pages) < item.get("start_page", 1) or max(pages) > item.get("end_page", 1):
            continue
        seen.add(chunk_id)
        source = sources.get(item.get("source_id"), {})
        citations.append({
            "chunk_id": chunk_id,
            "document_id": item["document_id"],
            "document": item["filename"],
            "publisher": source.get("publisher"),
            "source_url": item.get("source_url"),
            "pages": pages,
            "verification_status": "verified",
        })
    return citations


def validate_generated_claims(result: dict, passages: list[dict]) -> list[dict] | None:
    """Reject claims that have missing, empty, or fabricated evidence references."""
    claims = result.get("claims")
    valid_ids = {item.get("id") for item in passages}
    if not isinstance(claims, list) or not claims:
        return None
    validated = []
    for claim in claims:
        if not isinstance(claim, dict):
            return None
        text = claim.get("text")
        references = claim.get("citations")
        if not isinstance(text, str) or not text.strip() or len(text) > 1200:
            return None
        if not isinstance(references, list) or not references or len(references) > 8 or any(not isinstance(ref, str) or ref not in valid_ids for ref in references):
            return None
        validated.append({"text": text.strip(), "citation_chunk_ids": list(dict.fromkeys(references))})
    return validated
