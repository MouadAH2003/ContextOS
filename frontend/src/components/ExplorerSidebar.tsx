"use client";

import { useState, type FormEvent } from "react";
import type { ContextPackage, DocumentRecord, Source } from "@/lib/types";

interface ExplorerSidebarProps {
  projectId: string;
  sources: Source[];
  documents: DocumentRecord[];
  packages: ContextPackage[];
  selectedPackageId: string;
  onSelectPackage: (packageId: string) => void;
  onAssemblePackage: (query: string, limit: number) => Promise<void>;
  onIngestDocument: (input: {
    sourceName: string;
    sourceType: string;
    sourceLocation: string;
    title: string;
    contentType: string;
    content: string;
    sourceTimestamp: string;
    chunkSize: number;
    overlap: number;
  }) => Promise<void>;
}

export function ExplorerSidebar({
  projectId,
  sources,
  documents,
  packages,
  selectedPackageId,
  onSelectPackage,
  onAssemblePackage,
  onIngestDocument,
}: ExplorerSidebarProps) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(5);
  const [assembling, setAssembling] = useState(false);
  const [assembleError, setAssembleError] = useState<string | null>(null);

  const [showIngest, setShowIngest] = useState(false);
  const [sourceName, setSourceName] = useState("policy-source");
  const [sourceLocation, setSourceLocation] = useState("./data/policy.txt");
  const [title, setTitle] = useState("");
  const [contentType, setContentType] = useState("text");
  const [content, setContent] = useState("");
  const [sourceTimestamp, setSourceTimestamp] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [ingestError, setIngestError] = useState<string | null>(null);

  async function handleAssemble(event: FormEvent) {
    event.preventDefault();
    if (!projectId || !query.trim()) return;
    setAssembling(true);
    setAssembleError(null);
    try {
      await onAssemblePackage(query.trim(), limit);
      setQuery("");
    } catch (err) {
      setAssembleError(err instanceof Error ? err.message : "Assembly failed.");
    } finally {
      setAssembling(false);
    }
  }

  async function handleIngest(event: FormEvent) {
    event.preventDefault();
    if (!projectId || !title.trim() || !content.trim()) return;
    setIngesting(true);
    setIngestError(null);
    try {
      await onIngestDocument({
        sourceName: sourceName.trim() || "manual-source",
        sourceType: contentType,
        sourceLocation: sourceLocation.trim(),
        title: title.trim(),
        contentType,
        content,
        sourceTimestamp: sourceTimestamp.trim(),
        chunkSize: 400,
        overlap: 50,
      });
      setTitle("");
      setContent("");
      setShowIngest(false);
    } catch (err) {
      setIngestError(err instanceof Error ? err.message : "Ingestion failed.");
    } finally {
      setIngesting(false);
    }
  }

  return (
    <aside className="sidebar">
      {/* Assemble Context Package */}
      <section className="panel-elevated stack-sm">
        <div className="section-header" style={{ marginBottom: 0 }}>
          <h2 className="section-title">Assemble Package</h2>
        </div>
        <form onSubmit={handleAssemble} className="stack-sm">
          <input
            className="input"
            placeholder="Retrieval query (e.g. customer status)"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={!projectId || assembling}
            required
          />
          <div className="row">
            <label className="row" style={{ flex: 1 }}>
              <span className="muted" style={{ fontSize: "12px" }}>Limit</span>
              <input
                type="number"
                className="input"
                style={{ width: "76px" }}
                min={1}
                max={50}
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value) || 5)}
                disabled={!projectId || assembling}
              />
            </label>
            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={!projectId || assembling}
            >
              {assembling ? "Assembling..." : "Assemble"}
            </button>
          </div>
          {assembleError && <div className="error-banner">{assembleError}</div>}
        </form>
      </section>

      {/* Context Packages */}
      <section className="stack-sm">
        <div className="section-header" style={{ marginBottom: 0 }}>
          <h2 className="section-title">Context Packages ({packages.length})</h2>
        </div>
        {packages.length === 0 ? (
          <div className="muted" style={{ fontSize: "12px" }}>
            No context packages in this project yet.
          </div>
        ) : (
          <div className="stack-sm">
            {packages.map((pkg) => (
              <button
                key={pkg.id}
                type="button"
                className={`list-card ${pkg.id === selectedPackageId ? "list-card-active" : ""}`}
                onClick={() => onSelectPackage(pkg.id)}
              >
                <div className="row" style={{ justifyContent: "space-between", width: "100%" }}>
                  <strong style={{ fontSize: "13px" }}>{pkg.query}</strong>
                  <span className="badge">{pkg.items.length} items</span>
                </div>
                <div className="mono muted" style={{ fontSize: "11px" }}>
                  {pkg.id.slice(0, 8)} · {new Date(pkg.created_at).toLocaleString()}
                </div>
              </button>
            ))}
          </div>
        )}
      </section>

      {/* Sources & Documents Explorer */}
      <section className="stack-sm">
        <div className="section-header" style={{ marginBottom: 0 }}>
          <h2 className="section-title">
            Sources ({sources.length}) · Docs ({documents.length})
          </h2>
          <button
            type="button"
            className="btn btn-sm"
            disabled={!projectId}
            onClick={() => setShowIngest((prev) => !prev)}
          >
            {showIngest ? "Close" : "+ Ingest"}
          </button>
        </div>

        {showIngest && (
          <form onSubmit={handleIngest} className="panel-elevated stack-sm">
            <input
              className="input"
              placeholder="Source name"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              required
            />
            <input
              className="input"
              placeholder="Source URI / location (optional)"
              value={sourceLocation}
              onChange={(e) => setSourceLocation(e.target.value)}
            />
            <input
              className="input"
              placeholder="Document title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
            <div className="row">
              <select
                className="select"
                style={{ width: "110px" }}
                value={contentType}
                onChange={(e) => setContentType(e.target.value)}
              >
                <option value="text">text</option>
                <option value="json">json</option>
              </select>
              <input
                className="input"
                style={{ flex: 1 }}
                placeholder="ISO timestamp (optional, e.g. 2026-12-18T10:00:00Z)"
                value={sourceTimestamp}
                onChange={(e) => setSourceTimestamp(e.target.value)}
              />
            </div>
            <textarea
              className="textarea"
              rows={4}
              placeholder={
                contentType === "json"
                  ? '{"customer_id":"C-101","status":"active"}'
                  : "Document text or structured key: value lines..."
              }
              value={content}
              onChange={(e) => setContent(e.target.value)}
              required
            />
            <button type="submit" className="btn btn-primary btn-sm" disabled={ingesting}>
              {ingesting ? "Ingesting + Embedding..." : "Ingest, Chunk & Embed"}
            </button>
            {ingestError && <div className="error-banner">{ingestError}</div>}
          </form>
        )}

        {documents.length === 0 ? (
          <div className="muted" style={{ fontSize: "12px" }}>
            No documents ingested yet. Use &ldquo;+ Ingest&rdquo; to add test evidence.
          </div>
        ) : (
          <div className="stack-sm">
            {documents.map((doc) => (
              <div key={doc.id} className="panel-elevated stack-sm" style={{ gap: "4px" }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong style={{ fontSize: "12px" }}>{doc.title}</strong>
                  <span className="badge">{doc.content_type}</span>
                </div>
                <div className="mono muted" style={{ fontSize: "11px" }}>
                  uri: {doc.source_uri ?? "missing"}
                </div>
                <div className="mono muted" style={{ fontSize: "11px" }}>
                  ts: {doc.source_timestamp ? new Date(doc.source_timestamp).toISOString() : "missing"}
                </div>
                <div className="mono muted" style={{ fontSize: "11px" }}>
                  sha256: {doc.content_sha256 ? `${doc.content_sha256.slice(0, 12)}...` : "none"} · v
                  {doc.versions[0]?.version_number ?? 1}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </aside>
  );
}
