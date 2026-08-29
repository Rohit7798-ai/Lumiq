/**
 * cleaningApi.ts — API client for Data Cleaning Workspace.
 */

import { API_BASE_URL } from "./constants";

export interface QualitySummary {
  total_rows: number;
  total_columns: number;
  missing_values: number;
  duplicate_rows: number;
  numeric_as_text_cols: number;
  invalid_dates_cols: number;
  inconsistent_category_cols: number;
  whitespace_issues_cols: number;
  empty_cols: number;
  constant_cols: number;
  quality_score: number;
}

export interface QualityIssue {
  type: string;
  severity: "high" | "medium" | "low";
  column?: string;
  count?: number;
  percentage?: number;
  description: string;
}

export interface CleaningSuggestion {
  id: string;
  title: string;
  description: string;
  operation: string;
  params: Record<string, any>;
  code: string;
  is_safe: boolean;
  severity: "high" | "medium" | "low";
  badge: string;
}

export interface ChangeLogItem {
  operation: string;
  column: string;
  changes: string;
  details?: string;
}

export interface DatasetStats {
  rows: number;
  columns: number;
  missing_values: number;
  duplicate_rows: number;
  memory_mb?: number;
  rows_diff?: number;
  missing_diff?: number;
}

export interface CleaningScanResponse {
  summary: QualitySummary;
  issues: QualityIssue[];
  suggestions: CleaningSuggestion[];
  column_profiles: Record<string, any>;
  memory_usage_mb: number;
}

export interface AutoCleanResponse {
  status: string;
  clean_filename: string;
  before_stats: DatasetStats;
  after_stats: DatasetStats;
  change_log: ChangeLogItem[];
  python_code: string;
  preview: {
    columns: string[];
    data: any[];
    total_rows: number;
    total_columns: number;
  };
  quality_score: number;
  validation_passed: boolean;
}

export interface OperationResponse {
  status: string;
  clean_filename: string;
  operation_summary: string;
  code_snippet: string;
  updated_python_code: string;
  change_record: {
    operation: string;
    column: string;
    changes: string;
    code: string;
    timestamp: number;
  };
  stats: DatasetStats;
  preview: {
    columns: string[];
    data: any[];
    total_rows: number;
    total_columns: number;
  };
}

export interface CleanChatResponse {
  reply: string;
  code: string;
  error?: string;
  stats: DatasetStats;
  change_record?: {
    operation: string;
    column: string;
    changes: string;
    code: string;
    timestamp: number;
  };
  updated_python_code?: string;
  preview?: {
    columns: string[];
    data: any[];
    total_rows: number;
    total_columns: number;
  };
  action_applied: boolean;
}

export interface PaginatedPreviewResponse {
  columns: string[];
  data: any[];
  total_rows: number;
  total_unfiltered_rows: number;
  total_pages: number;
  page: number;
  page_size: number;
}

export interface ValidationCheck {
  id: string;
  label: string;
  passed: boolean;
  status: string;
  severity: string;
}

export interface ValidationResponse {
  ready_for_analysis: boolean;
  all_checks_passed: boolean;
  summary: {
    rows: number;
    columns: number;
    missing_values: number;
    duplicate_rows: number;
  };
  checks: ValidationCheck[];
}

// ── API Helper ──────────────────────────────────────────────────────────────

async function apiFetch<T>(endpoint: string, body: any): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (netErr: any) {
    throw new Error(
      `Cannot connect to backend at ${API_BASE_URL}. Ensure the backend service is running.`
    );
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "API request failed" }));
    throw new Error(err.detail || `Request failed with status ${res.status}`);
  }
  return res.json();
}

// ── API Methods ─────────────────────────────────────────────────────────────

export async function scanDatasetQuality(filename: string): Promise<CleaningScanResponse> {
  if (!filename) {
    throw new Error("Filename is required for quality scan");
  }
  return apiFetch<CleaningScanResponse>("/api/clean/scan", { filename });
}

export async function runAutoClean(
  filename: string,
  safeOnly: boolean = false
): Promise<AutoCleanResponse> {
  if (!filename) {
    throw new Error("Filename is required for auto-clean");
  }
  return apiFetch<AutoCleanResponse>("/api/clean/auto", { filename, safe_only: safeOnly });
}

export async function applyCleaningOperation(
  filename: string,
  cleanFilename: string | null,
  operation: string,
  params: Record<string, any> = {},
  currentCode?: string
): Promise<OperationResponse> {
  if (!filename) {
    throw new Error("Filename is required for cleaning operation");
  }
  return apiFetch<OperationResponse>("/api/clean/operation", {
    filename,
    clean_filename: cleanFilename,
    operation,
    params,
    current_code: currentCode,
  });
}

export async function sendCleaningChat(
  filename: string,
  cleanFilename: string | null,
  query: string,
  history: Array<{ role: string; content: string }> = [],
  currentCode?: string
): Promise<CleanChatResponse> {
  if (!filename) {
    throw new Error("Filename is required for cleaning chat");
  }
  return apiFetch<CleanChatResponse>("/api/clean/chat", {
    filename,
    clean_filename: cleanFilename,
    query,
    history,
    current_code: currentCode,
  });
}

export async function fetchDatasetPreview(
  filename: string,
  page: number = 1,
  pageSize: number = 25,
  search: string = "",
  sortCol: string | null = null,
  sortAsc: boolean = true
): Promise<PaginatedPreviewResponse> {
  if (!filename) {
    return {
      columns: [],
      data: [],
      total_rows: 0,
      total_unfiltered_rows: 0,
      total_pages: 1,
      page: 1,
      page_size: pageSize,
    };
  }
  return apiFetch<PaginatedPreviewResponse>("/api/clean/preview", {
    filename,
    page,
    page_size: pageSize,
    search,
    sort_col: sortCol,
    sort_asc: sortAsc,
  });
}

export async function validateCleanDataset(
  filename: string,
  cleanFilename?: string | null
): Promise<ValidationResponse> {
  if (!filename) {
    return {
      ready_for_analysis: false,
      all_checks_passed: false,
      summary: { rows: 0, columns: 0, missing_values: 0, duplicate_rows: 0 },
      checks: [],
    };
  }
  return apiFetch<ValidationResponse>("/api/clean/validate", {
    filename,
    clean_filename: cleanFilename,
  });
}

export async function resetCleanDataset(
  filename: string,
  cleanFilename?: string | null
): Promise<{ status: string; clean_filename: string; message: string }> {
  if (!filename) {
    throw new Error("Filename is required for reset");
  }
  return apiFetch<{ status: string; clean_filename: string; message: string }>(
    "/api/clean/reset",
    { filename, clean_filename: cleanFilename }
  );
}

export async function exportCleaningAsset(
  filename: string,
  cleanFilename: string,
  format: "csv" | "xlsx" | "python" | "notebook" | "report",
  code?: string,
  history?: any[]
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}/api/clean/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename,
        clean_filename: cleanFilename,
        format,
        code,
        history,
      }),
    });
  } catch (netErr: any) {
    throw new Error(
      `Cannot connect to backend at ${API_BASE_URL}. Ensure the backend service is running.`
    );
  }
  if (!res.ok) throw new Error(`Export ${format} failed`);

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;

  const contentDisposition = res.headers.get("Content-Disposition");
  let downloadFilename = `cleaned_${filename}`;
  if (contentDisposition) {
    const match = contentDisposition.match(/filename="?([^"]+)"?/);
    if (match && match[1]) downloadFilename = match[1];
  }
  a.download = downloadFilename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
