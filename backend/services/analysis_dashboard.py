"""
Analysis Dashboard Generator
-----------------------------
Takes accumulated analysis artifacts (charts, tables, insights, KPIs) from the
user's chat/analysis session and synthesizes them into a comprehensive dashboard
configuration ready for the premium frontend component.
"""

import json
import os
import traceback
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px

from services.ai_engine import _call_nim
from services.code_executor import clean_value, wrap_plotly_fig
from services.csv_utils import smart_read_csv


def _is_hashable_series(series: pd.Series) -> bool:
    """Check if the series contains only hashable elements (no lists/dicts)."""
    try:
        series.dropna().head(50).unique()
        return True
    except (TypeError, ValueError):
        return False


def _safe_nunique(series: pd.Series, dropna: bool = True) -> int:
    """Safely calculate nunique, handling unhashable types like lists/dicts."""
    if _is_hashable_series(series):
        try:
            return int(series.nunique(dropna=dropna))
        except (TypeError, ValueError):
            pass
    try:
        return int(series.astype(str).nunique(dropna=dropna))
    except Exception:
        return 0


# ── System Prompt for Executive Summary ──────────────────────────────────
_SYS_EXEC_SUMMARY = """\
You are a world-class Senior Business Intelligence Consultant presenting to a C-level executive board.

Given a dataset schema, computed KPIs, and a collection of analysis artifacts (charts, tables, text insights) produced during an analyst's session, produce a comprehensive executive dashboard briefing.

Return EXACTLY a JSON object with this schema (no markdown fences):
{
  "executive_summary": "<3-5 sentence high-level business narrative synthesizing ALL findings. Cover key performance, trends, anomalies, and strategic implications.>",
  "kpi_cards": [
    {
      "label": "<KPI name, e.g. 'Total Revenue', 'Avg Order Value'>",
      "value": "<formatted value string, e.g. '$1.2M', '4,523', '23.5%'>",
      "trend": "<'up' | 'down' | 'stable'>",
      "trend_value": "<e.g. '+12.3%', '-5.1%', '0%'>",
      "color": "<'blue' | 'emerald' | 'purple' | 'amber' | 'pink' | 'red'>",
      "description": "<one-line description of what this KPI measures>"
    }
  ],
  "insights": [
    {
      "category": "<'trend' | 'anomaly' | 'opportunity' | 'risk' | 'correlation'>",
      "severity": "<'high' | 'medium' | 'low'>",
      "title": "<short insight title>",
      "description": "<detailed explanation of the insight>",
      "recommendation": "<actionable next step>"
    }
  ],
  "recommendations": [
    "<actionable business recommendation based on findings>"
  ]
}

Generate 4-6 KPI cards, 5-8 insights, and 3-5 recommendations.
Base everything on the ACTUAL analysis results provided — do not invent data or metrics not found in the artifacts.
"""


# ── System Prompt for Additional Chart Suggestions ───────────────────────
_SYS_CHART_GAPS = """\
You are an expert Data Visualization Consultant.

Given a dataset schema and a list of existing visualizations, identify 2-3 ADDITIONAL visualizations that would complete a comprehensive dashboard.

For each missing visualization, return a brief specification.

Return EXACTLY a JSON array (no markdown fences):
[
  {
    "chart_type": "<'bar' | 'line' | 'pie' | 'scatter' | 'heatmap' | 'histogram' | 'area'>",
    "title": "<descriptive chart title>",
    "description": "<what this chart would show>",
    "x_column": "<column name for x-axis or category, or null>",
    "y_column": "<column name for y-axis or value, or null>",
    "group_column": "<column name for grouping/color, or null>"
  }
]
"""


