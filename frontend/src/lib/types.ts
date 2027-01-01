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
  metadata?: {
    retrieval?: string;
    lexical_score?: number;
    semantic_score?: number;
    [key: string]: unknown;
  } | null;
}

export interface ContextPackage {
  id: string;
  project_id: string;
  query: string;
  limit_count: number;
  created_at: string;
  metadata?: {
    retrieval?: string;
    provider?: string;
    semantic_weight?: number;
    replayed_from_package_id?: string;
    replayed_from_provider?: string;
    [key: string]: unknown;
  } | null;
  items: ContextItem[];
}

export interface PackageMetadataDelta {
  query_changed: boolean;
  left_query: string;
  right_query: string;
  limit_changed: boolean;
  left_limit: number;
  right_limit: number;
  provider_changed: boolean;
  left_provider: string | null;
  right_provider: string | null;
  left_semantic_weight: number | null;
  right_semantic_weight: number | null;
}

export interface PackageComparisonSnapshotItem {
  context_item_id: string;
  chunk_id: string;
  document_id: string;
  document_version_id: string;
  source_id: string;
  source_uri: string | null;
  source_timestamp: string | null;
  content_sha256: string;
  content: string;
  rank: number;
  relevance_score: number;
  lexical_score: number | null;
  semantic_score: number | null;
}

export interface PackageComparisonItemDelta {
  chunk_id: string;
  document_id: string;
  source_id: string;
  left_context_item_id: string;
  right_context_item_id: string;
  left_rank: number;
  right_rank: number;
  rank_delta: number;
  left_relevance_score: number;
  right_relevance_score: number;
  relevance_delta: number;
  lexical_delta: number | null;
  semantic_delta: number | null;
  content_changed: boolean;
  provenance_changed: boolean;
  content: string;
  source_uri: string | null;
  source_timestamp: string | null;
}

export interface PackageComparisonIssue {
  rule: string;
  category: string;
  severity: string;
  message: string;
  chunk_ids: string[];
}

export interface PackageValidationDelta {
  left_run_id: string | null;
  right_run_id: string | null;
  left_status: string | null;
  right_status: string | null;
  added_issues: PackageComparisonIssue[];
  resolved_issues: PackageComparisonIssue[];
  persisting_issues: PackageComparisonIssue[];
}

export interface PackageComparisonSummary {
  added_count: number;
  removed_count: number;
  changed_count: number;
  unchanged_count: number;
  issues_added: number | null;
  issues_resolved: number | null;
  issues_persisting: number | null;
}

export interface ContextPackageComparison {
  left_package_id: string;
  right_package_id: string;
  project_id: string;
  metadata_delta: PackageMetadataDelta;
  summary: PackageComparisonSummary;
  added: PackageComparisonSnapshotItem[];
  removed: PackageComparisonSnapshotItem[];
  changed: PackageComparisonItemDelta[];
  unchanged: PackageComparisonItemDelta[];
  validation_delta: PackageValidationDelta | null;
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
