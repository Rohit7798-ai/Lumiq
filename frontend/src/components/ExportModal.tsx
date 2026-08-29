"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  X,
  FileText,
  BookOpen,
  Archive,
  CheckCircle2,
  Loader2,
  Download,
  Sliders,
  Eye,
  FileSpreadsheet,
  AlertCircle,
} from "lucide-react";
import { API_BASE_URL } from "../services/constants";
import {
  AnalysisReport,
  ExportConfig,
  ExportPreview,
  buildAnalysisReportFromState,
} from "../services/analysisReportBuilder";

interface ExportModalProps {
  isOpen: boolean;
  onClose: () => void;
  filename: string | null;
  messages?: any[];
  artifacts?: any[];
  previewData?: any;
  dashboardData?: any;
}

export default function ExportModal({
  isOpen,
  onClose,
  filename,
  messages = [],
  artifacts = [],
  previewData,
  dashboardData,
}: ExportModalProps) {
  // Format selection: "both" | "notebook" | "pdf"
  const [selectedFormat, setSelectedFormat] = useState<"notebook" | "pdf" | "both">("both");

  // Config State
  const [reportTitle, setReportTitle] = useState("");
  const [author, setAuthor] = useState("Lumiq Analyst");
  const [includeCode, setIncludeCode] = useState(true);
  const [includeDatasetSummary, setIncludeDatasetSummary] = useState(true);
  const [includeCharts, setIncludeCharts] = useState(true);
  const [includeInsights, setIncludeInsights] = useState(true);
  const [includeOutputs, setIncludeOutputs] = useState(true);
  const [includeTOC, setIncludeTOC] = useState(true);
  const [includeDatasetFile, setIncludeDatasetFile] = useState(false);

  // UI Flow & Generation state
  const [isExporting, setIsExporting] = useState(false);
  const [exportStepIndex, setExportStepIndex] = useState(0);
  const [exportError, setExportError] = useState<string | null>(null);
  const [isSuccess, setIsSuccess] = useState(false);

  // Step labels for progress UI
  const steps = [
    "Collecting analysis state",
    "Validating code & charts",
    "Building Jupyter Notebook (.ipynb)",
    "Generating Professional PDF",
    "Finalizing export package",
  ];

  // Construct report memoized from active session state
  const report: AnalysisReport | null = useMemo(() => {
    if (!isOpen) return null;
    return buildAnalysisReportFromState({
      filename,
      messages,
      artifacts,
      previewData,
      dashboardData,
      customTitle: reportTitle || undefined,
    });
  }, [isOpen, filename, messages, artifacts, previewData, dashboardData, reportTitle]);

  // Compute preview metrics deterministically with useMemo
  const preview: ExportPreview | null = useMemo(() => {
    if (!report) return null;
    const title = reportTitle || report.title;
    const sectionsCount = 8;
    const chartsCount = includeCharts ? report.charts.length : 0;
    const codeBlocksCount = includeCode ? report.codeBlocks.length : 0;
    const tablesCount = includeDatasetSummary ? 1 : 0;
    const findingsCount = includeInsights ? report.findings.length : 0;

    const estimatedPdfPages = Math.max(2, 2 + Math.ceil(chartsCount * 0.7) + Math.ceil(codeBlocksCount * 0.4));
    const estimatedNotebookCells = 8 + (codeBlocksCount * 2);

    return {
      reportTitle: title,
      sectionsCount,
      chartsCount,
      codeBlocksCount,
      tablesCount,
      findingsCount,
      estimatedPdfPages,
      estimatedNotebookCells,
    };
  }, [report, reportTitle, includeCharts, includeCode, includeDatasetSummary, includeInsights]);

  // Reset export status when opening/closing modal
  useEffect(() => {
    if (isOpen) {
      setIsSuccess(false);
      setExportError(null);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleRunExport = async () => {
    if (!report) return;
    setIsExporting(true);
    setExportError(null);
    setExportStepIndex(0);

    // Step animation timer
    const interval = setInterval(() => {
      setExportStepIndex((prev) => (prev < steps.length - 1 ? prev + 1 : prev));
    }, 450);

    const config: ExportConfig = {
      reportTitle: reportTitle || report.title,
      author,
      includeCode,
      includeDatasetSummary,
      includeCharts,
      includeInsights,
      includeOutputs,
      includeTOC,
      includeDatasetFile,
      format: selectedFormat,
    };

    try {
      const res = await fetch(`${API_BASE_URL}/api/export/analysis`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report, config }),
      });

      clearInterval(interval);
      setExportStepIndex(steps.length - 1);

      if (!res.ok) {
        const errJson = await res.json().catch(() => ({ detail: "Export generation failed" }));
        throw new Error(errJson.detail || "Export generation failed");
      }

      // Download file blob
      const blob = await res.blob();
      const headerDisposition = res.headers.get("Content-Disposition");
      let downloadFilename = `Lumiq_Analysis_${Date.now()}`;
      if (headerDisposition && headerDisposition.includes("filename=")) {
        downloadFilename = headerDisposition.split("filename=")[1].replace(/"/g, "");
      } else {
        const ext = selectedFormat === "notebook" ? "ipynb" : selectedFormat === "pdf" ? "pdf" : "zip";
        downloadFilename += `.${ext}`;
      }

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = downloadFilename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);

      setIsSuccess(true);
    } catch (err: any) {
      clearInterval(interval);
      setExportError(err.message || "Failed to generate export file.");
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-[#1e201d] text-[#e3e3dd] border border-[#43483f] rounded-2xl w-full max-w-3xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden">
        
        {/* MODAL HEADER */}
        <div className="flex items-center justify-between p-5 border-b border-[#43483f] bg-[#141613]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#292a27] text-[#9fbf8f] border border-[#43483f] flex items-center justify-center">
              <Download size={18} />
            </div>
            <div>
              <h2 className="text-base font-semibold tracking-tight text-[#e3e3dd]">Export Analysis</h2>
              <p className="text-xs text-[#c3c8bc]">
                {filename ? `Dataset: ${filename}` : "Canonical Lumiq Analysis Export"}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-full text-[#8d9287] hover:text-[#e3e3dd] hover:bg-[#292a27] transition"
          >
            <X size={18} />
          </button>
        </div>

        {/* MODAL BODY */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6 custom-scrollbar">
          
          {/* SUCCESS STATE VIEW */}
          {isSuccess ? (
            <div className="py-12 text-center space-y-6 animate-in zoom-in-95 duration-200">
              <div className="w-14 h-14 rounded-full bg-[#9fbf8f]/20 border border-[#9fbf8f] text-[#9fbf8f] flex items-center justify-center mx-auto">
                <CheckCircle2 size={32} />
              </div>
              <div className="space-y-2">
                <h3 className="text-lg font-semibold text-[#e3e3dd]">Export Complete!</h3>
                <p className="text-xs text-[#c3c8bc] max-w-md mx-auto leading-relaxed">
                  Your canonical analysis report has been generated and downloaded to your device.
                </p>
              </div>
              <div className="flex items-center justify-center gap-3 pt-2">
                <button
                  onClick={() => setIsSuccess(false)}
                  className="px-5 py-2.5 rounded-full border border-[#43483f] bg-[#1a1c19] text-[#e3e3dd] hover:bg-[#292a27] text-xs font-medium transition cursor-pointer"
                >
                  Configure Another Export
                </button>
                <button
                  onClick={onClose}
                  className="px-6 py-2.5 rounded-full bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-semibold transition cursor-pointer"
                >
                  Done
                </button>
              </div>
            </div>
          ) : (
            <>
              {/* Dataset & Cleaning Exports Bar */}
              {filename && (
                <div className="p-4 bg-[#141613] border border-[#43483f] rounded-xl space-y-2.5">
                  <div className="flex justify-between items-center">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-[#badba9]">
                      Cleaned Data & Scripts
                    </span>
                    <span className="text-[10px] text-[#8d9287]">Instant Download</span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => {
                        window.open(`${API_BASE_URL}/api/clean/export?original_filename=${encodeURIComponent(filename)}&clean_filename=${encodeURIComponent(filename.startsWith("cleaned_") ? filename : `cleaned_${filename}`)}&format=csv`, "_blank");
                      }}
                      className="p-2 rounded-lg bg-[#1e201d] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] flex items-center justify-center gap-1.5 transition cursor-pointer text-xs font-medium"
                    >
                      <Download size={12} />
                      Cleaned CSV
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        window.open(`${API_BASE_URL}/api/clean/export?original_filename=${encodeURIComponent(filename)}&clean_filename=${encodeURIComponent(filename.startsWith("cleaned_") ? filename : `cleaned_${filename}`)}&format=xlsx`, "_blank");
                      }}
                      className="p-2 rounded-lg bg-[#1e201d] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] flex items-center justify-center gap-1.5 transition cursor-pointer text-xs font-medium"
                    >
                      <Download size={12} />
                      Excel (.xlsx)
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        window.open(`${API_BASE_URL}/api/clean/export?original_filename=${encodeURIComponent(filename)}&clean_filename=${encodeURIComponent(filename.startsWith("cleaned_") ? filename : `cleaned_${filename}`)}&format=python`, "_blank");
                      }}
                      className="p-2 rounded-lg bg-[#1e201d] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] flex items-center justify-center gap-1.5 transition cursor-pointer text-xs font-medium"
                    >
                      <Download size={12} />
                      Python Script
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        window.open(`${API_BASE_URL}/api/clean/export?original_filename=${encodeURIComponent(filename)}&clean_filename=${encodeURIComponent(filename.startsWith("cleaned_") ? filename : `cleaned_${filename}`)}&format=report`, "_blank");
                      }}
                      className="p-2 rounded-lg bg-[#1e201d] hover:bg-[#292a27] text-[#badba9] border border-[#43483f] flex items-center justify-center gap-1.5 transition cursor-pointer text-xs font-medium"
                    >
                      <Download size={12} />
                      Quality Audit
                    </button>
                  </div>
                </div>
              )}

              {/* Included Content Checklist Summary */}
              <div className="p-4 bg-[#141613] border border-[#43483f] rounded-xl space-y-2.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-[#9fbf8f]">
                  Canonical Analysis Scope
                </span>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs text-[#c3c8bc]">
                  {[
                    "Problem Statement",
                    "Dataset Overview",
                    "Analysis Steps",
                    "Python Code",
                    "Visual Charts",
                    "Key Findings",
                    "Conclusions",
                    "Execution Outputs",
                  ].map((item, idx) => (
                    <div key={idx} className="flex items-center gap-1.5">
                      <CheckCircle2 size={13} className="text-[#9fbf8f] shrink-0" />
                      <span className="truncate">{item}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* 1. Format Selection */}
              <div className="space-y-3">
                <label className="text-xs font-semibold text-[#e3e3dd] block">
                  Select Export Format
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  
                  {/* Notebook Option */}
                  <button
                    type="button"
                    onClick={() => setSelectedFormat("notebook")}
                    className={`p-4 rounded-xl border text-left transition-all duration-200 cursor-pointer flex flex-col justify-between ${
                      selectedFormat === "notebook"
                        ? "bg-[#1e201d] border-[#9fbf8f] ring-1 ring-[#9fbf8f]"
                        : "bg-[#1a1c19] border-[#43483f] hover:border-[#8d9287]"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-3">
                      <div className="p-2 rounded-lg bg-[#292a27] text-[#9fbf8f] border border-[#43483f]">
                        <BookOpen size={18} />
                      </div>
                      <div className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                        selectedFormat === "notebook" ? "border-[#9fbf8f] bg-[#9fbf8f]" : "border-[#43483f]"
                      }`}>
                        {selectedFormat === "notebook" && <div className="w-1.5 h-1.5 rounded-full bg-[#1c3713]" />}
                      </div>
                    </div>
                    <div>
                      <h4 className="text-xs font-semibold text-[#e3e3dd]">📓 Jupyter Notebook</h4>
                      <p className="text-[10px] text-[#c3c8bc] mt-1 leading-snug">
                        Interactive `.ipynb` file. Reproducible code cells + outputs + markdown notes.
                      </p>
                    </div>
                  </button>

                  {/* PDF Option */}
                  <button
                    type="button"
                    onClick={() => setSelectedFormat("pdf")}
                    className={`p-4 rounded-xl border text-left transition-all duration-200 cursor-pointer flex flex-col justify-between ${
                      selectedFormat === "pdf"
                        ? "bg-[#1e201d] border-[#9fbf8f] ring-1 ring-[#9fbf8f]"
                        : "bg-[#1a1c19] border-[#43483f] hover:border-[#8d9287]"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-3">
                      <div className="p-2 rounded-lg bg-[#292a27] text-[#9fbf8f] border border-[#43483f]">
                        <FileText size={18} />
                      </div>
                      <div className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                        selectedFormat === "pdf" ? "border-[#9fbf8f] bg-[#9fbf8f]" : "border-[#43483f]"
                      }`}>
                        {selectedFormat === "pdf" && <div className="w-1.5 h-1.5 rounded-full bg-[#1c3713]" />}
                      </div>
                    </div>
                    <div>
                      <h4 className="text-xs font-semibold text-[#e3e3dd]">📄 PDF Report</h4>
                      <p className="text-[10px] text-[#c3c8bc] mt-1 leading-snug">
                        Professional report with cover page, TOC, formatted tables, charts & takeaways.
                      </p>
                    </div>
                  </button>

                  {/* Both / Package Option */}
                  <button
                    type="button"
                    onClick={() => setSelectedFormat("both")}
                    className={`p-4 rounded-xl border text-left transition-all duration-200 cursor-pointer flex flex-col justify-between ${
                      selectedFormat === "both"
                        ? "bg-[#1e201d] border-[#9fbf8f] ring-1 ring-[#9fbf8f]"
                        : "bg-[#1a1c19] border-[#43483f] hover:border-[#8d9287]"
                    }`}
                  >
                    <div className="flex items-center justify-between mb-3">
                      <div className="p-2 rounded-lg bg-[#292a27] text-[#e3c283] border border-[#43483f]">
                        <Archive size={18} />
                      </div>
                      <div className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                        selectedFormat === "both" ? "border-[#9fbf8f] bg-[#9fbf8f]" : "border-[#43483f]"
                      }`}>
                        {selectedFormat === "both" && <div className="w-1.5 h-1.5 rounded-full bg-[#1c3713]" />}
                      </div>
                    </div>
                    <div>
                      <h4 className="text-xs font-semibold text-[#e3e3dd]">📦 Both (ZIP Package)</h4>
                      <p className="text-[10px] text-[#c3c8bc] mt-1 leading-snug">
                        Complete archive with `.ipynb`, `.pdf`, `charts/` PNG folder, and README.
                      </p>
                    </div>
                  </button>

                </div>
              </div>

              {/* 2. Export Configuration Options */}
              <div className="space-y-4 pt-2 border-t border-[#43483f]">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#e3e3dd]">
                  <Sliders size={14} className="text-[#9fbf8f]" />
                  <span>Report Configuration</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="text-[11px] font-medium text-[#c3c8bc] block mb-1">
                      Report Title
                    </label>
                    <input
                      type="text"
                      value={reportTitle}
                      onChange={(e) => setReportTitle(e.target.value)}
                      placeholder="Analysis Title"
                      className="w-full px-3 py-2 text-xs bg-[#141613] border border-[#43483f] rounded-lg text-[#e3e3dd] focus:border-[#9fbf8f] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-medium text-[#c3c8bc] block mb-1">
                      Author Name
                    </label>
                    <input
                      type="text"
                      value={author}
                      onChange={(e) => setAuthor(e.target.value)}
                      placeholder="Analyst Name"
                      className="w-full px-3 py-2 text-xs bg-[#141613] border border-[#43483f] rounded-lg text-[#e3e3dd] focus:border-[#9fbf8f] focus:outline-none"
                    />
                  </div>
                </div>

                {/* Checkbox Options */}
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 pt-2 text-xs">
                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeCode}
                      onChange={(e) => setIncludeCode(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include Python code</span>
                  </label>

                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeDatasetSummary}
                      onChange={(e) => setIncludeDatasetSummary(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include dataset summary</span>
                  </label>

                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeCharts}
                      onChange={(e) => setIncludeCharts(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include generated charts</span>
                  </label>

                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeInsights}
                      onChange={(e) => setIncludeInsights(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include findings & insights</span>
                  </label>

                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeOutputs}
                      onChange={(e) => setIncludeOutputs(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include execution outputs</span>
                  </label>

                  <label className="flex items-center gap-2 text-[#c3c8bc] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={includeTOC}
                      onChange={(e) => setIncludeTOC(e.target.checked)}
                      className="accent-[#9fbf8f]"
                    />
                    <span>Include Table of Contents</span>
                  </label>
                </div>
              </div>

              {/* 3. Export Preview Summary */}
              <div className="p-4 bg-[#141613] border border-[#43483f] rounded-xl space-y-3 pt-3">
                <div className="flex justify-between items-center">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[#e3e3dd]">
                    <Eye size={14} className="text-[#9fbf8f]" />
                    <span>Export Preview</span>
                  </div>
                </div>

                {preview && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
                    <div className="p-2.5 rounded-lg bg-[#1e201d] border border-[#43483f]">
                      <span className="text-sm font-semibold text-[#badba9] block">
                        {preview.chartsCount}
                      </span>
                      <span className="text-[10px] text-[#c3c8bc]">Charts Included</span>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#1e201d] border border-[#43483f]">
                      <span className="text-sm font-semibold text-[#badba9] block">
                        {preview.codeBlocksCount}
                      </span>
                      <span className="text-[10px] text-[#c3c8bc]">Code Blocks</span>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#1e201d] border border-[#43483f]">
                      <span className="text-sm font-semibold text-[#badba9] block">
                        ~{preview.estimatedPdfPages}
                      </span>
                      <span className="text-[10px] text-[#c3c8bc]">Estimated PDF Pages</span>
                    </div>
                    <div className="p-2.5 rounded-lg bg-[#1e201d] border border-[#43483f]">
                      <span className="text-sm font-semibold text-[#badba9] block">
                        ~{preview.estimatedNotebookCells}
                      </span>
                      <span className="text-[10px] text-[#c3c8bc]">Notebook Cells</span>
                    </div>
                  </div>
                )}
              </div>

              {/* Progress UI when generating */}
              {isExporting && (
                <div className="p-4 bg-[#141613] border border-[#9fbf8f]/40 rounded-xl space-y-3">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[#9fbf8f]">
                    <Loader2 size={14} className="animate-spin" />
                    <span>Generating Export Package...</span>
                  </div>
                  <div className="space-y-1.5 pl-6">
                    {steps.map((st, i) => (
                      <div key={i} className="flex items-center gap-2 text-xs">
                        {i < exportStepIndex ? (
                          <CheckCircle2 size={13} className="text-[#9fbf8f]" />
                        ) : i === exportStepIndex ? (
                          <span className="w-2 h-2 rounded-full bg-[#9fbf8f] animate-ping" />
                        ) : (
                          <span className="w-2 h-2 rounded-full bg-[#43483f]" />
                        )}
                        <span className={i <= exportStepIndex ? "text-[#e3e3dd]" : "text-[#8d9287]"}>
                          {st}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Error message */}
              {exportError && (
                <div className="flex items-center gap-2 text-xs text-[#ffb4ab] bg-[#93000a]/20 border border-[#ffb4ab]/30 p-3 rounded-xl">
                  <AlertCircle size={15} className="shrink-0" />
                  <span>{exportError}</span>
                </div>
              )}
            </>
          )}
        </div>

        {/* MODAL FOOTER ACTIONS */}
        {!isSuccess && (
          <div className="flex items-center justify-between p-4 border-t border-[#43483f] bg-[#141613]">
            <button
              onClick={onClose}
              disabled={isExporting}
              className="px-5 py-2 rounded-full border border-[#43483f] text-[#c3c8bc] hover:text-[#e3e3dd] hover:bg-[#292a27] text-xs font-medium transition cursor-pointer disabled:opacity-50"
            >
              Cancel
            </button>

            <button
              onClick={handleRunExport}
              disabled={isExporting}
              className="px-6 py-2.5 rounded-full bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-semibold shadow-sm transition flex items-center gap-2 cursor-pointer disabled:opacity-50"
            >
              {isExporting ? (
                <>
                  <Loader2 size={14} className="animate-spin" />
                  <span>Building Files...</span>
                </>
              ) : (
                <>
                  <Download size={14} />
                  <span>Generate Export</span>
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
