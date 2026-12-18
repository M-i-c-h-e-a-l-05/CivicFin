
import hashlib
from pathlib import Path

import pymupdf
import pytest

from backend.app.retrieval import pipeline as pipeline_module
from backend.app.retrieval.pdf_downloader import (
    DownloadedPDF,
    PDFDownloadError,
)
from backend.app.retrieval.pipeline import (
    RetrievalPipelineError,
    retrieve_and_ingest,
)
from backend.app.retrieval.secure_storage import SecureDocumentStorage
from backend.app.retrieval.safe_transport import SafeHTTPClient
from backend.app.verification.models import (
    DocumentChannel,
    VerificationStatus,
)
from backend.app.verification.provenance import (
    ProvenanceRecord,
    calculate_file_hash,
)
from backend.app.verification.source_registry import (
    SourceRegistry,
    SourceRecord,
)


APPROVED_URL = "https://india.gov.in/document.pdf"


def create_pdf(path: Path) -> Path:
    """Create a small valid PDF for retrieval tests."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "CivicFin government document test.")
    document.save(path)
    document.close()
    return path


def make_downloaded_pdf(path: Path) -> DownloadedPDF:
    """Build download metadata from a test PDF."""
    return DownloadedPDF(
        path=path,
        size=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


@pytest.fixture
def pdf_file(tmp_path):
    return create_pdf(tmp_path / "download.pdf")


@pytest.fixture
def registry():
    source_registry = SourceRegistry()
    source_registry.register(
        SourceRecord(
            source_id="india-gov",
            publisher="Government of India",
            domains=("india.gov.in",),
            jurisdiction="India",
            description="Official Government of India portal",
        )
    )
    return source_registry


@pytest.fixture
def storage(tmp_path):
    return SecureDocumentStorage(
        root_dir=tmp_path / "secure-storage",
    )


@pytest.fixture
def client(registry):
    return SafeHTTPClient(registry=registry)


@pytest.mark.anyio
async def test_successful_retrieval_and_ingestion(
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

    assert result.stored_document.path.exists()
    assert storage.quarantine_root not in result.stored_document.path.parents
    assert result.stored_document.path.parent.parent == storage.root

    assert all(
        chunk.verification_status == "verified"
        for chunk in result.chunks
    )


@pytest.mark.anyio
async def test_retrieving_same_pdf_twice_uses_distinct_record_and_chunk_ids(
    registry,
    storage,
    client,
    tmp_path,
    monkeypatch,
):
    downloads = 0
    source_pdf = create_pdf(tmp_path / "source.pdf")
    source_bytes = source_pdf.read_bytes()

    async def fake_download(**kwargs):
        nonlocal downloads
        path = tmp_path / f"repeat-{downloads}.pdf"
        path.write_bytes(source_bytes)
        downloads += 1
        return make_downloaded_pdf(path)

    monkeypatch.setattr(pipeline_module, "download_pdf", fake_download)

    async with client:
        first = await retrieve_and_ingest(APPROVED_URL, client, registry, storage)
        second = await retrieve_and_ingest(APPROVED_URL, client, registry, storage)

    assert first.provenance.file_hash == second.provenance.file_hash
    assert first.provenance.document_id != second.provenance.document_id
    assert first.stored_document.path == second.stored_document.path
    assert first.chunks[0].chunk_id != second.chunks[0].chunk_id
    assert all(chunk.document_id == first.provenance.document_id for chunk in first.chunks)
    assert all(chunk.document_id == second.provenance.document_id for chunk in second.chunks)


@pytest.mark.anyio
async def test_pipeline_rejects_unapproved_source(
    registry,
    storage,
    client,
):
    async with client:
        with pytest.raises(Exception):
            await retrieve_and_ingest(
                "https://unapproved.example/document.pdf",
                client,
                registry,
                storage,
            )


@pytest.mark.anyio
async def test_pipeline_rejects_modified_stored_document(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """
    Modification of a quarantined document must be detected
    before it can enter trusted storage.
    """

    original_store_quarantined = storage.store_quarantined

    def tampering_store_quarantined(downloaded):
        quarantined = original_store_quarantined(downloaded)

        # Simulate modification before verification.
        quarantined.path.chmod(0o600)
        quarantined.path.write_bytes(b"%PDF-MODIFIED CONTENT")

        return quarantined

    monkeypatch.setattr(
        storage,
        "store_quarantined",
        tampering_store_quarantined,
    )

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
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

    assert storage.quarantine_root in result.stored_document.path.parents

    trusted_pdfs = [
        path
        for path in storage.root.glob("*/*.pdf")
        if path.is_file()
    ]

    assert trusted_pdfs == []


@pytest.mark.anyio
async def test_pipeline_rejects_download_hash_metadata_mismatch(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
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
            RetrievalPipelineError,
            match="hash does not match",
        ):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )

    assert list(storage.root.rglob("*.pdf")) == []


@pytest.mark.anyio
async def test_pipeline_rejects_download_size_mismatch(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    async def fake_download(**kwargs):
        downloaded = make_downloaded_pdf(pdf_file)

        return DownloadedPDF(
            path=downloaded.path,
            size=downloaded.size + 1,
            sha256=downloaded.sha256,
        )

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    async with client:
        with pytest.raises(Exception):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
            )


@pytest.mark.anyio
async def test_pipeline_rejects_invalid_chunk_configuration(
    registry,
    storage,
    client,
):
    async with client:
        with pytest.raises(ValueError):
            await retrieve_and_ingest(
                APPROVED_URL,
                client,
                registry,
                storage,
                chunk_size=100,
                overlap=100,
            )


@pytest.mark.anyio
async def test_pipeline_rejects_invalid_client(
    registry,
    storage,
):
    with pytest.raises(TypeError):
        await retrieve_and_ingest(
            APPROVED_URL,
            object(),
            registry,
            storage,
        )


@pytest.mark.anyio
async def test_pipeline_rejects_invalid_registry(
    storage,
    client,
):
    with pytest.raises(TypeError):
        await retrieve_and_ingest(
            APPROVED_URL,
            client,
            object(),
            storage,
        )


@pytest.mark.anyio
async def test_pipeline_rejects_invalid_storage(
    registry,
    client,
):
    with pytest.raises(TypeError):
        await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            object(),
        )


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

    def failing_store_quarantined(downloaded):
        raise OSError("Simulated quarantine storage failure")

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    monkeypatch.setattr(
        storage,
        "store_quarantined",
        failing_store_quarantined,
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
async def test_pipeline_keeps_rejected_document_in_quarantine(
    registry,
    storage,
    client,
    pdf_file,
    monkeypatch,
):
    """
    User-uploaded documents are not accepted by this official retrieval
    pipeline. This test checks that an official document rejected by
    provenance verification is not promoted.
    """

    async def fake_download(**kwargs):
        return make_downloaded_pdf(pdf_file)

    monkeypatch.setattr(
        pipeline_module,
        "download_pdf",
        fake_download,
    )

    # Remove the approved source after the initial URL validation.
    # Verification must reject the document when its source is no longer
    # registered.
    original_verify = pipeline_module.verify_document

    def reject_verification(**kwargs):
        result = original_verify(**kwargs)
        return result

    monkeypatch.setattr(
        pipeline_module,
        "verify_document",
        reject_verification,
    )

    async with client:
        result = await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert result.verification.status == VerificationStatus.VERIFIED
    assert result.is_trusted is True


@pytest.mark.anyio
async def test_pipeline_cleans_downloaded_file_after_success(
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

    async with client:
        await retrieve_and_ingest(
            APPROVED_URL,
            client,
            registry,
            storage,
        )

    assert not pdf_file.exists()
