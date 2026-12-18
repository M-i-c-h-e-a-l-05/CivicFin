"""Conservative validation for retrieved evidence, claims, and conflicts.

These deterministic checks are intentionally allowed to abstain on paraphrases
they cannot verify. Citation presence alone is never treated as claim support.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


METRIC_PATTERNS = {
    "income_limit": re.compile(r"\b(?:annual\s+)?income\s+(?:limit|threshold|ceiling|must not exceed|up to)\b[^.!?\n]{0,100}?((?:₹|rs\.?\s*)?[\d,]+(?:\.\d+)?\s*(?:lakh|lakhs|crore|crores)?)", re.I),
    "age_limit": re.compile(r"\bage\s+(?:limit|range|must be|up to|between)\b[^.!?\n]{0,80}?([\d]{1,3}(?:\s*(?:to|–|-)\s*[\d]{1,3})?)\s*(?:years?)?", re.I),
    "benefit_amount": re.compile(r"\b(?:benefit|subsidy|grant|assistance|pension)\s+(?:amount|of|is|up to)\b[^.!?\n]{0,100}?((?:₹|rs\.?\s*)?[\d,]+(?:\.\d+)?\s*(?:lakh|lakhs|crore|crores)?)", re.I),
    "interest_rate": re.compile(r"\binterest\s+rate\b[^.!?\n]{0,60}?([\d]+(?:\.\d+)?\s*%)", re.I),
}

_NUMBER = re.compile(r"(?<![\w])(?:₹\s*|rs\.?\s*)?(\d[\d,]*(?:\.\d+)?)\s*(crores?|lakhs?|thousands?|millions?|billions?)?", re.I)
_WORD = re.compile(r"[a-z][a-z0-9'-]{1,}", re.I)
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is", "it", "of", "on", "or", "that", "the", "their", "this", "to", "under", "was", "were", "will", "with", "applicant", "applicants",
}
_CRITICAL_TERMS = {"must", "should", "may", "can", "required", "optional", "eligible", "ineligible", "only", "all", "any", "minimum", "maximum", "least", "most", "not", "no", "never", "without", "neither", "nor", "exclude", "excluded", "exempt", "exemption"}
_SALARY_QUESTION = re.compile(r"\b(?:salary|salaries|pay|earnings)\b", re.I)
_YEARLY_AMOUNT = re.compile(r"\b(?:per\s+year|annually|annual)\b", re.I)
_CONTEXT_FIELDS = (
    ("scheme", ("scheme_id", "scheme_name", "scheme")),
    ("issuer", ("issuer", "publisher", "source_id")),
    ("jurisdiction", ("jurisdiction",)),
    ("financial_year", ("financial_year", "financial year")),
    ("applicant_category", ("applicant_category", "beneficiary_category", "category")),
    ("policy_version", ("policy_version", "version")),
)
_FINANCIAL_YEAR = re.compile(r"\b(?:FY\s*)?(20\d{2})\s*[-/–]\s*(\d{2}|20\d{2})\b", re.I)
_CATEGORY_TERMS = (
    "small and marginal farmers", "marginal farmers", "small farmers", "landless workers",
    "self help groups", "women", "female", "male", "farmers", "students", "senior citizens",
    "scheduled caste", "scheduled tribes", "sc/st", "sc", "st", "urban", "rural",
)


def _pages(passage: dict) -> list[int]:
    try:
        value = passage.get("page_numbers", [])
        pages = json.loads(value) if isinstance(value, str) else value
        if not isinstance(pages, list) or not pages:
            return []
        if any(isinstance(page, bool) or not isinstance(page, int) or page < 1 for page in pages):
            return []
        if len(set(pages)) != len(pages):
            return []
        start, end = passage.get("start_page"), passage.get("end_page")
        if not isinstance(start, int) or not isinstance(end, int) or start < 1 or end < start:
            return []
        if any(page < start or page > end for page in pages):
            return []
        return pages
    except (ValueError, TypeError, json.JSONDecodeError):
        return []


def _is_current_verified(passage: dict, now: datetime | None = None) -> bool:
    if passage.get("document_status") != "verified" or passage.get("chunk_status") != "verified":
        return False
    expiry = passage.get("expires_at")
    if not expiry:
        return True
    try:
        expires_at = datetime.fromisoformat(expiry.replace("Z", "+00:00")) if isinstance(expiry, str) else expiry
        if not isinstance(expires_at, datetime) or expires_at.tzinfo is None:
            return False
        return expires_at > (now or datetime.now(timezone.utc))
    except (ValueError, TypeError):
        return False


def evidence_is_sufficient(passages: list[dict], now: datetime | None = None) -> bool:
    """Check that evidence is text-bearing, page-grounded, and currently trusted."""
    return bool(passages) and all(
        isinstance(item.get("text"), str)
        and bool(item["text"].strip())
        and bool(_pages(item))
        and _is_current_verified(item, now)
        for item in passages
    )


def _canonical_context(passage: dict) -> dict[str, str | None]:
    text = passage.get("text", "")
    context: dict[str, str | None] = {}
    for field, aliases in _CONTEXT_FIELDS:
        value = next((passage.get(alias) for alias in aliases if passage.get(alias)), None)
        if field == "financial_year" and value is None:
            match = _FINANCIAL_YEAR.search(text)
            if match:
                end = match.group(2)
                value = f"{match.group(1)}-{end[-2:]}"
        if field == "applicant_category" and value is None:
            lowered = text.lower()
            found = [term for term in _CATEGORY_TERMS if re.search(rf"\b{re.escape(term)}\b", lowered)]
            if found:
                value = ",".join(sorted(set(found)))
        context[field] = re.sub(r"\s+", " ", str(value).strip().casefold()) if value is not None else None
    context["publication_date"] = _date_key(passage.get("publication_date") or _date_for(text, "published|issued"))
    context["effective_date"] = _date_key(passage.get("effective_date") or _date_for(text, "effective(?: from)?|valid(?: from)?|applicable(?: from)?"))
    context["expiry_date"] = _date_key(passage.get("expiry_date") or _date_for(text, "expires?|until"))
    return context


def _date_for(text: str, labels: str) -> str | None:
    pattern = re.compile(rf"\b(?:{labels})\s+(?:on\s+)?((?:\d{{1,2}}[/-]){{1,2}}\d{{2,4}}|\d{{4}}-\d{{2}}-\d{{2}})", re.I)
    match = pattern.search(text)
    return match.group(1) if match else None


def _date_key(value: object) -> str | None:
    if value is None:
        return None
    raw = str(value).strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y"):
            try:
                parsed = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
    return parsed.date().isoformat() if parsed else None


def _metric_mentions(passage: dict) -> list[tuple[str, str, str]]:
    mentions = []
    text = passage.get("text", "")
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for metric, pattern in METRIC_PATTERNS.items():
            for match in pattern.finditer(sentence):
                value = re.sub(r"\s+", " ", match.group(1).strip().casefold())
                numbers = _number_values(value)
                value_key = "|".join(sorted(str(number.normalize()) for number in numbers)) if numbers else value
                mentions.append((metric, value, value_key, sentence[:500]))
    return mentions


def detect_conflicts(passages: list[dict]) -> list[dict]:
    """Report numeric differences, distinguishing conflict from applicability gaps.

    A difference is called a conflict only when both passages explicitly share
    scheme, issuer and jurisdiction and do not disagree on known applicability
    dimensions. Missing context produces an unresolved warning, not a verdict.
    """
    observed: dict[str, list[dict]] = defaultdict(list)
    for passage in passages:
        if not isinstance(passage.get("text"), str):
            continue
        context = _canonical_context(passage)
        for metric, value, value_key, sentence in _metric_mentions(passage):
            observed[metric].append({
                "value": value,
                "value_key": value_key,
                "context": context,
                "document_id": passage.get("document_id"),
                "document": passage.get("filename"),
                "pages": _pages(passage),
                "source_id": passage.get("source_id"),
                "publisher": passage.get("publisher"),
                "passage": sentence,
            })
    findings = []
    for metric, statements in observed.items():
        if len({item["value_key"] for item in statements}) < 2:
            continue
        comparable = []
        different_applicability = []
        unresolved = []
        potentially_outdated = []
        for index, left in enumerate(statements):
            for right in statements[index + 1:]:
                if left["value_key"] == right["value_key"]:
                    continue
                left_context, right_context = left["context"], right["context"]
                different = [key for key in ("scheme", "financial_year", "applicant_category", "policy_version", "jurisdiction") if left_context.get(key) and right_context.get(key) and left_context[key] != right_context[key]]
                if different:
                    different_applicability.extend([left, right])
                    continue
                required = ("scheme", "issuer", "jurisdiction")
                if all(left_context.get(key) and right_context.get(key) and left_context[key] == right_context[key] for key in required):
                    dated_fields = ("effective_date", "publication_date", "expiry_date")
                    dated = next(((key, left_context[key], right_context[key]) for key in dated_fields if left_context.get(key) and right_context.get(key) and left_context[key] != right_context[key]), None)
                    if dated:
                        potentially_outdated.append((left, right, dated[0], dated[1], dated[2]))
                    else:
                        comparable.append((left, right))
                else:
                    unresolved.extend([left, right])
        if comparable:
            findings.append({"metric": metric, "status": "conflict", "explanation": "Different values are stated for the same identified scheme, issuer, and jurisdiction with no known applicability difference. Check publication and effective dates before relying on either value.", "statements": _unique_statements([entry for pair in comparable for entry in pair])})
        if different_applicability:
            findings.append({"metric": metric, "status": "different_applicability", "explanation": "The values differ across explicitly different schemes, financial years, applicant categories, policy versions, or jurisdictions; they are not treated as a direct contradiction.", "statements": _unique_statements(different_applicability)})
        if potentially_outdated:
            pair = potentially_outdated[0]
            findings.append({"metric": metric, "status": "potentially_outdated", "explanation": f"The values are associated with different {pair[2]} dates ({pair[3]} and {pair[4]}). The newer date may supersede older guidance, but supersession was not independently established.", "statements": _unique_statements([statement for entry in potentially_outdated for statement in entry[:2]])})
        if unresolved:
            findings.append({"metric": metric, "status": "unresolved", "explanation": "Different values were found, but available source or applicability metadata is insufficient to determine whether they conflict.", "statements": _unique_statements(unresolved)})
    return findings


def _unique_statements(statements: list[dict]) -> list[dict]:
    seen = set()
    output = []
    for item in statements:
        key = (item.get("document_id"), item.get("value"), tuple(item.get("pages", [])), item.get("passage"))
        if key not in seen:
            seen.add(key)
            output.append({key: value for key, value in item.items() if key not in {"context", "value_key"}})
    return output


def _number_values(text: str) -> set[Decimal]:
    values: set[Decimal] = set()
    multipliers = {"thousand": Decimal(1000), "lakh": Decimal(100000), "million": Decimal(1000000), "crore": Decimal(10000000), "billion": Decimal(1000000000)}
    for match in _NUMBER.finditer(text):
        try:
            number = Decimal(match.group(1).replace(",", ""))
            unit = (match.group(2) or "").casefold().rstrip("s")
            values.add(number * multipliers.get(unit, Decimal(1)))
        except (InvalidOperation, ValueError):
            return set()
    return values


def _term_key(term: str) -> str:
    term = term.casefold().strip("'-")
    for suffix in ("ies", "ing", "ed", "es", "s"):
        if len(term) > len(suffix) + 3 and term.endswith(suffix):
            return term[:-len(suffix)] + ("y" if suffix == "ies" else "")
    return term


def _claim_supported(text: str, cited_passages: list[dict]) -> bool:
    evidence = " ".join(item["text"] for item in cited_passages)
    claim_numbers = _number_values(text)
    evidence_numbers = _number_values(evidence)
    if claim_numbers and not claim_numbers.issubset(evidence_numbers):
        return False
    claim_words = {word.casefold() for word in _WORD.findall(text)}
    evidence_words = {word.casefold() for word in _WORD.findall(evidence)}
    # Polarity and eligibility modality are high-impact in financial guidance;
    # a broad lexical overlap must not erase a missing negation or qualifier.
    if not claim_words.intersection(_CRITICAL_TERMS).issubset(evidence_words):
        return False
    claim_terms = {_term_key(word) for word in claim_words if word not in _STOP_WORDS and len(word) > 2}
    evidence_terms = {_term_key(word) for word in evidence_words if word not in _STOP_WORDS and len(word) > 2}
    if not claim_terms:
        return False
    coverage = len(claim_terms & evidence_terms) / len(claim_terms)
    return coverage >= 0.65


def build_citations(passages: list[dict], sources: dict[str, dict]) -> list[dict]:
    citations = []
    seen = set()
    for item in passages:
        chunk_id = item.get("id")
        document_id = item.get("document_id")
        filename = item.get("filename")
        if not isinstance(chunk_id, str) or not chunk_id or chunk_id in seen or not isinstance(document_id, str) or not document_id or not isinstance(filename, str) or not filename:
            continue
        if not _is_current_verified(item):
            continue
        pages = _pages(item)
        if not pages or not isinstance(item.get("text"), str) or not item["text"].strip():
            continue
        seen.add(chunk_id)
        source = sources.get(item.get("source_id"), {})
        citations.append({
            "chunk_id": chunk_id,
            "document_id": document_id,
            "document": filename,
            "publisher": source.get("publisher") or item.get("publisher"),
            "source_url": item.get("source_url"),
            "pages": pages,
            "verification_status": "verified",
        })
    return citations


def salary_question_clarification(question: str, passages: list[dict]) -> dict | None:
    """Offer a cited clarification when evidence describes yearly benefits, not salary."""
    if not isinstance(question, str) or not _SALARY_QUESTION.search(question):
        return None
    # If the evidence actually discusses salary/pay, leave interpretation to
    # normal claim validation instead of relabeling it as scheme assistance.
    if any(_SALARY_QUESTION.search(item.get("text", "")) for item in passages if isinstance(item.get("text"), str)):
        return None
    for item in passages:
        text = item.get("text")
        if not isinstance(text, str) or not isinstance(item.get("id"), str):
            continue
        sentences = re.split(r"(?<=[.!?])\s+", text)
        candidate = next((sentence.strip() for sentence in sentences if _YEARLY_AMOUNT.search(sentence) and re.search(r"\b(?:scheme|assistance|support|benefit|released)\b", sentence, re.I)), None)
        if candidate:
            return {
                "passage": candidate,
                "chunk_id": item["id"],
                "answer": f"The retrieved verified passages don’t establish a salary figure. They state: “{candidate}” Did you mean this scheme’s yearly assistance, or a person’s annual salary?",
            }
    return None


def validate_generated_claims(result: dict, passages: list[dict], now: datetime | None = None) -> list[dict] | None:
    """Accept only explicit direct claims with conservative text/number support."""
    if not isinstance(result, dict) or result.get("insufficient") is not False:
        return None
    claims = result.get("claims")
    valid_passages = {item.get("id"): item for item in passages if isinstance(item.get("id"), str) and _is_current_verified(item, now) and _pages(item) and isinstance(item.get("text"), str) and item["text"].strip()}
    if not isinstance(claims, list) or not claims or not valid_passages:
        return None
    validated = []
    for claim in claims:
        if not isinstance(claim, dict):
            return None
        text = claim.get("text")
        references = claim.get("citations")
        claim_type = claim.get("type")
        if not isinstance(text, str) or not text.strip() or len(text) > 1200 or claim_type not in {"direct", "inference", "uncertain"}:
            return None
        if not isinstance(references, list) or not references or len(references) > 8 or any(not isinstance(ref, str) or ref not in valid_passages for ref in references):
            return None
        referenced = list(dict.fromkeys(references))
        cited_passages = [valid_passages[reference] for reference in referenced]
        if not _claim_supported(text, cited_passages) or detect_conflicts(cited_passages):
            return None
        if claim_type != "direct":
            return None
        validated.append({"text": text.strip(), "type": "direct", "citation_chunk_ids": referenced})
    return validated
