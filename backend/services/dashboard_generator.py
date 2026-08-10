import json
import logging
import os
import traceback

import numpy as np
import pandas as pd

from services.ai_engine import _call_nim
from services.code_executor import clean_value
from services.csv_utils import smart_read_csv

logger = logging.getLogger("julius.dashboard_generator")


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


def _safe_unique_list(series: pd.Series) -> list:
    """Safely get unique values as a list, handling unhashable types."""
    try:
        return series.dropna().unique().tolist()
    except (TypeError, ValueError):
        try:
            return series.astype(str).dropna().unique().tolist()
        except Exception:
            return []


# Prompt for identifying column mappings from the schema
SYS_MAPPING = """\
You are an expert Data Engineer. Analyze the given dataset schema and representative sample rows.
Your goal is to map the dataset's columns to semantic roles for a business intelligence dashboard.

Return EXACTLY a JSON object matching this schema, and NOTHING else. Do not output markdown fences or explanations.
{
  "date_col": "<column name representing dates/times, or null if none>",
  "category_col": "<primary categorical column for groupings/bar charts, or null if none>",
  "proportion_col": "<categorical column for proportions/pie charts (e.g. status, segment), or null if none>",
  "region_col": "<geographical or regional column, or null if none>",
  "revenue_col": "<column representing sales, revenue, turnover, total payments, or null if none>",
  "profit_col": "<column representing profit, margin, net income, earnings, or null if none>",
  "value_col": "<primary continuous numerical column for general values, average price, quantities, or null if none>",
  "scatter_x_col": "<numeric column suitable for correlation x-axis, or null if none>",
  "scatter_y_col": "<numeric column suitable for correlation y-axis, or null if none>"
}

Ensure the column names are exactly as they appear in the schema. Do not invent column names.
"""

# Prompt for generating AI dashboard insights
SYS_INSIGHTS = """\
You are a senior Business Intelligence Consultant and AI Analyst.
Analyze the provided high-level statistics and aggregations from a dataset.
Your task is to generate deep, executive-ready insights.

Return EXACTLY a JSON object with this schema:
{
  "insights": [
    "<insight 1: clear business description of a trend, outlier, or key discovery>",
    "<insight 2: ...>",
    "<insight 3: ...>",
    "<insight 4: ...>",
    "<insight 5: ...>"
  ],
  "opportunities": [
    "<opportunity 1: actionable recommendation or business growth opportunity>",
    "<opportunity 2: ...>",
    "<opportunity 3: ...>"
  ],
  "risks": [
    "<risk 1: potential business risk, issue with performance, or negative trend>",
    "<risk 2: ...>",
    "<risk 3: ...>"
  ]
}

Write deep, professional narrative statements. Do not write generic or basic text.
"""


async def identify_column_mappings(schema: str, sample: str) -> dict:
    """Uses LLM to identify the column mappings from schema and sample rows."""
    prompt = f"DATASET SCHEMA:\n{schema}\n\nSAMPLE ROWS:\n{sample}"
    try:
        response_text = await _call_nim(
            SYS_MAPPING, prompt, max_tokens=600, role="statistician"
        )
        # Strip any markdown fences
        response_text = response_text.replace("```json", "").replace("```", "").strip()
        mappings = json.loads(response_text)
        return mappings
    except Exception as e:
        logger.error(f"LLM column mapping failed: {e}. Falling back to heuristics.")
        return {}


