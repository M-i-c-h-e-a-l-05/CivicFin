import pytest

from backend.app.verification.models import SourceRecord
from backend.app.verification.source_registry import (
    SourceRegistry,
    SourceRegistryError,
)


@pytest.fixture
def registry():
    source = SourceRecord(
        source_id="gov-example",
        publisher="Example Government Publisher",
        domains=("example.gov.in",),
        jurisdiction="India",
        description="Test source",
    )

    return SourceRegistry([source])


def test_approved_https_domain(registry):
    assert registry.is_approved_url(
        "https://example.gov.in/document.pdf"
    )


def test_reject_unapproved_domain(registry):
    assert not registry.is_approved_url(
        "https://unknown.gov.in/document.pdf"
    )


def test_reject_lookalike_domain(registry):
    assert not registry.is_approved_url(
        "https://example.gov.in.attacker.com/document.pdf"
    )


def test_reject_http(registry):
    assert not registry.is_approved_url(
        "http://example.gov.in/document.pdf"
    )


def test_reject_credentials_in_url(registry):
    assert not registry.is_approved_url(
        "https://user:password@example.gov.in/document.pdf"
    )


def test_reject_unapproved_port(registry):
    assert not registry.is_approved_url(
        "https://example.gov.in:8443/document.pdf"
    )


def test_domain_matching_is_case_insensitive(registry):
    assert registry.is_approved_url(
        "https://EXAMPLE.GOV.IN/document.pdf"
    )


def test_domain_trailing_dot_is_normalized(registry):
    assert registry.is_approved_url(
        "https://example.gov.in./document.pdf"
    )


def test_duplicate_source_rejected(registry):
    duplicate = SourceRecord(
        source_id="gov-example",
        publisher="Another Publisher",
        domains=("another.gov.in",),
        jurisdiction="India",
        description="Duplicate source",
    )

    with pytest.raises(SourceRegistryError):
        registry.register(duplicate)


def test_duplicate_domain_rejected(registry):
    duplicate = SourceRecord(
        source_id="another-source",
        publisher="Another Publisher",
        domains=("example.gov.in",),
        jurisdiction="India",
        description="Duplicate domain",
    )

    with pytest.raises(SourceRegistryError):
        registry.register(duplicate)


def test_inactive_source_rejected():
    source = SourceRecord(
        source_id="inactive",
        publisher="Inactive Publisher",
        domains=("inactive.gov.in",),
        jurisdiction="India",
        description="Inactive source",
        active=False,
    )

    with pytest.raises(SourceRegistryError):
        SourceRegistry([source])


def test_malformed_url_rejected(registry):
    assert not registry.is_approved_url("not-a-url")