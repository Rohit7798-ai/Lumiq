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
        <div className="bg-[#1e201d] border border-[#43483f] shadow-sm rounded-2xl overflow-hidden flex flex-col h-full">
            <div className="p-5 border-b border-[#43483f] flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                <h3 className="text-sm font-semibold text-[#e3e3dd] flex items-center gap-2">
                    <Database size={16} className="text-[#9fbf8f]" />
                    Dataset Explorer
                </h3>
                
                <div className="relative w-full sm:w-64">
                    <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                        <Search size={13} className="text-[#8d9287]" />
                    </div>
                    <input
                        type="text"
                        placeholder="Search records..."
                        value={searchTerm}
                        onChange={(e) => setSearchTerm(e.target.value)}
                        className="w-full bg-[#1a1c19] border border-[#43483f] text-[#e3e3dd] placeholder-[#8d9287] text-xs font-medium rounded-full focus:outline-none focus:border-[#9fbf8f] block pl-9 p-2.5 transition-colors"
                    />
                </div>
            </div>

            <div className="overflow-x-auto flex-grow custom-scrollbar">
                <table className="min-w-full divide-y divide-[#43483f]">
                    <thead className="bg-[#1a1c19] text-[#badba9] sticky top-0 z-10">
                        <tr>
                            {previewData.columns.map((col, idx) => (
                                <th 
                                    key={idx} 
                                    className="px-6 py-4 text-left text-xs font-semibold uppercase tracking-wider whitespace-nowrap border-b border-[#43483f] text-[#badba9]"
                                >
                                    {col}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-[#43483f]/60">
                        {filteredData.length > 0 ? (
                            filteredData.map((row, rowIdx) => (
                                <tr key={rowIdx} className="hover:bg-[#292a27]/50 transition-colors">
                                    {previewData.columns.map((col, colIdx) => (
                                        <td key={colIdx} className="px-6 py-3.5 whitespace-nowrap text-xs text-[#e3e3dd] font-normal border-b border-[#43483f]/40 font-mono">
                                            {String(row[col])}
                                        </td>
                                    ))}
                                </tr>
                            ))
                        ) : (
                            <tr>
                                <td colSpan={previewData.columns.length} className="px-6 py-8 text-center text-xs text-[#8d9287]">
                                    No records found matching &quot;{searchTerm}&quot;
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
            
            <div className="p-3 bg-[#1a1c19] border-t border-[#43483f] text-xs text-[#c3c8bc] font-medium text-right font-mono">
                Showing {filteredData.length} records
            </div>
        </div>
    );
}
