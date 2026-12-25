from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ContextPackageCreate(BaseModel):
    project_id: str
    query: str = Field(..., min_length=1, max_length=5000)
    limit: int = Field(default=5, ge=1, le=50)


class ContextItemRead(BaseModel):
    id: str
    chunk_id: str
    project_id: str
    document_id: str
    document_version_id: str
    source_id: str
    content: str
    source_uri: str | None = None
    source_timestamp: datetime | None = None
    relevance_score: float
    rank: int
    metadata: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class ContextPackageRead(BaseModel):
    id: str
    project_id: str
    query: str
    limit_count: int
    created_at: datetime
    metadata: dict[str, Any] | None = None
    items: list[ContextItemRead] = []

    model_config = ConfigDict(from_attributes=True)
