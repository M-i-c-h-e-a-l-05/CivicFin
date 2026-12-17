from dataclasses import dataclass, field
from pathlib import Path
import hashlib

import pymupdf


@dataclass
class ExtractedPage:
    page_number: int
    text: str


@dataclass
class ExtractedDocument:
    document_id: str
    filename: str
    file_hash: str
    total_pages: int
    pages: list[ExtractedPage] = field(default_factory=list)
    verification_status: str = "pending"


class PDFExtractionError(Exception):
    """Raised when a PDF cannot be safely extracted."""


def calculate_sha256(file_path: Path) -> str:
    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(block)

    return sha256.hexdigest()


def extract_pdf(file_path: str | Path) -> ExtractedDocument:
    path = Path(file_path)

    if not path.exists():
        raise PDFExtractionError("PDF file does not exist.")

    if not path.is_file():
        raise PDFExtractionError("Provided path is not a file.")

    if path.suffix.lower() != ".pdf":
        raise PDFExtractionError("Only PDF files are supported.")

    if path.stat().st_size == 0:
        raise PDFExtractionError("PDF file is empty.")

    file_hash = calculate_sha256(path)

    try:
        with pymupdf.open(path) as pdf:
            if pdf.is_encrypted:
                raise PDFExtractionError(
                    "Encrypted PDFs are not supported."
                )

            if pdf.page_count == 0:
                raise PDFExtractionError("PDF contains no pages.")

            pages = []

            for index, page in enumerate(pdf):
                text = page.get_text("text").strip()

                pages.append(
                    ExtractedPage(
                        page_number=index + 1,
                        text=text,
                    )
                )

            if not any(page.text for page in pages):
                raise PDFExtractionError(
                    "PDF contains no extractable text."
                )

            return ExtractedDocument(
                document_id=file_hash,
                filename=path.name,
                file_hash=file_hash,
                total_pages=pdf.page_count,
                pages=pages,
            )

    except PDFExtractionError:
        raise

    except Exception as exc:
        raise PDFExtractionError(
            "Unable to process PDF file."
        ) from exc