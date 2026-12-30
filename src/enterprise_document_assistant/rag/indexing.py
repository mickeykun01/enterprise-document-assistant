from enterprise_document_assistant.models.chunk import DocumentChunk
from enterprise_document_assistant.models.document import ExtractedDocument
from enterprise_document_assistant.rag.vector_store import VectorStore
from enterprise_document_assistant.services.chunking import DocumentChunker
from enterprise_document_assistant.services.embeddings import EmbeddingProvider


class DocumentIndexer:
    def __init__(
        self,
        *,
        chunker: DocumentChunker,
        embeddings: EmbeddingProvider,
        vector_store: VectorStore,
    ) -> None:
        self._chunker = chunker
        self._embeddings = embeddings
        self._vector_store = vector_store

    def index(self, document: ExtractedDocument) -> list[DocumentChunk]:
        chunks = self._chunker.chunk_document(document)
        if not chunks:
            return []

        vectors = self._embeddings.embed_documents([chunk.text for chunk in chunks])
        if len(vectors) != len(chunks):
            raise ValueError(
                f"Expected {len(chunks)} embeddings, received {len(vectors)}."
            )
        self._vector_store.upsert(chunks, vectors)
        return chunks