async def generate_analysis_dashboard(
    file_path: str, artifacts: list[dict[str, Any]]
) -> dict[str, Any]:
    """
    Main entry point. Takes a file path and accumulated analysis artifacts,
    returns a complete dashboard configuration.
    """
    if not os.path.exists(file_path):
        return {"error": "Dataset file not found"}

    try:
        # 1. Load the dataset
        df = smart_read_csv(file_path)
        if df.empty:
            return {"error": "Dataset is empty"}

        total_rows = len(df)
        columns = df.columns.tolist()
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        categorical_cols = [
            col
            for col in df.select_dtypes(include=["object", "category"]).columns
            if _is_hashable_series(df[col])
        ]

        # 2. Build schema representation
        schema_info = []
        for col in df.columns:
            dtype = str(df[col].dtype)
            n_unique = _safe_nunique(df[col], dropna=True)
            samples = df[col].dropna().head(2).tolist()
            sample_str = ", ".join(repr(s) for s in samples) if samples else "—"
            schema_info.append(
                f"{col} ({dtype}): unique={n_unique}, samples=[{sample_str}]"
            )
        schema_summary = "\n".join(schema_info)

        # 3. Compute base KPIs from the raw data
        base_kpis = _compute_base_kpis(df, numeric_cols, categorical_cols)

        # 4. Extract artifact summaries for the LLM
        artifact_summaries = _summarize_artifacts(artifacts)

        # 5. Generate AI executive summary + structured insights
        ai_dashboard = await _generate_ai_dashboard_config(
            schema_summary, base_kpis, artifact_summaries
        )

        # 6. Build dashboard sections from artifacts
        sections = _build_dashboard_sections(
            artifacts, df, numeric_cols, categorical_cols
        )

        # 7. Build filter configuration
        filter_config = _build_filter_config(df, columns, categorical_cols)

        # 8. Generate supplementary charts to fill gaps
        supplementary_charts = await _generate_supplementary_charts(
            df, schema_summary, artifacts, numeric_cols, categorical_cols
        )
        if supplementary_charts:
            sections.append(
                {
                    "id": "supplementary",
                    "title": "Additional Analysis",
                    "description": "Auto-generated visualizations to complement your analysis",
                    "widgets": supplementary_charts,
                }
            )

        # 9. Assemble the final dashboard payload
        payload = {
            "executiveSummary": ai_dashboard.get("executive_summary", ""),
            "kpiCards": ai_dashboard.get("kpi_cards", []),
            "insights": ai_dashboard.get("insights", []),
            "recommendations": ai_dashboard.get("recommendations", []),
            "sections": sections,
            "filterConfig": filter_config,
            "metadata": {
                "totalRows": total_rows,
                "totalColumns": len(columns),
                "numericColumns": len(numeric_cols),
                "categoricalColumns": len(categorical_cols),
                "artifactCount": len(artifacts),
                "columns": columns,
            },
        }

        return clean_value(payload)

    except Exception as e:
        error_msg = traceback.format_exc()
        print(f"[ERROR] generate_analysis_dashboard failed: {e}\n{error_msg}")
        return {"error": str(e), "traceback": error_msg}


# ── Internal Helpers ─────────────────────────────────────────────────────


def _compute_base_kpis(
    df: pd.DataFrame, numeric_cols: list[str], categorical_cols: list[str]
) -> dict[str, Any]:
    """Compute basic KPIs directly from the dataset."""
    kpis: dict[str, Any] = {
        "total_records": len(df),
        "total_columns": len(df.columns),
        "numeric_columns": len(numeric_cols),
        "categorical_columns": len(categorical_cols),
    }

    # Add summary stats for each numeric column
    for col in numeric_cols[:8]:  # limit to first 8
        try:
            kpis[f"{col}_sum"] = float(df[col].sum())
            kpis[f"{col}_mean"] = float(df[col].mean())
            kpis[f"{col}_min"] = float(df[col].min())
            kpis[f"{col}_max"] = float(df[col].max())
        except Exception:
            pass

    # Add category counts
    for col in categorical_cols[:4]:
        try:
            kpis[f"{col}_unique_count"] = int(df[col].nunique())
            top = df[col].value_counts().head(3).to_dict()
            kpis[f"{col}_top3"] = {str(k): int(v) for k, v in top.items()}
        except Exception:
            pass

    return kpis


def _summarize_artifacts(artifacts: list[dict[str, Any]]) -> str:
    """Create a compact text summary of all analysis artifacts for the LLM."""
    lines = []
    for i, art in enumerate(artifacts, 1):
        art_type = art.get("type", "unknown")
        title = art.get("title", "Untitled")
        narrative = art.get("narrative", "")
        query = art.get("query", "")

        line = f'Artifact {i} [{art_type}]: "{title}"'
        if query:
            line += f' (Query: "{query}")'
        if narrative:
            # Truncate long narratives
            narr = narrative[:300] + "..." if len(narrative) > 300 else narrative
            line += f"\n   Insight: {narr}"

        # For tables, include column names
        if art_type == "table" and isinstance(art.get("data"), list) and art["data"]:
            cols = list(art["data"][0].keys())
            line += f"\n   Columns: {', '.join(cols[:10])}"

        lines.append(line)

    return "\n\n".join(lines) if lines else "No analysis artifacts available."


async def _generate_ai_dashboard_config(
    schema: str, base_kpis: dict[str, Any], artifact_summaries: str
) -> dict[str, Any]:
    """Use LLM to generate executive summary, KPI cards, and insights."""
    prompt = f"""\
DATASET SCHEMA:
{schema}

BASE DATASET STATISTICS:
{json.dumps(base_kpis, indent=2, default=str)}

ANALYSIS ARTIFACTS FROM SESSION:
{artifact_summaries}

Generate the executive dashboard briefing based on ALL the above information.
"""
    try:
        response_text = await _call_nim(
            _SYS_EXEC_SUMMARY, prompt, max_tokens=2000, role="statistician"
        )
        response_text = response_text.replace("```json", "").replace("```", "").strip()
        result = json.loads(response_text)
        return result
    except Exception as e:
        print(f"[WARNING] AI dashboard config generation failed: {e}")
        # Return fallback structure
        return {
            "executive_summary": (
                f"Analysis session completed with {len(base_kpis)} computed metrics "
                f"across a dataset of {base_kpis.get('total_records', 0)} records. "
                "Review the charts and insights below for detailed findings."
            ),
            "kpi_cards": [
                {
                    "label": "Total Records",
                    "value": f"{base_kpis.get('total_records', 0):,}",
                    "trend": "stable",
                    "trend_value": "0%",
                    "color": "blue",
                    "description": "Total rows in the dataset",
                },
                {
                    "label": "Data Dimensions",
                    "value": str(base_kpis.get("total_columns", 0)),
                    "trend": "stable",
                    "trend_value": "0%",
                    "color": "purple",
                    "description": "Total columns/attributes",
                },
                {
                    "label": "Numeric Fields",
                    "value": str(base_kpis.get("numeric_columns", 0)),
                    "trend": "stable",
                    "trend_value": "0%",
                    "color": "emerald",
                    "description": "Quantitative columns available",
                },
                {
                    "label": "Categories",
                    "value": str(base_kpis.get("categorical_columns", 0)),
                    "trend": "stable",
                    "trend_value": "0%",
                    "color": "amber",
                    "description": "Categorical columns available",
                },
            ],
            "insights": [
                {
                    "category": "trend",
                    "severity": "medium",
                    "title": "Analysis Complete",
                    "description": "All analysis artifacts have been compiled into this dashboard.",
                    "recommendation": "Review each section for detailed findings.",
                }
            ],
            "recommendations": [
                "Review all generated visualizations for data-driven decision making.",
                "Consider drilling into anomalies identified during analysis.",
                "Export this dashboard for stakeholder presentations.",
            ],
        }


