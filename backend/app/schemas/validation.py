from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ValidationStatus = Literal["passed", "issues_found"]
ValidationCategory = Literal["provenance", "freshness", "completeness"]
ValidationSeverity = Literal["error", "warning"]


class ValidationSummary(BaseModel):
    issues: int
    errors: int
    warnings: int


class ValidationRunCreate(BaseModel):
    project_id: str | None = None
    as_of: datetime | None = None
    max_age_hours: int | None = Field(default=None, ge=1, le=24 * 365 * 5)


class ValidationIssueRead(BaseModel):
    id: str
    run_id: str
    project_id: str
    package_id: str
    context_item_id: str | None = None
    category: ValidationCategory
    severity: ValidationSeverity
    rule: str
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
    metadata: dict[str, Any] | None = None
    created_at: datetime
    issues: list[ValidationIssueRead] = []

    model_config = ConfigDict(from_attributes=True)
