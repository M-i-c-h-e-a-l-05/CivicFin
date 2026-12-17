import hashlib
from datetime import datetime, timezone

import pytest

from backend.app.verification.models import DocumentChannel
from backend.app.verification.provenance import (
    ProvenanceError,
    ProvenanceRecord,
    calculate_file_hash,
    create_provenance_record,
    sanitize_url,
)


def test_file_hash(tmp_path):
    path = tmp_path / "document.pdf"
    path.write_bytes(b"CivicFin document")

    expected = hashlib.sha256(b"CivicFin document").hexdigest()

    assert calculate_file_hash(path) == expected


def test_missing_file_hash():
    with pytest.raises(ProvenanceError):
        calculate_file_hash("missing.pdf")


def test_sanitize_url_removes_query_and_fragment():
    result = sanitize_url(
        "https://example.gov.in/document.pdf?token=secret#section"
    )

    assert result == "https://example.gov.in/document.pdf"


def test_sanitize_url_rejects_http():
    with pytest.raises(ProvenanceError):
        sanitize_url("http://example.gov.in/document.pdf")


def test_sanitize_url_rejects_credentials():
    with pytest.raises(ProvenanceError):
        sanitize_url("https://user:password@example.gov.in/file.pdf")


def test_user_upload_provenance(tmp_path):
    path = tmp_path / "document.pdf"
    path.write_bytes(b"test document")

    record = create_provenance_record(
        document_id="doc-001",
        channel=DocumentChannel.USER_UPLOAD,
        file_path=path,
        original_filename="document.pdf",
    )

    assert record.channel == DocumentChannel.USER_UPLOAD
    assert record.source_id is None
    assert len(record.file_hash) == 64


def test_official_retrieval_provenance(tmp_path):
    path = tmp_path / "official.pdf"
    path.write_bytes(b"official test document")

    record = create_provenance_record(
        document_id="doc-002",
        channel=DocumentChannel.OFFICIAL_RETRIEVAL,
        file_path=path,
        original_filename="official.pdf",
        source_id="gov-example",
        original_url="https://example.gov.in/original.pdf?token=secret",
        final_url="https://example.gov.in/final.pdf",
    )

    assert record.source_id == "gov-example"
    assert "token" not in record.original_url


def test_reject_official_record_without_source():
    with pytest.raises(ProvenanceError):
        ProvenanceRecord(
            document_id="doc-003",
            channel=DocumentChannel.OFFICIAL_RETRIEVAL,
            original_filename="file.pdf",
            file_hash="a" * 64,
            received_at=datetime.now(timezone.utc),
        )


def test_reject_invalid_hash():
    with pytest.raises(ProvenanceError):
        ProvenanceRecord(
            document_id="doc-004",
            channel=DocumentChannel.USER_UPLOAD,
            original_filename="file.pdf",
            file_hash="invalid",
            received_at=datetime.now(timezone.utc),
        )


def test_reject_naive_timestamp():
    with pytest.raises(ProvenanceError):
        ProvenanceRecord(
            document_id="doc-005",
            channel=DocumentChannel.USER_UPLOAD,
            original_filename="file.pdf",
            file_hash="a" * 64,
            received_at=datetime.now(),
        )


def test_user_upload_cannot_claim_official_source():
    with pytest.raises(ProvenanceError):
        ProvenanceRecord(
            document_id="doc-006",
            channel=DocumentChannel.USER_UPLOAD,
            original_filename="file.pdf",
            file_hash="a" * 64,
            received_at=datetime.now(timezone.utc),
            source_id="gov-example",
        )