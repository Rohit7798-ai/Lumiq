"use client";

import { useCallback, useRef } from "react";
import { motion } from "framer-motion";
import { Download, FileText, Image, Share2, Table } from "lucide-react";

interface SwarmExportToolbarProps {
  dashboardRef: React.RefObject<HTMLDivElement | null>;
  filename: string;
  onExportCSV: () => void;
}

export default function SwarmExportToolbar({
  dashboardRef,
  filename,
  onExportCSV,
}: SwarmExportToolbarProps) {
  const isExporting = useRef(false);

  const getCanvasBgColor = () => {
    if (typeof document !== "undefined") {
      return document.documentElement.classList.contains("theme-dark")
        ? "#09090b"
        : "#fafafa";
    }
    return "#fafafa";
  };

  const handleExportPNG = useCallback(async () => {
    if (isExporting.current || !dashboardRef.current) return;
    isExporting.current = true;

    try {
      const { default: html2canvas } = await import("html2canvas-pro");
      const canvas = await html2canvas(dashboardRef.current, {
        backgroundColor: getCanvasBgColor(),
        scale: 2,
        useCORS: true,
        logging: false,
      });

      const link = document.createElement("a");
      link.download = `${filename.replace(/\.[^.]+$/, "")}_dashboard.png`;
      link.href = canvas.toDataURL("image/png");
      link.click();
    } catch (err) {
      console.error("PNG export failed:", err);
    } finally {
      isExporting.current = false;
    }
  }, [dashboardRef, filename]);

  const handleExportPDF = useCallback(async () => {
    if (isExporting.current || !dashboardRef.current) return;
    isExporting.current = true;

    try {
      const { default: html2canvas } = await import("html2canvas-pro");
      const { default: jsPDF } = await import("jspdf");

      const canvas = await html2canvas(dashboardRef.current, {
        backgroundColor: getCanvasBgColor(),
        scale: 2,
        useCORS: true,
        logging: false,
      });

      const imgData = canvas.toDataURL("image/png");
      const imgWidth = canvas.width;
      const imgHeight = canvas.height;

      // A4 landscape
      const pdf = new jsPDF("l", "mm", "a4");
      const pageWidth = pdf.internal.pageSize.getWidth();
      const pageHeight = pdf.internal.pageSize.getHeight();
      const ratio = Math.min(pageWidth / imgWidth, pageHeight / imgHeight);

      pdf.addImage(imgData, "PNG", 0, 0, imgWidth * ratio, imgHeight * ratio);
      pdf.save(`${filename.replace(/\.[^.]+$/, "")}_dashboard.pdf`);
    } catch (err) {
      console.error("PDF export failed:", err);
    } finally {
      isExporting.current = false;
    }
  }, [dashboardRef, filename]);

  const handleShareLink = useCallback(() => {
    const url = window.location.href;
    navigator.clipboard.writeText(url).then(() => {
      alert("Dashboard link copied to clipboard!");
    });
  }, []);

  const buttons = [
    { icon: Image, label: "PNG", onClick: handleExportPNG },
    { icon: FileText, label: "PDF", onClick: handleExportPDF },
    { icon: Table, label: "CSV", onClick: onExportCSV },
    { icon: Share2, label: "Share", onClick: handleShareLink },
  ];

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      className="flex items-center gap-2"
    >
      {buttons.map(({ icon: Icon, label, onClick }) => (
        <button
          key={label}
          onClick={onClick}
          className="group flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white border border-zinc-200
                     hover:bg-zinc-50 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 theme-dark:hover:bg-zinc-800 transition-all cursor-pointer shadow-sm"
          title={`Export as ${label}`}
        >
          <Icon
            size={12}
            className="text-zinc-500 theme-dark:text-zinc-400 transition-transform group-hover:scale-105"
          />
          <span className="text-[10px] font-bold text-zinc-550 group-hover:text-zinc-900 theme-dark:text-zinc-400 theme-dark:group-hover:text-white transition">
            {label}
          </span>
        </button>
      ))}
    </motion.div>
  );
}