def run_heuristics_fallback(df: pd.DataFrame) -> dict:
    """Standard rule-based column mapping heuristics when LLM is unavailable or fails."""
    cols = df.columns.tolist()
    mappings = {
        "date_col": None,
        "category_col": None,
        "proportion_col": None,
        "region_col": None,
        "revenue_col": None,
        "profit_col": None,
        "value_col": None,
        "scatter_x_col": None,
        "scatter_y_col": None,
    }

    # Identify numeric and object/categorical columns
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    string_cols = df.select_dtypes(include=["object", "category"]).columns.tolist()

    # Date mapping
    for c in cols:
        c_low = c.lower()
        if any(
            w in c_low
            for w in ["date", "time", "year", "month", "created", "timestamp", "dt"]
        ):
            mappings["date_col"] = c
            break

    # Revenue mapping
    for c in numeric_cols:
        c_low = c.lower()
        if any(
            w in c_low
            for w in ["revenue", "sales", "turnover", "total_amount", "grand_total"]
        ):
            mappings["revenue_col"] = c
            break
    if not mappings["revenue_col"]:
        for c in numeric_cols:
            if "amount" in c.lower() or "price" in c.lower():
                mappings["revenue_col"] = c
                break

    # Profit mapping
    for c in numeric_cols:
        c_low = c.lower()
        if any(
            w in c_low for w in ["profit", "margin", "net_income", "earnings", "gain"]
        ):
            mappings["profit_col"] = c
            break

    # Value mapping (fallback to first numeric column not mapped to revenue/profit)
    available_nums = [
        c
        for c in numeric_cols
        if c not in [mappings["revenue_col"], mappings["profit_col"]]
    ]
    if available_nums:
        mappings["value_col"] = available_nums[0]
    else:
        mappings["value_col"] = numeric_cols[0] if numeric_cols else None

    # Categories
    for c in string_cols:
        c_low = c.lower()
        if any(
            w in c_low
            for w in ["category", "type", "genre", "product", "item", "class"]
        ):
            mappings["category_col"] = c
            break
    if not mappings["category_col"] and string_cols:
        mappings["category_col"] = string_cols[0]

    # Proportions
    for c in string_cols:
        if c != mappings["category_col"]:
            c_low = c.lower()
            if any(w in c_low for w in ["segment", "status", "stage", "tier"]):
                mappings["proportion_col"] = c
                break
    if not mappings["proportion_col"] and mappings["category_col"]:
        mappings["proportion_col"] = mappings["category_col"]

    # Regions
    for c in string_cols:
        c_low = c.lower()
        if any(
            w in c_low
            for w in ["region", "country", "city", "state", "territory", "location"]
        ):
            mappings["region_col"] = c
            break

    # Correlation columns
    if len(numeric_cols) >= 2:
        mappings["scatter_x_col"] = numeric_cols[0]
        mappings["scatter_y_col"] = numeric_cols[1]

    return mappings


def compute_growth_percentage(df: pd.DataFrame, date_col: str, value_col: str) -> float:
    """Calculates percentage growth of a target value column over time."""
    try:
        df_clean = df[[date_col, value_col]].dropna().copy()
        df_clean[date_col] = pd.to_datetime(df_clean[date_col], errors="coerce")
        df_clean = df_clean.dropna()
        if df_clean.empty:
            return 0.0

        df_clean = df_clean.sort_values(by=date_col)
        # Group by Month or Quarter
        df_clean["period"] = df_clean[date_col].dt.to_period("M")
        period_series = df_clean.groupby("period")[value_col].sum()

        if len(period_series) >= 2:
            start_val = float(period_series.iloc[0])
            end_val = float(period_series.iloc[-1])
            if start_val > 0:
                return round(((end_val - start_val) / start_val) * 100, 1)

        # If not enough periods, compare first 10% of rows vs last 10% of rows
        n = max(1, int(len(df_clean) * 0.1))
        start_val = df_clean[value_col].head(n).mean()
        end_val = df_clean[value_col].tail(n).mean()
        if start_val > 0:
            return round(((end_val - start_val) / start_val) * 100, 1)
    except Exception:
        pass
    return 0.0


