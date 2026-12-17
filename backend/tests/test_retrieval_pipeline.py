
import hashlib
from datetime import datetime, timezone

import pymupdf
import pytest

from backend.app.ingestion.pdf_extractor import PDFExtractionError
from backend.app.retrieval import pipeline as pipeline_module
from backend.app.retrieval.pdf_downloader import (
    DownloadedPDF,
    PDFDownloadError,
)
from backend.app.retrieval.pipeline import retrieve_and_ingest
from backend.app.retrieval.safe_transport import SafeHTTPClient
from backend.app.retrieval.secure_storage import SecureDocumentStorage
from backend.app.retrieval.url_validator import URLValidationError
from backend.app.verification.models import (
    SourceRecord,
    VerificationResult,
    VerificationStatus,
)
from backend.app.verification.source_registry import SourceRegistry


APPROVED_URL = "https://india.gov.in/document.pdf"
UNAPPROVED_URL = "https://attacker.example/document.pdf"


# ---------------------------------------------------------
# Fixtures
# ---------------------------------------------------------

@pytest.fixture
def registry():
    return SourceRegistry([
        SourceRecord(
            source_id="gov-india",
            publisher="Government of India",
            domains=("india.gov.in",),
            jurisdiction="India",
            description="Approved government source",
        )
    ])


@pytest.fixture
def storage(tmp_path):
    return SecureDocumentStorage(tmp_path / "secure")


@pytest.fixture
def storage_dir(tmp_path):
    return tmp_path / "secure"


@pytest.fixture
def pdf_file(tmp_path):
    """Generate a structurally valid PDF for testing."""

    path = tmp_path / "download.pdf"

    document = pymupdf.open()

    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Government of India - CivicFin integration test.",
    )
    page.insert_text(
        (72, 100),
        "This document contains verified financial information.",
    )

    document.save(path)
    document.close()

    return path


@pytest.fixture
def client(registry):
    return SafeHTTPClient(registry)


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def make_downloaded_pdf(path):
    """Create download metadata from an existing PDF."""

    content = path.read_bytes()

    return DownloadedPDF(
        path=path,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )


def make_verified_result(**kwargs):
    """Mock successful verification."""

    provenance = kwargs["provenance"]

    return VerificationResult(
        document_id=provenance.document_id,
        status=VerificationStatus.VERIFIED,
        reason="Source and file integrity verified.",
        checked_at=datetime.now(timezone.utc),
        source_id=provenance.source_id,
    )


def make_rejected_result(**kwargs):
    """Mock rejected verification."""

    provenance = kwargs["provenance"]

    return VerificationResult(
        document_id=provenance.document_id,
        status=VerificationStatus.REJECTED,
        reason="Rejected for integration testing.",
        checked_at=datetime.now(timezone.utc),
        source_id=provenance.source_id,
    )


# ---------------------------------------------------------
# URL validation
# ---------------------------------------------------------

@pytest.mark.anyio
async def test_unapproved_url_rejected_before_download(
    registry,
    storage,
    client,
    monkeypatch,
):
    """An unapproved URL must never reach the downloader."""

    async def unexpected_download(**kwargs):
        pytest.fail("Download must not be attempted.")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        unexpected_download,
    )

    async with client:
        with pytest.raises(URLValidationError):
            await retrieve_and_ingest(
                UNAPPROVED_URL,
                client,
                registry,
                storage,
            )


@pytest.mark.anyio
async def test_pipeline_rejects_unregistered_source(
    tmp_path,
    monkeypatch,
):
    """An unregistered source must be rejected before downloading."""

    registry = SourceRegistry([
        SourceRecord(
            source_id="different-source",
            publisher="Different Government Publisher",
            domains=("other.gov.in",),
            jurisdiction="India",
            description="Different approved source",
        )
    ])

    storage = SecureDocumentStorage(tmp_path / "secure")
    client = SafeHTTPClient(registry)

    async def unexpected_download(**kwargs):
        pytest.fail("Unregistered source must never be downloaded.")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        unexpected_download,
    )

    async with client:
        with pytest.raises(URLValidationError):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )


# ---------------------------------------------------------
# Verification gate
# ---------------------------------------------------------

@pytest.mark.anyio
async def test_verification_failure_produces_no_chunks(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """Rejected documents must not produce trusted chunks."""

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        pipeline_module,
        "verify_document",
        make_rejected_result,
    )

    async with client:
        result = await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert result.verification.status == VerificationStatus.REJECTED
    assert result.is_trusted is False
    assert result.chunks == ()
    assert result.extracted_document is None


