from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.chunk import DocumentChunk
from ...models.document import Document
from ...schemas.chunk import ChunkCreate, ChunkRead
from ...services.chunking import chunk_text

router = APIRouter()


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkRead], tags=["chunks"])
def list_document_chunks(document_id: str, db: Session = Depends(get_db)) -> list[dict]:
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    return [_chunk_payload(chunk) for chunk in chunks]


@router.post(
    "/documents/{document_id}/chunks",
    response_model=list[ChunkRead],
    status_code=status.HTTP_201_CREATED,
    tags=["chunks"],
)
def create_document_chunks(document_id: str, request: ChunkCreate, db: Session = Depends(get_db)) -> list[dict]:
    if request.overlap >= request.chunk_size:
        raise HTTPException(status_code=422, detail="Chunk overlap must be smaller than chunk size.")

    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    if not document.versions:
        raise HTTPException(status_code=409, detail="Document has no version to chunk.")

    latest_version = max(document.versions, key=lambda version: version.version_number)
    db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).delete()

    parts = chunk_text(document.content or "", request.chunk_size, request.overlap)
    chunks: list[DocumentChunk] = []
    for part in parts:
        chunk = DocumentChunk(
            project_id=document.project_id,
            document_id=document.id,
            document_version_id=latest_version.id,
            source_id=document.source_id,
            chunk_index=part.chunk_index,
            content=part.content,
            content_sha256=part.content_sha256,
            start_offset=part.start_offset,
            end_offset=part.end_offset,
            source_uri=latest_version.source_uri,
            source_timestamp=latest_version.source_timestamp,
            chunk_metadata={"chunk_size": request.chunk_size, "overlap": request.overlap},
        )
        db.add(chunk)
        chunks.append(chunk)

    db.commit()
    for chunk in chunks:
        db.refresh(chunk)
    return [_chunk_payload(chunk) for chunk in chunks]


def _chunk_payload(chunk: DocumentChunk) -> dict:
    return {
        "id": chunk.id,
        "project_id": chunk.project_id,
        "document_id": chunk.document_id,
        "document_version_id": chunk.document_version_id,
        "source_id": chunk.source_id,
        "chunk_index": chunk.chunk_index,
        "content": chunk.content,
        "content_sha256": chunk.content_sha256,
        "start_offset": chunk.start_offset,
        "end_offset": chunk.end_offset,
        "source_uri": chunk.source_uri,
        "source_timestamp": chunk.source_timestamp,
        "metadata": chunk.chunk_metadata,
        "created_at": chunk.created_at,
    }
