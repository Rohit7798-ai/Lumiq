import io
import os
import json
import base64
import zipfile
import textwrap
from datetime import datetime
from typing import Optional

import nbformat
from nbformat.v4 import new_notebook, new_markdown_cell, new_code_cell

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Preformatted,
    HRFlowable,
    Table,
    TableStyle,
    Image as RLImage,
    KeepTogether,
    PageBreak,
)
from reportlab.pdfgen import canvas
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY

from services.analysis_report import AnalysisReport, ExportConfig, ExportPreview, sanitize_code


# ── NumberedCanvas for Page X of Y & Running Headers ─────────────────────────
class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        # Skip header and footer on cover page (Page 1)
        if self._pageNumber == 1:
            return

        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#555951"))

        # Running Header
        self.drawString(2 * cm, 28 * cm, "LUMIQ  |  Analysis Report")
        self.setStrokeColor(colors.HexColor("#d0d7de"))
        self.setLineWidth(0.5)
        self.line(2 * cm, 27.8 * cm, 19 * cm, 27.8 * cm)

        # Running Footer
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(19 * cm, 1.2 * cm, page_str)
        self.drawString(2 * cm, 1.2 * cm, "Lumiq Analysis Platform")
        self.line(2 * cm, 1.5 * cm, 19 * cm, 1.5 * cm)

        self.restoreState()


# ── ReportLab Custom Styles ──────────────────────────────────────────────────
def _create_report_styles():
    styles = getSampleStyleSheet()
    
    dark_primary = colors.HexColor("#141613")
    accent_teal = colors.HexColor("#025f52")
    text_dark = colors.HexColor("#1e201d")
    text_muted = colors.HexColor("#555951")

    cover_brand = ParagraphStyle(
        "CoverBrand",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=14,
        textColor=accent_teal,
        spaceAfter=15,
        alignment=TA_LEFT,
    )

    cover_title = ParagraphStyle(
        "CoverTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=26,
        leading=32,
        textColor=dark_primary,
        alignment=TA_LEFT,
        spaceAfter=15,
    )

    cover_meta = ParagraphStyle(
        "CoverMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=16,
        textColor=text_muted,
        alignment=TA_LEFT,
        spaceAfter=24,
    )

    sec_number = ParagraphStyle(
        "SecNumber",
        fontName="Helvetica-Bold",
        fontSize=24,
        leading=28,
        textColor=accent_teal,
        spaceBefore=14,
        spaceAfter=2,
        keepWithNext=True,
    )

    h1 = ParagraphStyle(
        "ReportH1",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=18,
        textColor=dark_primary,
        spaceBefore=2,
        spaceAfter=10,
        keepWithNext=True,
    )

    h2 = ParagraphStyle(
        "ReportH2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=15,
        textColor=accent_teal,
        spaceBefore=10,
        spaceAfter=4,
        keepWithNext=True,
    )

    body = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        textColor=text_dark,
        spaceAfter=8,
        alignment=TA_LEFT,
    )

    bullet = ParagraphStyle(
        "ReportBullet",
        parent=body,
        leftIndent=12,
        bulletIndent=4,
        spaceAfter=4,
    )

    code_style = ParagraphStyle(
        "ReportCode",
        fontName="Courier",
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#1a1a2e"),
        backColor=colors.HexColor("#f4f4f8"),
        borderPadding=(6, 8, 6, 8),
        spaceAfter=8,
        alignment=TA_LEFT,
    )

    return {
        "cover_brand": cover_brand,
        "cover_title": cover_title,
        "cover_meta": cover_meta,
        "sec_number": sec_number,
        "h1": h1,
        "h2": h2,
        "body": body,
        "bullet": bullet,
        "code": code_style,
    }


def _wrap_code(source: str, width: int = 95) -> str:
    if not source:
        return ""
    lines = source.splitlines()
    wrapped = []
    for line in lines:
        if len(line) > width:
            wrapped.append(textwrap.fill(line, width=width, subsequent_indent="    ", break_long_words=True))
        else:
            wrapped.append(line)
    return "\n".join(wrapped)


