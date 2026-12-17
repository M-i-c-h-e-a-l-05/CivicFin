
import asyncio

import pytest

from backend.app.retrieval.safe_resolver import (
    SafePublicResolver,
    is_public_destination,
)


@pytest.mark.parametrize("address", [
    "127.0.0.1",
    "10.0.0.1",
    "172.16.0.1",
    "192.168.1.1",
    "169.254.169.254",
    "::1",
    "fc00::1",
    "fe80::1",
    "224.0.0.1",
    "ff02::1",
    "0.0.0.0",
    "255.255.255.255",
    "::ffff:127.0.0.1",
    "64:ff9b::a9fe:a9fe",
    "2002:7f00:1::1",
    "2001:0000::1",
    "not-an-ip",
])
def test_reject_unsafe_addresses(address):
    assert not is_public_destination(address)


@pytest.mark.parametrize("address", [
    "1.1.1.1",
    "8.8.8.8",
    "2606:4700:4700::1111",
])
def test_accept_public_addresses(address):
    assert is_public_destination(address)


class FakeResolver:
    def __init__(self, records):
        self.records = records

    async def resolve(self, host, port=0, family=0):
        return self.records

    async def close(self):
        pass


def dns_record(address):
    return {
        "hostname": "example.gov.in",
        "host": address,
        "port": 443,
        "family": 2,
        "proto": 6,
        "flags": 0,
    }


def test_resolver_accepts_public_dns_result():
    resolver = SafePublicResolver(
        FakeResolver([dns_record("1.1.1.1")])
    )

    result = asyncio.run(
        resolver.resolve("example.gov.in", 443)
    )

    assert result[0]["host"] == "1.1.1.1"


def test_resolver_rejects_private_dns_result():
    resolver = SafePublicResolver(
        FakeResolver([dns_record("192.168.1.1")])
    )

    with pytest.raises(OSError):
        asyncio.run(
            resolver.resolve("example.gov.in", 443)
        )


def test_resolver_rejects_mixed_public_and_private_results():
    resolver = SafePublicResolver(
        FakeResolver([
            dns_record("1.1.1.1"),
            dns_record("127.0.0.1"),
        ])
    )

    with pytest.raises(OSError):
        asyncio.run(
            resolver.resolve("example.gov.in", 443)
        )


def test_resolver_rejects_empty_dns_result():
    resolver = SafePublicResolver(FakeResolver([]))

    with pytest.raises(OSError):
        asyncio.run(
            resolver.resolve("example.gov.in", 443)
        )
