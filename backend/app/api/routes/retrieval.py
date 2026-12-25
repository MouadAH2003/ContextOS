import re

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.chunk import DocumentChunk
from ...models.document import Document
from ...models.project import Project
from ...models.retrieval import ChunkEmbedding, ContextItem, ContextPackage
from ...schemas.retrieval import ContextPackageCreate, ContextPackageRead
from ...services.embeddings import EmbeddingProvider, cosine_similarity, get_embedding_provider

router = APIRouter()


@router.get("/context-packages", response_model=list[ContextPackageRead], tags=["retrieval"])
def list_context_packages(project_id: str, db: Session = Depends(get_db)) -> list[dict]:
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    packages = (
        db.query(ContextPackage)
        .filter(ContextPackage.project_id == project_id)
        .order_by(ContextPackage.created_at.desc())
        .all()
    )
    return [_package_payload(package, db) for package in packages]


@router.get("/context-packages/{package_id}", response_model=ContextPackageRead, tags=["retrieval"])
def get_context_package(package_id: str, db: Session = Depends(get_db)) -> dict:
    package = db.query(ContextPackage).filter(ContextPackage.id == package_id).first()
    if not package:
        raise HTTPException(status_code=404, detail="Context package not found.")
    return _package_payload(package, db)


@router.post("/documents/{document_id}/embeddings", status_code=status.HTTP_201_CREATED, tags=["retrieval"])
def embed_document_chunks(
    document_id: str,
    db: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> dict:
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).all()
    existing = {
        embedding.chunk_id: embedding
        for embedding in db.query(ChunkEmbedding)
        .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
        .filter(DocumentChunk.document_id == document_id)
    }
    new = [chunk for chunk in chunks if chunk.id not in existing]
    for chunk, vector in zip(new, provider.embed([chunk.content for chunk in new])):
        db.add(ChunkEmbedding(
            project_id=document.project_id,
            chunk_id=chunk.id,
            provider=provider.name,
            dimensions=provider.dimensions,
            vector_json=vector,
        ))
    updated = _update_outdated(
        [(existing[chunk.id], chunk) for chunk in chunks if chunk.id in existing], provider
    )

    db.commit()
    return {
        "document_id": document_id,
        "created": len(new),
        "updated": updated,
        "provider": provider.name,
    }


@router.post(
    "/context-packages",
    response_model=ContextPackageRead,
    status_code=status.HTTP_201_CREATED,
    tags=["retrieval"],
)
def create_context_package(
    request: ContextPackageCreate,
    db: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_embedding_provider),
) -> dict:
    project = db.query(Project).filter(Project.id == request.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    query_embedding = provider.embed([request.query])[0]
    query_tokens = set(re.findall(r"[a-z0-9]+", request.query.lower()))
    embedded_chunks = [
        (embedding, chunk)
        for embedding, chunk in db.query(ChunkEmbedding, DocumentChunk)
        .join(DocumentChunk, DocumentChunk.id == ChunkEmbedding.chunk_id)
        .filter(ChunkEmbedding.project_id == request.project_id)
    ]
    # Chunks embedded before the provider was changed can't be compared with this query.
    _update_outdated(embedded_chunks, provider)

    ranked: list[tuple[float, float, float, DocumentChunk]] = []
    for embedding, chunk in embedded_chunks:
        chunk_tokens = set(re.findall(r"[a-z0-9]+", chunk.content.lower()))
        lexical = len(query_tokens & chunk_tokens) / max(len(query_tokens), 1)
        semantic = max(cosine_similarity(query_embedding, embedding.vector_json), 0.0)
        score = lexical * (1 - provider.semantic_weight) + semantic * provider.semantic_weight
        if score > 0:
            ranked.append((score, lexical, semantic, chunk))

    ranked.sort(key=lambda result: (-result[0], result[3].created_at, result[3].chunk_index))
    selected = ranked[:request.limit]

    package = ContextPackage(
        project_id=request.project_id,
        query=request.query,
        limit_count=request.limit,
        package_metadata={
            "retrieval": "lexical-semantic-hybrid",
            "provider": provider.name,
            "semantic_weight": provider.semantic_weight,
        },
    )
    db.add(package)
    db.flush()

    items: list[dict] = []
    for rank, (score, lexical, semantic, chunk) in enumerate(selected, start=1):
        item = ContextItem(
            package_id=package.id,
            chunk_id=chunk.id,
            project_id=chunk.project_id,
            document_id=chunk.document_id,
            document_version_id=chunk.document_version_id,
            source_id=chunk.source_id,
            content=chunk.content,
            source_uri=chunk.source_uri,
            source_timestamp=chunk.source_timestamp,
            relevance_score=round(score, 6),
            rank=rank,
            item_metadata={
                "retrieval": "lexical-semantic-hybrid",
                "lexical_score": round(lexical, 6),
                "semantic_score": round(semantic, 6),
            },
        )
        db.add(item)
        db.flush()
        items.append(_item_payload(item))

    db.commit()
    db.refresh(package)
    return {
        "id": package.id,
        "project_id": package.project_id,
        "query": package.query,
        "limit_count": package.limit_count,
        "created_at": package.created_at,
        "metadata": package.package_metadata,
        "items": items,
    }


def _update_outdated(
    embedded_chunks: list[tuple[ChunkEmbedding, DocumentChunk]], provider: EmbeddingProvider
) -> int:
    """Embed again the chunks whose vectors came from another provider."""
    outdated = [pair for pair in embedded_chunks if pair[0].provider != provider.name]
    vectors = provider.embed([chunk.content for _, chunk in outdated])
    for (embedding, _), vector in zip(outdated, vectors):
        embedding.provider = provider.name
        embedding.dimensions = provider.dimensions
        embedding.vector_json = vector
    return len(outdated)


def _item_payload(item: ContextItem) -> dict:
    return {
        "id": item.id,
        "chunk_id": item.chunk_id,
        "project_id": item.project_id,
        "document_id": item.document_id,
        "document_version_id": item.document_version_id,
        "source_id": item.source_id,
        "content": item.content,
        "source_uri": item.source_uri,
        "source_timestamp": item.source_timestamp,
        "relevance_score": item.relevance_score,
        "rank": item.rank,
        "metadata": item.item_metadata,
    }


def _package_payload(package: ContextPackage, db: Session) -> dict:
    items = (
        db.query(ContextItem)
        .filter(ContextItem.package_id == package.id)
        .order_by(ContextItem.rank.asc())
        .all()
    )
    return {
        "id": package.id,
        "project_id": package.project_id,
        "query": package.query,
        "limit_count": package.limit_count,
        "created_at": package.created_at,
        "metadata": package.package_metadata,
        "items": [_item_payload(item) for item in items],
    }