@pytest.mark.anyio
async def test_successful_retrieval_generates_verified_chunks(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """Verified documents should produce verified chunks."""

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        pipeline_module,
        "verify_document",
        make_verified_result,
    )

    async with client:
        result = await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
            chunk_size=100,
            overlap=10,
        )

    assert result.verification.status == VerificationStatus.VERIFIED
    assert result.is_trusted is True
    assert result.extracted_document is not None
    assert len(result.chunks) > 0

    assert result.extracted_document.verification_status == "verified"

    for chunk in result.chunks:
        assert chunk.verification_status == "verified"
        assert chunk.text.strip()


@pytest.mark.anyio
async def test_pipeline_uses_real_provenance_verifier(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """The real verifier should accept an unchanged approved document."""

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    # Deliberately do not mock verify_document.

    async with client:
        result = await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert result.verification.status == VerificationStatus.VERIFIED
    assert result.is_trusted is True
    assert result.extracted_document is not None
    assert len(result.chunks) > 0


# ---------------------------------------------------------
# Storage integrity
# ---------------------------------------------------------

@pytest.mark.anyio
async def test_pipeline_rejects_modified_stored_document(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """
    Modification during storage must be detected by the real verifier.

    Provenance must be based on the original downloaded PDF,
    not on the modified stored copy.
    """

    original_store = storage.store

    def tampering_store(downloaded):
        stored = original_store(downloaded)

        # Simulate a file modification after storage.
        stored.path.chmod(0o600)
        stored.path.write_bytes(b"%PDF-MODIFIED CONTENT")

        return stored

    monkeypatch.setattr(
        storage,
        "store",
        tampering_store,
    )

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    # Use the real verifier.
    async with client:
        result = await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert result.verification.status == VerificationStatus.REJECTED
    assert "hash mismatch" in result.verification.reason.lower()
    assert result.is_trusted is False
    assert result.chunks == ()
    assert result.extracted_document is None


@pytest.mark.anyio
async def test_download_hash_metadata_mismatch_is_rejected(
    registry,
    storage,
    storage_dir,
    client,
    pdf_file,
    monkeypatch,
):
    """Incorrect downloader hash metadata must stop the pipeline."""

    async def fake_download(**kwargs):
        downloaded = make_downloaded_pdf(pdf_file)

        return DownloadedPDF(
            path=downloaded.path,
            size=downloaded.size,
            sha256="0" * 64,
        )

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    async with client:
        with pytest.raises(
            pipeline_module.RetrievalPipelineError,
            match="hash",
        ):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )

    assert not list(storage_dir.rglob("*.pdf"))


# ---------------------------------------------------------
# Temporary-file cleanup
# ---------------------------------------------------------

@pytest.mark.anyio
async def test_downloaded_temporary_file_is_deleted(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        pipeline_module,
        "verify_document",
        make_rejected_result,
    )

    async with client:
        await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert not pdf_file.exists()


@pytest.mark.anyio
async def test_storage_failure_still_cleans_temporary_file(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    def fail_storage(*args, **kwargs):
        raise OSError("Simulated storage failure")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        storage,
        "store",
        fail_storage,
    )

    async with client:
        with pytest.raises(OSError):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )

    assert not pdf_file.exists()


@pytest.mark.anyio
async def test_download_failure_does_not_create_stored_document(
    registry,
    storage,
    client,
    monkeypatch,
    storage_dir,
):
    async def fail_download(**kwargs):
        raise PDFDownloadError("Simulated download failure")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fail_download,
    )

    async with client:
        with pytest.raises(PDFDownloadError):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )

    assert not list(storage_dir.rglob("*.pdf"))


# ---------------------------------------------------------
# PDF extraction failure
# ---------------------------------------------------------

@pytest.mark.anyio
async def test_extraction_failure_does_not_return_trusted_chunks(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """Extraction failure must not return any trusted chunks."""

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    def fail_extraction(*args, **kwargs):
        raise PDFExtractionError("Simulated extraction failure")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        pipeline_module,
        "verify_document",
        make_verified_result,
    )

    monkeypatch.setattr(
        pipeline_module,
        "extract_pdf",
        fail_extraction,
    )

    async with client:
        with pytest.raises(PDFExtractionError):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )
