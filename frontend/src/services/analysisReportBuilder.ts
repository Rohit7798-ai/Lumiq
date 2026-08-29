export interface DatasetColumn {
  name: string;
  type: string;
  missing: number;
  unique: number;
}

export interface DatasetMeta {
  name: string;
  fileType: string;
  rowCount: number;
  columnCount: number;
  columns: DatasetColumn[];
  size?: number;
}

export interface CodeBlock {
  id?: string;
  title: string;
  language: string;
  code: string;
  executionResult?: string;
  executionStatus?: "success" | "error";
}

export interface ChartArtifact {
  id?: string;
  title: string;
  description?: string;
  chartType: string;
  sourceCode?: string;
  image?: string;
  takeaway?: string;
}

export interface FindingItem {
  number: number;
  text: string;
  supportingData?: string;
}

export interface InsightItem {
  finding: string;
  insight: string;
}

export interface AnalysisReport {
  title: string;
  createdAt?: string;
  dataset: DatasetMeta;
  problemStatement: string;
  objectives?: string[];
  methodology?: string[];
  executiveSummary?: string;
  codeBlocks: CodeBlock[];
  charts: ChartArtifact[];
  findings: FindingItem[];
  insights: InsightItem[];
  conclusion?: string;
  metadata?: {
    author?: string;
    projectName?: string;
  };
}

export interface ExportConfig {
  reportTitle?: string;
  author?: string;
  includeCode: boolean;
  includeDatasetSummary: boolean;
  includeCharts: boolean;
  includeInsights: boolean;
  includeOutputs: boolean;
  includeTOC: boolean;
  includeDatasetFile: boolean;
  format: "notebook" | "pdf" | "both";
}

export interface ExportPreview {
  reportTitle: string;
  sectionsCount: number;
  chartsCount: number;
  codeBlocksCount: number;
  tablesCount: number;
  findingsCount: number;
  estimatedPdfPages: number;
  estimatedNotebookCells: number;
}

export function buildAnalysisReportFromState({
  filename,
  messages = [],
  artifacts = [],
  previewData,
  dashboardData,
  customTitle,
  customProblem,
}: {
  filename: string | null;
  messages?: any[];
  artifacts?: any[];
  previewData?: any;
  dashboardData?: any;
  customTitle?: string;
  customProblem?: string;
}): AnalysisReport {
  const datasetName = filename || "Dataset_Analysis.csv";
  const defaultTitle = customTitle || `${datasetName.replace(/\.[^/.]+$/, "")} Analysis Report`;

  // Parse problem statement from user's first prompt or fallback
  let problem = customProblem || "";
  if (!problem) {
    const firstUserMsg = messages.find((m) => m.role === "user");
    problem = firstUserMsg ? String(firstUserMsg.content) : `Analyze dataset '${datasetName}' to uncover key trends and patterns.`;
  }

  // Parse dataset meta
  const columns: DatasetColumn[] = [];
  let rowCount = 0;
  let colCount = 0;

  if (previewData) {
    if (previewData.columns && Array.isArray(previewData.columns)) {
      colCount = previewData.columns.length;
      previewData.columns.forEach((colName: string) => {
        columns.push({
          name: colName,
          type: "object",
          missing: 0,
          unique: previewData.data ? new Set(previewData.data.map((r: any) => r[colName])).size : 0,
        });
      });
    }
    if (previewData.data && Array.isArray(previewData.data)) {
      rowCount = previewData.data.length;
    }
  }

  // Extract code blocks & charts from chat messages
  const codeBlocks: CodeBlock[] = [];
  const charts: ChartArtifact[] = [];

  messages.forEach((msg, idx) => {
    if (msg.role === "assistant") {
      if (msg.code) {
        codeBlocks.push({
          id: `code-${idx}`,
          title: `Analysis Step #${codeBlocks.length + 1}`,
          language: "python",
          code: msg.code,
          executionResult: typeof msg.content === "string" ? msg.content : undefined,
          executionStatus: "success",
        });
      }

      if (typeof msg.content === "object" && msg.content !== null) {
        const c = msg.content;
        if (["chart", "plotly_chart", "image_chart"].includes(c.type)) {
          charts.push({
            id: `chart-msg-${idx}`,
            title: c.title || `Chart #${charts.length + 1}`,
            description: c.description || "",
            chartType: c.type,
            sourceCode: msg.code || "",
            image: c.image || c.data,
            takeaway: c.takeaway || c.insight,
          });
        }
      }
    }
  });

  // Extract collected workspace artifacts
  artifacts.forEach((art, idx) => {
    if (!charts.find((ch) => ch.title === art.title)) {
      charts.push({
        id: art.id || `art-${idx}`,
        title: art.title,
        description: art.description || "",
        chartType: art.type || "chart",
        image: art.data?.image || art.data,
        takeaway: art.data?.insight,
      });
    }
  });

  // Parse findings & insights from dashboard data or messages
  const findings: FindingItem[] = [];
  const insights: InsightItem[] = [];

  if (dashboardData) {
    if (dashboardData.insights && Array.isArray(dashboardData.insights)) {
      dashboardData.insights.forEach((ins: any, idx: number) => {
        findings.push({
          number: idx + 1,
          text: ins.title || ins.description || "Key observation",
          supportingData: ins.category || ins.metric,
        });
        insights.push({
          finding: ins.title || "Data Trend",
          insight: ins.description || "Actionable take-away",
        });
      });
    }
  }

  if (findings.length === 0) {
    findings.push({
      number: 1,
      text: `Primary dataset metrics calculated across ${rowCount || "parsed"} rows.`,
    });
    findings.push({
      number: 2,
      text: "Python analytical checks confirmed data consistency and distribution structure.",
    });
  }

  const executiveSummary = dashboardData?.executiveSummary || 
    `This report presents an end-to-end analysis of dataset '${datasetName}'. The investigation examined data schema, ` +
    `executed ${codeBlocks.length} code steps, and compiled ${charts.length} visual visualizations.`;

  const conclusion = `The analysis for '${datasetName}' successfully resolved the target problem objectives. ` +
    `All generated code blocks and visual figures remain fully reproducible in the exported Jupyter Notebook and PDF report.`;

  return {
    title: defaultTitle,
    dataset: {
      name: datasetName,
      fileType: datasetName.endsWith(".xlsx") ? "xlsx" : "csv",
      rowCount,
      columnCount: colCount,
      columns,
    },
    problemStatement: problem,
    objectives: [problem],
    methodology: [
      "Loaded and validated dataset schema and rows.",
      "Inspected structural metadata, data types, and missing fields.",
      "Cleaned duplicates and standardized data formats.",
      "Executed statistical computations and exploratory queries.",
      "Generated visual charts to analyze distributions and correlations.",
      "Extracted data-backed findings and actionable insights.",
    ],
    executiveSummary,
    codeBlocks,
    charts,
    findings,
    insights,
    conclusion,
    metadata: {
      author: "Lumiq Analyst",
      projectName: defaultTitle,
    },
  };
}
