
import ipaddress
from urllib.parse import urlsplit

from backend.app.verification.models import SourceRecord
from backend.app.verification.source_registry import SourceRegistry


class URLValidationError(ValueError):
    """Raised when a retrieval URL fails security validation."""


MAX_URL_LENGTH = 2048


def validate_source_url(
    url: str,
    registry: SourceRegistry,
) -> SourceRecord:
    """
    Validate a retrieval URL against the approved source registry.

    This function validates URL structure and source approval only.
    It does not establish that the resolved network destination is safe.
    """

    if not isinstance(url, str):
        raise URLValidationError("URL must be a string.")

    if not url or len(url) > MAX_URL_LENGTH:
        raise URLValidationError("Invalid URL length.")

    if url != url.strip():
        raise URLValidationError("Leading or trailing whitespace is prohibited.")

    if any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise URLValidationError("Control characters are prohibited.")

    if "\\" in url:
        raise URLValidationError("Backslashes are prohibited in URLs.")

    try:
        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":
            raise URLValidationError("Only HTTPS URLs are permitted.")

        if not parsed.netloc or not parsed.hostname:
            raise URLValidationError("URL hostname is required.")

        if parsed.username is not None or parsed.password is not None:
            raise URLValidationError("URL credentials are prohibited.")

        if parsed.port not in (None, 443):
            raise URLValidationError("Unsupported URL port.")

        if parsed.fragment:
            raise URLValidationError("URL fragments are not permitted.")

        hostname = parsed.hostname

        # IP literals are not accepted as approved source hostnames.
        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            pass
        else:
            raise URLValidationError("IP-literal URLs are prohibited.")

        source = registry.find_source_by_url(url)

    except URLValidationError:
        raise
    except (ValueError, UnicodeError) as exc:
        raise URLValidationError("Malformed URL.") from exc

    if source is None:
        raise URLValidationError(
            "URL does not belong to an approved source."
        )

    return source
