"""
services/viz_intelligence.py — Modular Visualization Intelligence Layer & Chart Diversity Controller.

Provides deterministic data profiling, analytical intent detection, additivity checks,
the Visualization Selection Decision Ladder, and dynamic diversity enforcement.
"""

import math
import logging
from typing import Any, Dict, List, Optional, Set, Tuple
import pandas as pd
import numpy as np

logger = logging.getLogger("julius.viz_intelligence")

# Color palettes for clean dark-theme data visualization
PALETTE = [
    "#6366f1",  # Indigo
    "#06b6d4",  # Cyan
    "#10b981",  # Emerald
    "#f59e0b",  # Amber
    "#ec4899",  # Pink / Rose
    "#8b5cf6",  # Violet
    "#3b82f6",  # Blue
    "#14b8a6",  # Teal
]


# ── 1. DATA PROFILING ────────────────────────────────────────────────────────

def profile_dataframe_for_viz(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Analyzes DataFrame columns and categorizes them by analytical utility:
    - datetime columns
    - low-cardinality categorical columns (2-7 unique values: prime pie/donut candidates)
    - medium/high-cardinality categorical columns (> 7 unique values: horizontal bar/ranking candidates)
    - continuous numerical columns
    - discrete numerical columns (integers/counts)
    - id/ignore columns
    """
    total_rows = len(df)
    if total_rows == 0:
        return {
            "datetime_cols": [],
            "low_card_cats": [],
            "high_card_cats": [],
            "numeric_cols": [],
            "discrete_numeric_cols": [],
            "id_cols": [],
            "total_rows": 0,
        }

    datetime_cols = []
    low_card_cats = []
    high_card_cats = []
    numeric_cols = []
    discrete_numeric_cols = []
    id_cols = []

    for col in df.columns:
        col_lower = str(col).lower()
        series = df[col].dropna()
        n_unique = series.nunique() if len(series) > 0 else 0

        # Skip obvious primary ID / UUID columns with near-100% uniqueness
        if (
            (col_lower.endswith("_id") or col_lower == "id" or "uuid" in col_lower or "guid" in col_lower)
            and n_unique > total_rows * 0.8
            and total_rows > 10
        ):
            id_cols.append(col)
            continue

        # Check for Datetime
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            datetime_cols.append(col)
            continue

        # Try date parsing heuristics for object columns named like dates/times/years/months
        if any(dt_word in col_lower for dt_word in ["date", "time", "year", "month", "timestamp", "period", "quarter"]):
            if pd.api.types.is_numeric_dtype(df[col]) and "year" in col_lower:
                datetime_cols.append(col)
                continue
            try:
                # Sample check
                sample_s = series.head(10).astype(str)
                pd.to_datetime(sample_s, errors="raise")
                datetime_cols.append(col)
                continue
            except Exception:
                pass

        # Check for Numerical
        if pd.api.types.is_numeric_dtype(df[col]):
            # If a numeric column has very few unique values (e.g. 2-5 ratings or binary 0/1), consider low-card
            if n_unique <= 5 and total_rows > 20:
                low_card_cats.append(col)
            elif pd.api.types.is_integer_dtype(df[col]) or (series.apply(lambda x: float(x).is_integer()).all() if len(series) > 0 else False):
                discrete_numeric_cols.append(col)
                numeric_cols.append(col)
            else:
                numeric_cols.append(col)
            continue

        # Check for Categorical / Object
        if pd.api.types.is_object_dtype(df[col]) or pd.api.types.is_categorical_dtype(df[col]):
            if 2 <= n_unique <= 7:
                low_card_cats.append(col)
            elif 8 <= n_unique <= 50:
                high_card_cats.append(col)
            elif n_unique > 50:
                # High cardinality text or descriptions
                id_cols.append(col)

    return {
        "datetime_cols": datetime_cols,
        "low_card_cats": low_card_cats,
        "high_card_cats": high_card_cats,
        "numeric_cols": numeric_cols,
        "discrete_numeric_cols": discrete_numeric_cols,
        "id_cols": id_cols,
        "total_rows": total_rows,
    }


# ── 2. ADDITIVITY & INTENT DETECTION ─────────────────────────────────────────

def is_additive_metric(col_name: str, series: Optional[pd.Series] = None) -> bool:
    """
    Determines if a numerical column represents an additive quantity (sums, counts, revenue, amounts)
    which is valid for part-to-whole (Pie/Donut) composition, OR a non-additive metric
    (averages, rates, percentages, ratios, ranks) which should NOT be put in a pie chart.
    """
    col_lower = str(col_name).lower()
    # Non-additive indicator words
    non_additive_words = [
        "avg", "average", "mean", "median", "rate", "ratio", "percent", "pct",
        "percentage", "score", "index", "rank", "margin", "yield", "per_", "density"
    ]
    if any(word in col_lower for word in non_additive_words):
        return False

    if series is not None and len(series.dropna()) > 0:
        # Check if values are negative (part-to-whole charts cannot meaningfully represent negative slices)
        if (series.dropna() < 0).any():
            return False

    return True


# ── 3. VISUALIZATION SELECTION DECISION LADDER & DIVERSITY CONTROLLER ────────

def select_optimal_chart_types(
    df: pd.DataFrame,
    query: Optional[str] = None,
    max_charts: int = 4
) -> List[Dict[str, Any]]:
    """
    Applies the Visualization Selection Decision Ladder with the Chart Diversity Controller.
    
    Generates UP TO max_charts (never forced) complementary, non-duplicate visualizations.
    If the dataset only supports 1 or 2 meaningful chart types, only those are returned.
    
    Decision Ladder:
    1. Temporal Trend (Datetime + Measure) -> Line / Area Chart
    2. Part-to-Whole Composition (2-7 categories + Additive Measure) -> Donut / Pie Chart
    3. Correlation (2 continuous numeric vars) -> Scatter Plot
    4. Univariate / Group Distribution (Numeric spread) -> Boxplot / Histogram
    5. Ranking / Discrete Comparison (> 7 categories or Non-additive metric) -> Sorted Horizontal Bar
    6. Multi-variable Correlation Matrix (3+ numeric vars) -> Heatmap
    """
    profile = profile_dataframe_for_viz(df)
    datetime_cols = profile["datetime_cols"]
    low_card_cats = profile["low_card_cats"]
    high_card_cats = profile["high_card_cats"]
    numeric_cols = profile["numeric_cols"]

    used_chart_types: Set[str] = set()
    recommended: List[Dict[str, Any]] = []

    def _add_chart(chart_type: str, title: str, x_col: Optional[str], y_col: Optional[str], reason: str, **kwargs):
        if chart_type in used_chart_types:
            return  # Diversity Controller: enforce no duplicate chart types
        used_chart_types.add(chart_type)
        spec = {
            "type": chart_type,
            "title": title,
            "x_col": x_col,
            "y_col": y_col,
            "reason": reason,
            **kwargs
        }
        recommended.append(spec)

    # 1. Rung 1: Temporal Trend (Date + Measure) -> Line / Area Chart
    if datetime_cols and numeric_cols and len(recommended) < max_charts:
        dt_col = datetime_cols[0]
        num_col = numeric_cols[0]
        _add_chart(
            chart_type="line",
            title=f"{num_col.replace('_', ' ').title()} Trend over {dt_col.replace('_', ' ').title()}",
            x_col=dt_col,
            y_col=num_col,
            reason=f"Temporal trend analysis: showing trajectory of {num_col} over {dt_col}."
        )

    # 2. Rung 2: Composition / Part-to-Whole (2-7 categories + Additive metric) -> Donut / Pie Chart
    if low_card_cats and len(recommended) < max_charts:
        cat_col = low_card_cats[0]
        additive_num_col = None
        for n_col in numeric_cols:
            if is_additive_metric(n_col, df[n_col]):
                additive_num_col = n_col
                break

        if additive_num_col:
            _add_chart(
                chart_type="donut",
                title=f"{additive_num_col.replace('_', ' ').title()} Share by {cat_col.replace('_', ' ').title()}",
                x_col=cat_col,
                y_col=additive_num_col,
                reason=f"Part-to-whole composition: {cat_col} has {df[cat_col].nunique()} distinct segments contributing to total {additive_num_col}."
            )
        else:
            # Categorical frequency breakdown (Count of records is always additive)
            _add_chart(
                chart_type="donut",
                title=f"Distribution Share by {cat_col.replace('_', ' ').title()}",
                x_col=cat_col,
                y_col=None,
                reason=f"Part-to-whole composition: count distribution across {df[cat_col].nunique()} segments of {cat_col}."
            )

    # 3. Rung 3: Bivariate Correlation (Two Continuous Numeric Variables) -> Scatter Plot
    if len(numeric_cols) >= 2 and len(df) >= 4 and len(recommended) < max_charts:
        num1, num2 = numeric_cols[0], numeric_cols[1]
        _add_chart(
            chart_type="scatter",
            title=f"{num1.replace('_', ' ').title()} vs. {num2.replace('_', ' ').title()} Correlation",
            x_col=num1,
            y_col=num2,
            reason=f"Bivariate relationship: mapping correlation between {num1} and {num2}."
        )

    # 4. Rung 4: Univariate or Group Distribution -> Histogram or Boxplot (requires sufficient observations)
    if numeric_cols and len(recommended) < max_charts:
        dist_col = numeric_cols[-1] if len(numeric_cols) > 1 else numeric_cols[0]
        # Boxplot is only meaningful with multiple rows per group and >= 15 total rows
        if (high_card_cats or low_card_cats) and len(df) >= 15:
            group_cat = (high_card_cats or low_card_cats)[0]
            if df[group_cat].value_counts().max() > 1:
                _add_chart(
                    chart_type="boxplot",
                    title=f"{dist_col.replace('_', ' ').title()} Spread by {group_cat.replace('_', ' ').title()}",
                    x_col=group_cat,
                    y_col=dist_col,
                    reason=f"Statistical spread & outlier detection of {dist_col} across {group_cat}."
                )
        elif len(df) >= 10:
            _add_chart(
                chart_type="histogram",
                title=f"Frequency Distribution of {dist_col.replace('_', ' ').title()}",
                x_col=dist_col,
                y_col=None,
                reason=f"Univariate distribution: density and spread profile of {dist_col}."
            )

    # 5. Rung 5: Discrete Categorical Ranking / Comparison -> Sorted Horizontal Bar
    if (high_card_cats or low_card_cats) and numeric_cols and len(recommended) < max_charts:
        comp_cat = high_card_cats[0] if high_card_cats else low_card_cats[0]
        comp_num = numeric_cols[0]
        
        # Avoid creating an identical (comp_cat, comp_num) bar chart if a donut chart already used it
        already_used_in_donut = any(
            r.get("type") == "donut" and r.get("x_col") == comp_cat and r.get("y_col") == comp_num
            for r in recommended
        )
        if not already_used_in_donut or len(recommended) == 0:
            _add_chart(
                chart_type="bar",
                title=f"Top {comp_cat.replace('_', ' ').title()} by {comp_num.replace('_', ' ').title()}",
                x_col=comp_cat,
                y_col=comp_num,
                reason=f"Comparative ranking: benchmarking {comp_num} performance across {comp_cat} categories."
            )

    # 6. Rung 6: Multi-variable Correlation Matrix -> Heatmap
    if len(numeric_cols) >= 3 and len(df) >= 5 and len(recommended) < max_charts:
        valid_matrix_cols = numeric_cols[:6]
        _add_chart(
            chart_type="heatmap",
            title="Feature Correlation Heatmap",
            x_col=None,
            y_col=None,
            reason="Multi-dimensional relationship mapping across key numerical dimensions.",
            columns=valid_matrix_cols
        )

    return recommended[:max_charts]


# ── 4. DETERMINISTIC PLOTLY SPEC GENERATION ──────────────────────────────────

def generate_deterministic_plotly_spec(df: pd.DataFrame, chart_rec: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generates a production-ready, beautiful Plotly JSON specification
    with dynamic margins, rotated labels, clean color palettes, and responsive layouts.
    """
    chart_type = chart_rec.get("type", "bar")
    title = chart_rec.get("title", "Data Visualization")
    x_col = chart_rec.get("x_col")
    y_col = chart_rec.get("y_col")
    columns = chart_rec.get("columns", [])

    base_layout = {
        "template": "plotly_dark",
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"color": "#e2e8f0", "family": "Inter, system-ui, sans-serif"},
        "title": {
            "text": f"<b>{title}</b>",
            "font": {"size": 14, "color": "#f8fafc"},
            "x": 0.02,
            "xanchor": "left"
        },
        "margin": {"l": 60, "r": 30, "t": 50, "b": 70},
        "autosize": True,
    }

    # 1. DONUT / PIE CHART
    if chart_type in ("donut", "pie"):
        if x_col and x_col in df.columns:
            if y_col and y_col in df.columns and is_additive_metric(y_col, df[y_col]):
                grouped = df.groupby(x_col)[y_col].sum().sort_values(ascending=False)
            else:
                grouped = df[x_col].value_counts()

            # Limit to top 6 categories + Other to prevent unreadable slivers
            if len(grouped) > 7:
                top_grouped = grouped.iloc[:6].copy()
                top_grouped["Other"] = grouped.iloc[6:].sum()
                grouped = top_grouped

            labels = [str(k) for k in grouped.index.tolist()]
            values = [float(v) for v in grouped.values.tolist()]
            hole = 0.45 if chart_type == "donut" else 0.0

            return {
                "data": [{
                    "type": "pie",
                    "labels": labels,
                    "values": values,
                    "hole": hole,
                    "marker": {"colors": PALETTE[:len(labels)]},
                    "textinfo": "percent+label",
                    "textposition": "inside",
                    "insidetextorientation": "radial",
                    "hoverinfo": "label+value+percent",
                }],
                "layout": {
                    **base_layout,
                    "showlegend": True,
                    "legend": {"orientation": "h", "yanchor": "bottom", "y": -0.2, "xanchor": "center", "x": 0.5}
                }
            }

    # 2. LINE CHART
    if chart_type in ("line", "area"):
        if x_col and y_col and x_col in df.columns and y_col in df.columns:
            clean_df = df[[x_col, y_col]].dropna()
            try:
                clean_df = clean_df.sort_values(by=x_col)
            except Exception:
                pass

            # Sample/aggregate if large
            if len(clean_df) > 100:
                clean_df = clean_df.tail(100)

            x_vals = [str(v) for v in clean_df[x_col].tolist()]
            y_vals = [float(v) for v in clean_df[y_col].tolist()]

            trace = {
                "type": "scatter",
                "mode": "lines+markers" if len(x_vals) <= 30 else "lines",
                "x": x_vals,
                "y": y_vals,
                "line": {"color": "#6366f1", "width": 2.5},
                "marker": {"color": "#818cf8", "size": 6}
            }
            if chart_type == "area":
                trace["fill"] = "tozeroy"
                trace["fillcolor"] = "rgba(99, 102, 241, 0.15)"

            return {
                "data": [trace],
                "layout": {
                    **base_layout,
                    "xaxis": {"title": x_col.replace('_', ' ').title(), "tickangle": -35, "gridcolor": "rgba(255,255,255,0.06)"},
                    "yaxis": {"title": y_col.replace('_', ' ').title(), "gridcolor": "rgba(255,255,255,0.06)"}
                }
            }

    # 3. SCATTER PLOT
    if chart_type == "scatter":
        if x_col and y_col and x_col in df.columns and y_col in df.columns:
            clean_df = df[[x_col, y_col]].dropna().head(200)
            x_vals = [float(v) for v in clean_df[x_col].tolist()]
            y_vals = [float(v) for v in clean_df[y_col].tolist()]

            return {
                "data": [{
                    "type": "scatter",
                    "mode": "markers",
                    "x": x_vals,
                    "y": y_vals,
                    "marker": {
                        "color": "#06b6d4",
                        "size": 7,
                        "opacity": 0.75,
                        "line": {"width": 1, "color": "#22d3ee"}
                    }
                }],
                "layout": {
                    **base_layout,
                    "xaxis": {"title": x_col.replace('_', ' ').title(), "gridcolor": "rgba(255,255,255,0.06)"},
                    "yaxis": {"title": y_col.replace('_', ' ').title(), "gridcolor": "rgba(255,255,255,0.06)"}
                }
            }

    # 4. HISTOGRAM
    if chart_type == "histogram":
        if x_col and x_col in df.columns:
            clean_vals = [float(v) for v in df[x_col].dropna().head(500).tolist()]
            return {
                "data": [{
                    "type": "histogram",
                    "x": clean_vals,
                    "marker": {"color": "#8b5cf6", "opacity": 0.8},
                    "nbinsx": 20
                }],
                "layout": {
                    **base_layout,
                    "xaxis": {"title": x_col.replace('_', ' ').title(), "gridcolor": "rgba(255,255,255,0.06)"},
                    "yaxis": {"title": "Frequency Count", "gridcolor": "rgba(255,255,255,0.06)"}
                }
            }

    # 5. BOXPLOT
    if chart_type == "boxplot":
        if x_col and y_col and x_col in df.columns and y_col in df.columns:
            top_cats = df[x_col].value_counts().head(6).index.tolist()
            filtered_df = df[df[x_col].isin(top_cats)][[x_col, y_col]].dropna()
            traces = []
            for i, cat in enumerate(top_cats):
                cat_vals = [float(v) for v in filtered_df[filtered_df[x_col] == cat][y_col].tolist()]
                traces.append({
                    "type": "box",
                    "name": str(cat),
                    "y": cat_vals,
                    "marker": {"color": PALETTE[i % len(PALETTE)]},
                    "boxpoints": "outliers"
                })
            return {
                "data": traces,
                "layout": {
                    **base_layout,
                    "xaxis": {"title": x_col.replace('_', ' ').title(), "tickangle": -30},
                    "yaxis": {"title": y_col.replace('_', ' ').title(), "gridcolor": "rgba(255,255,255,0.06)"}
                }
            }

    # 6. CORRELATION HEATMAP
    if chart_type == "heatmap":
        valid_cols = [c for c in (columns or df.select_dtypes(include=[np.number]).columns.tolist()) if c in df.columns][:6]
        if len(valid_cols) >= 2:
            corr = df[valid_cols].corr(numeric_only=True).round(2)
            z_vals = corr.values.tolist()
            col_labels = [c.replace('_', ' ').title() for c in valid_cols]
            return {
                "data": [{
                    "type": "heatmap",
                    "z": z_vals,
                    "x": col_labels,
                    "y": col_labels,
                    "colorscale": "Viridis",
                    "hoverongaps": False
                }],
                "layout": {
                    **base_layout,
                    "xaxis": {"tickangle": -30},
                    "yaxis": {"autorange": "reversed"}
                }
            }

    # DEFAULT / FALLBACK: SORTED BAR CHART
    if x_col and y_col and x_col in df.columns and y_col in df.columns:
        grouped = df.groupby(x_col)[y_col].mean().sort_values(ascending=False).head(10)
    elif x_col and x_col in df.columns:
        grouped = df[x_col].value_counts().head(10)
    else:
        num_cols = df.select_dtypes(include=[np.number]).columns
        grouped = df[num_cols[0]].head(10) if len(num_cols) > 0 else pd.Series([1], index=["Total"])

    x_labels = [str(k) for k in grouped.index.tolist()]
    y_values = [float(v) for v in grouped.values.tolist()]
    max_len = max([len(s) for s in x_labels]) if x_labels else 0

    return {
        "data": [{
            "type": "bar",
            "x": x_labels,
            "y": y_values,
            "marker": {"color": PALETTE[:len(x_labels)]},
            "text": [f"{v:,.1f}" for v in y_values] if len(y_values) <= 10 else None,
            "textposition": "auto"
        }],
        "layout": {
            **base_layout,
            "xaxis": {
                "title": (x_col or "Category").replace('_', ' ').title(),
                "tickangle": -35 if max_len > 6 or len(x_labels) > 4 else 0,
                "gridcolor": "rgba(255,255,255,0.06)"
            },
            "yaxis": {
                "title": (y_col or "Value").replace('_', ' ').title(),
                "gridcolor": "rgba(255,255,255,0.06)"
            },
            "margin": {"l": 60, "r": 30, "t": 50, "b": max(70, max_len * 4)}
        }
    }
