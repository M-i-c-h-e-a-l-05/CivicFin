
import ipaddress

from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver


# Special IPv6 translation and tunnelling ranges that must not be
# accepted as public destinations.
BLOCKED_IPV6_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),       # Well-known NAT64
    ipaddress.ip_network("64:ff9b:1::/48"),     # Local-use NAT64
    ipaddress.ip_network("2002::/16"),          # 6to4
    ipaddress.ip_network("2001::/32"),          # Teredo
)


def is_public_destination(address: str) -> bool:
    """Return True only for globally routable unicast IP addresses."""

    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False

    # Reject IPv4-mapped IPv6 rather than allowing alternate
    # representations of blocked IPv4 destinations.
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return False

        if any(ip in network for network in BLOCKED_IPV6_NETWORKS):
            return False

    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


class SafePublicResolver(AbstractResolver):
    """
    Resolve hostnames while rejecting any DNS response containing
    a non-public destination address.

    aiohttp uses the returned addresses for its actual connections,
    avoiding a separate unchecked DNS lookup.
    """

    def __init__(self, resolver: AbstractResolver | None = None):
        self._resolver = resolver or ThreadedResolver()

    async def resolve(
        self,
        host: str,
        port: int = 0,
        family: int = 0,
    ) -> list[dict]:
        records = await self._resolver.resolve(
            host,
            port,
            family,
        )

        if not records:
            raise OSError("DNS resolution returned no addresses.")

        # Reject the entire response if even one address is unsafe.
        for record in records:
            address = record.get("host")

            if not isinstance(address, str):
                raise OSError("DNS returned an invalid address.")

            if not is_public_destination(address):
                raise OSError(
                    "DNS resolution returned a prohibited IP address."
                )

        return records

    async def close(self) -> None:
        await self._resolver.close()
