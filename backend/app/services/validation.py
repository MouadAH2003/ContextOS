from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, Sequence

from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..models.retrieval import ContextItem, ContextPackage
from ..models.validation import ValidationIssue, ValidationRun

REQUIRED_PROVENANCE_FIELDS = (
    "project_id",
    "chunk_id",
    "document_id",
    "document_version_id",
    "source_id",
    "content",
)


class PackageSnapshotLike(Protocol):
    id: str
    project_id: str


class ContextItemSnapshotLike(Protocol):
    id: str
    package_id: str
    project_id: str
    chunk_id: str
    document_id: str
    document_version_id: str
    source_id: str
    content: str
    source_uri: str | None
    source_timestamp: datetime | None
    rank: int


@dataclass(frozen=True)
class ValidationFinding:
    context_item_id: str | None
    category: str
    severity: str
    rule: str
    message: str
    evidence: list[dict[str, Any]]
    remediation: str


@dataclass(frozen=True)
class ValidationEvaluation:
    status: str
    as_of: datetime
    max_age_hours: int
    items_checked: int
    summary: dict[str, int]
    issues: list[ValidationFinding]


class PackageNotFoundError(LookupError):
    """Raised when a target context package does not exist in scope."""


class ValidationRunNotFoundError(LookupError):
    """Raised when a target validation run does not exist in scope."""


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _format_iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _ensure_utc(value).isoformat().replace("+00:00", "Z")


def _is_blank(value: str | None) -> bool:
    return value is None or not str(value).strip()


def _item_evidence(package: PackageSnapshotLike, item: ContextItemSnapshotLike) -> dict[str, Any]:
    return {
        "context_item_id": item.id,
        "package_id": package.id,
        "project_id": item.project_id,
        "chunk_id": item.chunk_id,
        "document_id": item.document_id,
        "document_version_id": item.document_version_id,
        "source_id": item.source_id,
        "source_uri": item.source_uri,
        "source_timestamp": _format_iso_utc(item.source_timestamp),
        "rank": item.rank,
    }


def _evaluate_item_provenance(
    package: PackageSnapshotLike,
    item: ContextItemSnapshotLike,
    base_evidence: dict[str, Any],
) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    missing_fields = [
        field for field in REQUIRED_PROVENANCE_FIELDS if _is_blank(getattr(item, field, None))
    ]
    if missing_fields:
        findings.append(
            ValidationFinding(
                context_item_id=item.id,
                category="provenance",
                severity="error",
                rule="missing_provenance",
                message=f"Context item is missing required provenance fields: {', '.join(missing_fields)}.",
                evidence=[{**base_evidence, "missing_fields": missing_fields}],
                remediation=(
                    "Re-ingest and reassemble the context package so every item retains full "
                    "source, document, version, and chunk links."
                ),
            )
        )

    if not _is_blank(item.project_id) and item.project_id != package.project_id:
        findings.append(
            ValidationFinding(
                context_item_id=item.id,
                category="provenance",
                severity="error",
                rule="project_mismatch",
                message="Context item project_id does not match the context package project_id.",
                evidence=[
                    {
                        **base_evidence,
                        "expected_project_id": package.project_id,
                        "actual_project_id": item.project_id,
                    }
                ],
                remediation=(
                    "Remove cross-project items and reassemble the context package within a single project boundary."
                ),
            )
        )

    if _is_blank(item.source_uri):
        findings.append(
            ValidationFinding(
                context_item_id=item.id,
                category="provenance",
                severity="warning",
                rule="missing_source_uri",
                message="Context item is missing a source_uri reference.",
                evidence=[{**base_evidence, "missing_fields": ["source_uri"]}],
                remediation=(
                    "Provide source_uri on the document or location on the source before re-ingesting."
                ),
            )
        )

    return findings


def _evaluate_item_freshness(
    item: ContextItemSnapshotLike,
    base_evidence: dict[str, Any],
    *,
    as_of_utc: datetime,
    max_age_hours: int,
) -> list[ValidationFinding]:
    as_of_iso = _format_iso_utc(as_of_utc)
    if item.source_timestamp is None:
        return [
            ValidationFinding(
                context_item_id=item.id,
                category="freshness",
                severity="warning",
                rule="missing_source_timestamp",
                message="Context item is missing source_timestamp; freshness cannot be verified.",
                evidence=[{**base_evidence, "as_of": as_of_iso, "max_age_hours": max_age_hours}],
                remediation=(
                    "Record an explicit source_timestamp on the source document so freshness can be evaluated."
                ),
            )
        ]

    source_ts_utc = _ensure_utc(item.source_timestamp)
    age_seconds = (as_of_utc - source_ts_utc).total_seconds()
    max_age_seconds = max_age_hours * 3600

    if age_seconds < 0:
        return [
            ValidationFinding(
                context_item_id=item.id,
                category="freshness",
                severity="warning",
                rule="future_source_timestamp",
                message="Context item source_timestamp is later than the validation reference time.",
                evidence=[
                    {
                        **base_evidence,
                        "as_of": as_of_iso,
                        "max_age_hours": max_age_hours,
                        "age_hours": round(age_seconds / 3600, 3),
                    }
                ],
                remediation=(
                    "Verify the source_timestamp timezone or clock and re-run validation with an appropriate as_of time."
                ),
            )
        ]

    if age_seconds > max_age_seconds:
        return [
            ValidationFinding(
                context_item_id=item.id,
                category="freshness",
                severity="warning",
                rule="stale_source_timestamp",
                message="Source evidence is older than the configured maximum age.",
                evidence=[
                    {
                        **base_evidence,
                        "as_of": as_of_iso,
                        "max_age_hours": max_age_hours,
                        "age_hours": round(age_seconds / 3600, 3),
                    }
                ],
                remediation="Review the source and ingest a current version if available.",
            )
        ]

    return []


