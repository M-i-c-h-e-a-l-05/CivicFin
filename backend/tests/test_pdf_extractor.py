import pymupdf
import pytest

from backend.app.ingestion.pdf_extractor import (
    PDFExtractionError,
    extract_pdf,
)


def create_pdf(path, text="CivicFin test document"):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def test_extract_valid_pdf(tmp_path):
    path = tmp_path / "valid.pdf"
    create_pdf(path)

    result = extract_pdf(path)

    assert result.filename == "valid.pdf"
    assert result.total_pages == 1
    assert result.pages[0].page_number == 1
    assert "CivicFin" in result.pages[0].text
    assert result.verification_status == "pending"


def test_document_hash_is_sha256(tmp_path):
    path = tmp_path / "valid.pdf"
    create_pdf(path)

    result = extract_pdf(path)

    assert len(result.file_hash) == 64
    assert result.document_id == result.file_hash


def test_missing_file():
    with pytest.raises(PDFExtractionError):
        extract_pdf("missing.pdf")


def test_empty_file(tmp_path):
    path = tmp_path / "empty.pdf"
    path.touch()

    with pytest.raises(PDFExtractionError):
        extract_pdf(path)


def test_invalid_pdf(tmp_path):
    path = tmp_path / "invalid.pdf"
    path.write_text("This is not a PDF")

    with pytest.raises(PDFExtractionError):
        extract_pdf(path)


def test_non_pdf_file(tmp_path):
    path = tmp_path / "document.txt"
    path.write_text("Some text")

    with pytest.raises(PDFExtractionError):
        extract_pdf(path)


def test_encrypted_pdf(tmp_path):
    path = tmp_path / "encrypted.pdf"

    doc = pymupdf.open()
    doc.new_page()
    doc.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()

    with pytest.raises(PDFExtractionError):
        extract_pdf(path)


def test_pdf_without_extractable_text(tmp_path):
    path = tmp_path / "image_only.pdf"

    doc = pymupdf.open()
    doc.new_page()
    doc.save(path)
    doc.close()

    with pytest.raises(PDFExtractionError):
        extract_pdf(path)