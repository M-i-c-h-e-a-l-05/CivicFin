from urllib.parse import urlsplit

from .models import SourceRecord


class SourceRegistryError(Exception):
    """Raised when source registry validation fails."""


class SourceRegistry:
    def __init__(self, sources: list[SourceRecord] | None = None):
        self._sources: dict[str, SourceRecord] = {}

        for source in sources or []:
            self.register(source)

    @staticmethod
    def normalize_domain(domain: str) -> str:
        if not isinstance(domain, str) or not domain:
            raise SourceRegistryError("Invalid domain.")

        domain = domain.strip().rstrip(".")

        if not domain or "/" in domain or ":" in domain:
            raise SourceRegistryError("Invalid domain.")

        try:
            normalized = domain.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise SourceRegistryError("Invalid domain.") from exc

        if len(normalized) > 253:
            raise SourceRegistryError("Domain is too long.")

        labels = normalized.split(".")

        if any(
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
            or not all(c.isalnum() or c == "-" for c in label)
            for label in labels
        ):
            raise SourceRegistryError("Invalid domain.")

        return normalized

    def register(self, source: SourceRecord) -> None:
        if not source.active:
            raise SourceRegistryError(
                "Inactive sources cannot be registered as trusted."
            )

        if not source.source_id.strip():
            raise SourceRegistryError("source_id is required.")

        if not source.publisher.strip():
            raise SourceRegistryError("publisher is required.")

        if not source.domains:
            raise SourceRegistryError("At least one domain is required.")

        normalized_domains = tuple(
            self.normalize_domain(domain)
            for domain in source.domains
        )

        if len(set(normalized_domains)) != len(normalized_domains):
            raise SourceRegistryError("Duplicate domains are not allowed.")

        for existing in self._sources.values():
            if existing.source_id == source.source_id:
                raise SourceRegistryError("Duplicate source_id.")

            if set(existing.domains).intersection(normalized_domains):
                raise SourceRegistryError(
                    "Domain is already assigned to another source."
                )

        normalized_source = SourceRecord(
            source_id=source.source_id,
            publisher=source.publisher,
            domains=normalized_domains,
            jurisdiction=source.jurisdiction,
            description=source.description,
            active=True,
        )

        self._sources[source.source_id] = normalized_source

    def get_source(self, source_id: str) -> SourceRecord | None:
        return self._sources.get(source_id)

    def list_sources(self) -> tuple[SourceRecord, ...]:
        """Return an immutable snapshot of the active approved sources."""
        return tuple(self._sources.values())

    def find_source_by_url(self, url: str) -> SourceRecord | None:
        try:
            parsed = urlsplit(url)

            if parsed.scheme.lower() != "https":
                return None

            if parsed.username is not None or parsed.password is not None:
                return None

            if parsed.port not in (None, 443):
                return None

            if not parsed.hostname:
                return None

            hostname = self.normalize_domain(parsed.hostname)

        except (ValueError, SourceRegistryError):
            return None

        for source in self._sources.values():
            if hostname in source.domains:
                return source

        return None

    def is_approved_url(self, url: str) -> bool:
        return self.find_source_by_url(url) is not None