def _build_dashboard_sections(
    artifacts: list[dict[str, Any]],
    df: pd.DataFrame,
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> list[dict[str, Any]]:
    """Organize artifacts into logical dashboard sections."""
    sections: list[dict[str, Any]] = []

    # Group artifacts by type
    charts = []
    tables = []
    text_insights = []
    images = []

    for art in artifacts:
        art_type = art.get("type", "text")
        widget = {
            "id": art.get(
                "id", f"widget-{len(charts) + len(tables) + len(text_insights)}"
            ),
            "type": art_type,
            "title": art.get("title", "Analysis Result"),
            "narrative": art.get("narrative", ""),
            "query": art.get("query", ""),
            "data": art.get("data"),
            "option": art.get("option"),
            "html": art.get("html"),
            "image": art.get("image"),
            "w": 6,  # default half-width
            "h": 420,
        }

        if art_type in ("chart", "plotly_chart"):
            widget["w"] = 6
            widget["h"] = 420
            charts.append(widget)
        elif art_type == "image_chart":
            widget["w"] = 6
            widget["h"] = 450
            images.append(widget)
        elif art_type == "table":
            widget["w"] = 12
            widget["h"] = 350
            tables.append(widget)
        else:
            widget["w"] = 4
            widget["h"] = 200
            text_insights.append(widget)

    # Build sections
    if charts or images:
        all_viz = charts + images
        # Make first chart full-width for hero position
        if all_viz:
            all_viz[0]["w"] = 12
            all_viz[0]["h"] = 480
        sections.append(
            {
                "id": "visualizations",
                "title": "Analysis Visualizations",
                "description": "Charts and plots generated during your analysis session",
                "widgets": all_viz,
            }
        )

    if tables:
        sections.append(
            {
                "id": "data-tables",
                "title": "Data Tables & Rankings",
                "description": "Detailed data tables from your queries",
                "widgets": tables,
            }
        )

    if text_insights:
        sections.append(
            {
                "id": "text-insights",
                "title": "Key Findings",
                "description": "Text-based insights and calculations",
                "widgets": text_insights,
            }
        )

    # Add a correlation heatmap section if enough numeric columns
    if len(numeric_cols) >= 3:
        try:
            corr_matrix = df[numeric_cols[:8]].corr(numeric_only=True)
            corr_data = []
            cols_list = corr_matrix.columns.tolist()
            for i, row_name in enumerate(cols_list):
                for j, col_name in enumerate(cols_list):
                    val = float(corr_matrix.iloc[i, j])
                    if not (np.isnan(val) or np.isinf(val)):
                        corr_data.append([j, i, round(val, 3)])

            heatmap_option = {
                "tooltip": {"position": "top"},
                "grid": {
                    "left": "15%",
                    "right": "5%",
                    "bottom": "15%",
                    "top": "5%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "category",
                    "data": cols_list,
                    "splitArea": {"show": True},
                    "axisLabel": {"rotate": 30, "fontSize": 10},
                },
                "yAxis": {
                    "type": "category",
                    "data": cols_list,
                    "splitArea": {"show": True},
                    "axisLabel": {"fontSize": 10},
                },
                "visualMap": {
                    "min": -1,
                    "max": 1,
                    "calculable": True,
                    "orient": "horizontal",
                    "left": "center",
                    "bottom": "0%",
                    "inRange": {"color": ["#ef4444", "#fbbf24", "#22c55e"]},
                },
                "series": [
                    {
                        "name": "Correlation",
                        "type": "heatmap",
                        "data": corr_data,
                        "label": {"show": True, "fontSize": 9},
                        "emphasis": {
                            "itemStyle": {
                                "shadowBlur": 10,
                                "shadowColor": "rgba(0,0,0,0.5)",
                            }
                        },
                    }
                ],
            }

            sections.append(
                {
                    "id": "correlation",
                    "title": "Correlation Analysis",
                    "description": "Correlation matrix of numeric variables",
                    "widgets": [
                        {
                            "id": "corr-heatmap",
                            "type": "chart",
                            "title": "Variable Correlation Heatmap",
                            "narrative": "Heatmap showing pairwise correlations between numeric variables. Green indicates positive correlation, red indicates negative.",
                            "option": heatmap_option,
                            "w": 12,
                            "h": 500,
                        }
                    ],
                }
            )
        except Exception as e:
            print(f"[WARNING] Correlation heatmap failed: {e}")

    # Add distribution section — histogram of first numeric column
    if numeric_cols:
        try:
            col = numeric_cols[0]
            hist_values, bin_edges = np.histogram(
                df[col].dropna().values, bins=min(30, max(10, len(df) // 20))
            )
            bin_labels = [
                f"{round(bin_edges[i], 2)}-{round(bin_edges[i + 1], 2)}"
                for i in range(len(bin_edges) - 1)
            ]

            dist_option = {
                "tooltip": {"trigger": "axis"},
                "grid": {
                    "left": "5%",
                    "right": "5%",
                    "bottom": "12%",
                    "top": "10%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "category",
                    "data": bin_labels,
                    "axisLabel": {"rotate": 30, "fontSize": 9},
                },
                "yAxis": {"type": "value", "name": "Frequency"},
                "series": [
                    {
                        "name": col,
                        "type": "bar",
                        "data": [int(v) for v in hist_values],
                        "itemStyle": {"color": "#a78bfa", "borderRadius": [4, 4, 0, 0]},
                    }
                ],
            }

            sections.append(
                {
                    "id": "distribution",
                    "title": "Data Distribution",
                    "description": f"Frequency distribution of '{col}'",
                    "widgets": [
                        {
                            "id": "dist-histogram",
                            "type": "chart",
                            "title": f"Distribution of {col}",
                            "narrative": f"Histogram showing the frequency distribution of {col} across {len(bin_labels)} bins.",
                            "option": dist_option,
                            "w": 12,
                            "h": 400,
                        }
                    ],
                }
            )
        except Exception as e:
            print(f"[WARNING] Distribution histogram failed: {e}")

    return sections


async def _generate_supplementary_charts(
    df: pd.DataFrame,
    schema: str,
    artifacts: list[dict[str, Any]],
    numeric_cols: list[str],
    categorical_cols: list[str],
) -> list[dict[str, Any]]:
    """Generate additional charts to fill dashboard gaps."""
    supplementary = []

    # If we have categorical + numeric, add a top-N bar chart
    if categorical_cols and numeric_cols:
        try:
            cat_col = categorical_cols[0]
            val_col = numeric_cols[0]
            top_n = (
                df.groupby(cat_col)[val_col].sum().sort_values(ascending=False).head(10)
            )

            bar_option = {
                "tooltip": {"trigger": "axis"},
                "grid": {
                    "left": "5%",
                    "right": "5%",
                    "bottom": "12%",
                    "top": "8%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "category",
                    "data": [str(x) for x in top_n.index.tolist()],
                    "axisLabel": {"rotate": 20, "fontSize": 10},
                },
                "yAxis": {"type": "value"},
                "series": [
                    {
                        "name": val_col,
                        "type": "bar",
                        "data": [round(float(v), 2) for v in top_n.values],
                        "itemStyle": {
                            "borderRadius": [4, 4, 0, 0],
                            "color": {
                                "type": "linear",
                                "x": 0,
                                "y": 0,
                                "x2": 0,
                                "y2": 1,
                                "colorStops": [
                                    {"offset": 0, "color": "#60a5fa"},
                                    {"offset": 1, "color": "#3b82f6"},
                                ],
                            },
                        },
                    }
                ],
            }

            supplementary.append(
                {
                    "id": "supp-bar",
                    "type": "chart",
                    "title": f"Top {cat_col} by {val_col}",
                    "narrative": f"Top 10 categories in '{cat_col}' ranked by total '{val_col}'.",
                    "option": bar_option,
                    "w": 6,
                    "h": 400,
                }
            )
        except Exception as e:
            print(f"[WARNING] Supplementary bar chart failed: {e}")

    # If we have 2+ numeric cols, add a scatter
    if len(numeric_cols) >= 2:
        try:
            x_col = numeric_cols[0]
            y_col = numeric_cols[1]
            sample = df[[x_col, y_col]].dropna()
            if len(sample) > 500:
                sample = sample.sample(n=500, random_state=42)

            scatter_data = [
                [round(float(row[x_col]), 3), round(float(row[y_col]), 3)]
                for _, row in sample.iterrows()
            ]

            scatter_option = {
                "tooltip": {"trigger": "item"},
                "grid": {
                    "left": "5%",
                    "right": "5%",
                    "bottom": "10%",
                    "top": "10%",
                    "containLabel": True,
                },
                "xAxis": {
                    "type": "value",
                    "name": x_col,
                    "nameLocation": "middle",
                    "nameGap": 25,
                },
                "yAxis": {"type": "value", "name": y_col},
                "series": [
                    {
                        "type": "scatter",
                        "data": scatter_data,
                        "symbolSize": 8,
                        "itemStyle": {"color": "#f472b6", "opacity": 0.7},
                    }
                ],
            }

            supplementary.append(
                {
                    "id": "supp-scatter",
                    "type": "chart",
                    "title": f"{x_col} vs {y_col}",
                    "narrative": f"Scatter plot exploring the relationship between '{x_col}' and '{y_col}'.",
                    "option": scatter_option,
                    "w": 6,
                    "h": 400,
                }
            )
        except Exception as e:
            print(f"[WARNING] Supplementary scatter chart failed: {e}")

    # Donut Chart Composition
    if categorical_cols and numeric_cols:
        try:
            cat_col = categorical_cols[0]
            val_col = numeric_cols[0]
            unique_vals_count = _safe_nunique(df[cat_col], dropna=True)
            if 2 <= unique_vals_count <= 10:
                pie_data = df.groupby(cat_col)[val_col].sum().reset_index()
                fig = px.pie(
                    pie_data,
                    names=cat_col,
                    values=val_col,
                    hole=0.4,
                    title=f"Composition of {val_col} by {cat_col}",
                )
                fig.update_layout(
                    template="plotly_dark",
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    margin=dict(l=20, r=20, t=40, b=20),
                )
                donut_html = wrap_plotly_fig(fig)
                if donut_html:
                    supplementary.append(
                        {
                            "id": "supp-donut",
                            "type": "plotly_chart",
                            "title": f"Distribution of {val_col} by {cat_col}",
                            "narrative": f"Donut chart was selected to represent the part-of-whole composition of '{val_col}' across categories of '{cat_col}'.",
                            "html": donut_html,
                            "w": 6,
                            "h": 400,
                        }
                    )
        except Exception as e:
            print(f"[WARNING] Supplementary donut chart failed: {e}")

    # Box Plot Distribution
    if categorical_cols and numeric_cols:
        try:
            cat_col = categorical_cols[0]
            val_col = numeric_cols[0]
            box_df = df[[cat_col, val_col]].dropna()
            top_cats = box_df[cat_col].value_counts().head(8).index.tolist()
            box_df = box_df[box_df[cat_col].isin(top_cats)]

            fig = px.box(
                box_df,
                x=cat_col,
                y=val_col,
                title=f"Distribution of {val_col} across {cat_col}",
            )
            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=20, r=20, t=40, b=20),
            )
            box_html = wrap_plotly_fig(fig)
            if box_html:
                supplementary.append(
                    {
                        "id": "supp-boxplot",
                        "type": "plotly_chart",
                        "title": f"{val_col} Ranges by {cat_col}",
                        "narrative": f"Boxplot was selected to analyze the dispersion, median, and outlier ranges of '{val_col}' across different '{cat_col}' segments.",
                        "html": box_html,
                        "w": 6,
                        "h": 400,
                    }
                )
        except Exception as e:
            print(f"[WARNING] Supplementary boxplot failed: {e}")

    # Treemap Hierarchical Breakdown
    if len(categorical_cols) >= 2 and numeric_cols:
        try:
            cat_cols = categorical_cols[:2]
            val_col = numeric_cols[0]
            tree_data = df.groupby(cat_cols)[val_col].sum().reset_index()

            fig = px.treemap(
                tree_data,
                path=cat_cols,
                values=val_col,
                title=f"Hierarchy of {val_col} by {', '.join(cat_cols)}",
            )
            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(l=10, r=10, t=40, b=10),
            )
            tree_html = wrap_plotly_fig(fig)
            if tree_html:
                supplementary.append(
                    {
                        "id": "supp-treemap",
                        "type": "plotly_chart",
                        "title": f"Hierarchical Breakdown of {val_col}",
                        "narrative": f"Treemap was selected to show the hierarchical size proportion of '{val_col}' nested under '{cat_cols[0]}' and '{cat_cols[1]}'.",
                        "html": tree_html,
                        "w": 12,
                        "h": 450,
                    }
                )
        except Exception as e:
            print(f"[WARNING] Supplementary treemap failed: {e}")

    return supplementary


