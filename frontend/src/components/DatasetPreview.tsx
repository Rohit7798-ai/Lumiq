"use client";

import { useState, useMemo } from 'react';
import { Search, Database } from 'lucide-react';

interface DatasetPreviewProps {
    previewData: {
        columns: string[];
        data: any[];
    };
}

export default function DatasetPreview({ previewData }: DatasetPreviewProps) {
    const [searchTerm, setSearchTerm] = useState("");

    const filteredData = useMemo(() => {
        if (!previewData?.data) return [];
        if (!searchTerm) return previewData.data;
        
        const lowerSearch = searchTerm.toLowerCase();
        return previewData.data.filter(row => 
            Object.values(row).some(val => 
                String(val).toLowerCase().includes(lowerSearch)
            )
        );
    }, [previewData, searchTerm]);

    if (!previewData || !previewData.columns) return null;

    return (
        <div className="bg-white border border-slate-200 shadow-sm rounded-3xl overflow-hidden flex flex-col h-full theme-dark:bg-[#013e37]/15 theme-dark:border-teal-900/35">
            <div className="p-5 border-b border-slate-200 theme-dark:border-teal-900/25 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                <h3 className="text-sm font-bold text-slate-800 theme-dark:text-white flex items-center gap-2">
                    <Database size={16} className="text-[#013e37] theme-dark:text-[#ffefb3]" />
                    Dataset Explorer
                </h3>
                
                <div className="relative w-full sm:w-64">
                    <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                        <Search size={13} className="text-slate-400" />
                    </div>
                    <input
                        type="text"
                        placeholder="Search records..."
                        value={searchTerm}
                        onChange={(e) => setSearchTerm(e.target.value)}
                        className="w-full bg-slate-50 border border-slate-200 text-slate-800 placeholder-slate-400 text-xs font-semibold rounded-xl focus:ring-[#013e37]/20 focus:border-[#013e37]/35 block pl-9 p-2.5 transition-colors theme-dark:bg-[#013e37]/25 theme-dark:text-white theme-dark:border-[#013e37]/45"
                    />
                </div>
            </div>

            <div className="overflow-x-auto flex-grow custom-scrollbar">
                <table className="min-w-full divide-y divide-slate-100 theme-dark:divide-teal-900/20">
                    <thead className="bg-[#013e37] text-[#ffefb3] sticky top-0 z-10">
                        <tr>
                            {previewData.columns.map((col, idx) => (
                                <th 
                                    key={idx} 
                                    className="px-6 py-4 text-left text-xs font-bold uppercase tracking-wider whitespace-nowrap border-b border-teal-950/20 text-[#ffefb3]"
                                >
                                    {col}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 theme-dark:divide-teal-900/10">
                        {filteredData.length > 0 ? (
                            filteredData.map((row, rowIdx) => (
                                <tr key={rowIdx} className="hover:bg-slate-50 theme-dark:hover:bg-[#013e37]/25 transition-colors">
                                    {previewData.columns.map((col, colIdx) => (
                                        <td key={colIdx} className="px-6 py-3.5 whitespace-nowrap text-xs text-slate-650 theme-dark:text-slate-350 font-medium border-b border-slate-100 theme-dark:border-teal-900/10">
                                            {String(row[col])}
                                        </td>
                                    ))}
                                </tr>
                            ))
                        ) : (
                            <tr>
                                <td colSpan={previewData.columns.length} className="px-6 py-8 text-center text-xs text-slate-400">
                                    No records found matching &quot;{searchTerm}&quot;
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
            
            <div className="p-3 bg-slate-50 theme-dark:bg-[#013e37]/20 border-t border-slate-200 theme-dark:border-teal-900/25 text-xs text-slate-500 theme-dark:text-slate-400 font-bold text-right">
                Showing {filteredData.length} records
            </div>
        </div>
    );
}
