
import hashlib
import os
import stat
from pathlib import Path

import pytest

from backend.app.retrieval.pdf_downloader import DownloadedPDF
from backend.app.retrieval.secure_storage import (
    SecureDocumentStorage,
    SecureStorageError,
)


@pytest.fixture
def downloaded_pdf(tmp_path):
    source = tmp_path / "download.pdf"
    content = b"%PDF-1.7\nCivicFin secure storage test\n"

    source.write_bytes(content)

    return DownloadedPDF(
        path=source,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )


@pytest.fixture
def storage(tmp_path):
    return SecureDocumentStorage(
        root_dir=tmp_path / "secure_documents",
        webroot=tmp_path / "public",
    )


def test_successful_document_storage(storage, downloaded_pdf):
    result = storage.store(downloaded_pdf)

    assert result.path.exists()
    assert result.path.is_file()
    assert result.size == downloaded_pdf.size
    assert result.sha256 == downloaded_pdf.sha256
    assert result.document_id == downloaded_pdf.sha256
    assert result.path.read_bytes() == downloaded_pdf.path.read_bytes()


def test_document_uses_content_addressed_filename(
    storage,
    downloaded_pdf,
):
    result = storage.store(downloaded_pdf)

    assert result.path.name == f"{downloaded_pdf.sha256}.pdf"
    assert result.path.parent.name == downloaded_pdf.sha256[:2]


def test_correct_sha256_identification(storage, downloaded_pdf):
    result = storage.store(downloaded_pdf)

    actual_hash = hashlib.sha256(
        result.path.read_bytes()
    ).hexdigest()

    assert actual_hash == result.document_id


def test_duplicate_document_is_reused(storage, downloaded_pdf):
    first = storage.store(downloaded_pdf)
    second = storage.store(downloaded_pdf)

    assert first.path == second.path
    assert first.document_id == second.document_id
    assert first.sha256 == second.sha256


def test_modified_source_file_is_rejected(storage, downloaded_pdf):
    downloaded_pdf.path.write_bytes(b"%PDF-1.7\nmodified")

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)


def test_incorrect_hash_is_rejected(storage, downloaded_pdf):
    invalid_download = DownloadedPDF(
        path=downloaded_pdf.path,
        size=downloaded_pdf.size,
        sha256="0" * 64,
    )

    with pytest.raises(SecureStorageError):
        storage.store(invalid_download)


def test_invalid_hash_format_is_rejected(storage, downloaded_pdf):
    invalid_download = DownloadedPDF(
        path=downloaded_pdf.path,
        size=downloaded_pdf.size,
        sha256="invalid",
    )

    with pytest.raises(SecureStorageError):
        storage.store(invalid_download)


def test_incorrect_size_is_rejected(storage, downloaded_pdf):
    invalid_download = DownloadedPDF(
        path=downloaded_pdf.path,
        size=downloaded_pdf.size + 1,
        sha256=downloaded_pdf.sha256,
    )

    with pytest.raises(SecureStorageError):
        storage.store(invalid_download)


def test_symlink_source_is_rejected(storage, downloaded_pdf, tmp_path):
    symlink = tmp_path / "source_link.pdf"
    symlink.symlink_to(downloaded_pdf.path)

    linked_download = DownloadedPDF(
        path=symlink,
        size=downloaded_pdf.size,
        sha256=downloaded_pdf.sha256,
    )

    with pytest.raises(SecureStorageError):
        storage.store(linked_download)


def test_symlink_storage_root_is_rejected(tmp_path):
    real_directory = tmp_path / "real"
    real_directory.mkdir()

    symlink_directory = tmp_path / "linked"
    symlink_directory.symlink_to(
        real_directory,
        target_is_directory=True,
    )

    with pytest.raises(SecureStorageError):
        SecureDocumentStorage(symlink_directory)


def test_symlink_document_directory_is_rejected(
    tmp_path,
    downloaded_pdf,
):
    storage = SecureDocumentStorage(tmp_path / "storage")

    hash_prefix = downloaded_pdf.sha256[:2]
    directory = storage.root / hash_prefix

    directory.symlink_to(
        tmp_path,
        target_is_directory=True,
    )

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)


def test_symlink_destination_is_rejected(
    storage,
    downloaded_pdf,
    tmp_path,
):
    directory = (
        storage.root / downloaded_pdf.sha256[:2]
    )
    directory.mkdir(parents=True)

    destination = directory / f"{downloaded_pdf.sha256}.pdf"
    destination.symlink_to(
        tmp_path / "nonexistent.pdf"
    )

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)


def test_existing_corrupted_document_is_rejected(
    storage,
    downloaded_pdf,
):
    directory = (
        storage.root / downloaded_pdf.sha256[:2]
    )
    directory.mkdir(parents=True)

    destination = directory / f"{downloaded_pdf.sha256}.pdf"
    destination.write_bytes(b"corrupted document")

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)


