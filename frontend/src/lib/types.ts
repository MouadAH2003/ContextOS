export interface HealthResponse {
  status: string;
  app: string;
  environment: string;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface Source {
  id: string;
  project_id: string;
  name: string;
  source_type: string;
  location: string | null;
  source_metadata: Record<string, unknown> | null;
}

export interface DocumentVersion {
  id: string;
  document_id: string;
  version_number: number;
  content: string | null;
  content_sha256: string | null;
  source_uri: string | null;
  source_timestamp: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface DocumentRecord {
  id: string;
  project_id: string;
  source_id: string;
  title: string;
  content_type: string;
  content: string | null;
  content_sha256: string | null;
  source_uri: string | null;
  source_timestamp: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
  versions: DocumentVersion[];
}

export interface ContextItem {
  id: string;
  chunk_id: string;
  project_id: string;
  document_id: string;
  document_version_id: string;
  source_id: string;
  content: string;
  source_uri: string | null;
  source_timestamp: string | null;
  relevance_score: number;
  rank: number;
}

export interface ContextPackage {
  id: string;
  project_id: string;
  query: string;
  limit_count: number;
  created_at: string;
  items: ContextItem[];
}

export type ValidationStatus = "passed" | "issues_found";
export type ValidationSeverity = "error" | "warning";
export type ValidationCategory =
  | "provenance"
  | "freshness"
  | "completeness"
  | "duplication"
  | "relevance"
  | "contradiction"
  | "coverage";

export interface ValidationSummary {
  issues: number;
  errors: number;
  warnings: number;
}

export interface ValidationCoverageMetrics {
  item_count: number;
  unique_documents: number;
  unique_sources: number;
  provenance_complete_items: number;
  timestamped_items: number;
  query_terms_total: number;
  query_terms_covered: number;
  missing_query_terms: string[];
  query_term_coverage: number;
  mean_relevance_score: number;
  definitions: Record<string, string>;
  limits: string[];
}

export interface ValidationEvidenceEntry {
  context_item_id?: string;
  package_id?: string;
  project_id?: string;
  chunk_id?: string;
  document_id?: string;
  document_version_id?: string;
  source_id?: string;
  source_uri?: string | null;
  source_timestamp?: string | null;
  rank?: number;
  subject?: string;
  field?: string;
  claim_value?: string;
  extractor?: string;
  age_hours?: number;
  max_age_hours?: number;
  relevance_score?: number;
  min_relevance_score?: number;
  similarity_score?: number;
  missing_fields?: string[];
  missing_query_terms?: string[];
  role?: string;
  [key: string]: unknown;
}

export interface ValidationIssue {
  id: string;
  run_id: string;
  project_id: string;
  package_id: string;
  context_item_id: string | null;
  category: ValidationCategory;
  severity: ValidationSeverity;
  rule: string;
  position: number;
  message: string;
  evidence: ValidationEvidenceEntry[];
  remediation: string;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ValidationRun {
  id: string;
  project_id: string;
  package_id: string;
  status: ValidationStatus;
  as_of: string;
  max_age_hours: number;
  items_checked: number;
  summary: ValidationSummary;
  coverage: ValidationCoverageMetrics | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
  issues: ValidationIssue[];
}

export interface ValidationPolicyInput {
  project_id?: string;
  as_of?: string;
  max_age_hours?: number;
  min_relevance_score?: number;
  near_duplicate_threshold?: number;
  min_query_coverage?: number;
}
