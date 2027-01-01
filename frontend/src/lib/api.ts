import type {
  ContextPackage,
  ContextPackageComparison,
  DocumentRecord,
  HealthResponse,
  Project,
  Source,
  ValidationPolicyInput,
  ValidationRun,
} from "./types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "") ||
  "http://127.0.0.1:8000/api/v1";

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        detail = payload.detail;
      } else if (payload.detail !== undefined) {
        detail = JSON.stringify(payload.detail);
      }
    } catch {
      // Ignore non-JSON error bodies
    }
    throw new Error(detail);
  }

  return (await response.json()) as T;
}

export function getApiBaseUrl(): string {
  return API_BASE_URL;
}

export function getHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/health");
}

export function listProjects(): Promise<Project[]> {
  return apiRequest<Project[]>("/projects");
}

export function createProject(input: {
  name: string;
  description?: string;
}): Promise<Project> {
  return apiRequest<Project>("/projects", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listSources(projectId: string): Promise<Source[]> {
  const query = new URLSearchParams({ project_id: projectId });
  return apiRequest<Source[]>(`/sources?${query.toString()}`);
}

export function createSource(input: {
  project_id: string;
  name: string;
  source_type: string;
  location?: string;
}): Promise<Source> {
  return apiRequest<Source>("/sources", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function listDocuments(projectId: string): Promise<DocumentRecord[]> {
  const query = new URLSearchParams({ project_id: projectId });
  return apiRequest<DocumentRecord[]>(`/documents?${query.toString()}`);
}

export function createDocument(input: {
  project_id: string;
  source_id: string;
  title: string;
  content_type: string;
  content: string;
  source_uri?: string;
  source_timestamp?: string;
}): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>("/documents", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function createChunks(
  documentId: string,
  input: { chunk_size: number; overlap: number } = { chunk_size: 400, overlap: 50 },
): Promise<unknown[]> {
  return apiRequest<unknown[]>(`/documents/${documentId}/chunks`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function embedDocument(documentId: string): Promise<{ created: number }> {
  return apiRequest<{ created: number }>(`/documents/${documentId}/embeddings`, {
    method: "POST",
  });
}

export function listContextPackages(projectId: string): Promise<ContextPackage[]> {
  const query = new URLSearchParams({ project_id: projectId });
  return apiRequest<ContextPackage[]>(`/context-packages?${query.toString()}`);
}

export function createContextPackage(input: {
  project_id: string;
  query: string;
  limit: number;
}): Promise<ContextPackage> {
  return apiRequest<ContextPackage>("/context-packages", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function validateContextPackage(
  packageId: string,
  policy: ValidationPolicyInput,
): Promise<ValidationRun> {
  return apiRequest<ValidationRun>(`/context-packages/${packageId}/validate`, {
    method: "POST",
    body: JSON.stringify(policy),
  });
}

export function listPackageValidationRuns(
  packageId: string,
  projectId: string,
): Promise<ValidationRun[]> {
  const query = new URLSearchParams({ project_id: projectId });
  return apiRequest<ValidationRun[]>(
    `/context-packages/${packageId}/validation-runs?${query.toString()}`,
  );
}

export function replayContextPackage(
  packageId: string,
  input: { project_id?: string; query?: string; limit?: number } = {},
): Promise<ContextPackage> {
  return apiRequest<ContextPackage>(`/context-packages/${packageId}/replay`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function compareContextPackages(
  leftId: string,
  rightId: string,
  projectId: string,
): Promise<ContextPackageComparison> {
  const query = new URLSearchParams({
    left_id: leftId,
    right_id: rightId,
    project_id: projectId,
  });
  return apiRequest<ContextPackageComparison>(`/context-packages/compare?${query.toString()}`);
}