def test_storage_directory_has_restricted_permissions(
    storage,
    downloaded_pdf,
):
    result = storage.store(downloaded_pdf)

    root_permissions = stat.S_IMODE(
        storage.root.stat().st_mode
    )
    document_directory_permissions = stat.S_IMODE(
        result.path.parent.stat().st_mode
    )

    assert root_permissions == 0o700
    assert document_directory_permissions == 0o700


def test_stored_file_has_read_only_permissions(
    storage,
    downloaded_pdf,
):
    result = storage.store(downloaded_pdf)

    permissions = stat.S_IMODE(
        result.path.stat().st_mode
    )

    assert permissions == 0o400


def test_storage_is_outside_webroot(tmp_path):
    webroot = tmp_path / "public"
    webroot.mkdir()

    with pytest.raises(SecureStorageError):
        SecureDocumentStorage(
            root_dir=webroot / "documents",
            webroot=webroot,
        )


def test_storage_can_be_outside_webroot(tmp_path):
    webroot = tmp_path / "public"
    webroot.mkdir()

    storage = SecureDocumentStorage(
        root_dir=tmp_path / "private_documents",
        webroot=webroot,
    )

    assert storage.root.exists()
    assert storage.root.resolve() != webroot.resolve()


def test_rejects_invalid_downloaded_object(storage):
    with pytest.raises(TypeError):
        storage.store(object())


def test_temporary_file_cleanup_after_storage_failure(
    storage,
    downloaded_pdf,
    monkeypatch,
):
    def fail_link(*args, **kwargs):
        raise OSError("Simulated filesystem failure")

    monkeypatch.setattr(os, "link", fail_link)

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)

    temporary_files = list(
        storage.root.rglob(".civicfin_*.tmp")
    )

    assert temporary_files == []


def test_source_download_is_preserved(storage, downloaded_pdf):
    original_content = downloaded_pdf.path.read_bytes()

    storage.store(downloaded_pdf)

    assert downloaded_pdf.path.exists()
    assert downloaded_pdf.path.read_bytes() == original_content


def test_secure_read_revalidates_content_and_delete_removes_file(storage, downloaded_pdf):
    stored = storage.store_quarantined(downloaded_pdf)
    assert storage.read(stored.sha256, quarantine=True) == downloaded_pdf.path.read_bytes()
    storage.delete(stored.sha256, quarantine=True)
    with pytest.raises(SecureStorageError):
        storage.read(stored.sha256, quarantine=True)


def test_storage_rejects_directory_as_source(storage, tmp_path):
    directory = tmp_path / "not_a_file"
    directory.mkdir()

    invalid_download = DownloadedPDF(
        path=directory,
        size=0,
        sha256=hashlib.sha256(b"").hexdigest(),
    )

    with pytest.raises(SecureStorageError):
        storage.store(invalid_download)


def test_removes_destination_when_final_chmod_fails(
    tmp_path,
    monkeypatch,
):
    import hashlib
    import os

    from backend.app.retrieval.secure_storage import (
        SecureDocumentStorage,
        SecureStorageError,
    )
    from backend.app.retrieval.pdf_downloader import DownloadedPDF

    content = b"%PDF-1.7\nstorage test"
    source = tmp_path / "source.pdf"
    source.write_bytes(content)

    document_hash = hashlib.sha256(content).hexdigest()

    storage_root = tmp_path / "secure_storage"
    storage = SecureDocumentStorage(storage_root)

    original_fchmod = os.fchmod

    def failing_chmod(descriptor, mode):
        if mode == SecureDocumentStorage.STORED_FILE_MODE:
            raise OSError("Simulated final permission failure")

        return original_fchmod(descriptor, mode)

    monkeypatch.setattr(os, "fchmod", failing_chmod)

    downloaded = DownloadedPDF(
        path=source,
        size=len(content),
        sha256=document_hash,
    )

    with pytest.raises(SecureStorageError):
        storage.store(downloaded)

    destination = (
        storage_root / document_hash[:2] / f"{document_hash}.pdf"
    )

    assert not destination.exists()
    assert not list(destination.parent.glob(".civicfin_*.tmp"))


def test_existing_document_with_unsafe_permissions_is_rejected(
    storage,
    downloaded_pdf,
):
    directory = storage.root / downloaded_pdf.sha256[:2]
    directory.mkdir(parents=True)

    destination = directory / f"{downloaded_pdf.sha256}.pdf"
    destination.write_bytes(downloaded_pdf.path.read_bytes())
    destination.chmod(0o644)

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)


def test_temporary_descriptor_closes_if_fchmod_fails(
    storage,
    downloaded_pdf,
    monkeypatch,
):
    captured_descriptors = []

    def fail_fchmod(descriptor, mode):
        captured_descriptors.append(descriptor)
        raise OSError("Simulated permission failure")

    monkeypatch.setattr(os, "fchmod", fail_fchmod)

    with pytest.raises(SecureStorageError):
        storage.store(downloaded_pdf)

    assert len(captured_descriptors) == 1

    with pytest.raises(OSError):
        os.fstat(captured_descriptors[0])

    temporary_files = list(
        storage.root.rglob(".civicfin_*.tmp")
    )
    assert temporary_files == []
