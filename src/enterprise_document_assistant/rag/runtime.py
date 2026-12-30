from dataclasses import dataclass

from qdrant_client import QdrantClient

from enterprise_document_assistant.core.config import Settings
from enterprise_document_assistant.rag.indexing import DocumentIndexer
from enterprise_document_assistant.rag.qdrant_store import QdrantVectorStore
from enterprise_document_assistant.rag.retrieval import SemanticRetriever
from enterprise_document_assistant.services.chunking import DocumentChunker
from enterprise_document_assistant.services.embeddings import FastEmbedProvider


@dataclass
class RAGServices:
    indexer: DocumentIndexer
    retriever: SemanticRetriever
    qdrant_client: QdrantClient

    def close(self) -> None:
        self.qdrant_client.close()


def create_rag_services(settings: Settings) -> RAGServices:
    api_key = (
        settings.qdrant_api_key.get_secret_value()
        if settings.qdrant_api_key is not None
        else None
    )
    client = QdrantClient(url=settings.qdrant_url, api_key=api_key)
    vector_store = QdrantVectorStore(
        client,
        collection_name=settings.qdrant_collection,
        vector_dimensions=settings.embedding_dimensions,
        embedding_model_name=settings.embedding_model_name,
    )
    embeddings = FastEmbedProvider(
        model_name=settings.embedding_model_name,
        dimensions=settings.embedding_dimensions,
    )
    indexer = DocumentIndexer(
        chunker=DocumentChunker(
            chunk_size_chars=settings.rag_chunk_size_chars,
            overlap_chars=settings.rag_chunk_overlap_chars,
        ),
        embeddings=embeddings,
        vector_store=vector_store,
    )
    retriever = SemanticRetriever(
        embeddings=embeddings,
        vector_store=vector_store,
        default_limit=settings.rag_retrieval_top_k,
    )
    return RAGServices(
        indexer=indexer,
        retriever=retriever,
        qdrant_client=client,
    )
