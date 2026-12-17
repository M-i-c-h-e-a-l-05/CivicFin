
import hashlib
import os
import stat
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.retrieval.pdf_downloader import (
    MAX_DOWNLOAD_SIZE,
    PDF_SIGNATURE,
    PDFDownloadError,
    download_pdf,
)
from backend.app.retrieval.safe_transport import SafeHTTPClient


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def valid_pdf():
    return PDF_SIGNATURE + b"\n% CivicFin test PDF\n" + b"A" * 1024


@pytest.fixture
def mock_client():
    client = MagicMock(spec=SafeHTTPClient)
    client.get = AsyncMock()
    return client


def make_response(
    body,
    status=200,
    headers=None,
    chunk_size=64 * 1024,
):
    response = MagicMock()
    response.status = status
    response.headers = headers or {
        "Content-Type": "application/pdf",
        "Content-Length": str(len(body)),
    }
    response.release = MagicMock()

    async def iter_chunked(size):
        effective_chunk_size = min(size, chunk_size)

        for start in range(0, len(body), effective_chunk_size):
            yield body[start:start + effective_chunk_size]

    response.content = MagicMock()
    response.content.iter_chunked = iter_chunked

    return response

@pytest.mark.anyio
async def test_successful_pdf_download(
    mock_client,
    valid_pdf,
    tmp_path,
):
    response = make_response(valid_pdf)
    mock_client.get.return_value = response

    result = await download_pdf(
        mock_client,
        "https://example.gov.in/document.pdf",
        tmp_path,
    )

    assert result.path.exists()
    assert result.size == len(valid_pdf)
    assert result.path.read_bytes() == valid_pdf
    assert result.sha256 == hashlib.sha256(valid_pdf).hexdigest()

    result.path.unlink()


@pytest.mark.anyio
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308, 404, 500])
async def test_rejects_non_200_status(
    mock_client,
    tmp_path,
    status,
):
    response = make_response(b"", status=status)
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    response.release.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "content_type",
    [
        "text/html",
        "application/json",
        "application/octet-stream",
        "",
    ],
)
async def test_rejects_invalid_content_type(
    mock_client,
    tmp_path,
    content_type,
):
    response = make_response(
        b"anything",
        headers={"Content-Type": content_type},
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )


@pytest.mark.anyio
async def test_accepts_pdf_content_type_with_parameters(
    mock_client,
    valid_pdf,
    tmp_path,
):
    response = make_response(
        valid_pdf,
        headers={
            "Content-Type": "application/pdf; charset=binary",
            "Content-Length": str(len(valid_pdf)),
        },
    )
    mock_client.get.return_value = response

    result = await download_pdf(
        mock_client,
        "https://example.gov.in/document.pdf",
        tmp_path,
    )

    assert result.path.read_bytes() == valid_pdf
    result.path.unlink()


@pytest.mark.anyio
async def test_rejects_html_disguised_as_pdf(
    mock_client,
    tmp_path,
):
    body = b"<html><body>Not a PDF</body></html>"
    response = make_response(body)
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_rejects_invalid_pdf_signature(
    mock_client,
    tmp_path,
):
    response = make_response(b"NOTPDF")
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_rejects_empty_response(
    mock_client,
    tmp_path,
):
    response = make_response(b"")
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )


@pytest.mark.anyio
async def test_rejects_oversized_content_length(
    mock_client,
    tmp_path,
):
    response = make_response(
        b"",
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": str(MAX_DOWNLOAD_SIZE + 1),
        },
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_rejects_invalid_content_length(
    mock_client,
    tmp_path,
):
    response = make_response(
        b"",
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": "invalid",
        },
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )


@pytest.mark.anyio
async def test_rejects_negative_content_length(
    mock_client,
    tmp_path,
):
    response = make_response(
        b"",
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": "-1",
        },
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )


@pytest.mark.anyio
async def test_rejects_chunked_download_over_limit(
    mock_client,
    tmp_path,
):
    body = PDF_SIGNATURE + b"A" * MAX_DOWNLOAD_SIZE

    response = make_response(
        body,
        headers={
            "Content-Type": "application/pdf",
        },
        chunk_size=1024 * 1024,
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    "encoding",
    ["gzip", "br", "deflate", "compress"],
)
async def test_rejects_unexpected_content_encoding(
    mock_client,
    valid_pdf,
    tmp_path,
    encoding,
):
    response = make_response(
        valid_pdf,
        headers={
            "Content-Type": "application/pdf",
            "Content-Length": str(len(valid_pdf)),
            "Content-Encoding": encoding,
        },
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.anyio
async def test_temporary_file_has_restricted_permissions(
    mock_client,
    valid_pdf,
    tmp_path,
):
    response = make_response(valid_pdf)
    mock_client.get.return_value = response

    result = await download_pdf(
        mock_client,
        "https://example.gov.in/document.pdf",
        tmp_path,
    )

    permissions = stat.S_IMODE(
        result.path.stat().st_mode
    )

    assert permissions == 0o600

    result.path.unlink()


@pytest.mark.anyio
async def test_rejects_non_safe_http_client(tmp_path):
    with pytest.raises(TypeError):
        await download_pdf(
            object(),
            "https://example.gov.in/document.pdf",
            tmp_path,
        )


@pytest.mark.anyio
async def test_rejects_missing_temporary_directory(mock_client):
    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            "/directory/that/does/not/exist",
        )

    mock_client.get.assert_not_called()


@pytest.mark.anyio
async def test_rejects_symlink_temporary_directory(
    mock_client,
    tmp_path,
):
    real_directory = tmp_path / "real"
    real_directory.mkdir()

    symlink_directory = tmp_path / "linked"
    symlink_directory.symlink_to(
        real_directory,
        target_is_directory=True,
    )

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            symlink_directory,
        )

    mock_client.get.assert_not_called()


@pytest.mark.anyio
async def test_response_released_after_success(
    mock_client,
    valid_pdf,
    tmp_path,
):
    response = make_response(valid_pdf)
    mock_client.get.return_value = response

    result = await download_pdf(
        mock_client,
        "https://example.gov.in/document.pdf",
        tmp_path,
    )

    response.release.assert_called_once()
    result.path.unlink()


@pytest.mark.anyio
async def test_response_released_after_validation_failure(
    mock_client,
    tmp_path,
):
    response = make_response(
        b"<html>",
        headers={"Content-Type": "text/html"},
    )
    mock_client.get.return_value = response

    with pytest.raises(PDFDownloadError):
        await download_pdf(
            mock_client,
            "https://example.gov.in/document.pdf",
            tmp_path,
        )

    response.release.assert_called_once()
