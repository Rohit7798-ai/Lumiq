"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import ReactECharts from "echarts-for-react";
import {
  Maximize2,
  Minimize2,
  Download,
  LayoutDashboard,
  SlidersHorizontal,
  Sparkles,
  Grid,
  Sun,
  Moon,
  Eye,
  FileText,
  Image as ImageIcon,
  Settings,
  TrendingUp,
  TrendingDown,
  Briefcase,
  AlertTriangle,
  Move,
  Plus,
  Minus,
  Table,
  MessageSquare,
  Send,
  X,
  RefreshCw,
} from "lucide-react";
import html2canvas from "html2canvas-pro";
import { jsPDF } from "jspdf";
import DatasetPreview from "./DatasetPreview";
import InteractiveChart from "./InteractiveChart";
import { chatWithDashboardStream } from "../services/api";

interface DashboardBuilderProps {
  filename: string;
  previewData: any;
}

interface Widget {
  id: string;
  type: "kpis" | "line" | "bar" | "pie" | "scatter" | "summary" | "preview";
  title: string;
  w: number; // grid columns 1-12
  h: number; // height in px
}

export default function DashboardBuilder({
  filename,
  previewData,
}: DashboardBuilderProps) {
  const [data, setData] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [isDarkMode, setIsDarkMode] = useState(true);
  const [isEditMode, setIsEditMode] = useState(false);
  const dashboardRef = useRef<HTMLDivElement>(null);

  // Chat Assistant States
  const [isChatOpen, setIsChatOpen] = useState(false);
  const [chatQuery, setChatQuery] = useState("");
  const [chatMessages, setChatMessages] = useState<any[]>([]);
  const [isChatLoading, setIsChatLoading] = useState(false);
  const [chatStreamPhase, setChatStreamPhase] = useState<string>("idle");
  const [chatStreamCode, setChatStreamCode] = useState("");
  const [chatRetryMsg, setChatRetryMsg] = useState("");
  const chatScrollRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom of chat
  useEffect(() => {
    if (chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [chatMessages, chatStreamCode, chatStreamPhase, isChatOpen]);

  const handleSendChatMessage = async (queryToSend?: string) => {
    const text = queryToSend || chatQuery;
    if (!text.trim()) return;

    const userMsg = { role: "user" as const, content: text };
    const updatedHistory = [...chatMessages, userMsg];
    setChatMessages(updatedHistory);
    if (!queryToSend) setChatQuery("");

    setIsChatLoading(true);
    setChatStreamPhase("generating");
    setChatStreamCode("");
    setChatRetryMsg("");

    try {
      const dashboardState = {
        filters: {
          category: selectedCategory,
          region: selectedRegion,
          startDate: startDate,
          endDate: endDate,
          selectedMetric: selectedMetric,
        },
        kpis: computedKPIs,
        mappings: data?.columnMappings || {},
      };

      const finalEvent = await chatWithDashboardStream(
        text,
        filename,
        chatMessages.map((msg) => ({
          role: msg.role,
          content:
            typeof msg.content === "object"
              ? msg.content.narrative
              : msg.content,
          code: msg.code,
        })),
        dashboardState,
        (event) => {
          setChatStreamPhase(event.phase);
          if (event.phase === "generating" && event.token) {
            setChatStreamCode((prev) => prev + event.token);
          }
          if (event.phase === "retrying" && event.message) {
            setChatRetryMsg(event.message);
          }
        },
      );

      // Handle actions returned from assistant
      if (finalEvent.result?.action) {
        const action = finalEvent.result.action;
        if (action.type === "set_filter" && action.filters) {
          const {
            category,
            region,
            startDate: sD,
            endDate: eD,
            selectedMetric: sM,
          } = action.filters;
          if (category !== undefined) setSelectedCategory(category);
          if (region !== undefined) setSelectedRegion(region);
          if (sD !== undefined) setStartDate(sD);
          if (eD !== undefined) setEndDate(eD);
          if (sM !== undefined) setSelectedMetric(sM);
        }
      }

      setChatMessages([
        ...updatedHistory,
        {
          role: "assistant",
          content: finalEvent.result,
          code: finalEvent.generated_code,
          elapsed: finalEvent.elapsed_seconds,
          attempts: finalEvent.attempts,
        },
      ]);
    } catch (err: any) {
      setChatMessages([
        ...updatedHistory,
        {
          role: "assistant",
          content: {
            type: "text",
            narrative: `Error: ${err.message}`,
            suggested_questions: [
              "Can you try that query again?",
              "Show top categories by revenue.",
              "Why did sales drop overall?",
            ],
          },
        },
      ]);
    } finally {
      setIsChatLoading(false);
      setChatStreamPhase("idle");
      setChatStreamCode("");
      setChatRetryMsg("");
    }
  };

  // Filters State
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [selectedRegion, setSelectedRegion] = useState("All");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [selectedMetric, setSelectedMetric] = useState("value"); // Column role target: 'value', 'revenue', 'profit'

  // Widget Layout state (grid coordinates/dimensions)
  const [widgets, setWidgets] = useState<Widget[]>([
    {
      id: "kpis",
      type: "kpis",
      title: "Key Performance Indicators",
      w: 12,
      h: 140,
    },
    {
      id: "chart-line",
      type: "line",
      title: "Time Series Trend",
      w: 6,
      h: 420,
    },
    {
      id: "chart-bar",
      type: "bar",
      title: "Categorical Performance",
      w: 6,
      h: 420,
    },
    {
      id: "chart-pie",
      type: "pie",
      title: "Composition breakdown",
      w: 4,
      h: 400,
    },
    {
      id: "chart-scatter",
      type: "scatter",
      title: "Correlation Mapping",
      w: 8,
      h: 400,
    },
    {
      id: "summary",
      type: "summary",
      title: "AI Executive Summary",
      w: 12,
      h: 320,
    },
    {
      id: "preview",
      type: "preview",
      title: "Dataset Explorer",
      w: 12,
      h: 450,
    },
  ]);

  // Drag state
  const [draggedWidgetId, setDraggedWidgetId] = useState<string | null>(null);

  // Load Dashboard Data
  useEffect(() => {
    const fetchDashboardData = async () => {
      setIsLoading(true);
      setError("");
      try {
        const res = await fetch("http://localhost:8000/dashboard", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename }),
        });
        if (!res.ok) {
          throw new Error("Failed to load dashboard data");
        }
        const json = await res.json();
        setData(json);

        // Set initial date range if available
        if (json.filterOptions?.date_range) {
          setStartDate(json.filterOptions.date_range[0]);
          setEndDate(json.filterOptions.date_range[1]);
        }
      } catch (err: any) {
        setError(
          err.message || "Something went wrong while generating the dashboard.",
        );
      } finally {
        setIsLoading(false);
      }
    };

    fetchDashboardData();
  }, [filename]);

  // Determine available numeric columns
  const numericColumns = useMemo(() => {
    if (!previewData || !previewData.columns) return [];
    // Just mapping from local preview or backend columns
    return data?.columns || previewData.columns;
  }, [previewData, data]);

  // Dynamic client-side filtering on Data Cube
  const filteredRecords = useMemo(() => {
    if (!data || !data.cleanRecords) return [];

    return data.cleanRecords.filter((rec: any) => {
      // 1. Category Filter
      if (selectedCategory !== "All" && rec.category !== undefined) {
        if (String(rec.category) !== selectedCategory) return false;
      }

      // 2. Region Filter
      if (selectedRegion !== "All" && rec.region !== undefined) {
        if (String(rec.region) !== selectedRegion) return false;
      }

      // 3. Date Range Filter
      if (rec.date) {
        const recDate = new Date(rec.date);
        if (startDate) {
          const sDate = new Date(startDate);
          if (recDate < sDate) return false;
        }
        if (endDate) {
          const eDate = new Date(endDate);
          if (recDate > eDate) return false;
        }
      }

      return true;
    });
  }, [data, selectedCategory, selectedRegion, startDate, endDate]);

  // Recalculated KPIs based on active filters
  const computedKPIs = useMemo(() => {
    const kpis = {
      totalRecords: 0,
      revenue: 0,
      profit: 0,
      avgValue: 0,
      hasRevenue: false,
      hasProfit: false,
    };

    if (!data || filteredRecords.length === 0) {
      if (data?.kpis) {
        return {
          totalRecords: data.kpis.total_records || 0,
          revenue: data.kpis.total_revenue || 0,
          profit: data.kpis.profit || 0,
          avgValue: data.kpis.avg_value || 0,
          hasRevenue: data.kpis.total_revenue !== null,
          hasProfit: data.kpis.profit !== null,
        };
      }
      return kpis;
    }

    let totalWeight = 0;
    let sumMetric = 0;

    filteredRecords.forEach((rec: any) => {
      const weight = rec.records || 1;
      kpis.totalRecords += weight;

      if (rec.revenue !== undefined) {
        kpis.revenue += Number(rec.revenue);
        kpis.hasRevenue = true;
      }
      if (rec.profit !== undefined) {
        kpis.profit += Number(rec.profit);
        kpis.hasProfit = true;
      }

      // Calculate weighted value average
      const val = Number(rec[selectedMetric] ?? rec.value ?? 0);
      sumMetric += val * weight;
      totalWeight += weight;
    });

    kpis.avgValue = totalWeight > 0 ? sumMetric / totalWeight : 0;

    return kpis;
  }, [data, filteredRecords, selectedMetric]);

  // Client-Side Time Series Aggregates
  const timeSeriesChartData = useMemo(() => {
    if (filteredRecords.length === 0) return [];

    // Group records by Date
    const grouped: Record<string, number> = {};
    filteredRecords.forEach((rec: any) => {
      if (!rec.date) return;
      const key = rec.date;
      const val = Number(rec[selectedMetric] ?? rec.value ?? 0);
      grouped[key] = (grouped[key] || 0) + val;
    });

    return Object.entries(grouped)
      .map(([date, val]) => ({ date, value: val }))
      .sort((a, b) => new Date(a.date).getTime() - new Date(b.date).getTime());
  }, [filteredRecords, selectedMetric]);

  // Client-Side Category Aggregates
  const categoryChartData = useMemo(() => {
    if (filteredRecords.length === 0) return [];

    const grouped: Record<string, number> = {};
    filteredRecords.forEach((rec: any) => {
      const key = rec.category || "Unknown";
      const val = Number(rec[selectedMetric] ?? rec.value ?? 0);
      grouped[key] = (grouped[key] || 0) + val;
    });

    return Object.entries(grouped)
      .map(([category, val]) => ({ category, value: val }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 10);
  }, [filteredRecords, selectedMetric]);

  // Client-Side Proportion Aggregates
  const proportionChartData = useMemo(() => {
    if (filteredRecords.length === 0) return [];

    const grouped: Record<string, number> = {};
    filteredRecords.forEach((rec: any) => {
      // Find a categorical field to group by for proportion: region, category or status
      const key = rec.region || rec.category || "Unknown";
      const val = Number(rec[selectedMetric] ?? rec.value ?? 1);
      grouped[key] = (grouped[key] || 0) + val;
    });

    return Object.entries(grouped)
      .map(([segment, val]) => ({ segment, value: val }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 7);
  }, [filteredRecords, selectedMetric]);

  // Dynamic ECharts Options configurations
  const lineChartOption = useMemo(() => {
    const dates = timeSeriesChartData.map((d) => d.date);
    const values = timeSeriesChartData.map((d) => d.value);

    return {
      tooltip: { trigger: "axis" },
      grid: {
        left: "4%",
        right: "4%",
        bottom: "10%",
        top: "10%",
        containLabel: true,
      },
      xAxis: {
        type: "category",
        data: dates,
        axisLabel: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: isDarkMode ? "#374151" : "#e5e7eb" } },
        axisLabel: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      series: [
        {
          name: selectedMetric.toUpperCase(),
          data: values,
          type: "line",
          smooth: true,
          showSymbol: false,
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: "rgba(96, 165, 250, 0.4)" }, // blue-400
                { offset: 1, color: "rgba(96, 165, 250, 0.0)" },
              ],
            },
          },
          lineStyle: { width: 3, color: "#60a5fa" },
        },
      ],
    };
  }, [timeSeriesChartData, selectedMetric, isDarkMode]);

  const barChartOption = useMemo(() => {
    const cats = categoryChartData.map((d) => d.category);
    const values = categoryChartData.map((d) => d.value);

    return {
      tooltip: { trigger: "axis" },
      grid: {
        left: "4%",
        right: "4%",
        bottom: "10%",
        top: "10%",
        containLabel: true,
      },
      xAxis: {
        type: "category",
        data: cats,
        axisLabel: { rotate: 20, color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: isDarkMode ? "#374151" : "#e5e7eb" } },
        axisLabel: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      series: [
        {
          name: selectedMetric.toUpperCase(),
          data: values,
          type: "bar",
          itemStyle: {
            color: "#a78bfa", // purple-400
            borderRadius: [4, 4, 0, 0],
          },
        },
      ],
    };
  }, [categoryChartData, selectedMetric, isDarkMode]);

  const donutChartOption = useMemo(() => {
    const dataPoints = proportionChartData.map((d) => ({
      name: d.segment,
      value: d.value,
    }));

    return {
      tooltip: { trigger: "item" },
      legend: {
        bottom: 10,
        textStyle: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      series: [
        {
          name: selectedMetric.toUpperCase(),
          type: "pie",
          radius: ["40%", "70%"],
          avoidLabelOverlap: false,
          itemStyle: {
            borderRadius: 8,
            borderColor: isDarkMode ? "#1f2937" : "#ffffff",
            borderWidth: 2,
          },
          label: { show: false },
          labelLine: { show: false },
          data: dataPoints,
        },
      ],
    };
  }, [proportionChartData, selectedMetric, isDarkMode]);

  const scatterChartOption = useMemo(() => {
    const points = data?.chartData?.scatter?.map((p: any) => [p.x, p.y]) || [];

    return {
      tooltip: { trigger: "item" },
      grid: {
        left: "4%",
        right: "4%",
        bottom: "10%",
        top: "10%",
        containLabel: true,
      },
      xAxis: {
        type: "value",
        name: data?.columnMappings?.scatter_x_col || "X",
        nameLocation: "middle",
        nameGap: 25,
        splitLine: { lineStyle: { color: isDarkMode ? "#374151" : "#e5e7eb" } },
        axisLabel: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      yAxis: {
        type: "value",
        name: data?.columnMappings?.scatter_y_col || "Y",
        splitLine: { lineStyle: { color: isDarkMode ? "#374151" : "#e5e7eb" } },
        axisLabel: { color: isDarkMode ? "#9ca3af" : "#4b5563" },
      },
      series: [
        {
          data: points,
          type: "scatter",
          symbolSize: 8,
          itemStyle: {
            color: "#f472b6", // pink-400
          },
        },
      ],
    };
  }, [data, isDarkMode]);

  // PDF Export
  const handleExportPDF = async () => {
    if (!dashboardRef.current) return;
    const canvas = await html2canvas(dashboardRef.current, {
      scale: 2,
      useCORS: true,
      backgroundColor: isDarkMode ? "#111827" : "#f8fafc",
    });
    const imgData = canvas.toDataURL("image/png");

    // Create PDF in landscape
    const pdf = new jsPDF("l", "px", [canvas.width / 2, canvas.height / 2]);
    pdf.addImage(imgData, "PNG", 0, 0, canvas.width / 2, canvas.height / 2);
    pdf.save(`AI_Dashboard_${filename.replace(".csv", "")}.pdf`);
  };

  // PNG Export
  const handleExportPNG = async () => {
    if (!dashboardRef.current) return;
    const canvas = await html2canvas(dashboardRef.current, {
      scale: 2,
      useCORS: true,
      backgroundColor: isDarkMode ? "#111827" : "#f8fafc",
    });
    const url = canvas.toDataURL("image/png");
    const link = document.createElement("a");
    link.href = url;
    link.download = `AI_Dashboard_${filename.replace(".csv", "")}.png`;
    link.click();
  };

  // JSON Export
  const handleExportJSON = () => {
    const config = {
      filename,
      widgets,
      computedKPIs,
      filters: {
        category: selectedCategory,
        region: selectedRegion,
        dateRange: [startDate, endDate],
        selectedMetric,
      },
      columnMappings: data?.columnMappings,
      aiSummary: data?.aiSummary,
    };

    const blob = new Blob([JSON.stringify(config, null, 2)], {
      type: "application/json",
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `AI_Dashboard_Config_${filename.replace(".csv", "")}.json`;
    link.click();
  };

  // Drag and drop sorting handlers
  const handleDragStart = (e: React.DragEvent, id: string) => {
    if (!isEditMode) return;
    setDraggedWidgetId(id);
    e.dataTransfer.effectAllowed = "move";
  };

  const handleDragOver = (e: React.DragEvent, targetId: string) => {
    e.preventDefault();
    if (!isEditMode || !draggedWidgetId || draggedWidgetId === targetId) return;

    const dragIdx = widgets.findIndex((w) => w.id === draggedWidgetId);
    const targetIdx = widgets.findIndex((w) => w.id === targetId);

    if (dragIdx !== -1 && targetIdx !== -1) {
      const updated = [...widgets];
      // Swap items
      const temp = updated[dragIdx];
      updated[dragIdx] = updated[targetIdx];
      updated[targetIdx] = temp;
      setWidgets(updated);
    }
  };

  const handleDragEnd = () => {
    setDraggedWidgetId(null);
  };

  // Widget resizing handles
  const handleResizeWidth = (id: string, dir: "inc" | "dec") => {
    setWidgets((prev) =>
      prev.map((w) => {
        if (w.id === id) {
          const newW =
            dir === "inc" ? Math.min(12, w.w + 1) : Math.max(2, w.w - 1);
          return { ...w, w: newW };
        }
        return w;
      }),
    );
  };

  const handleResizeHeight = (id: string, dir: "inc" | "dec") => {
    setWidgets((prev) =>
      prev.map((w) => {
        if (w.id === id) {
          const newH =
            dir === "inc" ? Math.min(800, w.h + 40) : Math.max(160, w.h - 40);
          return { ...w, h: newH };
        }
        return w;
      }),
    );
  };

  if (isLoading) {
    return (
      <div
        className={`flex flex-col items-center justify-center h-[550px] rounded-3xl p-8 space-y-6 transition-all duration-500 ${
          isDarkMode
            ? "bg-[#012420]/30 backdrop-blur-xl border border-teal-900/30"
            : "bg-white/85 backdrop-blur-xl border border-slate-200 shadow-sm"
        }`}
      >
        <div className="relative w-20 h-20 flex items-center justify-center">
          {/* Outer dashed spinning ring */}
          <div
            className={`absolute inset-0 border border-dashed rounded-full animate-[spin_8s_linear_infinite] ${
              isDarkMode ? "border-[#ffefb3]/20" : "border-[#013e37]/20"
            }`}
          />

          <div className="relative w-16 h-16">
            {/* Spinning active ring */}
            <div
              className={`absolute inset-0 border-4 rounded-full ${
                isDarkMode ? "border-[#ffefb3]/10" : "border-[#013e37]/10"
              }`}
            />
            <div
              className={`absolute inset-0 border-4 border-t-transparent rounded-full animate-spin ${
                isDarkMode ? "border-[#ffefb3]" : "border-[#013e37]"
              }`}
            />
            {/* Core icon */}
            <Sparkles
              className={`absolute inset-0 m-auto animate-pulse ${
                isDarkMode ? "text-[#ffefb3]" : "text-[#013e37]"
              }`}
              size={28}
            />
          </div>
        </div>
        <div className="text-center space-y-2 max-w-sm">
          <h3
            className={`text-xl font-bold font-headline ${
              isDarkMode ? "text-[#ffefb3]" : "text-[#013e37]"
            }`}
          >
            Assembling Your Dashboard
          </h3>
          <p
            className={`text-xs font-body leading-relaxed ${
              isDarkMode ? "text-slate-400" : "text-slate-600"
            }`}
          >
            Mapping columns, calculating aggregates, and generating AI
            insights...
          </p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col items-center justify-center h-80 bg-red-950/10 border border-red-900/50 rounded-2xl p-6 text-center">
        <AlertTriangle className="text-red-400 mb-4" size={48} />
        <h3 className="text-lg font-semibold text-red-200">
          Dashboard Builder Error
        </h3>
        <p className="text-sm text-red-400 mt-2 max-w-md">{error}</p>
      </div>
    );
  }

  return (
    <div
      className={`space-y-6 transition-colors duration-500 ${isDarkMode ? "dark bg-gray-950 text-gray-100" : "bg-slate-50 text-slate-800"} p-1 rounded-2xl`}
    >
      {/* Dynamic Filter Controls Panel */}
      <div
        className={`p-5 rounded-2xl ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-white border-slate-200"} shadow-sm space-y-4`}
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <SlidersHorizontal className="text-blue-500" size={20} />
            <h3 className="text-sm font-semibold tracking-tight uppercase">
              Interactive Filter Deck
            </h3>
          </div>

          <div className="flex items-center gap-3">
            {/* Dark/Light mode selector */}
            <button
              onClick={() => setIsDarkMode((prev) => !prev)}
              className={`p-2 rounded-xl border transition-all ${
                isDarkMode
                  ? "bg-white/5 border-white/10 text-yellow-400 hover:bg-white/10 cursor-pointer"
                  : "bg-slate-100 border-slate-200 text-slate-600 hover:bg-slate-200 cursor-pointer"
              }`}
              title={isDarkMode ? "Light Mode" : "Dark Mode"}
            >
              {isDarkMode ? <Sun size={16} /> : <Moon size={16} />}
            </button>

            {/* Customizer Layout Mode toggle */}
            <button
              onClick={() => setIsEditMode((prev) => !prev)}
              className={`flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl border transition-all cursor-pointer ${
                isEditMode
                  ? "bg-white text-black border-white shadow-lg"
                  : isDarkMode
                    ? "bg-white/5 border-white/10 text-white hover:bg-white/10"
                    : "bg-slate-100 border-slate-200 text-slate-700 hover:bg-slate-200"
              }`}
            >
              <Grid size={14} />
              {isEditMode ? "Lock Layout" : "Rearrange Layout"}
            </button>

            {/* Export dropdown */}
            <div className="relative group/export">
              <button
                className={`flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl border transition-all cursor-pointer ${
                  isDarkMode
                    ? "bg-white/5 border-white/10 text-white hover:bg-white/10"
                    : "bg-slate-100 border-slate-200 text-slate-700 hover:bg-slate-200"
                }`}
              >
                <Download size={14} />
                Export
              </button>
              <div
                className={`absolute right-0 top-full mt-2 hidden group-hover/export:block z-30 rounded-xl shadow-2xl py-2 min-w-[140px] border ${
                  isDarkMode
                    ? "glass-panel bg-neutral-950/95 border-white/10 text-white"
                    : "bg-white border-slate-200 text-slate-800"
                } animate-in fade-in slide-in-from-top-1`}
              >
                <button
                  onClick={handleExportPDF}
                  className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${isDarkMode ? "hover:bg-white/10" : "hover:bg-slate-100"}`}
                >
                  <FileText size={13} className="text-red-500" /> PDF Document
                </button>
                <button
                  onClick={handleExportPNG}
                  className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${isDarkMode ? "hover:bg-white/10" : "hover:bg-slate-100"}`}
                >
                  <ImageIcon size={13} className="text-emerald-500" /> PNG Image
                </button>
                <button
                  onClick={handleExportJSON}
                  className={`w-full text-left px-4 py-2 text-xs flex items-center gap-2 font-medium cursor-pointer ${isDarkMode ? "hover:bg-white/10" : "hover:bg-slate-100"}`}
                >
                  <Settings size={13} className="text-blue-500" /> JSON Config
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Filters Selectors */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 pt-2">
          {/* Category Dropdown */}
          <div className="space-y-1">
            <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
              Category Filter
            </label>
            <select
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
              className={`w-full border p-2 text-xs rounded-xl focus:outline-none focus:ring-1 focus:ring-white ${
                isDarkMode
                  ? "bg-white/5 border-white/10 text-white"
                  : "bg-slate-50 border-slate-200 text-slate-800"
              }`}
            >
              <option value="All">All Categories</option>
              {data.filterOptions?.categories?.map((cat: string) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>

          {/* Region Dropdown */}
          <div className="space-y-1">
            <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
              Region / Geo Filter
            </label>
            <select
              value={selectedRegion}
              onChange={(e) => setSelectedRegion(e.target.value)}
              className={`w-full border p-2 text-xs rounded-xl focus:outline-none focus:ring-1 focus:ring-white ${
                isDarkMode
                  ? "bg-white/5 border-white/10 text-white"
                  : "bg-slate-50 border-slate-200 text-slate-800"
              }`}
            >
              <option value="All">All Regions</option>
              {data.filterOptions?.regions?.map((reg: string) => (
                <option key={reg} value={reg}>
                  {reg}
                </option>
              ))}
            </select>
          </div>

          {/* Date Range Fields */}
          <div className="space-y-1 md:col-span-1">
            <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
              Date Range Limit
            </label>
            <div className="flex gap-2 items-center">
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                disabled={!data.filterOptions?.date_range}
                className={`w-full border p-1.5 text-[11px] rounded-xl focus:outline-none focus:ring-1 focus:ring-white ${
                  isDarkMode
                    ? "bg-white/5 border-white/10 text-white disabled:opacity-55"
                    : "bg-slate-50 border-slate-200 text-slate-800 disabled:opacity-55"
                }`}
              />
              <span className="text-gray-500 text-xs">-</span>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                disabled={!data.filterOptions?.date_range}
                className={`w-full border p-1.5 text-[11px] rounded-xl focus:outline-none focus:ring-1 focus:ring-white ${
                  isDarkMode
                    ? "bg-white/5 border-white/10 text-white disabled:opacity-55"
                    : "bg-slate-50 border-slate-200 text-slate-800 disabled:opacity-55"
                }`}
              />
            </div>
          </div>

          {/* Target Metric Column Selector */}
          <div className="space-y-1">
            <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
              Target Value Column
            </label>
            <select
              value={selectedMetric}
              onChange={(e) => setSelectedMetric(e.target.value)}
              className={`w-full border p-2 text-xs rounded-xl focus:outline-none focus:ring-1 focus:ring-white ${
                isDarkMode
                  ? "bg-white/5 border-white/10 text-white"
                  : "bg-slate-50 border-slate-200 text-slate-800"
              }`}
            >
              {/* Prioritize standard aggregated value mappings */}
              {data.columnMappings?.value_col && (
                <option value="value">
                  Default Metric ({data.columnMappings.value_col})
                </option>
              )}
              {data.columnMappings?.revenue_col && (
                <option value="revenue">
                  Revenue ({data.columnMappings.revenue_col})
                </option>
              )}
              {data.columnMappings?.profit_col && (
                <option value="profit">
                  Profit ({data.columnMappings.profit_col})
                </option>
              )}
              {numericColumns
                .filter(
                  (col: string) =>
                    col !== data.columnMappings?.value_col &&
                    col !== data.columnMappings?.revenue_col &&
                    col !== data.columnMappings?.profit_col,
                )
                .map((col: string) => (
                  <option key={col} value={col}>
                    {col}
                  </option>
                ))}
            </select>
          </div>
        </div>
      </div>

      {/* Main Dashboard Render Container */}
      <div
        ref={dashboardRef}
        className={`grid grid-cols-12 gap-6 p-4 rounded-3xl transition-colors ${
          isDarkMode ? "bg-black text-white" : "bg-slate-50 text-slate-800"
        }`}
      >
        {widgets.map((widget) => {
          const isWidgetDragging = draggedWidgetId === widget.id;

          return (
            <div
              key={widget.id}
              draggable={isEditMode}
              onDragStart={(e) => handleDragStart(e, widget.id)}
              onDragOver={(e) => handleDragOver(e, widget.id)}
              onDragEnd={handleDragEnd}
              style={{ gridColumn: `span ${widget.w}` }}
              className={`relative border rounded-2xl overflow-hidden backdrop-blur-md transition-all duration-300 flex flex-col ${
                isWidgetDragging
                  ? "opacity-35 scale-95 border-white border-dashed"
                  : ""
              } ${
                isDarkMode
                  ? "glass-panel bg-white/5 border-white/10 hover:border-white/30"
                  : "bg-white border-slate-200/90 shadow-sm hover:shadow-md"
              }`}
            >
              {/* Widget Header bar */}
              <div
                className={`px-5 py-3 border-b flex items-center justify-between select-none ${
                  isDarkMode
                    ? "border-white/10 bg-white/5"
                    : "border-slate-100 bg-slate-50/50"
                }`}
              >
                <div className="flex items-center gap-2">
                  {isEditMode && (
                    <Move
                      className="text-blue-400 cursor-grab shrink-0"
                      size={14}
                    />
                  )}
                  <span
                    className={`text-xs font-bold uppercase tracking-wider ${isDarkMode ? "text-gray-400" : "text-slate-500"}`}
                  >
                    {widget.title}
                  </span>
                </div>

                {/* Edit Layout Controls */}
                {isEditMode && (
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => handleResizeWidth(widget.id, "dec")}
                      className={`p-1 rounded hover:bg-gray-800 text-xs font-semibold ${isDarkMode ? "hover:bg-gray-800 text-gray-400" : "hover:bg-slate-200 text-slate-600"}`}
                      title="Decrease width"
                    >
                      <Minus size={12} />
                    </button>
                    <button
                      onClick={() => handleResizeWidth(widget.id, "inc")}
                      className={`p-1 rounded hover:bg-gray-800 text-xs font-semibold ${isDarkMode ? "hover:bg-gray-800 text-gray-400" : "hover:bg-slate-200 text-slate-600"}`}
                      title="Increase width"
                    >
                      <Plus size={12} />
                    </button>
                    <span className="text-[10px] text-gray-500 px-1 font-mono">
                      W: {widget.w}/12
                    </span>
                    {widget.type !== "kpis" && (
                      <>
                        <button
                          onClick={() => handleResizeHeight(widget.id, "dec")}
                          className={`p-1 rounded hover:bg-gray-800 text-xs font-semibold ${isDarkMode ? "hover:bg-gray-800 text-gray-400" : "hover:bg-slate-200 text-slate-600"}`}
                          title="Decrease height"
                        >
                          H-
                        </button>
                        <button
                          onClick={() => handleResizeHeight(widget.id, "inc")}
                          className={`p-1 rounded hover:bg-gray-800 text-xs font-semibold ${isDarkMode ? "hover:bg-gray-800 text-gray-400" : "hover:bg-slate-200 text-slate-600"}`}
                          title="Increase height"
                        >
                          H+
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>

              {/* Widget Body Contents */}
              <div
                className="p-5 flex-grow overflow-hidden flex flex-col justify-center"
                style={{
                  height: widget.type === "kpis" ? "auto" : `${widget.h}px`,
                }}
              >
                {/* 1. KPIs Widget */}
                {widget.type === "kpis" && (
                  <div className="grid grid-cols-2 md:grid-cols-5 gap-4 w-full">
                    {/* Records Count Card */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <div className="text-[10px] font-bold text-gray-400 uppercase tracking-wide">
                        Total Records
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {computedKPIs.totalRecords.toLocaleString()}
                      </div>
                    </div>

                    {/* Revenue Card (conditional) */}
                    <div
                      className={`p-4 rounded-xl border ${
                        computedKPIs.hasRevenue
                          ? isDarkMode
                            ? "glass-panel bg-white/5 border-white/15"
                            : "bg-blue-50 border-blue-100"
                          : "opacity-40 " +
                            (isDarkMode
                              ? "glass-panel bg-white/5 border-white/10"
                              : "bg-slate-50 border-slate-100")
                      }`}
                    >
                      <div className="text-[10px] font-bold text-blue-400 uppercase tracking-wide">
                        Total Revenue
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {computedKPIs.hasRevenue
                          ? `$${Math.round(computedKPIs.revenue).toLocaleString()}`
                          : "—"}
                      </div>
                    </div>

                    {/* Profit Card (conditional) */}
                    <div
                      className={`p-4 rounded-xl border ${
                        computedKPIs.hasProfit
                          ? isDarkMode
                            ? "glass-panel bg-white/5 border-white/15"
                            : "bg-emerald-50 border-emerald-100"
                          : "opacity-40 " +
                            (isDarkMode
                              ? "glass-panel bg-white/5 border-white/10"
                              : "bg-slate-50 border-slate-100")
                      }`}
                    >
                      <div className="text-[10px] font-bold text-emerald-400 uppercase tracking-wide">
                        Profit Margin
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {computedKPIs.hasProfit
                          ? `$${Math.round(computedKPIs.profit).toLocaleString()}`
                          : "—"}
                      </div>
                    </div>

                    {/* Growth Card */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <div className="text-[10px] font-bold text-gray-400 uppercase tracking-wide">
                        Growth Ratio
                      </div>
                      <div className="flex items-center gap-1.5 mt-1">
                        <span className="text-xl font-extrabold">
                          {data.kpis?.growth ?? 0}%
                        </span>
                        {(data.kpis?.growth ?? 0) >= 0 ? (
                          <TrendingUp
                            size={16}
                            className="text-emerald-400 shrink-0"
                          />
                        ) : (
                          <TrendingDown
                            size={16}
                            className="text-red-400 shrink-0"
                          />
                        )}
                      </div>
                    </div>

                    {/* Average Value Card */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <div className="text-[10px] font-bold text-gray-400 uppercase tracking-wide">
                        Avg Target Metric
                      </div>
                      <div className="text-xl font-extrabold mt-1">
                        {computedKPIs.avgValue % 1 === 0
                          ? computedKPIs.avgValue
                          : computedKPIs.avgValue.toFixed(2)}
                      </div>
                    </div>
                  </div>
                )}

                {/* 2. Line Chart */}
                {widget.type === "line" &&
                  (timeSeriesChartData.length > 0 ? (
                    <ReactECharts
                      option={lineChartOption}
                      theme={isDarkMode ? "dark" : undefined}
                      style={{ height: "100%", width: "100%" }}
                    />
                  ) : (
                    <div className="text-center text-xs text-gray-500 py-12">
                      No time-series date column found in this dataset.
                    </div>
                  ))}

                {/* 3. Bar Chart */}
                {widget.type === "bar" &&
                  (categoryChartData.length > 0 ? (
                    <ReactECharts
                      option={barChartOption}
                      theme={isDarkMode ? "dark" : undefined}
                      style={{ height: "100%", width: "100%" }}
                    />
                  ) : (
                    <div className="text-center text-xs text-gray-500 py-12">
                      No categorical data available for comparison.
                    </div>
                  ))}

                {/* 4. Pie Chart */}
                {widget.type === "pie" &&
                  (proportionChartData.length > 0 ? (
                    <ReactECharts
                      option={donutChartOption}
                      theme={isDarkMode ? "dark" : undefined}
                      style={{ height: "100%", width: "100%" }}
                    />
                  ) : (
                    <div className="text-center text-xs text-gray-500 py-12">
                      No compositional proportions data available.
                    </div>
                  ))}

                {/* 5. Scatter Chart */}
                {widget.type === "scatter" &&
                  (data?.chartData?.scatter?.length > 0 ? (
                    <ReactECharts
                      option={scatterChartOption}
                      theme={isDarkMode ? "dark" : undefined}
                      style={{ height: "100%", width: "100%" }}
                    />
                  ) : (
                    <div className="text-center text-xs text-gray-500 py-12">
                      No matching numeric columns found for correlation mapping.
                    </div>
                  ))}

                {/* 6. AI Summary Panel */}
                {widget.type === "summary" && (
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-6 h-full overflow-y-auto custom-scrollbar">
                    {/* Insights */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <h4 className="text-xs font-bold uppercase tracking-wider text-blue-400 flex items-center gap-1.5 mb-3">
                        <Sparkles size={14} /> Top 5 AI Insights
                      </h4>
                      <ul className="space-y-2 text-xs text-gray-300 leading-relaxed list-disc pl-4">
                        {data.aiSummary?.insights?.map(
                          (ins: string, i: number) => (
                            <li key={i}>{ins}</li>
                          ),
                        )}
                      </ul>
                    </div>

                    {/* Opportunities */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <h4 className="text-xs font-bold uppercase tracking-wider text-emerald-400 flex items-center gap-1.5 mb-3">
                        <Briefcase size={14} /> Actionable Opportunities
                      </h4>
                      <ul className="space-y-2 text-xs text-gray-300 leading-relaxed list-disc pl-4">
                        {data.aiSummary?.opportunities?.map(
                          (opp: string, i: number) => (
                            <li key={i}>{opp}</li>
                          ),
                        )}
                      </ul>
                    </div>

                    {/* Risks */}
                    <div
                      className={`p-4 rounded-xl border ${isDarkMode ? "glass-panel bg-white/5 border-white/10" : "bg-slate-50 border-slate-100"}`}
                    >
                      <h4 className="text-xs font-bold uppercase tracking-wider text-red-400 flex items-center gap-1.5 mb-3">
                        <AlertTriangle size={14} /> Strategic Risks
                      </h4>
                      <ul className="space-y-2 text-xs text-gray-300 leading-relaxed list-disc pl-4">
                        {data.aiSummary?.risks?.map(
                          (risk: string, i: number) => (
                            <li key={i}>{risk}</li>
                          ),
                        )}
                      </ul>
                    </div>
                  </div>
                )}

                {/* 7. Dataset Preview */}
                {widget.type === "preview" && (
                  <div className="h-full overflow-hidden flex flex-col">
                    <DatasetPreview previewData={previewData} />
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Floating Chat Assistant Button */}
      <button
        onClick={() => setIsChatOpen(true)}
        className="fixed bottom-6 right-6 z-40 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white p-4 rounded-full shadow-2xl transition-all duration-300 hover:scale-110 active:scale-95 flex items-center justify-center border border-blue-400/20 group cursor-pointer"
        title="Open Dashboard Chat AI"
      >
        <MessageSquare
          size={24}
          className="group-hover:rotate-12 transition-transform duration-300"
        />
        <span className="absolute -top-1 -right-1 flex h-3 w-3">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
          <span className="relative inline-flex rounded-full h-3 w-3 bg-emerald-500"></span>
        </span>
      </button>

      {/* Sliding Glassmorphic Chat Drawer */}
      <div
        className={`fixed top-0 right-0 h-full w-[460px] max-w-full z-50 transition-all duration-500 ease-in-out flex flex-col border-l shadow-2xl backdrop-blur-xl ${
          isChatOpen ? "translate-x-0" : "translate-x-full"
        } ${
          isDarkMode
            ? "glass-panel bg-black/90 border-white/10 text-white"
            : "bg-white/95 border-slate-200 text-slate-800"
        }`}
      >
        {/* Header */}
        <div
          className={`p-4 border-b flex items-center justify-between ${isDarkMode ? "border-white/10 bg-white/5" : "border-slate-100 bg-slate-50/50"}`}
        >
          <div className="flex items-center gap-2.5">
            <div className="p-1.5 rounded-lg bg-blue-500/10 text-blue-500">
              <Sparkles size={16} />
            </div>
            <div>
              <h3 className="text-sm font-bold tracking-tight">
                Dashboard Chat AI
              </h3>
              <p className="text-[10px] text-gray-400">
                Contextual answers & live actions
              </p>
            </div>
          </div>
          <button
            onClick={() => setIsChatOpen(false)}
            className={`p-1.5 rounded-xl border transition-all cursor-pointer ${
              isDarkMode
                ? "bg-white/5 border-white/10 text-gray-400 hover:text-white hover:bg-white/10"
                : "bg-slate-100 border-slate-200 text-slate-600 hover:text-slate-800 hover:bg-slate-200"
            }`}
          >
            <X size={16} />
          </button>
        </div>

        {/* Messages list */}
        <div
          ref={chatScrollRef}
          className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar"
        >
          {chatMessages.length === 0 && (
            <div className="flex flex-col items-center justify-center h-full text-center p-6 space-y-4">
              <div className="w-16 h-16 rounded-full bg-blue-500/5 flex items-center justify-center border border-blue-500/10">
                <Sparkles className="text-blue-500 animate-pulse" size={28} />
              </div>
              <div className="space-y-1">
                <h4 className="text-sm font-semibold text-gray-300">
                  Ask your Dashboard Assistant
                </h4>
                <p className="text-xs text-gray-500 max-w-[280px]">
                  Query statistics, perform comparisons, or ask me to change
                  filters for you.
                </p>
              </div>

              {/* Sample Quick Prompts */}
              <div className="w-full pt-4 space-y-2 max-w-sm">
                {[
                  "Why did sales drop?",
                  "Show top customers.",
                  "Compare Q1 and Q2.",
                  "Filter to Mumbai.",
                ].map((q, idx) => (
                  <button
                    key={idx}
                    onClick={() => handleSendChatMessage(q)}
                    className={`w-full text-left px-4 py-2.5 rounded-xl border text-xs font-medium transition-all hover:-translate-y-0.5 hover:shadow-md cursor-pointer ${
                      isDarkMode
                        ? "glass-panel bg-white/5 border-white/10 text-gray-300 hover:bg-white/10"
                        : "bg-slate-50 border-slate-200 hover:border-slate-300 text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    🚀 &nbsp; "{q}"
                  </button>
                ))}
              </div>
            </div>
          )}

          {chatMessages.map((msg, idx) => (
            <div
              key={idx}
              className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"} animate-in fade-in duration-205`}
            >
              <div
                className={`max-w-[85%] rounded-2xl p-4 shadow-sm flex flex-col gap-2 ${
                  msg.role === "user"
                    ? "bg-white text-black font-semibold rounded-tr-none"
                    : isDarkMode
                      ? "glass-panel text-white border border-white/10 rounded-tl-none"
                      : "bg-slate-100 border border-slate-200 text-slate-800 rounded-bl-none"
                }`}
              >
                {/* Code Execution Panel */}
                {msg.role === "assistant" && msg.code && (
                  <details className="group/code overflow-hidden rounded-lg">
                    <summary
                      className={`list-none flex items-center justify-between text-[10px] font-mono cursor-pointer select-none p-1.5 rounded ${
                        isDarkMode
                          ? "bg-gray-950 text-green-400"
                          : "bg-white text-green-600 border border-slate-200"
                      }`}
                    >
                      <span className="flex items-center gap-1.5">
                        ⚙️ View Pandas Query Code
                      </span>
                      <span className="transition-transform group-open/code:rotate-180">
                        ▼
                      </span>
                    </summary>
                    <pre className="mt-1 bg-gray-950 p-2.5 rounded text-[11px] text-emerald-400 font-mono overflow-x-auto max-h-40 overflow-y-auto border border-gray-850">
                      {msg.code}
                    </pre>
                  </details>
                )}

                {/* Content rendering */}
                <div className="text-xs leading-relaxed space-y-2">
                  {typeof msg.content === "object" && msg.content !== null ? (
                    <>
                      {/* Narrative Insight */}
                      {msg.content.narrative && (
                        <div
                          className={`p-3 rounded-xl border flex items-start gap-2 ${
                            isDarkMode
                              ? "bg-blue-950/20 border-blue-900/40 text-blue-200"
                              : "bg-blue-50 border-blue-100 text-blue-800"
                          }`}
                        >
                          <span className="mt-0.5 text-sm shrink-0">💡</span>
                          <span className="font-medium leading-relaxed">
                            {msg.content.narrative}
                          </span>
                        </div>
                      )}

                      {/* Filter Action Feedback */}
                      {msg.content.action && (
                        <div
                          className={`p-2.5 rounded-lg border text-[11px] font-medium flex items-center gap-2 bg-emerald-500/5 border-emerald-500/20 text-emerald-450`}
                        >
                          <span className="relative flex h-2 w-2">
                            <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-450 opacity-75"></span>
                            <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                          </span>
                          <span>Applied live dashboard filters!</span>
                        </div>
                      )}

                      {/* Chart rendering */}
                      {msg.content.type === "plotly_chart" &&
                        msg.content.html && (
                          <div className="mt-2 w-full bg-gray-950/40 rounded-xl border border-gray-800 overflow-hidden shadow-inner">
                            <iframe
                              srcDoc={msg.content.html}
                              className="w-full h-[320px] border-0 rounded-lg bg-gray-900"
                              sandbox="allow-scripts allow-same-origin"
                              title="Assistant Interactive Chart"
                            />
                          </div>
                        )}

                      {msg.content.type === "chart" && msg.content.option && (
                        <div className="mt-2 w-full bg-gray-950/40 rounded-xl border border-gray-800 p-2 overflow-hidden shadow-inner min-h-[300px]">
                          <InteractiveChart
                            option={msg.content.option}
                            title={msg.content.title || "Calculated Chart"}
                          />
                        </div>
                      )}

                      {msg.content.type === "image_chart" &&
                        msg.content.image && (
                          <div className="mt-2 w-full flex flex-col items-center gap-2 bg-gray-900/60 p-2 rounded-xl border border-gray-800">
                            <img
                              src={`data:image/png;base64,${msg.content.image}`}
                              alt="Calculated Plot"
                              className="max-w-full h-auto rounded-lg shadow-sm"
                            />
                          </div>
                        )}

                      {/* Table rendering */}
                      {msg.content.type === "table" &&
                        Array.isArray(msg.content.data) &&
                        msg.content.data.length > 0 && (
                          <div className="mt-2 overflow-x-auto max-h-60 overflow-y-auto rounded-xl border border-gray-800">
                            <table className="text-[10px] w-full border-collapse">
                              <thead
                                className={`sticky top-0 ${isDarkMode ? "bg-gray-800" : "bg-slate-200"}`}
                              >
                                <tr>
                                  {Object.keys(msg.content.data[0]).map(
                                    (col) => (
                                      <th
                                        key={col}
                                        className="px-2.5 py-1.5 text-left text-gray-400 font-bold border-b border-gray-800 whitespace-nowrap"
                                      >
                                        {col}
                                      </th>
                                    ),
                                  )}
                                </tr>
                              </thead>
                              <tbody>
                                {msg.content.data.map((row: any, i: number) => (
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
                                    {Object.values(row).map(
                                      (val: any, j: number) => (
                                        <td
                                          key={j}
                                          className="px-2.5 py-1 text-gray-300 border-b border-gray-800/40 whitespace-nowrap"
                                        >
                                          {val === null || val === undefined ? (
                                            <span className="text-gray-500 italic">
                                              null
                                            </span>
                                          ) : (
                                            String(val)
                                          )}
                                        </td>
                                      ),
                                    )}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}

                      {/* Raw scalar fallback */}
                      {msg.content.type === "text" &&
                        msg.content.data !== undefined &&
                        msg.content.data !== null && (
                          <p className="font-semibold text-gray-100">
                            {String(msg.content.data)}
                          </p>
                        )}
                    </>
                  ) : (
                    <p>{msg.content}</p>
                  )}
                </div>

                {/* Performance timing info */}
                {msg.elapsed !== undefined && (
                  <div className="flex items-center gap-2.5 text-[9px] text-gray-500 font-mono mt-1 border-t border-gray-800/35 pt-1.5">
                    <span>⚡ {msg.elapsed}s</span>
                    {msg.attempts && msg.attempts > 1 && (
                      <span className="text-amber-500">
                        🔄 {msg.attempts} attempts
                      </span>
                    )}
                  </div>
                )}

                {/* Suggested follow-up questions */}
                {msg.role === "assistant" &&
                  msg.content?.suggested_questions && (
                    <div className="mt-3 space-y-1.5 border-t border-gray-800 pt-3">
                      <p className="text-[9px] uppercase tracking-wider font-bold text-gray-500">
                        Suggested Follow-ups:
                      </p>
                      <div className="flex flex-col gap-1.5">
                        {msg.content.suggested_questions.map(
                          (q: string, qidx: number) => (
                            <button
                              key={qidx}
                              onClick={() => handleSendChatMessage(q)}
                              className={`w-full text-left px-3 py-1.5 rounded-xl border text-[11px] font-medium transition-all hover:bg-blue-600/10 hover:text-blue-400 cursor-pointer ${
                                isDarkMode
                                  ? "bg-gray-950/40 border-gray-800 hover:border-blue-500/30 text-gray-300"
                                  : "bg-white border-slate-200 hover:border-blue-500/30 text-slate-700"
                              }`}
                            >
                              ❓ &nbsp; {q}
                            </button>
                          ),
                        )}
                      </div>
                    </div>
                  )}
              </div>
            </div>
          ))}

          {/* Streaming Loader / Generator Preview */}
          {isChatLoading && (
            <div className="flex justify-start animate-pulse">
              <div
                className={`max-w-[85%] rounded-2xl p-4 shadow-sm flex flex-col gap-2 rounded-bl-none ${
                  isDarkMode
                    ? "bg-gray-900 border border-gray-800 text-gray-200"
                    : "bg-slate-100 border border-slate-200 text-slate-800"
                }`}
              >
                <div className="flex items-center gap-2 text-xs font-semibold text-blue-400">
                  <span className="relative flex h-2 w-2">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-blue-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-blue-500"></span>
                  </span>
                  <span>
                    {chatStreamPhase === "generating" &&
                      "✨ Generating Pandas Query..."}
                    {chatStreamPhase === "executing" &&
                      "⚙️ Executing analysis..."}
                    {chatStreamPhase === "retrying" &&
                      `🔄 ${chatRetryMsg || "Self-healing error..."}`}
                  </span>
                </div>

                {chatStreamPhase === "generating" && chatStreamCode && (
                  <pre className="bg-gray-950 p-2 rounded text-[10px] text-green-400 font-mono overflow-x-auto max-h-32 overflow-y-auto">
                    {chatStreamCode}
                    <span className="animate-pulse">▊</span>
                  </pre>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer Input Area */}
        <div
          className={`p-4 border-t flex flex-col gap-2 ${
            isDarkMode
              ? "bg-white/5 border-white/10"
              : "bg-slate-50/50 border-slate-200"
          }`}
        >
          <div className="flex gap-2">
            <input
              type="text"
              value={chatQuery}
              onChange={(e) => setChatQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleSendChatMessage()}
              placeholder="Ask anything, e.g. Show top customers"
              disabled={isChatLoading}
              className={`flex-1 px-3 py-2 text-xs border rounded-xl focus:outline-none focus:ring-1 focus:ring-white/30 disabled:opacity-50 ${
                isDarkMode
                  ? "bg-black/60 border-white/10 text-white placeholder-gray-500"
                  : "bg-white border-slate-200 text-slate-800 placeholder-slate-400"
              }`}
            />
            <button
              onClick={() => handleSendChatMessage()}
              disabled={isChatLoading || !chatQuery.trim()}
              className={`p-2 rounded-xl transition-all disabled:opacity-30 flex items-center justify-center cursor-pointer active:scale-95 ${
                isDarkMode
                  ? "bg-white text-black hover:bg-gray-200"
                  : "bg-gradient-to-r from-blue-600 to-indigo-600 text-white"
              }`}
            >
              <Send size={15} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
