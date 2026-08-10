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
  const [pipelineStatus, setPipelineStatus] = useState<
    "queued" | "running" | "completed" | "failed"
  >("queued");
  const [dashboardConfig, setDashboardConfig] =
    useState<DashboardConfig | null>(null);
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
        options: {
          dashboard_style: "grid",
          theme: "dark",
        } as SwarmAnalyzeOptions,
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
        },
      );

      wsCleanupRef.current = cleanup;
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Failed to submit analysis",
      );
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

        const cleanup = connectSwarmWebSocket(response.job_id, (msg) => {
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
        });
        wsCleanupRef.current?.();
        wsCleanupRef.current = cleanup;
      } catch (err: unknown) {
        setError(
          err instanceof Error ? err.message : "Failed to submit follow-up",
        );
      }
    },
    [jobId],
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
                  <div className="p-3 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-600">
                    <Brain size={32} />
                  </div>
                </div>
                <h1 className="font-display text-3xl md:text-4xl font-extrabold tracking-tight text-slate-900 theme-dark:text-white">
                  Multi-Agent{" "}
                  <span className="bg-gradient-to-r from-indigo-600 via-purple-600 to-indigo-400 bg-clip-text text-transparent">
                    Data Analyst Swarm
                  </span>
                </h1>
                <p className="text-slate-500 theme-dark:text-slate-400 text-xs md:text-sm max-w-lg mx-auto leading-relaxed">
                  Provide your dataset and query guidelines. Six specialized AI
                  agents will parse, filter, design, critique, and construct
                  your interactive visualization dashboards.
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
                      className="px-2.5 py-1 rounded-full bg-slate-100 theme-dark:bg-[#013e37]/20 border border-slate-200 theme-dark:border-teal-900/30 text-[10px]
                                 font-semibold text-slate-600 theme-dark:text-slate-300 flex items-center gap-1.5"
                    >
                      <span>{agent.emoji}</span>
                      <span>{agent.label}</span>
                    </span>
                  ))}
                </div>
              </div>

              <div className="w-full max-w-md bg-white theme-dark:bg-[#013e37]/15 p-6 rounded-3xl border border-slate-200 theme-dark:border-teal-900/25 shadow-md">
                <FileUpload
                  onUploadSuccess={(fn: string) => handleUploadSuccess(fn)}
                />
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
                <div className="flex items-center justify-center gap-2 text-emerald-600 font-bold text-xs uppercase tracking-widest bg-emerald-50 theme-dark:bg-[#013e37]/25 px-3 py-1.5 rounded-full border border-emerald-100 theme-dark:border-teal-900/30">
                  <Database size={13} />
                  <span>Dataset Loaded: {filename}</span>
                </div>
                <h2 className="font-display text-2xl md:text-3xl font-bold text-slate-800 theme-dark:text-white">
                  Describe Your Analysis Goal
                </h2>
                <p className="text-slate-500 theme-dark:text-slate-400 text-xs max-w-md mx-auto leading-relaxed">
                  Outline what trends, aggregations, or dashboards you need. The
                  multi-agent swarm will collaborate to write the code and
                  render ECharts.
                </p>
              </div>

              {/* Query input */}
              <div className="w-full space-y-5 bg-white border border-slate-200 shadow-sm p-6 rounded-3xl theme-dark:bg-[#013e37]/15 theme-dark:border-teal-900/30">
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
                    className="w-full p-4 pr-12 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#013e37]/20 transition resize-none theme-dark:bg-[#013e37]/25 theme-dark:text-white theme-dark:border-[#013e37]/45"
                  />
                  <button
                    onClick={handleSubmitQuery}
                    disabled={!query.trim()}
                    className="absolute right-3 bottom-3.5 p-2 rounded-xl bg-[#013e37] hover:bg-[#012622] text-[#ffefb3] disabled:opacity-30 disabled:cursor-not-allowed transition cursor-pointer group shadow"
                  >
                    <Zap
                      size={14}
                      className="group-hover:scale-110 transition-transform"
                    />
                  </button>
                </div>

                {/* Suggested queries */}
                <div className="space-y-2">
                  <span className="text-[9px] font-bold text-slate-400 uppercase tracking-wider block">
                    Suggested Analysis Prompts
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {SUGGESTED_QUERIES.map((sq) => (
                      <button
                        key={sq}
                        onClick={() => setQuery(sq)}
                        className="text-left p-3 rounded-xl bg-slate-50 border border-slate-200/80 hover:bg-slate-100 hover:border-slate-300 transition text-xs text-slate-600 hover:text-slate-900 cursor-pointer flex items-start gap-2 group theme-dark:bg-[#013e37]/10 theme-dark:border-teal-900/35 theme-dark:text-slate-350 theme-dark:hover:text-white"
                      >
                        <BarChart3
                          size={13}
                          className="text-indigo-500 shrink-0 mt-0.5 group-hover:scale-115 transition-transform"
                        />
                        <span>{sq}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {error && (
                  <div className="text-xs text-red-500 bg-red-50 border border-red-200 p-3.5 rounded-xl text-center">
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
                  <Loader2
                    size={16}
                    className="text-[#013e37] theme-dark:text-[#ffefb3] animate-spin"
                  />
                  <h2 className="font-display text-lg font-bold text-slate-800 theme-dark:text-white">
                    Swarm Collaborating
                  </h2>
                </div>
                <p className="text-xs text-slate-400 max-w-md mx-auto italic truncate">
                  &ldquo;{query}&rdquo;
                </p>
              </div>

              {/* Agent Progress */}
              <div className="w-full bg-white border border-slate-200 shadow-sm p-6 rounded-3xl theme-dark:bg-[#013e37]/15 theme-dark:border-teal-900/35">
                <SwarmAgentProgress
                  messages={wsMessages}
                  progress={progress}
                  status={pipelineStatus}
                />
              </div>

              {/* Error Display */}
              {error && (
                <div className="text-xs text-red-500 bg-red-50 border border-red-200 p-4 rounded-xl text-center max-w-lg">
                  <p className="font-bold mb-1">Pipeline Error</p>
                  <p>{error}</p>
                  <button
                    onClick={handleBackToQuery}
                    className="mt-3 px-4 py-1.5 rounded-lg bg-red-100 hover:bg-red-200 text-red-700 transition cursor-pointer text-[10px] font-bold border border-red-200"
                  >
                    Try Again
                  </button>
                </div>
              )}

              {/* Cancel */}
              {pipelineStatus !== "failed" && (
                <button
                  onClick={handleBackToQuery}
                  className="text-xs text-slate-400 hover:text-slate-600 transition flex items-center gap-1 cursor-pointer"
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
                  className="flex items-center gap-1 text-xs font-bold text-slate-500 hover:text-slate-800 transition py-1.5 px-3 rounded-lg hover:bg-slate-100 theme-dark:text-slate-400 theme-dark:hover:bg-[#013e37]/20"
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
