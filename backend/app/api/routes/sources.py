from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.project import Project
from ...models.source import Source
from ...schemas.source import SourceCreate, SourceRead

router = APIRouter()


@router.get("/sources", response_model=list[SourceRead], tags=["sources"])
def list_sources(
    project_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Source]:
    query = db.query(Source)
    if project_id is not None:
        project = db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found.")
        query = query.filter(Source.project_id == project_id)
    return query.order_by(Source.created_at.desc()).all()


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
