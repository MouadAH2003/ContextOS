from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DocumentVersionRead(BaseModel):
    id: str
    document_id: str
    version_number: int
    content: str | None = None
    content_sha256: str | None = None
    source_uri: str | None = None
    source_timestamp: datetime | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentCreate(BaseModel):
    project_id: str
    source_id: str
    title: str = Field(..., min_length=1, max_length=255)
    content_type: str = "text"
    content: str | None = None
    source_uri: str | None = None
    source_timestamp: datetime | None = None
    metadata: dict[str, Any] | None = None


class DocumentRead(DocumentCreate):
    id: str
    content_sha256: str | None = None
    created_at: datetime
    updated_at: datetime
    versions: list[DocumentVersionRead] = []

    model_config = ConfigDict(from_attributes=True)
