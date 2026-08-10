"use client";

import React, { useState, useRef, useMemo } from "react";
import ReactECharts from "echarts-for-react";
import {
  Sparkles,
  TrendingUp,
  TrendingDown,
  Minus,
  Download,
  Sun,
  Moon,
  Maximize2,
  Minimize2,
  FileText,
  Image as ImageIcon,
  Settings,
  AlertTriangle,
  Lightbulb,
  Target,
  BarChart3,
  PieChart,
  Activity,
  Layers,
  Eye,
  EyeOff,
  ChevronDown,
  ChevronUp,
  X,
  ArrowRight,
  Zap,
  Shield,
  Rocket,
  Search,
} from "lucide-react";
import html2canvas from "html2canvas-pro";
import { jsPDF } from "jspdf";
import InteractiveChart from "./InteractiveChart";
import "./AnalysisDashboard.css";

// ── Types ───────────────────────────────────────────────────────────────
interface KPICard {
  label: string;
  value: string;
  trend: "up" | "down" | "stable";
  trend_value: string;
  color: string;
  description: string;
}

interface Insight {
  category: string;
  severity: string;
  title: string;
  description: string;
  recommendation: string;
}

interface DashboardWidget {
  id: string;
  type: string;
  title: string;
  narrative: string;
  query?: string;
  data?: any;
  option?: any;
  html?: string;
  image?: string;
  w: number;
  h: number;
}

interface DashboardSection {
  id: string;
  title: string;
  description: string;
  widgets: DashboardWidget[];
}

interface FilterDimension {
  name: string;
  values: string[];
}

interface FilterConfig {
  dimensions: FilterDimension[];
  dateColumn: { name: string; min: string; max: string } | null;
  numericColumns: string[];
}

interface DashboardData {
  executiveSummary: string;
  kpiCards: KPICard[];
  insights: Insight[];
  recommendations: string[];
  sections: DashboardSection[];
  filterConfig: FilterConfig;
  metadata: {
    totalRows: number;
    totalColumns: number;
    numericColumns: number;
    categoricalColumns: number;
    artifactCount: number;
    columns: string[];
  };
}

interface AnalysisDashboardProps {
  data: DashboardData;
  filename: string;
  onClose?: () => void;
}

// ── Helpers ─────────────────────────────────────────────────────────────
const KPI_COLOR_MAP_DARK: Record<
  string,
  { bg: string; border: string; text: string; glow: string }
> = {
  blue: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
  emerald: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
  purple: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
  amber: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
  pink: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
  red: {
    bg: "bg-[#141416]",
    border: "border-zinc-800",
    text: "text-zinc-400",
    glow: "",
  },
};

const KPI_COLOR_MAP_LIGHT: Record<
  string,
  { bg: string; border: string; text: string; glow: string }
> = {
  blue: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
  emerald: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
  purple: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
  amber: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
  pink: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
  red: {
    bg: "bg-white",
    border: "border-zinc-200",
    text: "text-zinc-500",
    glow: "shadow-sm",
  },
};

const COL_SPAN_MAP: Record<number, string> = {
  1: "col-span-12 md:col-span-6 lg:col-span-1",
  2: "col-span-12 md:col-span-6 lg:col-span-2",
  3: "col-span-12 md:col-span-6 lg:col-span-3",
  4: "col-span-12 md:col-span-6 lg:col-span-4",
  5: "col-span-12 md:col-span-6 lg:col-span-5",
  6: "col-span-12 md:col-span-6 lg:col-span-6",
  7: "col-span-12 md:col-span-12 lg:col-span-7",
  8: "col-span-12 md:col-span-12 lg:col-span-8",
  9: "col-span-12 md:col-span-12 lg:col-span-9",
  10: "col-span-12 md:col-span-12 lg:col-span-10",
  11: "col-span-12 md:col-span-12 lg:col-span-11",
  12: "col-span-12 md:col-span-12 lg:col-span-12",
};

const CATEGORY_ICON: Record<string, React.ReactNode> = {
  trend: <Activity size={14} />,
  anomaly: <AlertTriangle size={14} />,
  opportunity: <Rocket size={14} />,
  risk: <Shield size={14} />,
  correlation: <Layers size={14} />,
};

const getKpiGridClass = (count: number) => {
  if (count <= 1) return "grid-cols-1";
  if (count === 2) return "grid-cols-1 sm:grid-cols-2";
  if (count === 3) return "grid-cols-1 sm:grid-cols-2 lg:grid-cols-3";
  if (count === 4) return "grid-cols-1 sm:grid-cols-2 lg:grid-cols-4";
  if (count === 5)
    return "grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5";
  return "grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6";
};

