"use client";

import { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import type { SwarmWSMessage } from "../../services/swarmApi";

interface AgentStep {
  id: string;
  name: string;
  emoji: string;
  status: "pending" | "running" | "done" | "error";
  message: string;
}

const AGENT_STEPS: AgentStep[] = [
  {
    id: "router",
    name: "Router Agent",
    emoji: "🧭",
    status: "pending",
    message: "Waiting...",
  },
  {
    id: "data_agent",
    name: "Data Agent",
    emoji: "🔧",
    status: "pending",
    message: "Waiting...",
  },
  {
    id: "analysis_agent",
    name: "Analysis Agent",
    emoji: "🔬",
    status: "pending",
    message: "Waiting...",
  },
  {
    id: "viz_agent",
    name: "Viz Agent",
    emoji: "📊",
    status: "pending",
    message: "Waiting...",
  },
  {
    id: "critic_agent",
    name: "Critic Agent",
    emoji: "🔍",
    status: "pending",
    message: "Waiting...",
  },
  {
    id: "dashboard_assembler",
    name: "Dashboard Builder",
    emoji: "📋",
    status: "pending",
    message: "Waiting...",
  },
];

interface SwarmAgentProgressProps {
  messages: SwarmWSMessage[];
  progress: number;
  status: "queued" | "running" | "completed" | "failed";
}

export default function SwarmAgentProgress({
  messages,
  progress,
  status,
}: SwarmAgentProgressProps) {
  const [steps, setSteps] = useState<AgentStep[]>(
    AGENT_STEPS.map((s) => ({ ...s })),
  );

  useEffect(() => {
    if (messages.length === 0) return;

    setSteps((prev) => {
      const updated = prev.map((s) => ({ ...s }));
      const latestMsg = messages[messages.length - 1];
      const agentId = latestMsg.agent;

      // Update status of steps based on latest message
      let foundActive = false;
      for (let i = 0; i < updated.length; i++) {
        if (updated[i].id === agentId || agentId.includes(updated[i].id)) {
          updated[i].status =
            latestMsg.status === "completed" || latestMsg.status === "failed"
              ? "done"
              : "running";
          updated[i].message = latestMsg.message;
          foundActive = true;

          // Mark all previous steps as done
          for (let j = 0; j < i; j++) {
            if (updated[j].status !== "done") {
              updated[j].status = "done";
            }
          }
        }
      }

      // Handle system messages (pipeline_completed, pipeline_failed)
      if (agentId === "system") {
        if (latestMsg.action === "pipeline_completed") {
          updated.forEach((s) => (s.status = "done"));
        } else if (latestMsg.action === "pipeline_failed") {
          updated.forEach((s) => {
            if (s.status === "running") s.status = "error";
          });
        }
      }

      return updated;
    });
  }, [messages]);

  // Reset when status goes to queued
  useEffect(() => {
    if (status === "queued") {
      setSteps(AGENT_STEPS.map((s) => ({ ...s })));
    }
  }, [status]);

  return (
    <div className="w-full">
      {/* Progress bar */}
      <div className="relative h-2 bg-zinc-150 theme-dark:bg-zinc-800 rounded-full overflow-hidden mb-6">
        <motion.div
          className="absolute inset-y-0 left-0 rounded-full"
          style={{
            backgroundColor:
              status === "failed"
                ? "#ef4444"
                : status === "running"
                  ? "#2563eb" // Signature accent for running
                  : "#18181b", // Monochrome generic completed fill
          }}
          initial={{ width: "0%" }}
          animate={{ width: `${progress}%` }}
          transition={{ duration: 0.5, ease: "easeOut" }}
        />
        {status === "running" && (
          <motion.div
            className="absolute inset-y-0 w-20 rounded-full bg-gradient-to-r from-transparent via-white/20 to-transparent"
            animate={{ x: ["-100%", "500%"] }}
            transition={{ duration: 2, repeat: Infinity, ease: "linear" }}
          />
        )}
      </div>

      {/* Agent steps */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        {steps.map((step, idx) => (
          <motion.div
            key={step.id}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: idx * 0.05 }}
            className={`relative p-3 rounded-lg border transition-all duration-205 ${
              step.status === "running"
                ? "bg-blue-50/50 border-blue-500/30 theme-dark:bg-blue-950/10 theme-dark:border-blue-900/30"
                : step.status === "done"
                  ? "bg-zinc-50/50 border-zinc-200 theme-dark:bg-zinc-900/50 theme-dark:border-zinc-800"
                  : step.status === "error"
                    ? "bg-red-50/50 border-red-500/20 theme-dark:bg-red-950/10 theme-dark:border-red-900/30"
                    : "bg-white border-zinc-200 theme-dark:bg-[#141416] theme-dark:border-zinc-850"
            }`}
          >
            {/* Agent avatar & name */}
            <div className="flex items-center gap-2 mb-2">
              <span className="text-base" role="img" aria-label={step.name}>
                {step.emoji}
              </span>
              <span className="text-[10px] font-bold text-zinc-700 theme-dark:text-zinc-300 uppercase tracking-wider truncate">
                {step.name}
              </span>
            </div>

            {/* Status indicator */}
            <div className="flex items-center gap-1.5">
              {step.status === "running" ? (
                <motion.div
                  className="w-1.5 h-1.5 rounded-full bg-blue-600 theme-dark:bg-blue-400"
                  animate={{ scale: [1, 1.3, 1], opacity: [1, 0.6, 1] }}
                  transition={{ duration: 1, repeat: Infinity }}
                />
              ) : step.status === "done" ? (
                <div className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              ) : step.status === "error" ? (
                <div className="w-1.5 h-1.5 rounded-full bg-red-500" />
              ) : (
                <div className="w-1.5 h-1.5 rounded-full bg-zinc-300 theme-dark:bg-zinc-700" />
              )}
              <span className="text-[10px] text-zinc-500 theme-dark:text-zinc-500 truncate">
                {step.status === "pending"
                  ? "Pending"
                  : step.message.slice(0, 40)}
              </span>
            </div>

            {/* Typing indicator for running agent */}
            <AnimatePresence>
              {step.status === "running" && (
                <motion.div
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  className="absolute -bottom-1 left-1/2 -translate-x-1/2 flex gap-0.5"
                >
                  {[0, 1, 2].map((i) => (
                    <motion.div
                      key={i}
                      className="w-1 h-1 rounded-full bg-blue-600 theme-dark:bg-blue-400"
                      animate={{ y: [0, -4, 0] }}
                      transition={{
                        duration: 0.6,
                        repeat: Infinity,
                        delay: i * 0.15,
                      }}
                    />
                  ))}
                </motion.div>
              )}
            </AnimatePresence>
          </motion.div>
        ))}
      </div>

      {/* Latest message */}
      {messages.length > 0 && (
        <motion.div
          key={messages[messages.length - 1].message}
          initial={{ opacity: 0, y: 5 }}
          animate={{ opacity: 1, y: 0 }}
          className="mt-4 text-xs text-zinc-650 theme-dark:text-zinc-400 flex items-center gap-2"
        >
          <div className="w-1.5 h-1.5 rounded-full bg-blue-600 theme-dark:bg-blue-400 animate-pulse" />
          {messages[messages.length - 1].message}
        </motion.div>
      )}
    </div>
  );
}
