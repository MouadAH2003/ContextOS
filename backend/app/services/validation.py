from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from hashlib import sha256
import json
import math
import re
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
MIN_NEAR_DUPLICATE_TEXT_LENGTH = 10
MAX_SEQUENCE_MATCHER_LENGTH = 4000
TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
STRUCTURED_KV_LINE_PATTERN = re.compile(r"^\s*([a-z][a-z0-9_.-]{1,40})\s*[:=]\s*([^\r\n]+?)\s*$")
IDENTIFIER_KEYS = (
    "entity_id",
    "customer_id",
    "account_id",
    "user_id",
    "policy_id",
    "order_id",
    "product_id",
    "service_id",
    "tenant_id",
    "document_id",
    "subject",
    "entity",
    "id",
    "name",
    "key",
)
NON_CLAIM_METADATA_KEYS = frozenset(
    {
        "created_at",
        "updated_at",
        "timestamp",
        "source_timestamp",
        "as_of",
        "version",
        "version_number",
    }
)
MAX_KV_VALUE_LENGTH = 64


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
class StructuredClaim:
    item: ContextItemSnapshotLike
    subject: str
    field: str
    raw_value: str
    normalized_value: str
    extractor: str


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
    coverage: dict[str, Any]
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


def _canonical_text(content: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n").strip()


def _canonical_sha256(canonical_text: str) -> str:
    return sha256(canonical_text.encode("utf-8")).hexdigest()


def _normalize_scalar(value: Any) -> tuple[str, str] | None:
    if isinstance(value, bool):
        text = "true" if value else "false"
        return text, text
    if value is None:
        return "null", "null"
    if isinstance(value, int):
        text = str(value)
        return text, text
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer():
            text = str(int(value))
            return text, text
        text = str(value)
        return text, text
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        return raw, raw.lower()
    return None


def _resolve_subject(fields: dict[str, str], item: ContextItemSnapshotLike) -> str:
    for id_key in IDENTIFIER_KEYS:
        if id_key in fields and fields[id_key]:
            return f"{id_key}={fields[id_key]}"
    # Without an identifier, claims can only be compared within the same document
    # (for example across its versions). Records from unrelated documents that share
    # a field name such as "status" must not be treated as describing the same subject.
    if not _is_blank(item.document_id):
        return f"document={item.document_id}"
    return f"context_item={item.id}"


def _extract_json_claims(item: ContextItemSnapshotLike, canonical: str) -> list[StructuredClaim] | None:
    if not (canonical.startswith("{") and canonical.endswith("}")):
        return None
    try:
        parsed = json.loads(canonical)
    except (json.JSONDecodeError, RecursionError, TypeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None

    scalar_raw: dict[str, tuple[str, str]] = {}
    subject_candidates: dict[str, str] = {}
    for raw_key, raw_val in parsed.items():
        if not isinstance(raw_key, str):
            continue
        key = raw_key.strip().lower()
        if not key:
            continue
        normalized = _normalize_scalar(raw_val)
        if normalized is None:
            continue
        raw_str, norm_str = normalized
        if key in IDENTIFIER_KEYS:
            subject_candidates[key] = raw_str
            continue
        if key in NON_CLAIM_METADATA_KEYS:
            continue
        scalar_raw[key] = (raw_str, norm_str)

    subject = _resolve_subject(subject_candidates, item)
    return [
        StructuredClaim(
            item=item,
            subject=subject,
            field=field,
            raw_value=raw_str,
            normalized_value=norm_str,
            extractor="json",
        )
        for field, (raw_str, norm_str) in scalar_raw.items()
    ]


def _extract_kv_claims(item: ContextItemSnapshotLike, canonical: str) -> list[StructuredClaim]:
    raw_pairs: list[tuple[str, str]] = []
    for line in canonical.splitlines():
        match = STRUCTURED_KV_LINE_PATTERN.match(line)
        if not match:
            continue
        key = match.group(1).strip().lower()
        value = match.group(2).strip()
        if not value or len(value) > MAX_KV_VALUE_LENGTH:
            continue
        # Reject multi-sentence or clause-ending prose lines
        if value.endswith(".") or ". " in value:
            continue
        raw_pairs.append((key, value))

    if not raw_pairs:
        return []

    subject_candidates: dict[str, str] = {}
    claim_pairs: list[tuple[str, str, str]] = []
    for key, value in raw_pairs:
        if key in IDENTIFIER_KEYS:
            subject_candidates[key] = value
            continue
        if key in NON_CLAIM_METADATA_KEYS:
            continue
        claim_pairs.append((key, value, value.lower()))

    subject = _resolve_subject(subject_candidates, item)
    return [
        StructuredClaim(
            item=item,
            subject=subject,
            field=field,
            raw_value=raw_str,
            normalized_value=norm_str,
            extractor="structured_kv",
        )
        for field, raw_str, norm_str in claim_pairs
    ]


def _extract_structured_claims(item: ContextItemSnapshotLike) -> list[StructuredClaim]:
    if _is_blank(item.content):
        return []
    canonical = _canonical_text(item.content)
    json_claims = _extract_json_claims(item, canonical)
    if json_claims is not None:
        return json_claims
    return _extract_kv_claims(item, canonical)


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


def _evaluate_item_relevance(
    item: ContextItemSnapshotLike,
    base_evidence: dict[str, Any],
    *,
    min_relevance_score: float,
) -> list[ValidationFinding]:
    relevance_score = getattr(item, "relevance_score", None)
    if relevance_score is None:
        return []

    if relevance_score < min_relevance_score:
        return [
            ValidationFinding(
                context_item_id=item.id,
                category="relevance",
                severity="warning",
                rule="low_relevance_score",
                message=(
                    f"Context item relevance score ({relevance_score:.3f}) is below the "
                    f"configured minimum ({min_relevance_score:.3f})."
                ),
                evidence=[
                    {
                        **base_evidence,
                        "relevance_score": relevance_score,
                        "min_relevance_score": min_relevance_score,
                    }
                ],
                remediation=(
                    "Refine the retrieval query, adjust the retrieval limit, or exclude "
                    "low-relevance items before model execution."
                ),
            )
        ]

    return []


def _evaluate_package_duplicates(
    ordered_items: Sequence[ContextItemSnapshotLike],
    evidence_by_item_id: dict[str, dict[str, Any]],
    *,
    near_duplicate_threshold: float,
) -> list[ValidationFinding]:
    findings: list[ValidationFinding] = []
    hash_groups: dict[str, list[tuple[ContextItemSnapshotLike, str]]] = {}

    for item in ordered_items:
        if _is_blank(item.content):
            continue
        canonical = _canonical_text(item.content)
        content_hash = _canonical_sha256(canonical)
        hash_groups.setdefault(content_hash, []).append((item, canonical))

    # 1. Exact duplicate detection by canonical content SHA-256
    for content_hash, group in hash_groups.items():
        if len(group) < 2:
            continue
        primary_item = group[0][0]
        findings.append(
            ValidationFinding(
                context_item_id=primary_item.id,
                category="duplication",
                severity="warning",
                rule="exact_duplicate_content",
                message=(
                    f"{len(group)} context items share identical canonical content "
                    f"(sha256: {content_hash[:12]}...)."
                ),
                evidence=[
                    {**evidence_by_item_id[entry.id], "content_sha256": content_hash}
                    for entry, _ in group
                ],
                remediation=(
                    "Deduplicate identical chunks across documents or versions before supplying "
                    "the context package to a model."
                ),
            )
        )

    # 2. Near-duplicate / overlap detection across distinct canonical hashes only
    representatives: list[tuple[ContextItemSnapshotLike, str, str, set[str]]] = []
    for content_hash, group in hash_groups.items():
        rep_item, rep_canonical = group[0]
        if len(rep_canonical) < MIN_NEAR_DUPLICATE_TEXT_LENGTH:
            continue
        rep_tokens = set(TOKEN_PATTERN.findall(rep_canonical.lower()))
        representatives.append((rep_item, rep_canonical, content_hash, rep_tokens))

    for index, (item_a, canon_a, hash_a, tokens_a) in enumerate(representatives):
        for item_b, canon_b, hash_b, tokens_b in representatives[index + 1 :]:
            union_tokens = tokens_a | tokens_b
            token_jaccard = (len(tokens_a & tokens_b) / len(union_tokens)) if union_tokens else 0.0
            if (
                len(canon_a) <= MAX_SEQUENCE_MATCHER_LENGTH
                and len(canon_b) <= MAX_SEQUENCE_MATCHER_LENGTH
            ):
                sequence_ratio: float | None = SequenceMatcher(
                    None, canon_a.lower(), canon_b.lower()
                ).ratio()
                similarity = round(max(token_jaccard, sequence_ratio), 4)
            else:
                sequence_ratio = None
                similarity = round(token_jaccard, 4)
            if similarity >= near_duplicate_threshold:
                findings.append(
                    ValidationFinding(
                        context_item_id=item_a.id,
                        category="duplication",
                        severity="warning",
                        rule="near_duplicate_content",
                        message=(
                            f"Context items have high content overlap (similarity {similarity:.2f} >= "
                            f"{near_duplicate_threshold:.2f}) with distinct content hashes."
                        ),
                        evidence=[
                            {
                                **evidence_by_item_id[item_a.id],
                                "content_sha256": hash_a,
                                "role": "primary",
                            },
                            {
                                **evidence_by_item_id[item_b.id],
                                "content_sha256": hash_b,
                                "role": "similar_item",
                                "similarity_score": similarity,
                                "threshold": near_duplicate_threshold,
                                "token_jaccard": round(token_jaccard, 4),
                                "sequence_similarity": (
                                    round(sequence_ratio, 4) if sequence_ratio is not None else None
                                ),
                            },
                        ],
                        remediation=(
                            "Review overlapping or near-duplicate context items and keep only the "
                            "most current or highest-signal passage."
                        ),
                    )
                )

    return findings


def _evaluate_structured_contradictions(
    ordered_items: Sequence[ContextItemSnapshotLike],
    evidence_by_item_id: dict[str, dict[str, Any]],
) -> list[ValidationFinding]:
    claims_by_key: dict[tuple[str, str], list[StructuredClaim]] = {}
    for item in ordered_items:
        for claim in _extract_structured_claims(item):
            claims_by_key.setdefault((claim.subject, claim.field), []).append(claim)

    findings: list[ValidationFinding] = []
    for (subject, field), claims in sorted(claims_by_key.items()):
        distinct_values = {claim.normalized_value for claim in claims}
        if len(distinct_values) < 2:
            continue

        seen_pairs: list[tuple[str, StructuredClaim]] = []
        representative_claims: list[StructuredClaim] = []
        seen_item_ids: set[str] = set()
        for claim in claims:
            if claim.item.id in seen_item_ids:
                continue
            seen_item_ids.add(claim.item.id)
            representative_claims.append(claim)
            seen_pairs.append((claim.raw_value, claim))

        if len({claim.normalized_value for claim in representative_claims}) < 2:
            continue

        display_values = ", ".join(sorted({repr(val) for val, _ in seen_pairs}))
        findings.append(
            ValidationFinding(
                context_item_id=representative_claims[0].item.id,
                category="contradiction",
                severity="error",
                rule="structured_claim_contradiction",
                message=(
                    f"Conflicting structured claim for '{field}' (subject: {subject}): "
                    f"{display_values}."
                ),
                evidence=[
                    {
                        **evidence_by_item_id[claim.item.id],
                        "subject": claim.subject,
                        "field": claim.field,
                        "claim_value": claim.raw_value,
                        "normalized_value": claim.normalized_value,
                        "extractor": claim.extractor,
                    }
                    for claim in representative_claims
                ],
                remediation=(
                    "Resolve conflicting structured claims by retaining the authoritative, "
                    "most recent source version and removing superseded items."
                ),
            )
        )

    return findings


def _compute_evidence_coverage(
    package: PackageSnapshotLike,
    ordered_items: Sequence[ContextItemSnapshotLike],
) -> dict[str, Any]:
    package_query = getattr(package, "query", "") or ""
    query_terms = sorted(set(TOKEN_PATTERN.findall(package_query.lower())))
    all_item_tokens: set[str] = set()
    unique_documents: set[str] = set()
    unique_sources: set[str] = set()
    provenance_complete_items = 0
    timestamped_items = 0
    relevance_scores: list[float] = []

    for item in ordered_items:
        if not _is_blank(item.content):
            all_item_tokens.update(TOKEN_PATTERN.findall(item.content.lower()))
        if not _is_blank(item.document_id):
            unique_documents.add(item.document_id)
        if not _is_blank(item.source_id):
            unique_sources.add(item.source_id)
        has_core_provenance = all(
            not _is_blank(getattr(item, field, None)) for field in REQUIRED_PROVENANCE_FIELDS
        )
        if has_core_provenance and item.project_id == package.project_id and not _is_blank(item.source_uri):
            provenance_complete_items += 1
        if item.source_timestamp is not None:
            timestamped_items += 1
        score = getattr(item, "relevance_score", None)
        if score is not None:
            relevance_scores.append(float(score))

    covered_terms = [term for term in query_terms if term in all_item_tokens]
    missing_terms = [term for term in query_terms if term not in all_item_tokens]
    query_term_coverage = round(len(covered_terms) / len(query_terms), 4) if query_terms else 0.0
    mean_relevance_score = round(sum(relevance_scores) / len(relevance_scores), 4) if relevance_scores else 0.0

    return {
        "item_count": len(ordered_items),
        "unique_documents": len(unique_documents),
        "unique_sources": len(unique_sources),
        "provenance_complete_items": provenance_complete_items,
        "timestamped_items": timestamped_items,
        "query_terms_total": len(query_terms),
        "query_terms_covered": len(covered_terms),
        "missing_query_terms": missing_terms,
        "query_term_coverage": query_term_coverage,
        "mean_relevance_score": mean_relevance_score,
        "definitions": {
            "query_term_coverage": "Fraction of unique alphanumeric query tokens present in at least one retrieved item.",
            "provenance_complete_items": "Count of items with all required provenance IDs, project match, and non-empty source_uri.",
            "timestamped_items": "Count of items carrying an explicit source_timestamp.",
            "mean_relevance_score": "Arithmetic mean of saved ContextItem.relevance_score values.",
        },
        "limits": [
            "Lexical token matching does not measure semantic entailment, stemming, or synonyms.",
            "Unique document and source counts reflect only the saved context-package snapshot, not unretrieved corpus items.",
            "Structured contradiction extraction evaluates JSON objects and explicit key:value / key=value lines only, not free-form prose.",
            "Structured claims without an identifier key are compared only within the same document.",
        ],
    }


def _evaluate_evidence_coverage(
    package: PackageSnapshotLike,
    coverage: dict[str, Any],
    *,
    min_query_coverage: float,
) -> list[ValidationFinding]:
    if coverage["item_count"] == 0 or coverage["query_terms_total"] == 0:
        return []

    if coverage["query_term_coverage"] < min_query_coverage:
        return [
            ValidationFinding(
                context_item_id=None,
                category="coverage",
                severity="warning",
                rule="insufficient_query_term_coverage",
                message=(
                    f"Query term coverage ({coverage['query_term_coverage']:.2f}) is below the "
                    f"configured minimum ({min_query_coverage:.2f})."
                ),
                evidence=[
                    {
                        "package_id": package.id,
                        "project_id": package.project_id,
                        "query": getattr(package, "query", "") or "",
                        "query_term_coverage": coverage["query_term_coverage"],
                        "min_query_coverage": min_query_coverage,
                        "query_terms_covered": coverage["query_terms_covered"],
                        "query_terms_total": coverage["query_terms_total"],
                        "missing_query_terms": coverage["missing_query_terms"],
                    }
                ],
                remediation=(
                    "Broaden retrieval or ingest documents addressing the missing query terms "
                    "before relying on this context package."
                ),
            )
        ]

    return []


def evaluate_context_package(
    package: PackageSnapshotLike,
    items: Sequence[ContextItemSnapshotLike],
    *,
    as_of: datetime,
    max_age_hours: int,
    min_relevance_score: float = 0.2,
    near_duplicate_threshold: float = 0.8,
    min_query_coverage: float = 0.5,
) -> ValidationEvaluation:
    """Deterministically evaluate a saved context-package snapshot and its items."""
    as_of_utc = _ensure_utc(as_of)
    findings: list[ValidationFinding] = []
    ordered_items = sorted(items, key=lambda entry: (entry.rank, entry.id))
    coverage = _compute_evidence_coverage(package, ordered_items)

    if not ordered_items:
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
        evidence_by_item_id: dict[str, dict[str, Any]] = {}
        for item in ordered_items:
            base_evidence = _item_evidence(package, item)
            evidence_by_item_id[item.id] = base_evidence
            findings.extend(_evaluate_item_provenance(package, item, base_evidence))
            findings.extend(
                _evaluate_item_freshness(
                    item,
                    base_evidence,
                    as_of_utc=as_of_utc,
                    max_age_hours=max_age_hours,
                )
            )
            findings.extend(
                _evaluate_item_relevance(
                    item,
                    base_evidence,
                    min_relevance_score=min_relevance_score,
                )
            )
        findings.extend(
            _evaluate_package_duplicates(
                ordered_items,
                evidence_by_item_id,
                near_duplicate_threshold=near_duplicate_threshold,
            )
        )
        findings.extend(
            _evaluate_structured_contradictions(
                ordered_items,
                evidence_by_item_id,
            )
        )
        findings.extend(
            _evaluate_evidence_coverage(
                package,
                coverage,
                min_query_coverage=min_query_coverage,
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
        items_checked=len(ordered_items),
        summary=summary,
        coverage=coverage,
        issues=findings,
    )


def _build_issue_record(run: ValidationRun, finding: ValidationFinding, position: int) -> ValidationIssue:
    return ValidationIssue(
        run_id=run.id,
        position=position,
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
    min_relevance_score: float | None = None,
    near_duplicate_threshold: float | None = None,
    min_query_coverage: float | None = None,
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
    effective_min_relevance = (
        min_relevance_score
        if min_relevance_score is not None
        else settings.VALIDATION_MIN_RELEVANCE_SCORE
    )
    effective_near_dup_threshold = (
        near_duplicate_threshold
        if near_duplicate_threshold is not None
        else settings.VALIDATION_NEAR_DUPLICATE_THRESHOLD
    )
    effective_min_coverage = (
        min_query_coverage
        if min_query_coverage is not None
        else settings.VALIDATION_MIN_QUERY_COVERAGE
    )

    evaluation = evaluate_context_package(
        package,
        items,
        as_of=effective_as_of,
        max_age_hours=effective_max_age,
        min_relevance_score=effective_min_relevance,
        near_duplicate_threshold=effective_near_dup_threshold,
        min_query_coverage=effective_min_coverage,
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
            "checks": [
                "provenance",
                "freshness",
                "duplication",
                "relevance",
                "contradiction",
                "coverage",
            ],
            "as_of": _format_iso_utc(evaluation.as_of),
            "max_age_hours": evaluation.max_age_hours,
            "min_relevance_score": effective_min_relevance,
            "near_duplicate_threshold": effective_near_dup_threshold,
            "min_query_coverage": effective_min_coverage,
            "coverage": evaluation.coverage,
        },
    )

    try:
        db.add(run)
        db.flush()
        for position, finding in enumerate(evaluation.issues):
            db.add(_build_issue_record(run, finding, position))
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
