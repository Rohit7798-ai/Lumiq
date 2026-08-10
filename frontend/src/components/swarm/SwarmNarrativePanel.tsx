"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import ReactMarkdown from "react-markdown";
import { Lightbulb, ChevronDown, ChevronUp, MessageSquare } from "lucide-react";
import type { InsightItem } from "../../services/swarmApi";

interface SwarmNarrativePanelProps {
  narrative: string;
  insights: InsightItem[];
  onFollowUp: (question: string) => void;
}

const IMPORTANCE_COLORS: Record<string, string> = {
  high: "border-amber-200 bg-amber-50/50 text-amber-800 dark:border-amber-800/40 dark:bg-amber-950/10 dark:text-amber-300",
  medium:
    "border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900/40 dark:text-zinc-300",
  low: "border-zinc-200 bg-zinc-50 text-zinc-550 dark:border-zinc-800 dark:bg-zinc-900/20 dark:text-zinc-400",
};

const CATEGORY_LABELS: Record<string, string> = {
  trend: "📈 Trend",
  anomaly: "⚠️ Anomaly",
  correlation: "🔗 Correlation",
  recommendation: "💡 Recommendation",
  general: "📋 Insight",
};

export default function SwarmNarrativePanel({
  narrative,
  insights,
  onFollowUp,
}: SwarmNarrativePanelProps) {
  const [isExpanded, setIsExpanded] = useState(true);
  const [followUpInput, setFollowUpInput] = useState("");

  const handleFollowUp = () => {
    if (followUpInput.trim()) {
      onFollowUp(followUpInput.trim());
      setFollowUpInput("");
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="rounded-xl border border-zinc-200 bg-white theme-dark:border-zinc-800 theme-dark:bg-[#141416] overflow-hidden shadow-sm animate-in fade-in"
    >
      {/* Header */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full flex items-center justify-between p-4 hover:bg-zinc-50 theme-dark:hover:bg-zinc-900/35 transition cursor-pointer"
      >
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded bg-zinc-100 theme-dark:bg-zinc-800 text-zinc-500 theme-dark:text-zinc-450 border border-zinc-200 theme-dark:border-zinc-700">
            <Lightbulb size={13} />
          </div>
          <span className="text-xs font-semibold text-zinc-900 theme-dark:text-white uppercase tracking-wider">
            AI Insights Summary
          </span>
          <span className="text-[10px] font-bold text-zinc-500 bg-zinc-100 theme-dark:bg-zinc-850 px-2 py-0.5 rounded-full">
            {insights.length} findings
          </span>
        </div>
        {isExpanded ? (
          <ChevronUp size={14} className="text-zinc-400" />
        ) : (
          <ChevronDown size={14} className="text-zinc-400" />
        )}
      </button>

      {isExpanded && (
        <div className="px-4 pb-4 space-y-4">
          {/* Narrative summary */}
          {narrative && (
            <div className="text-xs text-zinc-700 theme-dark:text-zinc-300 leading-relaxed prose dark:prose-invert prose-xs max-w-none">
              <ReactMarkdown>{narrative}</ReactMarkdown>
            </div>
          )}

          {/* Key insights as bullets */}
          {insights.length > 0 && (
            <div className="space-y-2">
              <div className="text-[10px] font-semibold text-zinc-500 uppercase tracking-wide">
                Key Findings
              </div>
              {insights.map((insight, idx) => (
                <motion.div
                  key={idx}
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: idx * 0.05 }}
                  className={`flex items-start gap-2 p-2.5 rounded border ${IMPORTANCE_COLORS[insight.importance] || IMPORTANCE_COLORS.medium}`}
                >
                  <span className="text-[10px] shrink-0 mt-0.5 font-medium">
                    {CATEGORY_LABELS[insight.category] ||
                      CATEGORY_LABELS.general}
                  </span>
                  <p className="text-xs leading-relaxed">{insight.text}</p>
                </motion.div>
              ))}
            </div>
          )}

          {/* Follow-up input */}
          <div className="pt-4 border-t border-zinc-200 theme-dark:border-zinc-800">
            <div className="flex gap-2">
              <div className="relative flex-1">
                <MessageSquare
                  size={12}
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
                />
                <input
                  type="text"
                  value={followUpInput}
                  onChange={(e) => setFollowUpInput(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleFollowUp()}
                  placeholder="Ask a follow-up question..."
                  className="w-full pl-8 pr-3 py-2 rounded-lg bg-white border border-zinc-200 text-xs text-zinc-900
                             placeholder-zinc-400 focus:outline-none focus:ring-2 focus:ring-blue-600/25 dark:focus:ring-blue-400/25 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:text-white"
                />
              </div>
              <button
                onClick={handleFollowUp}
                disabled={!followUpInput.trim()}
                className="px-4 py-2 rounded-lg bg-blue-600 text-white hover:bg-blue-700 dark:bg-blue-500 dark:hover:bg-blue-600 text-[10px] font-semibold disabled:opacity-50 disabled:cursor-not-allowed transition cursor-pointer shadow-sm"
              >
                Ask
              </button>
            </div>
          </div>
        </div>
      )}
    </motion.div>
  );
}
