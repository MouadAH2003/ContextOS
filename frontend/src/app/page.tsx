"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ContextInspector } from "@/components/ContextInspector";
import { ExplorerSidebar } from "@/components/ExplorerSidebar";
import { TopBar } from "@/components/TopBar";
import {
  compareContextPackages,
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
  replayContextPackage,
  validateContextPackage,
} from "@/lib/api";
import type {
  ContextPackage,
  ContextPackageComparison,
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
  const [checkingHealth, setCheckingHealth] = useState(true);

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
  const [replaying, setReplaying] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [comparison, setComparison] = useState<ContextPackageComparison | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);

  // Each loader bumps its counter; a response is applied only if no newer request started since.
  // This stops a slow response for a previous project or package from overwriting the current one.
  const workspaceRequestRef = useRef(0);
  const runsRequestRef = useRef(0);
  const validateRequestRef = useRef(0);
  const compareRequestRef = useRef(0);
  const currentPackageIdRef = useRef("");

  const loadBootstrap = useCallback(async () => {
    setCheckingHealth(true);
    try {
      const h = await getHealth();
      setHealth(h);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(err instanceof Error ? err.message : "Health check failed.");
    } finally {
      setCheckingHealth(false);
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
    const requestId = ++workspaceRequestRef.current;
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
      if (requestId !== workspaceRequestRef.current) return;
      setSources(srcList);
      setDocuments(docList);
      setPackages(pkgList);
      setSelectedPackageId((prev) =>
        prev && pkgList.some((pkg) => pkg.id === prev) ? prev : (pkgList[0]?.id ?? ""),
      );
      setGlobalError(null);
    } catch (err) {
      if (requestId !== workspaceRequestRef.current) return;
      setGlobalError(err instanceof Error ? err.message : "Failed to load project workspace.");
    }
  }, []);

  const loadPackageRuns = useCallback(async (packageId: string, projectId: string) => {
    const requestId = ++runsRequestRef.current;
    if (!packageId || !projectId) {
      setValidationRuns([]);
      setActiveRunId("");
      return;
    }

    try {
      const runs = await listPackageValidationRuns(packageId, projectId);
      if (requestId !== runsRequestRef.current) return;
      setValidationRuns(runs);
      setActiveRunId((prev) => (prev && runs.some((r) => r.id === prev) ? prev : (runs[0]?.id ?? "")));
      setValidationError(null);
    } catch (err) {
      if (requestId !== runsRequestRef.current) return;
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
    currentPackageIdRef.current = selectedPackageId;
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
    const packageId = selectedPackageId;
    const requestId = ++validateRequestRef.current;
    setValidating(true);
    setValidationError(null);
    try {
      const run = await validateContextPackage(packageId, policy);
      // Only show the run if the user is still looking at the package it was made for.
      if (currentPackageIdRef.current !== packageId) return;
      setValidationRuns((prev) => [run, ...prev]);
      setActiveRunId(run.id);
    } catch (err) {
      if (currentPackageIdRef.current !== packageId) return;
      setValidationError(err instanceof Error ? err.message : "Validation request failed.");
    } finally {
      if (requestId === validateRequestRef.current) {
        setValidating(false);
      }
    }
  }

  async function handleReplayPackage() {
    if (!selectedPackageId || !selectedProjectId) return;
    setReplaying(true);
    setCompareError(null);
    try {
      const replayed = await replayContextPackage(selectedPackageId, {
        project_id: selectedProjectId,
      });
      setPackages((prev) => [replayed, ...prev]);
      const originalId = selectedPackageId;
      setSelectedPackageId(replayed.id);
      setValidationRuns([]);
      setActiveRunId("");
      // Automatically show the diff between original and replay
      await handleComparePackages(originalId, replayed.id);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : "Replay failed.");
    } finally {
      setReplaying(false);
    }
  }

  async function handleComparePackages(leftId: string, rightIdOverride?: string) {
    const rightId = rightIdOverride ?? selectedPackageId;
    if (!leftId || !rightId || !selectedProjectId) return;
    const requestId = ++compareRequestRef.current;
    setComparing(true);
    setCompareError(null);
    try {
      const diff = await compareContextPackages(leftId, rightId, selectedProjectId);
      if (requestId !== compareRequestRef.current) return;
      setComparison(diff);
    } catch (err) {
      if (requestId !== compareRequestRef.current) return;
      setCompareError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      if (requestId === compareRequestRef.current) {
        setComparing(false);
      }
    }
  }

  const selectedPackage = packages.find((pkg) => pkg.id === selectedPackageId) ?? null;
  const activeRun = validationRuns.find((run) => run.id === activeRunId) ?? validationRuns[0] ?? null;

  return (
    <div className="app-shell">
      <TopBar
        health={health}
        healthError={healthError}
        checkingHealth={checkingHealth}
        projects={projects}
        selectedProjectId={selectedProjectId}
        onSelectProject={(projectId) => {
          setSelectedProjectId(projectId);
          setSelectedPackageId("");
          setValidationRuns([]);
          setActiveRunId("");
          setComparison(null);
          setCompareError(null);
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
            setComparison(null);
            setCompareError(null);
          }}
          onAssemblePackage={handleAssemblePackage}
          onIngestDocument={handleIngestDocument}
        />

        <ContextInspector
          pkg={selectedPackage}
          allPackages={packages}
          validationRuns={validationRuns}
          activeRun={activeRun}
          validating={validating}
          validationError={validationError}
          replaying={replaying}
          comparing={comparing}
          compareError={compareError}
          comparison={comparison}
          onSelectRun={setActiveRunId}
          onRunValidation={handleRunValidation}
          onReplayPackage={handleReplayPackage}
          onComparePackages={(otherId) => handleComparePackages(otherId)}
          onClearComparison={() => setComparison(null)}
        />
      </div>
    </div>
  );
}
