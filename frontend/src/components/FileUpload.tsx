"use client";

import { useState, DragEvent, ChangeEvent } from "react";
import { uploadCSV } from "../services/api";
import { AlertCircle, FileSpreadsheet, Database, CheckCircle2, UploadCloud, ArrowRight, Loader2 } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";

interface FileUploadProps {
    onUploadSuccess: (filename: string, previewData: any) => void;
}

export default function FileUpload({ onUploadSuccess }: FileUploadProps) {
    const [isUploading, setIsUploading] = useState(false);
    const [progress, setProgress] = useState(0);
    const [rowCount, setRowCount] = useState<number | null>(null);
    const [fileName, setFileName] = useState<string | null>(null);
    const [fileSize, setFileSize] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [isDragActive, setIsDragActive] = useState(false);
    
    // Complete state
    const [isSuccess, setIsSuccess] = useState(false);
    const [successData, setSuccessData] = useState<{ filename: string; preview: any } | null>(null);

    const countCSVRows = (file: File): Promise<number> => {
        return new Promise((resolve) => {
            const reader = new FileReader();
            reader.onload = (e) => {
                const text = e.target?.result as string;
                const lines = text.split(/\r\n|\n/);
                const validLines = lines.filter(line => line.trim().length > 0);
                const rows = Math.max(0, validLines.length - 1); // subtract header
                resolve(rows);
            };
            reader.onerror = () => resolve(0);
            reader.readAsText(file);
        });
    };

    const processFile = async (file: File) => {
        if (!file.name.endsWith(".csv")) {
            setError("Please upload a valid CSV file. Lumiq is optimized for CSV files.");
            return;
        }

        setIsUploading(true);
        setProgress(0);
        setFileName(file.name);
        setFileSize((file.size / 1024).toFixed(1) + " KB");
        setError(null);
        setIsSuccess(false);

        try {
            const rows = await countCSVRows(file);
            setRowCount(rows);

            // Trigger upload API
            const data = await uploadCSV(file, (percent) => {
                setProgress(percent);
            });
            
            // Set success state details
            setSuccessData({ filename: data.filename, preview: data.preview });
            
            // Delay slightly for visual satisfaction
            setTimeout(() => {
                setIsSuccess(true);
                setIsUploading(false);
            }, 800);
            
        } catch (err: any) {
            setError(err.message || "Failed to upload file");
            setIsUploading(false);
            setRowCount(null);
            setFileName(null);
            setFileSize(null);
            setProgress(0);
        }
    };

    const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;
        await processFile(file);
    };

    const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
        e.preventDefault();
        e.stopPropagation();
        setIsDragActive(true);
    };

    const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
        e.preventDefault();
        e.stopPropagation();
        setIsDragActive(false);
    };

    const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
        e.preventDefault();
        e.stopPropagation();
        setIsDragActive(false);

        const file = e.dataTransfer.files?.[0];
        if (file) {
            await processFile(file);
        }
    };

    const triggerWorkspace = () => {
        if (successData) {
            onUploadSuccess(successData.filename, successData.preview);
        }
    };

    return (
        <div className="w-full">
            <AnimatePresence mode="wait">
                {isSuccess && successData ? (
                    // Complete State
                    <motion.div 
                        key="success"
                        initial={{ opacity: 0, scale: 0.98 }}
                        animate={{ opacity: 1, scale: 1 }}
                        exit={{ opacity: 0, scale: 0.98 }}
                        transition={{ duration: 0.3, ease: "easeOut" }}
                        className="bg-white theme-dark:bg-[#141416] rounded-xl p-8 aspect-square flex flex-col items-center justify-center text-center border border-zinc-200 theme-dark:border-zinc-800 relative overflow-hidden shadow-sm"
                    >
                        {/* Pulsing rings around success icon */}
                        <div className="relative mb-6">
                            <div className="absolute -inset-4 rounded-full border border-zinc-200 theme-dark:border-zinc-800 animate-ping" style={{ animationDuration: '3s' }} />
                            <div className="w-16 h-16 rounded-full bg-zinc-50 border border-zinc-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 flex items-center justify-center">
                                <CheckCircle2 className="text-blue-600 theme-dark:text-blue-400 w-8 h-8" />
                            </div>
                        </div>

                        <h3 className="font-display text-base font-semibold mb-2 text-zinc-900 theme-dark:text-white">Dataset Parsed Successfully</h3>
                        <div className="text-zinc-500 theme-dark:text-zinc-400 font-body text-xs mb-6 max-w-xs leading-relaxed">
                            <span className="font-mono text-blue-600 theme-dark:text-blue-400 block mb-1 truncate font-bold">{fileName || successData.filename}</span>
                            {rowCount !== null ? `${rowCount.toLocaleString()} rows` : ""} loaded and index optimized.
                        </div>

                        <button 
                            onClick={triggerWorkspace}
                            className="bg-zinc-900 hover:bg-zinc-800 text-white dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200 px-6 py-3 rounded-lg font-body font-semibold text-xs flex items-center gap-2 transition duration-305 shadow-sm active:scale-95 cursor-pointer"
                        >
                            <span>Launch Workspace</span>
                            <ArrowRight size={14} />
                        </button>
                    </motion.div>
                ) : isUploading ? (
                    // Analyzing State
                    <motion.div 
                        key="uploading"
                        initial={{ opacity: 0, scale: 0.98 }}
                        animate={{ opacity: 1, scale: 1 }}
                        exit={{ opacity: 0, scale: 0.98 }}
                        transition={{ duration: 0.3 }}
                        className="bg-white theme-dark:bg-[#141416] rounded-xl p-8 aspect-square flex flex-col items-center justify-center text-center relative overflow-hidden border border-zinc-200 theme-dark:border-zinc-800 shadow-sm"
                    >
                        {/* Scan Line Animation */}
                        <div className="absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-transparent via-blue-600/30 to-transparent animate-pulse" />

                        {/* Pulsing radar rings */}
                        <div className="relative mb-6">
                            <div className="absolute -inset-6 rounded-full border border-zinc-150 theme-dark:border-zinc-850 animate-pulse" />
                            <div className="w-16 h-16 rounded-full bg-zinc-50 theme-dark:bg-zinc-900 flex items-center justify-center border border-zinc-150 theme-dark:border-zinc-800 relative z-10">
                                <Loader2 className="text-blue-600 theme-dark:text-blue-400 animate-spin" size={24} />
                            </div>
                        </div>

                        <h3 className="font-display text-base font-semibold mb-1 text-zinc-900 theme-dark:text-white">Analyzing Structured Data</h3>
                        <p className="text-zinc-550 theme-dark:text-zinc-400 font-body text-xs mb-8 truncate max-w-xs">
                            Parsing {fileName}...
                        </p>

                        {/* Progress Bar */}
                        <div className="w-full max-w-xs bg-zinc-100 theme-dark:bg-zinc-900 rounded-full h-1.5 overflow-hidden mb-3 border border-zinc-200 theme-dark:border-zinc-800 relative">
                            <motion.div 
                                className="bg-blue-600 dark:bg-blue-500 h-full rounded-full"
                                initial={{ width: "0%" }}
                                animate={{ width: `${progress}%` }}
                                transition={{ ease: "easeInOut", duration: 0.2 }}
                            />
                        </div>

                        <div className="flex justify-between items-center w-full max-w-xs text-[10px] font-bold text-zinc-500 tracking-wider">
                            <span>
                                {rowCount !== null ? `${rowCount.toLocaleString()} rows` : "Optimizing indices..."}
                                {fileSize && ` • ${fileSize}`}
                            </span>
                            <span className="text-zinc-900 theme-dark:text-white font-bold font-mono">
                                {progress}%
                            </span>
                        </div>
                    </motion.div>
                ) : (
                    // Default State
                    <motion.div
                        key="default"
                        onDragOver={handleDragOver}
                        onDragLeave={handleDragLeave}
                        onDrop={handleDrop}
                        className={`bg-white theme-dark:bg-[#141416]/20 rounded-xl p-8 aspect-square flex flex-col items-center justify-center border-dashed border-2 transition-all duration-300 group cursor-pointer relative ${
                            isDragActive 
                                ? "border-blue-650 bg-blue-50/10 shadow-sm" 
                                : "border-zinc-250 hover:border-blue-600/50 hover:bg-zinc-50/50 theme-dark:border-zinc-800 theme-dark:hover:border-zinc-700"
                        }`}
                    >
                        <input 
                            type="file" 
                            accept=".csv" 
                            onChange={handleFileChange} 
                            className="hidden" 
                            id="file-upload-input" 
                        />
                        <label htmlFor="file-upload-input" className="w-full h-full flex flex-col items-center justify-center cursor-pointer">
                            <div className="w-16 h-16 rounded-full bg-zinc-50 border border-zinc-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800 flex items-center justify-center mb-6 group-hover:scale-105 transition-all duration-300">
                                <UploadCloud className="text-zinc-400 group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors duration-300" size={24} />
                            </div>
                            
                            <h3 className="font-display text-base font-semibold mb-2 text-zinc-900 theme-dark:text-white">Upload your dataset</h3>
                            <p className="text-zinc-500 theme-dark:text-zinc-400 font-body text-xs text-center max-w-[240px] leading-relaxed">
                                Drag and drop CSV files here<br />
                                to start your intelligence journey
                            </p>

                            {/* Upload zone pills */}
                            <div className="mt-8 flex gap-3 z-10">
                                <div className="px-3 py-1.5 rounded-full bg-zinc-50 border border-zinc-200 flex items-center gap-1.5 opacity-70 hover:opacity-100 transition-all duration-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800">
                                    <FileSpreadsheet size={12} className="text-zinc-500" />
                                    <span className="text-[10px] font-bold text-zinc-600 theme-dark:text-zinc-400 tracking-wide uppercase">Sales_Q4.csv</span>
                                </div>
                                <div className="px-3 py-1.5 rounded-full bg-zinc-50 border border-zinc-200 flex items-center gap-1.5 opacity-70 hover:opacity-100 transition-all duration-200 theme-dark:bg-zinc-900 theme-dark:border-zinc-800">
                                    <Database size={12} className="text-zinc-500" />
                                    <span className="text-[10px] font-bold text-zinc-600 theme-dark:text-zinc-400 tracking-wide uppercase">demo_db.csv</span>
                                </div>
                            </div>

                            {/* Formats Note */}
                            <p className="text-[9px] text-zinc-400 mt-8 font-bold tracking-widest text-center uppercase">
                                Optimized for CSV • Supports 50+ formats
                            </p>
                        </label>
                        {error && (
                            <div className="absolute bottom-4 flex items-center gap-1.5 text-red-500 text-[10px] bg-red-50 border border-red-100 px-3 py-1.5 rounded-full max-w-[90%] font-semibold">
                                <AlertCircle size={12} className="shrink-0" />
                                <span className="truncate">{error}</span>
                            </div>
                        )}
                    </motion.div>
                )}
            </AnimatePresence>
        </div>
    );
}
