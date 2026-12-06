import re

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.chunk import DocumentChunk
from ...models.document import Document
from ...models.project import Project
from ...models.retrieval import ChunkEmbedding, ContextItem, ContextPackage
from ...schemas.retrieval import ContextPackageCreate, ContextPackageRead
from ...services.embeddings import EmbeddingProvider, cosine_similarity

router = APIRouter()
provider = EmbeddingProvider()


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
def embed_document_chunks(document_id: str, db: Session = Depends(get_db)) -> dict:
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).all()
    created = 0
    for chunk in chunks:
        existing = db.query(ChunkEmbedding).filter(ChunkEmbedding.chunk_id == chunk.id).first()
        if existing:
            continue
        db.add(ChunkEmbedding(
            project_id=document.project_id,
            chunk_id=chunk.id,
            provider="deterministic-local",
            dimensions=provider.dimensions,
            vector_json=provider.embed(chunk.content),
        ))
        created += 1

    db.commit()
    return {"document_id": document_id, "created": created, "provider": "deterministic-local"}


@router.post(
    "/context-packages",
    response_model=ContextPackageRead,
    status_code=status.HTTP_201_CREATED,
    tags=["retrieval"],
)
def create_context_package(request: ContextPackageCreate, db: Session = Depends(get_db)) -> dict:
    project = db.query(Project).filter(Project.id == request.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    query_embedding = provider.embed(request.query)
    query_tokens = set(re.findall(r"[a-z0-9]+", request.query.lower()))
    embeddings = (
        db.query(ChunkEmbedding)
        .filter(ChunkEmbedding.project_id == request.project_id)
        .all()
    )

    ranked: list[tuple[float, DocumentChunk]] = []
    for embedding in embeddings:
        chunk = db.query(DocumentChunk).filter(DocumentChunk.id == embedding.chunk_id).first()
        if not chunk:
            continue
        chunk_tokens = set(re.findall(r"[a-z0-9]+", chunk.content.lower()))
        lexical = len(query_tokens & chunk_tokens) / max(len(query_tokens), 1)
        semantic = cosine_similarity(query_embedding, embedding.vector_json)
        score = (lexical * 0.75) + (max(semantic, 0.0) * 0.25)
        if lexical or semantic > 0:
            ranked.append((score, chunk))

    ranked.sort(key=lambda result: (-result[0], result[1].created_at, result[1].chunk_index))
    selected = ranked[:request.limit]

    package = ContextPackage(
        project_id=request.project_id,
        query=request.query,
        limit_count=request.limit,
        package_metadata={"retrieval": "lexical-semantic-hybrid", "provider": "deterministic-local"},
    )
    db.add(package)
    db.flush()

    items: list[dict] = []
    for rank, (score, chunk) in enumerate(selected, start=1):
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
            item_metadata={"retrieval": "lexical-semantic-hybrid"},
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
        "items": items,
    }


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
        "items": [_item_payload(item) for item in items],
    }
