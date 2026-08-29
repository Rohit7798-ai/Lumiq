import { API_BASE_URL } from "./constants";

// ── SSE stream timeout ────────────────────────────────────────────────────
const SSE_TIMEOUT_MS = 120_000; // 2 minutes max per stream

export const uploadCSV = (file: File, onProgress?: (percent: number) => void): Promise<any> => {
    return new Promise((resolve, reject) => {
        const formData = new FormData();
        formData.append("file", file);

        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${API_BASE_URL}/upload`);

        if (onProgress && xhr.upload) {
            xhr.upload.addEventListener("progress", (event) => {
                if (event.lengthComputable) {
                    const percentComplete = Math.round((event.loaded / event.total) * 100);
                    onProgress(percentComplete);
                }
            });
        }

        xhr.onload = () => {
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    resolve(JSON.parse(xhr.responseText));
                } catch (e) {
                    reject(new Error("Failed to parse response"));
                }
            } else {
                let detail = "Failed to upload file";
                try {
                    const body = JSON.parse(xhr.responseText);
                    detail = body.detail || detail;
                } catch {}
                reject(new Error(detail));
            }
        };

        xhr.onerror = () => {
            reject(new Error("Network error during upload"));
        };

        xhr.send(formData);
    });
};

export const loadSampleCSV = async (filename: string = "Sales_Q4.csv"): Promise<any> => {
    const res = await fetch(`${API_BASE_URL}/upload/sample/${encodeURIComponent(filename)}`, {
        method: "POST",
    });
    if (!res.ok) {
        throw new Error("Failed to load sample dataset");
    }
    return await res.json();
};

// ── Streaming chat (SSE) ────────────────────────────────────────────────


export interface StreamEvent {
    phase: "generating" | "executing" | "retrying" | "done";
    message?: string;
    token?: string;
    error?: string;
    // present only in "done" phase
    query?: string;
    generated_code?: string;
    result?: any;
    type?: string;
    attempts?: number;
    elapsed_seconds?: number;
}

/**
 * Streams the /chat/stream SSE endpoint and calls `onEvent` for every
 * server-sent event. Returns the final "done" event.
 *
 * @param signal - Optional AbortSignal to cancel the stream mid-flight.
 */
export const chatWithDataStream = async (
    query: string,
    filename: string,
    onEvent: (event: StreamEvent) => void,
    signal?: AbortSignal
): Promise<StreamEvent> => {
    // Create an internal timeout abort that merges with the caller's signal
    const timeoutController = new AbortController();
    const timeoutId = setTimeout(() => timeoutController.abort(), SSE_TIMEOUT_MS);

    // Combine external signal + timeout signal
    const combinedSignal = signal
        ? AbortSignal.any
            ? AbortSignal.any([signal, timeoutController.signal])
            : timeoutController.signal   // fallback: just use timeout
        : timeoutController.signal;

    try {
        const response = await fetch(`${API_BASE_URL}/chat/stream`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query, filename }),
            signal: combinedSignal,
        });

        if (!response.ok) {
            let detail = "Failed to get answer";
            try {
                const body = await response.json();
                detail = body.detail || detail;
            } catch {}
            throw new Error(detail);
        }

        const reader = response.body!.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let finalEvent: StreamEvent | null = null;

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });

            // Parse SSE lines
            const lines = buffer.split("\n");
            buffer = lines.pop() || ""; // keep incomplete line in buffer

            for (const line of lines) {
                if (line.startsWith("data: ")) {
                    try {
                        const event: StreamEvent = JSON.parse(line.slice(6));
                        onEvent(event);
                        if (event.phase === "done") {
                            finalEvent = event;
                        }
                    } catch {
                        // ignore malformed JSON
                    }
                }
            }
        }

        if (!finalEvent) {
            throw new Error("Stream ended without a final result");
        }

        return finalEvent;
    } finally {
        clearTimeout(timeoutId);
    }
};

// ── Fallback non-streaming chat ─────────────────────────────────────────

export const chatWithData = async (query: string, filename: string) => {
    const response = await fetch(`${API_BASE_URL}/chat`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ query, filename }),
    });

    if (!response.ok) {
        throw new Error("Failed to get answer");
    }

    return response.json();
};

export const getAutoCharts = async (filename: string) => {
    const response = await fetch(`${API_BASE_URL}/auto-charts`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ filename }),
    });

    if (!response.ok) {
        throw new Error("Failed to generate auto charts");
    }

    return response.json();
};

export interface DashboardFilters {
    category: string;
    region: string;
    startDate: string;
    endDate: string;
    selectedMetric: string;
}

export interface DashboardState {
    filters: DashboardFilters;
    kpis: Record<string, any>;
    mappings: Record<string, any>;
}

export interface DashboardStreamEvent {
    phase: "generating" | "executing" | "retrying" | "done";
    message?: string;
    token?: string;
    error?: string;
    query?: string;
    generated_code?: string;
    result?: {
        type: string;
        narrative: string;
        data?: any;
        action?: {
            type: "set_filter";
            filters: Partial<DashboardFilters>;
        } | null;
        suggested_questions?: string[];
    };
    type?: string;
    attempts?: number;
    elapsed_seconds?: number;
}

/**
 * Streams the /dashboard-chat/stream SSE endpoint.
 *
 * @param signal - Optional AbortSignal to cancel the stream mid-flight.
 */
export const chatWithDashboardStream = async (
    query: string,
    filename: string,
    history: any[],
    dashboardState: DashboardState,
    onEvent: (event: DashboardStreamEvent) => void,
    signal?: AbortSignal
): Promise<DashboardStreamEvent> => {
    const timeoutController = new AbortController();
    const timeoutId = setTimeout(() => timeoutController.abort(), SSE_TIMEOUT_MS);

    const combinedSignal = signal
        ? AbortSignal.any
            ? AbortSignal.any([signal, timeoutController.signal])
            : timeoutController.signal
        : timeoutController.signal;

    try {
        const response = await fetch(`${API_BASE_URL}/dashboard-chat/stream`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ query, filename, history, dashboard_state: dashboardState }),
            signal: combinedSignal,
        });

        if (!response.ok) {
            let detail = "Failed to get dashboard chat response";
            try {
                const body = await response.json();
                detail = body.detail || detail;
            } catch {}
            throw new Error(detail);
        }

        const reader = response.body!.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let finalEvent: DashboardStreamEvent | null = null;

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });

            const lines = buffer.split("\n");
            buffer = lines.pop() || "";

            for (const line of lines) {
                if (line.startsWith("data: ")) {
                    try {
                        const event: DashboardStreamEvent = JSON.parse(line.slice(6));
                        onEvent(event);
                        if (event.phase === "done") {
                            finalEvent = event;
                        }
                    } catch {
                        // ignore malformed JSON
                    }
                }
            }
        }

        if (!finalEvent) {
            throw new Error("Stream ended without a final result");
        }

        return finalEvent;
    } finally {
        clearTimeout(timeoutId);
    }
};

// ── Analysis Artifact types ─────────────────────────────────────────────

export interface AnalysisArtifact {
    id: string;
    type: "text" | "table" | "chart" | "plotly_chart" | "image_chart";
    title: string;
    narrative: string;
    query: string;
    timestamp: number;
    data?: any;
    option?: any;
    html?: string;
    image?: string;
}

// ── Analysis Dashboard generation ───────────────────────────────────────

export const generateAnalysisDashboard = async (
    filename: string,
    artifacts: AnalysisArtifact[]
) => {
    const response = await fetch(`${API_BASE_URL}/analysis-dashboard`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
        },
        body: JSON.stringify({ filename, artifacts }),
    });

    if (!response.ok) {
        let detail = "Failed to generate analysis dashboard";
        try {
            const body = await response.json();
            detail = body.detail || detail;
        } catch {}
        throw new Error(detail);
    }

    return response.json();
};
