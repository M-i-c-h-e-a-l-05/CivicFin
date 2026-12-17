
import hashlib
import hmac
import os
import stat
import tempfile

from dataclasses import dataclass
from pathlib import Path

from backend.app.retrieval.pdf_downloader import DownloadedPDF


class SecureStorageError(Exception):
    """Raised when secure document storage fails."""


@dataclass(frozen=True)
class StoredDocument:
    document_id: str
    path: Path
    size: int
    sha256: str


class SecureDocumentStorage:
    """Secure content-addressed storage with quarantine isolation."""

    def __init__(
        self,
        root_dir: str | Path,
        webroot: str | Path | None = None,
    ):
        self.root = Path(root_dir).expanduser().absolute()

        if webroot is not None:
            webroot_path = Path(webroot).expanduser().resolve()

            try:
                self.root.resolve().relative_to(webroot_path)
            except ValueError:
                pass
            else:
                raise SecureStorageError(
                    "Document storage must be outside the webroot."
                )

        self._initialize_root()

        self.quarantine_root = self.root / "quarantine"
        self._initialize_directory(self.quarantine_root)

    def _initialize_root(self):
        try:
            self.root.mkdir(
                mode=0o700,
                parents=True,
                exist_ok=True,
            )

            if self.root.is_symlink():
                raise SecureStorageError(
                    "Storage root cannot be a symbolic link."
                )

            if not stat.S_ISDIR(self.root.lstat().st_mode):
                raise SecureStorageError(
                    "Storage root must be a directory."
                )

            os.chmod(self.root, 0o700)

        except SecureStorageError:
            raise
        except OSError as exc:
            raise SecureStorageError(
                "Unable to initialize secure storage."
            ) from exc

    @staticmethod
    def _initialize_directory(directory: Path):
        try:
            directory.mkdir(
                mode=0o700,
                parents=True,
                exist_ok=True,
            )

            if directory.is_symlink():
                raise SecureStorageError(
                    "Storage directory cannot be a symbolic link."
                )

            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise SecureStorageError(
                    "Storage path must be a directory."
                )

            os.chmod(directory, 0o700)

        except SecureStorageError:
            raise
        except OSError as exc:
            raise SecureStorageError(
                "Unable to initialize storage directory."
            ) from exc

    @staticmethod
    def _validate_hash(value: str) -> bool:
        if not isinstance(value, str) or len(value) != 64:
            return False

        try:
            int(value, 16)
            return True
        except ValueError:
            return False

    @staticmethod
    def _hash_file(
        path: Path,
        required_mode: int | None = None,
    ) -> tuple[str, int]:
        digest = hashlib.sha256()
        total_size = 0

        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)

        try:
            descriptor = os.open(path, flags)
        except OSError as exc:
            raise SecureStorageError(
                "Unable to safely open document."
            ) from exc

        try:
            file_stat = os.fstat(descriptor)

            if not stat.S_ISREG(file_stat.st_mode):
                raise SecureStorageError(
                    "Document must be a regular file."
                )

            if (
                required_mode is not None
                and stat.S_IMODE(file_stat.st_mode) != required_mode
            ):
                raise SecureStorageError(
                    "Stored document has unsafe permissions."
                )

            with os.fdopen(descriptor, "rb") as source:
                descriptor = -1

                while True:
                    chunk = source.read(1024 * 1024)

                    if not chunk:
                        break

                    digest.update(chunk)
                    total_size += len(chunk)

        finally:
            if descriptor >= 0:
                os.close(descriptor)

        return digest.hexdigest(), total_size

    def _document_directory(
        self,
        document_hash: str,
        quarantine: bool = False,
    ) -> Path:
        base = (
            self.quarantine_root
            if quarantine
            else self.root
        )

        directory = base / document_hash[:2]

        self._initialize_directory(directory)

        return directory

    def _verify_existing(
        self,
        destination: Path,
        expected_hash: str,
        expected_size: int,
    ) -> StoredDocument:
        if destination.is_symlink():
            raise SecureStorageError(
                "Stored document cannot be a symbolic link."
            )

        actual_hash, actual_size = self._hash_file(
            destination,
            required_mode=0o400,
        )

        if (
            not hmac.compare_digest(actual_hash, expected_hash)
            or actual_size != expected_size
        ):
            raise SecureStorageError(
                "Existing stored document failed integrity validation."
            )

        return StoredDocument(
            document_id=expected_hash,
            path=destination,
            size=actual_size,
            sha256=actual_hash,
        )

    def store(
        self,
        downloaded: DownloadedPDF,
    ) -> StoredDocument:
        """Store a document in the normal content-addressed directory."""
        return self._store(downloaded, quarantine=False)

    def store_quarantined(
        self,
        downloaded: DownloadedPDF,
    ) -> StoredDocument:
        """Store an unverified document in isolated quarantine storage."""
        return self._store(downloaded, quarantine=True)

    def _store(
        self,
        downloaded: DownloadedPDF,
        quarantine: bool,
    ) -> StoredDocument:
        if not isinstance(downloaded, DownloadedPDF):
            raise TypeError(
                "downloaded must be a DownloadedPDF."
            )

        source = Path(downloaded.path)

        if source.is_symlink():
            raise SecureStorageError(
                "Source document cannot be a symbolic link."
            )

        actual_hash, actual_size = self._hash_file(source)

        if actual_size != downloaded.size:
            raise SecureStorageError(
                "Downloaded document size mismatch."
            )

        if not self._validate_hash(downloaded.sha256):
            raise SecureStorageError(
                "Invalid SHA-256 value."
            )

        if not hmac.compare_digest(
            actual_hash,
            downloaded.sha256,
        ):
            raise SecureStorageError(
                "Downloaded document hash mismatch."
            )

        document_hash = actual_hash

        directory = self._document_directory(
            document_hash,
            quarantine=quarantine,
        )

        destination = directory / f"{document_hash}.pdf"

        if destination.exists() or destination.is_symlink():
            return self._verify_existing(
                destination,
                document_hash,
                actual_size,
            )

        temporary_path = None
        created_destination = False
        finalized = False

        try:
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=".civicfin_",
                suffix=".tmp",
                dir=directory,
            )

            temporary_path = Path(temporary_name)

            with os.fdopen(descriptor, "wb") as output:
                os.fchmod(output.fileno(), 0o600)

                source_flags = (
                    os.O_RDONLY
                    | getattr(os, "O_NOFOLLOW", 0)
                )

                source_descriptor = os.open(
                    source,
                    source_flags,
                )

                with os.fdopen(
                    source_descriptor,
                    "rb",
                ) as input_file:

                    copied_hash = hashlib.sha256()
                    copied_size = 0

                    while True:
                        chunk = input_file.read(1024 * 1024)

                        if not chunk:
                            break

                        output.write(chunk)
                        copied_hash.update(chunk)
                        copied_size += len(chunk)

                output.flush()
                os.fsync(output.fileno())

            if (
                copied_size != actual_size
                or not hmac.compare_digest(
                    copied_hash.hexdigest(),
                    document_hash,
                )
            ):
                raise SecureStorageError(
                    "Document changed during storage."
                )

            try:
                os.link(
                    temporary_path,
                    destination,
                    follow_symlinks=False,
                )
                created_destination = True

            except FileExistsError:
                return self._verify_existing(
                    destination,
                    document_hash,
                    actual_size,
                )

            os.chmod(destination, 0o400)

            directory_fd = os.open(
                directory,
                os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
            )

            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

            result = StoredDocument(
                document_id=document_hash,
                path=destination,
                size=actual_size,
                sha256=document_hash,
            )

            finalized = True
            return result

        except SecureStorageError:
            raise

        except OSError as exc:
            raise SecureStorageError(
                "Secure document storage failed."
            ) from exc

        finally:
            if created_destination and not finalized:
                try:
                    destination.unlink(missing_ok=True)
                except OSError:
                    pass

            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass
