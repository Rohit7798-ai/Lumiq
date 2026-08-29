"use client";

import { useState, DragEvent, ChangeEvent, MouseEvent } from "react";
import { uploadCSV, loadSampleCSV } from "../services/api";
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

    const handleLoadSample = async (e: MouseEvent, sampleName: string) => {
        e.preventDefault();
        e.stopPropagation();

        setIsUploading(true);
        setProgress(30);
        setFileName(sampleName);
        setFileSize("Sample Dataset");
        setError(null);

        try {
            const data = await loadSampleCSV(sampleName);
            setProgress(100);
            setRowCount(data.preview?.summary?.total_rows || 15);
            setSuccessData({ filename: data.filename, preview: data.preview });
            
            setTimeout(() => {
                setIsSuccess(true);
                setIsUploading(false);
                onUploadSuccess(data.filename, data.preview);
            }, 400);
        } catch (err: any) {
            setError(err.message || "Failed to load sample dataset");
            setIsUploading(false);
            setProgress(0);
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
                        className="bg-[#1e201d] rounded-2xl p-8 aspect-square flex flex-col items-center justify-center text-center border border-[#43483f] relative overflow-hidden shadow-sm"
                    >
                        {/* Pulsing rings around success icon */}
                        <div className="relative mb-6">
                            <div className="absolute -inset-4 rounded-full border border-[#43483f] animate-ping" style={{ animationDuration: '3s' }} />
                            <div className="w-16 h-16 rounded-full bg-[#292a27] border border-[#43483f] flex items-center justify-center">
                                <CheckCircle2 className="text-[#9fbf8f] w-8 h-8" />
                            </div>
                        </div>

                        <h3 className="font-sans text-base font-semibold mb-2 text-[#e3e3dd]">Dataset Parsed Successfully</h3>
                        <div className="text-[#c3c8bc] font-sans text-xs mb-6 max-w-xs leading-relaxed">
                            <span className="font-mono text-[#badba9] block mb-1 truncate font-bold">{fileName || successData.filename}</span>
                            {rowCount !== null ? `${rowCount.toLocaleString()} rows` : ""} loaded and index optimized.
                        </div>

                        <button 
                            onClick={triggerWorkspace}
                            className="bg-[#9fbf8f] hover:bg-[#badba9] text-[#1c3713] px-6 py-3 rounded-full font-sans font-medium text-xs flex items-center gap-2 transition duration-300 shadow-sm active:scale-95 cursor-pointer"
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
                        className="bg-[#1e201d] rounded-2xl p-8 aspect-square flex flex-col items-center justify-center text-center relative overflow-hidden border border-[#43483f] shadow-sm"
                    >
                        {/* Scan Line Animation */}
                        <div className="absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-transparent via-[#9fbf8f]/40 to-transparent animate-pulse" />

                        {/* Pulsing radar rings */}
                        <div className="relative mb-6">
                            <div className="absolute -inset-6 rounded-full border border-[#43483f] animate-pulse" />
                            <div className="w-16 h-16 rounded-full bg-[#292a27] flex items-center justify-center border border-[#43483f] relative z-10">
                                <Loader2 className="text-[#9fbf8f] animate-spin" size={24} />
                            </div>
                        </div>

                        <h3 className="font-sans text-base font-semibold mb-1 text-[#e3e3dd]">Analyzing Structured Data</h3>
                        <p className="text-[#c3c8bc] font-sans text-xs mb-8 truncate max-w-xs">
                            Parsing {fileName}...
                        </p>

                        {/* Progress Bar */}
                        <div className="w-full max-w-xs bg-[#1a1c19] rounded-full h-1.5 overflow-hidden mb-3 border border-[#43483f] relative">
                            <motion.div 
                                className="bg-[#9fbf8f] h-full rounded-full"
                                initial={{ width: "0%" }}
                                animate={{ width: `${progress}%` }}
                                transition={{ ease: "easeInOut", duration: 0.2 }}
                            />
                        </div>

                        <div className="flex justify-between items-center w-full max-w-xs text-[10px] font-bold text-[#8d9287] tracking-wider">
                            <span>
                                {rowCount !== null ? `${rowCount.toLocaleString()} rows` : "Optimizing indices..."}
                                {fileSize && ` • ${fileSize}`}
                            </span>
                            <span className="text-[#e3e3dd] font-bold font-mono">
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
                        className={`bg-[#1e201d] rounded-2xl p-8 aspect-square flex flex-col items-center justify-center border-dashed border-2 transition-all duration-300 group cursor-pointer relative ${
                            isDragActive 
                                ? "border-[#9fbf8f] bg-[#9fbf8f]/10 shadow-sm" 
                                : "border-[#43483f] hover:border-[#9fbf8f]/60 hover:bg-[#292a27]/50"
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
                            <div className="w-16 h-16 rounded-full bg-[#292a27] border border-[#43483f] flex items-center justify-center mb-6 group-hover:scale-105 transition-all duration-300">
                                <UploadCloud className="text-[#8d9287] group-hover:text-[#9fbf8f] transition-colors duration-300" size={24} />
                            </div>
                            
                            <h3 className="font-sans text-base font-semibold mb-2 text-[#e3e3dd]">Upload your dataset</h3>
                            <p className="text-[#c3c8bc] font-sans text-xs text-center max-w-[240px] leading-relaxed">
                                Drag and drop CSV files here<br />
                                to start your intelligence journey
                            </p>

                            {/* Upload zone pills */}
                            <div className="mt-8 flex gap-3 z-10">
                                <button
                                    type="button"
                                    onClick={(e) => handleLoadSample(e, "Sales_Q4.csv")}
                                    className="px-3 py-1.5 rounded-full bg-[#292a27] border border-[#43483f] flex items-center gap-1.5 hover:border-[#9fbf8f] transition-all duration-200 cursor-pointer"
                                >
                                    <FileSpreadsheet size={12} className="text-[#9fbf8f]" />
                                    <span className="text-[10px] font-bold text-[#e3e3dd] tracking-wide uppercase">Sales_Q4.csv</span>
                                </button>
                                <button
                                    type="button"
                                    onClick={(e) => handleLoadSample(e, "demo_db.csv")}
                                    className="px-3 py-1.5 rounded-full bg-[#292a27] border border-[#43483f] flex items-center gap-1.5 hover:border-[#9fbf8f] transition-all duration-200 cursor-pointer"
                                >
                                    <Database size={12} className="text-[#9fbf8f]" />
                                    <span className="text-[10px] font-bold text-[#e3e3dd] tracking-wide uppercase">demo_db.csv</span>
                                </button>
                            </div>


                            {/* Formats Note */}
                            <p className="text-[9px] text-[#8d9287] mt-8 font-bold tracking-widest text-center uppercase">
                                Optimized for CSV • Supports 50+ formats
                            </p>
                        </label>
                        {error && (
                            <div className="absolute bottom-4 flex items-center gap-1.5 text-[#ffb4ab] text-[10px] bg-[#93000a]/20 border border-[#ffb4ab]/30 px-3 py-1.5 rounded-full max-w-[90%] font-semibold">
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
