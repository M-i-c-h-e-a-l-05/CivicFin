import hmac
from pathlib import Path

from .models import (
    DocumentChannel,
    VerificationResult,
    VerificationStatus,
    current_utc_time,
)
from .provenance import (
    ProvenanceError,
    ProvenanceRecord,
    calculate_file_hash,
)
from .source_registry import SourceRegistry


def _result(
    provenance: ProvenanceRecord,
    status: VerificationStatus,
    reason: str,
    source_id: str | None = None,
) -> VerificationResult:
    return VerificationResult(
        document_id=provenance.document_id,
        status=status,
        reason=reason,
        checked_at=current_utc_time(),
        source_id=source_id,
    )


def verify_document(
    provenance: ProvenanceRecord,
    file_path: str | Path,
    registry: SourceRegistry,
) -> VerificationResult:
    """
    Verify document provenance against the approved source registry
    and the actual file contents.

    User uploads are never automatically trusted.
    """

    if not isinstance(provenance, ProvenanceRecord):
        raise TypeError("provenance must be a ProvenanceRecord.")

    if not isinstance(registry, SourceRegistry):
        raise TypeError("registry must be a SourceRegistry.")

    # User uploads cannot establish publisher authenticity.
    if provenance.channel == DocumentChannel.USER_UPLOAD:
        return _result(
            provenance,
            VerificationStatus.QUARANTINED,
            "User-uploaded documents require independent review.",
        )

    if provenance.channel != DocumentChannel.OFFICIAL_RETRIEVAL:
        return _result(
            provenance,
            VerificationStatus.REJECTED,
            "Unsupported document channel.",
        )

    # Check that the claimed source exists and is registered.
    source = registry.get_source(provenance.source_id)

    if source is None:
        return _result(
            provenance,
            VerificationStatus.REJECTED,
            "Source ID is not registered.",
            provenance.source_id,
        )

    # Both URLs must independently resolve to the same registered source.
    original_source = registry.find_source_by_url(
        provenance.original_url or ""
    )
    final_source = registry.find_source_by_url(
        provenance.final_url or ""
    )

    if (
        original_source is None
        or final_source is None
        or original_source.source_id != source.source_id
        or final_source.source_id != source.source_id
    ):
        return _result(
            provenance,
            VerificationStatus.REJECTED,
            "Source ID and URL provenance do not match.",
            provenance.source_id,
        )

    # Recalculate the hash from the actual file.
    try:
        actual_hash = calculate_file_hash(file_path)
    except (ProvenanceError, OSError):
        return _result(
            provenance,
            VerificationStatus.QUARANTINED,
            "File integrity could not be checked.",
            provenance.source_id,
        )

    if not hmac.compare_digest(actual_hash, provenance.file_hash):
        return _result(
            provenance,
            VerificationStatus.REJECTED,
            "File hash mismatch; document may have been modified.",
            provenance.source_id,
        )

    return _result(
        provenance,
        VerificationStatus.VERIFIED,
        "Approved source, URL provenance, and file integrity verified.",
        provenance.source_id,
    )