def _build_filter_config(
    df: pd.DataFrame, columns: list[str], categorical_cols: list[str]
) -> dict[str, Any]:
    """Build filter configuration for the dashboard UI."""
    filters: dict[str, Any] = {
        "dimensions": [],
        "dateColumn": None,
        "numericColumns": df.select_dtypes(include=[np.number]).columns.tolist(),
    }

    # Detect date column
    for col in columns:
        c_low = col.lower()
        if any(
            w in c_low
            for w in ["date", "time", "year", "month", "created", "timestamp"]
        ):
            try:
                dates = pd.to_datetime(df[col], errors="coerce").dropna()
                if not dates.empty:
                    filters["dateColumn"] = {
                        "name": col,
                        "min": str(dates.min().date()),
                        "max": str(dates.max().date()),
                    }
                    break
            except Exception:
                pass

    # Add categorical filter dimensions
    for col in categorical_cols[:6]:  # limit to 6 filters
        try:
            unique_vals = df[col].dropna().unique().tolist()
            # Only include if reasonable number of unique values
            if 2 <= len(unique_vals) <= 50:
                filters["dimensions"].append(
                    {
                        "name": col,
                        "values": [str(v) for v in sorted(unique_vals, key=str)],
                    }
                )
        except Exception:
            pass

    return filters
