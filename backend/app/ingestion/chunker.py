from dataclasses import dataclass

from .pdf_extractor import ExtractedDocument


@dataclass
class DocumentChunk:
    chunk_id: str
    document_id: str
    chunk_index: int
    text: str
    start_page: int
    end_page: int
    verification_status: str = "pending"
    page_numbers: list[int] | None = None


def chunk_document(
    document: ExtractedDocument,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[DocumentChunk]:

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError(
            "overlap must be non-negative and smaller than chunk_size."
        )

    # Preserve the page number associated with every word.
    tokens = []

    for page in document.pages:
        for word in page.text.split():
            tokens.append((word, page.page_number))

    chunks = []
    start = 0

    while start < len(tokens):
        end = start
        current_length = 0

        # Build a chunk without splitting words.
        while end < len(tokens):
            word = tokens[end][0]
            additional_length = len(word) + (1 if end > start else 0)

            if current_length + additional_length > chunk_size:
                break

            current_length += additional_length
            end += 1

        # Allow a single oversized word rather than dropping it.
        if end == start:
            end += 1

        selected_tokens = tokens[start:end]

        text = " ".join(word for word, _ in selected_tokens)
        page_numbers = sorted({
            page_number
            for _, page_number in selected_tokens
        })

        chunk_index = len(chunks)

        chunks.append(
            DocumentChunk(
                chunk_id=f"{document.document_id}:{chunk_index}",
                document_id=document.document_id,
                chunk_index=chunk_index,
                text=text,
                start_page=page_numbers[0],
                end_page=page_numbers[-1],
                page_numbers=page_numbers,
            )
        )

        if end >= len(tokens):
            break

        # Calculate overlap using complete words.
        next_start = end
        overlap_length = 0

        while next_start > start:
            word = tokens[next_start - 1][0]
            additional_length = len(word) + (
                1 if overlap_length > 0 else 0
            )

            if overlap_length + additional_length > overlap:
                break

            overlap_length += additional_length
            next_start -= 1

        # Guarantee progress even for unusually long words.
        start = max(start + 1, next_start)

    return chunks