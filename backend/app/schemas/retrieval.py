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


class ContextPackageReplayRequest(BaseModel):
    project_id: str | None = None
    query: str | None = Field(default=None, min_length=1, max_length=5000)
    limit: int | None = Field(default=None, ge=1, le=50)


class PackageMetadataDelta(BaseModel):
    query_changed: bool
    left_query: str
    right_query: str
    limit_changed: bool
    left_limit: int
    right_limit: int
    provider_changed: bool
    left_provider: str | None = None
    right_provider: str | None = None
    left_semantic_weight: float | None = None
    right_semantic_weight: float | None = None


class PackageComparisonSnapshotItem(BaseModel):
    context_item_id: str
    chunk_id: str
    document_id: str
    document_version_id: str
    source_id: str
    source_uri: str | None = None
    source_timestamp: str | None = None
    content_sha256: str
    content: str
    rank: int
    relevance_score: float
    lexical_score: float | None = None
    semantic_score: float | None = None


class PackageComparisonItemDelta(BaseModel):
    chunk_id: str
    document_id: str
    source_id: str
    left_context_item_id: str
    right_context_item_id: str
    left_rank: int
    right_rank: int
    rank_delta: int
    left_relevance_score: float
    right_relevance_score: float
    relevance_delta: float
    lexical_delta: float | None = None
    semantic_delta: float | None = None
    content_changed: bool
    provenance_changed: bool
    content: str
    source_uri: str | None = None
    source_timestamp: str | None = None


class PackageComparisonIssue(BaseModel):
    rule: str
    category: str
    severity: str
    message: str
    chunk_ids: list[str]


class PackageValidationDelta(BaseModel):
    left_run_id: str | None = None
    right_run_id: str | None = None
    left_status: str | None = None
    right_status: str | None = None
    added_issues: list[PackageComparisonIssue]
    resolved_issues: list[PackageComparisonIssue]
    persisting_issues: list[PackageComparisonIssue]


class PackageComparisonSummary(BaseModel):
    added_count: int
    removed_count: int
    changed_count: int
    unchanged_count: int
    issues_added: int | None = None
    issues_resolved: int | None = None
    issues_persisting: int | None = None


class ContextPackageComparisonRead(BaseModel):
    left_package_id: str
    right_package_id: str
    project_id: str
    metadata_delta: PackageMetadataDelta
    summary: PackageComparisonSummary
    added: list[PackageComparisonSnapshotItem]
    removed: list[PackageComparisonSnapshotItem]
    changed: list[PackageComparisonItemDelta]
    unchanged: list[PackageComparisonItemDelta]
    validation_delta: PackageValidationDelta | None = None
