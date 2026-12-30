from uuid import uuid5

from enterprise_document_assistant.models.chunk import DocumentChunk
from enterprise_document_assistant.models.document import ExtractedDocument


class DocumentChunker:
    def __init__(self, *, chunk_size_chars: int = 1600, overlap_chars: int = 200):
        if chunk_size_chars < 1:
            raise ValueError("chunk_size_chars must be positive.")
        if overlap_chars < 0 or overlap_chars >= chunk_size_chars:
            raise ValueError("overlap_chars must be non-negative and smaller than chunk_size_chars.")
        self.chunk_size_chars = chunk_size_chars
        self.overlap_chars = overlap_chars

    def chunk_document(self, document: ExtractedDocument) -> list[DocumentChunk]:
        text = document.text.strip()
        if not text:
            return []

        chunks: list[DocumentChunk] = []
        start = 0
        while start < len(text):
            hard_end = min(start + self.chunk_size_chars, len(text))
            end = self._find_chunk_end(text, start, hard_end)
            chunk_text = text[start:end].strip()
            if chunk_text:
                index = len(chunks)
                chunk_id = uuid5(document.document_id, f"char-v1:{index}")
                chunks.append(
                    DocumentChunk(
                        chunk_id=chunk_id,
                        document_id=document.document_id,
                        chunk_index=index,
                        text=chunk_text,
                        filename=document.filename,
                        media_type=document.media_type,
                        document_sha256=document.sha256,
                        metadata=document.metadata.model_copy(deep=True),
                    )
                )
            if end >= len(text):
                break

            next_start = max(start + 1, end - self.overlap_chars)
            if next_start < end and not text[next_start].isspace():
                whitespace = max(
                    text.rfind(" ", start, next_start),
                    text.rfind("\n", start, next_start),
                    text.rfind("\t", start, next_start),
                )
                if whitespace > start:
                    next_start = whitespace + 1
            start = next_start

        return chunks

    def _find_chunk_end(self, text: str, start: int, hard_end: int) -> int:
        if hard_end == len(text):
            return hard_end

        minimum_boundary = start + (self.chunk_size_chars * 3 // 5)
        separators = ("\n\n", "\n", ". ", "? ", "! ", " ")
        candidates = [
            (text.rfind(separator, minimum_boundary, hard_end), len(separator))
            for separator in separators
        ]
        position, separator_length = max(candidates, key=lambda candidate: candidate[0])
        if position >= minimum_boundary:
            return position + separator_length
        return hard_end
