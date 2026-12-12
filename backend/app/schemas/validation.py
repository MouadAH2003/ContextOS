from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ValidationStatus = Literal["passed", "issues_found"]
ValidationCategory = Literal[
    "provenance",
    "freshness",
    "completeness",
    "duplication",
    "relevance",
    "contradiction",
    "coverage",
]
ValidationSeverity = Literal["error", "warning"]


class ValidationSummary(BaseModel):
    issues: int
    errors: int
    warnings: int


class ValidationCoverageMetrics(BaseModel):
    item_count: int
    unique_documents: int
    unique_sources: int
    provenance_complete_items: int
    timestamped_items: int
    query_terms_total: int
    query_terms_covered: int
    missing_query_terms: list[str]
    query_term_coverage: float
    mean_relevance_score: float
    definitions: dict[str, str]
    limits: list[str]


class ValidationRunCreate(BaseModel):
    project_id: str | None = None
    as_of: datetime | None = None
    max_age_hours: int | None = Field(default=None, ge=1, le=24 * 365 * 5)
    min_relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    near_duplicate_threshold: float | None = Field(default=None, gt=0.0, le=1.0)
    min_query_coverage: float | None = Field(default=None, ge=0.0, le=1.0)


class ValidationIssueRead(BaseModel):
    id: str
    run_id: str
    project_id: str
    package_id: str
    context_item_id: str | None = None
    category: ValidationCategory
    severity: ValidationSeverity
    rule: str
    position: int = 0
    message: str
    evidence: list[dict[str, Any]]
    remediation: str
    metadata: dict[str, Any] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ValidationRunRead(BaseModel):
    id: str
    project_id: str
    package_id: str
    status: ValidationStatus
    as_of: datetime
    max_age_hours: int
    items_checked: int
    summary: ValidationSummary
    coverage: ValidationCoverageMetrics | None = None
    metadata: dict[str, Any] | None = None
    created_at: datetime
    issues: list[ValidationIssueRead] = []

    model_config = ConfigDict(from_attributes=True)
