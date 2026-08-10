"use client";

import React, { useRef, useEffect, useState } from "react";
import ReactECharts from "echarts-for-react";
import {
  Maximize2,
  Minimize2,
  Download,
  RefreshCw,
  ZoomIn,
  Move,
  Info,
} from "lucide-react";
import { jsPDF } from "jspdf";

interface InteractiveChartProps {
  option: any;
  title?: string;
  onRefresh?: () => void;
}

const InteractiveChart: React.FC<InteractiveChartProps> = ({
  option,
  title,
  onRefresh,
}) => {
  const chartRef = useRef<any>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  // Enhance option with responsive and premium features
  const enhancedOption = {
    color: [
      "#3b82f6", // blue
      "#f59e0b", // amber
      "#10b981", // emerald
      "#8b5cf6", // purple
      "#ef4444", // red
      "#ec4899", // pink
      "#06b6d4", // cyan
      "#14b8a6", // teal
    ],
    ...option,
    backgroundColor: "transparent",
    textStyle: {
      fontFamily: "Inter, system-ui, sans-serif",
    },
    animationDuration: 1500,
    animationEasing: "cubicOut",
    aria: {
      enabled: true,
      decal: {
        show: false,
      },
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(24, 24, 27, 0.95)",
      borderColor: "#27272a",
      borderWidth: 1,
      padding: [12, 16],
      textStyle: {
        color: "#fafafa",
        fontSize: 13,
        fontWeight: 500,
      },
      backdropFilter: "blur(10px)",
      shadowBlur: 20,
      shadowColor: "rgba(0, 0, 0, 0.3)",
      axisPointer: {
        type: "cross",
        label: {
          backgroundColor: "#18181b",
          textStyle: { color: "#fafafa" },
        },
        lineStyle: {
          color: "#71717a",
          width: 1.5,
          type: "dashed",
        },
      },
      ...option.tooltip,
    },
    legend: {
      textStyle: { color: "#71717a", fontSize: 12 },
      bottom: 0,
      type: "scroll",
      itemWidth: 12,
      itemHeight: 12,
      itemGap: 20,
      ...option.legend,
    },
    toolbox: {
      show: false,
    },
    grid: {
      left: "3%",
      right: "4%",
      bottom: "12%",
      top: "12%",
      containLabel: true,
      ...option.grid,
    },
    ...(option.xAxis
      ? {
          xAxis: (Array.isArray(option.xAxis)
            ? option.xAxis
            : [option.xAxis]
          ).map((x: any) => ({
            ...x,
            axisLine: { lineStyle: { color: "#71717a" }, ...x.axisLine },
            axisLabel: {
              color: "#71717a",
              fontSize: 11,
              margin: 12,
              ...x.axisLabel,
            },
            splitLine: { show: false, ...x.splitLine },
          })),
        }
      : {}),
    ...(option.yAxis
      ? {
          yAxis: (Array.isArray(option.yAxis)
            ? option.yAxis
            : [option.yAxis]
          ).map((y: any) => ({
            ...y,
            axisLine: { show: false, ...y.axisLine },
            axisLabel: {
              color: "#71717a",
              fontSize: 11,
              margin: 12,
              ...y.axisLabel,
            },
            splitLine: {
              lineStyle: { color: "rgba(113, 113, 122, 0.15)", type: "dashed" },
              ...y.splitLine,
            },
          })),
        }
      : {}),
    // Sanitize and style series
    series: option.series?.map((s: any) => {
      const sanitizedSeries = { ...s };

      if (
        sanitizedSeries.xAxisIndex > 0 &&
        (!option.xAxis ||
          !Array.isArray(option.xAxis) ||
          option.xAxis.length <= sanitizedSeries.xAxisIndex)
      ) {
        sanitizedSeries.xAxisIndex = 0;
      }
      if (
        sanitizedSeries.yAxisIndex > 0 &&
        (!option.yAxis ||
          !Array.isArray(option.yAxis) ||
          option.yAxis.length <= sanitizedSeries.yAxisIndex)
      ) {
        sanitizedSeries.yAxisIndex = 0;
      }

      if (sanitizedSeries.type === "histogram") {
        sanitizedSeries.type = "bar";
      }

      let itemStyle = { ...sanitizedSeries.itemStyle };
      if (sanitizedSeries.type === "bar") {
        itemStyle = {
          borderRadius: [4, 4, 0, 0],
          ...itemStyle,
        };
      }

      return {
        ...sanitizedSeries,
        itemStyle,
        smooth: sanitizedSeries.type === "line" ? true : sanitizedSeries.smooth,
        symbolSize: 8,
        showSymbol: false,
        lineStyle: {
          width: 3,
          ...s.lineStyle,
        },
        emphasis: {
          focus: "series",
          itemStyle: {
            shadowBlur: 10,
            shadowOffsetX: 0,
            shadowColor: "rgba(0, 0, 0, 0.5)",
          },
        },
      };
    }),
    dataZoom: option.dataZoom?.map((dz: any) => {
      const sanitizedDz = { ...dz };
      if (Array.isArray(sanitizedDz.xAxisIndex)) {
        sanitizedDz.xAxisIndex = sanitizedDz.xAxisIndex.filter(
          (idx: number) =>
            idx === 0 ||
            (Array.isArray(option.xAxis) && idx < option.xAxis.length),
        );
        if (sanitizedDz.xAxisIndex.length === 0) sanitizedDz.xAxisIndex = 0;
      } else if (
        sanitizedDz.xAxisIndex > 0 &&
        (!option.xAxis ||
          !Array.isArray(option.xAxis) ||
          option.xAxis.length <= sanitizedDz.xAxisIndex)
      ) {
        sanitizedDz.xAxisIndex = 0;
      }

      if (Array.isArray(sanitizedDz.yAxisIndex)) {
        sanitizedDz.yAxisIndex = sanitizedDz.yAxisIndex.filter(
          (idx: number) =>
            idx === 0 ||
            (Array.isArray(option.yAxis) && idx < option.yAxis.length),
        );
        if (sanitizedDz.yAxisIndex.length === 0)
          sanitizedDz.yAxisIndex = "none";
      } else if (
        sanitizedDz.yAxisIndex > 0 &&
        (!option.yAxis ||
          !Array.isArray(option.yAxis) ||
          option.yAxis.length <= sanitizedDz.yAxisIndex)
      ) {
        sanitizedDz.yAxisIndex = "none";
      }
      return sanitizedDz;
    }),
  };

  useEffect(() => {
    if (process.env.NODE_ENV === "development") {
      console.log("ECharts Option:", option);
    }
  }, [option]);

  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      containerRef.current?.requestFullscreen().catch((err) => {
        console.error(
          `Error attempting to enable full-screen mode: ${err.message}`,
        );
      });
      setIsFullscreen(true);
    } else {
      document.exitFullscreen();
      setIsFullscreen(false);
    }
  };

  useEffect(() => {
    const handleFullscreenChange = () => {
      const isFull = !!document.fullscreenElement;
      setIsFullscreen(isFull);
      setTimeout(() => {
        chartRef.current?.getEchartsInstance().resize();
      }, 200);
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    return () =>
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
  }, []);

  const downloadFormats = ["png", "jpg", "svg", "pdf"];

  const handleDownload = (format: string) => {
    const echartsInstance = chartRef.current?.getEchartsInstance();
    if (!echartsInstance) return;

    if (format === "pdf") {
      const imgData = echartsInstance.getDataURL({
        type: "png",
        pixelRatio: 3,
        backgroundColor: isFullscreen ? "#09090b" : "#ffffff",
      });
      const pdf = new jsPDF({
        orientation: "landscape",
        unit: "px",
        format: [
          echartsInstance.getWidth() * 2,
          echartsInstance.getHeight() * 2,
        ],
      });
      pdf.addImage(
        imgData,
        "PNG",
        0,
        0,
        echartsInstance.getWidth() * 2,
        echartsInstance.getHeight() * 2,
      );
      pdf.save(`${title || "chart"}.pdf`);
    } else {
      const url = echartsInstance.getDataURL({
        type: format,
        pixelRatio: 3,
        backgroundColor: isFullscreen ? "#09090b" : "#ffffff",
      });

      const link = document.createElement("a");
      link.href = url;
      link.download = `${title || "chart"}.${format}`;
      link.click();
    }
  };

  const handleZoom = (type: "in" | "out" | "reset") => {
    const instance = chartRef.current?.getEchartsInstance();
    if (!instance) return;

    if (type === "reset") {
      instance.dispatchAction({ type: "restore" });
    }
  };

  return (
    <div
      ref={containerRef}
      className={`relative group bg-white border border-zinc-200 shadow-sm rounded-xl overflow-hidden transition-all duration-200 ${
        isFullscreen ? "w-full h-full p-10 bg-zinc-950 text-white" : "p-5"
      } theme-dark:bg-[#141416] theme-dark:border-zinc-800`}
    >
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="w-1 h-5 bg-blue-600 theme-dark:bg-blue-400 rounded-full"></div>
          <h4 className="text-sm font-semibold text-zinc-900 theme-dark:text-zinc-100 tracking-tight">
            {title || option.title?.text || "Data Visualization"}
          </h4>
        </div>

        <div className="flex items-center gap-1.5 opacity-0 group-hover:opacity-100 transition-all duration-200 transform translate-y-1 group-hover:translate-y-0">
          {onRefresh && (
            <button
              onClick={onRefresh}
              className="p-2 text-zinc-400 hover:text-zinc-900 hover:bg-zinc-100 dark:hover:text-white dark:hover:bg-zinc-800 rounded-lg transition-all active:scale-95 cursor-pointer"
              title="Refresh Data"
            >
              <RefreshCw size={14} />
            </button>
          )}

          <button
            onClick={() => handleZoom("reset")}
            className="p-2 text-zinc-400 hover:text-zinc-900 hover:bg-zinc-100 dark:hover:text-white dark:hover:bg-zinc-800 rounded-lg transition-all active:scale-95 cursor-pointer"
            title="Reset View"
          >
            <RefreshCw size={14} className="rotate-45" />
          </button>

          <div className="relative group/dropdown">
            <button className="p-2 text-zinc-400 hover:text-zinc-900 hover:bg-zinc-100 dark:hover:text-white dark:hover:bg-zinc-800 rounded-lg transition-all active:scale-95 cursor-pointer">
              <Download size={14} />
            </button>
            <div className="absolute right-0 top-full mt-2 hidden group-hover/dropdown:block bg-white border border-zinc-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 rounded-lg shadow-md z-20 py-2 min-w-[120px] animate-in fade-in slide-in-from-top-1">
              <div className="px-3 py-1 text-[9px] font-bold text-zinc-400 uppercase tracking-widest border-b border-zinc-100 theme-dark:border-zinc-800 mb-1">
                Export As
              </div>
              {downloadFormats.map((format) => (
                <button
                  key={format}
                  onClick={() => handleDownload(format)}
                  className="w-full text-left px-4 py-2 text-xs text-zinc-650 hover:bg-zinc-50 hover:text-zinc-900 theme-dark:text-zinc-400 theme-dark:hover:bg-zinc-800 theme-dark:hover:text-white transition-colors uppercase font-bold"
                >
                  {format}
                </button>
              ))}
            </div>
          </div>

          <button
            onClick={toggleFullscreen}
            className="p-2 text-zinc-400 hover:text-zinc-900 hover:bg-zinc-100 dark:hover:text-white dark:hover:bg-zinc-800 rounded-lg transition-all active:scale-95 cursor-pointer"
            title="Full Screen"
          >
            {isFullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
        </div>
      </div>

      <div
        className={`${isFullscreen ? "h-[calc(100vh-160px)]" : "h-[380px]"} w-full transition-all duration-300`}
      >
        <ReactECharts
          ref={chartRef}
          option={enhancedOption}
          theme="dark"
          style={{ height: "105%", width: "100%" }}
          opts={{ renderer: "canvas" }}
          notMerge={true}
          lazyUpdate={true}
        />
      </div>

      <div className="mt-5 pt-4 border-t border-zinc-150 theme-dark:border-zinc-800 flex flex-wrap gap-4 items-center justify-between">
        <div className="flex gap-4 items-center">
          <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-550 theme-dark:text-zinc-400 bg-zinc-50 border border-zinc-200/80 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 px-2.5 py-1 rounded">
            <ZoomIn size={12} className="text-zinc-500" /> Scroll to Zoom
          </span>
          <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-550 theme-dark:text-zinc-400 bg-zinc-50 border border-zinc-200/80 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 px-2.5 py-1 rounded">
            <Move size={12} className="text-zinc-500" /> Drag to Pan
          </span>
        </div>
        <div className="flex items-center gap-1 text-[10px] text-zinc-400 theme-dark:text-zinc-500 italic">
          <Info size={11} /> Interactive High-Resolution Render
        </div>
      </div>
    </div>
  );
};

export default InteractiveChart;
