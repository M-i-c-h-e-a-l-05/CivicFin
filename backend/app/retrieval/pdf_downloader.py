
import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from aiohttp import ClientResponse

from backend.app.retrieval.safe_transport import SafeHTTPClient


MAX_DOWNLOAD_SIZE = 20 * 1024 * 1024  # 20 MB
DOWNLOAD_CHUNK_SIZE = 64 * 1024       # 64 KB
PDF_SIGNATURE = b"%PDF-"


class PDFDownloadError(Exception):
    """Raised when a PDF download fails security validation."""


@dataclass(frozen=True)
class DownloadedPDF:
    path: Path
    size: int
    sha256: str


def _validate_headers(response: ClientResponse) -> None:
    """Validate HTTP headers before processing the response body."""

    if response.status != 200:
        raise PDFDownloadError(
            f"Unexpected HTTP status: {response.status}"
        )

    content_type = response.headers.get("Content-Type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()

    if media_type != "application/pdf":
        raise PDFDownloadError("Response is not declared as a PDF.")

    content_encoding = response.headers.get(
        "Content-Encoding", "identity"
    ).strip().lower()

    if content_encoding not in ("", "identity"):
        raise PDFDownloadError(
            "Encoded HTTP responses are not permitted."
        )

    content_length = response.headers.get("Content-Length")

    if content_length is not None:
        try:
            declared_size = int(content_length)
        except (TypeError, ValueError) as exc:
            raise PDFDownloadError(
                "Invalid Content-Length header."
            ) from exc

        if declared_size < 0:
            raise PDFDownloadError("Negative Content-Length.")

        if declared_size > MAX_DOWNLOAD_SIZE:
            raise PDFDownloadError("PDF exceeds the download limit.")


async def download_pdf(
    client: SafeHTTPClient,
    url: str,
    temp_dir: str | Path | None = None,
) -> DownloadedPDF:
    """
    Download and validate a PDF through the existing safe HTTP client.

    The temporary file uses a server-generated filename and restrictive
    permissions. The caller is responsible for deleting it after use.

    This function validates the HTTP response and PDF signature.
    It does not establish document authenticity or verify PDF structure.
    """

    if not isinstance(client, SafeHTTPClient):
        raise TypeError("client must be a SafeHTTPClient.")

    if temp_dir is not None:
        directory = Path(temp_dir)

        if not directory.is_dir():
            raise PDFDownloadError(
                "Temporary directory must already exist."
            )

        if directory.is_symlink():
            raise PDFDownloadError(
                "Symbolic-link temporary directories are prohibited."
            )
    else:
        directory = None

    response = await client.get(url)
    temporary_path = None

    try:
        _validate_headers(response)

        file_descriptor, filename = tempfile.mkstemp(
            prefix="civicfin_",
            suffix=".pdf",
            dir=directory,
        )

        temporary_path = Path(filename)
        os.fchmod(file_descriptor, 0o600)

        total_size = 0
        digest = hashlib.sha256()
        signature_buffer = bytearray()
        signature_checked = False

        with os.fdopen(file_descriptor, "wb") as output:
            async for chunk in response.content.iter_chunked(
                DOWNLOAD_CHUNK_SIZE
            ):
                if not chunk:
                    continue

                total_size += len(chunk)

                if total_size > MAX_DOWNLOAD_SIZE:
                    raise PDFDownloadError(
                        "PDF exceeds the download limit."
                    )

                if not signature_checked:
                    required = len(PDF_SIGNATURE) - len(signature_buffer)
                    signature_buffer.extend(chunk[:required])

                    if len(signature_buffer) == len(PDF_SIGNATURE):
                        if bytes(signature_buffer) != PDF_SIGNATURE:
                            raise PDFDownloadError(
                                "Response does not contain a valid PDF signature."
                            )

                        signature_checked = True

                output.write(chunk)
                digest.update(chunk)

        if not signature_checked or total_size == 0:
            raise PDFDownloadError("Downloaded PDF is empty.")

        return DownloadedPDF(
            path=temporary_path,
            size=total_size,
            sha256=digest.hexdigest(),
        )

    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise

    finally:
        response.release()


