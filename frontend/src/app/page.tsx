"use client";

import { useState, useCallback, useEffect } from "react";
import dynamic from "next/dynamic";
import FileUpload from "../components/FileUpload";
import DatasetPreview from "../components/DatasetPreview";
import ChatUI from "../components/ChatUI";
import { AnalysisArtifact, generateAnalysisDashboard } from "../services/api";
import { motion, AnimatePresence } from "framer-motion";
import DashboardShell, { NavItemType } from "../components/DashboardShell";

import {
  Sparkles,
  LayoutDashboard,
  MessageSquare,
  BarChart3,
  Loader2,
  CheckCircle2,
  ArrowLeft,
  Play,
  ArrowRight,
  UploadCloud,
  X,
  Brain,
  FolderOpen,
  Settings as SettingsIcon,
  ShieldAlert,
  Download,
  Database,
  Plus,
  FileSpreadsheet,
  FileText,
} from "lucide-react";

// Lazy-load heavy components to reduce initial bundle size and improve TTI
const DashboardBuilder = dynamic(
  () => import("../components/DashboardBuilder"),
  { ssr: false, loading: () => <ComponentLoader label="Dashboard" /> },
);
const AnalysisDashboard = dynamic(
  () => import("../components/AnalysisDashboard"),
  { ssr: false, loading: () => <ComponentLoader label="Analysis Dashboard" /> },
);

function ComponentLoader({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center h-64">
      <div className="flex flex-col items-center gap-3 text-zinc-400">
        <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin theme-dark:border-blue-400" />
        <span className="text-sm font-semibold">Loading {label}...</span>
      </div>
    </div>
  );
}

