
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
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
)
from backend.app.verification.source_registry import SourceRegistry
from backend.app.verification.verifier import verify_document


class RetrievalPipelineError(Exception):
    """Raised when secure retrieval or ingestion fails."""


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
    Retrieve, quarantine, verify, and ingest an approved government PDF.

    Unverified documents remain in quarantine. Only documents that pass
    provenance and integrity verification are copied into trusted storage
    and extracted into verified chunks.
    """

    if not isinstance(client, SafeHTTPClient):
        raise TypeError("client must be a SafeHTTPClient.")

    if not isinstance(registry, SourceRegistry):
        raise TypeError("registry must be a SourceRegistry.")

    if not isinstance(storage, SecureDocumentStorage):
        raise TypeError("storage must be a SecureDocumentStorage.")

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

    source = validate_source_url(url, registry)
    downloaded: DownloadedPDF | None = None

    try:
        # 1. Download from the approved source.
        downloaded = await download_pdf(
            client=client,
            url=url,
            temp_dir=temp_dir,
        )

        # 2. Independently calculate the downloaded file hash.
        original_hash = calculate_file_hash(downloaded.path)

        if not hmac.compare_digest(
            original_hash,
            downloaded.sha256,
        ):
            raise RetrievalPipelineError(
                "Downloaded PDF hash does not match download metadata."
            )

        # 3. Store the file in quarantine before verification.
        quarantined = storage.store_quarantined(downloaded)

        # 4. Build provenance using the original download hash.
        provenance = ProvenanceRecord(
            # Storage is content-addressed, but database records are not:
            # the same verified PDF can be retrieved by multiple users or
            # more than once. Keep the digest exclusively as integrity data.
            document_id=secrets.token_hex(16),
            channel=DocumentChannel.OFFICIAL_RETRIEVAL,
            original_filename="government-document.pdf",
            file_hash=original_hash,
            received_at=datetime.now(timezone.utc),
            source_id=source.source_id,
            original_url=url,
            final_url=url,
        )

        # 5. Verify the quarantined copy.
        verification = verify_document(
            provenance=provenance,
            file_path=quarantined.path,
            registry=registry,
        )

        # 6. Rejected documents stay in quarantine.
        if verification.status != VerificationStatus.VERIFIED:
            return RetrievalResult(
                source=source,
                stored_document=quarantined,
                provenance=provenance,
                verification=verification,
                extracted_document=None,
                chunks=(),
            )

        # 7. Recheck the quarantined file immediately before promotion.
        quarantine_hash = calculate_file_hash(quarantined.path)

        if not hmac.compare_digest(
            quarantine_hash,
            original_hash,
        ):
            raise RetrievalPipelineError(
                "Quarantined document changed after verification."
            )

        # 8. Promote the verified document into trusted storage.
        trusted_download = DownloadedPDF(
            path=quarantined.path,
            size=quarantined.size,
            sha256=quarantined.sha256,
        )

        trusted_document = storage.store(trusted_download)

        # 9. Confirm the trusted copy matches the verified bytes.
        trusted_hash = calculate_file_hash(trusted_document.path)

        if not hmac.compare_digest(
            trusted_hash,
            original_hash,
        ):
            raise RetrievalPipelineError(
                "Trusted document failed post-promotion integrity validation."
            )

        # 10. Extract only from the trusted stored copy.
        extracted = extract_pdf(trusted_document.path)
        # The extractor's ID is derived from the file hash. Chunks need the
        # unique database document ID so identical PDFs do not collide.
        extracted.document_id = provenance.document_id
        extracted.verification_status = VerificationStatus.VERIFIED.value

        # 11. Create chunks only after successful verification.
        chunks = chunk_document(
            extracted,
            chunk_size=chunk_size,
            overlap=overlap,
        )

        for chunk in chunks:
            chunk.verification_status = VerificationStatus.VERIFIED.value

        return RetrievalResult(
            source=source,
            stored_document=trusted_document,
            provenance=provenance,
            verification=verification,
            extracted_document=extracted,
            chunks=tuple(chunks),
        )

    finally:
        # Remove the temporary download; retain quarantine separately.
        if downloaded is not None:
            try:
                downloaded.path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
