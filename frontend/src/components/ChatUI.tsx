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
import ExportModal from "./ExportModal";
import {
  Brain,
  Code,
  Download,
  Loader2,
  BookOpen,
  FileText,
  Maximize2,
  Minimize2,
  Terminal,
  Copy,
  Check,
  Edit3,
  Eye,
  Sparkles,
  LayoutDashboard,
  ArrowUp,
  MoreHorizontal,
  ChevronDown,
  Info,
  Layers,
  Database,
  Sliders,
  CheckCircle2,
  Undo2,
  Plus,
  HelpCircle,
  BarChart2,
  PieChart,
  LineChart,
  Table as TableIcon
} from "lucide-react";
import { API_BASE_URL } from "../services/constants";

export interface ChatUIProps {
  filename: string;
  previewData?: any;
  onArtifactGenerated?: (artifact: AnalysisArtifact) => void;
  chatWidthPct?: number;
  onSetChatWidthPct?: (width: number) => void;
  isFullChatMode?: boolean;
  onToggleFullChatMode?: () => void;
  artifactCount?: number;
  onToggleDashboardPanel?: () => void;
  isDashboardPanelOpen?: boolean;
  onRemoveArtifact?: (id: string) => void;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string | any;
  code?: string;
  elapsed?: number;
  attempts?: number;
  artifactId?: string;
  isAddedToDashboard?: boolean;
}

export type StreamPhase = "idle" | "generating" | "executing" | "retrying" | "done" | "swarm_processing";

// ── Stable unique ID generator ────────────────────────────────────────────
let _msgCounter = 0;
function genId(): string {
  return `msg-${Date.now()}-${++_msgCounter}`;
}

// ── Helper to clean narrative numbers ──────────────────────────────────────
function formatNarrative(text?: string): string {
  if (!text) return "";
  return text.replace(/\b\d+\.\d{3,}\b/g, (match) => {
    const num = parseFloat(match);
    if (isNaN(num)) return match;
    const formatted = num.toFixed(2);
    return formatted.replace(/\.?0+$/, "");
  });
}

// ── Helper to format clean artifact titles ─────────────────────────────────
function cleanArtifactTitle(rawTitle: string, query: string, type: string): string {
  if (rawTitle && rawTitle.length > 3 && rawTitle.length < 50 && !rawTitle.toLowerCase().startsWith("which") && !rawTitle.toLowerCase().startsWith("what")) {
    return rawTitle;
  }
  const q = query.trim().replace(/[?.,!]+$/, "");
  if (/missing/i.test(q)) return "Missing Value Summary";
  if (/top\s+(\d+|\w+)/i.test(q)) return q.charAt(0).toUpperCase() + q.slice(1);
  if (/trend|year|date|month|time/i.test(q)) return "Trend Over Time";
  if (/distribut|histogram/i.test(q)) return "Distribution Analysis";
  if (/vs|compare|comparison/i.test(q)) return "Comparative Breakdown";
  if (/correlat|heatmap/i.test(q)) return "Correlation Matrix";
  return q.slice(0, 45) || `${type.toUpperCase()} Analysis`;
}

// ── Memoized Message Item ──────────────────────────────────────────────────
interface MessageItemProps {
  msg: Message;
  filename: string;
  onFollowUp: (question: string) => void;
  onAddToDashboard: (msg: Message) => void;
  onUndoAddToDashboard?: (artifactId: string) => void;
  defaultShowCode?: boolean;
}

