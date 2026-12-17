
import socket

import pytest

import backend.app.retrieval.safe_transport as safe_transport_module

from backend.app.retrieval.safe_resolver import SafePublicResolver
from backend.app.retrieval.safe_transport import (
    SafeHTTPClient,
    SafeTransportError,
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
        publisher="Example Government",
        domains=("example.gov.in",),
        jurisdiction="India",
        description="Integration test source",
    )

    return SourceRegistry([source])


class FakeDNSResolver:
    """Returns controlled DNS results without making network requests."""

    def __init__(self, address):
        self.address = address
        self.calls = []

    async def resolve(self, host, port=0, family=0):
        self.calls.append((host, port, family))

        return [
            {
                "hostname": host,
                "host": self.address,
                "port": port,
                "family": socket.AF_INET,
                "proto": socket.IPPROTO_TCP,
                "flags": 0,
            }
        ]

    async def close(self):
        pass


@pytest.mark.anyio
@pytest.mark.parametrize(
    "unsafe_address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "0.0.0.0",
    ],
)
async def test_real_connector_blocks_unsafe_dns_destinations(
    registry,
    monkeypatch,
    unsafe_address,
):
    fake_dns = FakeDNSResolver(unsafe_address)

    # Inject controlled DNS results into the actual transport resolver.
    monkeypatch.setattr(
        safe_transport_module,
        "SafePublicResolver",
        lambda: SafePublicResolver(fake_dns),
    )

    client = SafeHTTPClient(registry)

    async with client:
        # Confirm the real aiohttp connector uses our safe resolver.
        connector = client._session.connector

        assert isinstance(
            connector._resolver,
            SafePublicResolver,
        )

        # The request must fail during DNS validation, before connecting.
        with pytest.raises(SafeTransportError):
            await client.get(
                "https://example.gov.in/document.pdf"
            )

        assert len(fake_dns.calls) == 1
        assert fake_dns.calls[0][0] == "example.gov.in"


@pytest.mark.anyio
async def test_connector_disables_dns_cache(registry):
    client = SafeHTTPClient(registry)

    async with client:
        connector = client._session.connector

        assert connector._use_dns_cache is False


@pytest.mark.anyio
async def test_connector_uses_safe_connection_limits(registry):
    client = SafeHTTPClient(
        registry,
        max_connections=5,
    )

    async with client:
        connector = client._session.connector

        assert connector.limit == 5
        assert connector.limit_per_host == 2


@pytest.mark.anyio
async def test_transport_disables_environment_proxies(registry):
    client = SafeHTTPClient(registry)

    async with client:
        assert client._session.trust_env is False


@pytest.mark.anyio
async def test_transport_disables_automatic_decompression(registry):
    client = SafeHTTPClient(registry)

    async with client:
        assert client._session.auto_decompress is False
