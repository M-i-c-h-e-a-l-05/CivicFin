
import pytest

from backend.app.verification.models import SourceRecord
from backend.app.verification.source_registry import SourceRegistry
from backend.app.retrieval.url_validator import (
    URLValidationError,
    validate_source_url,
)


@pytest.fixture
def registry():
    return SourceRegistry([
        SourceRecord(
            source_id="gov-example",
            publisher="Example Government",
            domains=("example.gov.in",),
            jurisdiction="India",
            description="Test source",
        )
    ])


def test_approved_url_returns_source(registry):
    source = validate_source_url(
        "https://example.gov.in/document.pdf",
        registry,
    )
    assert source.source_id == "gov-example"


@pytest.mark.parametrize("url", [
    "http://example.gov.in/document.pdf",
    "https://attacker.com/document.pdf",
    "https://example.gov.in.attacker.com/document.pdf",
    "https://user:pass@example.gov.in/document.pdf",
    "https://example.gov.in:8443/document.pdf",
    "https://127.0.0.1/document.pdf",
    "https://[::1]/document.pdf",
    "https://example.gov.in/document.pdf#fragment",
    " https://example.gov.in/document.pdf",
    "https://example.gov.in\\@attacker.com/document.pdf",
    "",
])
def test_reject_invalid_urls(registry, url):
    with pytest.raises(URLValidationError):
        validate_source_url(url, registry)


def test_reject_non_string_url(registry):
    with pytest.raises(URLValidationError):
        validate_source_url(None, registry)


def test_reject_oversized_url(registry):
    url = "https://example.gov.in/" + ("a" * 2050)

    with pytest.raises(URLValidationError):
        validate_source_url(url, registry)


def test_reject_control_characters(registry):
    with pytest.raises(URLValidationError):
        validate_source_url(
            "https://example.gov.in/\nmalicious.pdf",
            registry,
        )
