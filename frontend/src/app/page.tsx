"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import dynamic from "next/dynamic";
import FileUpload from "../components/FileUpload";
import DatasetPreview from "../components/DatasetPreview";
import ChatUI from "../components/ChatUI";
import ExportModal from "../components/ExportModal";
import { AnalysisArtifact, generateAnalysisDashboard, loadSampleCSV } from "../services/api";

import DashboardShell, { NavItemType } from "../components/DashboardShell";

import {
  Sparkles,
  LayoutDashboard,
  MessageSquare,
  BarChart3,
  ArrowLeft,
  ArrowRight,
  X,
  Brain,
  FolderOpen,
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
  { ssr: false, loading: () => <ComponentLoader label="Dashboard" /> }
);
const AnalysisDashboard = dynamic(
  () => import("../components/AnalysisDashboard"),
  { ssr: false, loading: () => <ComponentLoader label="Analysis Dashboard" /> }
);
const DataCleaningWorkspace = dynamic(
  () => import("../components/DataCleaningWorkspace"),
  { ssr: false, loading: () => <ComponentLoader label="Data Cleaning Workspace" /> }
);

function ComponentLoader({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-center h-64">
      <div className="flex flex-col items-center gap-3 text-[#c3c8bc]">
        <div className="w-8 h-8 border-2 border-[#9fbf8f] border-t-transparent rounded-full animate-spin" />
        <span className="text-sm font-medium">Loading {label}...</span>
      </div>
    </div>
  );
}

