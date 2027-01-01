from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Protocol, Sequence


class PackageLike(Protocol):
    id: str
    project_id: str
    query: str
    limit_count: int
    package_metadata: dict[str, Any] | None


class ContextItemLike(Protocol):
    id: str
    chunk_id: str
    document_id: str
    document_version_id: str
    source_id: str
    content: str
    source_uri: str | None
    source_timestamp: datetime | None
    rank: int
    relevance_score: float
    item_metadata: dict[str, Any] | None


class ValidationIssueLike(Protocol):
    rule: str
    category: str
    severity: str
    message: str
    evidence: list[dict[str, Any]]


class ValidationRunLike(Protocol):
    id: str
    status: str
    issues: Sequence[ValidationIssueLike]


def _canonical_sha256(content: str) -> str:
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    return sha256(normalized.encode("utf-8")).hexdigest()


def _iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def _score_from_metadata(item: ContextItemLike, key: str) -> float | None:
    meta = item.item_metadata or {}
    val = meta.get(key)
    return float(val) if isinstance(val, (int, float)) else None


def _provenance_tuple(item: ContextItemLike) -> tuple[Any, ...]:
    return (
        item.document_id,
        item.document_version_id,
        item.source_id,
        item.source_uri,
        _iso_utc(item.source_timestamp),
    )


def _index_items(items: Sequence[ContextItemLike]) -> dict[tuple[str, int], ContextItemLike]:
    counts: dict[str, int] = {}
    indexed: dict[tuple[str, int], ContextItemLike] = {}
    for item in sorted(items, key=lambda entry: (entry.rank, entry.chunk_id, entry.id)):
        occurrence = counts.get(item.chunk_id, 0)
        counts[item.chunk_id] = occurrence + 1
        indexed[(item.chunk_id, occurrence)] = item
    return indexed


def _item_snapshot(item: ContextItemLike) -> dict[str, Any]:
    return {
        "context_item_id": item.id,
        "chunk_id": item.chunk_id,
        "document_id": item.document_id,
        "document_version_id": item.document_version_id,
        "source_id": item.source_id,
        "source_uri": item.source_uri,
        "source_timestamp": _iso_utc(item.source_timestamp),
        "content_sha256": _canonical_sha256(item.content),
        "content": item.content,
        "rank": item.rank,
        "relevance_score": item.relevance_score,
        "lexical_score": _score_from_metadata(item, "lexical_score"),
        "semantic_score": _score_from_metadata(item, "semantic_score"),
    }


def _issue_signature(issue: ValidationIssueLike) -> tuple[Any, ...]:
    chunk_ids = tuple(sorted(str(entry.get("chunk_id") or "") for entry in issue.evidence))
    if any(chunk_ids):
        return (issue.rule, issue.category, issue.severity, chunk_ids)
    # Package-level issues (such as low query coverage) put their figures in the message, so a
    # changed figure must not turn one persisting issue into a "resolved" and an "added" one.
    return (issue.rule, issue.category, issue.severity)


def _issue_summary(issue: ValidationIssueLike) -> dict[str, Any]:
    return {
        "rule": issue.rule,
        "category": issue.category,
        "severity": issue.severity,
        "message": issue.message,
        "chunk_ids": sorted({str(entry["chunk_id"]) for entry in issue.evidence if entry.get("chunk_id")}),
    }


def _compare_validations(
    left_run: ValidationRunLike | None,
    right_run: ValidationRunLike | None,
) -> tuple[dict[str, Any] | None, dict[str, int | None]]:
    if left_run is None or right_run is None:
        return (
            {
                "left_run_id": left_run.id if left_run else None,
                "right_run_id": right_run.id if right_run else None,
                "left_status": left_run.status if left_run else None,
                "right_status": right_run.status if right_run else None,
                "added_issues": [],
                "resolved_issues": [],
                "persisting_issues": [],
            }
            if (left_run is not None or right_run is not None)
            else None,
            {
                "issues_added": None,
                "issues_resolved": None,
                "issues_persisting": None,
            },
        )

    left_map: dict[tuple[Any, ...], list[ValidationIssueLike]] = {}
    for issue in left_run.issues:
        left_map.setdefault(_issue_signature(issue), []).append(issue)

    right_map: dict[tuple[Any, ...], list[ValidationIssueLike]] = {}
    for issue in right_run.issues:
        right_map.setdefault(_issue_signature(issue), []).append(issue)

    added_issues: list[dict[str, Any]] = []
    resolved_issues: list[dict[str, Any]] = []
    persisting_issues: list[dict[str, Any]] = []

    all_keys = sorted(set(left_map) | set(right_map), key=str)
    for key in all_keys:
        left_list = left_map.get(key, [])
        right_list = right_map.get(key, [])
        common = min(len(left_list), len(right_list))
        for idx in range(common):
            persisting_issues.append(_issue_summary(right_list[idx]))
        for issue in left_list[common:]:
            resolved_issues.append(_issue_summary(issue))
        for issue in right_list[common:]:
            added_issues.append(_issue_summary(issue))

    return (
        {
            "left_run_id": left_run.id,
            "right_run_id": right_run.id,
            "left_status": left_run.status,
            "right_status": right_run.status,
            "added_issues": added_issues,
            "resolved_issues": resolved_issues,
            "persisting_issues": persisting_issues,
        },
        {
            "issues_added": len(added_issues),
            "issues_resolved": len(resolved_issues),
            "issues_persisting": len(persisting_issues),
        },
    )


