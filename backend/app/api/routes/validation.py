from __future__ import annotations

from datetime import timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...models.validation import ValidationIssue, ValidationRun
from ...schemas.validation import ValidationRunCreate, ValidationRunRead
from ...services.validation import (
    PackageNotFoundError,
    ValidationRunNotFoundError,
    get_validation_run,
    list_package_validation_runs,
    run_package_validation,
)

router = APIRouter()


def _issue_payload(issue: ValidationIssue) -> dict:
    return {
        "id": issue.id,
        "run_id": issue.run_id,
        "project_id": issue.project_id,
        "package_id": issue.package_id,
        "context_item_id": issue.context_item_id,
        "category": issue.category,
        "severity": issue.severity,
        "rule": issue.rule,
        "position": issue.position,
        "message": issue.message,
        "evidence": issue.evidence,
        "remediation": issue.remediation,
        "metadata": issue.issue_metadata,
        "created_at": issue.created_at,
    }


def _run_payload(run: ValidationRun) -> dict:
    as_of = run.as_of
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    return {
        "id": run.id,
        "project_id": run.project_id,
        "package_id": run.package_id,
        "status": run.status,
        "as_of": as_of,
        "max_age_hours": run.max_age_hours,
        "items_checked": run.items_checked,
        "summary": run.summary_json,
        "coverage": (run.run_metadata or {}).get("coverage"),
        "metadata": run.run_metadata,
        "created_at": run.created_at,
        "issues": [_issue_payload(issue) for issue in run.issues],
    }


@router.post(
    "/context-packages/{package_id}/validate",
    response_model=ValidationRunRead,
    status_code=status.HTTP_201_CREATED,
    tags=["validation"],
)
def validate_context_package(
    package_id: str,
    request: ValidationRunCreate | None = Body(default=None),
    db: Session = Depends(get_db),
) -> dict:
    payload = request or ValidationRunCreate()
    try:
        run = run_package_validation(
            db,
            package_id,
            project_id=payload.project_id,
            as_of=payload.as_of,
            max_age_hours=payload.max_age_hours,
            min_relevance_score=payload.min_relevance_score,
            near_duplicate_threshold=payload.near_duplicate_threshold,
            min_query_coverage=payload.min_query_coverage,
        )
    except PackageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return _run_payload(run)


@router.get(
    "/validation-runs/{run_id}",
    response_model=ValidationRunRead,
    tags=["validation"],
)
def read_validation_run(
    run_id: str,
    project_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    try:
        run = get_validation_run(db, run_id, project_id=project_id)
    except ValidationRunNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return _run_payload(run)


@router.get(
    "/context-packages/{package_id}/validation-runs",
    response_model=list[ValidationRunRead],
    tags=["validation"],
)
def list_validation_runs_for_package(
    package_id: str,
    project_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    try:
        runs = list_package_validation_runs(db, package_id, project_id=project_id)
    except PackageNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return [_run_payload(run) for run in runs]
