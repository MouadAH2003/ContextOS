from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SourceCreate(BaseModel):
    project_id: str
    name: str = Field(..., min_length=1, max_length=255)
    source_type: str = "unknown"
    location: str | None = None
    source_metadata: dict[str, Any] | None = None


class SourceRead(SourceCreate):
    id: str

    model_config = ConfigDict(from_attributes=True)
