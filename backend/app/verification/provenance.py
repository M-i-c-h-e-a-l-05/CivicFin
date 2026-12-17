import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .models import DocumentChannel


class ProvenanceError(Exception):
    """Raised when document provenance is invalid."""


@dataclass(frozen=True)
class ProvenanceRecord:
    document_id: str
    channel: DocumentChannel
    original_filename: str
    file_hash: str
    received_at: datetime
    source_id: str | None = None
    original_url: str | None = None
    final_url: str | None = None

    def __post_init__(self):
        if not self.document_id.strip():
            raise ProvenanceError("Document ID is required.")

        if not self.original_filename.strip():
            raise ProvenanceError("Filename is required.")

        if not re.fullmatch(r"[a-f0-9]{64}", self.file_hash):
            raise ProvenanceError("Invalid SHA-256 hash.")

        if self.received_at.tzinfo is None:
            raise ProvenanceError("Timestamp must be timezone-aware.")

        if self.channel == DocumentChannel.OFFICIAL_RETRIEVAL:
            if not self.source_id:
                raise ProvenanceError("Official source ID is required.")

            if not self.original_url or not self.final_url:
                raise ProvenanceError(
                    "Original and final URLs are required."
                )

        elif self.channel == DocumentChannel.USER_UPLOAD:
            if any((self.source_id, self.original_url, self.final_url)):
                raise ProvenanceError(
                    "User uploads cannot claim official provenance."
                )


def calculate_file_hash(file_path: str | Path) -> str:
    path = Path(file_path)

    if not path.exists() or not path.is_file():
        raise ProvenanceError("Invalid file path.")

    sha256 = hashlib.sha256()

    try:
        with path.open("rb") as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                sha256.update(block)
    except OSError as exc:
        raise ProvenanceError("Unable to read file.") from exc

    return sha256.hexdigest()


def sanitize_url(url: str) -> str:
    """Remove credentials, query parameters and fragments from a URL."""

    if not isinstance(url, str) or not url:
        raise ProvenanceError("Invalid URL.")

    try:
        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":
            raise ProvenanceError("Only HTTPS URLs are supported.")

        if not parsed.hostname:
            raise ProvenanceError("URL hostname is required.")

        if parsed.username or parsed.password:
            raise ProvenanceError("Credentials in URLs are prohibited.")

        if parsed.port not in (None, 443):
            raise ProvenanceError("Unsupported URL port.")

        hostname = parsed.hostname.encode("idna").decode("ascii").lower()

        if not hostname.isascii():
            raise ProvenanceError("Invalid hostname.")

        return urlunsplit((
            "https",
            hostname,
            parsed.path,
            "",
            "",
        ))

    except (ValueError, UnicodeError) as exc:
        raise ProvenanceError("Malformed URL.") from exc


def create_provenance_record(
    document_id: str,
    channel: DocumentChannel,
    file_path: str | Path,
    original_filename: str,
    source_id: str | None = None,
    original_url: str | None = None,
    final_url: str | None = None,
) -> ProvenanceRecord:

    file_hash = calculate_file_hash(file_path)

    if channel == DocumentChannel.OFFICIAL_RETRIEVAL:
        original_url = sanitize_url(original_url or "")
        final_url = sanitize_url(final_url or "")

    return ProvenanceRecord(
        document_id=document_id,
        channel=channel,
        original_filename=Path(original_filename).name,
        file_hash=file_hash,
        received_at=datetime.now(timezone.utc),
        source_id=source_id,
        original_url=original_url,
        final_url=final_url,
    )