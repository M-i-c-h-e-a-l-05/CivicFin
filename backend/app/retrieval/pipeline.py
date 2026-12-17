
from dataclasses import dataclass
from pathlib import Path

from backend.app.ingestion.chunker import (
    DocumentChunk,
    chunk_document,
)
from backend.app.ingestion.pdf_extractor import (
    ExtractedDocument,
    extract_pdf,
)
from backend.app.retrieval.pdf_downloader import (
    DownloadedPDF,
    download_pdf,
)
from backend.app.retrieval.safe_transport import SafeHTTPClient
from backend.app.retrieval.secure_storage import (
    SecureDocumentStorage,
    StoredDocument,
)
from backend.app.retrieval.url_validator import validate_source_url
from backend.app.verification.models import (
    SourceRecord,
    VerificationResult,
    VerificationStatus,
)
from backend.app.verification.provenance import (
    ProvenanceRecord,
    create_provenance_record,
)
from backend.app.verification.source_registry import SourceRegistry
from backend.app.verification.verifier import verify_document

from backend.app.verification.models import (
    DocumentChannel,
    SourceRecord,
    VerificationResult,
    VerificationStatus,
)


class RetrievalPipelineError(Exception):
    """Raised when the retrieval and ingestion pipeline fails."""


@dataclass(frozen=True)
class RetrievalResult:
    source: SourceRecord
    stored_document: StoredDocument
    provenance: ProvenanceRecord
    verification: VerificationResult
    extracted_document: ExtractedDocument | None
    chunks: tuple[DocumentChunk, ...]

    @property
    def is_trusted(self) -> bool:
        return self.verification.status == VerificationStatus.VERIFIED


async def retrieve_and_ingest(
    url: str,
    client: SafeHTTPClient,
    registry: SourceRegistry,
    storage: SecureDocumentStorage,
    chunk_size: int = 1000,
    overlap: int = 150,
    temp_dir: str | Path | None = None,
) -> RetrievalResult:
    """
    Retrieve an approved government PDF and process it through
    verification and ingestion.

    Only independently verified documents produce trusted chunks.

    The caller owns the SafeHTTPClient lifecycle.
    """

    if not isinstance(client, SafeHTTPClient):
        raise TypeError("client must be a SafeHTTPClient.")

    if not isinstance(registry, SourceRegistry):
        raise TypeError("registry must be a SourceRegistry.")

    if not isinstance(storage, SecureDocumentStorage):
        raise TypeError(
            "storage must be a SecureDocumentStorage."
        )

    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Invalid chunking configuration.")

    # 1. Validate the URL before making a network request.
    source = validate_source_url(url, registry)

    downloaded: DownloadedPDF | None = None

    try:
        # 2. Download and validate the PDF.
        downloaded = await download_pdf(
            client=client,
            url=url,
            temp_dir=temp_dir,
        )

        # 3. Move the downloaded file into secure storage.
        stored = storage.store(downloaded)

        # 4. Create provenance using the stored file.
        # Redirects are currently disabled, so both URLs are identical.
        provenance = create_provenance_record(
            document_id=stored.document_id,
            channel=DocumentChannel.OFFICIAL_RETRIEVAL,
            file_path=stored.path,
            original_filename="government-document.pdf",
            source_id=source.source_id,
            original_url=url,
            final_url=url,
        )

        # 5. Verify source provenance and actual file integrity.
        verification = verify_document(
            provenance=provenance,
            file_path=stored.path,
            registry=registry,
        )

        # 6. Never extract or create trusted chunks if verification fails.
        if verification.status != VerificationStatus.VERIFIED:
            return RetrievalResult(
                source=source,
                stored_document=stored,
                provenance=provenance,
                verification=verification,
                extracted_document=None,
                chunks=(),
            )

        # 7. Extract only verified documents.
        extracted = extract_pdf(stored.path)

        extracted.verification_status = (
            VerificationStatus.VERIFIED.value
        )

        # 8. Generate chunks.
        chunks = chunk_document(
            extracted,
            chunk_size=chunk_size,
            overlap=overlap,
        )

        # 9. Preserve verification status on every chunk.
        for chunk in chunks:
            chunk.verification_status = (
                VerificationStatus.VERIFIED.value
            )

        return RetrievalResult(
            source=source,
            stored_document=stored,
            provenance=provenance,
            verification=verification,
            extracted_document=extracted,
            chunks=tuple(chunks),
        )

    finally:
        # The temporary download is no longer needed after storage.
        if downloaded is not None:
            downloaded.path.unlink(missing_ok=True)
