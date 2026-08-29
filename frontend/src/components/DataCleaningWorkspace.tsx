"use client";

import React, { useState, useEffect, useMemo, useCallback, useRef } from "react";
import {
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  RotateCcw,
  ArrowRight,
  Code2,
  FileSpreadsheet,
  Trash2,
  Edit3,
  Search,
  Filter,
  Layers,
  ChevronRight,
  ChevronDown,
  RefreshCw,
  Copy,
  Check,
  Download,
  Sliders,
  Send,
  Loader2,
  ArrowUpDown,
  ShieldCheck,
  Zap,
  Info,
  X,
  Plus,
  Table as TableIcon,
  Bot,
  Wand2,
  CheckCheck,
  TrendingUp,
  MoreHorizontal,
  FileText,
  HelpCircle,
  Maximize2,
  Minimize2,
  AlertCircle,
  Hash,
  Type,
  Calendar,
  ToggleLeft,
  Settings2,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import {
  QualitySummary,
  QualityIssue,
  CleaningSuggestion,
  ChangeLogItem,
  DatasetStats,
  CleaningScanResponse,
  AutoCleanResponse,
  OperationResponse,
  CleanChatResponse,
  PaginatedPreviewResponse,
  ValidationResponse,
  scanDatasetQuality,
  runAutoClean,
  applyCleaningOperation,
  sendCleaningChat,
  fetchDatasetPreview,
  validateCleanDataset,
  resetCleanDataset,
  exportCleaningAsset,
} from "../services/cleaningApi";

interface DataCleaningWorkspaceProps {
  originalFilename: string;
  cleanedFilename: string | null;
  onCleanSuccess: (cleanFilename: string, previewData: any, pythonCode: string, changeLog: any[]) => void;
  onStartAnalysis: (cleanFilename: string, previewData: any, pythonCode: string, dataQualityReport: any) => void;
  onCloseDataset?: () => void;
}

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  code?: string;
  stats?: DatasetStats;
  timestamp: number;
}

