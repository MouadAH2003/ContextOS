"use client";

import { useMemo, useState } from "react";
import type {
  ContextPackage,
  ValidationCategory,
  ValidationIssue,
  ValidationPolicyInput,
  ValidationRun,
} from "@/lib/types";

interface ContextInspectorProps {
  pkg: ContextPackage | null;
  validationRuns: ValidationRun[];
  activeRun: ValidationRun | null;
  validating: boolean;
  validationError: string | null;
  onSelectRun: (runId: string) => void;
  onRunValidation: (policy: ValidationPolicyInput) => Promise<void>;
}

const CATEGORIES: Array<"all" | ValidationCategory> = [
  "all",
  "contradiction",
  "provenance",
  "freshness",
  "duplication",
  "relevance",
  "coverage",
  "completeness",
];

function severityRank(severity: string): number {
  return severity === "error" ? 0 : 1;
}

function severityBadgeClass(severity: string): string {
  return severity === "error" ? "badge badge-err" : "badge badge-warn";
}

export function ContextInspector({
  pkg,
  validationRuns,
  activeRun,
  validating,
  validationError,
  onSelectRun,
  onRunValidation,
}: ContextInspectorProps) {
  const [asOfInput, setAsOfInput] = useState("");
  const [maxAgeHours, setMaxAgeHours] = useState(168);
  const [minRelevance, setMinRelevance] = useState(0.2);
  const [nearDupThreshold, setNearDupThreshold] = useState(0.8);
  const [minCoverage, setMinCoverage] = useState(0.5);
  const [categoryFilter, setCategoryFilter] = useState<"all" | ValidationCategory>("all");
  const [highlightedItemId, setHighlightedItemId] = useState<string | null>(null);

  const issuesByItemId = useMemo(() => {
    const map = new Map<string, ValidationIssue[]>();
    if (!activeRun) return map;
    for (const issue of activeRun.issues) {
      if (issue.context_item_id) {
        const list = map.get(issue.context_item_id) ?? [];
        list.push(issue);
        map.set(issue.context_item_id, list);
      }
      for (const entry of issue.evidence) {
        if (entry.context_item_id && entry.context_item_id !== issue.context_item_id) {
          const list = map.get(entry.context_item_id) ?? [];
          if (!list.some((existing) => existing.id === issue.id)) {
            list.push(issue);
            map.set(entry.context_item_id, list);
          }
        }
      }
    }
    return map;
  }, [activeRun]);

  const filteredIssues = useMemo(() => {
    if (!activeRun) return [];
    const visible =
      categoryFilter === "all"
        ? activeRun.issues
        : activeRun.issues.filter((issue) => issue.category === categoryFilter);
    // Show errors (such as contradictions) before warnings, keeping evaluation order within each.
    return [...visible].sort(
      (a, b) => severityRank(a.severity) - severityRank(b.severity) || a.position - b.position,
    );
  }, [activeRun, categoryFilter]);

  if (!pkg) {
    return (
      <main className="main-pane">
        <div className="panel stack-md">
          <h2 style={{ margin: 0, fontSize: "18px" }}>No Context Package Selected</h2>
          <p className="muted" style={{ margin: 0 }}>
            Select a project and assemble or pick a context package from the explorer to inspect
            retrieved items, trace source provenance, and run deterministic validation checks.
          </p>
        </div>
      </main>
    );
  }

  function focusItem(itemId: string | undefined) {
    if (!itemId) return;
    setHighlightedItemId(itemId);
    const element = document.getElementById(`context-item-${itemId}`);
    element?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function handleValidateClick() {
    const policy: ValidationPolicyInput = {
      project_id: pkg?.project_id,
      max_age_hours: maxAgeHours,
      min_relevance_score: minRelevance,
      near_duplicate_threshold: nearDupThreshold,
      min_query_coverage: minCoverage,
    };
    if (asOfInput.trim()) {
      policy.as_of = asOfInput.trim();
    }
    await onRunValidation(policy);
  }

  return (
    <main className="main-pane">
      {/* Package Header & Validation Controls */}
      <section className="panel stack-md">
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
          <div>
            <div className="muted" style={{ fontSize: "11px", textTransform: "uppercase" }}>
              Context Package Snapshot
            </div>
            <h1 style={{ margin: "2px 0 4px", fontSize: "20px" }}>{pkg.query}</h1>
            <div className="mono muted">
              package: {pkg.id} · limit: {pkg.limit_count} · items: {pkg.items.length} · created:{" "}
              {new Date(pkg.created_at).toLocaleString()}
            </div>
          </div>

          <div className="row">
            {validationRuns.length > 0 && (
              <select
                aria-label="Validation run history"
                className="select"
                style={{ width: "230px" }}
                value={activeRun?.id ?? ""}
                onChange={(e) => onSelectRun(e.target.value)}
              >
                {validationRuns.map((run) => (
                  <option key={run.id} value={run.id}>
                    {run.status} ({run.summary.issues} issues) ·{" "}
                    {new Date(run.created_at).toLocaleTimeString()}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              className="btn btn-primary"
              disabled={validating}
              onClick={handleValidateClick}
            >
              {validating ? "Validating..." : "Run Validation"}
            </button>
          </div>
        </div>

        <div className="policy-grid">
          <label className="field-label">
            <span>as_of (UTC ISO, optional)</span>
            <input
              className="input mono"
              placeholder="now (UTC)"
              value={asOfInput}
              onChange={(e) => setAsOfInput(e.target.value)}
            />
          </label>
          <label className="field-label">
            <span>max_age_hours</span>
            <input
              type="number"
              className="input mono"
              min={1}
              max={43800}
              value={maxAgeHours}
              onChange={(e) => setMaxAgeHours(Number(e.target.value) || 168)}
            />
          </label>
          <label className="field-label">
            <span>min_relevance_score</span>
            <input
              type="number"
              step="0.05"
              min={0}
              max={1}
              className="input mono"
              value={minRelevance}
              onChange={(e) => setMinRelevance(Number(e.target.value))}
            />
          </label>
          <label className="field-label">
            <span>near_duplicate_threshold</span>
            <input
              type="number"
              step="0.05"
              min={0.05}
              max={1}
              className="input mono"
              value={nearDupThreshold}
              onChange={(e) => setNearDupThreshold(Number(e.target.value))}
            />
          </label>
          <label className="field-label">
            <span>min_query_coverage</span>
            <input
              type="number"
              step="0.05"
              min={0}
              max={1}
              className="input mono"
              value={minCoverage}
              onChange={(e) => setMinCoverage(Number(e.target.value))}
            />
          </label>
        </div>

        {validationError && <div className="error-banner">{validationError}</div>}
      </section>

      {/* Validation Report Summary + Coverage Metrics */}
      {activeRun && (
        <section className="panel stack-md">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div className="row">
              <span
                className={
                  activeRun.status === "passed" ? "badge badge-ok" : "badge badge-warn"
                }
              >
                {activeRun.status === "passed" ? "Validation Passed" : "Issues Found"}
              </span>
              <span className="badge badge-err">{activeRun.summary.errors} errors</span>
              <span className="badge badge-warn">{activeRun.summary.warnings} warnings</span>
              <span className="mono muted">
                checked {activeRun.items_checked} items · as_of{" "}
                {new Date(activeRun.as_of).toISOString()}
              </span>
            </div>
            <span className="mono muted">run: {activeRun.id.slice(0, 8)}</span>
          </div>

          {activeRun.coverage && (
            <div className="stack-sm">
              <div className="metrics-grid">
                <div className="metric-box">
                  <div className="metric-value">
                    {Math.round(activeRun.coverage.query_term_coverage * 100)}%
                  </div>
                  <div className="metric-label">
                    Query Coverage ({activeRun.coverage.query_terms_covered}/
                    {activeRun.coverage.query_terms_total})
                  </div>
                </div>
                <div className="metric-box">
                  <div className="metric-value">{activeRun.coverage.unique_documents}</div>
                  <div className="metric-label">Unique Documents</div>
                </div>
                <div className="metric-box">
                  <div className="metric-value">{activeRun.coverage.unique_sources}</div>
                  <div className="metric-label">Unique Sources</div>
                </div>
                <div className="metric-box">
                  <div className="metric-value">
                    {activeRun.coverage.provenance_complete_items}/{activeRun.coverage.item_count}
                  </div>
                  <div className="metric-label">Provenance Complete</div>
                </div>
                <div className="metric-box">
                  <div className="metric-value">
                    {activeRun.coverage.timestamped_items}/{activeRun.coverage.item_count}
                  </div>
                  <div className="metric-label">Timestamped Items</div>
                </div>
                <div className="metric-box">
                  <div className="metric-value">
                    {activeRun.coverage.mean_relevance_score.toFixed(2)}
                  </div>
                  <div className="metric-label">Mean Relevance</div>
                </div>
              </div>

              {activeRun.coverage.missing_query_terms.length > 0 && (
                <div className="row">
                  <span className="muted" style={{ fontSize: "12px" }}>Missing query terms:</span>
                  {activeRun.coverage.missing_query_terms.map((term) => (
                    <span key={term} className="badge badge-warn mono">
                      {term}
                    </span>
                  ))}
                </div>
              )}

              <details className="panel-elevated">
                <summary style={{ cursor: "pointer", fontSize: "12px", fontWeight: 600 }}>
                  Metric Definitions &amp; Methodological Limits
                </summary>
                <div className="stack-sm" style={{ marginTop: "8px", fontSize: "12px" }}>
                  <div>
                    <strong>Definitions</strong>
                    <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                      {Object.entries(activeRun.coverage.definitions).map(([key, desc]) => (
                        <li key={key}>
                          <span className="mono">{key}</span>: {desc}
                        </li>
                      ))}
                    </ul>
                  </div>
                  <div>
                    <strong>Limits</strong>
                    <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                      {activeRun.coverage.limits.map((limitText) => (
                        <li key={limitText} className="muted">
                          {limitText}
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              </details>
            </div>
          )}

          {/* Issues & Contradictions List */}
          <div className="stack-sm">
            <div className="section-header" style={{ marginBottom: 0 }}>
              <h2 className="section-title">Validation Issues ({filteredIssues.length})</h2>
              <div className="row">
                {CATEGORIES.map((category) => (
                  <button
                    key={category}
                    type="button"
                    className={`btn btn-sm ${categoryFilter === category ? "btn-primary" : ""}`}
                    onClick={() => setCategoryFilter(category)}
                  >
                    {category}
                  </button>
                ))}
              </div>
            </div>

            {filteredIssues.length === 0 ? (
              <div className="panel-elevated muted" style={{ fontSize: "13px" }}>
                No issues in this view.
              </div>
            ) : (
              filteredIssues.map((issue) => (
                <article key={issue.id} className="panel-elevated stack-sm">
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <div className="row">
                      <span className={severityBadgeClass(issue.severity)}>{issue.severity}</span>
                      <span className="badge">{issue.category}</span>
                      <span className="mono muted">{issue.rule}</span>
                    </div>
                    <span className="mono muted">#{issue.position + 1}</span>
                  </div>

                  <div style={{ fontWeight: 500 }}>{issue.message}</div>

                  {issue.evidence.length > 0 && (
                    <div className="evidence-grid">
                      {issue.evidence.map((entry, idx) => (
                        <div
                          key={`${issue.id}-ev-${idx}`}
                          className="panel"
                          style={{ padding: "10px" }}
                        >
                          <div className="row" style={{ justifyContent: "space-between" }}>
                            <span className="mono" style={{ fontWeight: 600 }}>
                              {entry.claim_value !== undefined
                                ? `${entry.field ?? "claim"} = ${entry.claim_value}`
                                : entry.role
                                  ? `role: ${entry.role}`
                                  : `evidence #${idx + 1}`}
                            </span>
                            {entry.context_item_id && (
                              <button
                                type="button"
                                className="btn btn-sm"
                                onClick={() => focusItem(entry.context_item_id)}
                              >
                                Jump to item
                              </button>
                            )}
                          </div>
                          <div className="mono muted" style={{ marginTop: "6px", fontSize: "11px" }}>
                            {entry.subject && <div>subject: {entry.subject}</div>}
                            {entry.document_id && <div>doc: {entry.document_id}</div>}
                            {entry.document_version_id && (
                              <div>version: {entry.document_version_id}</div>
                            )}
                            {entry.source_id && <div>source: {entry.source_id}</div>}
                            <div>uri: {entry.source_uri ?? "missing"}</div>
                            <div>ts: {entry.source_timestamp ?? "missing"}</div>
                            {entry.age_hours !== undefined && (
                              <div>
                                age: {entry.age_hours}h (max {entry.max_age_hours}h)
                              </div>
                            )}
                            {entry.relevance_score !== undefined && (
                              <div>
                                relevance: {entry.relevance_score} (min {entry.min_relevance_score})
                              </div>
                            )}
                            {entry.similarity_score !== undefined && (
                              <div>similarity: {entry.similarity_score}</div>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="muted" style={{ fontSize: "12px" }}>
                    <strong>Remediation:</strong> {issue.remediation}
                  </div>
                </article>
              ))
            )}
          </div>
        </section>
      )}

      {/* Context Items & Provenance Inspector */}
      <section className="panel stack-md">
        <div className="section-header" style={{ marginBottom: 0 }}>
          <h2 className="section-title">
            Saved Context Items &amp; Provenance ({pkg.items.length})
          </h2>
        </div>

        {pkg.items.length === 0 ? (
          <div className="panel-elevated muted">
            This context package snapshot has 0 saved items.
          </div>
        ) : (
          <div className="stack-md">
            {pkg.items.map((item) => {
              const itemIssues = issuesByItemId.get(item.id) ?? [];
              const isHighlighted = highlightedItemId === item.id;
              return (
                <div
                  key={item.id}
                  id={`context-item-${item.id}`}
                  className="panel-elevated stack-sm"
                  style={
                    isHighlighted
                      ? { borderColor: "var(--accent)", boxShadow: "0 0 0 1px var(--accent)" }
                      : undefined
                  }
                >
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <div className="row">
                      <span className="badge">rank #{item.rank}</span>
                      <span className="badge mono">
                        relevance {item.relevance_score.toFixed(3)}
                      </span>
                      {itemIssues.map((issue) => (
                        <span key={issue.id} className={severityBadgeClass(issue.severity)}>
                          {issue.category}: {issue.rule}
                        </span>
                      ))}
                    </div>
                    <span className="mono muted">{item.id.slice(0, 8)}</span>
                  </div>

                  <div className="content-box">{item.content}</div>

                  <div className="provenance-grid mono">
                    <div>
                      <span className="muted">source_uri:</span> {item.source_uri ?? "missing"}
                    </div>
                    <div>
                      <span className="muted">source_timestamp:</span>{" "}
                      {item.source_timestamp
                        ? new Date(item.source_timestamp).toISOString()
                        : "missing"}
                    </div>
                    <div>
                      <span className="muted">document_id:</span> {item.document_id}
                    </div>
                    <div>
                      <span className="muted">version_id:</span> {item.document_version_id}
                    </div>
                    <div>
                      <span className="muted">source_id:</span> {item.source_id}
                    </div>
                    <div>
                      <span className="muted">chunk_id:</span> {item.chunk_id}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </main>
  );
}
