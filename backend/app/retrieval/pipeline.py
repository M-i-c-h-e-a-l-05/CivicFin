
import hmac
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
    DocumentChannel,
    SourceRecord,
    VerificationResult,
    VerificationStatus,
)
from backend.app.verification.provenance import (
    ProvenanceRecord,
    calculate_file_hash,
    create_provenance_record,
)
from backend.app.verification.source_registry import SourceRegistry
from backend.app.verification.verifier import verify_document
from datetime import datetime, timezone

from backend.app.verification.provenance import (
    ProvenanceRecord,
    calculate_file_hash,
)

class RetrievalPipelineError(Exception):
    """Raised when retrieval or integrity validation fails."""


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
    Retrieve an approved government PDF and process it securely.

    Trust is established using:
    1. Approved source URL validation.
    2. Secure PDF download.
    3. Download hash verification.
    4. Secure storage.
    5. Comparison of original and stored file contents.
    6. Source provenance verification.
    7. PDF extraction and chunking.

    Only verified documents produce trusted chunks.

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

    if (
        not isinstance(chunk_size, int)
        or isinstance(chunk_size, bool)
        or not isinstance(overlap, int)
        or isinstance(overlap, bool)
        or chunk_size <= 0
        or overlap < 0
        or overlap >= chunk_size
    ):
        raise ValueError("Invalid chunking configuration.")

    # 1. Validate the URL before making a network request.
    source = validate_source_url(url, registry)

    downloaded: DownloadedPDF | None = None

    try:
        # 2. Download the PDF.
        downloaded = await download_pdf(
            client=client,
            url=url,
            temp_dir=temp_dir,
        )

        # 3. Recalculate the original download hash.
        # Do not rely exclusively on metadata supplied by the downloader.
        original_hash = calculate_file_hash(downloaded.path)

        if not hmac.compare_digest(
            original_hash,
            downloaded.sha256,
        ):
            raise RetrievalPipelineError(
                "Downloaded PDF hash does not match download metadata."
            )

        # 4. Store the document.
        stored = storage.store(downloaded)

        # 5. Create provenance from the ORIGINAL downloaded file.
        # This is critical: never establish the expected hash from the
        # stored copy that is about to be verified.
        provenance = ProvenanceRecord(
            document_id=stored.document_id,
            channel=DocumentChannel.OFFICIAL_RETRIEVAL,
            original_filename="government-document.pdf",
            file_hash=original_hash,
            received_at=datetime.now(timezone.utc),
            source_id=source.source_id,
            original_url=url,
            final_url=url,
        )

        # 6. Verify the stored copy against original-download provenance.
        verification = verify_document(
            provenance=provenance,
            file_path=stored.path,
            registry=registry,
        )

        # 7. Do not extract or create chunks unless verification succeeds.
        if verification.status != VerificationStatus.VERIFIED:
            return RetrievalResult(
                source=source,
                stored_document=stored,
                provenance=provenance,
                verification=verification,
                extracted_document=None,
                chunks=(),
            )

        # 8. Extract the verified stored PDF.
        extracted = extract_pdf(stored.path)

        extracted.verification_status = (
            VerificationStatus.VERIFIED.value
        )

        # 9. Chunk the extracted document.
        chunks = chunk_document(
            extracted,
            chunk_size=chunk_size,
            overlap=overlap,
        )

        # 10. Preserve the verification state on every chunk.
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
        # 11. Remove the temporary download on success or failure.
        if downloaded is not None:
            downloaded.path.unlink(missing_ok=True)
