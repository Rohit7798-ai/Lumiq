import { useState } from 'react';
import { Download, FileText, BookOpen, Loader2 } from 'lucide-react';
import { API_BASE_URL } from '../services/constants';

interface ExportButtonProps {
  problem: string;
  userCode: string;
  solution: string;
  title?: string;
  className?: string;
}

type Format = 'pdf' | 'notebook';

async function triggerDownload(
  problem: string,
  userCode: string,
  solution: string,
  title: string,
  format: Format,
): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ problem, user_code: userCode, solution, title, format }),
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Export failed' }));
    throw new Error(err.detail ?? 'Export failed');
  }

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = format === 'notebook' ? `${title}.ipynb` : `${title}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default function ExportButton({
  problem,
  userCode,
  solution,
  title = 'Coding Problem Export',
  className = '',
}: ExportButtonProps) {
  const [loading, setLoading] = useState<Format | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleExport = async (format: Format) => {
    setLoading(format);
    setError(null);
    try {
      await triggerDownload(problem, userCode, solution, title, format);
    } catch (e: any) {
      setError(e.message ?? 'Something went wrong');
    } finally {
      setLoading(null);
    }
  };

  const baseBtn = {
    display: 'flex' as const,
    alignItems: 'center' as const,
    gap: '6px',
    padding: '7px 16px',
    borderRadius: '9999px',
    fontSize: '0.82rem',
    fontWeight: 600 as const,
    cursor: loading !== null ? 'not-allowed' : 'pointer',
    transition: 'background 0.15s',
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }} className={className}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>

        {/* PDF */}
        <button
          onClick={() => handleExport('pdf')}
          disabled={loading !== null}
          title="Export as PDF"
          style={{
            ...baseBtn,
            border: '1px solid #9fbf8f',
            background: loading === 'pdf' ? '#badba9' : '#9fbf8f',
            color: '#1c3713',
            opacity: loading !== null && loading !== 'pdf' ? 0.5 : 1,
          }}
        >
          {loading === 'pdf' ? <Loader2 size={14} className="animate-spin" /> : <FileText size={14} />}
          Export PDF
        </button>

        {/* Notebook */}
        <button
          onClick={() => handleExport('notebook')}
          disabled={loading !== null}
          title="Export as Jupyter Notebook"
          style={{
            ...baseBtn,
            border: '1px solid #43483f',
            background: loading === 'notebook' ? '#292a27' : 'transparent',
            color: '#e3e3dd',
            opacity: loading !== null && loading !== 'notebook' ? 0.5 : 1,
          }}
        >
          {loading === 'notebook' ? <Loader2 size={14} className="animate-spin" /> : <BookOpen size={14} />}
          Export Notebook
        </button>

        <Download size={14} style={{ color: '#8d9287', marginLeft: '2px' }} />
      </div>

      {error && (
        <p style={{ color: '#ffb4ab', fontSize: '0.75rem', marginTop: '2px' }}>
          {error}
        </p>
      )}
    </div>
  );
}
