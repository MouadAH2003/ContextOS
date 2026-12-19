import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.document import Document, DocumentVersion
from ...models.project import Project
from ...models.source import Source
from ...schemas.document import DocumentCreate, DocumentRead
from ...services.content_normalizer import content_sha256, normalize_content

router = APIRouter()


@router.get("/documents", response_model=list[DocumentRead], tags=["documents"])
def list_documents(
    project_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = db.query(Document)
    if project_id is not None:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        query = query.filter(Document.project_id == project_id)
    documents = query.order_by(Document.created_at.desc()).all()
    return [
        {
            "id": doc.id,
            "project_id": doc.project_id,
            "source_id": doc.source_id,
            "title": doc.title,
            "content_type": doc.content_type,
            "content": doc.content,
            "content_sha256": doc.content_sha256,
            "source_uri": doc.source_uri,
            "source_timestamp": doc.source_timestamp,
            "metadata": doc.document_metadata,
            "created_at": doc.created_at,
            "updated_at": doc.updated_at,
            "versions": [
                {
                    "id": version.id,
                    "document_id": version.document_id,
                    "version_number": version.version_number,
                    "content": version.content,
                    "content_sha256": version.content_sha256,
                    "source_uri": version.source_uri,
                    "source_timestamp": version.source_timestamp,
                    "metadata": version.version_metadata,
                    "created_at": version.created_at,
                }
                for version in doc.versions
            ],
        }
        for doc in documents
    ]


@router.post(
    "/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    tags=["documents"],
)
def create_document(document: DocumentCreate, db: Session = Depends(get_db)) -> dict:
    project = db.query(Project).filter(Project.id == document.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    source = db.query(Source).filter(Source.id == document.source_id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Source not found.")

    if source.project_id != document.project_id:
        raise HTTPException(status_code=400, detail="Source does not belong to the provided project.")

    try:
        normalized_content = normalize_content(document.content_type, document.content)
    except (json.JSONDecodeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=f"Invalid {document.content_type} content.") from error

    source_uri = document.source_uri or source.location
    content_hash = content_sha256(normalized_content)
    db_document = Document(
        project_id=document.project_id,
        source_id=document.source_id,
        title=document.title,
        content_type=document.content_type,
        content=normalized_content,
        content_sha256=content_hash,
        source_uri=source_uri,
        source_timestamp=document.source_timestamp,
        document_metadata=document.metadata,
    )
    db.add(db_document)
    db.flush()

    initial_version = DocumentVersion(
        document_id=db_document.id,
        version_number=1,
        content=db_document.content,
        content_sha256=db_document.content_sha256,
        source_uri=db_document.source_uri,
        source_timestamp=db_document.source_timestamp,
        version_metadata=db_document.document_metadata,
    )
    db.add(initial_version)
    db.commit()
    db.refresh(db_document)
    db.refresh(initial_version)
    return {
        "id": db_document.id,
        "project_id": db_document.project_id,
        "source_id": db_document.source_id,
        "title": db_document.title,
        "content_type": db_document.content_type,
        "content": db_document.content,
        "content_sha256": db_document.content_sha256,
        "source_uri": db_document.source_uri,
        "source_timestamp": db_document.source_timestamp,
        "metadata": db_document.document_metadata,
        "created_at": db_document.created_at,
        "updated_at": db_document.updated_at,
        "versions": [
            {
                "id": initial_version.id,
                "document_id": initial_version.document_id,
                "version_number": initial_version.version_number,
                "content": initial_version.content,
                "content_sha256": initial_version.content_sha256,
                "source_uri": initial_version.source_uri,
                "source_timestamp": initial_version.source_timestamp,
                "metadata": initial_version.version_metadata,
                "created_at": initial_version.created_at,
            }
        ],
    }