export default function DataCleaningWorkspace({
  originalFilename,
  cleanedFilename: initialCleanedFilename,
  onCleanSuccess,
  onStartAnalysis,
  onCloseDataset,
}: DataCleaningWorkspaceProps) {
  // ── Core State ──────────────────────────────────────────────────────────
  const [activeCleanFilename, setActiveCleanFilename] = useState<string>(
    initialCleanedFilename || `cleaned_${originalFilename}`
  );
  const [viewMode, setViewMode] = useState<"cleaned" | "original">("cleaned");
  const [activeTab, setActiveTab] = useState<"preview" | "changes" | "compare">("preview");

  // Quality scan & stats
  const [scanData, setScanData] = useState<CleaningScanResponse | null>(null);
  const [isLoadingScan, setIsLoadingScan] = useState<boolean>(true);
  const [scanError, setScanError] = useState<string>("");

  // Table preview & pagination state
  const [tableData, setTableData] = useState<PaginatedPreviewResponse | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(25);
  const [searchTerm, setSearchTerm] = useState<string>("");
  const [sortColumn, setSortColumn] = useState<string | null>(null);
  const [sortAscending, setSortAscending] = useState<boolean>(true);
  const [isLoadingTable, setIsLoadingTable] = useState<boolean>(false);

  // Before vs After stats
  const [beforeStats, setBeforeStats] = useState<DatasetStats | null>(null);
  const [currentStats, setCurrentStats] = useState<DatasetStats | null>(null);

  // Operations, History & Python Code
  const [changeLog, setChangeLog] = useState<ChangeLogItem[]>([]);
  const [historyStack, setHistoryStack] = useState<any[]>([]);
  const [redoStack, setRedoStack] = useState<any[]>([]);
  const [pythonCleaningCode, setPythonCleaningCode] = useState<string>(
    `import pandas as pd\nimport numpy as np\n\n# Ingest dataset\ndf = pd.read_csv('${originalFilename}')\n`
  );
  const [isCodeModalOpen, setIsCodeModalOpen] = useState<boolean>(false);
  const [codeCopied, setCodeCopied] = useState<boolean>(false);

  // Suggestions state
  const [dismissedSuggestions, setDismissedSuggestions] = useState<Set<string>>(new Set());

  // AI Drawer state (collapsible right drawer)
  const [isAiDrawerOpen, setIsAiDrawerOpen] = useState<boolean>(false);

  // Action popover menus state
  const [activePopover, setActivePopover] = useState<
    "missing" | "type" | "standardize" | "issues" | "safeFixes" | "columnMenu" | "export" | null
  >(null);
  const [selectedColumnForMenu, setSelectedColumnForMenu] = useState<string | null>(null);

  // Manual tool params
  const [missingCol, setMissingCol] = useState<string>("");
  const [missingStrategy, setMissingStrategy] = useState<string>("median");
  
  const [typeCol, setTypeCol] = useState<string>("");
  const [targetType, setTargetType] = useState<string>("numeric");
  
  const [standardizeCol, setStandardizeCol] = useState<string>("");
  const [standardizeCasing, setStandardizeCasing] = useState<string>("title");
  
  const [renameOldCol, setRenameOldCol] = useState<string>("");
  const [renameNewCol, setRenameNewCol] = useState<string>("");
  
  const [dropColName, setDropColName] = useState<string>("");

  // Inline Cell Editing
  const [editingCell, setEditingCell] = useState<{ rowIdx: number; col: string; val: any } | null>(null);

  // Selection & Row deletion
  const [selectedRowIndices, setSelectedRowIndices] = useState<number[]>([]);

  // Validation state
  const [validationResult, setValidationResult] = useState<ValidationResponse | null>(null);
  const [isValidating, setIsValidating] = useState<boolean>(false);

  // Operation loading state
  const [isPerformingOp, setIsPerformingOp] = useState<boolean>(false);
  const [opFeedback, setOpFeedback] = useState<{ msg: string; type: "success" | "error" } | null>(null);

  // ── AI Cleaning Chat State ──────────────────────────────────────────────
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([
    {
      id: "msg-welcome",
      role: "assistant",
      content: `👋 Hello! I am your **AI Cleaning Assistant**. I have profiled \`${originalFilename}\`. Ask me to remove duplicates, fill missing values, standardize columns, or apply custom filters in natural language!`,
      timestamp: Date.now(),
    },
  ]);
  const [chatInput, setChatInput] = useState<string>("");
  const [isChatLoading, setIsChatLoading] = useState<boolean>(false);
  const chatBottomRef = useRef<HTMLDivElement>(null);

  // ── Initial Scan on Load ────────────────────────────────────────────────
  const loadInitialQualityScan = useCallback(async () => {
    if (!originalFilename) return;
    setIsLoadingScan(true);
    setScanError("");
    try {
      const scan = await scanDatasetQuality(originalFilename);
      setScanData(scan);
      setBeforeStats({
        rows: scan.summary.total_rows,
        columns: scan.summary.total_columns,
        missing_values: scan.summary.missing_values,
        duplicate_rows: scan.summary.duplicate_rows,
        memory_mb: scan.memory_usage_mb,
      });
      setCurrentStats({
        rows: scan.summary.total_rows,
        columns: scan.summary.total_columns,
        missing_values: scan.summary.missing_values,
        duplicate_rows: scan.summary.duplicate_rows,
        memory_mb: scan.memory_usage_mb,
      });
      
      const firstCol = Object.keys(scan.column_profiles)[0] || "";
      setMissingCol(firstCol);
      setTypeCol(firstCol);
      setStandardizeCol(firstCol);
      setRenameOldCol(firstCol);
      setDropColName(firstCol);
    } catch (err: any) {
      setScanError(err.message || "Failed to scan dataset quality");
    } finally {
      setIsLoadingScan(false);
    }
  }, [originalFilename]);

  useEffect(() => {
    loadInitialQualityScan();
  }, [loadInitialQualityScan]);

  // ── Fetch Preview Table ─────────────────────────────────────────────────
  const loadPreviewTable = useCallback(async () => {
    const targetFile = viewMode === "original" ? originalFilename : activeCleanFilename;
    if (!targetFile) return;
    setIsLoadingTable(true);
    try {
      const data = await fetchDatasetPreview(
        targetFile,
        currentPage,
        pageSize,
        searchTerm,
        sortColumn,
        sortAscending
      );
      setTableData(data);
    } catch (err) {
      if (viewMode === "cleaned" && originalFilename) {
        try {
          const origData = await fetchDatasetPreview(
            originalFilename,
            currentPage,
            pageSize,
            searchTerm,
            sortColumn,
            sortAscending
          );
          setTableData(origData);
        } catch {}
      }
    } finally {
      setIsLoadingTable(false);
    }
  }, [viewMode, originalFilename, activeCleanFilename, currentPage, pageSize, searchTerm, sortColumn, sortAscending]);

  useEffect(() => {
    loadPreviewTable();
  }, [loadPreviewTable]);

  // ── Pre-analysis Validation Check ───────────────────────────────────────
  const runValidationCheck = useCallback(async () => {
    if (!originalFilename) return;
    setIsValidating(true);
    try {
      const val = await validateCleanDataset(originalFilename, activeCleanFilename);
      setValidationResult(val);
    } catch (err) {
      console.error("Validation error:", err);
    } finally {
      setIsValidating(false);
    }
  }, [originalFilename, activeCleanFilename]);

  useEffect(() => {
    runValidationCheck();
  }, [runValidationCheck, currentStats]);

  // Auto scroll chat
  useEffect(() => {
    if (isAiDrawerOpen) {
      chatBottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [chatMessages, isChatLoading, isAiDrawerOpen]);

  // ── Auto Clean / Safe Fixes Handler ──────────────────────────────────────
  const handleAutoClean = async (safeOnly: boolean = true) => {
    setIsPerformingOp(true);
    setOpFeedback(null);
    setActivePopover(null);
    try {
      const res = await runAutoClean(originalFilename, safeOnly);
      setActiveCleanFilename(res.clean_filename);
      setCurrentStats(res.after_stats);
      setChangeLog((prev) => [...res.change_log, ...prev]);
      setPythonCleaningCode(res.python_code);
      setHistoryStack((prev) => [...prev, { type: "auto_clean", clean_filename: res.clean_filename }]);
      setViewMode("cleaned");
      setCurrentPage(1);
      
      setOpFeedback({
        msg: `Safe Fixes applied! Quality score: ${res.quality_score}%. ${res.change_log.length} transformations executed.`,
        type: "success",
      });

      // Add to AI Chat feed
      setChatMessages((prev) => [
        ...prev,
        {
          id: `msg-${Date.now()}`,
          role: "assistant",
          content: `⚡ **Safe Cleaning Pipeline Completed!**\n\n- **Rows:** ${res.before_stats.rows} → ${res.after_stats.rows}\n- **Missing Cells:** ${res.before_stats.missing_values} → ${res.after_stats.missing_values}\n- **Duplicate Rows:** ${res.before_stats.duplicate_rows} → ${res.after_stats.duplicate_rows}\n\nTransformations are saved in preview and reproducible Python script.`,
          code: res.python_code,
          stats: res.after_stats,
          timestamp: Date.now(),
        },
      ]);

      await loadPreviewTable();
      await runValidationCheck();

      onCleanSuccess(res.clean_filename, res.preview, res.python_code, res.change_log);
    } catch (err: any) {
      setOpFeedback({ msg: err.message || "Auto clean failed", type: "error" });
    } finally {
      setIsPerformingOp(false);
    }
  };

  // ── Apply Atomic Operation ──────────────────────────────────────────────
  const handleExecuteOperation = async (operation: string, params: Record<string, any>) => {
    setIsPerformingOp(true);
    setOpFeedback(null);
    setActivePopover(null);
    try {
      const res = await applyCleaningOperation(
        originalFilename,
        activeCleanFilename,
        operation,
        params,
        pythonCleaningCode
      );
      setActiveCleanFilename(res.clean_filename);
      setCurrentStats(res.stats);
      setChangeLog((prev) => [
        {
          operation: res.change_record.operation,
          column: res.change_record.column,
          changes: res.change_record.changes,
          details: res.change_record.code,
        },
        ...prev,
      ]);
      setPythonCleaningCode(res.updated_python_code);
      setHistoryStack((prev) => [...prev, { operation, params, stats: res.stats }]);
      setRedoStack([]);
      setViewMode("cleaned");

      setOpFeedback({ msg: res.operation_summary, type: "success" });

      // Add to AI Chat feed
      setChatMessages((prev) => [
        ...prev,
        {
          id: `msg-${Date.now()}`,
          role: "assistant",
          content: `✓ **${res.operation_summary}**`,
          code: res.code_snippet,
          stats: res.stats,
          timestamp: Date.now(),
        },
      ]);

      await loadPreviewTable();
      await runValidationCheck();

      onCleanSuccess(res.clean_filename, res.preview, res.updated_python_code, changeLog);
    } catch (err: any) {
      setOpFeedback({ msg: err.message || "Operation failed", type: "error" });
    } finally {
      setIsPerformingOp(false);
    }
  };

  // ── Suggestion Actions ──────────────────────────────────────────────────
  const handleApplySuggestion = async (sug: CleaningSuggestion) => {
    await handleExecuteOperation(sug.operation, sug.params);
    setDismissedSuggestions((prev) => new Set([...prev, sug.id]));
  };

  const handleIgnoreSuggestion = (sugId: string) => {
    setDismissedSuggestions((prev) => new Set([...prev, sugId]));
  };

  // ── AI Chat Submit ──────────────────────────────────────────────────────
  const handleSendChat = async (queryText?: string) => {
    const q = queryText || chatInput;
    if (!q.trim() || isChatLoading) return;

    const userMsg: ChatMessage = {
      id: `usr-${Date.now()}`,
      role: "user",
      content: q,
      timestamp: Date.now(),
    };

    setChatMessages((prev) => [...prev, userMsg]);
    setChatInput("");
    setIsChatLoading(true);

    try {
      const history = chatMessages.slice(-6).map((m) => ({ role: m.role, content: String(m.content) }));
      const res = await sendCleaningChat(
        originalFilename,
        activeCleanFilename,
        q,
        history,
        pythonCleaningCode
      );

      if (res.action_applied && res.stats) {
        setCurrentStats(res.stats);
        if (res.change_record) {
          setChangeLog((prev) => [
            {
              operation: res.change_record!.operation,
              column: res.change_record!.column,
              changes: res.change_record!.changes,
              details: res.change_record!.code,
            },
            ...prev,
          ]);
        }
        if (res.updated_python_code) {
          setPythonCleaningCode(res.updated_python_code);
        }
        await loadPreviewTable();
        await runValidationCheck();
      }

      setChatMessages((prev) => [
        ...prev,
        {
          id: `ai-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          code: res.code || undefined,
          stats: res.stats || undefined,
          timestamp: Date.now(),
        },
      ]);
    } catch (err: any) {
      setChatMessages((prev) => [
        ...prev,
        {
          id: `ai-err-${Date.now()}`,
          role: "assistant",
          content: `⚠️ Failed to process cleaning request: ${err.message || "Unknown error"}`,
          timestamp: Date.now(),
        },
      ]);
    } finally {
      setIsChatLoading(false);
    }
  };

  // ── Reset to Original ───────────────────────────────────────────────────
  const handleResetToOriginal = async () => {
    if (!confirm("Are you sure you want to reset all transformations and revert to the original uploaded dataset?")) {
      return;
    }
    setIsPerformingOp(true);
    try {
      await resetCleanDataset(originalFilename, activeCleanFilename);
      if (beforeStats) setCurrentStats({ ...beforeStats });
      setChangeLog([]);
      setHistoryStack([]);
      setRedoStack([]);
      setPythonCleaningCode(
        `import pandas as pd\nimport numpy as np\n\n# Ingest dataset\ndf = pd.read_csv('${originalFilename}')\n`
      );
      setDismissedSuggestions(new Set());
      setOpFeedback({ msg: "Reverted to original uploaded dataset.", type: "success" });
      await loadPreviewTable();
      await runValidationCheck();
    } catch (err: any) {
      setOpFeedback({ msg: err.message || "Reset failed", type: "error" });
    } finally {
      setIsPerformingOp(false);
    }
  };

  // ── Undo Last Action ────────────────────────────────────────────────────
  const handleUndo = async () => {
    if (historyStack.length === 0) return;
    const lastItem = historyStack[historyStack.length - 1];
    setRedoStack((prev) => [...prev, lastItem]);
    setHistoryStack((prev) => prev.slice(0, -1));
    if (historyStack.length === 1) {
      await handleResetToOriginal();
    } else {
      setOpFeedback({ msg: "Undid last transformation.", type: "success" });
      await loadPreviewTable();
    }
  };

  // ── Cell Editing Commit ─────────────────────────────────────────────────
  const handleCommitCellEdit = async () => {
    if (!editingCell) return;
    await handleExecuteOperation("edit_cell", {
      row_index: editingCell.rowIdx,
      column: editingCell.col,
      new_value: editingCell.val,
    });
    setEditingCell(null);
  };

  // ── Delete Selected Rows ────────────────────────────────────────────────
  const handleDeleteSelectedRows = async () => {
    if (selectedRowIndices.length === 0) return;
    if (!confirm(`Delete ${selectedRowIndices.length} selected row(s)?`)) return;
    await handleExecuteOperation("delete_rows", { indices: selectedRowIndices });
    setSelectedRowIndices([]);
  };

  // ── Quick Export ────────────────────────────────────────────────────────
  const handleQuickExport = async (format: "csv" | "xlsx" | "python" | "notebook" | "report") => {
    setActivePopover(null);
    try {
      await exportCleaningAsset(
        originalFilename,
        activeCleanFilename,
        format,
        pythonCleaningCode,
        changeLog
      );
    } catch (err: any) {
      alert(`Export failed: ${err.message}`);
    }
  };

  // ── Copy Python Code ────────────────────────────────────────────────────
  const handleCopyCode = () => {
    navigator.clipboard.writeText(pythonCleaningCode);
    setCodeCopied(true);
    setTimeout(() => setCodeCopied(false), 2000);
  };

  // Visible suggestions
  const visibleSuggestions = useMemo(() => {
    if (!scanData?.suggestions) return [];
    return scanData.suggestions.filter((s) => !dismissedSuggestions.has(s.id));
  }, [scanData, dismissedSuggestions]);

  // Clean dataset name display
  const datasetDisplayName = useMemo(() => {
    const nameWithoutExt = originalFilename.replace(/\.[^/.]+$/, "");
    return nameWithoutExt
      .split(/[_-]/)
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(" ");
  }, [originalFilename]);

  return (
    <div className="relative flex flex-col h-full w-full min-h-[calc(100vh-120px)] text-[#e3e3dd] select-text">
      
      {/* ── 1. TOP HEADER & WORKFLOW BAR ────────────────────────────────────── */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-3.5 pb-3 border-b border-[#43483f]/60 mb-3">
        {/* Left: Dataset Title & File Meta */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-9 h-9 rounded-xl bg-[#1e201d] text-[#9fbf8f] flex items-center justify-center border border-[#43483f] shrink-0 shadow-xs">
            <FileSpreadsheet size={18} />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-base font-semibold tracking-tight text-[#e3e3dd] truncate">
                {datasetDisplayName}
              </h1>
              <span className="text-xs text-[#8d9287] font-mono truncate max-w-[200px]">
                ({originalFilename})
              </span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-medium bg-[#1e201d] text-[#c3c8bc] border border-[#43483f]">
                {currentStats?.rows?.toLocaleString() || "..."} rows · {currentStats?.columns || "..."} cols
              </span>
            </div>
            {/* Cleaned vs Original toggle */}
            <div className="flex items-center gap-2 mt-1">
              <div className="flex items-center bg-[#1a1c19] p-0.5 rounded-lg border border-[#43483f]/80 text-[11px]">
                <button
                  onClick={() => setViewMode("cleaned")}
                  className={`px-2.5 py-0.5 rounded-md font-medium transition cursor-pointer flex items-center gap-1.5 ${
                    viewMode === "cleaned"
                      ? "bg-[#292a27] text-[#9fbf8f] shadow-xs"
                      : "text-[#8d9287] hover:text-[#e3e3dd]"
                  }`}
                >
                  <Sparkles size={11} />
                  <span>Cleaned</span>
                </button>
                <button
                  onClick={() => setViewMode("original")}
                  className={`px-2.5 py-0.5 rounded-md font-medium transition cursor-pointer flex items-center gap-1.5 ${
                    viewMode === "original"
                      ? "bg-[#292a27] text-[#e3c283] shadow-xs"
                      : "text-[#8d9287] hover:text-[#e3e3dd]"
                  }`}
                >
                  <span>Original</span>
                </button>
              </div>
              <span className="text-[10px] text-[#8d9287]">• Updated just now</span>
            </div>
          </div>
        </div>

        {/* Center: Workflow Stepper Indicator */}
        <div className="hidden xl:flex items-center gap-2 text-xs text-[#8d9287] bg-[#1a1c19] px-3.5 py-1.5 rounded-full border border-[#43483f]/60 shadow-xs">
          <span className="text-[#c3c8bc] font-mono">01 Upload</span>
          <span className="text-[#43483f]">───</span>
          <span className="text-[#9fbf8f] font-semibold flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-[#9fbf8f] animate-pulse" />
            <span className="font-mono">02 Clean</span>
          </span>
          <span className="text-[#43483f]">───</span>
          <span className="font-mono">03 Analyze</span>
          <span className="text-[#43483f]">───</span>
          <span className="font-mono">04 Dashboard</span>
        </div>

        {/* Right: Quick Action Controls */}
        <div className="flex items-center gap-2 flex-wrap self-end md:self-center">
          {/* Undo */}
          <button
            onClick={handleUndo}
            disabled={historyStack.length === 0}
            className="p-2 rounded-lg bg-[#1a1c19] hover:bg-[#292a27] text-[#c3c8bc] hover:text-[#e3e3dd] border border-[#43483f] transition disabled:opacity-30 cursor-pointer shadow-xs"
            title="Undo last transformation"
          >
            <RotateCcw size={14} />
          </button>

          {/* Reset */}
          <button
            onClick={handleResetToOriginal}
            className="px-3 py-1.5 rounded-lg bg-[#1a1c19] hover:bg-[#292a27] text-[#ffb4ab] border border-[#43483f] text-xs font-medium transition cursor-pointer flex items-center gap-1.5 shadow-xs"
            title="Reset dataset back to original raw file"
          >
            <RefreshCw size={12} />
            <span>Reset</span>
          </button>

          {/* Python Code View */}
          <button
            onClick={() => setIsCodeModalOpen(true)}
            className="px-3 py-1.5 rounded-lg bg-[#1a1c19] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] text-xs font-medium transition cursor-pointer flex items-center gap-1.5 shadow-xs"
          >
            <Code2 size={13} />
            <span>Python</span>
          </button>

          {/* AI Cleaning Drawer Toggle */}
          <button
            onClick={() => setIsAiDrawerOpen(!isAiDrawerOpen)}
            className={`px-3 py-1.5 rounded-lg border text-xs font-medium transition cursor-pointer flex items-center gap-1.5 shadow-xs ${
              isAiDrawerOpen
                ? "bg-[#292a27] border-[#9fbf8f] text-[#badba9]"
                : "bg-[#1a1c19] hover:bg-[#292a27] border-[#43483f] text-[#badba9]"
            }`}
          >
            <Bot size={13} className="text-[#9fbf8f]" />
            <span>AI Assistant</span>
            {visibleSuggestions.length > 0 && (
              <span className="w-4 h-4 rounded-full bg-[#9fbf8f] text-[#1c3713] font-bold text-[9px] flex items-center justify-center font-mono">
                {visibleSuggestions.length}
              </span>
            )}
          </button>

          {/* Start Analysis CTA */}
          <button
            onClick={() => {
              const fileToAnalyze = (changeLog && changeLog.length > 0) ? activeCleanFilename : originalFilename;
              onStartAnalysis(
                fileToAnalyze,
                tableData,
                pythonCleaningCode,
                scanData?.summary || {}
              );
            }}
            className="px-4 py-1.5 rounded-lg bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] font-semibold text-xs transition duration-200 shadow-sm active:scale-95 cursor-pointer flex items-center gap-1.5"
          >
            <span>Analyze</span>
            <ArrowRight size={13} />
          </button>
        </div>
      </div>

      {/* ── Operation Feedback Banner ────────────────────────────────────────── */}
      {opFeedback && (
        <div
          className={`mb-3 p-2.5 rounded-xl border text-xs flex items-center justify-between transition-all duration-300 ${
            opFeedback.type === "success"
              ? "bg-[#1c3713]/40 border-[#9fbf8f]/40 text-[#badba9]"
              : "bg-[#93000a]/30 border-[#ffb4ab]/40 text-[#ffb4ab]"
          }`}
        >
          <div className="flex items-center gap-2">
            {opFeedback.type === "success" ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />}
            <span>{opFeedback.msg}</span>
          </div>
          <button
            onClick={() => setOpFeedback(null)}
            className="p-1 text-current hover:opacity-80 cursor-pointer"
          >
            <X size={12} />
          </button>
        </div>
      )}

      {/* ── 2. HORIZONTAL DATA QUALITY BAR (Above Table) ─────────────────────── */}
      <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-3 p-3 bg-[#1e201d] rounded-xl border border-[#43483f]/70 mb-3 shadow-xs">
        {/* Quality Score & Core Metrics */}
        <div className="flex items-center gap-3 sm:gap-4 flex-wrap text-xs">
          {/* Quality Score badge */}
          <div className="flex items-center gap-2 pr-3 border-r border-[#43483f]/60">
            <span className="text-[11px] uppercase tracking-wider text-[#8d9287] font-semibold">
              Quality
            </span>
            <div
              className={`flex items-center gap-1 font-mono font-bold px-2.5 py-0.5 rounded-md border ${
                (scanData?.summary?.quality_score ?? 100) >= 85
                  ? "bg-[#1c3713]/50 text-[#badba9] border-[#9fbf8f]/40"
                  : "bg-[#5c4612]/50 text-[#e3c283] border-[#e3c283]/40"
              }`}
            >
              <TrendingUp size={12} />
              <span>{scanData?.summary?.quality_score ?? 100}%</span>
            </div>
          </div>

          {/* Metric Pills */}
          <div className="flex items-center gap-4 flex-wrap text-xs">
            <div className="flex items-center gap-1.5">
              <span className="text-[#8d9287]">Rows:</span>
              <span className="font-mono font-semibold text-[#e3e3dd]">
                {currentStats?.rows?.toLocaleString() || "-"}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[#8d9287]">Columns:</span>
              <span className="font-mono font-semibold text-[#e3e3dd]">
                {currentStats?.columns || "-"}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[#8d9287]">Missing:</span>
              <span
                className={`font-mono font-semibold ${
                  (currentStats?.missing_values ?? 0) > 0 ? "text-[#e3c283]" : "text-[#badba9]"
                }`}
              >
                {currentStats?.missing_values?.toLocaleString() || "0"}
              </span>
            </div>

            <div className="flex items-center gap-1.5">
              <span className="text-[#8d9287]">Duplicates:</span>
              <span
                className={`font-mono font-semibold ${
                  (currentStats?.duplicate_rows ?? 0) > 0 ? "text-[#ffb4ab]" : "text-[#badba9]"
                }`}
              >
                {currentStats?.duplicate_rows?.toLocaleString() || "0"}
              </span>
            </div>

            {scanData?.summary && scanData.summary.numeric_as_text_cols > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="text-[#8d9287]">Type Issues:</span>
                <span className="font-mono font-semibold text-[#e3c283]">
                  {scanData.summary.numeric_as_text_cols} cols
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Right side: Safe Fixes 1-Click Action */}
        <div className="flex items-center gap-2 self-end lg:self-center">
          <button
            onClick={() => setActivePopover(activePopover === "safeFixes" ? null : "safeFixes")}
            className="px-3 py-1.5 bg-[#292a27] hover:bg-[#343531] text-[#badba9] border border-[#9fbf8f]/40 rounded-lg text-xs font-semibold transition cursor-pointer flex items-center gap-1.5 shadow-xs"
          >
            <ShieldCheck size={13} className="text-[#9fbf8f]" />
            <span>Review Safe Fixes</span>
            {visibleSuggestions.length > 0 && (
              <span className="px-1.5 py-0.2 rounded bg-[#9fbf8f]/20 text-[#badba9] text-[10px] font-mono">
                {visibleSuggestions.length}
              </span>
            )}
          </button>
        </div>
      </div>

      {/* ── 3. ACTION TOOLBAR & VIEW TABS ────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 pb-2.5 mb-2">
        {/* Left: View Tabs + Transformation Tools */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Segmented Tab Switcher */}
          <div className="flex items-center bg-[#1a1c19] p-0.5 rounded-lg border border-[#43483f]/70 text-xs">
            <button
              onClick={() => setActiveTab("preview")}
              className={`px-3 py-1 rounded-md font-medium transition cursor-pointer flex items-center gap-1.5 ${
                activeTab === "preview"
                  ? "bg-[#292a27] text-[#9fbf8f] shadow-xs"
                  : "text-[#8d9287] hover:text-[#e3e3dd]"
              }`}
            >
              <TableIcon size={12} />
              <span>Preview</span>
            </button>
            <button
              onClick={() => setActiveTab("changes")}
              className={`px-3 py-1 rounded-md font-medium transition cursor-pointer flex items-center gap-1.5 ${
                activeTab === "changes"
                  ? "bg-[#292a27] text-[#badba9] shadow-xs"
                  : "text-[#8d9287] hover:text-[#e3e3dd]"
              }`}
            >
              <span>Changes</span>
              {changeLog.length > 0 && (
                <span className="px-1.5 py-0.2 rounded-full bg-[#1c3713] text-[#badba9] font-mono text-[10px] font-bold">
                  {changeLog.length}
                </span>
              )}
            </button>
            <button
              onClick={() => setActiveTab("compare")}
              className={`px-3 py-1 rounded-md font-medium transition cursor-pointer flex items-center gap-1.5 ${
                activeTab === "compare"
                  ? "bg-[#292a27] text-[#e3c283] shadow-xs"
                  : "text-[#8d9287] hover:text-[#e3e3dd]"
              }`}
            >
              <span>Compare</span>
            </button>
          </div>

          <div className="h-4 w-px bg-[#43483f]/60 mx-1 hidden sm:block" />

          {/* Quick Action Popovers Toolbar */}
          <div className="flex items-center gap-1.5 flex-wrap">
            {/* Missing Values Popover */}
            <div className="relative">
              <button
                onClick={() => setActivePopover(activePopover === "missing" ? null : "missing")}
                className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition cursor-pointer flex items-center gap-1.5 ${
                  activePopover === "missing"
                    ? "bg-[#292a27] border-[#9fbf8f] text-[#badba9]"
                    : "bg-[#1a1c19] hover:bg-[#292a27] border-[#43483f] text-[#c3c8bc]"
                }`}
              >
                <span>Missing Values</span>
                <ChevronDown size={11} />
              </button>

              {activePopover === "missing" && (
                <div className="absolute left-0 top-full mt-2 w-72 p-3 bg-[#1e201d] border border-[#43483f] rounded-xl shadow-xl z-30 space-y-2.5 text-xs">
                  <div className="flex justify-between items-center pb-1 border-b border-[#43483f]/60">
                    <span className="font-semibold text-[#e3e3dd]">Impute Missing Values</span>
                    <button onClick={() => setActivePopover(null)} className="text-[#8d9287] hover:text-[#e3e3dd]">
                      <X size={12} />
                    </button>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Target Column</label>
                    <select
                      value={missingCol}
                      onChange={(e) => setMissingCol(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      {tableData?.columns.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Strategy</label>
                    <select
                      value={missingStrategy}
                      onChange={(e) => setMissingStrategy(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      <option value="median">Fill with Median (Numeric)</option>
                      <option value="mean">Fill with Mean (Numeric)</option>
                      <option value="mode">Fill with Mode / Most Common</option>
                      <option value="ffill">Forward Fill (ffill)</option>
                      <option value="bfill">Backward Fill (bfill)</option>
                      <option value="drop_row">Drop Rows with Null</option>
                    </select>
                  </div>
                  <button
                    onClick={() => {
                      if (missingStrategy === "drop_row") {
                        handleExecuteOperation("drop_missing_rows", { column: missingCol });
                      } else {
                        handleExecuteOperation("fill_missing", { column: missingCol, strategy: missingStrategy });
                      }
                    }}
                    disabled={isPerformingOp}
                    className="w-full py-1.5 bg-[#9fbf8f] text-[#1c3713] font-semibold rounded-lg text-xs hover:bg-[#badba9] transition cursor-pointer"
                  >
                    Apply Imputation
                  </button>
                </div>
              )}
            </div>

            {/* Data Types Popover */}
            <div className="relative">
              <button
                onClick={() => setActivePopover(activePopover === "type" ? null : "type")}
                className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition cursor-pointer flex items-center gap-1.5 ${
                  activePopover === "type"
                    ? "bg-[#292a27] border-[#9fbf8f] text-[#badba9]"
                    : "bg-[#1a1c19] hover:bg-[#292a27] border-[#43483f] text-[#c3c8bc]"
                }`}
              >
                <span>Data Types</span>
                <ChevronDown size={11} />
              </button>

              {activePopover === "type" && (
                <div className="absolute left-0 top-full mt-2 w-72 p-3 bg-[#1e201d] border border-[#43483f] rounded-xl shadow-xl z-30 space-y-2.5 text-xs">
                  <div className="flex justify-between items-center pb-1 border-b border-[#43483f]/60">
                    <span className="font-semibold text-[#e3e3dd]">Convert Column Type</span>
                    <button onClick={() => setActivePopover(null)} className="text-[#8d9287] hover:text-[#e3e3dd]">
                      <X size={12} />
                    </button>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Column</label>
                    <select
                      value={typeCol}
                      onChange={(e) => setTypeCol(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      {tableData?.columns.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Target Type</label>
                    <select
                      value={targetType}
                      onChange={(e) => setTargetType(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      <option value="numeric">Numeric (Float / Int)</option>
                      <option value="datetime">Datetime (Date / Time)</option>
                      <option value="string">String / Text</option>
                      <option value="boolean">Boolean (True / False)</option>
                      <option value="category">Categorical</option>
                    </select>
                  </div>
                  <button
                    onClick={() => handleExecuteOperation("convert_type", { column: typeCol, target_type: targetType })}
                    disabled={isPerformingOp}
                    className="w-full py-1.5 bg-[#9fbf8f] text-[#1c3713] font-semibold rounded-lg text-xs hover:bg-[#badba9] transition cursor-pointer"
                  >
                    Convert Type
                  </button>
                </div>
              )}
            </div>

            {/* Text Cleanup Popover */}
            <div className="relative">
              <button
                onClick={() => setActivePopover(activePopover === "standardize" ? null : "standardize")}
                className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition cursor-pointer flex items-center gap-1.5 ${
                  activePopover === "standardize"
                    ? "bg-[#292a27] border-[#9fbf8f] text-[#badba9]"
                    : "bg-[#1a1c19] hover:bg-[#292a27] border-[#43483f] text-[#c3c8bc]"
                }`}
              >
                <span>Text Cleanup</span>
                <ChevronDown size={11} />
              </button>

              {activePopover === "standardize" && (
                <div className="absolute left-0 top-full mt-2 w-72 p-3 bg-[#1e201d] border border-[#43483f] rounded-xl shadow-xl z-30 space-y-2.5 text-xs">
                  <div className="flex justify-between items-center pb-1 border-b border-[#43483f]/60">
                    <span className="font-semibold text-[#e3e3dd]">Standardize Text & Casing</span>
                    <button onClick={() => setActivePopover(null)} className="text-[#8d9287] hover:text-[#e3e3dd]">
                      <X size={12} />
                    </button>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Column</label>
                    <select
                      value={standardizeCol}
                      onChange={(e) => setStandardizeCol(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      {tableData?.columns.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="text-[10px] text-[#8d9287] block mb-1">Casing Transformation</label>
                    <select
                      value={standardizeCasing}
                      onChange={(e) => setStandardizeCasing(e.target.value)}
                      className="w-full bg-[#121411] border border-[#43483f] rounded-lg px-2 py-1.5 text-xs text-[#e3e3dd]"
                    >
                      <option value="title">Title Case (e.g. New York)</option>
                      <option value="lower">lowercase (e.g. new york)</option>
                      <option value="upper">UPPERCASE (e.g. NEW YORK)</option>
                      <option value="strip_only">Trim Whitespace Only</option>
                    </select>
                  </div>
                  <button
                    onClick={() => handleExecuteOperation("standardize_text", { column: standardizeCol, casing: standardizeCasing })}
                    disabled={isPerformingOp}
                    className="w-full py-1.5 bg-[#9fbf8f] text-[#1c3713] font-semibold rounded-lg text-xs hover:bg-[#badba9] transition cursor-pointer"
                  >
                    Apply Text Cleanup
                  </button>
                </div>
              )}
            </div>

            {/* Compact Issues Popover */}
            <div className="relative">
              <button
                onClick={() => setActivePopover(activePopover === "issues" ? null : "issues")}
                className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition cursor-pointer flex items-center gap-1.5 ${
                  visibleSuggestions.length > 0
                    ? "bg-[#5c4612]/30 border-[#e3c283]/50 text-[#e3c283]"
                    : "bg-[#1a1c19] border-[#43483f] text-[#8d9287]"
                }`}
              >
                <AlertCircle size={12} />
                <span>Issues ({visibleSuggestions.length})</span>
                <ChevronDown size={11} />
              </button>

              {activePopover === "issues" && (
                <div className="absolute left-0 top-full mt-2 w-80 max-h-96 p-3 bg-[#1e201d] border border-[#43483f] rounded-xl shadow-xl z-30 flex flex-col gap-2.5 text-xs overflow-hidden">
                  <div className="flex justify-between items-center pb-1 border-b border-[#43483f]/60">
                    <span className="font-semibold text-[#e3e3dd]">Detected Cleaning Issues</span>
                    <span className="text-[10px] text-[#8d9287] font-mono">{visibleSuggestions.length} found</span>
                  </div>

                  <div className="overflow-y-auto space-y-2 max-h-64 pr-1">
                    {visibleSuggestions.length === 0 ? (
                      <div className="text-center py-6 text-xs text-[#8d9287]">
                        <CheckCircle2 size={20} className="text-[#9fbf8f] mx-auto mb-1.5" />
                        <span>No outstanding issues found!</span>
                      </div>
                    ) : (
                      visibleSuggestions.map((sug) => (
                        <div
                          key={sug.id}
                          className="p-2.5 rounded-lg bg-[#121411] border border-[#43483f]/60 hover:border-[#8d9287] transition space-y-1.5"
                        >
                          <div className="flex justify-between items-start">
                            <span className="text-[10px] font-bold text-[#e3c283] uppercase tracking-wide">
                              {sug.badge}
                            </span>
                            <button
                              onClick={() => handleIgnoreSuggestion(sug.id)}
                              className="text-[10px] text-[#8d9287] hover:text-[#ffb4ab] cursor-pointer"
                            >
                              Ignore
                            </button>
                          </div>
                          <p className="font-medium text-[#e3e3dd] text-xs">{sug.title}</p>
                          <p className="text-[11px] text-[#c3c8bc]">{sug.description}</p>
                          <button
                            onClick={() => handleApplySuggestion(sug)}
                            disabled={isPerformingOp}
                            className="w-full py-1 mt-1 bg-[#292a27] hover:bg-[#9fbf8f] hover:text-[#1c3713] text-[#badba9] text-xs font-medium rounded-md transition cursor-pointer"
                          >
                            Apply Fix
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right: Search & Selection Actions */}
        <div className="flex items-center gap-2.5 w-full sm:w-auto justify-between sm:justify-end">
          {selectedRowIndices.length > 0 && (
            <button
              onClick={handleDeleteSelectedRows}
              className="px-3 py-1 bg-[#93000a] text-white hover:bg-[#b00020] text-xs font-medium rounded-lg flex items-center gap-1.5 cursor-pointer shadow-xs transition"
            >
              <Trash2 size={12} />
              <span>Delete ({selectedRowIndices.length})</span>
            </button>
          )}

          {/* Search Table */}
          {activeTab === "preview" && (
            <div className="relative w-full sm:w-60">
              <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8d9287]" />
              <input
                type="text"
                placeholder="Search rows..."
                value={searchTerm}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  setCurrentPage(1);
                }}
                className="w-full pl-8 pr-3 py-1.5 bg-[#1a1c19] border border-[#43483f]/80 text-[#e3e3dd] placeholder-[#8d9287] rounded-lg text-xs focus:outline-none focus:border-[#9fbf8f] transition"
              />
            </div>
          )}
        </div>
      </div>

      {/* ── 4. MAIN WORKSPACE CONTENT & COLLAPSIBLE DRAWER ─────────────────────── */}
      <div className="relative flex-1 flex gap-4 overflow-hidden min-h-[500px]">
        
        {/* HERO DATA WORKSPACE (Occupies 100% or ~70% when drawer is open) */}
        <div className="flex-1 flex flex-col bg-[#1e201d] border border-[#43483f]/70 rounded-xl overflow-hidden shadow-xs">
          
          {/* TAB 1: HERO DATA TABLE */}
          {activeTab === "preview" && (
            <div className="flex-1 flex flex-col overflow-hidden">
              {/* Table Container */}
              <div className="flex-1 overflow-auto custom-scrollbar">
                {isLoadingTable ? (
                  <div className="flex items-center justify-center py-24 text-xs text-[#8d9287] gap-2">
                    <Loader2 size={16} className="animate-spin text-[#9fbf8f]" />
                    <span>Loading data records...</span>
                  </div>
                ) : !tableData || tableData.data.length === 0 ? (
                  <div className="text-center py-24 text-xs text-[#8d9287]">
                    No records found matching &quot;{searchTerm}&quot;
                  </div>
                ) : (
                  <table className="min-w-full divide-y divide-[#43483f]/60 text-left text-xs font-mono">
                    <thead className="bg-[#1a1c19] text-[#badba9] sticky top-0 z-10 select-none">
                      <tr>
                        {/* Checkbox column */}
                        <th className="px-3 py-2.5 w-8 border-b border-[#43483f]/80">
                          <input
                            type="checkbox"
                            checked={
                              selectedRowIndices.length > 0 &&
                              selectedRowIndices.length === tableData.data.length
                            }
                            onChange={(e) => {
                              if (e.target.checked) {
                                setSelectedRowIndices(tableData.data.map((r) => r._rowIndex));
                              } else {
                                setSelectedRowIndices([]);
                              }
                            }}
                            className="rounded accent-[#9fbf8f] cursor-pointer"
                          />
                        </th>

                        {/* Data Column Headers */}
                        {tableData.columns.map((col) => {
                          const isSorted = sortColumn === col;
                          return (
                            <th
                              key={col}
                              className="px-3.5 py-2.5 whitespace-nowrap border-b border-[#43483f]/80 hover:bg-[#292a27] transition font-semibold text-[#badba9] group relative"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <div
                                  onClick={() => {
                                    if (sortColumn === col) {
                                      setSortAscending(!sortAscending);
                                    } else {
                                      setSortColumn(col);
                                      setSortAscending(true);
                                    }
                                  }}
                                  className="flex items-center gap-1.5 cursor-pointer"
                                >
                                  <span>{col}</span>
                                  <ArrowUpDown
                                    size={11}
                                    className={`transition ${
                                      isSorted ? "opacity-100 text-[#9fbf8f]" : "opacity-30 group-hover:opacity-80"
                                    }`}
                                  />
                                </div>

                                {/* Column context dropdown trigger */}
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setSelectedColumnForMenu(col);
                                    setMissingCol(col);
                                    setTypeCol(col);
                                    setStandardizeCol(col);
                                    setRenameOldCol(col);
                                    setRenameNewCol(col);
                                    setDropColName(col);
                                    setActivePopover(activePopover === "columnMenu" && selectedColumnForMenu === col ? null : "columnMenu");
                                  }}
                                  className="opacity-0 group-hover:opacity-100 p-1 hover:bg-[#343531] rounded text-[#8d9287] hover:text-[#badba9] transition cursor-pointer"
                                  title={`Options for ${col}`}
                                >
                                  <MoreHorizontal size={12} />
                                </button>
                              </div>
                            </th>
                          );
                        })}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#43483f]/40 bg-[#1e201d]">
                      {tableData.data.map((row, rIdx) => {
                        const actualRowIdx = row._rowIndex ?? rIdx;
                        const isSelected = selectedRowIndices.includes(actualRowIdx);
                        return (
                          <tr
                            key={actualRowIdx}
                            className={`hover:bg-[#292a27]/50 transition ${
                              isSelected ? "bg-[#292a27]/90" : ""
                            }`}
                          >
                            {/* Row selection check */}
                            <td className="px-3 py-2 border-b border-[#43483f]/20">
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={(e) => {
                                  if (e.target.checked) {
                                    setSelectedRowIndices((prev) => [...prev, actualRowIdx]);
                                  } else {
                                    setSelectedRowIndices((prev) =>
                                      prev.filter((i) => i !== actualRowIdx)
                                    );
                                  }
                                }}
                                className="rounded accent-[#9fbf8f] cursor-pointer"
                              />
                            </td>

                            {/* Row data cells */}
                            {tableData.columns.map((col) => {
                              const cellVal = row[col];
                              const isEditing =
                                editingCell?.rowIdx === actualRowIdx &&
                                editingCell?.col === col;

                              return (
                                <td
                                  key={col}
                                  onDoubleClick={() =>
                                    setEditingCell({
                                      rowIdx: actualRowIdx,
                                      col,
                                      val: cellVal,
                                    })
                                  }
                                  className="px-3.5 py-2 whitespace-nowrap border-b border-[#43483f]/20 text-[#e3e3dd] text-[11px] group relative"
                                  title="Double click to edit cell"
                                >
                                  {isEditing ? (
                                    <div className="flex items-center gap-1">
                                      <input
                                        type="text"
                                        autoFocus
                                        value={editingCell.val}
                                        onChange={(e) =>
                                          setEditingCell({
                                            ...editingCell,
                                            val: e.target.value,
                                          })
                                        }
                                        onKeyDown={(e) => {
                                          if (e.key === "Enter") handleCommitCellEdit();
                                          if (e.key === "Escape") setEditingCell(null);
                                        }}
                                        className="px-2 py-1 bg-[#121411] border border-[#9fbf8f] rounded text-[#badba9] text-xs focus:outline-none w-36"
                                      />
                                      <button
                                        onClick={handleCommitCellEdit}
                                        className="p-1 rounded bg-[#9fbf8f] text-[#1c3713] cursor-pointer"
                                      >
                                        <Check size={11} />
                                      </button>
                                      <button
                                        onClick={() => setEditingCell(null)}
                                        className="p-1 rounded bg-[#292a27] text-[#8d9287] cursor-pointer"
                                      >
                                        <X size={11} />
                                      </button>
                                    </div>
                                  ) : (
                                    <div className="flex items-center justify-between gap-2">
                                      <span
                                        className={
                                          cellVal === "" || cellVal === null
                                            ? "text-[#8d9287] italic"
                                            : ""
                                        }
                                      >
                                        {cellVal === "" || cellVal === null
                                          ? "<null>"
                                          : String(cellVal)}
                                      </span>
                                      <button
                                        onClick={() =>
                                          setEditingCell({
                                            rowIdx: actualRowIdx,
                                            col,
                                            val: cellVal,
                                          })
                                        }
                                        className="opacity-0 group-hover:opacity-100 p-0.5 text-[#8d9287] hover:text-[#badba9] transition cursor-pointer"
                                      >
                                        <Edit3 size={11} />
                                      </button>
                                    </div>
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>

              {/* Table Footer & Pagination */}
              <div className="px-3.5 py-2.5 bg-[#1a1c19] border-t border-[#43483f]/60 flex flex-col sm:flex-row justify-between items-center gap-2 text-xs text-[#c3c8bc]">
                <div className="flex items-center gap-2">
                  <span>
                    Page <span className="font-mono font-medium">{tableData?.page || 1}</span> of{" "}
                    <span className="font-mono font-medium">{tableData?.total_pages || 1}</span>
                  </span>
                  <span className="text-[#8d9287]">•</span>
                  <span>
                    <span className="font-mono font-medium">
                      {tableData?.total_rows?.toLocaleString() || 0}
                    </span>{" "}
                    total records
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <select
                    value={pageSize}
                    onChange={(e) => {
                      setPageSize(Number(e.target.value));
                      setCurrentPage(1);
                    }}
                    className="bg-[#1e201d] border border-[#43483f] rounded-md px-2 py-0.5 text-xs text-[#e3e3dd]"
                  >
                    <option value={10}>10 / page</option>
                    <option value={25}>25 / page</option>
                    <option value={50}>50 / page</option>
                    <option value={100}>100 / page</option>
                  </select>

                  <button
                    onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                    disabled={currentPage === 1}
                    className="px-2.5 py-0.5 rounded-md bg-[#1e201d] border border-[#43483f] hover:bg-[#292a27] disabled:opacity-30 cursor-pointer"
                  >
                    Prev
                  </button>
                  <button
                    onClick={() =>
                      setCurrentPage((p) =>
                        tableData?.total_pages ? Math.min(tableData.total_pages, p + 1) : p + 1
                      )
                    }
                    disabled={!tableData || currentPage >= tableData.total_pages}
                    className="px-2.5 py-0.5 rounded-md bg-[#1e201d] border border-[#43483f] hover:bg-[#292a27] disabled:opacity-30 cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: AUDIT LOG (Changes) */}
          {activeTab === "changes" && (
            <div className="p-5 space-y-4 flex-1 overflow-y-auto custom-scrollbar">
              <div className="space-y-1">
                <h3 className="text-sm font-semibold text-[#e3e3dd]">Data Cleaning Audit Trail</h3>
                <p className="text-xs text-[#c3c8bc]">
                  Chronological record of all transformations applied to this working dataset.
                </p>
              </div>

              {changeLog.length === 0 ? (
                <div className="text-center py-16 text-xs text-[#8d9287]">
                  No transformations applied yet. Use Safe Fixes, manual tools, or the AI Assistant to clean.
                </div>
              ) : (
                <div className="space-y-2">
                  {changeLog.map((log, idx) => (
                    <div
                      key={idx}
                      className="p-3 rounded-xl bg-[#1a1c19] border border-[#43483f]/60 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2 text-xs"
                    >
                      <div className="space-y-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="px-2 py-0.5 rounded-md bg-[#292a27] text-[#badba9] text-[10px] font-bold font-mono uppercase tracking-wider">
                            {log.operation}
                          </span>
                          <span className="font-semibold text-[#e3e3dd]">{log.column}</span>
                        </div>
                        {log.details && (
                          <p className="text-[11px] font-mono text-[#8d9287] truncate max-w-xl">{log.details}</p>
                        )}
                      </div>
                      <span className="px-2.5 py-1 rounded-md bg-[#121411] text-[#badba9] font-mono font-medium text-[11px] shrink-0 border border-[#43483f]/40">
                        {log.changes}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* TAB 3: BEFORE VS AFTER RECONCILIATION & VALIDATION */}
          {activeTab === "compare" && (
            <div className="p-5 space-y-5 flex-1 overflow-y-auto custom-scrollbar">
              <div className="space-y-1">
                <h3 className="text-sm font-semibold text-[#e3e3dd]">Before vs After Data Transformation</h3>
                <p className="text-xs text-[#c3c8bc]">
                  Side-by-side verification of raw uploaded data versus the active cleaned dataset.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* Before Card */}
                <div className="p-4 rounded-xl bg-[#1a1c19] border border-[#43483f]/70 space-y-3">
                  <div className="flex justify-between items-center border-b border-[#43483f]/50 pb-2">
                    <span className="text-xs font-bold text-[#e3c283] uppercase tracking-wider">
                      📄 Raw Input
                    </span>
                    <span className="text-[10px] text-[#8d9287]">Original File</span>
                  </div>
                  <div className="space-y-2 text-xs">
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Total Rows:</span>
                      <span className="font-mono font-semibold text-[#e3e3dd]">{beforeStats?.rows?.toLocaleString() || "-"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Total Columns:</span>
                      <span className="font-mono font-semibold text-[#e3e3dd]">{beforeStats?.columns || "-"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Missing Cells:</span>
                      <span className="font-mono font-semibold text-[#ffb4ab]">{beforeStats?.missing_values?.toLocaleString() || "0"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Duplicate Rows:</span>
                      <span className="font-mono font-semibold text-[#ffb4ab]">{beforeStats?.duplicate_rows?.toLocaleString() || "0"}</span>
                    </div>
                  </div>
                </div>

                {/* After Card */}
                <div className="p-4 rounded-xl bg-[#1a1c19] border border-[#9fbf8f]/40 space-y-3">
                  <div className="flex justify-between items-center border-b border-[#43483f]/50 pb-2">
                    <span className="text-xs font-bold text-[#9fbf8f] uppercase tracking-wider">
                      ✨ Cleaned Dataset
                    </span>
                    <span className="text-[10px] text-[#badba9]">Ready for Analysis</span>
                  </div>
                  <div className="space-y-2 text-xs">
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Total Rows:</span>
                      <span className="font-mono font-semibold text-[#badba9]">{currentStats?.rows?.toLocaleString() || "-"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Total Columns:</span>
                      <span className="font-mono font-semibold text-[#badba9]">{currentStats?.columns || "-"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Missing Cells:</span>
                      <span className="font-mono font-semibold text-[#badba9]">{currentStats?.missing_values?.toLocaleString() || "0"}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#8d9287]">Duplicate Rows:</span>
                      <span className="font-mono font-semibold text-[#badba9]">{currentStats?.duplicate_rows?.toLocaleString() || "0"}</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* Validation Checklist */}
              <div className="p-4 rounded-xl bg-[#1a1c19] border border-[#43483f]/70 space-y-3">
                <h4 className="text-xs font-bold text-[#e3e3dd] uppercase tracking-wider">
                  Pre-Analysis Validation Checklist
                </h4>
                <div className="space-y-2 text-xs">
                  {validationResult?.checks?.map((chk) => (
                    <div key={chk.id} className="flex items-center justify-between p-2 rounded-lg bg-[#1e201d] border border-[#43483f]/50">
                      <div className="flex items-center gap-2">
                        {chk.passed ? (
                          <CheckCircle2 size={14} className="text-[#9fbf8f]" />
                        ) : (
                          <AlertTriangle size={14} className="text-[#e3c283]" />
                        )}
                        <span className="text-[#e3e3dd]">{chk.label}</span>
                      </div>
                      <span className={`text-[11px] font-mono ${chk.passed ? "text-[#badba9]" : "text-[#e3c283]"}`}>
                        {chk.status}
                      </span>
                    </div>
                  )) || (
                    <p className="text-xs text-[#8d9287]">Validation in progress...</p>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* ── COLLAPSIBLE RIGHT DRAWER: AI CLEANING ASSISTANT ─────────────────── */}
        <AnimatePresence>
          {isAiDrawerOpen && (
            <motion.div
              initial={{ x: 380, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 380, opacity: 0 }}
              transition={{ type: "spring", damping: 28, stiffness: 300 }}
              className="w-full sm:w-96 flex flex-col bg-[#1e201d] border border-[#43483f] rounded-xl shadow-2xl overflow-hidden z-20 shrink-0"
            >
              {/* Drawer Header */}
              <div className="p-3.5 border-b border-[#43483f]/70 flex items-center justify-between bg-[#1a1c19]">
                <div className="flex items-center gap-2">
                  <div className="w-7 h-7 rounded-lg bg-[#292a27] text-[#9fbf8f] flex items-center justify-center border border-[#43483f]">
                    <Bot size={14} />
                  </div>
                  <div>
                    <h3 className="text-xs font-semibold text-[#e3e3dd]">AI Cleaning Assistant</h3>
                    <span className="text-[10px] text-[#8d9287]">Natural Language Copilot</span>
                  </div>
                </div>
                <button
                  onClick={() => setIsAiDrawerOpen(false)}
                  className="p-1 text-[#8d9287] hover:text-[#e3e3dd] rounded-md hover:bg-[#292a27] cursor-pointer"
                >
                  <X size={14} />
                </button>
              </div>

              {/* Proactive Issues Alert */}
              {visibleSuggestions.length > 0 && (
                <div className="p-3 bg-[#1c3713]/25 border-b border-[#43483f]/60 space-y-2">
                  <div className="flex justify-between items-center">
                    <span className="text-xs font-semibold text-[#badba9]">
                      Found {visibleSuggestions.length} cleaning issue{visibleSuggestions.length > 1 ? "s" : ""}
                    </span>
                    <span className="text-[10px] text-[#9fbf8f] font-mono">1-click fix</span>
                  </div>
                  <p className="text-[11px] text-[#c3c8bc] leading-tight">
                    Null values and type formatting can be resolved automatically.
                  </p>
                  <button
                    onClick={() => handleAutoClean(true)}
                    disabled={isPerformingOp}
                    className="w-full py-1.5 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-semibold rounded-lg transition cursor-pointer flex items-center justify-center gap-1.5 shadow-xs"
                  >
                    <Sparkles size={12} />
                    <span>Apply All Safe Fixes</span>
                  </button>
                </div>
              )}

              {/* Quick Prompt Pills */}
              <div className="p-2 border-b border-[#43483f]/60 bg-[#1a1c19] flex gap-1.5 overflow-x-auto custom-scrollbar">
                {[
                  "Remove duplicate rows",
                  "Fill missing with median",
                  "Standardize title casing",
                  "Trim whitespace in text",
                ].map((pill, i) => (
                  <button
                    key={i}
                    onClick={() => handleSendChat(pill)}
                    className="whitespace-nowrap px-2.5 py-1 rounded-md bg-[#292a27] hover:bg-[#9fbf8f] hover:text-[#1c3713] text-[#c3c8bc] text-[10px] transition cursor-pointer border border-[#43483f]/60"
                  >
                    {pill}
                  </button>
                ))}
              </div>

              {/* Chat Stream */}
              <div className="flex-1 p-3.5 overflow-y-auto space-y-3 custom-scrollbar text-xs">
                {chatMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex flex-col gap-1 max-w-[92%] ${
                      msg.role === "user" ? "ml-auto items-end" : "mr-auto items-start"
                    }`}
                  >
                    <div
                      className={`p-3 rounded-xl ${
                        msg.role === "user"
                          ? "bg-[#9fbf8f] text-[#1c3713] font-medium rounded-tr-xs"
                          : "bg-[#1a1c19] text-[#e3e3dd] border border-[#43483f]/70 rounded-tl-xs leading-relaxed"
                      }`}
                    >
                      <p className="whitespace-pre-wrap">{msg.content}</p>

                      {msg.code && (
                        <div className="mt-2 pt-2 border-t border-[#43483f]/60 font-mono text-[10px] text-[#badba9] bg-[#121411] p-2 rounded-md overflow-x-auto">
                          <code>{msg.code}</code>
                        </div>
                      )}
                    </div>
                  </div>
                ))}

                {isChatLoading && (
                  <div className="flex items-center gap-2 text-xs text-[#8d9287] p-2 bg-[#1a1c19] rounded-lg border border-[#43483f] w-fit">
                    <Loader2 size={12} className="animate-spin text-[#9fbf8f]" />
                    <span>Executing transformation...</span>
                  </div>
                )}

                <div ref={chatBottomRef} />
              </div>

              {/* Chat Input */}
              <div className="p-3 border-t border-[#43483f]/70 bg-[#1a1c19]">
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleSendChat();
                  }}
                  className="flex items-center gap-2"
                >
                  <input
                    type="text"
                    placeholder="Ask AI to clean, format, or filter..."
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    disabled={isChatLoading}
                    className="flex-1 px-3 py-1.5 bg-[#121411] border border-[#43483f] text-[#e3e3dd] placeholder-[#8d9287] rounded-lg text-xs focus:outline-none focus:border-[#9fbf8f]"
                  />
                  <button
                    type="submit"
                    disabled={!chatInput.trim() || isChatLoading}
                    className="p-2 bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] rounded-lg disabled:opacity-40 transition cursor-pointer"
                  >
                    <Send size={13} />
                  </button>
                </form>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* ── 5. STICKY BOTTOM ACTION BAR ───────────────────────────────────────── */}
      <div className="sticky bottom-0 z-20 mt-3 p-3 bg-[#1a1c19] border border-[#43483f]/80 rounded-xl flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 shadow-lg text-xs">
        {/* Left: Summary statement */}
        <div className="flex items-center gap-2.5 flex-wrap">
          <div className="flex items-center gap-1.5 text-[#badba9] font-medium">
            <CheckCircle2 size={14} className="text-[#9fbf8f]" />
            <span>Dataset Ready</span>
          </div>
          <span className="text-[#8d9287] hidden sm:inline">•</span>
          <span className="text-[#c3c8bc] font-mono">
            {currentStats?.rows?.toLocaleString() || 0} rows · {currentStats?.columns || 0} columns
          </span>
          <span className="text-[#8d9287] hidden sm:inline">•</span>
          <span className="text-[#badba9] font-mono">
            {changeLog.length} transformation{changeLog.length === 1 ? "" : "s"} applied
          </span>
        </div>

        {/* Right: Actions */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Quick Export Menu */}
          <div className="relative">
            <button
              onClick={() => setActivePopover(activePopover === "export" ? null : "export")}
              className="px-3 py-1.5 bg-[#292a27] hover:bg-[#343531] text-[#c3c8bc] border border-[#43483f] rounded-lg text-xs font-medium transition cursor-pointer flex items-center gap-1.5 shadow-xs"
            >
              <Download size={12} />
              <span>Export</span>
              <ChevronDown size={11} />
            </button>

            {activePopover === "export" && (
              <div className="absolute right-0 bottom-full mb-2 w-48 p-1.5 bg-[#1e201d] border border-[#43483f] rounded-xl shadow-xl z-30 space-y-1 text-xs">
                <button
                  onClick={() => handleQuickExport("csv")}
                  className="w-full text-left px-3 py-1.5 hover:bg-[#292a27] rounded-md text-[#e3e3dd] flex items-center justify-between cursor-pointer"
                >
                  <span>Cleaned CSV</span>
                  <span className="text-[10px] text-[#8d9287]">.csv</span>
                </button>
                <button
                  onClick={() => handleQuickExport("python")}
                  className="w-full text-left px-3 py-1.5 hover:bg-[#292a27] rounded-md text-[#badba9] flex items-center justify-between cursor-pointer"
                >
                  <span>Python Script</span>
                  <span className="text-[10px] text-[#8d9287]">.py</span>
                </button>
                <button
                  onClick={() => handleQuickExport("notebook")}
                  className="w-full text-left px-3 py-1.5 hover:bg-[#292a27] rounded-md text-[#e3c283] flex items-center justify-between cursor-pointer"
                >
                  <span>Jupyter Notebook</span>
                  <span className="text-[10px] text-[#8d9287]">.ipynb</span>
                </button>
              </div>
            )}
          </div>

          <button
            onClick={handleResetToOriginal}
            className="px-3 py-1.5 bg-[#292a27] hover:bg-[#343531] text-[#ffb4ab] border border-[#43483f] rounded-lg text-xs font-medium transition cursor-pointer"
          >
            Reset
          </button>

          {/* Primary CTA */}
          <button
            onClick={() => {
              const fileToAnalyze = (changeLog && changeLog.length > 0) ? activeCleanFilename : originalFilename;
              onStartAnalysis(
                fileToAnalyze,
                tableData,
                pythonCleaningCode,
                scanData?.summary || {}
              );
            }}
            className="px-5 py-1.5 bg-[#9fbf8f] hover:bg-[#badba9] text-[#1c3713] rounded-lg text-xs font-semibold transition cursor-pointer flex items-center gap-1.5 shadow-sm active:scale-95"
          >
            <span>Start Analysis</span>
            <ArrowRight size={13} />
          </button>
        </div>
      </div>

      {/* ── 6. COLUMN CONTEXT MENU POPOVER ─────────────────────────────────────── */}
      {activePopover === "columnMenu" && selectedColumnForMenu && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs">
          <div className="w-full max-w-sm bg-[#1e201d] border border-[#43483f] rounded-xl shadow-2xl overflow-hidden p-4 space-y-3.5 text-xs">
            <div className="flex justify-between items-center border-b border-[#43483f]/60 pb-2">
              <div className="flex items-center gap-2">
                <Settings2 size={15} className="text-[#9fbf8f]" />
                <span className="font-semibold text-sm text-[#e3e3dd]">Column: {selectedColumnForMenu}</span>
              </div>
              <button
                onClick={() => setActivePopover(null)}
                className="text-[#8d9287] hover:text-[#e3e3dd] p-1"
              >
                <X size={14} />
              </button>
            </div>

            <div className="space-y-2">
              {/* Sort Asc/Desc */}
              <div className="grid grid-cols-2 gap-2">
                <button
                  onClick={() => {
                    setSortColumn(selectedColumnForMenu);
                    setSortAscending(true);
                    setActivePopover(null);
                  }}
                  className="py-1.5 px-2.5 bg-[#121411] hover:bg-[#292a27] border border-[#43483f] rounded-lg text-[#badba9] text-xs font-medium cursor-pointer text-center"
                >
                  Sort Ascending ↑
                </button>
                <button
                  onClick={() => {
                    setSortColumn(selectedColumnForMenu);
                    setSortAscending(false);
                    setActivePopover(null);
                  }}
                  className="py-1.5 px-2.5 bg-[#121411] hover:bg-[#292a27] border border-[#43483f] rounded-lg text-[#badba9] text-xs font-medium cursor-pointer text-center"
                >
                  Sort Descending ↓
                </button>
              </div>

              {/* Quick Missing Value */}
              <div className="p-2.5 bg-[#121411] border border-[#43483f]/60 rounded-lg space-y-2">
                <label className="text-[10px] font-bold text-[#e3c283] uppercase tracking-wide block">
                  Handle Missing in {selectedColumnForMenu}
                </label>
                <div className="flex gap-2">
                  <select
                    value={missingStrategy}
                    onChange={(e) => setMissingStrategy(e.target.value)}
                    className="flex-1 bg-[#1e201d] border border-[#43483f] rounded-md px-2 py-1 text-xs text-[#e3e3dd]"
                  >
                    <option value="median">Median</option>
                    <option value="mean">Mean</option>
                    <option value="mode">Mode</option>
                    <option value="ffill">Forward Fill</option>
                    <option value="drop_row">Drop Rows</option>
                  </select>
                  <button
                    onClick={() => {
                      if (missingStrategy === "drop_row") {
                        handleExecuteOperation("drop_missing_rows", { column: selectedColumnForMenu });
                      } else {
                        handleExecuteOperation("fill_missing", { column: selectedColumnForMenu, strategy: missingStrategy });
                      }
                    }}
                    className="px-3 py-1 bg-[#9fbf8f] text-[#1c3713] font-semibold rounded-md text-xs hover:bg-[#badba9] cursor-pointer"
                  >
                    Fill
                  </button>
                </div>
              </div>

              {/* Rename Column */}
              <div className="p-2.5 bg-[#121411] border border-[#43483f]/60 rounded-lg space-y-2">
                <label className="text-[10px] font-bold text-[#badba9] uppercase tracking-wide block">
                  Rename Column
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={renameNewCol}
                    onChange={(e) => setRenameNewCol(e.target.value)}
                    placeholder="New column name..."
                    className="flex-1 bg-[#1e201d] border border-[#43483f] rounded-md px-2 py-1 text-xs text-[#e3e3dd]"
                  />
                  <button
                    onClick={() => {
                      if (renameNewCol && renameNewCol !== selectedColumnForMenu) {
                        handleExecuteOperation("rename_column", {
                          old_name: selectedColumnForMenu,
                          new_name: renameNewCol,
                        });
                      }
                    }}
                    disabled={!renameNewCol || renameNewCol === selectedColumnForMenu}
                    className="px-3 py-1 bg-[#badba9] text-[#1c3713] font-semibold rounded-md text-xs hover:bg-[#9fbf8f] disabled:opacity-40 cursor-pointer"
                  >
                    Rename
                  </button>
                </div>
              </div>

              {/* Drop Column */}
              <button
                onClick={() => {
                  if (confirm(`Drop column '${selectedColumnForMenu}' from dataset?`)) {
                    handleExecuteOperation("drop_column", { column: selectedColumnForMenu });
                  }
                }}
                className="w-full py-2 bg-[#93000a]/30 hover:bg-[#93000a] text-[#ffb4ab] hover:text-white border border-[#ffb4ab]/30 rounded-lg text-xs font-semibold transition cursor-pointer flex items-center justify-center gap-1.5"
              >
                <Trash2 size={12} />
                <span>Drop Column from Dataset</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── 7. REVIEW SAFE FIXES MODAL ────────────────────────────────────────── */}
      {activePopover === "safeFixes" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
          <div className="w-full max-w-lg bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-2xl overflow-hidden p-5 space-y-4 text-xs">
            <div className="flex justify-between items-start border-b border-[#43483f]/60 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#e3e3dd] flex items-center gap-2">
                  <ShieldCheck size={16} className="text-[#9fbf8f]" />
                  <span>Review Safe Cleaning Fixes</span>
                </h3>
                <p className="text-xs text-[#c3c8bc] mt-0.5">
                  Safe transformations that improve data cleanliness without losing valid records.
                </p>
              </div>
              <button onClick={() => setActivePopover(null)} className="p-1 text-[#8d9287] hover:text-[#e3e3dd]">
                <X size={15} />
              </button>
            </div>

            {/* List of Safe Actions */}
            <div className="space-y-2">
              <div className="p-3 bg-[#121411] border border-[#43483f]/60 rounded-xl space-y-2">
                <span className="text-[10px] font-bold text-[#badba9] uppercase tracking-wider block">
                  Automatic Safe Fixes:
                </span>
                <ul className="space-y-1.5 text-xs text-[#c3c8bc]">
                  <li className="flex items-center gap-2">
                    <CheckCircle2 size={13} className="text-[#9fbf8f]" />
                    <span>Deduplicate identical rows (preserves 1st occurrence)</span>
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 size={13} className="text-[#9fbf8f]" />
                    <span>Trim trailing & leading whitespace across text columns</span>
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 size={13} className="text-[#9fbf8f]" />
                    <span>Normalize text casing to clean Title Case</span>
                  </li>
                  <li className="flex items-center gap-2">
                    <CheckCircle2 size={13} className="text-[#9fbf8f]" />
                    <span>Convert numeric strings and ISO date strings to native types</span>
                  </li>
                </ul>
              </div>

              {visibleSuggestions.length > 0 && (
                <div className="p-3 bg-[#121411] border border-[#e3c283]/30 rounded-xl space-y-1.5">
                  <span className="text-[10px] font-bold text-[#e3c283] uppercase tracking-wider block">
                    {visibleSuggestions.length} Specific Suggestions Detected:
                  </span>
                  <div className="max-h-36 overflow-y-auto space-y-1 pr-1">
                    {visibleSuggestions.map((sug) => (
                      <div key={sug.id} className="text-[11px] text-[#c3c8bc] flex justify-between">
                        <span>• {sug.title}</span>
                        <span className="font-mono text-[#8d9287]">{sug.badge}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#43483f]/60">
              <button
                onClick={() => setActivePopover(null)}
                className="px-4 py-1.5 rounded-lg bg-[#292a27] text-[#c3c8bc] hover:text-[#e3e3dd] text-xs font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={() => handleAutoClean(true)}
                disabled={isPerformingOp}
                className="px-5 py-1.5 rounded-lg bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-semibold transition cursor-pointer flex items-center gap-1.5 shadow-sm"
              >
                {isPerformingOp ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />}
                <span>Apply Safe Fixes</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── 8. PYTHON CLEANING SCRIPT MODAL ───────────────────────────────────── */}
      {isCodeModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="w-full max-w-2xl bg-[#1e201d] border border-[#43483f] rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
            <div className="p-4 border-b border-[#43483f] flex justify-between items-center bg-[#1a1c19]">
              <div className="flex items-center gap-2">
                <Code2 size={16} className="text-[#9fbf8f]" />
                <h3 className="text-sm font-semibold text-[#e3e3dd]">Generated Python Cleaning Script</h3>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleCopyCode}
                  className="px-3 py-1 bg-[#292a27] hover:bg-[#343531] text-[#badba9] border border-[#43483f] rounded-lg text-xs font-medium transition cursor-pointer flex items-center gap-1"
                >
                  {codeCopied ? <Check size={12} /> : <Copy size={12} />}
                  <span>{codeCopied ? "Copied!" : "Copy Code"}</span>
                </button>
                <button
                  onClick={() => setIsCodeModalOpen(false)}
                  className="p-1 rounded-lg text-[#8d9287] hover:text-[#e3e3dd] cursor-pointer"
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            <div className="p-4 flex-1 overflow-auto bg-[#121411]">
              <pre className="font-mono text-xs text-[#badba9] leading-relaxed whitespace-pre-wrap">
                <code>{pythonCleaningCode}</code>
              </pre>
            </div>

            <div className="p-3 bg-[#1a1c19] border-t border-[#43483f] flex justify-between items-center text-xs text-[#8d9287]">
              <span>Pure pandas & NumPy code • 100% reproducible data pipeline</span>
              <button
                onClick={() => handleQuickExport("python")}
                className="text-[#badba9] hover:underline cursor-pointer"
              >
                Download .py file
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