# ── 1. PROFESSIONAL STEP-BY-STEP PDF REPORT GENERATOR ────────────────────────
def generate_pdf(report: AnalysisReport, config: ExportConfig) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2 * cm,
        title=config.reportTitle or report.title,
    )

    s = _create_report_styles()
    story = []
    title = config.reportTitle or report.title
    author = config.author or report.metadata.get("author", "Lumiq Analyst")

    # ── COVER PAGE ──
    story.append(Spacer(1, 4 * cm))
    story.append(Paragraph("LUMIQ", s["cover_brand"]))
    story.append(Paragraph("DATA ANALYSIS REPORT", s["h2"]))
    story.append(Paragraph(title, s["cover_title"]))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#025f52"), spaceAfter=20))
    story.append(
        Paragraph(
            f"<b>Dataset:</b> {report.dataset.name}<br/>"
            f"<b>Prepared by:</b> {author}<br/>"
            f"<b>Generated:</b> {report.createdAt}",
            s["cover_meta"],
        )
    )
    story.append(PageBreak())

    section_idx = 1

    # ── 01. PROBLEM STATEMENT ──
    sec_num_str = f"{section_idx:02d}"
    story.append(Paragraph(sec_num_str, s["sec_number"]))
    story.append(Paragraph("PROBLEM STATEMENT", s["h1"]))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#d0d7de"), spaceAfter=12))
    story.append(Paragraph(report.problemStatement, s["body"]))
    story.append(Spacer(1, 0.6 * cm))

    # ── 02..N. ANALYSIS STEPS ──
    fig_count = 0
    steps = report.steps if report.steps else []

    for step_i, step in enumerate(steps, 1):
        section_idx += 1
        sec_num_str = f"{section_idx:02d}"
        
        step_flowables = [
            Paragraph(sec_num_str, s["sec_number"]),
            Paragraph(f"ANALYSIS STEP {step_i}: {step.title.upper()}", s["h1"]),
            HRFlowable(width="100%", thickness=1, color=colors.HexColor("#d0d7de"), spaceAfter=10),
        ]

        if step.objective:
            step_flowables.append(Paragraph("Objective", s["h2"]))
            step_flowables.append(Paragraph(step.objective, s["body"]))

        if config.includeCode and step.code:
            step_flowables.append(Paragraph("Python Code", s["h2"]))
            clean_code = _wrap_code(sanitize_code(step.code))
            step_flowables.append(Preformatted(clean_code, s["code"]))

        if step.explanation:
            step_flowables.append(Paragraph(step.explanation, s["body"]))

        if config.includeCharts and step.chart:
            fig_count += 1
            fig_title = step.chart.title if step.chart.title else f"Chart #{fig_count}"
            step_flowables.append(Paragraph("Visualization", s["h2"]))
            step_flowables.append(Paragraph(f"<b>Figure {fig_count:02d}.</b> {fig_title}", s["body"]))

            if step.chart.image and isinstance(step.chart.image, str) and step.chart.image.startswith("data:image"):
                try:
                    img_data = base64.b64decode(step.chart.image.split(",")[1])
                    img_buf = io.BytesIO(img_data)
                    rl_img = RLImage(img_buf, width=14 * cm, height=8 * cm)
                    step_flowables.append(Spacer(1, 0.2 * cm))
                    step_flowables.append(rl_img)
                    step_flowables.append(Spacer(1, 0.2 * cm))
                except Exception:
                    pass

        if step.finding:
            step_flowables.append(Paragraph("Finding", s["h2"]))
            step_flowables.append(Paragraph(step.finding, s["body"]))

        step_flowables.append(Spacer(1, 0.6 * cm))
        story.append(KeepTogether(step_flowables))

    # ── FINAL SECTION: SOLUTION SUMMARY ──
    section_idx += 1
    sec_num_str = f"{section_idx:02d}"

    summary_flowables = [
        Paragraph(sec_num_str, s["sec_number"]),
        Paragraph("SOLUTION SUMMARY", s["h1"]),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#025f52"), spaceAfter=12),
    ]

    # Key Findings
    if report.findings:
        summary_flowables.append(Paragraph("Key Findings", s["h2"]))
        for f in report.findings:
            summary_flowables.append(Paragraph(f"• {f.text}", s["bullet"]))
        summary_flowables.append(Spacer(1, 0.3 * cm))

    # Final Answer
    if report.finalAnswer:
        summary_flowables.append(Paragraph("Final Answer", s["h2"]))
        summary_flowables.append(Paragraph(report.finalAnswer, s["body"]))
        summary_flowables.append(Spacer(1, 0.3 * cm))

    # Conclusion
    if report.conclusion:
        summary_flowables.append(Paragraph("Conclusion", s["h2"]))
        summary_flowables.append(Paragraph(report.conclusion, s["body"]))

    story.append(KeepTogether(summary_flowables))

    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()


