"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import { Calendar, Filter, Search, RotateCcw, Check } from "lucide-react";
import type { FilterConfig } from "../../services/swarmApi";

interface ActiveFilters {
  dateRange: string;
  categories: string[];
  searchTerm: string;
}

interface SwarmFilterBarProps {
  config: FilterConfig;
  onApply: (filters: ActiveFilters) => void;
}

const DATE_PRESET_LABELS: Record<string, string> = {
  "7d": "Last 7 Days",
  "30d": "Last 30 Days",
  "3mo": "Last 3 Months",
  "1yr": "Last Year",
  custom: "Custom",
};

export default function SwarmFilterBar({
  config,
  onApply,
}: SwarmFilterBarProps) {
  const [dateRange, setDateRange] = useState("30d");
  const [selectedCategories, setSelectedCategories] = useState<string[]>([
    "All",
  ]);
  const [searchTerm, setSearchTerm] = useState("");
  const [isExpanded, setIsExpanded] = useState(false);

  const handleCategoryToggle = (cat: string) => {
    if (cat === "All") {
      setSelectedCategories(["All"]);
      return;
    }
    setSelectedCategories((prev) => {
      const withoutAll = prev.filter((c) => c !== "All");
      if (withoutAll.includes(cat)) {
        const next = withoutAll.filter((c) => c !== cat);
        return next.length === 0 ? ["All"] : next;
      }
      return [...withoutAll, cat];
    });
  };

  const handleApply = () => {
    onApply({ dateRange, categories: selectedCategories, searchTerm });
  };

  const handleReset = () => {
    setDateRange("30d");
    setSelectedCategories(["All"]);
    setSearchTerm("");
    onApply({ dateRange: "30d", categories: ["All"], searchTerm: "" });
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      className="rounded-xl border border-zinc-200 bg-white theme-dark:border-zinc-800 theme-dark:bg-[#141416] p-4 shadow-sm"
    >
      {/* Compact bar */}
      <div className="flex flex-wrap items-center gap-3">
        {/* Date range presets */}
        <div className="flex items-center gap-1 bg-zinc-100 theme-dark:bg-zinc-900 rounded-lg p-0.5 border border-zinc-200 theme-dark:border-zinc-800">
          <Calendar size={12} className="text-zinc-400 ml-2" />
          {(config.date_presets || ["7d", "30d", "3mo", "1yr"]).map(
            (preset) => (
              <button
                key={preset}
                onClick={() => setDateRange(preset)}
                className={`px-2.5 py-1 rounded-md text-[10px] font-bold transition-all cursor-pointer ${
                  dateRange === preset
                    ? "bg-white text-zinc-900 border border-zinc-250 shadow-sm theme-dark:bg-zinc-800 theme-dark:text-white theme-dark:border-zinc-700"
                    : "text-zinc-500 hover:text-zinc-900 theme-dark:text-zinc-400 theme-dark:hover:text-white"
                }`}
              >
                {DATE_PRESET_LABELS[preset] || preset}
              </button>
            ),
          )}
        </div>

        {/* Search */}
        <div className="relative flex-1 min-w-[140px] max-w-[240px]">
          <Search
            size={12}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
          />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search data..."
            className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-white border border-zinc-200 text-xs text-zinc-900
                       placeholder-zinc-400 focus:outline-none focus:ring-2 focus:ring-blue-600/25 dark:focus:ring-blue-400/25 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-white transition"
          />
        </div>

        {/* Category toggle */}
        {config.category_options.length > 1 && (
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-zinc-200
                       text-[10px] font-bold text-zinc-500 hover:text-zinc-900 hover:bg-zinc-50 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-zinc-450 theme-dark:hover:text-white transition cursor-pointer"
          >
            <Filter size={10} />
            Filters
            {selectedCategories[0] !== "All" && (
              <span className="w-4 h-4 rounded-full bg-blue-600 text-[8px] text-white flex items-center justify-center font-bold theme-dark:bg-blue-500">
                {selectedCategories.length}
              </span>
            )}
          </button>
        )}

        {/* Apply / Reset */}
        <div className="flex items-center gap-2 ml-auto">
          <button
            onClick={handleReset}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-[10px] font-bold text-zinc-500
                       hover:text-zinc-900 hover:bg-zinc-50 theme-dark:text-zinc-400 theme-dark:hover:text-white theme-dark:hover:bg-zinc-800 transition cursor-pointer"
          >
            <RotateCcw size={10} />
            Reset
          </button>
          <button
            onClick={handleApply}
            className="flex items-center gap-1 px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white dark:bg-blue-500 dark:hover:bg-blue-650
                       text-[10px] font-bold transition cursor-pointer shadow-sm"
          >
            <Check size={10} />
            Apply
          </button>
        </div>
      </div>

      {/* Expanded category selection */}
      {isExpanded && config.category_options.length > 1 && (
        <motion.div
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: "auto", opacity: 1 }}
          exit={{ height: 0, opacity: 0 }}
          className="mt-3 pt-3 border-t border-zinc-200 theme-dark:border-zinc-800"
        >
          <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wide mb-2">
            Categories
          </div>
          <div className="flex flex-wrap gap-2">
            {config.category_options.map((cat) => (
              <button
                key={cat}
                onClick={() => handleCategoryToggle(cat)}
                className={`px-2.5 py-1 rounded-lg text-[10px] font-semibold transition-all cursor-pointer ${
                  selectedCategories.includes(cat)
                    ? "bg-blue-500/10 text-blue-600 border border-blue-500/20 theme-dark:text-blue-450"
                    : "text-zinc-500 bg-zinc-50 border border-zinc-200 hover:bg-zinc-100 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800"
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          {config.region_options.length > 1 && (
            <>
              <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wide mt-3 mb-2">
                Regions
              </div>
              <div className="flex flex-wrap gap-2">
                {config.region_options.map((region) => (
                  <button
                    key={region}
                    className="px-2.5 py-1 rounded-lg text-[10px] font-semibold text-zinc-550 bg-zinc-50 
                               border border-zinc-200 hover:bg-zinc-100 transition cursor-pointer theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800"
                  >
                    {region}
                  </button>
                ))}
              </div>
            </>
          )}
        </motion.div>
      )}
    </motion.div>
  );
}
