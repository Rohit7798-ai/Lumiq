"use client";

import { useState, useRef, useEffect, useCallback, memo } from "react";
import { chatWithDataStream, StreamEvent, AnalysisArtifact } from "../services/api";
import InteractiveChart from "./InteractiveChart";
import SwarmAgentProgress from "./swarm/SwarmAgentProgress";
import SwarmDashboard from "./swarm/SwarmDashboard";
import ExportButton from "./ExportButton";
import {
    submitSwarmAnalysis,
    connectSwarmWebSocket,
    getSwarmResult,
    submitSwarmFeedback
} from "../services/swarmApi";
import type { SwarmWSMessage, DashboardConfig } from "../services/swarmApi";
import { Brain, Code, Sparkles, Download, Loader2, BookOpen, FileText } from "lucide-react";
import { API_BASE_URL } from "../services/constants";

interface ChatUIProps {
    filename: string;
    onArtifactGenerated?: (artifact: AnalysisArtifact) => void;
}

interface Message {
    id: string;
    role: "user" | "assistant";
    content: string | any;
    code?: string;
    elapsed?: number;
    attempts?: number;
}

type StreamPhase = "idle" | "generating" | "executing" | "retrying" | "done" | "swarm_processing";

// ── Stable unique ID generator ────────────────────────────────────────────
let _msgCounter = 0;
function genId(): string {
    return `msg-${Date.now()}-${++_msgCounter}`;
}

