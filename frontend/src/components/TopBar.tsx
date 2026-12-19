"use client";

import { useState, type FormEvent } from "react";
import type { HealthResponse, Project } from "@/lib/types";

interface TopBarProps {
  health: HealthResponse | null;
  healthError: string | null;
  checkingHealth?: boolean;
  projects: Project[];
  selectedProjectId: string;
  onSelectProject: (projectId: string) => void;
  onCreateProject: (name: string, description: string) => Promise<void>;
}

export function TopBar({
  health,
  healthError,
  checkingHealth = false,
  projects,
  selectedProjectId,
  onSelectProject,
  onCreateProject,
}: TopBarProps) {
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await onCreateProject(name.trim(), description.trim());
      setName("");
      setDescription("");
      setShowCreate(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <header className="topbar">
      <div className="brand-group">
        <div>
          <div className="brand-title">ContextOS</div>
          <div className="brand-sub">Context Reliability &amp; Validation Inspector</div>
        </div>
        {health ? (
          <span className="badge badge-ok">API {health.status} · {health.environment}</span>
        ) : checkingHealth && !healthError ? (
          <span className="badge" title="Checking the backend health endpoint">
            Checking API…
          </span>
        ) : (
          <span className="badge badge-err" title={healthError ?? "Backend unreachable"}>
            API unreachable
          </span>
        )}
      </div>

      <div className="topbar-controls">
        <label className="row" htmlFor="project-select">
          <span className="muted">Project</span>
          <select
            id="project-select"
            className="select"
            style={{ width: "230px" }}
            value={selectedProjectId}
            onChange={(event) => onSelectProject(event.target.value)}
          >
            {projects.length === 0 ? (
              <option value="">No projects yet</option>
            ) : (
              projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))
            )}
          </select>
        </label>

        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setShowCreate((prev) => !prev)}
        >
          {showCreate ? "Cancel" : "+ New Project"}
        </button>
      </div>

      {showCreate && (
        <form
          onSubmit={handleSubmit}
          className="row"
          style={{ width: "100%", paddingTop: "6px", borderTop: "1px solid var(--border)" }}
        >
          <input
            className="input"
            style={{ maxWidth: "240px" }}
            placeholder="Project name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <input
            className="input"
            style={{ maxWidth: "340px" }}
            placeholder="Description (optional)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={submitting}>
            {submitting ? "Creating..." : "Create Project"}
          </button>
          {error && <span className="badge badge-err">{error}</span>}
        </form>
      )}
    </header>
  );
}
