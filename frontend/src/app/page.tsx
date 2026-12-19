"use client";

import { useCallback, useEffect, useState } from "react";
import { ContextInspector } from "@/components/ContextInspector";
import { ExplorerSidebar } from "@/components/ExplorerSidebar";
import { TopBar } from "@/components/TopBar";
import {
  createChunks,
  createContextPackage,
  createDocument,
  createProject,
  createSource,
  embedDocument,
  getHealth,
  listContextPackages,
  listDocuments,
  listPackageValidationRuns,
  listProjects,
  listSources,
  validateContextPackage,
} from "@/lib/api";
import type {
  ContextPackage,
  DocumentRecord,
  HealthResponse,
  Project,
  Source,
  ValidationPolicyInput,
  ValidationRun,
} from "@/lib/types";

export default function HomePage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [sources, setSources] = useState<Source[]>([]);
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [packages, setPackages] = useState<ContextPackage[]>([]);
  const [selectedPackageId, setSelectedPackageId] = useState("");

  const [validationRuns, setValidationRuns] = useState<ValidationRun[]>([]);
  const [activeRunId, setActiveRunId] = useState("");
  const [validating, setValidating] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const loadBootstrap = useCallback(async () => {
    try {
      const h = await getHealth();
      setHealth(h);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : "Health check failed.");
    }

    try {
      const projectList = await listProjects();
      setProjects(projectList);
      setSelectedProjectId((prev) =>
        prev && projectList.some((p) => p.id === prev) ? prev : (projectList[0]?.id ?? ""),
      );
      setGlobalError(null);
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to load projects.");
    }
  }, []);

  const loadProjectWorkspace = useCallback(async (projectId: string) => {
    if (!projectId) {
      setSources([]);
      setDocuments([]);
      setPackages([]);
      setSelectedPackageId("");
      return;
    }

    try {
      const [srcList, docList, pkgList] = await Promise.all([
        listSources(projectId),
        listDocuments(projectId),
        listContextPackages(projectId),
      ]);
      setSources(srcList);
      setDocuments(docList);
      setPackages(pkgList);
      setSelectedPackageId((prev) =>
        prev && pkgList.some((pkg) => pkg.id === prev) ? prev : (pkgList[0]?.id ?? ""),
      );
      setGlobalError(null);
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to load project workspace.");
    }
  }, []);

  const loadPackageRuns = useCallback(async (packageId: string, projectId: string) => {
    if (!packageId || !projectId) {
      setValidationRuns([]);
      setActiveRunId("");
      return;
    }

    try {
      const runs = await listPackageValidationRuns(packageId, projectId);
      setValidationRuns(runs);
      setActiveRunId((prev) => (prev && runs.some((r) => r.id === prev) ? prev : (runs[0]?.id ?? "")));
      setValidationError(null);
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : "Failed to load validation runs.");
    }
  }, []);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  useEffect(() => {
    void loadProjectWorkspace(selectedProjectId);
  }, [selectedProjectId, loadProjectWorkspace]);

  useEffect(() => {
    void loadPackageRuns(selectedPackageId, selectedProjectId);
  }, [selectedPackageId, selectedProjectId, loadPackageRuns]);

  async function handleCreateProject(name: string, description: string) {
    const created = await createProject({ name, description: description || undefined });
    setProjects((prev) => [created, ...prev]);
    setSelectedProjectId(created.id);
  }

  async function handleAssemblePackage(query: string, limit: number) {
    if (!selectedProjectId) return;
    const created = await createContextPackage({
      project_id: selectedProjectId,
      query,
      limit,
    });
    setPackages((prev) => [created, ...prev]);
    setSelectedPackageId(created.id);
    setValidationRuns([]);
    setActiveRunId("");
  }

  async function handleIngestDocument(input: {
    sourceName: string;
    sourceType: string;
    sourceLocation: string;
    title: string;
    contentType: string;
    content: string;
    sourceTimestamp: string;
    chunkSize: number;
    overlap: number;
  }) {
    if (!selectedProjectId) return;
    let source = sources.find((s) => s.name === input.sourceName);
    if (!source) {
      source = await createSource({
        project_id: selectedProjectId,
        name: input.sourceName,
        source_type: input.sourceType,
        location: input.sourceLocation || undefined,
      });
    }

    const doc = await createDocument({
      project_id: selectedProjectId,
      source_id: source.id,
      title: input.title,
      content_type: input.contentType,
      content: input.content,
      source_uri: input.sourceLocation || undefined,
      source_timestamp: input.sourceTimestamp || undefined,
    });

    await createChunks(doc.id, { chunk_size: input.chunkSize, overlap: input.overlap });
    await embedDocument(doc.id);
    await loadProjectWorkspace(selectedProjectId);
  }

  async function handleRunValidation(policy: ValidationPolicyInput) {
    if (!selectedPackageId) return;
    setValidating(true);
    setValidationError(null);
    try {
      const run = await validateContextPackage(selectedPackageId, policy);
      setValidationRuns((prev) => [run, ...prev]);
      setActiveRunId(run.id);
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : "Validation request failed.");
    } finally {
      setValidating(false);
    }
  }

  const selectedPackage = packages.find((pkg) => pkg.id === selectedPackageId) ?? null;
  const activeRun = validationRuns.find((run) => run.id === activeRunId) ?? validationRuns[0] ?? null;

  return (
    <div className="app-shell">
      <TopBar
        health={health}
        healthError={healthError}
        projects={projects}
        selectedProjectId={selectedProjectId}
        onSelectProject={(projectId) => {
          setSelectedProjectId(projectId);
          setSelectedPackageId("");
          setValidationRuns([]);
          setActiveRunId("");
        }}
        onCreateProject={handleCreateProject}
      />

      {globalError && (
        <div style={{ padding: "12px 20px 0" }}>
          <div className="error-banner">{globalError}</div>
        </div>
      )}

      <div className="workspace-grid">
        <ExplorerSidebar
          projectId={selectedProjectId}
          sources={sources}
          documents={documents}
          packages={packages}
          selectedPackageId={selectedPackageId}
          onSelectPackage={(pkgId) => {
            setSelectedPackageId(pkgId);
            setActiveRunId("");
          }}
          onAssemblePackage={handleAssemblePackage}
          onIngestDocument={handleIngestDocument}
        />

        <ContextInspector
          pkg={selectedPackage}
          validationRuns={validationRuns}
          activeRun={activeRun}
          validating={validating}
          validationError={validationError}
          onSelectRun={setActiveRunId}
          onRunValidation={handleRunValidation}
        />
      </div>
    </div>
  );
}