export default function Home() {
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null);
  const [cleanedFilename, setCleanedFilename] = useState<string | null>(null);
  const [cleaningPythonCode, setCleaningPythonCode] = useState<string>("");
  const [cleaningHistory, setCleaningHistory] = useState<any[]>([]);
  const [dataQualityReport, setDataQualityReport] = useState<any>(null);
  const [previewData, setPreviewData] = useState<any>(null);
  const [activeTab, setActiveTab] = useState<NavItemType>("dashboard");

  // Read URL query parameter for active navigation item
  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const tab = params.get("tab") as NavItemType;
      if (tab && ["dashboard", "cleaning", "projects", "analytics", "reports", "files", "settings"].includes(tab)) {
        setActiveTab(tab);
      }
    }
  }, []);

  // Analysis artifacts state
  const [analysisArtifacts, setAnalysisArtifacts] = useState<AnalysisArtifact[]>([]);
  const [isGeneratingDashboard, setIsGeneratingDashboard] = useState(false);
  const [generatedDashboardData, setGeneratedDashboardData] = useState<any>(null);
  const [dashboardError, setDashboardError] = useState<string>("");
  const [isExportModalOpen, setIsExportModalOpen] = useState<boolean>(false);
  const [isDashboardDrawerOpen, setIsDashboardDrawerOpen] = useState<boolean>(false);

  // ── Resizable AI Analyst Chat Workspace State ─────────────────────────────
  const [chatWidthPct, setChatWidthPct] = useState<number>(60);
  const [isFullChatMode, setIsFullChatMode] = useState<boolean>(false);
  const [isDraggingWorkspace, setIsDraggingWorkspace] = useState<boolean>(false);
  const [mobileAnalyticsTab, setMobileAnalyticsTab] = useState<"chat" | "dashboard">("chat");

  const workspaceContainerRef = useRef<HTMLDivElement>(null);

  // Restore saved width from localStorage on initial render
  useEffect(() => {
    if (typeof window !== "undefined") {
      const savedWidth = localStorage.getItem("lumiq_chat_width_pct");
      if (savedWidth) {
        const parsed = parseFloat(savedWidth);
        if (!isNaN(parsed) && parsed >= 45 && parsed <= 75) {
          setChatWidthPct(parsed);
        }
      }
    }
  }, []);

  const handleSetChatWidthPct = useCallback((width: number) => {
    const clamped = Math.max(45, Math.min(75, width));
    setChatWidthPct(clamped);
    setIsFullChatMode(false);
    if (typeof window !== "undefined") {
      localStorage.setItem("lumiq_chat_width_pct", clamped.toString());
    }
  }, []);

  const handleToggleFullChatMode = useCallback(() => {
    setIsFullChatMode((prev) => !prev);
  }, []);

  // Drag listeners for panel resizing
  const handleMouseDownResize = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    setIsDraggingWorkspace(true);
  }, []);

  const handleTouchStartResize = useCallback(() => {
    setIsDraggingWorkspace(true);
  }, []);

  useEffect(() => {
    if (!isDraggingWorkspace) return;

    const handleMouseMove = (e: MouseEvent | TouchEvent) => {
      if (!workspaceContainerRef.current) return;
      const clientX = "touches" in e ? e.touches[0].clientX : e.clientX;
      const rect = workspaceContainerRef.current.getBoundingClientRect();
      if (rect.width === 0) return;

      const rawPct = ((clientX - rect.left) / rect.width) * 100;
      // Clamp Chat between 45% and 75%
      const clampedPct = Math.max(45, Math.min(75, rawPct));
      setChatWidthPct(clampedPct);
      setIsFullChatMode(false);
    };

    const handleMouseUp = () => {
      setIsDraggingWorkspace(false);
      if (typeof window !== "undefined") {
        localStorage.setItem("lumiq_chat_width_pct", chatWidthPct.toString());
      }
    };

    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    window.addEventListener("touchmove", handleMouseMove);
    window.addEventListener("touchend", handleMouseUp);

    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
      window.removeEventListener("touchmove", handleMouseMove);
      window.removeEventListener("touchend", handleMouseUp);
    };
  }, [isDraggingWorkspace, chatWidthPct]);

  const handleUploadSuccess = (filename: string, preview: any) => {
    setUploadedFilename(filename);
    setCleanedFilename(null);
    setPreviewData(preview);
    setActiveTab("cleaning"); // Automatic route to Data Cleaning Workspace before Analysis!
    setAnalysisArtifacts([]);
    setGeneratedDashboardData(null);
    setDashboardError("");
  };

  const handleStartAnalysisFromCleaning = (
    cleanFn: string,
    preview: any,
    pythonCode: string,
    qualityReport: any
  ) => {
    setCleanedFilename(cleanFn);
    if (preview) setPreviewData(preview);
    setCleaningPythonCode(pythonCode);
    setDataQualityReport(qualityReport);
    setActiveTab("analytics"); // Directly enters AI Analysis Workspace with verified cleaned dataset!
  };

  const handleQuickStart = async () => {
    try {
      const data = await loadSampleCSV("Sales_Q4.csv");
      handleUploadSuccess(data.filename, data.preview);
    } catch {
      document.getElementById("file-upload-input")?.click();
    }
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
    const activeFile = cleanedFilename || uploadedFilename;
    if (!activeFile || analysisArtifacts.length === 0) return;

    setIsGeneratingDashboard(true);
    setDashboardError("");

    try {
      const data = await generateAnalysisDashboard(activeFile, analysisArtifacts);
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
    setCleanedFilename(null);
    setPreviewData(null);
    setCleaningPythonCode("");
    setCleaningHistory([]);
    setDataQualityReport(null);
    setAnalysisArtifacts([]);
    setGeneratedDashboardData(null);
    setDashboardError("");
    setActiveTab("dashboard");
  };

  // Render a visual prompt when user clicks locked pages without uploading a CSV
  const renderLockStatePrompt = (title: string, desc: string) => (
    <div className="flex flex-col items-center justify-center min-h-[50vh] p-8 text-center bg-[#1e201d] rounded-2xl border border-[#43483f] shadow-sm max-w-2xl mx-auto my-12 animate-in fade-in slide-in-from-bottom-4 duration-300">
      <div className="w-12 h-12 rounded-full bg-[#292a27] text-[#9fbf8f] flex items-center justify-center mb-6 border border-[#43483f]">
        <ShieldAlert size={22} />
      </div>
      <h3 className="text-sm font-semibold text-[#e3e3dd] mb-2">{title}</h3>
      <p className="text-xs text-[#c3c8bc] max-w-sm mb-6 leading-relaxed">
        {desc}
      </p>
      <button
        onClick={() => setActiveTab("dashboard")}
        className="px-6 py-2.5 rounded-full bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] font-medium text-xs transition duration-300 active:scale-95 cursor-pointer flex items-center gap-2"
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
                    <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-[#43483f] bg-[#1e201d] w-fit text-[10px] font-bold text-[#9fbf8f] uppercase tracking-wider relative overflow-hidden">
                      <span className="w-1.5 h-1.5 rounded-full bg-[#9fbf8f] animate-ping" />
                      <span>Intelligence Platform</span>
                    </div>

                    <h1 className="font-sans text-4xl md:text-5xl lg:text-6xl font-semibold leading-[1.15] tracking-tight text-[#e3e3dd]">
                      Turn Complex Data <br />
                      <span>into </span>
                      <span className="text-[#9fbf8f] font-semibold">Concrete Clarity.</span>
                    </h1>

                    <p className="font-sans text-sm text-[#c3c8bc] max-w-xl leading-relaxed">
                      Ingest your most complex spreadsheets and datasets. Instantly build high-fidelity interactive reports, compute metrics, and query insights in plain English.
                    </p>

                    <div className="flex items-center gap-4 pt-2">
                      <button
                        onClick={handleQuickStart}
                        className="bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] px-6 py-3 rounded-full font-sans font-medium text-xs transition duration-300 shadow-sm active:scale-95 cursor-pointer flex items-center gap-2"
                      >
                        Start Analyzing <Plus size={14} />
                      </button>

                      <button 
                        onClick={() => setActiveTab("projects")}
                        className="bg-[#1e201d] hover:bg-[#292a27] text-[#e3e3dd] px-6 py-3 rounded-full font-sans font-medium text-xs border border-[#43483f] shadow-sm transition duration-300 active:scale-95 flex items-center gap-2 cursor-pointer"
                      >
                        <FolderOpen size={14} className="text-[#9fbf8f]" />
                        <span>Browse Projects</span>
                      </button>
                    </div>
                  </div>

                  <div className="lg:col-span-5 relative w-full">
                    <div className="p-6 bg-[#1e201d] border border-[#43483f] shadow-sm rounded-2xl">
                      <FileUpload onUploadSuccess={handleUploadSuccess} />
                    </div>
                  </div>
                </section>

                {/* KPI/Stats Highlights */}
                <section className="grid grid-cols-2 md:grid-cols-4 gap-5">
                  {[
                    { value: "50+", label: "Formats Supported", desc: "CSV, XLSX, TSV, Parquet & JSON" },
                    { value: "2.4s", label: "Average Parser speed", desc: "Upload to visual workspace" },
                    { value: "99.99%", label: "Uptime SLA", desc: "Reliable pipeline computing" },
                    { value: "10K+", label: "Active Analysts", desc: "Globally and scaling" },
                  ].map((stat, idx) => (
                    <div
                      key={idx}
                      className="p-5 rounded-2xl bg-[#1e201d] border border-[#43483f] shadow-sm hover:border-[#8d9287] transition-all duration-300"
                    >
                      <span className="font-mono text-2xl md:text-3xl font-semibold text-[#badba9] block mb-0.5">
                        {stat.value}
                      </span>
                      <span className="font-sans text-xs font-semibold text-[#e3e3dd] block">
                        {stat.label}
                      </span>
                      <span className="font-sans text-[10px] text-[#c3c8bc] block mt-0.5">
                        {stat.desc}
                      </span>
                    </div>
                  ))}
                </section>

                {/* Features Grid */}
                <section className="space-y-6 pt-6">
                  <div className="text-center space-y-2">
                    <span className="text-[10px] font-bold text-[#e3c283] uppercase tracking-wider bg-[#5c4612]/40 border border-[#e3c283]/30 px-3 py-1 rounded-full">
                      Product Capabilities
                    </span>
                    <h2 className="text-xl font-semibold tracking-tight text-[#e3e3dd]">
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
                          className="p-6 rounded-2xl bg-[#1e201d] border border-[#43483f] shadow-sm flex flex-col gap-4"
                        >
                          <div className="w-9 h-9 rounded-full bg-[#292a27] border border-[#43483f] flex items-center justify-center text-[#9fbf8f]">
                            <Icon size={16} />
                          </div>
                          <h3 className="font-sans font-semibold text-sm text-[#e3e3dd]">
                            {feat.title}
                          </h3>
                          <p className="text-xs text-[#c3c8bc] leading-relaxed">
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
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-[#1e201d] p-5 rounded-2xl border border-[#43483f] shadow-sm">
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-[#292a27] text-[#9fbf8f] flex items-center justify-center border border-[#43483f]">
                      <Database size={15} />
                    </div>
                    <div>
                      <h2 className="text-sm font-semibold text-[#e3e3dd]">
                        {uploadedFilename}
                      </h2>
                      <p className="text-[10px] text-[#c3c8bc] mt-0.5">
                        Dataset is fully parsed and loaded in the secure sandbox.
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() => setActiveTab("cleaning")}
                      className="px-5 py-2 bg-[#1a1c19] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] rounded-full text-xs font-medium transition cursor-pointer flex items-center gap-1.5"
                    >
                      <Sparkles size={13} />
                      Clean Data
                    </button>
                    <button
                      onClick={() => setActiveTab("analytics")}
                      className="px-5 py-2 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] rounded-full text-xs font-medium transition cursor-pointer flex items-center gap-1.5"
                    >
                      <MessageSquare size={13} />
                      Chat with Data
                    </button>
                    <button
                      onClick={handleCloseDataset}
                      className="px-5 py-2 border border-[#ffb4ab]/40 hover:bg-[#93000a]/20 text-[#ffb4ab] rounded-full text-xs font-medium transition cursor-pointer"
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
                        className="flex items-center gap-1.5 text-xs font-bold text-[#c3c8bc] hover:text-[#e3e3dd] transition py-1.5 px-4 rounded-full hover:bg-[#292a27]"
                      >
                        <ArrowLeft size={13} />
                        Rebuild Custom Layout
                      </button>
                    </div>
                    <AnalysisDashboard
                      data={generatedDashboardData}
                      filename={cleanedFilename || uploadedFilename}
                      onClose={handleCloseDataset}
                    />
                  </div>
                ) : (
                  <DashboardBuilder filename={cleanedFilename || uploadedFilename} previewData={previewData} />
                )}
              </div>
            )}
          </div>
        )}

        {/* Active Tab: DATA CLEANING */}
        {activeTab === "cleaning" && (
          <div className="w-full">
            {uploadedFilename ? (
              <DataCleaningWorkspace
                originalFilename={uploadedFilename}
                cleanedFilename={cleanedFilename}
                onCleanSuccess={(cleanFn, preview, code, history) => {
                  setCleanedFilename(cleanFn);
                  if (preview) setPreviewData(preview);
                  setCleaningPythonCode(code);
                  setCleaningHistory(history);
                }}
                onStartAnalysis={handleStartAnalysisFromCleaning}
                onCloseDataset={handleCloseDataset}
              />
            ) : (
              renderLockStatePrompt(
                "Data Cleaning is Locked",
                "Please upload a dataset on the Dashboard first to automatically scan, profile, and clean it."
              )
            )}
          </div>
        )}

        {/* Active Tab: PROJECTS */}
        {activeTab === "projects" && (
          <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-300">
            <div className="flex justify-between items-center pb-4 border-b border-[#43483f]">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight text-[#e3e3dd]">Workspace Projects</h1>
                <p className="text-xs text-[#c3c8bc] mt-0.5">List of active data analysis files and uploaded sandboxes.</p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              {uploadedFilename ? (
                <div className="p-5 bg-[#1e201d] border border-[#43483f] shadow-sm rounded-2xl flex flex-col gap-4 relative overflow-hidden">
                  <div className="flex justify-between items-start">
                    <div className="w-9 h-9 rounded-full bg-[#292a27] text-[#9fbf8f] border border-[#43483f] flex items-center justify-center">
                      <FileSpreadsheet size={16} />
                    </div>
                    <span className="px-2.5 py-0.5 rounded-full bg-[#9fbf8f]/20 text-[#badba9] border border-[#9fbf8f]/30 text-[9px] font-bold uppercase tracking-wider">
                      Active
                    </span>
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold text-[#e3e3dd] truncate">{uploadedFilename}</h3>
                    <p className="text-[10px] text-[#c3c8bc] mt-0.5">Uploaded recently • {previewData?.data?.length || 0} rows parsed</p>
                  </div>
                  <div className="flex gap-2 mt-2">
                    <button
                      onClick={() => setActiveTab("analytics")}
                      className="flex-1 py-2 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] rounded-full text-xs font-medium transition text-center cursor-pointer"
                    >
                      Open Analytics
                    </button>
                    <button
                      onClick={handleCloseDataset}
                      className="py-2 px-3 border border-[#ffb4ab]/40 text-[#ffb4ab] rounded-full text-xs font-medium hover:bg-[#93000a]/20 transition cursor-pointer"
                    >
                      Close
                    </button>
                  </div>
                </div>
              ) : (
                <div className="p-5 bg-[#1e201d] border border-[#43483f] rounded-2xl flex flex-col gap-4 items-center justify-center text-center py-10 shadow-sm">
                  <div className="w-10 h-10 rounded-full bg-[#292a27] text-[#8d9287] flex items-center justify-center border border-[#43483f]">
                    <FileSpreadsheet size={18} />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-[#e3e3dd]">No active CSV files</h3>
                    <p className="text-[10px] text-[#c3c8bc] mt-1 max-w-[200px]">Upload a spreadsheet on the main Dashboard to open a project.</p>
                  </div>
                  <button
                    onClick={() => setActiveTab("dashboard")}
                    className="mt-2 px-5 py-2 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-medium rounded-full shadow-sm cursor-pointer"
                  >
                    Upload CSV
                  </button>
                </div>
              )}

              {/* Mock items */}
              <div className="p-5 bg-[#1e201d]/60 border border-[#43483f]/60 rounded-2xl opacity-60 flex flex-col gap-4 shadow-sm">
                <div className="flex justify-between items-start">
                  <div className="w-9 h-9 rounded-full bg-[#292a27] flex items-center justify-center text-[#8d9287]">
                    <FileSpreadsheet size={16} />
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full bg-[#292a27] text-[#8d9287] text-[9px] font-bold uppercase tracking-wider">
                    Archived
                  </span>
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-[#c3c8bc] truncate">Q2_Sales_Report.csv</h3>
                  <p className="text-[10px] text-[#8d9287] mt-0.5 font-mono">Archived 2 days ago • 1,240 rows</p>
                </div>
                <div className="text-left mt-2">
                  <span className="text-[10px] text-[#8d9287] italic">Read-only repository</span>
                </div>
              </div>

              <div className="p-5 bg-[#1e201d]/60 border border-[#43483f]/60 rounded-2xl opacity-60 flex flex-col gap-4 shadow-sm">
                <div className="flex justify-between items-start">
                  <div className="w-9 h-9 rounded-full bg-[#292a27] flex items-center justify-center text-[#8d9287]">
                    <FileSpreadsheet size={16} />
                  </div>
                  <span className="px-2.5 py-0.5 rounded-full bg-[#292a27] text-[#8d9287] text-[9px] font-bold uppercase tracking-wider">
                    Archived
                  </span>
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-[#c3c8bc] truncate">marketing_campaign_dataset.csv</h3>
                  <p className="text-[10px] text-[#8d9287] mt-0.5 font-mono">Archived 1 week ago • 4,500 rows</p>
                </div>
                <div className="text-left mt-2">
                  <span className="text-[10px] text-[#8d9287] italic">Read-only repository</span>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Active Tab: ANALYTICS */}
        {activeTab === "analytics" && (
          <div className="w-full">
            {uploadedFilename ? (
              <div className="w-full animate-in fade-in duration-300 space-y-4">
                {/* Mobile Tab Switcher (< md) */}
                <div className="flex md:hidden items-center justify-center p-1 bg-[#1e201d] rounded-full border border-[#43483f]">
                  <button
                    onClick={() => setMobileAnalyticsTab("chat")}
                    className={`flex-1 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
                      mobileAnalyticsTab === "chat"
                        ? "bg-[#292a27] text-[#9fbf8f] border border-[#43483f]"
                        : "text-[#8d9287]"
                    }`}
                  >
                    💬 AI Analyst Chat
                  </button>
                  <button
                    onClick={() => setMobileAnalyticsTab("dashboard")}
                    className={`flex-1 py-1.5 rounded-full text-xs font-semibold transition cursor-pointer ${
                      mobileAnalyticsTab === "dashboard"
                        ? "bg-[#292a27] text-[#9fbf8f] border border-[#43483f]"
                        : "text-[#8d9287]"
                    }`}
                  >
                    📊 Workspace ({analysisArtifacts.length})
                  </button>
                </div>

                {/* Resizable Desktop Split Layout / Single Column Mobile Layout */}
                <div
                  ref={workspaceContainerRef}
                  className={`w-full flex flex-col md:flex-row items-stretch gap-0 relative ${
                    isDraggingWorkspace ? "cursor-col-resize select-none" : ""
                  }`}
                >
                  {/* Left Column: Chat Container */}
                  <div
                    style={{
                      width: !isDashboardDrawerOpen || isFullChatMode ? "100%" : undefined,
                      flexBasis: !isDashboardDrawerOpen || isFullChatMode ? "100%" : `${chatWidthPct}%`,
                    }}
                    className={`flex flex-col h-[calc(100vh-220px)] min-h-[500px] transition-[flex-basis,width] duration-150 ${
                      mobileAnalyticsTab === "chat" ? "flex w-full" : "hidden md:flex"
                    }`}
                  >
                    <ChatUI
                      filename={cleanedFilename || uploadedFilename}
                      previewData={previewData}
                      onArtifactGenerated={handleArtifactGenerated}
                      chatWidthPct={chatWidthPct}
                      onSetChatWidthPct={handleSetChatWidthPct}
                      isFullChatMode={isFullChatMode}
                      onToggleFullChatMode={handleToggleFullChatMode}
                      artifactCount={analysisArtifacts.length}
                      onToggleDashboardPanel={() => setIsDashboardDrawerOpen((prev) => !prev)}
                      isDashboardPanelOpen={isDashboardDrawerOpen}
                      onRemoveArtifact={handleRemoveArtifact}
                    />
                  </div>

                  {/* Vertical Draggable Divider Handle */}
                  {isDashboardDrawerOpen && !isFullChatMode && (
                    <div
                      onMouseDown={handleMouseDownResize}
                      onTouchStart={handleTouchStartResize}
                      className="hidden md:flex items-center justify-center w-3 hover:w-3 cursor-col-resize group z-20 shrink-0 relative px-0.5"
                      title="Drag to resize AI Analyst Chat and Dashboard Workspace"
                    >
                      <div className={`w-1 h-full rounded-full transition-all duration-200 ${
                        isDraggingWorkspace
                          ? "bg-[#9fbf8f] shadow-[0_0_8px_rgba(159,191,143,0.5)]"
                          : "bg-[#43483f] group-hover:bg-[#9fbf8f]/70"
                      }`} />
                      <div className={`absolute w-4 h-8 rounded-full bg-[#1e201d] border border-[#43483f] flex items-center justify-center text-[#8d9287] group-hover:text-[#9fbf8f] group-hover:border-[#9fbf8f] transition-all shadow-md ${
                        isDraggingWorkspace ? "border-[#9fbf8f] text-[#9fbf8f] scale-110" : ""
                      }`}>
                        <div className="flex flex-col gap-0.5">
                          <span className="w-1 h-1 rounded-full bg-current" />
                          <span className="w-1 h-1 rounded-full bg-current" />
                          <span className="w-1 h-1 rounded-full bg-current" />
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Right Column: Dashboard Workspace Panel */}
                  {isDashboardDrawerOpen && (
                    <div
                      style={{
                        width: isFullChatMode ? "0%" : undefined,
                        flexBasis: isFullChatMode ? "0%" : `${100 - chatWidthPct}%`,
                        display: isFullChatMode ? "none" : undefined,
                      }}
                      className={`flex flex-col bg-[#1e201d] border border-[#43483f] shadow-sm p-5 rounded-2xl h-[calc(100vh-220px)] min-h-[500px] overflow-hidden transition-[flex-basis,width] duration-150 animate-in fade-in slide-in-from-right-4 duration-200 ${
                        mobileAnalyticsTab === "dashboard" ? "flex w-full" : "hidden md:flex"
                      }`}
                    >
                      <div className="flex items-center justify-between border-b border-[#43483f] pb-4 mb-4">
                        <div className="flex items-center gap-2.5">
                          <div className="p-1.5 rounded-full bg-[#292a27] text-[#9fbf8f] border border-[#43483f]">
                            <Sparkles size={14} className="animate-pulse" />
                          </div>
                          <div>
                            <h3 className="font-sans text-xs font-bold text-[#e3e3dd] uppercase tracking-wider">
                              Dashboard Workspace
                            </h3>
                            <p className="text-[10px] text-[#c3c8bc] mt-0.5">
                              Collect visual charts & tables to build dashboards.
                            </p>
                          </div>
                        </div>

                        <button
                          onClick={() => setIsDashboardDrawerOpen(false)}
                          className="p-1.5 rounded-full text-[#8d9287] hover:text-[#e3e3dd] hover:bg-[#292a27] transition cursor-pointer"
                          title="Close Dashboard Panel"
                        >
                          <X size={14} />
                        </button>
                      </div>

                      {/* Scrollable list of collected items */}
                      <div className="flex-1 overflow-y-auto pr-1 space-y-3.5 custom-scrollbar">
                        {dashboardError && (
                          <div className="text-xs text-[#ffb4ab] bg-[#93000a]/20 border border-[#ffb4ab]/30 p-3 rounded-xl text-center">
                            {dashboardError}
                          </div>
                        )}

                        {analysisArtifacts.length === 0 ? (
                          <div className="text-center py-12 px-4 space-y-3 flex flex-col items-center justify-center h-full">
                            <div className="w-10 h-10 rounded-full bg-[#292a27] border border-[#43483f] flex items-center justify-center text-[#8d9287]">
                              <LayoutDashboard size={16} />
                            </div>
                            <div className="space-y-1">
                              <p className="text-xs font-semibold text-[#e3e3dd]">No artifacts collected yet</p>
                              <p className="text-[10px] text-[#c3c8bc] leading-relaxed max-w-[200px] mx-auto">
                                Ask questions in the chat and click &ldquo;Add to Dashboard&rdquo; to collect visual artifacts.
                              </p>
                            </div>
                          </div>
                        ) : (
                          <div className="space-y-2.5">
                            <span className="text-[9px] font-bold text-[#8d9287] uppercase tracking-wider">
                              Collected Artifacts ({analysisArtifacts.length})
                            </span>

                            <div className="space-y-2">
                              {analysisArtifacts.map((art) => (
                                <div
                                  key={art.id}
                                  className="flex items-center justify-between gap-3 p-3 rounded-xl bg-[#1a1c19] border border-[#43483f] hover:border-[#8d9287] transition-all duration-200 group"
                                >
                                  <div className="flex items-center gap-2.5 min-w-0">
                                    <div className="shrink-0 p-1.5 rounded-full bg-[#292a27] border border-[#43483f]">
                                      {art.type === "chart" || art.type === "plotly_chart" || art.type === "image_chart" ? (
                                        <BarChart3 size={13} className="text-[#9fbf8f]" />
                                      ) : art.type === "table" ? (
                                        <LayoutDashboard size={13} className="text-[#e3c283]" />
                                      ) : (
                                        <MessageSquare size={13} className="text-[#ffc0db]" />
                                      )}
                                    </div>
                                    <div className="min-w-0">
                                      <p className="text-xs font-semibold text-[#e3e3dd] truncate max-w-[150px] sm:max-w-[180px] lg:max-w-[140px] xl:max-w-[170px]" title={art.title}>
                                        {art.title}
                                      </p>
                                      <p className="text-[9px] text-[#8d9287] font-mono capitalize mt-0.5">
                                        {art.type.replace("_", " ")}
                                      </p>
                                    </div>
                                  </div>

                                  <button
                                    onClick={() => handleRemoveArtifact(art.id)}
                                    className="p-1 rounded-full text-[#8d9287] hover:text-[#ffb4ab] hover:bg-[#93000a]/20 transition opacity-0 group-hover:opacity-100 focus:opacity-100 cursor-pointer"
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
                        <div className="mt-4 pt-4 border-t border-[#43483f] space-y-3">
                          <button
                            onClick={handleGenerateDashboard}
                            disabled={isGeneratingDashboard}
                            className={`
                              w-full flex items-center justify-center gap-2 px-5 py-3 rounded-full font-medium text-xs
                              transition-all duration-300 shadow-sm cursor-pointer
                              ${
                                isGeneratingDashboard
                                  ? "bg-[#292a27] text-[#8d9287] cursor-wait"
                                  : "bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9]"
                              }
                            `}
                          >
                            {isGeneratingDashboard ? (
                              <>
                                <div className="w-3.5 h-3.5 border-2 border-[#1c3713] border-t-transparent rounded-full animate-spin" />
                                <span>Generating Dashboard...</span>
                              </>
                            ) : (
                              <span>Generate Executive Dashboard</span>
                            )}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              renderLockStatePrompt(
                "Analytics is Locked",
                "You must upload a CSV file to begin running visual queries and executing Python scripts inside the sandbox."
              )
            )}
          </div>
        )}

        {/* Active Tab: REPORTS */}
        {activeTab === "reports" && (
          <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-300">
            {uploadedFilename ? (
              <div className="space-y-6">
                <div className="flex justify-between items-center pb-4 border-b border-[#43483f]">
                  <div>
                    <h1 className="text-2xl font-semibold tracking-tight text-[#e3e3dd]">Reports Panel</h1>
                    <p className="text-xs text-[#c3c8bc] mt-0.5">Consolidated executive summaries and print-ready pdf layouts.</p>
                  </div>
                  <button
                    onClick={() => setIsExportModalOpen(true)}
                    className="px-5 py-2 border border-[#9fbf8f] text-[#1c3713] bg-[#9fbf8f] hover:bg-[#badba9] font-semibold text-xs rounded-full shadow-sm cursor-pointer flex items-center gap-1.5"
                  >
                    <Download size={13} />
                    Export Analysis
                  </button>
                </div>

                {generatedDashboardData ? (
                  <div className="p-6 bg-[#1e201d] border border-[#43483f] rounded-2xl space-y-6 shadow-sm">
                    <div className="space-y-2 border-b border-[#43483f] pb-4">
                      <h2 className="text-base font-semibold text-[#e3e3dd]">Executive Report Summary</h2>
                      <p className="text-xs text-[#c3c8bc]">Auto-generated narrative insights of your active sandbox.</p>
                    </div>

                    <div className="text-xs font-medium text-[#e3e3dd] leading-relaxed bg-[#1a1c19] p-5 rounded-xl border border-[#43483f] italic">
                      {generatedDashboardData.executiveSummary || "No narrative executive summary generated yet. Chat with your dataset to gather insights."}
                    </div>

                    <div className="space-y-3">
                      <h3 className="text-[10px] font-bold uppercase tracking-wider text-[#e3c283]">Key Recommendations</h3>
                      <ul className="space-y-2.5">
                        {generatedDashboardData.recommendations?.map((rec: string, idx: number) => (
                           <li key={idx} className="text-xs text-[#c3c8bc] flex items-start gap-2">
                            <span className="w-1.5 h-1.5 rounded-full bg-[#9fbf8f] mt-1.5 shrink-0" />
                            <span>{rec}</span>
                          </li>
                        )) || (
                          <span className="text-xs text-[#8d9287] italic">No recommendations extracted yet.</span>
                        )}
                      </ul>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-col items-center justify-center p-12 text-center bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-sm">
                    <FileText size={32} className="text-[#8d9287] mb-4" />
                    <h3 className="text-xs font-semibold text-[#e3e3dd]">No report generated</h3>
                    <p className="text-xs text-[#c3c8bc] max-w-sm mt-1 leading-relaxed">
                      To generate a report, click the &ldquo;Generate Executive Dashboard&rdquo; button inside the Analytics chat sidebar after collecting charts.
                    </p>
                  </div>
                )}
              </div>
            ) : (
              renderLockStatePrompt(
                "Reports is Locked",
                "You must load a CSV and assemble some charts inside the Analytics panel to compile executive summaries."
              )
            )}
          </div>
        )}

        {/* Active Tab: FILES */}
        {activeTab === "files" && (
          <div className="w-full">
            {uploadedFilename && previewData ? (
              <div className="space-y-6 animate-in fade-in duration-300">
                <div className="pb-4 border-b border-[#43483f]">
                  <h1 className="text-2xl font-semibold tracking-tight text-[#e3e3dd]">Active Spreadsheet</h1>
                  <p className="text-xs text-[#c3c8bc] mt-0.5">Explore parsed lines and search values within column fields.</p>
                </div>
                <div className="h-[calc(100vh-260px)] min-h-[450px]">
                  <DatasetPreview previewData={previewData} />
                </div>
              </div>
            ) : (
              renderLockStatePrompt(
                "Files Explorer is Locked",
                "Please upload a spreadsheet first to view its rows, filter values, and explore attribute names."
              )
            )}
          </div>
        )}

        {/* Active Tab: SETTINGS */}
        {activeTab === "settings" && (
          <div className="space-y-6 max-w-3xl mx-auto animate-in fade-in slide-in-from-bottom-4 duration-300">
            <div className="pb-4 border-b border-[#43483f]">
              <h1 className="text-2xl font-semibold tracking-tight text-[#e3e3dd]">Application Settings</h1>
              <p className="text-xs text-[#c3c8bc] mt-0.5">Configure model configurations, workspace theme preferences, and API integrations.</p>
            </div>

            <div className="bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-sm p-6 space-y-6">
              {/* Sandbox Model Select */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-[#8d9287] uppercase tracking-wider">
                  Data Analyst Agent Model
                </label>
                <select
                  defaultValue="sonnet"
                  className="w-full px-4 py-3 bg-[#1a1c19] text-[#e3e3dd] placeholder-[#8d9287] rounded-xl border border-[#43483f] focus:outline-none focus:border-[#9fbf8f] text-xs font-medium"
                >
                  <option value="sonnet">Claude 3.5 Sonnet (Recommended)</option>
                  <option value="gemini-flash">Gemini 3.5 Flash (Fast)</option>
                  <option value="gpt-4o">GPT-4o (Standard)</option>
                </select>
              </div>

              {/* API Integration Key */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-[#8d9287] uppercase tracking-wider">
                  OpenAI API Key (Optional)
                </label>
                <div className="relative">
                  <input
                    type="password"
                    placeholder="sk-••••••••••••••••••••••••"
                    className="w-full px-4 py-3 bg-[#1a1c19] text-[#e3e3dd] placeholder-[#8d9287] rounded-xl border border-[#43483f] focus:outline-none focus:border-[#9fbf8f] text-xs font-medium"
                  />
                </div>
                <p className="text-[10px] text-[#8d9287] font-mono">Used for running custom prompt endpoints if needed.</p>
              </div>

              {/* Workspace Theme Preference */}
              <div className="flex flex-col gap-2">
                <label className="text-[10px] font-bold text-[#8d9287] uppercase tracking-wider">
                  Design Aesthetics Theme
                </label>
                <div className="grid grid-cols-2 gap-4">
                  <button
                    onClick={() => {
                      document.documentElement.classList.remove("theme-dark");
                      localStorage.setItem("theme", "light");
                    }}
                    className="p-4 rounded-2xl border border-[#43483f] hover:border-[#8d9287] text-left bg-[#1a1c19] text-[#e3e3dd] text-xs font-bold flex flex-col gap-1 transition-all cursor-pointer"
                  >
                    <span>☀ Warm Light Theme</span>
                    <span className="text-[10px] font-normal text-[#c3c8bc]">Soft warm light mode workspace.</span>
                  </button>
                  <button
                    onClick={() => {
                      document.documentElement.classList.add("theme-dark");
                      localStorage.setItem("theme", "dark");
                    }}
                    className="p-4 rounded-2xl border border-[#9fbf8f] text-left bg-[#121411] text-[#badba9] text-xs font-bold flex flex-col gap-1 transition-all cursor-pointer"
                  >
                    <span>🌙 Analytical Charcoal Dark Theme</span>
                    <span className="text-[10px] font-normal text-[#c3c8bc]">Dark analytical command center #121411.</span>
                  </button>
                </div>
              </div>

              <div className="pt-4 border-t border-[#43483f] flex justify-end">
                <button
                  onClick={() => alert("Settings saved successfully!")}
                  className="px-6 py-2.5 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] font-medium text-xs rounded-full shadow-sm cursor-pointer"
                >
                  Save Configurations
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      <ExportModal
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
        filename={cleanedFilename || uploadedFilename}
        artifacts={analysisArtifacts}
        previewData={previewData}
        dashboardData={generatedDashboardData}
      />
    </DashboardShell>
  );
}
