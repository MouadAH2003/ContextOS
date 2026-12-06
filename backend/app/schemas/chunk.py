from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChunkCreate(BaseModel):
    chunk_size: int = Field(default=1000, ge=1, le=100_000)
    overlap: int = Field(default=200, ge=0, le=99_999)


class ChunkRead(BaseModel):
    id: str
    project_id: str
    document_id: str
    document_version_id: str
    source_id: str
    chunk_index: int
    content: str
    content_sha256: str
    start_offset: int
    end_offset: int
    source_uri: str | None = None
    source_timestamp: datetime | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
