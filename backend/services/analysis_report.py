import re
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field


class DatasetColumn(BaseModel):
    name: str
    type: str = "object"
    missing: int = 0
    unique: int = 0


class DatasetMeta(BaseModel):
    name: str = "dataset.csv"
    fileType: str = "csv"
    rowCount: int = 0
    columnCount: int = 0
    columns: List[DatasetColumn] = Field(default_factory=list)
    size: int = 0


class CodeBlock(BaseModel):
    id: str = Field(default_factory=lambda: f"code-{uuid.uuid4().hex[:8]}")
    title: str = "Analysis Code"
    language: str = "python"
    code: str = ""
    executionResult: str = ""
    executionStatus: str = "success"  # success | error
    relatedChartId: Optional[str] = None
    relatedSectionId: Optional[str] = None


class ChartArtifact(BaseModel):
    id: str = Field(default_factory=lambda: f"chart-{uuid.uuid4().hex[:8]}")
    title: str = "Visualization"
    description: str = ""
    chartType: str = "chart"  # bar | line | scatter | pie | plotly | image
    sourceCode: str = ""
    image: Optional[str] = None  # Base64 data URL or PNG bytes reference
    dataReference: Optional[str] = None
    takeaway: Optional[str] = None
    createdAt: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


class FindingItem(BaseModel):
    number: int
    text: str
    supportingData: Optional[str] = None


class InsightItem(BaseModel):
    finding: str
    insight: str


class SectionItem(BaseModel):
    id: str = Field(default_factory=lambda: f"sec-{uuid.uuid4().hex[:8]}")
    title: str
    content: str


class AnalysisStep(BaseModel):
    stepNumber: int
    title: str
    objective: str = ""
    code: Optional[str] = None
    explanation: Optional[str] = None
    chart: Optional[ChartArtifact] = None
    finding: Optional[str] = None


class AnalysisReport(BaseModel):
    id: str = Field(default_factory=lambda: f"report-{uuid.uuid4().hex[:8]}")
    title: str = "Data Analysis Report"
    createdAt: str = Field(default_factory=lambda: datetime.utcnow().strftime("%d %B %Y"))
    updatedAt: str = Field(default_factory=lambda: datetime.utcnow().strftime("%d %B %Y"))

    dataset: DatasetMeta = Field(default_factory=DatasetMeta)
    problemStatement: str = "Analyze dataset to extract core insights and trends."
    objectives: List[str] = Field(default_factory=list)
    methodology: List[str] = Field(default_factory=list)
    executiveSummary: str = ""
    analysisSections: List[SectionItem] = Field(default_factory=list)
    steps: List[AnalysisStep] = Field(default_factory=list)
    codeBlocks: List[CodeBlock] = Field(default_factory=list)
    executions: List[Dict[str, Any]] = Field(default_factory=list)
    charts: List[ChartArtifact] = Field(default_factory=list)
    tables: List[Dict[str, Any]] = Field(default_factory=list)
    findings: List[FindingItem] = Field(default_factory=list)
    insights: List[InsightItem] = Field(default_factory=list)
    finalAnswer: str = ""
    conclusion: str = ""

    metadata: Dict[str, Any] = Field(
        default_factory=lambda: {
            "author": "Lumiq Analyst",
            "projectName": "Data Analysis",
            "generatedBy": "Lumiq AI",
            "exportVersion": "1.0",
        }
    )


class ExportConfig(BaseModel):
    reportTitle: Optional[str] = None
    author: Optional[str] = "Lumiq Analyst"
    includeCode: bool = True
    includeDatasetSummary: bool = True
    includeCharts: bool = True
    includeInsights: bool = True
    includeOutputs: bool = True
    includeTOC: bool = True
    includeDatasetFile: bool = False
    format: str = "both"  # "notebook" | "pdf" | "both" | "package"


class ExportPreview(BaseModel):
    reportTitle: str
    sectionsCount: int
    chartsCount: int
    codeBlocksCount: int
    tablesCount: int
    findingsCount: int
    estimatedPdfPages: int
    estimatedNotebookCells: int


def sanitize_code(code: str) -> str:
    """Sanitize Python code to remove API keys, secrets, or internal password tokens."""
    if not code:
        return ""
    patterns = [
        (r'(?i)(api[_-]?key|secret|token|password)\s*=\s*["\'][^"\']+["\']', r'\1 = "[REDACTED_SECRET]"'),
        (r'sk-[a-zA-Z0-9]{20,}', '[REDACTED_API_KEY]'),
        (r'nvapi-[a-zA-Z0-9_-]{20,}', '[REDACTED_API_KEY]'),
    ]
    sanitized = code
    for pat, repl in patterns:
        sanitized = re.sub(pat, repl, sanitized)
    return sanitized