# ── 2. JUPYTER NOTEBOOK GENERATOR ─────────────────────────────────────────────
def generate_notebook(report: AnalysisReport, config: ExportConfig) -> bytes:
    nb = new_notebook()
    cells = []
    title = config.reportTitle or report.title
    author = config.author or report.metadata.get("author", "Lumiq Analyst")

    # Header Markdown
    cells.append(
        new_markdown_cell(
            f"# {title}\n\n"
            f"**Dataset:** `{report.dataset.name}`  \n"
            f"**Author:** {author}  \n"
            f"**Generated by:** Lumiq AI Platform  \n"
            f"**Export Date:** {report.createdAt}"
        )
    )

    # Problem Statement
    cells.append(new_markdown_cell(f"## 1. Problem Statement\n\n{report.problemStatement}"))

    # Environment Setup
    if config.includeCode:
        cells.append(new_markdown_cell("## 2. Environment Setup"))
        cells.append(
            new_code_cell(
                f"# Import standard analysis packages\n"
                f"import pandas as pd\n"
                f"import numpy as np\n"
                f"import matplotlib.pyplot as plt\n"
                f"import seaborn as sns\n\n"
                f"# Load dataset\n"
                f"df = pd.read_csv('{report.dataset.name}')\n"
                f"df.head()"
            )
        )

    # Analysis Steps
    steps = report.steps if report.steps else []
    for idx, step in enumerate(steps, 1):
        cells.append(new_markdown_cell(f"## Step {idx}: {step.title}\n\n{step.objective}"))
        if config.includeCode and step.code:
            clean_code = sanitize_code(step.code)
            c_cell = new_code_cell(clean_code)
            cells.append(c_cell)
        if step.finding:
            cells.append(new_markdown_cell(f"**Finding:** {step.finding}"))

    # Solution Summary
    summary_md = "## Solution Summary\n\n"
    if report.findings:
        summary_md += "### Key Findings\n\n"
        for f in report.findings:
            summary_md += f"- {f.text}\n"
        summary_md += "\n"

    if report.finalAnswer:
        summary_md += f"### Final Answer\n\n{report.finalAnswer}\n\n"

    if report.conclusion:
        summary_md += f"### Conclusion\n\n{report.conclusion}"

    cells.append(new_markdown_cell(summary_md))

    nb.cells = cells
    nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
    nb.metadata["language_info"] = {"name": "python"}

    buf = io.StringIO()
    nbformat.write(nb, buf, version=4)
    return buf.getvalue().encode("utf-8")


# ── 3. COMPLETE ANALYSIS PACKAGE (.ZIP) GENERATOR ────────────────────────────
def generate_package(report: AnalysisReport, config: ExportConfig, dataset_bytes: Optional[bytes] = None) -> bytes:
    zip_buf = io.BytesIO()

    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # 1. Generate Notebook
        nb_bytes = generate_notebook(report, config)
        zf.writestr("analysis.ipynb", nb_bytes)

        # 2. Generate PDF
        pdf_bytes = generate_pdf(report, config)
        zf.writestr("report.pdf", pdf_bytes)

        # 3. Save Charts
        fig_count = 0
        for step in report.steps:
            if step.chart and step.chart.image and isinstance(step.chart.image, str) and step.chart.image.startswith("data:image"):
                fig_count += 1
                try:
                    img_bytes = base64.b64decode(step.chart.image.split(",")[1])
                    zf.writestr(f"charts/figure_{fig_count:02d}.png", img_bytes)
                except Exception:
                    pass

        # 4. Generate README.md
        readme_text = (
            f"# {report.title}\n\n"
            f"Generated with Lumiq Data Intelligence Platform on {report.createdAt}.\n\n"
            f"## Files in this package\n\n"
            f"- `analysis.ipynb`: Complete, reproducible Jupyter Notebook with Python code cells.\n"
            f"- `report.pdf`: Step-by-step PDF analysis report.\n"
            f"- `charts/`: Folder containing extracted visualization figures.\n"
            f"- `data/`: Dataset folder (if included).\n\n"
            f"## Usage Instructions\n\n"
            f"1. Open `analysis.ipynb` in VS Code or JupyterLab.\n"
            f"2. Ensure `{report.dataset.name}` is placed in the working directory.\n"
            f"3. Run cells sequentially to reproduce outputs.\n"
        )
        zf.writestr("README.md", readme_text)

        # 5. Dataset file if requested and present
        if config.includeDatasetFile and dataset_bytes:
            zf.writestr(f"data/{report.dataset.name}", dataset_bytes)

    return zip_buf.getvalue()


# ── 4. COMPUTE PREVIEW METRICS ───────────────────────────────────────────────
def compute_export_preview(report: AnalysisReport, config: ExportConfig) -> ExportPreview:
    title = config.reportTitle or report.title
    steps = report.steps if report.steps else []
    sections_count = 1 + len(steps) + 1  # problem statement + steps + summary
    charts_count = sum(1 for s in steps if s.chart)
    code_blocks_count = sum(1 for s in steps if s.code)
    tables_count = 1 if (config.includeDatasetSummary and report.dataset and report.dataset.columns) else 0
    findings_count = sum(1 for s in steps if s.finding) + len(report.findings)

    est_pages = 1  # cover
    est_pages += 1  # problem statement
    est_pages += int(charts_count * 0.7) + int(code_blocks_count * 0.4)
    est_pages = max(2, est_pages)

    est_cells = 3 + (code_blocks_count * 2) + charts_count + 2

    return ExportPreview(
        reportTitle=title,
        sectionsCount=sections_count,
        chartsCount=charts_count,
        codeBlocksCount=code_blocks_count,
        tablesCount=tables_count,
        findingsCount=findings_count,
        estimatedPdfPages=est_pages,
        estimatedNotebookCells=est_cells,
    )


