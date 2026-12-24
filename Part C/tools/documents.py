"""Week 2 DocuMind RAG retriever wrapped as a validated agent tool."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_LOCK = threading.Lock()
_EMBEDDING_MODELS: dict[str, Any] = {}
_CHROMA_CLIENTS: dict[str, Any] = {}


class DocumentSearchInput(BaseModel):
    """Schema for semantic search over indexed Week 2 policy documents."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(
        ...,
        min_length=2,
        max_length=400,
        description=(
            "Natural-language question or topic to search inside the Week 2 indexed PDF "
            "documents (Employee Leave & Attendance Policy, Information Security & Data Handling Policy)."
        ),
    )
    top_k: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Number of most relevant document passages to retrieve (1 to 8).",
    )
    source_filter: str | None = Field(
        default=None,
        max_length=120,
        description=(
            "Optional exact PDF filename to restrict retrieval, e.g. 'Employee Leave.pdf' "
            "or 'Document 2.pdf'."
        ),
    )

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Document query must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("source_filter")
    @classmethod
    def validate_source_filter(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


def _get_embedding_model(model_name: str):
    with _LOCK:
        if model_name not in _EMBEDDING_MODELS:
            from sentence_transformers import SentenceTransformer

            _EMBEDDING_MODELS[model_name] = SentenceTransformer(model_name)
        return _EMBEDDING_MODELS[model_name]


def _get_collection(chroma_path: Path, collection_name: str):
    resolved = str(chroma_path.resolve())
    with _LOCK:
        if resolved not in _CHROMA_CLIENTS:
            if not chroma_path.exists():
                raise FileNotFoundError(
                    f"ChromaDB store not found at '{resolved}'. "
                    "Set CHROMA_PATH in .env or index PDFs in Week 2/Part_C first."
                )
            import chromadb

            _CHROMA_CLIENTS[resolved] = chromadb.PersistentClient(path=resolved)
        client = _CHROMA_CLIENTS[resolved]
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def get_index_status(chroma_path: Path, collection_name: str) -> dict[str, Any]:
    """Inspect indexed Week 2 documents without loading the embedding model."""
    try:
        collection = _get_collection(chroma_path, collection_name)
        total = collection.count()
        if total == 0:
            return {"ready": False, "total_chunks": 0, "documents": [], "path": str(chroma_path)}
        data = collection.get(include=["metadatas"])
        sources: dict[str, set[int]] = {}
        chunk_counts: dict[str, int] = {}
        for meta in data.get("metadatas") or []:
            if not meta:
                continue
            name = str(meta.get("source", "Unknown"))
            page = int(meta.get("page", 0) or 0)
            sources.setdefault(name, set())
            if page > 0:
                sources[name].add(page)
            chunk_counts[name] = chunk_counts.get(name, 0) + 1
        docs = [
            {"name": name, "pages": len(pages), "chunks": chunk_counts[name]}
            for name, pages in sorted(sources.items())
        ]
        return {"ready": True, "total_chunks": total, "documents": docs, "path": str(chroma_path)}
    except Exception as exc:
        return {"ready": False, "total_chunks": 0, "documents": [], "path": str(chroma_path), "error": str(exc)}


def search_documents(
    query: str,
    top_k: int = 4,
    source_filter: str | None = None,
    *,
    chroma_path: Path,
    collection_name: str = "documind_documents",
    embedding_model_name: str = "all-MiniLM-L6-v2",
) -> dict[str, Any]:
    """Retrieve semantically similar chunks from the Week 2 DocuMind ChromaDB store."""
    params = DocumentSearchInput(
        query=query,
        top_k=top_k,
        source_filter=source_filter,
    )

    collection = _get_collection(chroma_path, collection_name)
    available = collection.count()
    if available == 0:
        return {
            "query": params.query,
            "total_chunks_indexed": 0,
            "passage_count": 0,
            "passages": [],
            "note": "Knowledge base is empty. No documents indexed in ChromaDB.",
        }

    model = _get_embedding_model(embedding_model_name)
    query_vector = model.encode([params.query], normalize_embeddings=True).tolist()[0]

    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_vector],
        "n_results": min(params.top_k, available),
        "include": ["documents", "metadatas", "distances"],
    }
    if params.source_filter:
        query_kwargs["where"] = {"source": params.source_filter}

    result = collection.query(**query_kwargs)
    passages = []
    if result and result.get("documents") and result["documents"][0]:
        for doc, meta, dist in zip(
            result["documents"][0],
            result["metadatas"][0],
            result["distances"][0],
        ):
            similarity = max(0.0, min(1.0, 1.0 - float(dist)))
            passages.append(
                {
                    "source": str(meta.get("source", "Unknown document")),
                    "page": meta.get("page", "?"),
                    "chunk": meta.get("chunk", "?"),
                    "similarity": round(similarity, 3),
                    "text": doc,
                }
            )

    return {
        "query": params.query,
        "source_filter": params.source_filter,
        "total_chunks_indexed": available,
        "passage_count": len(passages),
        "passages": passages,
    }