def compare_context_packages(
    left: PackageLike,
    left_items: Sequence[ContextItemLike],
    right: PackageLike,
    right_items: Sequence[ContextItemLike],
    *,
    left_validation: ValidationRunLike | None = None,
    right_validation: ValidationRunLike | None = None,
) -> dict[str, Any]:
    """Deterministically diff two persisted context-package snapshots and optional validation runs."""
    left_index = _index_items(left_items)
    right_index = _index_items(right_items)

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []

    all_keys = sorted(set(left_index) | set(right_index))
    for key in all_keys:
        left_item = left_index.get(key)
        right_item = right_index.get(key)

        if left_item is None and right_item is not None:
            added.append(_item_snapshot(right_item))
            continue

        if right_item is None and left_item is not None:
            removed.append(_item_snapshot(left_item))
            continue

        assert left_item is not None and right_item is not None
        left_hash = _canonical_sha256(left_item.content)
        right_hash = _canonical_sha256(right_item.content)
        rank_delta = right_item.rank - left_item.rank
        relevance_delta = round(right_item.relevance_score - left_item.relevance_score, 6)
        left_lex = _score_from_metadata(left_item, "lexical_score")
        right_lex = _score_from_metadata(right_item, "lexical_score")
        left_sem = _score_from_metadata(left_item, "semantic_score")
        right_sem = _score_from_metadata(right_item, "semantic_score")
        lexical_delta = round(right_lex - left_lex, 6) if (left_lex is not None and right_lex is not None) else None
        semantic_delta = round(right_sem - left_sem, 6) if (left_sem is not None and right_sem is not None) else None
        content_changed = left_hash != right_hash
        provenance_changed = _provenance_tuple(left_item) != _provenance_tuple(right_item)

        entry = {
            "chunk_id": right_item.chunk_id,
            "document_id": right_item.document_id,
            "source_id": right_item.source_id,
            "left_context_item_id": left_item.id,
            "right_context_item_id": right_item.id,
            "left_rank": left_item.rank,
            "right_rank": right_item.rank,
            "rank_delta": rank_delta,
            "left_relevance_score": left_item.relevance_score,
            "right_relevance_score": right_item.relevance_score,
            "relevance_delta": relevance_delta,
            "lexical_delta": lexical_delta,
            "semantic_delta": semantic_delta,
            "content_changed": content_changed,
            "provenance_changed": provenance_changed,
            "content": right_item.content,
            "source_uri": right_item.source_uri,
            "source_timestamp": _iso_utc(right_item.source_timestamp),
        }

        if rank_delta != 0 or relevance_delta != 0 or content_changed or provenance_changed:
            changed.append(entry)
        else:
            unchanged.append(entry)

    left_meta = left.package_metadata or {}
    right_meta = right.package_metadata or {}
    left_provider = left_meta.get("provider")
    right_provider = right_meta.get("provider")
    left_weight = left_meta.get("semantic_weight")
    right_weight = right_meta.get("semantic_weight")

    validation_delta, validation_counts = _compare_validations(left_validation, right_validation)

    return {
        "left_package_id": left.id,
        "right_package_id": right.id,
        "project_id": left.project_id,
        "metadata_delta": {
            "query_changed": left.query != right.query,
            "left_query": left.query,
            "right_query": right.query,
            "limit_changed": left.limit_count != right.limit_count,
            "left_limit": left.limit_count,
            "right_limit": right.limit_count,
            "provider_changed": left_provider != right_provider,
            "left_provider": left_provider,
            "right_provider": right_provider,
            "left_semantic_weight": left_weight,
            "right_semantic_weight": right_weight,
        },
        "summary": {
            "added_count": len(added),
            "removed_count": len(removed),
            "changed_count": len(changed),
            "unchanged_count": len(unchanged),
            **validation_counts,
        },
        "added": sorted(added, key=lambda entry: entry["rank"]),
        "removed": sorted(removed, key=lambda entry: entry["rank"]),
        "changed": sorted(changed, key=lambda entry: (entry["right_rank"], entry["chunk_id"])),
        "unchanged": sorted(unchanged, key=lambda entry: (entry["right_rank"], entry["chunk_id"])),
        "validation_delta": validation_delta,
    }