# ── Legacy Helpers for backwards compatibility ────────────────────────────────
def build_notebook(problem: str, user_code: str, solution: str, title: str = 'Coding Problem Export') -> bytes:
    nb = new_notebook()
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    nb.cells = [
        new_markdown_cell('# ' + title + '\n\n*Exported on ' + ts + '*'),
        new_markdown_cell('## Problem Statement'),
        new_markdown_cell(problem),
        new_markdown_cell('## Your Code'),
        new_code_cell(user_code),
        new_markdown_cell('## Optimal / Provided Solution'),
        new_code_cell(solution),
    ]
    buf = io.StringIO()
    nbformat.write(nb, buf, version=4)
    return buf.getvalue().encode('utf-8')


def build_pdf(problem: str, user_code: str, solution: str, title: str = 'Coding Problem Export') -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2.5*cm, bottomMargin=2*cm, title=title)
    s = _create_report_styles()
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    story = [
        Paragraph(title, s["h1"]),
        Paragraph('Exported on ' + ts, s["body"]),
        HRFlowable(width='100%', thickness=1, color=colors.HexColor('#025f52')),
        Spacer(1, 0.4*cm),
        Paragraph('Problem Statement', s["h2"]),
        Paragraph(problem.replace('\n', '<br/>'), s["body"]),
        Spacer(1, 0.3*cm),
        Paragraph('Your Code', s["h2"]),
        Preformatted(_wrap_code(user_code), s["code"]),
        Spacer(1, 0.3*cm),
        Paragraph('Optimal / Provided Solution', s["h2"]),
        Preformatted(_wrap_code(solution), s["code"]),
    ]
    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if content.get('narrative'):
            return content['narrative']
        if content.get('type') == 'text' and content.get('data') is not None:
            return str(content['data'])
        if content.get('type') in ('chart', 'plotly_chart', 'image_chart'):
            return f"[{content['type']} — chart output]"
        if content.get('type') == 'table':
            rows = content.get('data', [])
            return f"[Table — {len(rows)} rows]"
        if content.get('type') == 'swarm_dashboard':
            cfg = content.get('dashboard_config', {})
            return cfg.get('narrative_summary') or '[Swarm dashboard output]'
    return str(content)


def build_conversation_notebook(messages: list, filename: str = '', title: str = 'Analysis Export') -> bytes:
    nb = new_notebook()
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
    cells = [
        new_markdown_cell(f'# {title}\n\n*Dataset: {filename}*  \n*Exported on {ts}*'),
    ]

    turn = 0
    for msg in messages:
        role = msg.get('role', '')
        content = msg.get('content', '')
        code = msg.get('code', '')

        if role == 'user':
            turn += 1
            cells.append(new_markdown_cell(f'---\n## Turn {turn} — Question\n\n{content}'))
        elif role == 'assistant':
            if code:
                cells.append(new_markdown_cell('### Generated Code'))
                cells.append(new_code_cell(code))
            result = _result_text(content)
            if result:
                cells.append(new_markdown_cell(f'### Result\n\n{result}'))

    nb.cells = cells
    buf = io.StringIO()
    nbformat.write(nb, buf, version=4)
    return buf.getvalue().encode('utf-8')


def build_conversation_pdf(messages: list, filename: str = '', title: str = 'Analysis Export') -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2.5*cm, bottomMargin=2*cm, title=title)
    s = _create_report_styles()
    ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')

    story = [
        Paragraph(title, s["h1"]),
        Paragraph(f'Dataset: {filename}  |  Exported on {ts}', s["body"]),
        HRFlowable(width='100%', thickness=1, color=colors.HexColor('#025f52')),
        Spacer(1, 0.4*cm),
    ]

    turn = 0
    for msg in messages:
        role = msg.get('role', '')
        content = msg.get('content', '')
        code_src = msg.get('code', '')

        if role == 'user':
            turn += 1
            story += [
                Paragraph(f'Turn {turn} — Question', s["h2"]),
                Paragraph(str(content).replace('\n', '<br/>'), s["body"]),
                Spacer(1, 0.2*cm),
            ]
        elif role == 'assistant':
            if code_src:
                story += [Paragraph('Generated Code', s["h2"]), Preformatted(_wrap_code(code_src), s["code"])]
            result = _result_text(content)
            if result:
                story += [
                    Paragraph('Result', s["h2"]),
                    Paragraph(result.replace('\n', '<br/>'), s["body"]),
                ]
            story.append(Spacer(1, 0.3*cm))

    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()
