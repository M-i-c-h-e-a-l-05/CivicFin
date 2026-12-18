from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class DocumentChannel(str, Enum):
    OFFICIAL_RETRIEVAL = "official_retrieval"
    USER_UPLOAD = "user_upload"


class VerificationStatus(str, Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"
    QUARANTINED = "quarantined"
    EXPIRED = "expired"
    REVOKED = "revoked"


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    publisher: str
    domains: tuple[str, ...]
    jurisdiction: str
    description: str
    active: bool = True


@dataclass(frozen=True)
class DocumentProvenance:
    document_id: str
    channel: DocumentChannel
    original_filename: str
    file_hash: str
    received_at: datetime
    source_url: str | None = None
    source_id: str | None = None
    submitted_by: str | None = None

    def __post_init__(self):
        if self.received_at.tzinfo is None:
            raise ValueError("received_at must be timezone-aware.")

        if self.channel == DocumentChannel.OFFICIAL_RETRIEVAL:
            if not self.source_url or not self.source_id:
                raise ValueError(
                    "Official retrieval requires source_url and source_id."
                )

        if self.channel == DocumentChannel.USER_UPLOAD:
            if self.source_url or self.source_id:
                raise ValueError(
                    "User uploads cannot claim official source provenance."
                )


@dataclass(frozen=True)
class VerificationResult:
    document_id: str
    status: VerificationStatus
    reason: str
    checked_at: datetime
    source_id: str | None = None

    def __post_init__(self):
        if self.checked_at.tzinfo is None:
            raise ValueError("checked_at must be timezone-aware.")


def current_utc_time() -> datetime:
    return datetime.now(timezone.utc)
