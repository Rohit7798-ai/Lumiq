"use client";

import { useCallback, useRef, useState } from "react";
import { motion } from "framer-motion";
import { Moon, Sun, Clock } from "lucide-react";
import SwarmKPICard from "./SwarmKPICard";
import SwarmChartWrapper from "./SwarmChartWrapper";
import SwarmFilterBar from "./SwarmFilterBar";
import SwarmNarrativePanel from "./SwarmNarrativePanel";
import SwarmExportToolbar from "./SwarmExportToolbar";
import type { DashboardConfig } from "../../services/swarmApi";

interface SwarmDashboardProps {
  config: DashboardConfig;
  filename: string;
  onFollowUp: (question: string) => void;
}

export default function SwarmDashboard({ config, filename, onFollowUp }: SwarmDashboardProps) {
  const [theme, setTheme] = useState<"dark" | "light">(config.theme || "dark");
  const dashboardRef = useRef<HTMLDivElement>(null);

  const handleFilterApply = useCallback((filters: { dateRange: string; categories: string[]; searchTerm: string }) => {
    console.log("📊 Filters applied:", filters);
  }, []);

  const handleExportCSV = useCallback(() => {
    const link = document.createElement("a");
    link.href = `http://localhost:8000/uploads/${filename}`;
    link.download = filename;
    link.click();
  }, [filename]);

  const isDark = theme === "dark";

  return (
    <div
      ref={dashboardRef}
      className={`space-y-5 transition-colors duration-300 ${isDark ? "" : "theme-light"}`}
    >
      {/* ── Dashboard Header ──────────────────────────────────────── */}
      <motion.div
        initial={{ opacity: 0, y: -10 }}
        animate={{ opacity: 1, y: 0 }}
        className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4
                   p-5 rounded-2xl border border-[#43483f] bg-[#1e201d] shadow-sm"
      >
        <div className="space-y-1">
          <h1 className="text-base font-semibold text-[#e3e3dd] tracking-tight">
            {config.header.title}
          </h1>
          {config.header.subtitle && (
            <p className="text-xs text-[#c3c8bc] max-w-xl leading-relaxed line-clamp-2">
              {config.header.subtitle}
            </p>
          )}
          <div className="flex items-center gap-3 mt-1.5">
            <span className="text-[10px] text-[#8d9287] flex items-center gap-1">
              <Clock size={10} />
              {config.header.date_generated
                ? new Date(config.header.date_generated).toLocaleString()
                : "Just now"}
            </span>
            <span className="text-[10px] text-[#8d9287]">
              Source: <span className="text-[#c3c8bc] font-mono">{config.header.data_source}</span>
            </span>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {/* Theme toggle */}
          <button
            onClick={() => setTheme(isDark ? "light" : "dark")}
            className="p-2 rounded-xl bg-[#1a1c19] border border-[#43483f] hover:border-[#9fbf8f]/50 transition cursor-pointer group"
            title={`Switch to ${isDark ? "light" : "dark"} mode`}
          >
            {isDark ? (
              <Sun size={14} className="text-[#e3c283] group-hover:rotate-180 transition-transform duration-500" />
            ) : (
              <Moon size={14} className="text-[#9fbf8f] group-hover:rotate-180 transition-transform duration-500" />
            )}
          </button>

          {/* Export toolbar */}
          <SwarmExportToolbar
            dashboardRef={dashboardRef}
            filename={filename}
            onExportCSV={handleExportCSV}
          />
        </div>
      </motion.div>

      {/* ── Filter Bar ────────────────────────────────────────────── */}
      <SwarmFilterBar config={config.filters} onApply={handleFilterApply} />

      {/* ── KPI Cards Row ─────────────────────────────────────────── */}
      {config.kpi_cards.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
          {config.kpi_cards.map((kpi, idx) => (
            <SwarmKPICard key={`kpi-${idx}`} metric={kpi} index={idx} />
          ))}
        </div>
      )}

      {/* ── Chart Grid ────────────────────────────────────────────── */}
      {config.charts.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {config.charts.map((chart, idx) => (
            <div
              key={chart.chart_id || `chart-${idx}`}
              className={chart.width >= 2 ? "md:col-span-2" : ""}
            >
              <SwarmChartWrapper chart={chart} theme={theme} index={idx} />
            </div>
          ))}
        </div>
      )}

      {/* ── Narrative Panel ───────────────────────────────────────── */}
      <SwarmNarrativePanel
        narrative={config.narrative_summary}
        insights={config.insights}
        onFollowUp={onFollowUp}
      />
    </div>
  );
}
