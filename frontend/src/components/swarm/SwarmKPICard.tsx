"use client";

import { useMemo } from "react";
import { motion } from "framer-motion";
import type { KPIMetric } from "../../services/swarmApi";

interface SwarmKPICardProps {
  metric: KPIMetric;
  index: number;
}

/** Tiny SVG sparkline rendered inline — no external charting lib needed. */
function Sparkline({ data, color }: { data: number[]; color: string }) {
  if (!data || data.length < 2) return null;

  const width = 80;
  const height = 24;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;

  const points = data
    .map((v, i) => {
      const x = (i / (data.length - 1)) * width;
      const y = height - ((v - min) / range) * height;
      return `${x},${y}`;
    })
    .join(" ");

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="opacity-75"
    >
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points}
      />
    </svg>
  );
}

function formatValue(value: number | string, format: string): string {
  if (typeof value === "string") return value;
  if (format === "currency") {
    if (value >= 1_000_000) return `$${(value / 1_000_000).toFixed(1)}M`;
    if (value >= 1_000) return `$${(value / 1_000).toFixed(1)}K`;
    return `$${value.toFixed(2)}`;
  }
  if (format === "percent") return `${value.toFixed(1)}%`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return typeof value === "number" ? value.toLocaleString() : String(value);
}

export default function SwarmKPICard({ metric, index }: SwarmKPICardProps) {
  const trendColor =
    metric.trend === "up"
      ? "#10b981"
      : metric.trend === "down"
        ? "#ef4444"
        : "#71717a";
  const trendArrow =
    metric.trend === "up" ? "▲" : metric.trend === "down" ? "▼" : "—";
  const sparklineColor =
    metric.trend === "up"
      ? "#10b981"
      : metric.trend === "down"
        ? "#ef4444"
        : "#71717a";

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.08, duration: 0.4 }}
      className="group relative p-5 rounded-xl border border-zinc-200 bg-white theme-dark:bg-[#141416] theme-dark:border-zinc-800 shadow-sm hover:border-zinc-300 theme-dark:hover:border-zinc-700 transition-all duration-200 overflow-hidden"
    >
      {/* Label */}
      <div className="text-xs font-medium uppercase tracking-wide text-zinc-550 theme-dark:text-zinc-400 mb-2 truncate">
        {metric.label}
      </div>

      {/* Value + Sparkline */}
      <div className="flex items-end justify-between gap-3">
        <div className="text-2xl font-mono font-semibold text-zinc-900 theme-dark:text-white tracking-tight">
          {formatValue(metric.value, metric.format)}
        </div>
        <Sparkline data={metric.sparkline_data} color={sparklineColor} />
      </div>

      {/* Trend + Comparison */}
      <div className="flex items-center gap-2 mt-3.5">
        {metric.change_pct != null && (
          <span
            className="text-[10px] font-mono font-semibold flex items-center gap-0.5 px-1.5 py-0.5 rounded"
            style={{
              color: trendColor,
              backgroundColor: `${trendColor}10`,
            }}
          >
            {trendArrow} {Math.abs(metric.change_pct).toFixed(1)}%
          </span>
        )}
        {metric.comparison && (
          <span className="text-[10px] text-zinc-500 theme-dark:text-zinc-500 font-medium">
            {metric.comparison}
          </span>
        )}
      </div>
    </motion.div>
  );
}
