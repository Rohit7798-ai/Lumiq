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
  medium: "border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900/40 dark:text-zinc-300",
  low: "border-zinc-200 bg-zinc-50 text-zinc-550 dark:border-zinc-800 dark:bg-zinc-900/20 dark:text-zinc-400",
};

const CATEGORY_LABELS: Record<string, string> = {
  trend: "📈 Trend",
  anomaly: "⚠️ Anomaly",
  correlation: "🔗 Correlation",
  recommendation: "💡 Recommendation",
  general: "📋 Insight",
};

export default function SwarmNarrativePanel({ narrative, insights, onFollowUp }: SwarmNarrativePanelProps) {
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
      className="rounded-2xl border border-[#43483f] bg-[#1e201d] overflow-hidden shadow-sm animate-in fade-in"
    >
      {/* Header */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full flex items-center justify-between p-4 hover:bg-[#292a27]/50 transition cursor-pointer"
      >
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-[#1a1c19] text-[#9fbf8f] border border-[#43483f]">
            <Lightbulb size={13} />
          </div>
          <span className="text-xs font-semibold text-[#e3e3dd] uppercase tracking-wider">AI Insights Summary</span>
          <span className="text-[10px] font-bold text-[#9fbf8f] bg-[#1a1c19] px-2 py-0.5 rounded-full border border-[#43483f]">
            {insights.length} findings
          </span>
        </div>
        {isExpanded ? <ChevronUp size={14} className="text-[#8d9287]" /> : <ChevronDown size={14} className="text-[#8d9287]" />}
      </button>

      {isExpanded && (
        <div className="px-4 pb-4 space-y-4">
          {/* Narrative summary */}
          {narrative && (
            <div className="text-xs text-[#e3e3dd] leading-relaxed prose dark:prose-invert prose-xs max-w-none">
              <ReactMarkdown>{narrative}</ReactMarkdown>
            </div>
          )}

          {/* Key insights as bullets */}
          {insights.length > 0 && (
            <div className="space-y-2">
              <div className="text-[10px] font-semibold text-[#8d9287] uppercase tracking-wide">Key Findings</div>
              {insights.map((insight, idx) => (
                <motion.div
                  key={idx}
                  initial={{ opacity: 0, x: -10 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: idx * 0.05 }}
                  className="flex items-start gap-2 p-2.5 rounded-xl border border-[#43483f] bg-[#1a1c19] text-[#e3e3dd]"
                >
                  <span className="text-[10px] shrink-0 mt-0.5 font-medium text-[#9fbf8f]">
                    {CATEGORY_LABELS[insight.category] || CATEGORY_LABELS.general}
                  </span>
                  <p className="text-xs leading-relaxed text-[#c3c8bc]">{insight.text}</p>
                </motion.div>
              ))}
            </div>
          )}

          {/* Follow-up input */}
          <div className="pt-4 border-t border-[#43483f]">
            <div className="flex gap-2">
              <div className="relative flex-1">
                <MessageSquare size={12} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#8d9287]" />
                <input
                  type="text"
                  value={followUpInput}
                  onChange={(e) => setFollowUpInput(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleFollowUp()}
                  placeholder="Ask a follow-up question..."
                  className="w-full pl-8 pr-3 py-2 rounded-full bg-[#1a1c19] border border-[#43483f] text-xs text-[#e3e3dd]
                             placeholder-[#8d9287] focus:outline-none focus:border-[#9fbf8f]"
                />
              </div>
              <button
                onClick={handleFollowUp}
                disabled={!followUpInput.trim()}
                className="px-5 py-2 rounded-full bg-[#9fbf8f] text-[#1c3713] hover:bg-[#badba9] text-xs font-semibold disabled:opacity-50 disabled:cursor-not-allowed transition cursor-pointer shadow-sm"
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
