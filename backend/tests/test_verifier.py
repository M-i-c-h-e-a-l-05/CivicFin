from datetime import datetime, timezone

import pytest

from backend.app.verification.models import (
    DocumentChannel,
    SourceRecord,
    VerificationStatus,
)
from backend.app.verification.provenance import (
    ProvenanceRecord,
    calculate_file_hash,
)
from backend.app.verification.source_registry import SourceRegistry
from backend.app.verification.verifier import verify_document


@pytest.fixture
def registry():
    return SourceRegistry([
        SourceRecord(
            source_id="gov-india",
            publisher="Government of India",
            domains=("india.gov.in", "gov.in"),
            jurisdiction="India",
            description="Approved government sources",
        )
    ])


@pytest.fixture
def document_file(tmp_path):
    path = tmp_path / "document.pdf"
    path.write_bytes(b"Sample government document")
    return path


def make_provenance(
    document_file,
    source_id="gov-india",
    original_url="https://india.gov.in/document",
    final_url="https://india.gov.in/document.pdf",
    channel=DocumentChannel.OFFICIAL_RETRIEVAL,
):
    return ProvenanceRecord(
        document_id="document-001",
        channel=channel,
        original_filename="document.pdf",
        file_hash=calculate_file_hash(document_file),
        received_at=datetime.now(timezone.utc),
        source_id=source_id,
        original_url=original_url,
        final_url=final_url,
    )


def test_verified_official_document(registry, document_file):
    provenance = make_provenance(document_file)

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.VERIFIED
    assert result.source_id == "gov-india"


def test_reject_unknown_source_id(registry, document_file):
    provenance = make_provenance(
        document_file,
        source_id="fake-source",
    )

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.REJECTED


def test_reject_unapproved_original_url(registry, document_file):
    provenance = make_provenance(
        document_file,
        original_url="https://fake-government.example/document",
    )

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.REJECTED


def test_reject_unapproved_final_url(registry, document_file):
    provenance = make_provenance(
        document_file,
        final_url="https://attacker.example/document.pdf",
    )

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.REJECTED


def test_reject_source_id_url_mismatch(registry, document_file):
    provenance = make_provenance(
        document_file,
        source_id="gov-india",
        original_url="https://india.gov.in/document",
        final_url="https://unrelated.example/document.pdf",
    )

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.REJECTED


def test_reject_modified_file(registry, document_file):
    provenance = make_provenance(document_file)

    document_file.write_bytes(b"Modified document contents")

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.REJECTED
    assert "hash mismatch" in result.reason.lower()


def test_quarantine_missing_file(registry, document_file, tmp_path):
    provenance = make_provenance(document_file)
    missing_file = tmp_path / "missing.pdf"

    result = verify_document(provenance, missing_file, registry)

    assert result.status == VerificationStatus.QUARANTINED


def test_user_upload_is_never_automatically_verified(
    registry,
    document_file,
):
    provenance = make_provenance(
        document_file,
        channel=DocumentChannel.USER_UPLOAD,
        source_id=None,
        original_url=None,
        final_url=None,
    )

    result = verify_document(provenance, document_file, registry)

    assert result.status == VerificationStatus.QUARANTINED


def test_verification_result_has_timestamp(registry, document_file):
    provenance = make_provenance(document_file)

    result = verify_document(provenance, document_file, registry)

    assert result.checked_at.tzinfo is not None


def test_reject_non_provenance_input(registry, document_file):
    with pytest.raises(TypeError):
        verify_document(
            {"document_id": "forged"},
            document_file,
            registry,
        )