export default function Home() {
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null);
  const [previewData, setPreviewData] = useState<any>(null);
  const [activeTab, setActiveTab] = useState<NavItemType>("dashboard");

  // Read URL query parameter for active navigation item
  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const tab = params.get("tab") as NavItemType;
      if (
        tab &&
        [
          "dashboard",
          "projects",
          "analytics",
          "reports",
          "files",
          "settings",
        ].includes(tab)
      ) {
        setActiveTab(tab);
      }
    }
  }, []);

  // Analysis artifacts state
  const [analysisArtifacts, setAnalysisArtifacts] = useState<
    AnalysisArtifact[]
  >([]);
  const [isGeneratingDashboard, setIsGeneratingDashboard] = useState(false);
  const [generatedDashboardData, setGeneratedDashboardData] =
    useState<any>(null);
  const [dashboardError, setDashboardError] = useState<string>("");

  const handleUploadSuccess = (filename: string, preview: any) => {
    setUploadedFilename(filename);
    setPreviewData(preview);
    setActiveTab("dashboard");
    // Reset analysis state on new upload
    setAnalysisArtifacts([]);
    setGeneratedDashboardData(null);
    setDashboardError("");
  };

  // Callback for when an analysis artifact is generated
  const handleArtifactGenerated = useCallback((artifact: AnalysisArtifact) => {
    setAnalysisArtifacts((prev) => {
      if (prev.find((a) => a.id === artifact.id)) return prev;
      return [...prev, artifact];
    });
  }, []);

  // Callback to remove an artifact from the list
  const handleRemoveArtifact = useCallback((id: string) => {
    setAnalysisArtifacts((prev) => prev.filter((art) => art.id !== id));
  }, []);

  // Generate the analysis dashboard
  const handleGenerateDashboard = async () => {
    if (!uploadedFilename || analysisArtifacts.length === 0) return;

    setIsGeneratingDashboard(true);
    setDashboardError("");

    try {
      const data = await generateAnalysisDashboard(
        uploadedFilename,
        analysisArtifacts,
      );
      setGeneratedDashboardData(data);
      setActiveTab("dashboard");
    } catch (err: any) {
      setDashboardError(err.message || "Failed to generate dashboard");
    } finally {
      setIsGeneratingDashboard(false);
    }
  };

  const handleCloseDataset = () => {
    setUploadedFilename(null);
    setPreviewData(null);
    setAnalysisArtifacts([]);
    setGeneratedDashboardData(null);
    setDashboardError("");
    setActiveTab("dashboard");
  };

  // Render a visual prompt when user clicks locked pages without uploading a CSV
  const renderLockStatePrompt = (title: string, desc: string) => (
    <div className="flex flex-col items-center justify-center min-h-[50vh] p-8 text-center bg-white theme-dark:bg-[#141416] rounded-xl border border-zinc-200 theme-dark:border-zinc-800 shadow-sm max-w-2xl mx-auto my-12 animate-in fade-in slide-in-from-bottom-4 duration-300">
      <div className="w-12 h-12 rounded-lg bg-zinc-100 text-zinc-850 dark:bg-zinc-800 dark:text-white flex items-center justify-center mb-6 border border-zinc-200 dark:border-zinc-700">
        <ShieldAlert size={22} />
      </div>
      <h3 className="text-sm font-semibold text-zinc-900 theme-dark:text-white mb-2">
        {title}
      </h3>
      <p className="text-xs text-zinc-500 theme-dark:text-zinc-400 max-w-sm mb-6 leading-relaxed">
        {desc}
      </p>
      <button
        onClick={() => setActiveTab("dashboard")}
        className="px-5 py-2.5 rounded-lg bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 shadow-sm font-semibold text-xs transition duration-300 active:scale-95 cursor-pointer flex items-center gap-2"
      >
        Go to Upload <ArrowRight size={14} />
      </button>
    </div>
  );

  return (
    <DashboardShell
      activeItem={activeTab}
      onNavItemClick={(item) => {
        if (item === "swarm") {
          window.location.href = "/swarm";
        } else {
          setActiveTab(item);
        }
      }}
      uploadedFilename={uploadedFilename}
      onCloseDataset={handleCloseDataset}
    >
      <div className="w-full">
        {/* Active Tab: DASHBOARD */}
        {activeTab === "dashboard" && (
          <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-300">
            {!uploadedFilename ? (
              // Unuploaded landing view
              <div className="space-y-12">
                {/* Hero Section */}
                <section className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center py-6">
                  <div className="lg:col-span-7 flex flex-col gap-5">
                    {/* Status Badge */}
                    <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-zinc-200 bg-zinc-100/50 w-fit text-[10px] font-bold text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 uppercase tracking-wider relative overflow-hidden">
                      <span className="w-1.5 h-1.5 rounded-full bg-blue-600 dark:bg-blue-400 animate-ping" />
                      <span>SaaS Analytics Platform</span>
                    </div>

                    <h1 className="font-display text-4xl md:text-5xl lg:text-6xl font-semibold leading-[1.15] tracking-tight text-zinc-900 theme-dark:text-white">
                      Turn Complex Data <br />
                      <span>into </span>
                      <span className="text-blue-600 theme-dark:text-blue-400 font-semibold">
                        Concrete Clarity.
                      </span>
                    </h1>

                    <p className="font-body text-sm text-zinc-550 theme-dark:text-zinc-400 max-w-xl leading-relaxed">
                      Ingest your most complex spreadsheets and datasets.
                      Instantly build high-fidelity interactive reports, compute
                      metrics, and query insights in plain English.
                    </p>

                    <div className="flex items-center gap-4 pt-2">
                      <button
                        onClick={() =>
                          document.getElementById("file-upload-input")?.click()
                        }
                        className="bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 px-6 py-3 rounded-lg font-body font-semibold text-xs transition duration-300 shadow-sm active:scale-95 cursor-pointer flex items-center gap-2"
                      >
                        Start Analyzing <Plus size={14} />
                      </button>
                      <button
                        onClick={() => setActiveTab("projects")}
                        className="bg-white hover:bg-zinc-50 text-zinc-800 px-6 py-3 rounded-lg font-body font-semibold text-xs border border-zinc-200 shadow-sm transition duration-300 active:scale-95 flex items-center gap-2 cursor-pointer theme-dark:bg-[#141416] theme-dark:text-white theme-dark:border-zinc-800"
                      >
                        <FolderOpen size={14} />
                        <span>Browse Projects</span>
                      </button>
                    </div>
                  </div>

                  <div className="lg:col-span-5 relative w-full">
                    <div className="p-6 bg-white border border-zinc-200 shadow-sm rounded-xl theme-dark:bg-[#141416] theme-dark:border-zinc-800">
                      <FileUpload onUploadSuccess={handleUploadSuccess} />
                    </div>
                  </div>
                </section>

                {/* KPI/Stats Highlights */}
                <section className="grid grid-cols-2 md:grid-cols-4 gap-5">
                  {[
                    {
                      value: "50+",
                      label: "Formats Supported",
                      desc: "CSV, XLSX, TSV, Parquet & JSON",
                    },
                    {
                      value: "2.4s",
                      label: "Average Parser speed",
                      desc: "Upload to visual workspace",
                    },
                    {
                      value: "99.99%",
                      label: "Uptime SLA",
                      desc: "Reliable pipeline computing",
                    },
                    {
                      value: "10K+",
                      label: "Active Analysts",
                      desc: "Globally and scaling",
                    },
                  ].map((stat, idx) => (
                    <div
                      key={idx}
                      className="p-5 rounded-xl bg-white border border-zinc-200 shadow-sm hover:border-zinc-300 transition-all duration-300 theme-dark:bg-[#141416] theme-dark:border-zinc-855"
                    >
                      <span className="font-mono text-2xl md:text-3xl font-semibold text-zinc-900 theme-dark:text-white block mb-0.5">
                        {stat.value}
                      </span>
                      <span className="font-body text-xs font-semibold text-zinc-700 theme-dark:text-zinc-200 block">
                        {stat.label}
                      </span>
                      <span className="font-body text-[10px] text-zinc-400 block mt-0.5">
                        {stat.desc}
                      </span>
                    </div>
                  ))}
                </section>

                {/* Features Grid */}
                <section className="space-y-6 pt-6">
                  <div className="text-center space-y-2">
                    <span className="text-[10px] font-semibold text-zinc-650 theme-dark:text-zinc-300 uppercase tracking-wide bg-zinc-150 theme-dark:bg-zinc-800 px-3 py-1 rounded-full">
                      Product Capabilities
                    </span>
                    <h2 className="text-xl font-semibold tracking-tight text-zinc-900 theme-dark:text-white">
                      Built for Modern Analytics Workflow
                    </h2>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
                    {[
                      {
                        title: "Visual Dashboarding",
                        desc: "Generate full executive analytics summaries with a single click. Drill down into correlations and histograms.",
                        icon: LayoutDashboard,
                      },
                      {
                        title: "Conversational AI Sandbox",
                        desc: "Query your datasets using natural language. The AI cleans columns, writes Python scripts, and returns high-res plots.",
                        icon: MessageSquare,
                      },
                      {
                        title: "Automated Critiques",
                        desc: "Six collaborative agents inspect files, review outliers, check metrics, and alert you of data anomalies.",
                        icon: Brain,
                      },
                    ].map((feat, i) => {
                      const Icon = feat.icon;
                      return (
                        <div
                          key={i}
                          className="p-6 rounded-xl bg-white border border-zinc-200 shadow-sm flex flex-col gap-4 theme-dark:bg-[#141416] theme-dark:border-zinc-800"
                        >
                          <div className="w-9 h-9 rounded-lg bg-zinc-100 theme-dark:bg-zinc-800 flex items-center justify-center text-zinc-800 theme-dark:text-zinc-200">
                            <Icon size={16} />
                          </div>
                          <h3 className="font-display font-semibold text-sm text-zinc-800 theme-dark:text-white">
                            {feat.title}
                          </h3>
                          <p className="text-xs text-zinc-550 leading-relaxed dark:text-zinc-400">
                            {feat.desc}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                </section>
              </div>
            ) : (
              // Active Dashboard Platform View
              <div className="space-y-6">
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-white theme-dark:bg-[#141416] p-5 rounded-xl border border-zinc-200 theme-dark:border-zinc-800 shadow-sm">
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-lg bg-zinc-100 text-zinc-850 dark:bg-zinc-800 dark:text-zinc-100 flex items-center justify-center border border-zinc-200 dark:border-zinc-700">
                      <Database size={15} />
                    </div>
                    <div>
                      <h2 className="text-sm font-semibold text-zinc-900 theme-dark:text-white">
                        {uploadedFilename}
                      </h2>
                      <p className="text-[10px] text-zinc-550 mt-0.5">
                        Dataset is fully parsed and loaded in the secure
                        sandbox.
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() => setActiveTab("analytics")}
                      className="px-4 py-2 bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-955 dark:hover:bg-zinc-200 rounded-lg text-xs font-semibold transition hover:shadow-sm cursor-pointer flex items-center gap-1.5"
                    >
                      <MessageSquare size={13} />
                      Chat with Data
                    </button>
                    <button
                      onClick={handleCloseDataset}
                      className="px-4 py-2 border border-red-200 hover:bg-red-50 text-red-500 rounded-lg text-xs font-semibold transition cursor-pointer theme-dark:border-red-900/35 theme-dark:hover:bg-red-950/20"
                    >
                      Close Project
                    </button>
                  </div>
                </div>

                {generatedDashboardData ? (
                  <div className="space-y-4">
                    <div className="flex justify-between items-center">
                      <button
                        onClick={() => setGeneratedDashboardData(null)}
                        className="flex items-center gap-1.5 text-xs font-bold text-zinc-500 hover:text-zinc-800 transition py-1.5 px-3 rounded-lg hover:bg-zinc-100 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800/40"
                      >
                        <ArrowLeft size={13} />
                        Rebuild Custom Layout
                      </button>
                    </div>
                    <AnalysisDashboard
                      data={generatedDashboardData}
                      filename={uploadedFilename}
                      onClose={handleCloseDataset}
                    />
                  </div>
                ) : (
                  <DashboardBuilder
                    filename={uploadedFilename}
                    previewData={previewData}
                  />
                )}
              </div>
            )}
          </div>
        )}

        {/* Active Tab: PROJECTS */}
        {activeTab === "projects" && (
          <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-300">
            <div className="flex justify-between items-center pb-4 border-b border-zinc-200 theme-dark:border-zinc-800">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 theme-dark:text-white">
                  Workspace Projects
                </h1>
                <p className="text-xs text-zinc-500 mt-0.5">
                  List of active data analysis files and uploaded sandboxes.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {uploadedFilename ? (
                <div className="p-5 bg-white border border-zinc-200 shadow-sm rounded-xl theme-dark:bg-[#141416] theme-dark:border-zinc-800 flex flex-col gap-4 relative overflow-hidden">
                  <div className="flex justify-between items-start">
                    <div className="w-9 h-9 rounded-lg bg-zinc-100 text-zinc-900 theme-dark:bg-zinc-800 theme-dark:text-zinc-100 flex items-center justify-center">
                      <FileSpreadsheet size={16} />
                    </div>
                    <span className="px-2.5 py-0.5 rounded-full bg-blue-500/10 text-blue-600 text-[9px] font-bold uppercase tracking-wider dark:text-blue-400">
                      Active
                    </span>
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-zinc-900 theme-dark:text-white truncate">
                      {uploadedFilename}
                    </h3>
                    <p className="text-[10px] text-zinc-500 mt-0.5">
                      Uploaded recently • {previewData?.data?.length || 0} rows
                      parsed
                    </p>
                  </div>
                  <div className="flex gap-2 mt-2">
                    <button
                      onClick={() => setActiveTab("analytics")}
                      className="flex-1 py-2 bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 rounded-lg text-xs font-semibold hover:shadow-sm transition text-center"
                    >
                      Open Analytics
                    </button>
                    <button
                      onClick={handleCloseDataset}
                      className="py-2 px-3 border border-red-200 text-red-500 rounded-lg text-xs font-semibold hover:bg-red-50 transition theme-dark:border-red-900/30 theme-dark:hover:bg-red-950/20"
                    >
                      Close
                    </button>
                  </div>
                </div>
              ) : (
                <div className="p-5 bg-white border border-zinc-200 rounded-xl theme-dark:bg-[#141416] theme-dark:border-zinc-800 flex flex-col gap-4 items-center justify-center text-center py-10 shadow-sm">
                  <div className="w-10 h-10 rounded-full bg-zinc-100 theme-dark:bg-zinc-800 text-zinc-400 flex items-center justify-center">
                    <FileSpreadsheet size={18} />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-zinc-900 theme-dark:text-white">
                      No active CSV files
                    </h3>
                    <p className="text-[10px] text-zinc-500 mt-1 max-w-[200px]">
                      Upload a spreadsheet on the main Dashboard to open a
                      project.
                    </p>
                  </div>
                  <button
                    onClick={() => setActiveTab("dashboard")}
                    className="mt-2 px-4 py-2 bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 text-xs font-semibold rounded-lg shadow-sm"
                  >
                    Upload CSV
                  </button>
                </div>
              )}

              {/* Mock items */}
              <div className="p-5 bg-white border border-zinc-200 rounded-xl theme-dark:bg-[#141416]/40 theme-dark:border-zinc-800/60 opacity-60 flex flex-col gap-4 shadow-sm">
                <div className="flex justify-between items-start">
                  <div className="w-9 h-9 rounded-lg bg-zinc-100 flex items-center justify-center text-zinc-450 dark:bg-zinc-800">
                    <FileSpreadsheet size={16} />
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-500 text-[9px] font-bold uppercase tracking-wider dark:bg-zinc-800/50">
                    Archived
                  </span>
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-zinc-900 theme-dark:text-zinc-300 truncate">
                    Q2_Sales_Report.csv
                  </h3>
                  <p className="text-[10px] text-zinc-500 mt-0.5 font-mono">
                    Archived 2 days ago • 1,240 rows
                  </p>
                </div>
                <div className="text-left mt-2">
                  <span className="text-[10px] text-zinc-500 italic">
                    Read-only repository
                  </span>
                </div>
              </div>

              <div className="p-5 bg-white border border-zinc-200 rounded-xl theme-dark:bg-[#141416]/40 theme-dark:border-zinc-800/60 opacity-60 flex flex-col gap-4 shadow-sm">
                <div className="flex justify-between items-start">
                  <div className="w-9 h-9 rounded-lg bg-zinc-100 flex items-center justify-center text-zinc-450 dark:bg-zinc-800">
                    <FileSpreadsheet size={16} />
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-500 text-[9px] font-bold uppercase tracking-wider dark:bg-zinc-800/50">
                    Archived
                  </span>
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-zinc-900 theme-dark:text-zinc-300 truncate">
                    marketing_campaign_dataset.csv
                  </h3>
                  <p className="text-[10px] text-zinc-500 mt-0.5 font-mono">
                    Archived 1 week ago • 4,500 rows
                  </p>
                </div>
                <div className="text-left mt-2">
                  <span className="text-[10px] text-zinc-500 italic">
                    Read-only repository
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Active Tab: ANALYTICS */}
        {activeTab === "analytics" && (
          <div className="w-full">
            {uploadedFilename ? (
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch w-full animate-in fade-in duration-300">
                {/* Left Column: Chat Container */}
                <div className="lg:col-span-8 flex flex-col h-[calc(100vh-220px)] min-h-[500px]">
                  <ChatUI
                    filename={uploadedFilename}
                    onArtifactGenerated={handleArtifactGenerated}
                  />
                </div>

                {/* Right Column: Dashboard Workspace Panel */}
                <div className="lg:col-span-4 flex flex-col bg-white border border-zinc-200 shadow-sm p-5 rounded-xl theme-dark:bg-[#141416] theme-dark:border-zinc-800 h-[calc(100vh-220px)] min-h-[500px] overflow-hidden">
                  <div className="flex items-center gap-2.5 border-b border-zinc-100 theme-dark:border-zinc-800 pb-4 mb-4">
                    <div className="p-1.5 rounded-lg bg-zinc-100 text-zinc-800 theme-dark:bg-zinc-800 theme-dark:text-zinc-200 border border-zinc-200 theme-dark:border-zinc-700">
                      <Sparkles
                        size={14}
                        className="text-blue-600 theme-dark:text-blue-400 animate-pulse"
                      />
                    </div>
                    <div>
                      <h3 className="font-display text-xs font-bold text-zinc-800 theme-dark:text-white uppercase tracking-wider">
                        Dashboard Workspace
                      </h3>
                      <p className="text-[10px] text-zinc-500 mt-0.5">
                        Collect visual charts & tables to build dashboards.
                      </p>
                    </div>
                  </div>

                  {/* Scrollable list of collected items */}
                  <div className="flex-1 overflow-y-auto pr-1 space-y-3.5 custom-scrollbar">
                    {dashboardError && (
                      <div className="text-xs text-red-500 bg-red-50 border border-red-200 p-3 rounded-lg text-center">
                        {dashboardError}
                      </div>
                    )}

                    {analysisArtifacts.length === 0 ? (
                      <div className="text-center py-12 px-4 space-y-3 flex flex-col items-center justify-center h-full">
                        <div className="w-10 h-10 rounded-full bg-zinc-50 theme-dark:bg-zinc-900 border border-zinc-200 theme-dark:border-zinc-800 flex items-center justify-center text-zinc-400">
                          <LayoutDashboard size={16} />
                        </div>
                        <div className="space-y-1">
                          <p className="text-xs font-semibold text-zinc-700 theme-dark:text-zinc-200">
                            No artifacts collected yet
                          </p>
                          <p className="text-[10px] text-zinc-500 leading-relaxed max-w-[200px] mx-auto">
                            Ask questions in the chat to automatically generate
                            visual artifacts.
                          </p>
                        </div>
                      </div>
                    ) : (
                      <div className="space-y-2.5">
                        <span className="text-[9px] font-bold text-zinc-500 uppercase tracking-wider">
                          Collected Artifacts ({analysisArtifacts.length})
                        </span>

                        <div className="space-y-2">
                          {analysisArtifacts.map((art) => (
                            <div
                              key={art.id}
                              className="flex items-center justify-between gap-3 p-3 rounded-lg bg-zinc-50 border border-zinc-200 hover:bg-zinc-100 hover:border-zinc-300 transition-all duration-200 group theme-dark:bg-zinc-900 theme-dark:border-zinc-800"
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                <div className="shrink-0 p-1.5 rounded-lg bg-white theme-dark:bg-zinc-800 border border-zinc-200 theme-dark:border-zinc-700">
                                  {art.type === "chart" ||
                                  art.type === "plotly_chart" ||
                                  art.type === "image_chart" ? (
                                    <BarChart3
                                      size={13}
                                      className="text-zinc-700 dark:text-zinc-300"
                                    />
                                  ) : art.type === "table" ? (
                                    <LayoutDashboard
                                      size={13}
                                      className="text-zinc-700 dark:text-zinc-300"
                                    />
                                  ) : (
                                    <MessageSquare
                                      size={13}
                                      className="text-zinc-700 dark:text-zinc-300"
                                    />
                                  )}
                                </div>
                                <div className="min-w-0">
                                  <p
                                    className="text-xs font-semibold text-zinc-800 theme-dark:text-zinc-100 truncate max-w-[150px] sm:max-w-[180px] lg:max-w-[140px] xl:max-w-[170px]"
                                    title={art.title}
                                  >
                                    {art.title}
                                  </p>
                                  <p className="text-[9px] text-zinc-500 font-mono capitalize mt-0.5">
                                    {art.type.replace("_", " ")}
                                  </p>
                                </div>
                              </div>

                              <button
                                onClick={() => handleRemoveArtifact(art.id)}
                                className="p-1 rounded text-zinc-400 hover:text-red-500 hover:bg-red-50 transition opacity-0 group-hover:opacity-100 focus:opacity-100 cursor-pointer"
                                title="Remove artifact"
                              >
                                <X size={12} />
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Actions Footer */}
                  {analysisArtifacts.length > 0 && (
                    <div className="mt-4 pt-4 border-t border-zinc-150 theme-dark:border-zinc-800 space-y-3">
                      <button
                        onClick={handleGenerateDashboard}
                        disabled={isGeneratingDashboard}
                        className={`
                          w-full flex items-center justify-center gap-2 px-5 py-3 rounded-lg font-semibold text-xs
                          transition-all duration-300 shadow-sm cursor-pointer
                          ${
                            isGeneratingDashboard
                              ? "bg-zinc-200 text-zinc-450 cursor-wait dark:bg-zinc-800"
                              : "bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
                          }
                        `}
                      >
                        {isGeneratingDashboard ? (
                          <>
                            <div className="w-3.5 h-3.5 border-2 border-zinc-400 border-t-transparent rounded-full animate-spin" />
                            <span>Generating Dashboard...</span>
                          </>
                        ) : (
                          <>
                            <Sparkles size={14} className="animate-pulse" />
                            <span>Generate Executive Dashboard</span>
                          </>
                        )}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ) : (
              renderLockStatePrompt(
                "Analytics is Locked",
                "You must upload a CSV file to begin running visual queries and executing Python scripts inside the sandbox.",
              )
            )}
          </div>
        )}

        {/* Active Tab: REPORTS */}
        {activeTab === "reports" && (
          <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-300">
            {uploadedFilename ? (
              <div className="space-y-6">
                <div className="flex justify-between items-center pb-4 border-b border-zinc-200 theme-dark:border-zinc-800">
                  <div>
                    <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 theme-dark:text-white">
                      Reports Panel
                    </h1>
                    <p className="text-xs text-zinc-550 mt-0.5">
                      Consolidated executive summaries and print-ready pdf
                      layouts.
                    </p>
                  </div>
                  {generatedDashboardData && (
                    <button
                      onClick={() => window.print()}
                      className="px-4 py-2 border border-zinc-200 text-zinc-700 bg-white hover:bg-zinc-50 font-semibold text-xs rounded-lg shadow-sm cursor-pointer flex items-center gap-1.5 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-zinc-300"
                    >
                      <Download size={13} />
                      Export PDF
                    </button>
                  )}
                </div>

                {generatedDashboardData ? (
                  <div className="p-6 bg-white border border-zinc-200 rounded-xl theme-dark:bg-[#141416] theme-dark:border-zinc-800 space-y-6 shadow-sm">
                    <div className="space-y-2 border-b border-zinc-150 theme-dark:border-zinc-850 pb-4">
                      <h2 className="text-base font-semibold text-zinc-900 theme-dark:text-white">
                        Executive Report Summary
                      </h2>
                      <p className="text-xs text-zinc-500">
                        Auto-generated narrative insights of your active
                        sandbox.
                      </p>
                    </div>

                    <div className="text-xs font-medium text-zinc-700 theme-dark:text-zinc-300 leading-relaxed bg-zinc-50 theme-dark:bg-zinc-900/40 p-5 rounded-lg border border-zinc-200 theme-dark:border-zinc-800 italic">
                      {generatedDashboardData.executiveSummary ||
                        "No narrative executive summary generated yet. Chat with your dataset to gather insights."}
                    </div>

                    <div className="space-y-3">
                      <h3 className="text-[10px] font-bold uppercase tracking-wider text-zinc-500">
                        Key Recommendations
                      </h3>
                      <ul className="space-y-2.5">
                        {generatedDashboardData.recommendations?.map(
                          (rec: string, idx: number) => (
                            <li
                              key={idx}
                              className="text-xs text-zinc-600 theme-dark:text-zinc-400 flex items-start gap-2"
                            >
                              <span className="w-1.5 h-1.5 rounded-full bg-zinc-800 theme-dark:bg-zinc-200 mt-1.5 shrink-0" />
                              <span>{rec}</span>
                            </li>
                          ),
                        ) || (
                          <span className="text-xs text-zinc-450 italic">
                            No recommendations extracted yet.
                          </span>
                        )}
                      </ul>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col items-center justify-center p-12 text-center bg-white theme-dark:bg-[#141416] border border-zinc-200 theme-dark:border-zinc-800 rounded-xl shadow-sm">
                    <FileText size={32} className="text-zinc-400 mb-4" />
                    <h3 className="text-xs font-semibold text-zinc-900 theme-dark:text-zinc-200">
                      No report generated
                    </h3>
                    <p className="text-xs text-zinc-500 max-w-sm mt-1 leading-relaxed">
                      To generate a report, click the &ldquo;Generate Executive
                      Dashboard&rdquo; button inside the Analytics chat sidebar
                      after collecting charts.
                    </p>
                  </div>
                )}
              </div>
            ) : (
              renderLockStatePrompt(
                "Reports is Locked",
                "You must load a CSV and assemble some charts inside the Analytics panel to compile executive summaries.",
              )
            )}
          </div>
        )}

        {/* Active Tab: FILES */}
        {activeTab === "files" && (
          <div className="w-full">
            {uploadedFilename && previewData ? (
              <div className="space-y-6 animate-in fade-in duration-300">
                <div className="pb-4 border-b border-zinc-200 theme-dark:border-zinc-800">
                  <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 theme-dark:text-white">
                    Active Spreadsheet
                  </h1>
                  <p className="text-xs text-zinc-550 mt-0.5">
                    Explore parsed lines and search values within column fields.
                  </p>
                </div>
                <div className="h-[calc(100vh-260px)] min-h-[450px]">
                  <DatasetPreview previewData={previewData} />
                </div>
              </div>
            ) : (
              renderLockStatePrompt(
                "Files Explorer is Locked",
                "Please upload a spreadsheet first to view its rows, filter values, and explore attribute names.",
              )
            )}
          </div>
        )}

        {/* Active Tab: SETTINGS */}
        {activeTab === "settings" && (
          <div className="space-y-6 max-w-3xl mx-auto animate-in fade-in slide-in-from-bottom-4 duration-300">
            <div className="pb-4 border-b border-zinc-200 theme-dark:border-zinc-800">
              <h1 className="text-2xl font-semibold tracking-tight text-zinc-900 theme-dark:text-white">
                Application Settings
              </h1>
              <p className="text-xs text-zinc-550 mt-0.5">
                Configure model configurations, workspace theme preferences, and
                API integrations.
              </p>
            </div>

            <div className="bg-white border border-zinc-200 rounded-xl shadow-sm p-6 space-y-6 theme-dark:bg-[#141416] theme-dark:border-zinc-800">
              {/* Sandbox Model Select */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-zinc-500 uppercase tracking-wider">
                  Data Analyst Agent Model
                </label>
                <select
                  defaultValue="sonnet"
                  className="w-full px-4 py-3 bg-zinc-50 text-zinc-800 placeholder-zinc-400 rounded-lg border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-blue-600/20 text-xs font-semibold theme-dark:bg-zinc-900 theme-dark:text-white theme-dark:border-zinc-800"
                >
                  <option value="sonnet">
                    Claude 3.5 Sonnet (Recommended)
                  </option>
                  <option value="gemini-flash">Gemini 3.5 Flash (Fast)</option>
                  <option value="gpt-4o">GPT-4o (Standard)</option>
                </select>
              </div>

              {/* API Integration Key */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-zinc-500 uppercase tracking-wider">
                  OpenAI API Key (Optional)
                </label>
                <div className="relative">
                  <input
                    type="password"
                    placeholder="sk-••••••••••••••••••••••••"
                    className="w-full px-4 py-3 bg-zinc-50 text-zinc-850 placeholder-zinc-400 rounded-lg border border-zinc-200 focus:outline-none focus:ring-2 focus:ring-blue-600/20 text-xs font-semibold theme-dark:bg-zinc-900 theme-dark:text-white theme-dark:border-zinc-800"
                  />
                </div>
                <p className="text-[10px] text-zinc-500 font-mono">
                  Used for running custom prompt endpoints if needed.
                </p>
              </div>

              {/* Workspace Theme Preference */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-zinc-500 uppercase tracking-wider">
                  Design Aesthetics Theme
                </label>
                <div className="grid grid-cols-2 gap-4">
                  <button
                    onClick={() => {
                      document.documentElement.classList.remove("theme-dark");
                      localStorage.setItem("theme", "light");
                    }}
                    className="p-4 rounded-xl border border-zinc-200 hover:border-zinc-300 text-left bg-zinc-50 text-zinc-800 text-xs font-bold flex flex-col gap-1 transition-all theme-dark:bg-zinc-900 theme-dark:text-zinc-300 theme-dark:border-zinc-800"
                  >
                    <span>☀ Brand Light Theme</span>
                    <span className="text-[10px] font-normal text-zinc-500">
                      Default clean white and neutral gray layouts.
                    </span>
                  </button>
                  <button
                    onClick={() => {
                      document.documentElement.classList.add("theme-dark");
                      localStorage.setItem("theme", "dark");
                    }}
                    className="p-4 rounded-xl border border-zinc-800 text-left bg-zinc-900 text-white text-xs font-bold flex flex-col gap-1 transition-all"
                  >
                    <span>🌙 Zinc Dark Theme</span>
                    <span className="text-[10px] font-normal text-zinc-400">
                      Deep dark neutral zinc #09090b layouts.
                    </span>
                  </button>
                </div>
              </div>

              <div className="pt-4 border-t border-zinc-150 theme-dark:border-zinc-800 flex justify-end">
                <button
                  onClick={() => alert("Settings saved successfully!")}
                  className="px-5 py-2.5 bg-zinc-900 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 font-semibold text-xs rounded-lg shadow-sm cursor-pointer"
                >
                  Save Configurations
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </DashboardShell>
  );
}
