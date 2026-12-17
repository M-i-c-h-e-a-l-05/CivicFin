
from aiohttp import (
    ClientResponse,
    ClientSession,
    ClientTimeout,
    TCPConnector,
)

from backend.app.retrieval.safe_resolver import SafePublicResolver
from backend.app.retrieval.url_validator import validate_source_url
from backend.app.verification.source_registry import SourceRegistry


class SafeTransportError(Exception):
    """Raised when a secure HTTP request cannot be completed."""


class UnsafeRedirectError(SafeTransportError):
    """Raised when a server attempts to redirect the request."""


REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class SafeHTTPClient:
    """HTTP client with approved-source and DNS/IP protections."""

    def __init__(
        self,
        registry: SourceRegistry,
        total_timeout: float = 30,
        connect_timeout: float = 5,
        read_timeout: float = 15,
        max_connections: int = 10,
    ):
        if not isinstance(registry, SourceRegistry):
            raise TypeError("registry must be a SourceRegistry.")

        if (
            total_timeout <= 0
            or connect_timeout <= 0
            or read_timeout <= 0
            or max_connections < 1
        ):
            raise ValueError("Invalid transport configuration.")

        self.registry = registry
        self.timeout = ClientTimeout(
            total=total_timeout,
            connect=connect_timeout,
            sock_read=read_timeout,
        )
        self.max_connections = max_connections
        self._session: ClientSession | None = None

    async def __aenter__(self):
        if self._session is not None:
            raise SafeTransportError("Client is already open.")

        resolver = SafePublicResolver()

        connector = TCPConnector(
            resolver=resolver,
            use_dns_cache=False,
            limit=self.max_connections,
            limit_per_host=2,
            ssl=True,
        )

        self._session = ClientSession(
            connector=connector,
            timeout=self.timeout,
            trust_env=False,
            auto_decompress=False,
        )

        return self

    async def __aexit__(self, exc_type, exc, traceback):
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def get(self, url: str) -> ClientResponse:
        if self._session is None or self._session.closed:
            raise SafeTransportError("Client is not open.")

        validate_source_url(url, self.registry)

        try:
            response = await self._session.get(
                url,
                allow_redirects=False,
                max_redirects=0,
            )

            if response.status in REDIRECT_STATUSES:
                response.release()
                raise UnsafeRedirectError(
                    "Redirects are disabled for secure retrieval."
                )

            return response

        except UnsafeRedirectError:
            raise
        except Exception as exc:
            raise SafeTransportError(
                "Secure HTTP request failed."
            ) from exc