// ── Component ───────────────────────────────────────────────────────────
export default function AnalysisDashboard({
  data,
  filename,
  onClose,
}: AnalysisDashboardProps) {
  const [isDarkMode, setIsDarkMode] = useState(true);
  const [expandedInsight, setExpandedInsight] = useState<number | null>(null);
  const [activeFilters, setActiveFilters] = useState<Record<string, string>>(
    {},
  );
  const [collapsedSections, setCollapsedSections] = useState<Set<string>>(
    new Set(),
  );
  const [drillDownWidget, setDrillDownWidget] =
    useState<DashboardWidget | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [expandedNarratives, setExpandedNarratives] = useState<
    Record<string, boolean>
  >({});
  const [showExportMenu, setShowExportMenu] = useState(false);
  const dashRef = useRef<HTMLDivElement>(null);
  const exportMenuRef = useRef<HTMLDivElement>(null);

  // Click outside menu listener
  React.useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        exportMenuRef.current &&
        !exportMenuRef.current.contains(event.target as Node)
      ) {
        setShowExportMenu(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Color scheme helper
  const c = isDarkMode
    ? {
        bg: "bg-zinc-950",
        bgCard: "bg-[#141416] border border-zinc-800",
        bgPanel: "bg-zinc-950 border border-zinc-800 shadow-sm",
        border: "border-zinc-800",
        borderHover: "hover:border-zinc-700",
        text: "text-zinc-50",
        textSub: "text-zinc-400",
        textMuted: "text-zinc-500",
        input:
          "bg-zinc-900 border-zinc-800 text-white rounded-lg px-3 py-2 text-xs focus:ring-2 focus:ring-blue-600/20 focus:outline-none transition-all duration-200",
      }
    : {
        bg: "bg-zinc-50",
        bgCard: "bg-white border border-zinc-200",
        bgPanel: "bg-white border border-zinc-200 shadow-sm",
        border: "border-zinc-200",
        borderHover: "hover:border-zinc-300 shadow-sm",
        text: "text-zinc-900",
        textSub: "text-zinc-650",
        textMuted: "text-zinc-400",
        input:
          "bg-white border-zinc-200 text-zinc-800 rounded-lg px-3 py-2 text-xs focus:ring-2 focus:ring-blue-600/20 focus:outline-none transition-all duration-200 shadow-sm",
      };

  // Filter insights by search
  const filteredInsights = useMemo(() => {
    if (!searchQuery.trim()) return data.insights;
    const q = searchQuery.toLowerCase();
    return data.insights.filter(
      (ins) =>
        ins.title.toLowerCase().includes(q) ||
        ins.description.toLowerCase().includes(q) ||
        ins.category.toLowerCase().includes(q),
    );
  }, [data.insights, searchQuery]);

  // Section toggle
  const toggleSection = (id: string) => {
    setCollapsedSections((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  // Export handlers
  const handleExportPDF = async () => {
    if (!dashRef.current) return;
    const canvas = await html2canvas(dashRef.current, {
      scale: 2,
      useCORS: true,
      backgroundColor: isDarkMode ? "#030712" : "#f8fafc",
    });
    const imgData = canvas.toDataURL("image/png");
    const pdf = new jsPDF("l", "px", [canvas.width / 2, canvas.height / 2]);
    pdf.addImage(imgData, "PNG", 0, 0, canvas.width / 2, canvas.height / 2);
    pdf.save(`Analysis_Dashboard_${filename.replace(".csv", "")}.pdf`);
  };

  const handleExportPNG = async () => {
    if (!dashRef.current) return;
    const canvas = await html2canvas(dashRef.current, {
      scale: 2,
      useCORS: true,
      backgroundColor: isDarkMode ? "#030712" : "#f8fafc",
    });
    const url = canvas.toDataURL("image/png");
    const link = document.createElement("a");
    link.href = url;
    link.download = `Analysis_Dashboard_${filename.replace(".csv", "")}.png`;
    link.click();
  };

  const handleExportJSON = () => {
    const blob = new Blob([JSON.stringify(data, null, 2)], {
      type: "application/json",
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `Analysis_Dashboard_${filename.replace(".csv", "")}.json`;
    link.click();
  };

  // Render a single widget's chart content
  const renderWidgetContent = (
    widget: DashboardWidget,
    isFullscreen = false,
  ) => {
    const height = isFullscreen ? "calc(100vh - 300px)" : `${widget.h}px`;

    if (widget.type === "chart" && widget.option) {
      return (
        <ReactECharts
          option={widget.option}
          theme={isDarkMode ? "dark" : undefined}
          style={{ height, width: "100%" }}
          opts={{ renderer: "canvas" }}
          notMerge={true}
          lazyUpdate={true}
        />
      );
    }

    if (widget.type === "plotly_chart" && widget.html) {
      return (
        <iframe
          srcDoc={widget.html}
          className="w-full border-0 rounded-lg"
          style={{ height }}
          sandbox="allow-scripts allow-same-origin"
          title={widget.title}
        />
      );
    }

    if (widget.type === "image_chart" && widget.image) {
      return (
        <div
          className="flex items-center justify-center p-4"
          style={{ height }}
        >
          <img
            src={`data:image/png;base64,${widget.image}`}
            alt={widget.title}
            className="max-w-full max-h-full rounded-lg shadow-md"
          />
        </div>
      );
    }

    if (
      widget.type === "table" &&
      Array.isArray(widget.data) &&
      widget.data.length > 0
    ) {
      const cols = Object.keys(widget.data[0]);
      return (
        <div
          className="overflow-auto dash-scroll rounded-xl"
          style={{ maxHeight: height }}
        >
          <table className="w-full text-xs border-collapse">
            <thead
              className={`sticky top-0 ${isDarkMode ? "bg-gray-800" : "bg-slate-200"}`}
            >
              <tr>
                {cols.map((col) => (
                  <th
                    key={col}
                    className={`px-3 py-2 text-left font-bold whitespace-nowrap border-b ${
                      isDarkMode
                        ? "text-gray-400 border-gray-700"
                        : "text-slate-500 border-slate-300"
                    }`}
                  >
                    {col}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {widget.data.slice(0, 100).map((row: any, i: number) => (
                <tr
                  key={i}
                  className={
                    i % 2 === 0
                      ? isDarkMode
                        ? "bg-gray-900/30"
                        : "bg-slate-50/50"
                      : ""
                  }
                >
                  {cols.map((col, j) => (
                    <td
                      key={j}
                      className={`px-3 py-1.5 whitespace-nowrap border-b ${
                        isDarkMode
                          ? "text-gray-300 border-gray-800/40"
                          : "text-slate-700 border-slate-200"
                      }`}
                    >
                      {row[col] === null || row[col] === undefined ? (
                        <span className="text-gray-500 italic">null</span>
                      ) : (
                        String(row[col])
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    // Text / scalar fallback
    return (
      <div
        className="flex items-center justify-center p-8"
        style={{ minHeight: "120px" }}
      >
        <p className={`text-sm ${c.textSub}`}>
          {widget.data !== undefined && widget.data !== null
            ? String(widget.data)
            : widget.narrative || "No data available"}
        </p>
      </div>
    );
  };

  return (
    <div
      className={`analysis-dashboard ${isDarkMode ? "" : "dash-light"} ${c.bg} ${c.text} rounded-3xl space-y-6 p-4 sm:p-6 md:p-8 transition-colors duration-500`}
    >
      {/* ─── Executive Header ─────────────────────────────────────────── */}
      <div
        className={`relative overflow-hidden rounded-xl border ${c.border} bg-white theme-dark:bg-[#141416]`}
      >
        <div className="relative p-6 space-y-4">
          <div className="flex items-start justify-between flex-wrap gap-4">
            <div className="flex items-center gap-4 flex-wrap sm:flex-nowrap">
              <div className="p-2.5 rounded-lg bg-zinc-150 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 border border-zinc-200 dark:border-zinc-750 shrink-0">
                <Sparkles
                  size={20}
                  className="text-blue-600 dark:text-blue-400"
                />
              </div>
              <div className="min-w-0">
                <h2
                  className={`text-base font-semibold tracking-tight ${c.text} truncate`}
                >
                  Analysis Dashboard
                </h2>
                <p
                  className={`text-xs ${c.textMuted} mt-1 leading-relaxed break-words`}
                >
                  Generated from{" "}
                  <span className="text-blue-600 dark:text-blue-400 font-mono break-all inline-block">
                    {filename}
                  </span>{" "}
                  •{" "}
                  <span className="inline-block">
                    {data.metadata.artifactCount} analysis artifacts
                  </span>{" "}
                  •{" "}
                  <span className="inline-block font-mono">
                    {data.metadata.totalRows.toLocaleString()}
                  </span>{" "}
                  records
                </p>
              </div>
            </div>

            {/* Control strip */}
            <div className="flex items-center gap-2 flex-wrap">
              <button
                onClick={() => setIsDarkMode(!isDarkMode)}
                className={`p-2 rounded-lg border transition-all cursor-pointer ${
                  isDarkMode
                    ? "bg-zinc-900 border-zinc-800 text-yellow-500 hover:bg-zinc-800"
                    : "bg-zinc-50 border-zinc-200 text-zinc-650 hover:bg-zinc-100"
                }`}
                title={isDarkMode ? "Light Mode" : "Dark Mode"}
              >
                {isDarkMode ? <Sun size={14} /> : <Moon size={14} />}
              </button>

              {/* Export dropdown */}
              <div className="relative" ref={exportMenuRef}>
                <button
                  onClick={() => setShowExportMenu(!showExportMenu)}
                  className={`flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded-lg border transition-all cursor-pointer ${
                    isDarkMode
                      ? "bg-zinc-900 border-zinc-800 text-zinc-300 hover:bg-zinc-800"
                      : "bg-zinc-50 border-zinc-200 text-zinc-700 hover:bg-zinc-100"
                  }`}
                >
                  <Download size={13} /> Export
                </button>
                {showExportMenu && (
                  <div
                    className={`absolute right-0 top-full mt-2 z-30 rounded-lg shadow-md py-2 min-w-[150px] border animate-in fade-in slide-in-from-top-2 duration-200 ${
                      isDarkMode
                        ? "bg-zinc-950 border-zinc-800 text-zinc-200"
                        : "bg-white border-zinc-200 text-zinc-800"
                    }`}
                  >
                    <button
                      onClick={() => {
                        setShowExportMenu(false);
                        handleExportPDF();
                      }}
                      className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${
                        isDarkMode ? "hover:bg-zinc-900" : "hover:bg-zinc-50"
                      }`}
                    >
                      <FileText size={13} className="text-zinc-500" /> PDF
                      Document
                    </button>
                    <button
                      onClick={() => {
                        setShowExportMenu(false);
                        handleExportPNG();
                      }}
                      className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${
                        isDarkMode ? "hover:bg-zinc-900" : "hover:bg-zinc-50"
                      }`}
                    >
                      <ImageIcon size={13} className="text-zinc-500" /> PNG
                      Image
                    </button>
                    <button
                      onClick={() => {
                        setShowExportMenu(false);
                        handleExportJSON();
                      }}
                      className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${
                        isDarkMode ? "hover:bg-zinc-900" : "hover:bg-zinc-50"
                      }`}
                    >
                      <Settings size={13} className="text-zinc-500" /> JSON
                      Config
                    </button>
                  </div>
                )}
              </div>

              {onClose && (
                <button
                  onClick={onClose}
                  className={`p-2 rounded-lg border transition-all ${
                    isDarkMode
                      ? "bg-zinc-900 border-zinc-800 text-zinc-500 hover:text-red-500 hover:bg-zinc-800"
                      : "bg-zinc-50 border-zinc-200 text-zinc-500 hover:text-red-500 hover:bg-zinc-100"
                  }`}
                  title="Close Dashboard"
                >
                  <X size={14} />
                </button>
              )}
            </div>
          </div>

          {/* Executive Summary */}
          {data.executiveSummary && (
            <div
              className={`p-4 rounded-lg border ${
                isDarkMode
                  ? "bg-zinc-900/30 border-zinc-800"
                  : "bg-zinc-50 border-zinc-200"
              }`}
            >
              <div className="flex items-start gap-2.5">
                <Lightbulb
                  size={16}
                  className={`mt-0.5 shrink-0 ${isDarkMode ? "text-zinc-450" : "text-zinc-550"}`}
                />
                <p
                  className={`text-xs leading-relaxed font-medium ${
                    isDarkMode ? "text-zinc-300" : "text-zinc-700"
                  }`}
                >
                  {data.executiveSummary}
                </p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ─── KPI Cards Row ────────────────────────────────────────────── */}
      {data.kpiCards && data.kpiCards.length > 0 && (
        <div className={`grid gap-4 ${getKpiGridClass(data.kpiCards.length)}`}>
          {data.kpiCards.map((kpi, idx) => {
            return (
              <div
                key={idx}
                className={`dash-kpi-card p-5 rounded-xl border transition-all duration-200 flex flex-col justify-between ${
                  isDarkMode
                    ? "bg-[#141416] border-zinc-800 shadow-sm"
                    : "bg-white border-zinc-200 shadow-sm"
                }`}
              >
                <div>
                  <div className="text-xs font-medium uppercase tracking-wide text-zinc-500 dark:text-zinc-400 mb-1 break-words">
                    {kpi.label}
                  </div>
                  <div
                    className={`dash-kpi-value text-2xl font-mono font-semibold ${c.text} mt-1`}
                    style={{ animationDelay: `${0.3 + idx * 0.1}s` }}
                  >
                    {kpi.value}
                  </div>
                </div>
                <div>
                  <div className="flex items-center gap-1.5 mt-2 flex-wrap">
                    {kpi.trend === "up" && (
                      <TrendingUp size={14} className="text-emerald-500" />
                    )}
                    {kpi.trend === "down" && (
                      <TrendingDown size={14} className="text-red-500" />
                    )}
                    {kpi.trend === "stable" && (
                      <Minus size={14} className="text-zinc-550" />
                    )}
                    <span
                      className={`text-xs font-semibold ${
                        kpi.trend === "up"
                          ? "dash-trend-up"
                          : kpi.trend === "down"
                            ? "dash-trend-down"
                            : "dash-trend-stable"
                      }`}
                    >
                      {kpi.trend_value}
                    </span>
                  </div>
                  <p
                    className={`text-[10px] mt-2 ${c.textMuted} leading-relaxed break-words`}
                  >
                    {kpi.description}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* ─── Interactive Filter Bar ───────────────────────────────────── */}
      {data.filterConfig &&
        (data.filterConfig.dimensions.length > 0 ||
          data.filterConfig.dateColumn) && (
          <div
            className={`p-4 rounded-xl border ${c.border} ${c.bgPanel} space-y-3`}
          >
            <div className="flex items-center gap-2">
              <Search size={14} className="text-blue-600 dark:text-blue-400" />
              <span
                className={`text-xs font-bold uppercase tracking-wider ${c.textSub}`}
              >
                Dashboard Filters
              </span>
              {Object.keys(activeFilters).length > 0 && (
                <button
                  onClick={() => setActiveFilters({})}
                  className="ml-auto text-[10px] font-semibold text-red-500 hover:text-red-600 transition px-2 py-0.5 rounded-lg hover:bg-red-500/10"
                >
                  Reset All
                </button>
              )}
            </div>

            <div className="flex flex-wrap gap-3">
              {data.filterConfig.dimensions.map((dim) => (
                <div key={dim.name} className="space-y-0.5">
                  <label
                    className={`text-[9px] font-bold uppercase tracking-wider ${c.textMuted}`}
                  >
                    {dim.name}
                  </label>
                  <select
                    value={activeFilters[dim.name] || "All"}
                    onChange={(e) =>
                      setActiveFilters((prev) => ({
                        ...prev,
                        [dim.name]:
                          e.target.value === "All" ? "" : e.target.value,
                      }))
                    }
                    className={`block border p-1.5 text-[11px] rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600/20 min-w-[130px] ${c.input}`}
                  >
                    <option value="All">All</option>
                    {dim.values.map((v) => (
                      <option key={v} value={v}>
                        {v}
                      </option>
                    ))}
                  </select>
                </div>
              ))}

              {data.filterConfig.dateColumn && (
                <div className="space-y-0.5">
                  <label
                    className={`text-[9px] font-bold uppercase tracking-wider ${c.textMuted}`}
                  >
                    Date Range
                  </label>
                  <div className="flex items-center gap-1">
                    <input
                      type="date"
                      defaultValue={data.filterConfig.dateColumn.min}
                      className={`block border p-1 text-[10px] rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600/20 ${c.input}`}
                    />
                    <span className={`text-xs ${c.textMuted}`}>-</span>
                    <input
                      type="date"
                      defaultValue={data.filterConfig.dateColumn.max}
                      className={`block border p-1 text-[10px] rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600/20 ${c.input}`}
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Active filter chips */}
            {Object.entries(activeFilters).filter(([, v]) => v).length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {Object.entries(activeFilters)
                  .filter(([, v]) => v)
                  .map(([key, val]) => (
                    <span
                      key={key}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-semibold bg-blue-500/10 text-blue-600 border border-blue-500/20 dark:text-blue-450"
                    >
                      {key}: {val}
                      <button
                        onClick={() =>
                          setActiveFilters((prev) => {
                            const next = { ...prev };
                            delete next[key];
                            return next;
                          })
                        }
                        className="hover:text-red-500 transition"
                      >
                        <X size={10} />
                      </button>
                    </span>
                  ))}
              </div>
            )}
          </div>
        )}

      {/* ─── Dashboard Content Ref (for export) ───────────────────────── */}
      <div ref={dashRef} className="space-y-6">
        {/* ─── Visualization Sections ──────────────────────────────────── */}
        {data.sections.map((section, sIdx) => {
          const isCollapsed = collapsedSections.has(section.id);

          return (
            <div
              key={section.id}
              className={`dash-section-enter rounded-xl border ${c.border} ${c.bgPanel} overflow-hidden`}
              style={{ animationDelay: `${0.15 + sIdx * 0.15}s` }}
            >
              {/* Section header */}
              <button
                onClick={() => toggleSection(section.id)}
                className={`w-full px-5 py-4 flex items-center justify-between cursor-pointer ${
                  isDarkMode ? "hover:bg-zinc-900/30" : "hover:bg-zinc-50"
                } transition-colors`}
              >
                <div className="flex items-center gap-3">
                  <div className="p-1.5 rounded bg-zinc-100 dark:bg-zinc-800 text-zinc-500 dark:text-zinc-400 border border-zinc-200 dark:border-zinc-750">
                    <BarChart3 size={15} />
                  </div>
                  <div className="text-left">
                    <h3 className={`text-sm font-semibold ${c.text}`}>
                      {section.title}
                    </h3>
                    <p className={`text-[11px] ${c.textMuted}`}>
                      {section.description}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-[10px] font-mono px-2 py-0.5 rounded-full ${
                      isDarkMode
                        ? "bg-zinc-900 text-zinc-400"
                        : "bg-zinc-100 text-zinc-550"
                    }`}
                  >
                    {section.widgets.length} widgets
                  </span>
                  {isCollapsed ? (
                    <ChevronDown size={14} className={c.textSub} />
                  ) : (
                    <ChevronUp size={14} className={c.textSub} />
                  )}
                </div>
              </button>

              {/* Section body */}
              {!isCollapsed && (
                <div className="px-5 pb-5">
                  <div className="grid grid-cols-12 gap-5 w-full">
                    {section.widgets.map((widget) => (
                      <div
                        key={widget.id}
                        className={`dash-widget relative border rounded-xl overflow-hidden transition-all duration-200 ${COL_SPAN_MAP[Math.min(widget.w, 12)] || "col-span-12"} ${c.border} ${c.bgCard} ${c.borderHover}`}
                      >
                        {/* Widget header */}
                        <div
                          className={`px-4 py-3 border-b flex items-center justify-between ${
                            isDarkMode
                              ? "border-zinc-800 bg-zinc-900/30"
                              : "border-zinc-150 bg-zinc-50/50"
                          }`}
                        >
                          <span
                            className={`text-[11px] font-bold uppercase tracking-wider ${c.textSub}`}
                          >
                            {widget.title}
                          </span>
                          <div className="flex items-center gap-1">
                            {widget.query && (
                              <span
                                className={`text-[9px] px-2 py-0.5 rounded-full font-mono ${
                                  isDarkMode
                                    ? "bg-zinc-900 text-zinc-500"
                                    : "bg-zinc-100 text-zinc-400"
                                }`}
                                title={widget.query}
                              >
                                Q
                              </span>
                            )}
                            <button
                              onClick={() => setDrillDownWidget(widget)}
                              className={`p-1.5 rounded hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-550 dark:text-zinc-450 transition cursor-pointer`}
                              title="Drill Down"
                            >
                              <Maximize2 size={12} />
                            </button>
                          </div>
                        </div>

                        {/* Widget body */}
                        <div className="p-4">{renderWidgetContent(widget)}</div>

                        {/* Widget narrative tooltip */}
                        {widget.narrative && (
                          <div
                            className={`px-4 py-2.5 border-t text-xs leading-relaxed ${
                              isDarkMode
                                ? "border-zinc-800/60 bg-zinc-900/20 text-zinc-400"
                                : "border-zinc-150 bg-zinc-50/30 text-zinc-600"
                            }`}
                          >
                            <span className="font-semibold text-blue-600 dark:text-blue-400">
                              💡{" "}
                            </span>
                            <span>
                              {expandedNarratives[widget.id] ||
                              widget.narrative.length <= 200
                                ? widget.narrative
                                : `${widget.narrative.slice(0, 200)}...`}
                            </span>
                            {widget.narrative.length > 200 && (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setExpandedNarratives((prev) => ({
                                    ...prev,
                                    [widget.id]: !prev[widget.id],
                                  }));
                                }}
                                className="ml-1 text-[10px] text-blue-600 dark:text-blue-400 hover:text-blue-700 dark:hover:text-blue-300 font-semibold hover:underline focus:outline-none"
                              >
                                {expandedNarratives[widget.id]
                                  ? "Read less"
                                  : "Read more"}
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          );
        })}

        {/* ─── Insights & Recommendations Panel ───────────────────────── */}
        {(data.insights.length > 0 || data.recommendations.length > 0) && (
          <div
            className={`dash-section-enter rounded-2xl border ${c.border} ${c.bgPanel} overflow-hidden`}
            style={{ animationDelay: `${0.15 + data.sections.length * 0.15}s` }}
          >
            <div className="px-5 py-4 flex items-center gap-3">
              <div className="p-1.5 rounded-lg bg-purple-500/10 text-purple-500">
                <Target size={16} />
              </div>
              <h3 className={`text-sm font-bold ${c.text}`}>
                Insights & Recommendations
              </h3>
            </div>

            <div className="px-5 pb-5 space-y-5">
              {/* Search insights */}
              {data.insights.length > 3 && (
                <div className="space-y-2">
                  <div className="relative">
                    <Search
                      size={14}
                      className={`absolute left-3 top-1/2 -translate-y-1/2 ${c.textMuted}`}
                    />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search insights..."
                      className={`w-full pl-9 pr-3 py-2 text-xs border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-600/20 ${c.input}`}
                    />
                  </div>
                  {searchQuery.trim() && (
                    <p className="text-[10px] text-zinc-500 pl-1">
                      Found {filteredInsights.length} matching insights
                    </p>
                  )}
                </div>
              )}

              {/* Insights grid */}
              {filteredInsights.length === 0 ? (
                <div className="text-center py-12 border border-dashed rounded-lg border-zinc-250 dark:border-zinc-800 text-xs text-zinc-500">
                  No insights found matching your search.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                  {filteredInsights.map((insight, idx) => (
                    <div
                      key={idx}
                      className={`dash-insight-card p-4 rounded-lg border cursor-pointer transition-all duration-200 hover:shadow-sm ${c.border} ${c.bgCard} ${c.borderHover}`}
                      style={{ animationDelay: `${0.1 + idx * 0.08}s` }}
                      onClick={() =>
                        setExpandedInsight(expandedInsight === idx ? null : idx)
                      }
                    >
                      <div className="flex items-start gap-3">
                        <div
                          className={`p-1.5 rounded shrink-0 dash-cat-${insight.category}`}
                        >
                          {CATEGORY_ICON[insight.category] || <Zap size={14} />}
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 mb-1.5">
                            <span
                              className={`text-[9px] font-bold uppercase px-2 py-0.5 rounded-full dash-severity-${insight.severity}`}
                            >
                              {insight.severity}
                            </span>
                            <span
                              className={`text-[9px] font-bold uppercase px-2 py-0.5 rounded-full dash-cat-${insight.category}`}
                            >
                              {insight.category}
                            </span>
                          </div>
                          <h4
                            className={`text-xs font-bold ${c.text} leading-tight`}
                          >
                            {insight.title}
                          </h4>

                          {expandedInsight === idx && (
                            <div className="mt-3 space-y-2">
                              <p
                                className={`text-[11px] leading-relaxed ${c.textSub}`}
                              >
                                {insight.description}
                              </p>
                              {insight.recommendation && (
                                <div
                                  className={`p-2.5 rounded-lg border text-[10px] flex items-start gap-2 ${
                                    isDarkMode
                                      ? "bg-zinc-900/40 border-zinc-800 text-zinc-300"
                                      : "bg-zinc-50 border-zinc-200 text-zinc-700"
                                  }`}
                                >
                                  <ArrowRight
                                    size={12}
                                    className="shrink-0 mt-0.5 text-zinc-400"
                                  />
                                  <span className="font-medium">
                                    {insight.recommendation}
                                  </span>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Recommendations */}
              {data.recommendations.length > 0 && (
                <div
                  className={`p-5 rounded-lg border ${
                    isDarkMode
                      ? "bg-zinc-900/30 border-zinc-805"
                      : "bg-zinc-50 border-zinc-200"
                  }`}
                >
                  <h4
                    className={`text-xs font-bold uppercase tracking-wider mb-3 flex items-center gap-2 ${
                      isDarkMode ? "text-zinc-300" : "text-zinc-800"
                    }`}
                  >
                    <Rocket size={14} className="text-zinc-500" /> Strategic
                    Recommendations
                  </h4>
                  <ul className="space-y-2">
                    {data.recommendations.map((rec, idx) => (
                      <li
                        key={idx}
                        className={`flex items-start gap-2.5 text-xs leading-relaxed ${
                          isDarkMode ? "text-zinc-300" : "text-zinc-700"
                        }`}
                      >
                        <span className="shrink-0 mt-1 w-1.5 h-1.5 rounded-full bg-zinc-400 dark:bg-zinc-500" />
                        {rec}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ─── Metadata Footer ────────────────────────────────────────── */}
        <div
          className={`text-center py-4 text-[10px] ${c.textMuted} space-y-1`}
        >
          <p>
            Dashboard generated from{" "}
            <span className="font-mono text-blue-600 dark:text-blue-400">
              {filename}
            </span>{" "}
            •{" "}
            <span className="font-mono">
              {data.metadata.totalRows.toLocaleString()}
            </span>{" "}
            rows • {data.metadata.totalColumns} columns •{" "}
            {data.metadata.artifactCount} analysis artifacts
          </p>
          <p>Powered by AI Analysis Engine</p>
        </div>
      </div>

      {/* ─── Drill-Down Overlay ────────────────────────────────────────── */}
      {drillDownWidget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-0 sm:p-4 md:p-6 overflow-y-auto bg-black/50 backdrop-blur-sm"
          onClick={() => setDrillDownWidget(null)}
        >
          <div
            className={`w-full h-full sm:h-auto sm:max-h-[92vh] sm:max-w-5xl sm:rounded-xl border ${c.border} ${
              isDarkMode ? "bg-zinc-950 text-zinc-50" : "bg-white text-zinc-900"
            } shadow-xl overflow-y-auto flex flex-col my-auto transition-all transform duration-200 scale-100`}
            onClick={(e) => e.stopPropagation()}
          >
            {/* Drill-down header */}
            <div
              className={`sticky top-0 z-10 px-6 py-4 border-b flex items-center justify-between ${
                isDarkMode
                  ? "bg-zinc-900/95 border-zinc-800 text-zinc-50"
                  : "bg-zinc-50/95 border-zinc-200 text-zinc-900"
              } backdrop-blur-sm`}
            >
              <div className="flex items-center gap-3">
                <Eye size={18} className="text-blue-500" />
                <div>
                  <h3 className="text-xs sm:text-sm font-semibold">
                    {drillDownWidget.title}
                  </h3>
                  {drillDownWidget.query && (
                    <p
                      className={`text-[10px] ${c.textMuted} font-mono mt-0.5`}
                    >
                      Query: &quot;{drillDownWidget.query}&quot;
                    </p>
                  )}
                </div>
              </div>
              <button
                onClick={() => setDrillDownWidget(null)}
                className={`p-2 rounded-lg border transition-all cursor-pointer ${
                  isDarkMode
                    ? "bg-zinc-900 border-zinc-800 text-zinc-500 hover:text-red-500 hover:bg-zinc-800"
                    : "bg-zinc-50 border-zinc-200 text-zinc-550 hover:text-red-500 hover:bg-zinc-105"
                }`}
              >
                <X size={16} />
              </button>
            </div>

            {/* Drill-down body */}
            <div className="p-6 space-y-6 max-w-7xl mx-auto w-full">
              {/* Enlarged chart */}
              <div
                className={`rounded-xl border overflow-hidden ${c.border} ${c.bgCard}`}
              >
                <div className="p-6">
                  {renderWidgetContent(drillDownWidget, true)}
                </div>
              </div>

              {/* Narrative panel */}
              {drillDownWidget.narrative && (
                <div
                  className={`p-5 rounded-lg border ${
                    isDarkMode
                      ? "bg-blue-950/10 border-blue-900/30"
                      : "bg-blue-50/50 border-blue-200"
                  }`}
                >
                  <h4
                    className={`text-xs font-semibold uppercase tracking-wider mb-2 ${
                      isDarkMode ? "text-blue-400" : "text-blue-600"
                    }`}
                  >
                    <Lightbulb size={13} className="inline mr-1.5" />
                    Analysis Insight
                  </h4>
                  <p
                    className={`text-xs leading-relaxed ${
                      isDarkMode ? "text-blue-300" : "text-blue-800"
                    }`}
                  >
                    {drillDownWidget.narrative}
                  </p>
                </div>
              )}

              {/* Data table if available */}
              {drillDownWidget.data &&
                Array.isArray(drillDownWidget.data) &&
                drillDownWidget.data.length > 0 && (
                  <div
                    className={`rounded-xl border overflow-hidden ${c.border} ${c.bgCard}`}
                  >
                    <div
                      className={`px-4 py-3 border-b ${
                        isDarkMode
                          ? "border-zinc-800 bg-zinc-900/30"
                          : "border-zinc-150 bg-zinc-50/50"
                      }`}
                    >
                      <span
                        className={`text-[11px] font-bold uppercase tracking-wider ${c.textSub}`}
                      >
                        Underlying Data
                      </span>
                    </div>
                    <div className="p-4 font-mono">
                      {renderWidgetContent(
                        { ...drillDownWidget, type: "table", h: 400 },
                        false,
                      )}
                    </div>
                  </div>
                )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
