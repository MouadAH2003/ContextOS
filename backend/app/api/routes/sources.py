from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.project import Project
from ...models.source import Source
from ...schemas.source import SourceCreate, SourceRead

router = APIRouter()


@router.get("/sources", response_model=list[SourceRead], tags=["sources"])
def list_sources(db: Session = Depends(get_db)) -> list[Source]:
    return db.query(Source).order_by(Source.created_at.desc()).all()


@router.post(
    "/sources",
    response_model=SourceRead,
    status_code=status.HTTP_201_CREATED,
    tags=["sources"],
)
def create_source(source: SourceCreate, db: Session = Depends(get_db)) -> Source:
    project = db.query(Project).filter(Project.id == source.project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found.")

    db_source = Source(
        project_id=source.project_id,
        name=source.name,
        source_type=source.source_type,
        location=source.location,
        source_metadata=source.source_metadata,
    )
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source
