
import hashlib
import hmac
import os
import secrets
import stat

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
    created: bool = False


class SecureDocumentStorage:
    """Content-addressed storage with symlink-resistant directory access."""

    DIRECTORY_MODE = 0o700
    TEMP_FILE_MODE = 0o600
    STORED_FILE_MODE = 0o400
    HASH_BLOCK_SIZE = 1024 * 1024

    def __init__(
        self,
        root_dir: str | Path,
        webroot: str | Path | None = None,
    ):
        self.root = Path(
            os.path.abspath(
                os.path.expanduser(str(root_dir))
            )
        )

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

    @staticmethod
    def _directory_flags() -> int:
        return (
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )

    @staticmethod
    def _file_flags() -> int:
        return (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )

    @classmethod
    def _open_directory(
        cls,
        directory: Path,
        create: bool,
        final_mode: int | None = None,
    ) -> int:
        """
        Open a directory by traversing each component without following
        symbolic links. Return an open descriptor for the final directory.
        """

        directory = Path(
            os.path.abspath(str(directory))
        )

        if not directory.is_absolute():
            raise SecureStorageError("Directory must be absolute.")

        descriptor = os.open("/", cls._directory_flags())

        try:
            for component in directory.parts[1:]:
                if component in ("", ".", ".."):
                    raise SecureStorageError(
                        "Invalid directory component."
                    )

                try:
                    next_descriptor = os.open(
                        component,
                        cls._directory_flags(),
                        dir_fd=descriptor,
                    )

                except FileNotFoundError:
                    if not create:
                        raise

                    os.mkdir(
                        component,
                        mode=cls.DIRECTORY_MODE,
                        dir_fd=descriptor,
                    )

                    next_descriptor = os.open(
                        component,
                        cls._directory_flags(),
                        dir_fd=descriptor,
                    )

                os.close(descriptor)
                descriptor = next_descriptor

            if final_mode is not None:
                os.fchmod(descriptor, final_mode)

            return descriptor

        except SecureStorageError:
            os.close(descriptor)
            raise

        except OSError as exc:
            os.close(descriptor)
            raise SecureStorageError(
                "Unable to safely open storage directory."
            ) from exc

    @classmethod
    def _open_file_without_symlinks(
        cls,
        path: Path,
    ) -> int:
        """Open a regular file without following symlinks in its path."""

        path = Path(os.path.abspath(str(path)))
        parent_descriptor = cls._open_directory(
            path.parent,
            create=False,
        )

        try:
            descriptor = os.open(
                path.name,
                cls._file_flags(),
                dir_fd=parent_descriptor,
            )
        except OSError as exc:
            raise SecureStorageError(
                "Unable to safely open source document."
            ) from exc
        finally:
            os.close(parent_descriptor)

        return descriptor

    def _initialize_root(self) -> None:
        descriptor = self._open_directory(
            self.root,
            create=True,
            final_mode=self.DIRECTORY_MODE,
        )
        os.close(descriptor)

    @classmethod
    def _initialize_directory(cls, directory: Path) -> None:
        descriptor = cls._open_directory(
            directory,
            create=True,
            final_mode=cls.DIRECTORY_MODE,
        )
        os.close(descriptor)

    @staticmethod
    def _validate_hash(value: str) -> bool:
        if not isinstance(value, str) or len(value) != 64:
            return False

        try:
            int(value, 16)
            return True
        except ValueError:
            return False

    @classmethod
    def _hash_descriptor(
        cls,
        descriptor: int,
        required_mode: int | None = None,
    ) -> tuple[str, int]:
        """Hash an already-open descriptor and validate its file type."""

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

        digest = hashlib.sha256()
        total_size = 0

        with os.fdopen(os.dup(descriptor), "rb") as source:
            while True:
                block = source.read(cls.HASH_BLOCK_SIZE)

                if not block:
                    break

                digest.update(block)
                total_size += len(block)

        return digest.hexdigest(), total_size

    @classmethod
    def _hash_file(
        cls,
        path: Path,
        required_mode: int | None = None,
    ) -> tuple[str, int]:
        descriptor = cls._open_file_without_symlinks(path)

        try:
            return cls._hash_descriptor(
                descriptor,
                required_mode=required_mode,
            )
        finally:
            os.close(descriptor)

    @staticmethod
    def _stat_identity(file_stat: os.stat_result) -> tuple:
        """Metadata used to detect source replacement or modification."""

        return (
            file_stat.st_dev,
            file_stat.st_ino,
            file_stat.st_size,
            file_stat.st_mtime_ns,
            file_stat.st_ctime_ns,
        )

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

    def _verify_existing_at(
        self,
        directory_descriptor: int,
        destination_name: str,
        destination_path: Path,
        expected_hash: str,
        expected_size: int,
    ) -> StoredDocument:
        try:
            descriptor = os.open(
                destination_name,
                self._file_flags(),
                dir_fd=directory_descriptor,
            )
        except OSError as exc:
            raise SecureStorageError(
                "Unable to safely open existing stored document."
            ) from exc

        try:
            actual_hash, actual_size = self._hash_descriptor(
                descriptor,
                required_mode=self.STORED_FILE_MODE,
            )
        finally:
            os.close(descriptor)

        if (
            not hmac.compare_digest(actual_hash, expected_hash)
            or actual_size != expected_size
        ):
            raise SecureStorageError(
                "Existing stored document failed integrity validation."
            )

        return StoredDocument(
            document_id=expected_hash,
            path=destination_path,
            size=actual_size,
            sha256=actual_hash,
        )

    def store(
        self,
        downloaded: DownloadedPDF,
    ) -> StoredDocument:
        """Store a verified document in trusted storage."""

        return self._store(downloaded, quarantine=False)

    def store_quarantined(
        self,
        downloaded: DownloadedPDF,
    ) -> StoredDocument:
        """Store an unverified document in quarantine."""

        return self._store(downloaded, quarantine=True)

    def read(self, document_hash: str, quarantine: bool = False) -> bytes:
        """Read and revalidate a content-addressed document without following symlinks."""
        if not self._validate_hash(document_hash):
            raise SecureStorageError("Invalid document identifier.")
        directory = (self.quarantine_root if quarantine else self.root) / document_hash[:2]
        directory_descriptor = self._open_directory(directory, create=False)
        try:
            descriptor = os.open(f"{document_hash}.pdf", self._file_flags(), dir_fd=directory_descriptor)
            try:
                actual_hash, _ = self._hash_descriptor(descriptor)
                if not hmac.compare_digest(actual_hash, document_hash):
                    raise SecureStorageError("Stored document failed integrity validation.")
                os.lseek(descriptor, 0, os.SEEK_SET)
                with os.fdopen(os.dup(descriptor), "rb") as source:
                    return source.read()
            finally:
                os.close(descriptor)
        except OSError as exc:
            raise SecureStorageError("Unable to safely read stored document.") from exc
        finally:
            os.close(directory_descriptor)

    def delete(self, document_hash: str, quarantine: bool = False) -> None:
        """Unlink one content-addressed file through its validated directory descriptor."""
        if not self._validate_hash(document_hash):
            raise SecureStorageError("Invalid document identifier.")
        directory = (self.quarantine_root if quarantine else self.root) / document_hash[:2]
        directory_descriptor = self._open_directory(directory, create=False)
        try:
            name = f"{document_hash}.pdf"
            descriptor = os.open(name, self._file_flags(), dir_fd=directory_descriptor)
            try:
                actual_hash, _ = self._hash_descriptor(descriptor)
                if not hmac.compare_digest(actual_hash, document_hash):
                    raise SecureStorageError("Stored document failed integrity validation.")
            finally:
                os.close(descriptor)
            os.unlink(name, dir_fd=directory_descriptor)
            os.fsync(directory_descriptor)
        except OSError as exc:
            raise SecureStorageError("Unable to safely delete stored document.") from exc
        finally:
            os.close(directory_descriptor)

    def _store(
        self,
        downloaded: DownloadedPDF,
        quarantine: bool,
    ) -> StoredDocument:
        if not isinstance(downloaded, DownloadedPDF):
            raise TypeError("downloaded must be a DownloadedPDF.")

        if (
            not isinstance(downloaded.size, int)
            or isinstance(downloaded.size, bool)
            or downloaded.size <= 0
        ):
            raise SecureStorageError("Invalid downloaded file size.")

        if not self._validate_hash(downloaded.sha256):
            raise SecureStorageError("Invalid SHA-256 value.")

        source_path = Path(downloaded.path)

        # Open the source once. Hashing and copying use this same descriptor.
        source_descriptor = self._open_file_without_symlinks(
            source_path
        )

        try:
            initial_stat = os.fstat(source_descriptor)

            if not stat.S_ISREG(initial_stat.st_mode):
                raise SecureStorageError(
                    "Source document must be a regular file."
                )

            if initial_stat.st_size != downloaded.size:
                raise SecureStorageError(
                    "Downloaded document size mismatch."
                )

            initial_hash, initial_size = self._hash_descriptor(
                source_descriptor
            )

            if initial_size != downloaded.size:
                raise SecureStorageError(
                    "Downloaded document size mismatch."
                )

            if not hmac.compare_digest(
                initial_hash,
                downloaded.sha256,
            ):
                raise SecureStorageError(
                    "Downloaded document hash mismatch."
                )

            document_hash = initial_hash
            directory = self._document_directory(
                document_hash,
                quarantine=quarantine,
            )

            destination = directory / f"{document_hash}.pdf"
            destination_name = destination.name

            directory_descriptor = self._open_directory(
                directory,
                create=False,
            )

            try:
                try:
                    existing_stat = os.stat(
                        destination_name,
                        dir_fd=directory_descriptor,
                        follow_symlinks=False,
                    )
                except FileNotFoundError:
                    existing_stat = None

                if existing_stat is not None:
                    if not stat.S_ISREG(existing_stat.st_mode):
                        raise SecureStorageError(
                            "Existing destination is not a regular file."
                        )

                    return self._verify_existing_at(
                        directory_descriptor,
                        destination_name,
                        destination,
                        document_hash,
                        downloaded.size,
                    )

                temporary_name = (
                    f".civicfin_{secrets.token_hex(16)}.tmp"
                )

                temporary_descriptor = -1
                created_destination = False
                temporary_exists = False
                finalized = False

                try:
                    temporary_descriptor = os.open(
                        temporary_name,
                        (
                            os.O_WRONLY
                            | os.O_CREAT
                            | os.O_EXCL
                            | getattr(os, "O_NOFOLLOW", 0)
                            | getattr(os, "O_CLOEXEC", 0)
                        ),
                        self.TEMP_FILE_MODE,
                        dir_fd=directory_descriptor,
                    )
                    temporary_exists = True

                    copied_hash = hashlib.sha256()
                    copied_size = 0

                    # Rewind the same source descriptor used for initial hash.
                    os.lseek(source_descriptor, 0, os.SEEK_SET)

                    output = os.fdopen(
                        temporary_descriptor,
                        "wb",
                    )
                    temporary_descriptor = -1

                    with output:
                        os.fchmod(
                            output.fileno(),
                            self.TEMP_FILE_MODE,
                        )

                        while True:
                            block = os.read(
                                source_descriptor,
                                self.HASH_BLOCK_SIZE,
                            )

                            if not block:
                                break

                            output.write(block)
                            copied_hash.update(block)
                            copied_size += len(block)

                        output.flush()
                        os.fsync(output.fileno())

                        os.fchmod(
                            output.fileno(),
                            self.STORED_FILE_MODE,
                        )

                    final_source_stat = os.fstat(source_descriptor)

                    if (
                        self._stat_identity(initial_stat)
                        != self._stat_identity(final_source_stat)
                    ):
                        raise SecureStorageError(
                            "Source document changed during storage."
                        )

                    if (
                        copied_size != initial_size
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
                            temporary_name,
                            destination_name,
                            src_dir_fd=directory_descriptor,
                            dst_dir_fd=directory_descriptor,
                            follow_symlinks=False,
                        )
                        created_destination = True

                    except FileExistsError:
                        return self._verify_existing_at(
                            directory_descriptor,
                            destination_name,
                            destination,
                            document_hash,
                            downloaded.size,
                        )

                    # The temporary inode is already read-only before linking.
                    # Confirm final permissions without following symlinks.
                    destination_descriptor = os.open(
                        destination_name,
                        self._file_flags(),
                        dir_fd=directory_descriptor,
                    )

                    try:
                        destination_stat = os.fstat(
                            destination_descriptor
                        )

                        if (
                            not stat.S_ISREG(destination_stat.st_mode)
                            or stat.S_IMODE(destination_stat.st_mode)
                            != self.STORED_FILE_MODE
                        ):
                            raise SecureStorageError(
                                "Stored document permissions are unsafe."
                            )

                        final_hash, final_size = self._hash_descriptor(
                            destination_descriptor,
                            required_mode=self.STORED_FILE_MODE,
                        )

                        if (
                            final_size != downloaded.size
                            or not hmac.compare_digest(
                                final_hash,
                                document_hash,
                            )
                        ):
                            raise SecureStorageError(
                                "Stored document failed integrity validation."
                            )
                    finally:
                        os.close(destination_descriptor)

                    os.unlink(
                        temporary_name,
                        dir_fd=directory_descriptor,
                    )
                    temporary_exists = False

                    os.fsync(directory_descriptor)

                    finalized = True

                    return StoredDocument(
                        document_id=document_hash,
                        path=destination,
                        size=downloaded.size,
                        sha256=document_hash,
                        created=True,
                    )

                except SecureStorageError:
                    raise

                except OSError as exc:
                    raise SecureStorageError(
                        "Secure document storage failed."
                    ) from exc

                finally:
                    if temporary_descriptor >= 0:
                        os.close(temporary_descriptor)

                    if created_destination and not finalized:
                        try:
                            os.unlink(
                                destination_name,
                                dir_fd=directory_descriptor,
                            )
                            os.fsync(directory_descriptor)
                        except FileNotFoundError:
                            pass
                        except OSError as exc:
                            raise SecureStorageError(
                                "Unable to remove incomplete stored document."
                            ) from exc

                    if temporary_exists:
                        try:
                            os.unlink(
                                temporary_name,
                                dir_fd=directory_descriptor,
                            )
                        except FileNotFoundError:
                            pass
                        except OSError as exc:
                            raise SecureStorageError(
                                "Unable to remove temporary storage file."
                            ) from exc

            finally:
                os.close(directory_descriptor)

        finally:
            os.close(source_descriptor)
