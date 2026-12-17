import pytest

from backend.app.ingestion.pdf_extractor import (
    ExtractedDocument,
    ExtractedPage,
)
from backend.app.ingestion.chunker import chunk_document


@pytest.fixture
def sample_document():
    return ExtractedDocument(
        document_id="test-document",
        filename="sample.pdf",
        file_hash="test-hash",
        total_pages=2,
        pages=[
            ExtractedPage(
                page_number=1,
                text="A" * 100,
            ),
            ExtractedPage(
                page_number=2,
                text="B" * 100,
            ),
        ],
    )


def test_chunk_document_returns_chunks(sample_document):
    chunks = chunk_document(
        sample_document,
        chunk_size=60,
        overlap=10,
    )

    assert len(chunks) > 0


def test_chunk_ids_are_unique(sample_document):
    chunks = chunk_document(
        sample_document,
        chunk_size=60,
        overlap=10,
    )

    ids = [chunk.chunk_id for chunk in chunks]

    assert len(ids) == len(set(ids))


def test_chunk_document_provenance(sample_document):
    chunks = chunk_document(
        sample_document,
        chunk_size=60,
        overlap=10,
    )

    for chunk in chunks:
        assert chunk.document_id == "test-document"
        assert chunk.start_page >= 1
        assert chunk.end_page <= 2
        assert chunk.start_page <= chunk.end_page


def test_chunk_verification_status(sample_document):
    chunks = chunk_document(sample_document)

    assert all(
        chunk.verification_status == "pending"
        for chunk in chunks
    )


def test_invalid_chunk_size(sample_document):
    with pytest.raises(ValueError):
        chunk_document(sample_document, chunk_size=0)


def test_invalid_overlap(sample_document):
    with pytest.raises(ValueError):
        chunk_document(
            sample_document,
            chunk_size=100,
            overlap=100,
        )


def test_negative_overlap(sample_document):
    with pytest.raises(ValueError):
        chunk_document(
            sample_document,
            chunk_size=100,
            overlap=-1,
        )


def test_empty_document():
    document = ExtractedDocument(
        document_id="empty",
        filename="empty.pdf",
        file_hash="empty-hash",
        total_pages=0,
        pages=[],
    )

    assert chunk_document(document) == []

def test_chunk_overlap_preserves_word_boundaries():
    document = ExtractedDocument(
        document_id="overlap-test",
        filename="sample.pdf",
        file_hash="hash",
        total_pages=1,
        pages=[
            ExtractedPage(
                page_number=1,
                text="alpha bravo charlie delta echo foxtrot",
            )
        ],
    )

    chunks = chunk_document(
        document,
        chunk_size=20,
        overlap=10,
    )

    assert len(chunks) > 1

    for chunk in chunks:
        assert all(
            word.isalpha()
            for word in chunk.text.split()
        )


def test_chunk_tracks_exact_page_numbers():
    document = ExtractedDocument(
        document_id="page-test",
        filename="sample.pdf",
        file_hash="hash",
        total_pages=3,
        pages=[
            ExtractedPage(1, "First page content"),
            ExtractedPage(2, "Second page content"),
            ExtractedPage(3, "Third page content"),
        ],
    )

    chunks = chunk_document(
        document,
        chunk_size=25,
        overlap=5,
    )

    for chunk in chunks:
        assert chunk.page_numbers
        assert chunk.start_page == min(chunk.page_numbers)
        assert chunk.end_page == max(chunk.page_numbers)