const MessageItem = memo(function MessageItem({
  msg,
  filename,
  onFollowUp,
  onAddToDashboard,
  onUndoAddToDashboard,
  defaultShowCode = false,
}: MessageItemProps) {
  const isSwarmDashboard = typeof msg.content === 'object' && msg.content !== null && msg.content.type === 'swarm_dashboard';
  const [showCode, setShowCode] = useState<boolean>(defaultShowCode);
  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [codeContent, setCodeContent] = useState<string>(msg.code || "");
  const [copied, setCopied] = useState<boolean>(false);
  const [isAdded, setIsAdded] = useState<boolean>(Boolean(msg.isAddedToDashboard));

  useEffect(() => {
    setShowCode(defaultShowCode);
  }, [defaultShowCode]);

  useEffect(() => {
    setCodeContent(msg.code || "");
  }, [msg.code]);

  const handleCopyCode = async () => {
    if (!codeContent) return;
    try {
      await navigator.clipboard.writeText(codeContent);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // fallback
    }
  };

  const handleAddClick = () => {
    onAddToDashboard(msg);
    setIsAdded(true);
  };

  if (msg.role === "user") {
    return (
      <div className="flex justify-end w-full group animate-in fade-in slide-in-from-bottom-2 duration-200">
        <div className="max-w-[85%] sm:max-w-[70%] bg-[#222521] text-[#e3e3dd] border border-[#3d4239] rounded-2xl px-4 py-2.5 shadow-sm text-xs font-medium leading-relaxed select-text">
          {typeof msg.content === "string" ? msg.content : JSON.stringify(msg.content)}
        </div>
      </div>
    );
  }

  // Assistant Message
  return (
    <div className="flex flex-col gap-2.5 w-full animate-in fade-in slide-in-from-bottom-2 duration-200">
      {/* Header identity */}
      <div className="flex items-center justify-between text-[11px] text-[#8d9287]">
        <div className="flex items-center gap-1.5 font-medium">
          <div className="w-5 h-5 rounded-full bg-[#292a27] border border-[#43483f] flex items-center justify-center text-[#9fbf8f]">
            <Sparkles size={11} />
          </div>
          <span className="text-[#badba9] font-semibold">AI Analyst</span>
          {msg.elapsed !== undefined && (
            <span className="text-[10px] text-[#8d9287] font-mono ml-1.5">
              • {msg.elapsed.toFixed(1)}s
            </span>
          )}
        </div>

        {msg.code && (
          <button
            onClick={() => setShowCode(!showCode)}
            className={`flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-mono transition cursor-pointer border ${
              showCode
                ? "bg-[#9fbf8f]/20 text-[#badba9] border-[#9fbf8f]/40"
                : "bg-[#181a17] text-[#8d9287] border-[#383c34] hover:text-[#e3e3dd] hover:border-[#43483f]"
            }`}
          >
            <Terminal size={10} />
            <span>{showCode ? "Hide code" : "View code"}</span>
          </button>
        )}
      </div>

      {/* Code panel (collapsible) */}
      {msg.code && showCode && (
        <div className="bg-[#121411] border border-[#383c34] rounded-xl overflow-hidden shadow-inner text-xs font-mono">
          <div className="flex items-center justify-between px-3 py-1.5 bg-[#171a15] border-b border-[#383c34] text-[10px] text-[#8d9287]">
            <span className="text-[#badba9] flex items-center gap-1 font-semibold">
              <Terminal size={11} /> Python Script
            </span>
            <div className="flex items-center gap-1.5">
              <button
                onClick={() => setIsEditing(!isEditing)}
                className="px-2 py-0.5 rounded text-[10px] text-[#c3c8bc] hover:text-[#e3e3dd] bg-[#222521] border border-[#3d4239] transition cursor-pointer"
              >
                {isEditing ? "View" : "Edit"}
              </button>
              <button
                onClick={handleCopyCode}
                className="px-2 py-0.5 rounded text-[10px] text-[#c3c8bc] hover:text-[#e3e3dd] bg-[#222521] border border-[#3d4239] transition cursor-pointer flex items-center gap-1"
              >
                {copied ? <Check size={10} className="text-[#9fbf8f]" /> : <Copy size={10} />}
                <span>{copied ? "Copied" : "Copy"}</span>
              </button>
            </div>
          </div>
          {isEditing ? (
            <textarea
              value={codeContent}
              onChange={(e) => setCodeContent(e.target.value)}
              rows={Math.min(14, Math.max(4, codeContent.split('\n').length + 1))}
              className="w-full bg-[#0d0f0c] text-[#badba9] font-mono text-xs p-3 focus:outline-none resize-y border-0"
              spellCheck={false}
            />
          ) : (
            <pre className="p-3 text-xs font-mono text-[#badba9] overflow-x-auto max-h-60 overflow-y-auto custom-scrollbar whitespace-pre select-text">
              {codeContent}
            </pre>
          )}
        </div>
      )}

      {/* Main Content / Visualization Body */}
      <div className="bg-[#181a17] border border-[#32362e] rounded-2xl p-4 shadow-sm text-xs leading-relaxed text-[#e3e3dd] space-y-3">
        {typeof msg.content === 'object' && msg.content !== null ? (
          <>
            {isSwarmDashboard ? (
              <div className="w-full">
                <div className="mb-3 inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#9fbf8f]/10 border border-[#9fbf8f]/30 text-[10px] font-semibold text-[#badba9] uppercase tracking-wider">
                  <Brain size={11} className="animate-pulse" />
                  Swarm Analytics Dashboard
                </div>
                <SwarmDashboard
                  config={msg.content.dashboard_config}
                  filename={filename}
                  onFollowUp={onFollowUp}
                />
              </div>
            ) : (
              <>
                {/* Narrative takeaway */}
                {msg.content.narrative && (
                  <div className="flex items-start gap-2.5 p-3 rounded-xl bg-[#20241e] border border-[#383d33] text-[#e3e3dd]">
                    <span className="text-sm shrink-0 mt-0.5">💡</span>
                    <p className="text-xs font-medium leading-relaxed">{formatNarrative(msg.content.narrative)}</p>
                  </div>
                )}

                {/* Plotly chart */}
                {msg.content.type === 'plotly_chart' && msg.content.html ? (
                  <div className="w-full bg-[#121411] border border-[#32362e] rounded-xl overflow-hidden shadow-inner">
                    <iframe
                      srcDoc={msg.content.html}
                      className="w-full h-[280px] sm:h-[340px] md:h-[390px] border-0 rounded bg-[#121411]"
                      sandbox="allow-scripts allow-same-origin"
                      title="Interactive Plotly Chart"
                    />
                  </div>
                ) : msg.content.type === 'image_chart' && msg.content.image ? (
                  <div className="w-full flex flex-col items-center bg-[#121411] border border-[#32362e] p-3 rounded-xl">
                    <img
                      src={`data:image/png;base64,${msg.content.image}`}
                      alt="Generated Plot"
                      className="max-w-full h-auto rounded-lg shadow-sm"
                    />
                  </div>
                ) : msg.content.type === 'chart' && msg.content.option ? (
                  <div className="w-full min-w-[280px]">
                    <InteractiveChart option={msg.content.option} />
                  </div>
                ) : msg.content.image ? (
                  <div className="w-full flex flex-col items-center bg-[#121411] border border-[#32362e] p-3 rounded-xl">
                    <img
                      src={`data:image/png;base64,${msg.content.image}`}
                      alt="Generated Plot"
                      className="max-w-full h-auto rounded-lg shadow-sm"
                    />
                  </div>
                ) : (msg.content.type === 'table' || (Array.isArray(msg.content.data) && msg.content.data.length > 0 && typeof msg.content.data[0] === 'object')) && Array.isArray(msg.content.data) && msg.content.data.length > 0 ? (
                  <div className="overflow-x-auto max-h-72 overflow-y-auto rounded-xl border border-[#383c34] bg-[#121411] custom-scrollbar shadow-inner">
                    <table className="text-[11px] w-full border-collapse font-mono">
                      <thead className="sticky top-0 bg-[#1a1c19] border-b border-[#383c34]">
                        <tr>
                          {Object.keys(msg.content.data[0]).map((col) => (
                            <th key={col} className="px-3 py-2 text-left text-[#badba9] font-semibold whitespace-nowrap uppercase tracking-wider text-[10px]">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {msg.content.data.map((row: any, i: number) => (
                          <tr key={i} className="border-b border-[#282b24] hover:bg-[#1f221c] transition-colors">
                            {Object.values(row).map((val: any, j: number) => (
                              <td key={j} className="px-3 py-2 text-[#c3c8bc] whitespace-nowrap">
                                {val === null || val === undefined ? <span className="text-[#8d9287] italic">null</span> : String(val)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : msg.content.type === 'text' || msg.content.type === 'scalar' ? (
                  msg.content.data !== undefined && msg.content.data !== null ? (
                    typeof msg.content.data === 'string' || typeof msg.content.data === 'number' || typeof msg.content.data === 'boolean' ? (
                      <p className="text-xs font-normal leading-relaxed text-[#e3e3dd]">{String(msg.content.data)}</p>
                    ) : (
                      <pre className="text-xs font-mono overflow-x-auto p-3 rounded-xl bg-[#121411] text-[#badba9] border border-[#383c34]">
                        {JSON.stringify(msg.content.data, null, 2)}
                      </pre>
                    )
                  ) : null
                ) : msg.content.type === 'error' || msg.content.error ? (
                  <div className="p-3 rounded-xl bg-[#2a1b1a] border border-[#ff8c82]/30 text-[#ffb4ab] text-xs space-y-1">
                    <span className="font-semibold block">⚠️ Analysis Execution Error</span>
                    <p className="font-mono text-[11px] leading-relaxed opacity-90">{String(msg.content.error || msg.content.narrative)}</p>
                  </div>
                ) : (
                  <pre className="text-xs font-mono overflow-x-auto p-3 rounded-xl bg-[#121411] text-[#badba9] border border-[#383c34]">{JSON.stringify(msg.content.data ?? msg.content, null, 2)}</pre>
                )}
              </>
            )}
          </>
        ) : (
          <p className="text-xs leading-relaxed text-[#e3e3dd] whitespace-pre-wrap">{String(msg.content)}</p>
        )}

        {/* Contextual Action Bar */}
        <div className="pt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#292c25] text-[11px]">
          <div className="flex items-center gap-1.5">
            <button
              onClick={handleAddClick}
              disabled={isAdded}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-full font-medium transition cursor-pointer ${
                isAdded
                  ? "bg-[#292a27] text-[#9fbf8f] border border-[#9fbf8f]/40 cursor-default"
                  : "bg-[#232720] hover:bg-[#2c3128] text-[#badba9] border border-[#3f4538] hover:border-[#9fbf8f]/50 shadow-sm"
              }`}
              title="Pin this result to the Dashboard Workspace"
            >
              {isAdded ? <CheckCircle2 size={12} className="text-[#9fbf8f]" /> : <Plus size={12} />}
              <span>{isAdded ? "Added to Dashboard" : "Add to Dashboard"}</span>
            </button>

            <button
              onClick={() => {
                const narrative = typeof msg.content === 'object' && msg.content?.narrative ? msg.content.narrative : "";
                onFollowUp(narrative ? `Can you explain the key factors behind this insight: "${narrative.slice(0, 100)}"?` : "Can you explain this result and the analytical drivers in more detail?");
              }}
              className="flex items-center gap-1 px-2.5 py-1 rounded-full text-[#c3c8bc] hover:text-[#e3e3dd] bg-[#1a1c19] hover:bg-[#232720] border border-[#383c34] transition cursor-pointer"
            >
              <HelpCircle size={11} />
              <span>Explain</span>
            </button>
          </div>

          <div className="flex items-center gap-1">
            <ExportButton
              problem="Data Analysis Query"
              userCode={codeContent || msg.code || ""}
              solution={typeof msg.content === 'string' ? msg.content : JSON.stringify(msg.content ?? '')}
              title={filename ? `Analysis — ${filename}` : 'Data Analysis Export'}
            />
          </div>
        </div>
      </div>
    </div>
  );
});

// ── Main ChatUI Component ──────────────────────────────────────────────────
export default function ChatUI({
  filename,
  previewData,
  onArtifactGenerated,
  chatWidthPct = 60,
  onSetChatWidthPct,
  isFullChatMode = false,
  onToggleFullChatMode,
  artifactCount = 0,
  onToggleDashboardPanel,
  isDashboardPanelOpen = false,
  onRemoveArtifact,
}: ChatUIProps) {
  const [query, setQuery] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [streamPhase, setStreamPhase] = useState<StreamPhase>("idle");
  const [streamCode, setStreamCode] = useState("");
  const [retryMsg, setRetryMsg] = useState("");
  const [globalShowCode, setGlobalShowCode] = useState<boolean>(false);
  const [analysisMode, setAnalysisMode] = useState<"standard" | "swarm">("standard");

  // Popover menus state
  const [isPythonReadyOpen, setIsPythonReadyOpen] = useState(false);
  const [isMoreMenuOpen, setIsMoreMenuOpen] = useState(false);
  const [isExportModalOpen, setIsExportModalOpen] = useState(false);

  // Toast feedback state
  const [toastMessage, setToastMessage] = useState<{ text: string; artifactId?: string } | null>(null);

  // Swarm Agent state
  const [swarmJobId, setSwarmJobId] = useState<string | null>(null);
  const [swarmWsMessages, setSwarmWsMessages] = useState<SwarmWSMessage[]>([]);
  const [swarmProgress, setSwarmProgress] = useState(0);
  const [swarmStatus, setSwarmStatus] = useState<"queued" | "running" | "completed" | "failed">("queued");

  const scrollRef = useRef<HTMLDivElement>(null);
  const pollIntervalRef = useRef<any>(null);
  const tokenBufferRef = useRef<string>("");
  const rafPendingRef = useRef<number | null>(null);
  const abortControllerRef = useRef<any>(null);

  // Auto-scroll to bottom
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamPhase, swarmWsMessages]);

  // Clean up timers/WS
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) abortControllerRef.current.abort();
      if (rafPendingRef.current !== null) cancelAnimationFrame(rafPendingRef.current);
      if (pollIntervalRef.current) clearInterval(pollIntervalRef.current);
    };
  }, []);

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

  // ── Show Toast Helper ────────────────────────────────────────────────────
  const showToast = (text: string, artifactId?: string) => {
    setToastMessage({ text, artifactId });
    setTimeout(() => {
      setToastMessage((cur) => (cur?.text === text ? null : cur));
    }, 4500);
  };

  // ── Add Artifact to Dashboard ────────────────────────────────────────────
  const handleAddToDashboard = useCallback((msg: Message) => {
    const res = msg.content;
    const artType = (typeof res === 'object' && res?.type) || "chart";
    const artTitle = cleanArtifactTitle(
      typeof res === 'object' ? res?.title || "" : "",
      msg.role === 'user' ? msg.content : "Analysis Result",
      artType
    );

    const artifactId = `art-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const artifact: AnalysisArtifact = {
      id: artifactId,
      type: artType as AnalysisArtifact["type"],
      title: artTitle,
      narrative: typeof res === 'object' ? res?.narrative || "" : "",
      query: typeof res === 'object' ? res?.query || artTitle : artTitle,
      timestamp: Date.now(),
      data: typeof res === 'object' ? res?.data : res,
      option: typeof res === 'object' ? res?.option : undefined,
      html: typeof res === 'object' ? res?.html : undefined,
      image: typeof res === 'object' ? res?.image : undefined,
    };

    if (onArtifactGenerated) {
      onArtifactGenerated(artifact);
    }

    setMessages((prev) =>
      prev.map((m) => (m.id === msg.id ? { ...m, isAddedToDashboard: true, artifactId } : m))
    );

    showToast(`Added "${artTitle}" to Dashboard`, artifactId);
  }, [onArtifactGenerated]);

  const handleUndoAdd = (artifactId?: string) => {
    if (!artifactId) return;
    if (onRemoveArtifact) {
      onRemoveArtifact(artifactId);
    }
    setMessages((prev) =>
      prev.map((m) => (m.artifactId === artifactId ? { ...m, isAddedToDashboard: false } : m))
    );
    setToastMessage(null);
  };

  // ── Send Query Handler ───────────────────────────────────────────────────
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

        // Auto add to artifact collector
        if (onArtifactGenerated && finalEvent.result) {
          const res = finalEvent.result;
          const artType = res.type || finalEvent.type || "chart";
          const artTitle = cleanArtifactTitle(res.title || "", queryToSend, artType);
          const artifact: AnalysisArtifact = {
            id: `chat-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            type: artType as AnalysisArtifact["type"],
            title: artTitle,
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
      // Swarm mode
      setStreamPhase("swarm_processing");
      setSwarmWsMessages([]);
      setSwarmProgress(0);
      setSwarmStatus("queued");

      try {
        let response;
        if (swarmJobId) {
          response = await submitSwarmFeedback(swarmJobId, queryToSend);
        } else {
          response = await submitSwarmAnalysis({
            query: queryToSend,
            filename,
            options: { dashboard_style: "grid", theme: "dark" },
          });
        }

        setSwarmJobId(response.job_id);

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
                  }
                  setIsLoading(false);
                  setStreamPhase("idle");
                })
                .catch((err) => {
                  setMessages((prev) => [...prev, { id: genId(), role: "assistant", content: "Error: " + err.message }]);
                  setIsLoading(false);
                  setStreamPhase("idle");
                });
            } else if (msg.status === "failed") {
              setSwarmStatus("failed");
              setMessages((prev) => [...prev, { id: genId(), role: "assistant", content: "Swarm Failed: " + (msg.message || "Unknown error") }]);
              setIsLoading(false);
              setStreamPhase("idle");
            }
          },
          () => {
            // WS close fallback
          },
          () => {
            // WS error fallback
          }
        );

        abortControllerRef.current = {
          abort: () => {
            cleanup();
            setIsLoading(false);
            setStreamPhase("idle");
          }
        };
      } catch (err: any) {
        setMessages((prev) => [...prev, { id: genId(), role: "assistant", content: "Swarm Error: " + err.message }]);
        setIsLoading(false);
        setStreamPhase("idle");
      }
    }
  };

  // ── Inferred Suggestion Chips from Dataset Preview ───────────────────────
  const getSuggestedChips = (): { label: string; query: string; icon: any }[] => {
    const columns: string[] = previewData?.columns || [];
    const catCols = columns.filter((c) => /name|type|country|category|genre|city|state|dept|segment|status|rating/i.test(c));
    const dateCols = columns.filter((c) => /date|year|time|month|day|period/i.test(c));
    const numCols = columns.filter((c) => /revenue|sales|price|amount|cost|profit|salary|score|count|quantity|rate|age/i.test(c));

    const chips = [
      { label: "Find missing values", query: "Scan the entire dataset and report any missing values, null percentages, and data gaps.", icon: HelpCircle },
    ];

    if (catCols.length > 0) {
      const col = catCols[0];
      chips.push({ label: `Show top ${col.replace(/_/g, " ")}`, query: `Show the top 10 most frequent ${col} in the dataset with a sorted visualization.`, icon: BarChart2 });
    } else {
      chips.push({ label: "Show top categories", query: "What are the top categories in this dataset?", icon: BarChart2 });
    }

    if (dateCols.length > 0) {
      const dCol = dateCols[0];
      chips.push({ label: `Analyze ${dCol.replace(/_/g, " ")} trends`, query: `Analyze how records and volume trend over ${dCol}.`, icon: LineChart });
    } else {
      chips.push({ label: "Analyze temporal trends", query: "Analyze the time-series trends and patterns across the data.", icon: LineChart });
    }

    if (catCols.length >= 2) {
      chips.push({ label: `Compare ${catCols[0]} vs ${catCols[1]}`, query: `Compare the relationship and distribution between ${catCols[0]} and ${catCols[1]}.`, icon: PieChart });
    } else if (catCols.length === 1 && numCols.length >= 1) {
      chips.push({ label: `${numCols[0]} by ${catCols[0]}`, query: `Breakdown total ${numCols[0]} by ${catCols[0]} with a composition chart.`, icon: PieChart });
    } else {
      chips.push({ label: "Composition breakdown", query: "Show the part-to-whole breakdown of the main categorical segments.", icon: PieChart });
    }

    chips.push({ label: "Find unusual patterns", query: "Identify statistical outliers, unexpected anomalies, or skew in numerical features.", icon: Sparkles });

    return chips.slice(0, 5);
  };

  const suggestedChips = getSuggestedChips();

  return (
    <div className="relative bg-[#141613] border border-[#383c34] shadow-md rounded-2xl h-full flex flex-col overflow-hidden text-[#e3e3dd]">
      
      {/* ── Toast Notification ────────────────────────────────────────────── */}
      {toastMessage && (
        <div className="absolute top-14 right-4 z-50 flex items-center gap-3 px-4 py-2.5 rounded-xl bg-[#1e221b] border border-[#9fbf8f]/50 text-[#e3e3dd] shadow-xl text-xs animate-in fade-in slide-in-from-top-2 duration-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={15} className="text-[#9fbf8f]" />
            <span className="font-medium">{toastMessage.text}</span>
          </div>
          {toastMessage.artifactId && (
            <button
              onClick={() => handleUndoAdd(toastMessage.artifactId)}
              className="px-2 py-0.5 rounded text-[11px] font-semibold text-[#badba9] hover:text-[#e3e3dd] bg-[#292e24] hover:bg-[#343b2e] transition cursor-pointer flex items-center gap-1"
            >
              <Undo2 size={11} /> Undo
            </button>
          )}
        </div>
      )}

      {/* ── Top Clean Workspace Toolbar ────────────────────────────────────── */}
      <header className="flex items-center justify-between px-4 py-2.5 border-b border-[#2d3129] bg-[#181a17] shrink-0">
        {/* Left: AI Analyst Title & Status */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="w-6 h-6 rounded-lg bg-[#232720] border border-[#383d33] flex items-center justify-center text-[#9fbf8f]">
              <Sparkles size={13} />
            </div>
            <span className="text-xs font-bold text-[#e3e3dd] tracking-tight">AI Analyst</span>
          </div>

          {/* Python Execution Status Indicator */}
          <div className="relative">
            <button
              onClick={() => setIsPythonReadyOpen(!isPythonReadyOpen)}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-[#1e221b] hover:bg-[#262b22] text-[#badba9] border border-[#383d33] transition cursor-pointer"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-[#9fbf8f] animate-pulse" />
              <span>Python Ready</span>
              <ChevronDown size={10} className="text-[#8d9287]" />
            </button>

            {isPythonReadyOpen && (
              <>
                <div className="fixed inset-0 z-30" onClick={() => setIsPythonReadyOpen(false)} />
                <div className="absolute left-0 mt-1.5 w-64 p-3.5 bg-[#1a1d18] border border-[#3f4538] rounded-xl shadow-2xl z-40 text-xs space-y-2.5 animate-in fade-in zoom-in-95 duration-150">
                  <div className="flex items-center justify-between border-b border-[#2d3129] pb-2 font-semibold text-[#badba9]">
                    <span className="flex items-center gap-1.5">
                      <Terminal size={12} /> Execution Sandbox
                    </span>
                    <span className="text-[10px] text-[#9fbf8f] bg-[#9fbf8f]/10 px-1.5 py-0.5 rounded">Active</span>
                  </div>
                  <div className="space-y-1.5 text-[11px] text-[#c3c8bc]">
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Engine:</span>
                      <span className="font-mono text-[#e3e3dd]">Python 3.10 + Kaleido</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Dataset:</span>
                      <span className="font-mono text-[#e3e3dd] truncate max-w-[120px]">{filename}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Mode:</span>
                      <span className="font-medium text-[#badba9] capitalize">{analysisMode}</span>
                    </div>
                  </div>
                  <div className="pt-2 border-t border-[#2d3129]">
                    <button
                      onClick={() => {
                        setGlobalShowCode(!globalShowCode);
                        setIsPythonReadyOpen(false);
                      }}
                      className="w-full py-1 text-center rounded bg-[#242820] hover:bg-[#2d3329] text-[11px] font-medium text-[#badba9] transition cursor-pointer"
                    >
                      {globalShowCode ? "Hide Generated Code" : "Always Show Code"}
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>

        {/* Right: Actions (Code, Dashboard, Export, More) */}
        <div className="flex items-center gap-2">
          {/* Code Toggle */}
          <button
            onClick={() => setGlobalShowCode((prev) => !prev)}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium transition cursor-pointer border ${
              globalShowCode
                ? "bg-[#9fbf8f]/20 text-[#badba9] border-[#9fbf8f]/40"
                : "bg-[#1e221b] text-[#c3c8bc] hover:text-[#e3e3dd] border-[#383d33] hover:border-[#43483f]"
            }`}
            title="Toggle Python code visibility across results"
          >
            <Code size={12} />
            <span>Code</span>
          </button>

          {/* Dashboard Drawer Button */}
          {onToggleDashboardPanel && (
            <button
              onClick={onToggleDashboardPanel}
              className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold transition cursor-pointer border ${
                isDashboardPanelOpen
                  ? "bg-[#9fbf8f] text-[#142610] border-[#9fbf8f]"
                  : "bg-[#1e221b] text-[#badba9] border-[#383d33] hover:border-[#9fbf8f]/50"
              }`}
              title="Open Dashboard Workspace panel"
            >
              <LayoutDashboard size={12} />
              <span>Dashboard</span>
              <span className={`px-1.5 py-0.2 rounded-full text-[10px] font-mono ${
                isDashboardPanelOpen ? "bg-[#142610] text-[#badba9]" : "bg-[#282d23] text-[#badba9]"
              }`}>
                {artifactCount}
              </span>
            </button>
          )}

          {/* Export Button */}
          <button
            onClick={() => setIsExportModalOpen(true)}
            className="flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-[#1e221b] hover:bg-[#262b22] text-[#c3c8bc] hover:text-[#e3e3dd] border border-[#383d33] transition cursor-pointer"
            title="Export session as Notebook or PDF"
          >
            <Download size={12} />
            <span>Export</span>
          </button>

          {/* More (...) Menu */}
          <div className="relative">
            <button
              onClick={() => setIsMoreMenuOpen(!isMoreMenuOpen)}
              className="p-1.5 rounded-full bg-[#1e221b] hover:bg-[#262b22] text-[#c3c8bc] hover:text-[#e3e3dd] border border-[#383d33] transition cursor-pointer"
              title="Advanced Settings"
            >
              <MoreHorizontal size={13} />
            </button>

            {isMoreMenuOpen && (
              <>
                <div className="fixed inset-0 z-30" onClick={() => setIsMoreMenuOpen(false)} />
                <div className="absolute right-0 mt-1.5 w-56 p-2 bg-[#1a1d18] border border-[#3f4538] rounded-xl shadow-2xl z-40 text-xs space-y-1 animate-in fade-in zoom-in-95 duration-150">
                  <span className="px-2 py-1 text-[10px] font-bold text-[#8d9287] uppercase tracking-wider block">
                    Execution Mode
                  </span>
                  <button
                    onClick={() => {
                      setAnalysisMode("standard");
                      setIsMoreMenuOpen(false);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg flex items-center justify-between text-xs transition cursor-pointer ${
                      analysisMode === "standard" ? "bg-[#262b22] text-[#badba9] font-semibold" : "text-[#c3c8bc] hover:bg-[#20241e]"
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <Code size={12} /> Code Interpreter
                    </span>
                    {analysisMode === "standard" && <Check size={12} className="text-[#9fbf8f]" />}
                  </button>
                  <button
                    onClick={() => {
                      setAnalysisMode("swarm");
                      setIsMoreMenuOpen(false);
                    }}
                    className={`w-full text-left px-2.5 py-1.5 rounded-lg flex items-center justify-between text-xs transition cursor-pointer ${
                      analysisMode === "swarm" ? "bg-[#262b22] text-[#badba9] font-semibold" : "text-[#c3c8bc] hover:bg-[#20241e]"
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <Brain size={12} /> Agent Swarm
                    </span>
                    {analysisMode === "swarm" && <Check size={12} className="text-[#9fbf8f]" />}
                  </button>

                  <div className="border-t border-[#2d3129] my-1" />

                  {onToggleFullChatMode && (
                    <button
                      onClick={() => {
                        onToggleFullChatMode();
                        setIsMoreMenuOpen(false);
                      }}
                      className="w-full text-left px-2.5 py-1.5 rounded-lg flex items-center gap-2 text-[#c3c8bc] hover:bg-[#20241e] text-xs transition cursor-pointer"
                    >
                      {isFullChatMode ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
                      <span>{isFullChatMode ? "Restore Split View" : "Full Screen Chat"}</span>
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      </header>

      {/* ── Main Conversation Body ────────────────────────────────────────── */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-6 custom-scrollbar">
        {messages.length === 0 && !isLoading ? (
          /* ── Centered Empty State ──────────────────────────────────────── */
          <div className="flex flex-col items-center justify-center min-h-[420px] text-center max-w-xl mx-auto space-y-6 animate-in fade-in duration-300">
            {/* Hero Header */}
            <div className="space-y-2">
              <div className="w-12 h-12 rounded-2xl bg-[#1e221b] border border-[#383d33] flex items-center justify-center text-[#9fbf8f] mx-auto shadow-inner">
                <Sparkles size={22} className="animate-pulse" />
              </div>
              <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-[#e3e3dd]">
                AI Analyst
              </h2>
              <p className="text-xs sm:text-sm font-semibold text-[#badba9]">
                Ask anything about your dataset
              </p>
              <p className="text-xs text-[#8d9287] max-w-md mx-auto leading-relaxed">
                Analyze trends, patterns, distributions, missing values, relationships, and more.
              </p>
            </div>

            {/* Large Centered Composer */}
            <div className="w-full relative shadow-lg">
              <div className="relative flex items-center bg-[#181a17] border border-[#3f4538] hover:border-[#9fbf8f]/60 focus-within:border-[#9fbf8f] rounded-2xl transition-all duration-200">
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && handleSend()}
                  placeholder="Ask a question about your data..."
                  className="w-full bg-transparent px-4 py-3.5 text-xs text-[#e3e3dd] placeholder-[#8d9287] focus:outline-none"
                  autoFocus
                />
                <button
                  onClick={() => handleSend()}
                  disabled={!query.trim()}
                  className="mr-2 p-2 rounded-xl bg-[#9fbf8f] text-[#142610] hover:bg-[#badba9] disabled:opacity-30 transition cursor-pointer active:scale-95 shadow-sm"
                  title="Run Analysis (Enter)"
                >
                  <ArrowUp size={14} />
                </button>
              </div>
            </div>

            {/* Suggested Analysis Chips */}
            <div className="w-full space-y-2">
              <span className="text-[10px] font-bold text-[#8d9287] uppercase tracking-wider block">
                Suggested Analyses
              </span>
              <div className="flex flex-wrap items-center justify-center gap-2">
                {suggestedChips.map((chip, idx) => {
                  const Icon = chip.icon;
                  return (
                    <button
                      key={idx}
                      onClick={() => handleSend(chip.query)}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#1c201a] hover:bg-[#252b21] text-[#c3c8bc] hover:text-[#badba9] border border-[#383d33] hover:border-[#9fbf8f]/40 text-xs font-medium transition duration-150 cursor-pointer shadow-sm active:scale-95"
                    >
                      <Icon size={12} className="text-[#9fbf8f]" />
                      <span>{chip.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          /* ── Conversation Timeline ──────────────────────────────────────── */
          messages.map((msg) => (
            <MessageItem
              key={msg.id}
              msg={msg}
              filename={filename}
              onFollowUp={handleSend}
              onAddToDashboard={handleAddToDashboard}
              onUndoAddToDashboard={handleUndoAdd}
              defaultShowCode={globalShowCode}
            />
          ))
        )}

        {/* ── Multi-Step Execution State ─────────────────────────────────── */}
        {isLoading && (
          <div className="w-full p-4 rounded-2xl bg-[#181a17] border border-[#383d33] shadow-sm space-y-3 animate-in fade-in duration-200">
            {analysisMode === "swarm" ? (
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-[#9fbf8f] text-xs font-bold uppercase tracking-wider">
                  <Brain size={14} className="animate-spin" />
                  <span>Agent Swarm Collaborating...</span>
                </div>
                <SwarmAgentProgress
                  messages={swarmWsMessages}
                  progress={swarmProgress}
                  status={swarmStatus}
                />
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[#badba9]">
                    <span className="relative flex h-2 w-2">
                      <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#9fbf8f] opacity-75"></span>
                      <span className="relative inline-flex rounded-full h-2 w-2 bg-[#9fbf8f]"></span>
                    </span>
                    <span>Analyzing your dataset...</span>
                  </div>
                  {abortControllerRef.current && (
                    <button
                      onClick={() => abortControllerRef.current?.abort()}
                      className="text-[10px] text-[#ffb4ab] hover:underline cursor-pointer"
                    >
                      Cancel
                    </button>
                  )}
                </div>

                {/* 4-Step Animated Pipeline Bar */}
                <div className="grid grid-cols-4 gap-1.5 text-[10px] font-mono text-center">
                  {[
                    { label: "Reading data", active: streamPhase === "generating" },
                    { label: "Running Python", active: streamPhase === "executing" },
                    { label: "Visualizing", active: streamPhase === "executing" || streamPhase === "done" },
                    { label: "Synthesizing", active: streamPhase === "done" },
                  ].map((step, sIdx) => (
                    <div
                      key={sIdx}
                      className={`py-1 rounded-lg border transition-all duration-300 ${
                        step.active
                          ? "bg-[#9fbf8f]/20 border-[#9fbf8f]/60 text-[#badba9] font-bold"
                          : "bg-[#141613] border-[#2d3129] text-[#8d9287]"
                      }`}
                    >
                      {step.label}
                    </div>
                  ))}
                </div>

                {retryMsg && (
                  <div className="text-[11px] text-[#e3c283] bg-[#3d3215]/30 border border-[#e3c283]/30 px-3 py-1.5 rounded-lg flex items-center gap-2">
                    <Loader2 size={12} className="animate-spin" />
                    <span>{retryMsg}</span>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── Sticky Bottom Composer ────────────────────────────────────────── */}
      {messages.length > 0 && (
        <div className="p-3 sm:p-4 border-t border-[#2d3129] bg-[#181a17] shrink-0">
          <div className="relative flex items-center bg-[#141613] border border-[#383d33] hover:border-[#9fbf8f]/50 focus-within:border-[#9fbf8f] rounded-2xl transition duration-150">
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && !isLoading && handleSend()}
              placeholder="Ask a follow-up question about your data..."
              disabled={isLoading}
              className="w-full bg-transparent px-4 py-3 text-xs text-[#e3e3dd] placeholder-[#8d9287] focus:outline-none disabled:opacity-50"
            />
            <div className="flex items-center gap-1.5 mr-2">
              {isLoading ? (
                <button
                  onClick={() => abortControllerRef.current?.abort()}
                  className="px-3 py-1.5 rounded-xl bg-[#93000a]/20 hover:bg-[#93000a]/40 text-[#ffb4ab] border border-[#ffb4ab]/30 text-xs font-semibold transition cursor-pointer"
                >
                  Cancel
                </button>
              ) : (
                <button
                  onClick={() => handleSend()}
                  disabled={!query.trim()}
                  className="p-2 rounded-xl bg-[#9fbf8f] text-[#142610] hover:bg-[#badba9] disabled:opacity-30 transition cursor-pointer active:scale-95 shadow-sm"
                  title="Send Question (Enter)"
                >
                  <ArrowUp size={14} />
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Export Modal */}
      <ExportModal
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
        filename={filename}
        messages={messages}
      />
    </div>
  );
}
