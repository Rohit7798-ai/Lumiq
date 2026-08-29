"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { useRouter } from "next/navigation";
import {
  Sparkles,
  UploadCloud,
  ArrowRight,
  ArrowLeft,
  Zap,
  BarChart3,
  Brain,
  Loader2,
  Database,
} from "lucide-react";
import FileUpload from "../../components/FileUpload";
import SwarmAgentProgress from "../../components/swarm/SwarmAgentProgress";
import SwarmDashboard from "../../components/swarm/SwarmDashboard";
import DashboardShell from "../../components/DashboardShell";
import {
  submitSwarmAnalysis,
  getSwarmResult,
  connectSwarmWebSocket,
  submitSwarmFeedback,
} from "../../services/swarmApi";
import type {
  SwarmWSMessage,
  DashboardConfig,
  SwarmAnalyzeOptions,
} from "../../services/swarmApi";

type PageState = "upload" | "query" | "processing" | "dashboard";

export default function SwarmPage() {
  const [pageState, setPageState] = useState<PageState>("upload");
  const [filename, setFilename] = useState<string>("");
  const [query, setQuery] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [wsMessages, setWsMessages] = useState<SwarmWSMessage[]>([]);
  const [progress, setProgress] = useState(0);
  const [pipelineStatus, setPipelineStatus] = useState<"queued" | "running" | "completed" | "failed">("queued");
  const [dashboardConfig, setDashboardConfig] = useState<DashboardConfig | null>(null);
  const [error, setError] = useState<string>("");
  const wsCleanupRef = useRef<(() => void) | null>(null);
  const router = useRouter();

  // Cleanup WebSocket on unmount
  useEffect(() => {
    return () => {
      wsCleanupRef.current?.();
    };
  }, []);

  const handleUploadSuccess = useCallback((uploadedFilename: string) => {
    setFilename(uploadedFilename);
    setPageState("query");
    setError("");
  }, []);

  const handleSubmitQuery = useCallback(async () => {
    if (!query.trim() || !filename) return;

    setPageState("processing");
    setError("");
    setWsMessages([]);
    setProgress(0);
    setPipelineStatus("queued");
    setDashboardConfig(null);

    try {
      // Submit the analysis job
      const response = await submitSwarmAnalysis({
        query: query.trim(),
        filename,
        options: { dashboard_style: "grid", theme: "dark" } as SwarmAnalyzeOptions,
      });

      setJobId(response.job_id);

      // Connect WebSocket for real-time updates
      const cleanup = connectSwarmWebSocket(
        response.job_id,
        (msg) => {
          setWsMessages((prev) => [...prev, msg]);
          setProgress(msg.progress);

          if (msg.status === "running") {
            setPipelineStatus("running");
          } else if (msg.status === "completed") {
            setPipelineStatus("completed");
            // Fetch final result
            getSwarmResult(response.job_id)
              .then((result) => {
                if (result.dashboard_config) {
                  setDashboardConfig(result.dashboard_config);
                  setPageState("dashboard");
                }
              })
              .catch((err) => setError(err.message));
          } else if (msg.status === "failed") {
            setPipelineStatus("failed");
            setError(msg.message || "Pipeline failed");
          }
        },
        () => {
          // On close — if not completed, poll for result
          if (pipelineStatus !== "completed" && pipelineStatus !== "failed") {
            setTimeout(async () => {
              try {
                const result = await getSwarmResult(response.job_id);
                if (result.status === "completed" && result.dashboard_config) {
                  setDashboardConfig(result.dashboard_config);
                  setPageState("dashboard");
                  setPipelineStatus("completed");
                }
              } catch {
                /* ignore */
              }
            }, 2000);
          }
        },
        () => {
          // On error — fall back to polling
          const pollInterval = setInterval(async () => {
            try {
              const result = await getSwarmResult(response.job_id);
              if (result.status === "completed" && result.dashboard_config) {
                setDashboardConfig(result.dashboard_config);
                setPageState("dashboard");
                setPipelineStatus("completed");
                clearInterval(pollInterval);
              } else if (result.error) {
                setError(result.error);
                setPipelineStatus("failed");
                clearInterval(pollInterval);
              }
            } catch {
              /* keep polling */
            }
          }, 3000);
          // Stop polling after 5 minutes
          setTimeout(() => clearInterval(pollInterval), 300000);
        }
      );

      wsCleanupRef.current = cleanup;
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to submit analysis");
      setPageState("query");
    }
  }, [query, filename, pipelineStatus]);

  const handleFollowUp = useCallback(
    async (followUpQuery: string) => {
      if (!jobId) return;
      setQuery(followUpQuery);
      try {
        const response = await submitSwarmFeedback(jobId, followUpQuery);
        setJobId(response.job_id);
        setPageState("processing");
        setWsMessages([]);
        setProgress(0);
        setPipelineStatus("queued");

        const cleanup = connectSwarmWebSocket(
          response.job_id,
          (msg) => {
            setWsMessages((prev) => [...prev, msg]);
            setProgress(msg.progress);
            if (msg.status === "completed") {
              setPipelineStatus("completed");
              getSwarmResult(response.job_id)
                .then((result) => {
                  if (result.dashboard_config) {
                    setDashboardConfig(result.dashboard_config);
                    setPageState("dashboard");
                  }
                })
                .catch((err) => setError(err.message));
            } else if (msg.status === "failed") {
              setPipelineStatus("failed");
              setError(msg.message);
            }
          }
        );
        wsCleanupRef.current?.();
        wsCleanupRef.current = cleanup;
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to submit follow-up");
      }
    },
    [jobId]
  );

  const handleBackToQuery = useCallback(() => {
    setPageState("query");
    setError("");
    setDashboardConfig(null);
    wsCleanupRef.current?.();
  }, []);

  const handleNavItemClick = (item: string) => {
    router.push(`/?tab=${item}`);
  };

  const handleCloseDataset = () => {
    setPageState("upload");
    setFilename("");
    setQuery("");
    setDashboardConfig(null);
    setError("");
    wsCleanupRef.current?.();
  };

  // Suggested queries
  const SUGGESTED_QUERIES = [
    "Show me sales trends and key metrics with forecasting",
    "Analyze correlations between all numeric columns",
    "Create an executive KPI dashboard with top insights",
    "Segment customers and show distribution analysis",
  ];

  return (
    <DashboardShell
      activeItem="swarm"
      onNavItemClick={handleNavItemClick}
      uploadedFilename={filename}
      onCloseDataset={handleCloseDataset}
    >
      <div className="w-full space-y-6">
        <AnimatePresence mode="wait">
          {/* STEP 1: Upload */}
          {pageState === "upload" && (
            <motion.div
              key="upload"
              initial={{ opacity: 0, y: 15 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -15 }}
              className="flex flex-col items-center justify-center min-h-[60vh] gap-8 py-6 max-w-4xl mx-auto"
            >
              <div className="text-center space-y-3">
                <div className="flex items-center justify-center gap-2 mb-3">
                  <div className="p-3 rounded-2xl bg-[#1e201d] border border-[#43483f] text-[#9fbf8f] shadow-sm">
                    <Brain size={32} />
                  </div>
                </div>
                <h1 className="font-sans text-3xl md:text-4xl font-semibold tracking-tight text-[#e3e3dd]">
                  Multi-Agent{" "}
                  <span className="text-[#9fbf8f] font-semibold">
                    Data Analyst Swarm
                  </span>
                </h1>
                <p className="text-[#c3c8bc] text-xs md:text-sm max-w-lg mx-auto leading-relaxed">
                  Provide your dataset and query guidelines. Six specialized AI agents will parse, filter, design, critique, and construct your interactive visualization dashboards.
                </p>

                {/* Agent badges */}
                <div className="flex flex-wrap justify-center gap-2 pt-4">
                  {[
                    { emoji: "🧭", label: "Router" },
                    { emoji: "🔧", label: "Data Engineer" },
                    { emoji: "🔬", label: "Scientist" },
                    { emoji: "📊", label: "Visualizer" },
                    { emoji: "🔍", label: "Critic" },
                    { emoji: "📋", label: "Assembler" },
                  ].map((agent) => (
                    <span
                      key={agent.label}
                      className="px-3 py-1.5 rounded-full bg-[#1e201d] border border-[#43483f] text-xs
                                 font-medium text-[#c3c8bc] flex items-center gap-1.5 hover:border-[#9fbf8f]/50 transition"
                    >
                      <span>{agent.emoji}</span>
                      <span>{agent.label}</span>
                    </span>
                  ))}
                </div>
              </div>

              <div className="w-full max-w-md">
                <FileUpload onUploadSuccess={(fn: string) => handleUploadSuccess(fn)} />
              </div>
            </motion.div>
          )}

          {/* STEP 2: Query Input */}
          {pageState === "query" && (
            <motion.div
              key="query"
              initial={{ opacity: 0, y: 15 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -15 }}
              className="flex flex-col items-center justify-center min-h-[60vh] gap-8 py-6 max-w-3xl mx-auto"
            >
              <div className="text-center space-y-3">
                <div className="flex items-center justify-center gap-2 text-[#9fbf8f] font-medium text-xs uppercase tracking-wider bg-[#1e201d] px-3.5 py-1.5 rounded-full border border-[#43483f]">
                  <Database size={13} />
                  <span>Dataset Loaded: {filename}</span>
                </div>
                <h2 className="font-sans text-2xl md:text-3xl font-semibold text-[#e3e3dd]">
                  Describe Your Analysis Goal
                </h2>
                <p className="text-[#c3c8bc] text-xs max-w-md mx-auto leading-relaxed">
                  Outline what trends, aggregations, or dashboards you need. The multi-agent swarm will collaborate to write the code and render ECharts.
                </p>
              </div>

              {/* Query input */}
              <div className="w-full space-y-5 bg-[#1e201d] border border-[#43483f] shadow-sm p-6 rounded-2xl">
                <div className="relative">
                  <textarea
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        handleSubmitQuery();
                      }
                    }}
                    placeholder="e.g., Show me sales trends, key KPIs, and identify top-performing categories with a forecast..."
                    rows={3}
                    className="w-full p-4 pr-12 rounded-xl bg-[#1a1c19] border border-[#43483f] text-xs text-[#e3e3dd] placeholder-[#8d9287] focus:outline-none focus:border-[#9fbf8f] transition resize-none"
                  />
                  <button
                    onClick={handleSubmitQuery}
                    disabled={!query.trim()}
                    className="absolute right-3 bottom-3.5 p-2 rounded-xl bg-[#9fbf8f] hover:bg-[#badba9] text-[#1c3713] disabled:opacity-30 disabled:cursor-not-allowed transition cursor-pointer group shadow"
                  >
                    <Zap size={14} className="group-hover:scale-110 transition-transform" />
                  </button>
                </div>

                {/* Suggested queries */}
                <div className="space-y-2">
                  <span className="text-[10px] font-bold text-[#8d9287] uppercase tracking-wider block">
                    Suggested Analysis Prompts
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {SUGGESTED_QUERIES.map((sq) => (
                      <button
                        key={sq}
                        onClick={() => setQuery(sq)}
                        className="text-left p-3 rounded-xl bg-[#1a1c19] border border-[#43483f] hover:border-[#9fbf8f]/60 hover:bg-[#292a27]/50 transition text-xs text-[#c3c8bc] hover:text-[#e3e3dd] cursor-pointer flex items-start gap-2 group"
                      >
                        <BarChart3 size={13} className="text-[#9fbf8f] shrink-0 mt-0.5 group-hover:scale-110 transition-transform" />
                        <span>{sq}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {error && (
                  <div className="text-xs text-[#ffb4ab] bg-[#93000a]/20 border border-[#ffb4ab]/30 p-3.5 rounded-xl text-center">
                    {error}
                  </div>
                )}
              </div>
            </motion.div>
          )}

          {/* STEP 3: Processing */}
          {pageState === "processing" && (
            <motion.div
              key="processing"
              initial={{ opacity: 0, y: 15 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -15 }}
              className="flex flex-col items-center gap-8 py-6 max-w-4xl mx-auto w-full"
            >
              <div className="text-center space-y-2">
                <div className="flex items-center justify-center gap-2">
                  <Loader2 size={16} className="text-[#9fbf8f] animate-spin" />
                  <h2 className="font-sans text-lg font-semibold text-[#e3e3dd]">Swarm Collaborating</h2>
                </div>
                <p className="text-xs text-[#c3c8bc] max-w-md mx-auto italic truncate">
                  &ldquo;{query}&rdquo;
                </p>
              </div>

              {/* Agent Progress */}
              <div className="w-full bg-[#1e201d] border border-[#43483f] shadow-sm p-6 rounded-2xl">
                <SwarmAgentProgress
                  messages={wsMessages}
                  progress={progress}
                  status={pipelineStatus}
                />
              </div>

              {/* Error Display */}
              {error && (
                <div className="text-xs text-[#ffb4ab] bg-[#93000a]/20 border border-[#ffb4ab]/30 p-4 rounded-xl text-center max-w-lg">
                  <p className="font-bold mb-1">Pipeline Error</p>
                  <p>{error}</p>
                  <button
                    onClick={handleBackToQuery}
                    className="mt-3 px-4 py-1.5 rounded-lg bg-[#93000a]/40 hover:bg-[#93000a]/60 text-[#ffb4ab] transition cursor-pointer text-[10px] font-bold border border-[#ffb4ab]/30"
                  >
                    Try Again
                  </button>
                </div>
              )}

              {/* Cancel */}
              {pipelineStatus !== "failed" && (
                <button
                  onClick={handleBackToQuery}
                  className="text-xs text-[#8d9287] hover:text-[#e3e3dd] transition flex items-center gap-1 cursor-pointer"
                >
                  <ArrowLeft size={12} />
                  Cancel process
                </button>
              )}
            </motion.div>
          )}

          {/* STEP 4: Dashboard */}
          {pageState === "dashboard" && dashboardConfig && (
            <motion.div
              key="dashboard"
              initial={{ opacity: 0, y: 15 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -15 }}
              className="space-y-6"
            >
              <div className="flex justify-between items-center pb-2">
                <button
                  onClick={handleBackToQuery}
                  className="flex items-center gap-1.5 text-xs font-medium text-[#c3c8bc] hover:text-[#e3e3dd] transition py-1.5 px-3 rounded-lg bg-[#1e201d] border border-[#43483f] hover:border-[#9fbf8f]/50"
                >
                  <ArrowLeft size={13} />
                  New Swarm Query
                </button>
              </div>

              <SwarmDashboard
                config={dashboardConfig}
                filename={filename}
                onFollowUp={handleFollowUp}
              />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </DashboardShell>
  );
}
