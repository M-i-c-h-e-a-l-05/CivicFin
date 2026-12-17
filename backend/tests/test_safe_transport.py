
import pytest
from unittest.mock import AsyncMock, MagicMock

from aiohttp import ClientTimeout

from backend.app.retrieval.safe_transport import (
    SafeHTTPClient,
    SafeTransportError,
    UnsafeRedirectError,
)
from backend.app.verification.models import SourceRecord
from backend.app.verification.source_registry import SourceRegistry

@pytest.fixture
def anyio_backend():
    return "asyncio"

@pytest.fixture
def registry():
    source = SourceRecord(
        source_id="gov-example",
        publisher="Example Government Publisher",
        domains=("example.gov.in",),
        jurisdiction="India",
        description="Test source",
    )
    return SourceRegistry([source])


@pytest.fixture
def client(registry):
    return SafeHTTPClient(registry)


def test_client_rejects_invalid_registry():
    with pytest.raises(TypeError):
        SafeHTTPClient("invalid")


@pytest.mark.parametrize(
    "config",
    [
        {"total_timeout": 0},
        {"connect_timeout": 0},
        {"read_timeout": 0},
        {"max_connections": 0},
        {"total_timeout": -1},
        {"max_connections": -1},
    ],
)
def test_client_rejects_invalid_configuration(registry, config):
    with pytest.raises(ValueError):
        SafeHTTPClient(registry, **config)


def test_client_configures_timeouts(client):
    assert isinstance(client.timeout, ClientTimeout)
    assert client.timeout.total == 30
    assert client.timeout.connect == 5
    assert client.timeout.sock_read == 15


@pytest.mark.anyio
async def test_get_requires_open_client(client):
    with pytest.raises(SafeTransportError):
        await client.get("https://example.gov.in/document.pdf")


@pytest.mark.anyio
async def test_get_rejects_unapproved_url_before_request(client):
    session = MagicMock()
    session.closed = False
    session.get = AsyncMock()
    client._session = session

    with pytest.raises(Exception):
        await client.get("https://attacker.com/document.pdf")

    session.get.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
async def test_get_rejects_redirects(client, status):
    response = MagicMock()
    response.status = status
    response.release = MagicMock()

    session = MagicMock()
    session.closed = False
    session.get = AsyncMock(return_value=response)
    client._session = session

    with pytest.raises(UnsafeRedirectError):
        await client.get("https://example.gov.in/document.pdf")

    session.get.assert_awaited_once_with(
        "https://example.gov.in/document.pdf",
        allow_redirects=False,
        max_redirects=0,
    )
    response.release.assert_called_once()


@pytest.mark.anyio
async def test_get_returns_successful_response(client):
    response = MagicMock()
    response.status = 200

    session = MagicMock()
    session.closed = False
    session.get = AsyncMock(return_value=response)
    client._session = session

    result = await client.get(
        "https://example.gov.in/document.pdf"
    )

    assert result is response


@pytest.mark.anyio
async def test_get_does_not_treat_304_as_redirect(client):
    response = MagicMock()
    response.status = 304

    session = MagicMock()
    session.closed = False
    session.get = AsyncMock(return_value=response)
    client._session = session

    result = await client.get(
        "https://example.gov.in/document.pdf"
    )

    assert result is response


@pytest.mark.anyio
async def test_get_wraps_http_errors(client):
    session = MagicMock()
    session.closed = False
    session.get = AsyncMock(side_effect=OSError("Connection failed"))
    client._session = session

    with pytest.raises(SafeTransportError):
        await client.get("https://example.gov.in/document.pdf")


@pytest.mark.anyio
async def test_context_manager_closes_session(client):
    session = MagicMock()
    session.close = AsyncMock()

    client._session = session

    await client.__aexit__(None, None, None)

    session.close.assert_awaited_once()
    assert client._session is None


@pytest.mark.anyio
async def test_get_rejects_closed_session(client):
    session = MagicMock()
    session.closed = True
    client._session = session

    with pytest.raises(SafeTransportError):
        await client.get("https://example.gov.in/document.pdf")