// ── Conversation export ────────────────────────────────────────────────────
async function triggerConversationExport(
    messages: Message[],
    filename: string,
    format: 'notebook' | 'pdf'
): Promise<void> {
    const title = filename ? `Analysis — ${filename}` : 'Analysis Export';
    const res = await fetch(`${API_BASE_URL}/api/export/conversation`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            messages: messages.map(m => ({
                role: m.role,
                content: m.content,
                code: m.code ?? '',
            })),
            filename,
            title,
            format,
        }),
    });
    if (!res.ok) throw new Error('Export failed');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = format === 'notebook' ? `${title}.ipynb` : `${title}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}

function ConversationExportButton({ messages, filename }: { messages: Message[]; filename: string }) {
    const [loadingFormat, setLoadingFormat] = useState<'notebook' | 'pdf' | null>(null);
    const [error, setError] = useState<string | null>(null);

    const hasContent = messages.some(m => m.role === 'assistant');
    if (!hasContent) return null;

    const handleExport = async (format: 'notebook' | 'pdf') => {
        setLoadingFormat(format);
        setError(null);
        try {
            await triggerConversationExport(messages, filename, format);
        } catch (e: any) {
            setError(`${format === 'notebook' ? 'Notebook' : 'PDF'} export failed`);
        } finally {
            setLoadingFormat(null);
        }
    };

    return (
        <div className="flex flex-col items-end gap-1">
            <div className="flex items-center gap-1.5">
                <button
                    onClick={() => handleExport('notebook')}
                    disabled={loadingFormat !== null}
                    title="Export full session as Jupyter Notebook (.ipynb)"
                    className="flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider border border-zinc-200 text-zinc-700 bg-white hover:bg-zinc-50 theme-dark:border-zinc-800 theme-dark:text-zinc-300 theme-dark:bg-zinc-900 theme-dark:hover:bg-zinc-800 transition-all duration-200 cursor-pointer disabled:opacity-50 shadow-sm"
                >
                    {loadingFormat === 'notebook'
                        ? <Loader2 size={10} className="animate-spin" />
                        : <BookOpen size={10} />}
                    Notebook
                </button>
                <button
                    onClick={() => handleExport('pdf')}
                    disabled={loadingFormat !== null}
                    title="Export full session as PDF (.pdf)"
                    className="flex items-center gap-1 px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider border border-zinc-200 text-zinc-700 bg-white hover:bg-zinc-50 theme-dark:border-zinc-800 theme-dark:text-zinc-300 theme-dark:bg-zinc-900 theme-dark:hover:bg-zinc-800 transition-all duration-200 cursor-pointer disabled:opacity-50 shadow-sm"
                >
                    {loadingFormat === 'pdf'
                        ? <Loader2 size={10} className="animate-spin" />
                        : <FileText size={10} />}
                    PDF
                </button>
            </div>
            {error && <span className="text-[10px] text-red-500">{error}</span>}
        </div>
    );
}

// ── Memoized message bubble to prevent unnecessary re-renders ─────────────
interface MessageBubbleProps {
    msg: Message;
    filename: string;
    onFollowUpSwarm: (question: string) => void;
    problem?: string;
}

const MessageBubble = memo(function MessageBubble({ msg, filename, onFollowUpSwarm, problem }: MessageBubbleProps) {
    const isSwarmDashboard = typeof msg.content === 'object' && msg.content !== null && msg.content.type === 'swarm_dashboard';
    
    return (
        <div className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"} ${isSwarmDashboard ? "w-full" : ""}`}>
            <div className={`rounded-xl p-4 ${
                isSwarmDashboard 
                    ? "w-full bg-white border border-zinc-200 theme-dark:bg-[#141416] theme-dark:border-zinc-800 shadow-sm text-zinc-900 theme-dark:text-zinc-100" 
                    : msg.role === "user" 
                        ? "max-w-[92%] sm:max-w-[85%] md:max-w-[80%] bg-zinc-900 text-white theme-dark:bg-white theme-dark:text-zinc-950 font-medium rounded-xl shadow-sm" 
                        : "max-w-[92%] sm:max-w-[85%] md:max-w-[80%] bg-white text-zinc-800 border border-zinc-200 rounded-xl shadow-sm theme-dark:bg-[#141416] theme-dark:text-zinc-100 theme-dark:border-zinc-800"
            }`}>
                {msg.role === "assistant" && msg.code && (
                    <div className="mb-2 bg-zinc-950 text-zinc-100 border border-zinc-850 p-3 rounded-lg text-xs font-mono overflow-x-auto max-h-40 overflow-y-auto">
                        {msg.code}
                    </div>
                )}
                <div>
                    {typeof msg.content === 'object' && msg.content !== null ? (
                        <>
                            {isSwarmDashboard ? (
                                <div className="mt-1 w-full">
                                    <div className="mb-4 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-blue-500/10 border border-blue-500/20 text-[10px] font-semibold text-blue-650 theme-dark:text-blue-400 uppercase tracking-wider">
                                        <Brain size={10} className="animate-pulse" />
                                        Swarm-Generated Dashboard
                                    </div>
                                    <SwarmDashboard
                                        config={msg.content.dashboard_config}
                                        filename={filename}
                                        onFollowUp={onFollowUpSwarm}
                                    />
                                </div>
                            ) : (
                                <>
                                    {/* Narrative insight banner */}
                                    {msg.content.narrative && (
                                        <div className="mb-3 flex items-start gap-2 bg-zinc-50 border border-zinc-200 rounded-lg px-3 py-2.5 text-xs font-normal text-zinc-700 theme-dark:bg-zinc-800/20 theme-dark:border-zinc-800 theme-dark:text-zinc-300 leading-relaxed">
                                            <span className="mt-0.5 shrink-0 text-sm">💡</span>
                                            <span>{msg.content.narrative}</span>
                                        </div>
                                    )}
                                    {msg.content.type === 'plotly_chart' && msg.content.html ? (
                                        <div className="mt-2 w-full bg-white border border-zinc-200 p-1.5 rounded-lg overflow-hidden theme-dark:bg-[#141416] theme-dark:border-zinc-800">
                                            <iframe
                                                srcDoc={msg.content.html}
                                                className="w-full h-[280px] sm:h-[360px] md:h-[420px] border-0 rounded bg-white theme-dark:bg-[#141416]"
                                                sandbox="allow-scripts allow-same-origin"
                                                title="Interactive Plotly Chart"
                                            />
                                        </div>
                                    ) : msg.content.type === 'image_chart' && msg.content.image ? (
                                        <div className="mt-2 w-full flex flex-col items-center gap-3 bg-white border border-zinc-200 p-4 rounded-lg theme-dark:bg-[#141416] theme-dark:border-zinc-800">
                                            <img
                                                src={`data:image/png;base64,${msg.content.image}`}
                                                alt="Generated Plot"
                                                className="max-w-full h-auto rounded shadow-sm hover:scale-[1.01] transition-transform duration-300 border border-zinc-100 theme-dark:border-zinc-850"
                                            />
                                        </div>
                                    ) : msg.content.type === 'chart' && msg.content.option ? (
                                        <div className="mt-2 w-full min-w-[300px]">
                                            <InteractiveChart option={msg.content.option} />
                                        </div>
                                    ) : msg.content.image ? (
                                        <div className="mt-2 w-full flex flex-col items-center gap-3 bg-white border border-zinc-200 p-4 rounded-lg theme-dark:bg-[#141416] theme-dark:border-zinc-800">
                                            <img
                                                src={`data:image/png;base64,${msg.content.image}`}
                                                alt="Generated Plot"
                                                className="max-w-full h-auto rounded shadow-sm hover:scale-[1.01] transition-transform duration-300 border border-zinc-100 theme-dark:border-zinc-850"
                                            />
                                        </div>
                                    ) : msg.content.type === 'table' && Array.isArray(msg.content.data) && msg.content.data.length > 0 ? (
                                        <div className="mt-2 overflow-x-auto max-h-72 overflow-y-auto rounded-lg border border-zinc-200 theme-dark:border-zinc-800 custom-scrollbar shadow-sm">
                                            <table className="text-[11px] w-full border-collapse font-mono">
                                                <thead className="sticky top-0 bg-zinc-50 theme-dark:bg-zinc-900 transition-colors">
                                                    <tr>
                                                        {Object.keys(msg.content.data[0]).map((col) => (
                                                            <th key={col} className="px-3 py-2 text-left text-zinc-500 theme-dark:text-zinc-400 font-bold border-b border-zinc-200 theme-dark:border-zinc-800 whitespace-nowrap uppercase tracking-wider">
                                                                {col}
                                                            </th>
                                                        ))}
                                                    </tr>
                                                </thead>
                                                <tbody className="bg-white theme-dark:bg-[#141416] transition-colors">
                                                    {msg.content.data.map((row: any, i: number) => (
                                                        <tr key={i} className={`${
                                                            i % 2 === 0 
                                                                ? 'bg-zinc-50/50 theme-dark:bg-zinc-900/20' 
                                                                : 'hover:bg-zinc-50/80 theme-dark:hover:bg-zinc-850/40'
                                                        } border-b border-zinc-150 theme-dark:border-zinc-800 transition-colors`}>
                                                            {Object.values(row).map((val: any, j: number) => (
                                                                <td key={j} className="px-3 py-2 text-zinc-700 theme-dark:text-zinc-300 whitespace-nowrap">
                                                                    {val === null || val === undefined ? <span className="text-zinc-400 italic">null</span> : String(val)}
                                                                </td>
                                                            ))}
                                                        </tr>
                                                    ))}
                                                </tbody>
                                            </table>
                                        </div>
                                    ) : msg.content.type === 'text' ? (
                                        msg.content.data !== undefined && msg.content.data !== null ? (
                                            <p className="text-xs font-semibold leading-relaxed text-zinc-800 theme-dark:text-zinc-200">{String(msg.content.data)}</p>
                                        ) : null
                                    ) : (
                                        <pre className="text-xs font-mono overflow-x-auto p-3 rounded-lg bg-zinc-950 text-zinc-100 border border-zinc-850">{JSON.stringify(msg.content.data ?? msg.content, null, 2)}</pre>
                                    )}
                                </>
                            )}
                        </>
                    ) : (
                        <p className="text-xs leading-relaxed">{msg.content}</p>
                    )}
                </div>
                {msg.elapsed !== undefined && (
                    <div className="mt-2 flex items-center gap-3 text-xs text-zinc-400 font-mono">
                        <span>⚡ {msg.elapsed}s</span>
                        {msg.attempts && msg.attempts > 1 && (
                            <span className="text-amber-500">🔄 {msg.attempts} attempts</span>
                        )}
                    </div>
                )}
                {msg.role === 'assistant' && msg.code && (
                    <div className="mt-3 pt-3 border-t border-zinc-200 theme-dark:border-zinc-800">
                        <ExportButton
                            problem={problem ?? 'Data Analysis Exercise'}
                            userCode={msg.code}
                            solution={typeof msg.content === 'string' ? msg.content : JSON.stringify(msg.content ?? '')}
                            title={filename ? `Analysis — ${filename}` : 'Data Analysis Export'}
                        />
                    </div>
                )}
            </div>
        </div>
    );
});