async def generate_dashboard_data(file_path: str) -> dict:
    """Main function that generates dashboard data: column mapping, aggregations, and insights."""
    if not os.path.exists(file_path):
        return {"error": "Dataset file not found"}

    try:
        # Load the dataframe
        df = smart_read_csv(file_path)
        if df.empty:
            return {"error": "Dataset is empty"}

        total_rows = len(df)
        columns = df.columns.tolist()

        # 1. Get schema representation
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
        sample_rows_str = df.head(3).to_string()

        # 2. Get Column Mappings
        mappings = await identify_column_mappings(schema_summary, sample_rows_str)

        # Merge mappings with heuristics if LLM failed/omitted items
        heuristics = run_heuristics_fallback(df)
        for key, val in heuristics.items():
            if mappings.get(key) is None or mappings.get(key) not in columns:
                mappings[key] = val

        # Extract mapped columns
        date_col = mappings["date_col"]
        category_col = mappings["category_col"]
        proportion_col = mappings["proportion_col"]
        region_col = mappings["region_col"]
        revenue_col = mappings["revenue_col"]
        profit_col = mappings["profit_col"]
        value_col = mappings["value_col"] or revenue_col or profit_col
        scatter_x_col = mappings["scatter_x_col"]
        scatter_y_col = mappings["scatter_y_col"]

        # If value_col is still none, get first numeric column
        if not value_col:
            numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
            if numeric_cols:
                value_col = numeric_cols[0]

        # 3. Calculate KPIs
        kpis = {
            "total_records": total_rows,
            "total_revenue": None,
            "profit": None,
            "growth": 0.0,
            "avg_value": None,
        }

        if revenue_col:
            kpis["total_revenue"] = float(df[revenue_col].sum())
        if profit_col:
            kpis["profit"] = float(df[profit_col].sum())
        if value_col:
            kpis["avg_value"] = float(df[value_col].mean())

        # Compute growth based on target value or revenue
        growth_source_col = revenue_col or value_col
        if date_col and growth_source_col:
            kpis["growth"] = compute_growth_percentage(df, date_col, growth_source_col)
        else:
            # Fallback to index comparison
            if growth_source_col:
                n = max(1, int(len(df) * 0.1))
                start_val = df[growth_source_col].head(n).mean()
                end_val = df[growth_source_col].tail(n).mean()
                if start_val > 0:
                    kpis["growth"] = round(((end_val - start_val) / start_val) * 100, 1)

        # 4. Generate Chart Data
        chart_data = {"line": [], "bar": [], "pie": [], "scatter": []}

        # Time Series -> Line Chart
        if date_col and value_col:
            try:
                df_ts = df[[date_col, value_col]].dropna().copy()
                df_ts[date_col] = pd.to_datetime(df_ts[date_col], errors="coerce")
                df_ts = df_ts.dropna()
                if not df_ts.empty:
                    df_ts = df_ts.sort_values(by=date_col)
                    # Bucket based on size: Day, Month, or Year
                    time_span = df_ts[date_col].max() - df_ts[date_col].min()
                    if time_span.days > 365 * 2:
                        period = "Y"
                    elif time_span.days > 60:
                        period = "M"
                    else:
                        period = "D"

                    df_ts["date_bucket"] = (
                        df_ts[date_col].dt.to_period(period).astype(str)
                    )
                    ts_grouped = (
                        df_ts.groupby("date_bucket")[value_col].sum().reset_index()
                    )
                    chart_data["line"] = ts_grouped.rename(
                        columns={"date_bucket": "date", value_col: "value"}
                    ).to_dict(orient="records")
            except Exception:
                pass

        # Categories -> Bar Chart (Top 10)
        if category_col and value_col:
            try:
                # Filter out summary/total rows
                df_clean = df[
                    ~df[category_col]
                    .astype(str)
                    .str.lower()
                    .str.contains("total|average|overall|summary", na=False)
                ]
                cat_grouped = (
                    df_clean.groupby(category_col)[value_col].sum().reset_index()
                )
                cat_grouped = cat_grouped.sort_values(
                    by=value_col, ascending=False
                ).head(10)
                chart_data["bar"] = cat_grouped.rename(
                    columns={category_col: "category", value_col: "value"}
                ).to_dict(orient="records")
            except Exception:
                pass

        # Proportions -> Pie/Donut (Top 7)
        if proportion_col:
            try:
                df_clean = df[
                    ~df[proportion_col]
                    .astype(str)
                    .str.lower()
                    .str.contains("total|average|overall|summary", na=False)
                ]
                if value_col:
                    prop_grouped = (
                        df_clean.groupby(proportion_col)[value_col].sum().reset_index()
                    )
                    prop_grouped = prop_grouped.sort_values(
                        by=value_col, ascending=False
                    ).head(7)
                    chart_data["pie"] = prop_grouped.rename(
                        columns={proportion_col: "segment", value_col: "value"}
                    ).to_dict(orient="records")
                else:
                    # Count frequency
                    prop_grouped = (
                        df_clean[proportion_col].value_counts().reset_index().head(7)
                    )
                    prop_grouped.columns = ["segment", "value"]
                    chart_data["pie"] = prop_grouped.to_dict(orient="records")
            except Exception:
                pass

        # Correlation -> Scatter Plot (Sample 500 rows)
        if scatter_x_col and scatter_y_col:
            try:
                df_scatter = df[[scatter_x_col, scatter_y_col]].dropna()
                if len(df_scatter) > 500:
                    df_scatter = df_scatter.sample(n=500, random_state=42)
                chart_data["scatter"] = df_scatter.rename(
                    columns={scatter_x_col: "x", scatter_y_col: "y"}
                ).to_dict(orient="records")
            except Exception:
                pass

        # 5. Extract Filter Metadata Options
        filter_options = {"categories": [], "regions": [], "date_range": None}

        if category_col:
            unique_cats = _safe_unique_list(df[category_col])
            filter_options["categories"] = [
                c
                for c in unique_cats
                if not any(w in str(c).lower() for w in ["total", "average", "summary"])
            ]

        if region_col:
            unique_regs = _safe_unique_list(df[region_col])
            filter_options["regions"] = [
                r
                for r in unique_regs
                if not any(w in str(r).lower() for w in ["total", "average", "summary"])
            ]

        if date_col:
            try:
                dates = pd.to_datetime(df[date_col], errors="coerce").dropna()
                if not dates.empty:
                    filter_options["date_range"] = [
                        str(dates.min().date()),
                        str(dates.max().date()),
                    ]
            except Exception:
                pass

        # 6. Build Compact Data Cube for Client-side Dynamic Filtering
        # Group by Date, Category, Region and sum/mean metrics to form a compact cube
        group_cols = [c for c in [date_col, category_col, region_col] if c]
        clean_records = []
        if group_cols:
            try:
                # Prepare grouping
                needed_cols = [
                    c
                    for c in [
                        date_col,
                        category_col,
                        region_col,
                        revenue_col,
                        profit_col,
                        value_col,
                    ]
                    if c
                ]
                df_cube = df[needed_cols].copy()
                # Coerce categorical columns in df_cube to string if they are unhashable
                if category_col and category_col in df_cube.columns:
                    if not _is_hashable_series(df_cube[category_col]):
                        df_cube[category_col] = df_cube[category_col].astype(str)
                if region_col and region_col in df_cube.columns:
                    if not _is_hashable_series(df_cube[region_col]):
                        df_cube[region_col] = df_cube[region_col].astype(str)
                if date_col:
                    # Keep date as string or period for smaller size
                    df_cube["__date_str"] = pd.to_datetime(
                        df_cube[date_col], errors="coerce"
                    ).dt.strftime("%Y-%m-%d")
                    df_cube["__date_str"] = df_cube["__date_str"].fillna("Unknown")
                    cube_group_cols = ["__date_str"] + [
                        c for c in [category_col, region_col] if c
                    ]
                else:
                    cube_group_cols = group_cols

                numeric_cols_mapping = {
                    "revenue": revenue_col,
                    "profit": profit_col,
                    "value": value_col,
                }
                agg_dict = {}
                for key, col in numeric_cols_mapping.items():
                    if col:
                        agg_dict[col] = "sum"

                # Add a helper column for record counting
                df_cube["_record_count"] = 1
                agg_dict["_record_count"] = "sum"

                # Perform group by
                cube_grouped = (
                    df_cube.groupby(cube_group_cols).agg(agg_dict).reset_index()
                )

                # Rename the column mappings for consistency in frontend
                rename_map = {}
                if date_col:
                    rename_map["__date_str"] = "date"
                if category_col:
                    rename_map[category_col] = "category"
                if region_col:
                    rename_map[region_col] = "region"
                if revenue_col:
                    rename_map[revenue_col] = "revenue"
                if profit_col:
                    rename_map[profit_col] = "profit"
                if value_col:
                    rename_map[value_col] = "value"
                rename_map["_record_count"] = "records"

                cube_grouped = cube_grouped.rename(columns=rename_map)

                # Limit size to prevent memory or network overhead (e.g. max 5000 rows)
                clean_records = cube_grouped.head(5000).to_dict(orient="records")
            except Exception as e:
                print(f"[WARNING] Failed to build data cube: {e}")
                traceback.print_exc()

        # If data cube couldn't be generated or is empty, fallback to sample of dataset
        if not clean_records:
            sample_cols = [
                c
                for c in [
                    date_col,
                    category_col,
                    region_col,
                    revenue_col,
                    profit_col,
                    value_col,
                ]
                if c
            ]
            if sample_cols:
                clean_records = (
                    df[sample_cols].head(1000).dropna().to_dict(orient="records")
                )

        # 7. AI Summary Generation
        summary_stats = {
            "Total Records": kpis["total_records"],
            "Total Revenue": kpis.get("total_revenue"),
            "Profit": kpis.get("profit"),
            "Avg Value": kpis.get("avg_value"),
            "Growth": kpis.get("growth"),
            "Target Columns Mapped": {k: v for k, v in mappings.items() if v},
        }

        ai_summary = await generate_ai_summary(summary_stats, schema_summary)

        # 8. Return everything in a structured format
        payload = {
            "kpis": kpis,
            "columnMappings": mappings,
            "chartData": chart_data,
            "filterOptions": filter_options,
            "cleanRecords": clean_records,
            "columns": columns,
            "aiSummary": ai_summary,
        }

        return clean_value(payload)

    except Exception as e:
        error_msg = traceback.format_exc()
        print(f"[ERROR] generate_dashboard_data failed: {e}\n{error_msg}")
        return {"error": str(e), "traceback": error_msg}


async def generate_ai_summary(kpis: dict, schema: str) -> dict:
    """Uses LLM to generate narrative insights, opportunities, and risks."""
    prompt = f"""\
DATASET STATISTICS:
{json.dumps(kpis, indent=2)}

DATASET SCHEMA:
{schema}
"""
    try:
        response_text = await _call_nim(
            SYS_INSIGHTS, prompt, max_tokens=1000, role="statistician"
        )
        response_text = response_text.replace("```json", "").replace("```", "").strip()
        summary = json.loads(response_text)
        return summary
    except Exception as e:
        print(f"[WARNING] AI summary generation failed: {e}")
        # Return fallback summary
        return {
            "insights": [
                f"Successfully parsed dataset containing {kpis.get('Total Records', 0)} rows and mapped major dimensions.",
                "Exploratory metrics suggest typical distributions across category groupings.",
                "Trend analysis shows steady changes in the target numeric fields.",
            ],
            "opportunities": [
                "Segment performance analysis could uncover margin improvement options.",
                "Promotional activities or regional targeting could capture untapped demand.",
            ],
            "risks": [
                "Unbalanced category distribution might mask smaller division shifts.",
                "Missing data points in temporal sequences could affect trend accuracy.",
            ],
        }