def evaluate_context_package(
    package: PackageSnapshotLike,
    items: Sequence[ContextItemSnapshotLike],
    *,
    as_of: datetime,
    max_age_hours: int,
) -> ValidationEvaluation:
    """Deterministically evaluate a saved context-package snapshot and its items."""
    as_of_utc = _ensure_utc(as_of)
    findings: list[ValidationFinding] = []

    if not items:
        findings.append(
            ValidationFinding(
                context_item_id=None,
                category="completeness",
                severity="warning",
                rule="empty_package",
                message="Context package contains no context items to validate.",
                evidence=[
                    {
                        "package_id": package.id,
                        "project_id": package.project_id,
                        "item_count": 0,
                    }
                ],
                remediation=(
                    "Verify that relevant documents are chunked and embedded, then reassemble the context package."
                ),
            )
        )
    else:
        ordered_items = sorted(items, key=lambda entry: (entry.rank, entry.id))
        for item in ordered_items:
            base_evidence = _item_evidence(package, item)
            findings.extend(_evaluate_item_provenance(package, item, base_evidence))
            findings.extend(
                _evaluate_item_freshness(
                    item,
                    base_evidence,
                    as_of_utc=as_of_utc,
                    max_age_hours=max_age_hours,
                )
            )

    errors = sum(1 for finding in findings if finding.severity == "error")
    warnings = sum(1 for finding in findings if finding.severity == "warning")
    summary = {
        "issues": len(findings),
        "errors": errors,
        "warnings": warnings,
    }
    status = "issues_found" if findings else "passed"

    return ValidationEvaluation(
        status=status,
        as_of=as_of_utc,
        max_age_hours=max_age_hours,
        items_checked=len(items),
        summary=summary,
        issues=findings,
    )


def _build_issue_record(run: ValidationRun, finding: ValidationFinding) -> ValidationIssue:
    return ValidationIssue(
        run_id=run.id,
        project_id=run.project_id,
        package_id=run.package_id,
        context_item_id=finding.context_item_id,
        category=finding.category,
        severity=finding.severity,
        rule=finding.rule,
        message=finding.message,
        evidence=finding.evidence,
        remediation=finding.remediation,
        issue_metadata={"deterministic": True},
    )


def _get_scoped_package(db: Session, package_id: str, project_id: str | None = None) -> ContextPackage:
    query = db.query(ContextPackage).filter(ContextPackage.id == package_id)
    if project_id is not None:
        query = query.filter(ContextPackage.project_id == project_id)
    package = query.first()
    if not package:
        raise PackageNotFoundError("Context package not found.")
    return package


def run_package_validation(
    db: Session,
    package_id: str,
    *,
    project_id: str | None = None,
    as_of: datetime | None = None,
    max_age_hours: int | None = None,
) -> ValidationRun:
    """Validate a persisted context package snapshot and atomically store the run and issues."""
    settings = get_settings()
    package = _get_scoped_package(db, package_id, project_id=project_id)
    items = (
        db.query(ContextItem)
        .filter(ContextItem.package_id == package.id)
        .order_by(ContextItem.rank.asc(), ContextItem.id.asc())
        .all()
    )

    effective_as_of = _ensure_utc(as_of) if as_of is not None else datetime.now(timezone.utc)
    effective_max_age = max_age_hours if max_age_hours is not None else settings.VALIDATION_MAX_AGE_HOURS

    evaluation = evaluate_context_package(
        package,
        items,
        as_of=effective_as_of,
        max_age_hours=effective_max_age,
    )

    run = ValidationRun(
        project_id=package.project_id,
        package_id=package.id,
        status=evaluation.status,
        as_of=evaluation.as_of,
        max_age_hours=evaluation.max_age_hours,
        items_checked=evaluation.items_checked,
        issue_count=evaluation.summary["issues"],
        error_count=evaluation.summary["errors"],
        warning_count=evaluation.summary["warnings"],
        summary_json=evaluation.summary,
        run_metadata={
            "mode": "deterministic",
            "checks": ["provenance", "freshness"],
            "as_of": _format_iso_utc(evaluation.as_of),
            "max_age_hours": evaluation.max_age_hours,
        },
    )

    try:
        db.add(run)
        db.flush()
        for finding in evaluation.issues:
            db.add(_build_issue_record(run, finding))
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(run)
    return run


def get_validation_run(db: Session, run_id: str, *, project_id: str | None = None) -> ValidationRun:
    query = db.query(ValidationRun).filter(ValidationRun.id == run_id)
    if project_id is not None:
        query = query.filter(ValidationRun.project_id == project_id)
    run = query.first()
    if not run:
        raise ValidationRunNotFoundError("Validation run not found.")
    return run


def list_package_validation_runs(
    db: Session,
    package_id: str,
    *,
    project_id: str | None = None,
) -> list[ValidationRun]:
    package = _get_scoped_package(db, package_id, project_id=project_id)
    return (
        db.query(ValidationRun)
        .filter(
            ValidationRun.package_id == package.id,
            ValidationRun.project_id == package.project_id,
        )
        .order_by(ValidationRun.created_at.desc(), ValidationRun.id.desc())
        .all()
    )
