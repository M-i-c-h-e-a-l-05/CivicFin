
import hashlib
import ipaddress
import os
import re
import stat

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
        if (
            not isinstance(self.document_id, str)
            or not self.document_id.strip()
        ):
            raise ProvenanceError("Document ID is required.")

        if not isinstance(self.channel, DocumentChannel):
            raise ProvenanceError("Invalid document channel.")

        if (
            not isinstance(self.original_filename, str)
            or not self.original_filename.strip()
        ):
            raise ProvenanceError("Filename is required.")

        if (
            not isinstance(self.file_hash, str)
            or not re.fullmatch(r"[a-f0-9]{64}", self.file_hash)
        ):
            raise ProvenanceError("Invalid SHA-256 hash.")

        if not isinstance(self.received_at, datetime):
            raise ProvenanceError("Invalid provenance timestamp.")

        if (
            self.received_at.tzinfo is None
            or self.received_at.utcoffset() is None
        ):
            raise ProvenanceError(
                "Timestamp must be timezone-aware."
            )

        if self.received_at.utcoffset().total_seconds() != 0:
            raise ProvenanceError(
                "Timestamp must use UTC."
            )

        if self.channel == DocumentChannel.OFFICIAL_RETRIEVAL:
            if (
                not isinstance(self.source_id, str)
                or not self.source_id.strip()
            ):
                raise ProvenanceError(
                    "Official source ID is required."
                )

            sanitized_original = sanitize_url(
                self.original_url or ""
            )
            sanitized_final = sanitize_url(
                self.final_url or ""
            )

            object.__setattr__(
                self,
                "original_url",
                sanitized_original,
            )
            object.__setattr__(
                self,
                "final_url",
                sanitized_final,
            )

        elif self.channel == DocumentChannel.USER_UPLOAD:
            if any((
                self.source_id,
                self.original_url,
                self.final_url,
            )):
                raise ProvenanceError(
                    "User uploads cannot claim official provenance."
                )


def calculate_file_hash(file_path: str | Path) -> str:
    """
    Calculate SHA-256 using a safely opened regular file.

    O_NOFOLLOW prevents following a symbolic link at the final
    path component where the operating system supports it.
    """

    if not isinstance(file_path, (str, Path)):
        raise ProvenanceError("Invalid file path.")

    path = Path(file_path)

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)

    try:
        descriptor = os.open(path, flags)
    except OSError as exc:
        raise ProvenanceError(
            "Unable to safely open file."
        ) from exc

    digest = hashlib.sha256()

    try:
        file_stat = os.fstat(descriptor)

        if not stat.S_ISREG(file_stat.st_mode):
            raise ProvenanceError(
                "File must be a regular file."
            )

        with os.fdopen(descriptor, "rb") as file:
            descriptor = -1

            while True:
                block = file.read(1024 * 1024)

                if not block:
                    break

                digest.update(block)

    except OSError as exc:
        raise ProvenanceError(
            "Unable to calculate file hash."
        ) from exc

    finally:
        if descriptor >= 0:
            os.close(descriptor)

    return digest.hexdigest()


def sanitize_url(url: str) -> str:
    """
    Validate and sanitize a government source URL.

    Removes query parameters and fragments because they may contain
    authentication tokens, session identifiers or sensitive data.
    """

    if not isinstance(url, str) or not url:
        raise ProvenanceError("Invalid URL.")

    if len(url) > 4096:
        raise ProvenanceError("URL exceeds maximum length.")

    if url != url.strip():
        raise ProvenanceError("URL contains surrounding whitespace.")

    if "\\" in url or any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise ProvenanceError("URL contains prohibited characters.")

    try:
        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":
            raise ProvenanceError(
                "Only HTTPS URLs are supported."
            )

        if not parsed.hostname:
            raise ProvenanceError(
                "URL hostname is required."
            )

        if parsed.username is not None or parsed.password is not None:
            raise ProvenanceError(
                "Credentials in URLs are prohibited."
            )

        if parsed.port not in (None, 443):
            raise ProvenanceError(
                "Unsupported URL port."
            )

        hostname = (
            parsed.hostname
            .encode("idna")
            .decode("ascii")
            .lower()
            .rstrip(".")
        )

        if not hostname:
            raise ProvenanceError("Invalid hostname.")

        if any(
            not label
            or len(label) > 63
            or not re.fullmatch(
                r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?",
                label,
            )
            for label in hostname.split(".")
        ):
            raise ProvenanceError("Invalid hostname.")

        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            pass
        else:
            raise ProvenanceError(
                "IP-address URLs are prohibited."
            )

        if parsed.path and not parsed.path.startswith("/"):
            raise ProvenanceError("Invalid URL path.")

        return urlunsplit((
            "https",
            hostname,
            parsed.path,
            "",
            "",
        ))

    except ProvenanceError:
        raise

    except (ValueError, UnicodeError) as exc:
        raise ProvenanceError(
            "Malformed URL."
        ) from exc


def create_provenance_record(
    document_id: str,
    channel: DocumentChannel,
    file_path: str | Path,
    original_filename: str,
    source_id: str | None = None,
    original_url: str | None = None,
    final_url: str | None = None,
) -> ProvenanceRecord:
    """
    Create provenance using the actual document contents.

    User uploads remain unverified regardless of supplied metadata.
    Official retrieval requires an identified registered source
    and sanitized original and final URLs.
    """

    if not isinstance(channel, DocumentChannel):
        raise ProvenanceError("Invalid document channel.")

    if (
        not isinstance(original_filename, str)
        or not original_filename.strip()
    ):
        raise ProvenanceError("Invalid original filename.")

    filename = original_filename.replace("\\", "/").split("/")[-1]

    if filename in ("", ".", ".."):
        raise ProvenanceError("Invalid original filename.")

    file_hash = calculate_file_hash(file_path)

    if channel == DocumentChannel.OFFICIAL_RETRIEVAL:
        original_url = sanitize_url(original_url or "")
        final_url = sanitize_url(final_url or "")

    return ProvenanceRecord(
        document_id=document_id,
        channel=channel,
        original_filename=filename,
        file_hash=file_hash,
        received_at=datetime.now(timezone.utc),
        source_id=source_id,
        original_url=original_url,
        final_url=final_url,
    )
