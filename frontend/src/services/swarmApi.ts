/**
 * swarmApi.ts — API client for the Multi-Agent Data Analyst Swarm
 *
 * Provides:
 *   - submitSwarmAnalysis()  → POST /api/swarm/analyze
 *   - getSwarmStatus()       → GET  /api/swarm/status/{job_id}
 *   - getSwarmResult()       → GET  /api/swarm/result/{job_id}
 *   - submitSwarmFeedback()  → POST /api/swarm/feedback
 *   - connectSwarmWebSocket() → WS  /ws/swarm/{job_id}
 */

import { API_BASE_URL, WS_BASE_URL } from "./constants";

// ═══════════════════════════════════════════════════════════════════════
// Types
// ═══════════════════════════════════════════════════════════════════════

export interface SwarmAnalyzeOptions {
  dashboard_style: "grid" | "story" | "kpi-focused";
  theme: "light" | "dark";
}

export interface SwarmAnalyzeRequest {
  query: string;
  filename: string;
  options?: SwarmAnalyzeOptions;
}

export interface SwarmAnalyzeResponse {
  job_id: string;
  status: string;
}

export interface SwarmLogEntry {
  timestamp: number;
  agent: string;
  action: string;
  message: string;
  progress: number;
}

export interface SwarmStatusResponse {
  status: "queued" | "running" | "completed" | "failed";
  current_agent: string;
  progress: number;
  logs: SwarmLogEntry[];
}

export interface KPIMetric {
  label: string;
  value: number | string;
  change_pct?: number | null;
  trend?: "up" | "down" | "flat" | null;
  comparison?: string | null;
  sparkline_data: number[];
  format: "number" | "currency" | "percent";
}

export interface InsightItem {
  text: string;
  category: string;
  importance: "high" | "medium" | "low";
}

export interface ChartSpec {
  chart_id: string;
  chart_type: string;
  title: string;
  plotly_json: Record<string, unknown>;
  insight_annotation: string;
  width: number;
  height: number;
}

export interface DashboardHeader {
  title: string;
  subtitle: string;
  date_generated: string;
  data_source: string;
}

export interface FilterConfig {
  date_range_enabled: boolean;
  date_presets: string[];
  category_options: string[];
  region_options: string[];
  additional_filters: Record<string, unknown>[];
}

export interface DashboardConfig {
  header: DashboardHeader;
  kpi_cards: KPIMetric[];
  charts: ChartSpec[];
  filters: FilterConfig;
  narrative_summary: string;
  insights: InsightItem[];
  layout: "grid" | "story" | "kpi-focused";
  theme: "dark" | "light";
}

export interface SwarmResultResponse {
  status: string;
  dashboard_config: DashboardConfig;
  charts: ChartSpec[];
  insights: InsightItem[];
  error?: string;
}

export interface SwarmWSMessage {
  agent: string;
  action: string;
  message: string;
  progress: number;
  status: string;
}

// ═══════════════════════════════════════════════════════════════════════
// API Functions
// ═══════════════════════════════════════════════════════════════════════

/**
 * Submit a new swarm analysis job.
 */
export const submitSwarmAnalysis = async (
  request: SwarmAnalyzeRequest,
): Promise<SwarmAnalyzeResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/swarm/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query: request.query,
      filename: request.filename,
      options: request.options || { dashboard_style: "grid", theme: "dark" },
    }),
  });

  if (!response.ok) {
    let detail = "Failed to submit analysis";
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      /* ignore parse error */
    }
    throw new Error(detail);
  }

  return response.json();
};

/**
 * Poll the status of a swarm job.
 */
export const getSwarmStatus = async (
  jobId: string,
): Promise<SwarmStatusResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/swarm/status/${jobId}`);

  if (!response.ok) {
    throw new Error("Failed to get job status");
  }

  return response.json();
};

/**
 * Get the final result of a completed swarm job.
 */
export const getSwarmResult = async (
  jobId: string,
): Promise<SwarmResultResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/swarm/result/${jobId}`);

  if (response.status === 202) {
    return {
      status: "running",
      dashboard_config: {} as DashboardConfig,
      charts: [],
      insights: [],
    };
  }

  if (!response.ok) {
    const body = await response
      .json()
      .catch(() => ({ error: "Unknown error" }));
    throw new Error(body.error || "Failed to get results");
  }

  return response.json();
};

/**
 * Submit feedback on a completed job to trigger a follow-up analysis.
 */
export const submitSwarmFeedback = async (
  jobId: string,
  feedback: string,
): Promise<SwarmAnalyzeResponse> => {
  const response = await fetch(`${API_BASE_URL}/api/swarm/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ job_id: jobId, feedback }),
  });

  if (!response.ok) {
    throw new Error("Failed to submit feedback");
  }

  return response.json();
};

/**
 * Connect to the WebSocket for real-time swarm progress updates.
 *
 * @returns cleanup function to close the connection
 */
export const connectSwarmWebSocket = (
  jobId: string,
  onMessage: (msg: SwarmWSMessage) => void,
  onClose?: () => void,
  onError?: (error: Event) => void,
): (() => void) => {
  const ws = new WebSocket(`${WS_BASE_URL}/ws/swarm/${jobId}`);

  ws.onmessage = (event) => {
    try {
      const data: SwarmWSMessage = JSON.parse(event.data);
      // Skip heartbeat pings
      if (data.action !== "heartbeat") {
        onMessage(data);
      }
    } catch {
      /* ignore malformed messages */
    }
  };

  ws.onclose = () => {
    onClose?.();
  };

  ws.onerror = (error) => {
    onError?.(error);
  };

  // Return cleanup function
  return () => {
    if (
      ws.readyState === WebSocket.OPEN ||
      ws.readyState === WebSocket.CONNECTING
    ) {
      ws.close();
    }
  };
};