def build_report_from_payload(payload: Dict[str, Any]) -> AnalysisReport:
    """Construct a canonical AnalysisReport object from incoming request payload or chat history."""
    title = payload.get("title") or payload.get("reportTitle") or "Data Analysis Report"
    problem = payload.get("problemStatement") or payload.get("problem") or "Analyze dataset to extract core insights and trends."

    # Parse dataset
    ds_raw = payload.get("dataset") or {}
    dataset_meta = DatasetMeta(
        name=ds_raw.get("name") or payload.get("filename") or "dataset.csv",
        fileType=ds_raw.get("fileType") or "csv",
        rowCount=ds_raw.get("rowCount") or 0,
        columnCount=ds_raw.get("columnCount") or 0,
        columns=[DatasetColumn(**col) if isinstance(col, dict) else col for col in ds_raw.get("columns", [])],
        size=ds_raw.get("size") or 0,
    )

    raw_messages = payload.get("messages") or []
    code_blocks: List[CodeBlock] = []
    charts: List[ChartArtifact] = []
    findings: List[FindingItem] = []
    insights: List[InsightItem] = []
    sections: List[SectionItem] = []
    steps: List[AnalysisStep] = []

    current_query = ""
    step_count = 0

    for msg in raw_messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        code_src = sanitize_code(msg.get("code") or "")

        if role == "user":
            current_query = str(content)
        elif role == "assistant":
            step_count += 1
            step_code = code_src if code_src else None
            step_chart = None
            step_finding = None

            if code_src:
                code_blocks.append(
                    CodeBlock(
                        title=f"Analysis Step #{step_count}",
                        code=code_src,
                        executionResult=str(content) if isinstance(content, str) else "",
                    )
                )

            if isinstance(content, dict):
                c_type = content.get("type")
                if c_type in ("chart", "plotly_chart", "image_chart"):
                    ch_obj = ChartArtifact(
                        title=content.get("title") or f"Chart #{len(charts)+1}",
                        description=content.get("description") or "",
                        chartType=c_type,
                        sourceCode=code_src,
                        image=content.get("image") or content.get("data"),
                        takeaway=content.get("takeaway") or content.get("insight"),
                    )
                    charts.append(ch_obj)
                    step_chart = ch_obj
                if content.get("narrative"):
                    step_finding = content["narrative"]
            elif isinstance(content, str) and content.strip():
                step_finding = content.strip()

            steps.append(
                AnalysisStep(
                    stepNumber=step_count,
                    title=f"Analysis Step {step_count}",
                    objective=current_query or "Perform exploratory data analysis.",
                    code=step_code,
                    chart=step_chart,
                    finding=step_finding,
                )
            )

    # Parse explicit payload steps if available
    if payload.get("steps"):
        explicit_steps = []
        for idx, st in enumerate(payload["steps"], 1):
            if isinstance(st, dict):
                if st.get("code"):
                    st["code"] = sanitize_code(st["code"])
                explicit_steps.append(AnalysisStep(stepNumber=idx, **st))
        if explicit_steps:
            steps = explicit_steps

    # If steps are empty, assemble from codeBlocks and charts
    if not steps:
        max_len = max(len(code_blocks), len(charts), 1)
        for idx in range(max_len):
            cb = code_blocks[idx] if idx < len(code_blocks) else None
            ch = charts[idx] if idx < len(charts) else None
            steps.append(
                AnalysisStep(
                    stepNumber=idx + 1,
                    title=cb.title if cb else f"Analysis Step {idx+1}",
                    objective=problem if idx == 0 else "Examine dataset distribution and relationships.",
                    code=cb.code if cb else None,
                    chart=ch,
                    finding=ch.takeaway if ch else ("Calculated key statistical distributions." if cb else None),
                )
            )

    if payload.get("codeBlocks"):
        for cb in payload["codeBlocks"]:
            if isinstance(cb, dict):
                cb["code"] = sanitize_code(cb.get("code", ""))
                code_blocks.append(CodeBlock(**cb))

    if payload.get("charts"):
        for ch in payload["charts"]:
            if isinstance(ch, dict):
                charts.append(ChartArtifact(**ch))

    if payload.get("findings"):
        for i, f in enumerate(payload["findings"], 1):
            if isinstance(f, str):
                findings.append(FindingItem(number=i, text=f))
            elif isinstance(f, dict):
                findings.append(FindingItem(**f))

    if payload.get("insights"):
        for ins in payload["insights"]:
            if isinstance(ins, dict):
                insights.append(InsightItem(**ins))
            elif isinstance(ins, str):
                insights.append(InsightItem(finding="Data observation", insight=ins))

    final_ans = payload.get("finalAnswer") or (
        f"The analysis confirmed key revenue drivers and statistical patterns in '{dataset_meta.name}'. "
        f"Across {len(steps)} distinct analytical steps, code execution outputs and visual charts demonstrated clear trends."
    )

    conclusion = payload.get("conclusion") or (
        f"The analytical investigation into '{dataset_meta.name}' successfully achieved the defined problem objectives. "
        "The overall trends provide strong data-backed evidence for analytical decision making."
    )

    return AnalysisReport(
        title=title,
        dataset=dataset_meta,
        problemStatement=problem,
        objectives=payload.get("objectives") or [problem],
        methodology=[],
        executiveSummary="",
        analysisSections=[],
        steps=steps,
        codeBlocks=code_blocks,
        charts=charts,
        findings=findings,
        insights=insights,
        finalAnswer=final_ans,
        conclusion=conclusion,
        metadata={
            "author": payload.get("author") or "Lumiq Analyst",
            "projectName": title,
            "generatedBy": "Lumiq AI",
            "exportVersion": "1.0",
        },
    )
