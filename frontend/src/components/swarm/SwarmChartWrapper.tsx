"use client";

import { useState, useCallback, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Maximize2, Minimize2, Download, AlertTriangle } from "lucide-react";
import type { ChartSpec } from "../../services/swarmApi";

interface SwarmChartWrapperProps {
  chart: ChartSpec;
  theme: "dark" | "light";
  index: number;
}

/**
 * Renders a Plotly chart from JSON config via an iframe sandbox.
 * Includes loading skeleton, error boundary, fullscreen expand, and PNG download.
 */
export default function SwarmChartWrapper({
  chart,
  theme,
  index,
}: SwarmChartWrapperProps) {
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hasError, setHasError] = useState(false);
  const [isLoaded, setIsLoaded] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement>(null);

  // Build the Plotly HTML for the iframe
  const plotlyHtml = useCallback(() => {
    const plotlyJson = (chart.plotly_json || {}) as any;
    const isDarkMode = theme === "dark";

    const layout = {
      ...(plotlyJson.layout || {}),
      template: isDarkMode ? "plotly_dark" : "plotly_white",
      paper_bgcolor: "rgba(0,0,0,0)",
      plot_bgcolor: "rgba(0,0,0,0)",
      font: {
        color: isDarkMode ? "#fafafa" : "#18181b",
        size: 11,
        family: "Geist Sans, Inter, -apple-system, sans-serif",
      },
      margin: {
        l: 50,
        r: 30,
        t: 40,
        b: 40,
        ...(plotlyJson.layout?.margin || {}),
      },
      autosize: true,
      title: {
        text: chart.title,
        font: { size: 12, weight: "bold" },
        ...(plotlyJson.layout?.title || {}),
      },
    };

    const data = plotlyJson.data || [];
    const config = { responsive: true, displayModeBar: false };

    return `<!DOCTYPE html>
<html><head>
<meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.0/plotly.min.js"></script>
<style>
  body, html { margin:0; padding:0; width:100%; height:100%; overflow:hidden; background:transparent; }
  #chart { width:100%; height:100%; }
</style>
</head><body>
<div id="chart"></div>
<script>
  try {
    Plotly.newPlot('chart', ${JSON.stringify(data)}, ${JSON.stringify(layout)}, ${JSON.stringify(config)});
    window.parent.postMessage({type:'plotly-loaded'}, '*');
  } catch(e) {
    window.parent.postMessage({type:'plotly-error', error: e.message}, '*');
  }
</script>
</body></html>`;
  }, [chart, theme]);

  // Handle download as PNG
  const handleDownload = useCallback(() => {
    if (!iframeRef.current?.contentWindow) return;
    try {
      const plotlyDiv =
        iframeRef.current.contentDocument?.getElementById("chart");
      if (plotlyDiv && (iframeRef.current.contentWindow as any).Plotly) {
        (iframeRef.current.contentWindow as any).Plotly.downloadImage(
          plotlyDiv,
          {
            format: "png",
            filename: chart.title.replace(/[^a-zA-Z0-9]/g, "_"),
            width: 1200,
            height: 600,
          },
        );
      }
    } catch {
      /* cross-origin restriction fallback */
    }
  }, [chart.title]);

  const chartContent = (
    <div
      className={`relative w-full ${isFullscreen ? "h-[80vh]" : "h-[320px]"} rounded-lg overflow-hidden`}
    >
      {/* Loading skeleton */}
      {!isLoaded && !hasError && (
        <div className="absolute inset-0 flex items-center justify-center bg-zinc-50/50 theme-dark:bg-zinc-900/30">
          <div className="flex flex-col items-center gap-3">
            <div className="w-8 h-8 border-2 border-blue-600 border-t-transparent rounded-full animate-spin theme-dark:border-blue-400" />
            <span className="text-xs text-zinc-500">Rendering chart...</span>
          </div>
        </div>
      )}

      {/* Error state */}
      {hasError && (
        <div className="absolute inset-0 flex items-center justify-center bg-red-500/5 rounded-lg">
          <div className="flex flex-col items-center gap-2 text-red-500 dark:text-red-400">
            <AlertTriangle size={24} />
            <span className="text-xs">Failed to render chart</span>
          </div>
        </div>
      )}

      {/* Chart iframe */}
      <iframe
        ref={iframeRef}
        srcDoc={plotlyHtml()}
        className="w-full h-full border-0 bg-transparent"
        sandbox="allow-scripts allow-same-origin"
        onLoad={() => setIsLoaded(true)}
        onError={() => setHasError(true)}
        title={chart.title}
      />
    </div>
  );

  return (
    <>
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: index * 0.1, duration: 0.5 }}
        className="relative group rounded-xl border border-zinc-200 bg-white theme-dark:border-zinc-800 theme-dark:bg-[#141416] 
                   hover:border-zinc-300 theme-dark:hover:border-zinc-700 transition-all duration-200 overflow-hidden shadow-sm"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 pt-3.5 pb-1">
          <h3 className="text-xs font-semibold text-zinc-900 theme-dark:text-white truncate max-w-[200px]">
            {chart.title}
          </h3>
          <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
            <button
              onClick={handleDownload}
              className="p-1.5 rounded-lg hover:bg-zinc-100 text-zinc-400 hover:text-zinc-900 theme-dark:hover:bg-zinc-800 theme-dark:text-zinc-500 theme-dark:hover:text-white transition cursor-pointer"
              title="Download PNG"
            >
              <Download size={12} />
            </button>
            <button
              onClick={() => setIsFullscreen(true)}
              className="p-1.5 rounded-lg hover:bg-zinc-100 text-zinc-400 hover:text-zinc-900 theme-dark:hover:bg-zinc-800 theme-dark:text-zinc-500 theme-dark:hover:text-white transition cursor-pointer"
              title="Fullscreen"
            >
              <Maximize2 size={12} />
            </button>
          </div>
        </div>

        {/* Chart */}
        {chartContent}

        {/* Insight annotation */}
        {chart.insight_annotation && (
          <div className="px-4 py-2.5 border-t border-zinc-100 theme-dark:border-zinc-850">
            <p className="text-[10px] text-zinc-500 dark:text-zinc-450 italic leading-relaxed">
              {chart.insight_annotation}
            </p>
          </div>
        )}
      </motion.div>

      {/* Fullscreen modal */}
      <AnimatePresence>
        {isFullscreen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 backdrop-blur-sm p-8"
            onClick={() => setIsFullscreen(false)}
          >
            <motion.div
              initial={{ scale: 0.95 }}
              animate={{ scale: 1 }}
              exit={{ scale: 0.95 }}
              className="w-full max-w-5xl bg-white rounded-xl border border-zinc-200 p-6 theme-dark:bg-zinc-950 theme-dark:border-zinc-800 shadow-xl"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-sm font-semibold text-zinc-900 theme-dark:text-white">
                  {chart.title}
                </h2>
                <button
                  onClick={() => setIsFullscreen(false)}
                  className="p-2 rounded-lg hover:bg-zinc-100 text-zinc-400 hover:text-zinc-900 theme-dark:hover:bg-zinc-800 theme-dark:text-zinc-500 theme-dark:hover:text-white transition cursor-pointer"
                >
                  <Minimize2 size={16} />
                </button>
              </div>
              {chartContent}
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