export default function ChatUI({ filename, onArtifactGenerated }: ChatUIProps) {
    const [query, setQuery] = useState("");
    const [messages, setMessages] = useState<Message[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [streamPhase, setStreamPhase] = useState<StreamPhase>("idle");
    const [streamCode, setStreamCode] = useState("");
    const [retryMsg, setRetryMsg] = useState("");
    
    // Mode toggling: "standard" (code execution) or "swarm" (agent team)
    const [analysisMode, setAnalysisMode] = useState<"standard" | "swarm">("standard");
    
    // Agent swarm state
    const [swarmJobId, setSwarmJobId] = useState<string | null>(null);
    const [swarmWsMessages, setSwarmWsMessages] = useState<SwarmWSMessage[]>([]);
    const [swarmProgress, setSwarmProgress] = useState(0);
    const [swarmStatus, setSwarmStatus] = useState<"queued" | "running" | "completed" | "failed">("queued");
    
    const scrollRef = useRef<HTMLDivElement>(null);
    const pollIntervalRef = useRef<any>(null);

    // ── Token buffering: prevent per-token re-renders ──────────────────
    const tokenBufferRef = useRef<string>("");
    const rafPendingRef = useRef<number | null>(null);

    // ── AbortController for stream/WS cancellation ───────────────────
    const abortControllerRef = useRef<any>(null);

    // Auto-scroll to bottom on new messages
    useEffect(() => {
        if (scrollRef.current) {
            scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
    }, [messages, streamPhase, swarmWsMessages]);

    // Cleanup on unmount
    useEffect(() => {
        return () => {
            if (abortControllerRef.current) {
                abortControllerRef.current.abort();
            }
            if (rafPendingRef.current !== null) {
                cancelAnimationFrame(rafPendingRef.current);
            }
            if (pollIntervalRef.current) {
                clearInterval(pollIntervalRef.current);
            }
        };
    }, []);

    // ── Batched token flush via requestAnimationFrame ─────────────────
    const scheduleTokenFlush = useCallback(() => {
        if (rafPendingRef.current !== null) return;
        rafPendingRef.current = requestAnimationFrame(() => {
            rafPendingRef.current = null;
            const buffered = tokenBufferRef.current;
            if (buffered) {
                tokenBufferRef.current = "";
                setStreamCode((prev) => prev + buffered);
            }
        });
    }, []);

    const handleSend = async (overrideQuery?: string) => {
        const queryToSend = overrideQuery || query;
        if (!queryToSend.trim() || isLoading) return;

        const userMsg: Message = { id: genId(), role: "user", content: queryToSend };
        setMessages((prev) => [...prev, userMsg]);
        setQuery("");
        setIsLoading(true);
        setRetryMsg("");

        if (analysisMode === "standard") {
            setStreamPhase("generating");
            setStreamCode("");
            tokenBufferRef.current = "";

            const abortController = new AbortController();
            abortControllerRef.current = abortController;

            try {
                const finalEvent = await chatWithDataStream(
                    queryToSend,
                    filename,
                    (event: StreamEvent) => {
                        setStreamPhase(event.phase);
                        if (event.phase === "generating" && event.token) {
                            tokenBufferRef.current += event.token;
                            scheduleTokenFlush();
                        }
                        if (event.phase === "retrying" && event.message) {
                            setRetryMsg(event.message);
                        }
                    },
                    abortController.signal
                );

                if (rafPendingRef.current !== null) {
                    cancelAnimationFrame(rafPendingRef.current);
                    rafPendingRef.current = null;
                }

                const assistantMsg: Message = {
                    id: genId(),
                    role: "assistant",
                    content: finalEvent.result,
                    code: finalEvent.generated_code,
                    elapsed: finalEvent.elapsed_seconds,
                    attempts: finalEvent.attempts,
                };

                setMessages((prev) => [...prev, assistantMsg]);

                if (onArtifactGenerated && finalEvent.result) {
                    const res = finalEvent.result;
                    const artType = res.type || finalEvent.type || "text";
                    const artifact: AnalysisArtifact = {
                        id: `chat-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
                        type: artType as AnalysisArtifact["type"],
                        title: res.title || queryToSend.slice(0, 60),
                        narrative: res.narrative || "",
                        query: queryToSend,
                        timestamp: Date.now(),
                        data: res.data,
                        option: res.option,
                        html: res.html,
                        image: res.image,
                    };
                    onArtifactGenerated(artifact);
                }
            } catch (error: any) {
                if (error.name === "AbortError") return;

                const errMsg: Message = {
                    id: genId(),
                    role: "assistant",
                    content: "Error: " + error.message,
                };
                setMessages((prev) => [...prev, errMsg]);
            } finally {
                setIsLoading(false);
                setStreamPhase("idle");
                setStreamCode("");
                setRetryMsg("");
                tokenBufferRef.current = "";
                abortControllerRef.current = null;
            }
        } else {
            // ── AGENT SWARM MODE ──────────────────────────────────────────
            setStreamPhase("swarm_processing");
            setSwarmWsMessages([]);
            setSwarmProgress(0);
            setSwarmStatus("queued");

            try {
                let response;
                if (swarmJobId) {
                    // Feedback follow-up flow
                    response = await submitSwarmFeedback(swarmJobId, queryToSend);
                } else {
                    // New Swarm Analysis flow
                    response = await submitSwarmAnalysis({
                        query: queryToSend,
                        filename,
                        options: { dashboard_style: "grid", theme: "dark" },
                    });
                }

                setSwarmJobId(response.job_id);

                // Setup WS connection
                const cleanup = connectSwarmWebSocket(
                    response.job_id,
                    (msg) => {
                        setSwarmWsMessages((prev) => [...prev, msg]);
                        setSwarmProgress(msg.progress);

                        if (msg.status === "running") {
                            setSwarmStatus("running");
                        } else if (msg.status === "completed") {
                            setSwarmStatus("completed");
                            getSwarmResult(response.job_id)
                                .then((result) => {
                                    if (result.dashboard_config) {
                                        const assistantMsg: Message = {
                                            id: genId(),
                                            role: "assistant",
                                            content: {
                                                type: "swarm_dashboard",
                                                dashboard_config: result.dashboard_config
                                            }
                                        };
                                        setMessages((prev) => [...prev, assistantMsg]);
                                        
                                        if (onArtifactGenerated) {
                                            const artifact: AnalysisArtifact = {
                                                id: `swarm-${Date.now()}-${response.job_id}`,
                                                type: "text",
                                                title: result.dashboard_config.header.title || "Swarm Dashboard",
                                                narrative: result.dashboard_config.narrative_summary || "",
                                                query: queryToSend,
                                                timestamp: Date.now(),
                                                data: result.dashboard_config
                                            };
                                            onArtifactGenerated(artifact);
                                        }
                                    }
                                    setIsLoading(false);
                                    setStreamPhase("idle");
                                })
                                .catch((err) => {
                                    const errMsg: Message = {
                                        id: genId(),
                                        role: "assistant",
                                        content: "Error retrieving swarm results: " + err.message,
                                    };
                                    setMessages((prev) => [...prev, errMsg]);
                                    setIsLoading(false);
                                    setStreamPhase("idle");
                                });
                        } else if (msg.status === "failed") {
                            setSwarmStatus("failed");
                            const errMsg: Message = {
                                id: genId(),
                                role: "assistant",
                                content: "Swarm Pipeline Failed: " + (msg.message || "Unknown error"),
                            };
                            setMessages((prev) => [...prev, errMsg]);
                            setIsLoading(false);
                            setStreamPhase("idle");
                        }
                    },
                    () => {
                        // WS Close fallback polling
                        if (swarmStatus !== "completed" && swarmStatus !== "failed") {
                            setTimeout(async () => {
                                try {
                                    const result = await getSwarmResult(response.job_id);
                                    if (result.status === "completed" && result.dashboard_config) {
                                        const assistantMsg: Message = {
                                            id: genId(),
                                            role: "assistant",
                                            content: {
                                                type: "swarm_dashboard",
                                                dashboard_config: result.dashboard_config
                                            }
                                        };
                                        setMessages((prev) => [...prev, assistantMsg]);
                                        setSwarmStatus("completed");
                                        setIsLoading(false);
                                        setStreamPhase("idle");
                                    }
                                } catch {
                                    /* ignore */
                                }
                            }, 2000);
                        }
                    },
                    () => {
                        // WS Error fallback polling
                        pollIntervalRef.current = setInterval(async () => {
                            try {
                                const result = await getSwarmResult(response.job_id);
                                if (result.status === "completed" && result.dashboard_config) {
                                    const assistantMsg: Message = {
                                        id: genId(),
                                        role: "assistant",
                                        content: {
                                            type: "swarm_dashboard",
                                            dashboard_config: result.dashboard_config
                                        }
                                    };
                                    setMessages((prev) => [...prev, assistantMsg]);
                                    setSwarmStatus("completed");
                                    setIsLoading(false);
                                    setStreamPhase("idle");
                                    clearInterval(pollIntervalRef.current);
                                } else if (result.error) {
                                    const errMsg: Message = {
                                        id: genId(),
                                        role: "assistant",
                                        content: "Swarm Pipeline Failed: " + result.error,
                                    };
                                    setMessages((prev) => [...prev, errMsg]);
                                    setSwarmStatus("failed");
                                    setIsLoading(false);
                                    setStreamPhase("idle");
                                    clearInterval(pollIntervalRef.current);
                                }
                            } catch {
                                /* ignore */
                            }
                        }, 3000);
                        setTimeout(() => clearInterval(pollIntervalRef.current), 300000);
                    }
                );

                abortControllerRef.current = {
                    abort: () => {
                        cleanup();
                        if (pollIntervalRef.current) clearInterval(pollIntervalRef.current);
                        setIsLoading(false);
                        setStreamPhase("idle");
                    }
                };

            } catch (err: any) {
                const errMsg: Message = {
                    id: genId(),
                    role: "assistant",
                    content: "Error submitting swarm analysis: " + err.message,
                };
                setMessages((prev) => [...prev, errMsg]);
                setIsLoading(false);
                setStreamPhase("idle");
            }
        }
    };

    const handleCancel = () => {
        if (abortControllerRef.current) {
            abortControllerRef.current.abort();
        }
    };

    const phaseLabel: Record<StreamPhase, string> = {
        idle: "",
        generating: "✨ Generating code…",
        executing: "⚙️ Executing code…",
        retrying: `🔄 ${retryMsg || "Fixing errors…"}`,
        done: "✅ Done",
        swarm_processing: "🤖 Swarm Agents collaborating..."
    };

    return (
        <div className="mt-0 bg-white border border-zinc-200 shadow-sm rounded-xl h-full flex flex-col overflow-hidden theme-dark:bg-[#141416] theme-dark:border-zinc-800">
            {/* ── Mode selector header ────────────────────────────────────────── */}
            <div className="flex items-center justify-between px-5 py-3 border-b border-zinc-200 bg-zinc-50 theme-dark:border-zinc-800 theme-dark:bg-[#141416]">
                <div className="flex items-center gap-2">
                    <Sparkles className="text-blue-600 theme-dark:text-blue-400 w-4 h-4 animate-pulse" />
                    <span className="text-xs font-semibold text-zinc-800 theme-dark:text-white uppercase tracking-wider font-display">
                        AI Analyst Chat
                    </span>
                    {!isLoading && <ConversationExportButton messages={messages} filename={filename} />}
                </div>
                <div className="flex bg-zinc-100 rounded-full p-0.5 border border-zinc-200 theme-dark:bg-zinc-950 theme-dark:border-zinc-850">
                    <button
                        onClick={() => setAnalysisMode("standard")}
                        disabled={isLoading}
                        className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider transition-all duration-300 cursor-pointer disabled:opacity-50 ${
                            analysisMode === "standard"
                                ? "bg-zinc-900 text-white theme-dark:bg-zinc-100 theme-dark:text-zinc-900"
                                : "text-zinc-500 hover:text-zinc-900 theme-dark:text-zinc-400 theme-dark:hover:text-zinc-250"
                        }`}
                    >
                        <Code size={11} />
                        <span>Code Interpreter</span>
                    </button>
                    <button
                        onClick={() => setAnalysisMode("swarm")}
                        disabled={isLoading}
                        className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider transition-all duration-300 cursor-pointer disabled:opacity-50 ${
                            analysisMode === "swarm"
                                ? "bg-blue-600 text-white theme-dark:bg-blue-500 shadow-sm"
                                : "text-zinc-500 hover:text-blue-600 theme-dark:text-zinc-400 theme-dark:hover:text-blue-400"
                        }`}
                    >
                        <Brain size={11} />
                        <span>Agent Swarm</span>
                    </button>
                </div>
            </div>

            {/* ── Messages area ─────────────────────────────────────────────── */}
            <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar">
                {messages.length === 0 && !isLoading ? (
                    <div className="text-zinc-400 text-center mt-20 flex flex-col items-center gap-3">
                        <div className="w-12 h-12 rounded-full bg-zinc-50 border border-zinc-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 flex items-center justify-center text-zinc-450 theme-dark:text-zinc-300">
                            {analysisMode === "swarm" ? <Brain size={20} className="text-blue-600 theme-dark:text-blue-400" /> : <Code size={20} />}
                        </div>
                        <div>
                            <p className="text-sm font-bold text-zinc-800 theme-dark:text-zinc-200">
                                {analysisMode === "swarm" ? "Agent Swarm Mode Active" : "Code Interpreter Mode Active"}
                            </p>
                            <p className="text-xs text-zinc-500 theme-dark:text-zinc-400 leading-relaxed max-w-[280px] mx-auto mt-1 font-medium">
                                {analysisMode === "swarm"
                                    ? "Describe your query. Six collaborative agents will parse, clean, analyze, visualize, and build a full dashboard for you."
                                    : "Ask a question about your data! The analyst will generate and execute Python code to fetch you the answers."
                                }
                            </p>
                        </div>
                    </div>
                ) : (
                    messages.map((msg, idx) => (
                        <MessageBubble
                            key={msg.id}
                            msg={msg}
                            filename={filename}
                            onFollowUpSwarm={handleSend}
                            problem={[...messages.slice(0, idx)].reverse().find(m => m.role === 'user')?.content as string | undefined}
                        />
                    ))
                )}

                {/* ── Live streaming indicator ──────────────────────── */}
                {isLoading && (
                    <div className="flex justify-start w-full">
                        {analysisMode === "swarm" ? (
                            <div className="w-full p-4 bg-zinc-50 border border-zinc-200 rounded-lg space-y-4 shadow-sm theme-dark:bg-[#141416] theme-dark:border-zinc-800">
                                <div className="flex items-center gap-2 text-blue-600 theme-dark:text-blue-400">
                                    <span className="relative flex h-2 w-2">
                                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75"></span>
                                        <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-500"></span>
                                    </span>
                                    <span className="text-xs font-bold uppercase tracking-wider">
                                        Agent Swarm Collaborating...
                                    </span>
                                </div>
                                <SwarmAgentProgress
                                    messages={swarmWsMessages}
                                    progress={swarmProgress}
                                    status={swarmStatus}
                                />
                            </div>
                        ) : (
                            <div className="max-w-[80%] rounded-lg p-4 bg-zinc-50 border border-zinc-200 text-zinc-850 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-zinc-200 space-y-2 shadow-sm">
                                <div className="flex items-center gap-2">
                                    <span className="relative flex h-2 w-2">
                                        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-600 theme-dark:bg-blue-400 opacity-75"></span>
                                        <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-650 theme-dark:bg-blue-400"></span>
                                    </span>
                                    <span className="text-xs font-bold uppercase tracking-wider text-blue-605 theme-dark:text-blue-400">
                                        {phaseLabel[streamPhase]}
                                    </span>
                                </div>

                                {streamPhase === "generating" && streamCode && (
                                    <div className="bg-zinc-950 border border-zinc-850 p-3 rounded-lg text-xs text-zinc-100 font-mono overflow-x-auto max-h-32 overflow-y-auto custom-scrollbar">
                                        {streamCode}
                                        <span className="animate-pulse">▊</span>
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                )}
            </div>

            {/* ── Query Input ────────────────────────────────────────────────── */}
            <div className="p-4 border-t border-zinc-200 bg-zinc-50 theme-dark:border-zinc-800 theme-dark:bg-[#141416] flex gap-2">
                <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && !isLoading && handleSend()}
                    placeholder={
                        analysisMode === "swarm"
                            ? "Describe a complex analysis goal (e.g. Sales analysis and trends)..."
                            : "Ask a question about your data (e.g. average revenue)..."
                    }
                    disabled={isLoading}
                    className="flex-1 bg-white border border-zinc-200 rounded-lg px-4 py-3 text-zinc-800 placeholder-zinc-400 focus:outline-none focus:ring-2 focus:ring-blue-600/25 dark:focus:ring-blue-400/25 disabled:opacity-60 text-xs font-medium theme-dark:bg-zinc-800/50 theme-dark:text-white theme-dark:border-zinc-800"
                />
                {isLoading ? (
                    <button
                        onClick={handleCancel}
                        className="bg-red-50 hover:bg-red-100 text-red-650 border border-red-200 px-5 py-2 rounded-lg font-semibold transition cursor-pointer active:scale-95 text-xs theme-dark:bg-red-950/20 theme-dark:border-red-900/40"
                    >
                        Cancel
                    </button>
                ) : (
                    <button
                        onClick={() => handleSend()}
                        disabled={!query.trim()}
                        className={`px-6 py-2 rounded-lg font-semibold disabled:opacity-30 transition cursor-pointer active:scale-95 text-xs ${
                            analysisMode === "swarm"
                                ? "bg-blue-600 hover:bg-blue-700 text-white shadow-sm"
                                : "bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 shadow-sm"
                        }`}
                    >
                        Send
                    </button>
                )}
            </div>
        </div>
    );
}
