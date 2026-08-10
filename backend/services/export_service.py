import io
import textwrap
from datetime import datetime

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
)


def build_notebook(problem, user_code, solution, title="Coding Problem Export"):
    nb = new_notebook()
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    nb.cells = [
        new_markdown_cell(
            "# " + title + chr(10) + chr(10) + "*Exported on " + ts + "*"
        ),
        new_markdown_cell("## Problem Statement"),
        new_markdown_cell(problem),
        new_markdown_cell("## Your Code"),
        new_code_cell(user_code),
        new_markdown_cell("## Optimal / Provided Solution"),
        new_code_cell(solution),
    ]
    buf = io.StringIO()
    nbformat.write(nb, buf, version=4)
    return buf.getvalue().encode("utf-8")


def _styles():
    base = getSampleStyleSheet()
    h1 = ParagraphStyle(
        "EH1",
        parent=base["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#013e37"),
        spaceAfter=6,
    )
    h2 = ParagraphStyle(
        "EH2",
        parent=base["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#025f52"),
        spaceAfter=4,
    )
    body = ParagraphStyle(
        "EBody", parent=base["BodyText"], fontSize=10, leading=14, spaceAfter=6
    )
    code = ParagraphStyle(
        "ECode",
        fontName="Courier",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#1a1a2e"),
        backColor=colors.HexColor("#f4f4f8"),
        borderPadding=(4, 6, 4, 6),
        spaceAfter=8,
        alignment=TA_LEFT,
    )
    return h1, h2, body, code


def _code_block(source, style):
    wrapped = chr(10).join(
        textwrap.fill(line, width=90, subsequent_indent="    ", break_long_words=True)
        if len(line) > 90
        else line
        for line in source.splitlines()
    )
    return [Preformatted(wrapped, style), Spacer(1, 0.2 * cm)]


def build_pdf(problem, user_code, solution, title="Coding Problem Export"):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2 * cm,
        title=title,
    )
    h1, h2, body, code = _styles()
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    story = [
        Paragraph(title, h1),
        Paragraph("Exported on " + ts, body),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#013e37")),
        Spacer(1, 0.4 * cm),
        Paragraph("Problem Statement", h2),
        Paragraph(problem.replace(chr(10), "<br/>"), body),
        Spacer(1, 0.3 * cm),
        Paragraph("Your Code", h2),
        *_code_block(user_code, code),
        Spacer(1, 0.3 * cm),
        Paragraph("Optimal / Provided Solution", h2),
        *_code_block(solution, code),
    ]
    doc.build(story)
    return buf.getvalue()


def _result_text(content) -> str:
    """Extract a plain-text summary from an assistant message's content field."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        if content.get("narrative"):
            return content["narrative"]
        if content.get("type") == "text" and content.get("data") is not None:
            return str(content["data"])
        if content.get("type") in ("chart", "plotly_chart", "image_chart"):
            return f"[{content['type']} — chart output]"
        if content.get("type") == "table":
            rows = content.get("data", [])
            return f"[Table — {len(rows)} rows]"
        if content.get("type") == "swarm_dashboard":
            cfg = content.get("dashboard_config", {})
            return cfg.get("narrative_summary") or "[Swarm dashboard output]"
    return str(content)


def build_conversation_notebook(
    messages: list, filename: str = "", title: str = "Analysis Export"
) -> bytes:
    """Build a Jupyter notebook from the full chat message history."""
    nb = new_notebook()
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    cells = [
        new_markdown_cell(f"# {title}\n\n*Dataset: {filename}*  \n*Exported on {ts}*"),
    ]

    turn = 0
    for msg in messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        code = msg.get("code", "")

        if role == "user":
            turn += 1
            cells.append(
                new_markdown_cell(f"---\n## Turn {turn} — Question\n\n{content}")
            )
        elif role == "assistant":
            if code:
                cells.append(new_markdown_cell("### Generated Code"))
                cells.append(new_code_cell(code))
            result = _result_text(content)
            if result:
                cells.append(new_markdown_cell(f"### Result\n\n{result}"))

    nb.cells = cells
    buf = io.StringIO()
    nbformat.write(nb, buf, version=4)
    return buf.getvalue().encode("utf-8")


def build_conversation_pdf(
    messages: list, filename: str = "", title: str = "Analysis Export"
) -> bytes:
    """Build a PDF from the full chat message history."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2 * cm,
        title=title,
    )
    h1, h2, body, code = _styles()
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    story = [
        Paragraph(title, h1),
        Paragraph(f"Dataset: {filename}  |  Exported on {ts}", body),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#013e37")),
        Spacer(1, 0.4 * cm),
    ]

    turn = 0
    for msg in messages:
        role = msg.get("role", "")
        content = msg.get("content", "")
        code_src = msg.get("code", "")

        if role == "user":
            turn += 1
            story += [
                Paragraph(f"Turn {turn} — Question", h2),
                Paragraph(str(content).replace("\n", "<br/>"), body),
                Spacer(1, 0.2 * cm),
            ]
        elif role == "assistant":
            if code_src:
                story += [Paragraph("Generated Code", h2), *_code_block(code_src, code)]
            result = _result_text(content)
            if result:
                story += [
                    Paragraph("Result", h2),
                    Paragraph(result.replace("\n", "<br/>"), body),
                ]
            story.append(Spacer(1, 0.3 * cm))

    doc.build(story)
    return buf.getvalue()
