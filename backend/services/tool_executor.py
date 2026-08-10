"""
services/tool_executor.py — Non-LLM Agent node executing the Tool Plan or Sandbox Code.

Coordinates tool calls, collects results, maps them to insights, KPIs,
and chart recommendations, and returns updated SwarmState.
"""

import logging
from typing import Any

import pandas as pd

from services.code_sandbox import execute_in_sandbox
from services.ml_tools import emergency_fallback_analysis, execute_ml_tool
from services.swarm_agents import (
    _broadcast_progress,
    _ensure_dict,
    _ensure_list,
)
from services.swarm_models import InsightItem, KPIMetric, SwarmState

logger = logging.getLogger("julius.tool_executor")


async def tool_executor_node(state: SwarmState) -> dict[str, Any]:
    """
    🛠️ Tool Executor Node — Pure Python agent running tool plan or emergency sandbox.
    """
    logger.info("🛠️ Tool Executor: Commencing execution...")

    # Setup state tracking
    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "tool_executor",
        "executing",
        "Starting tool execution...",
        40,
        "running",
    )

    cleaned_path = str(
        state.get("cleaned_data_path") or state.get("data_source_path") or ""
    )
    execution_method = state.get("execution_method", "tools")

    # Load cleaned data
    try:
        df = pd.read_csv(cleaned_path)
    except Exception as e:
        logger.error(f"🛠️ Tool Executor: Failed to load data: {e}")
        err_msg = f"Tool Executor: Failed to load data from {cleaned_path}: {e}"
        await _broadcast_progress(
            temp_state, "tool_executor", "error", err_msg, 40, "error"
        )
        return {
            "error": err_msg,
            "active_agent": "error",
            "agent_logs": temp_state["agent_logs"],
        }

    tool_plan = _ensure_list(state.get("tool_plan"), "tool_plan")
    sandbox_code = state.get("sandbox_code")

    tool_results = []
    insights = []
    kpi_metrics = []
    recommended_charts = []
    narrative_parts = []

    # ── CASE 1: SANDBOX EMERGENCY ─────────────────────────────────────────
    if execution_method == "sandbox" and sandbox_code:
        await _broadcast_progress(
            temp_state,
            "tool_executor",
            "sandbox",
            "Running emergency sandbox code...",
            42,
            "running",
        )
        sandbox_res = execute_in_sandbox(sandbox_code, df)

        if sandbox_res.get("status") == "success":
            await _broadcast_progress(
                temp_state,
                "tool_executor",
                "sandbox_success",
                "Sandbox code executed successfully.",
                45,
                "running",
            )
            # Map sandbox results directly into analysis_results structure
            res_val = sandbox_res.get("result")

            # Populate default fallback structure from sandbox dict if returned
            if isinstance(res_val, dict):
                insights_raw = _ensure_list(res_val.get("insights"), "insights")
                insights = [
                    InsightItem(**i)
                    if isinstance(i, dict)
                    else InsightItem(text=str(i))
                    for i in insights_raw
                ]

                kpis_raw = _ensure_list(res_val.get("kpi_metrics"), "kpi_metrics")
                kpi_metrics = [
                    KPIMetric(**k)
                    if isinstance(k, dict)
                    else KPIMetric(label="Metric", value=k)
                    for k in kpis_raw
                ]

                recommended_charts = _ensure_list(
                    res_val.get("recommended_charts"), "recommended_charts"
                )
                narrative_summary = str(
                    res_val.get("narrative_summary")
                    or "Emergency custom analysis complete."
                )
            else:
                # Basic wrap
                insights = [
                    InsightItem(
                        text=f"Custom calculation completed: result is {res_val}",
                        category="general",
                        importance="medium",
                    )
                ]
                narrative_summary = f"Custom analysis completed successfully.\nCaptured output:\n{sandbox_res.get('output')}"

            # If no recommended charts were returned, infer some
            if not recommended_charts:
                from services.swarm_agents import _infer_charts_from_data

                recommended_charts = _infer_charts_from_data(df)

            analysis_results = {
                "insights": [
                    i.model_dump() if hasattr(i, "model_dump") else i for i in insights
                ],
                "kpi_metrics": [
                    k.model_dump() if hasattr(k, "model_dump") else k
                    for k in kpi_metrics
                ],
                "recommended_charts": recommended_charts,
                "narrative_summary": narrative_summary,
                "custom_outputs": {
                    "stdout": sandbox_res.get("output"),
                    "stderr": sandbox_res.get("error_output"),
                    "raw_result": res_val,
                },
            }

            await _broadcast_progress(
                temp_state,
                "tool_executor",
                "complete",
                "Sandbox execution complete.",
                50,
                "complete",
            )
            return {
                "analysis_results": analysis_results,
                "tool_results": [sandbox_res],
                "execution_method": "sandbox",
                "active_agent": "visualization_agent",
                "agent_logs": temp_state["agent_logs"],
            }
        else:
            # Sandbox failed, transition to fallback
            logger.warning(
                f"Sandbox execution failed: {sandbox_res.get('error')}. Falling back to emergency pipeline."
            )
            await _broadcast_progress(
                temp_state,
                "tool_executor",
                "sandbox_failed",
                f"Sandbox error: {sandbox_res.get('error')}. Running emergency fallback.",
                45,
                "retry",
            )
            execution_method = "fallback"

    # ── CASE 2: TOOLS EXECUTION (DEFAULT) ─────────────────────────────────
    if execution_method == "tools" and tool_plan:
        await _broadcast_progress(
            temp_state,
            "tool_executor",
            "running_tools",
            f"Executing {len(tool_plan)} plan items...",
            42,
            "running",
        )

        success_count = 0
        for i, plan_item in enumerate(tool_plan):
            tool_name = plan_item.get("tool")
            params = _ensure_dict(plan_item.get("params"), "params")
            reason = plan_item.get("reason", "")

            await _broadcast_progress(
                temp_state,
                "tool_executor",
                "running_tool",
                f"Running tool {tool_name} for '{reason}'...",
                42 + int((i / len(tool_plan)) * 8),
                "running",
            )

            # Execute tool
            tool_res = execute_ml_tool(tool_name, df, params)
            tool_results.append(
                {
                    "plan_index": i,
                    "tool": tool_name,
                    "params": params,
                    "result": tool_res,
                }
            )

            if tool_res.get("status") == "success":
                success_count += 1
                # Format insights, KPIs, charts
                _map_tool_result_to_artifacts(
                    tool_name,
                    params,
                    tool_res,
                    df,
                    insights,
                    kpi_metrics,
                    recommended_charts,
                    narrative_parts,
                )
            else:
                logger.warning(f"Tool {tool_name} failed: {tool_res.get('error')}")

        if success_count == 0:
            logger.warning(
                "All tool plan executions failed. Activating emergency fallback."
            )
            execution_method = "fallback"

    # ── CASE 3: EMERGENCY FALLBACK PIPELINE ───────────────────────────────
    if execution_method == "fallback" or (not tool_plan and not sandbox_code):
        await _broadcast_progress(
            temp_state,
            "tool_executor",
            "fallback",
            "Executing emergency fallback analysis...",
            48,
            "running",
        )
        fallback_res = emergency_fallback_analysis(df, state.get("user_query", ""))

        analysis_results = {
            "descriptive_stats": fallback_res.get("descriptive_stats"),
            "insights": fallback_res.get("insights"),
            "kpi_metrics": fallback_res.get("kpi_metrics"),
            "recommended_charts": fallback_res.get("recommended_charts"),
            "narrative_summary": fallback_res.get("narrative_summary"),
        }

        await _broadcast_progress(
            temp_state,
            "tool_executor",
            "complete",
            "Emergency fallback complete.",
            50,
            "complete",
        )
        return {
            "analysis_results": analysis_results,
            "tool_results": [{"fallback": True}],
            "execution_method": "fallback",
            "active_agent": "visualization_agent",
            "agent_logs": temp_state["agent_logs"],
        }

    # Aggregate standard tool execution output
    narrative_summary = (
        " ".join(narrative_parts)
        if narrative_parts
        else "Analysis execution completed successfully."
    )
    if len(narrative_summary) > 500:
        narrative_summary = narrative_summary[:497] + "..."

    # Clean lists to make sure they are unique & valid Pydantic models
    unique_insights = []
    seen_texts = set()
    for item in insights:
        if item.text not in seen_texts:
            seen_texts.add(item.text)
            unique_insights.append(item.model_dump())

    unique_kpis = []
    seen_labels = set()
    for item in kpi_metrics:
        if item.label not in seen_labels:
            seen_labels.add(item.label)
            unique_kpis.append(item.model_dump())

    # Deduplicate chart recommendations by title
    unique_charts = []
    seen_titles = set()
    for item in recommended_charts:
        title = item.get("title", "")
        if title not in seen_titles:
            seen_titles.add(title)
            unique_charts.append(item)

    analysis_results = {
        "insights": unique_insights,
        "kpi_metrics": unique_kpis,
        "recommended_charts": unique_charts,
        "narrative_summary": narrative_summary,
    }

    await _broadcast_progress(
        temp_state,
        "tool_executor",
        "complete",
        f"Successfully executed tools. Produced {len(unique_insights)} insights.",
        50,
        "complete",
    )

    return {
        "analysis_results": analysis_results,
        "tool_results": tool_results,
        "execution_method": "tools",
        "active_agent": "visualization_agent",
        "agent_logs": temp_state["agent_logs"],
    }


# ═══════════════════════════════════════════════════════════════════════
# ARTIFACT GENERATOR FROM TOOL RESULT
# ═══════════════════════════════════════════════════════════════════════


def _map_tool_result_to_artifacts(
    tool_name: str,
    params: dict[str, Any],
    tool_res: dict[str, Any],
    df: pd.DataFrame,
    insights: list[InsightItem],
    kpi_metrics: list[KPIMetric],
    recommended_charts: list[dict[str, Any]],
    narrative_parts: list[str],
):
    """
    Extract results from each tool and generate matching Insights, KPIs, and Charts.
    """
    data = tool_res.get("data", {})
    if not data:
        return

    if tool_name == "descriptive_stats":
        for col, stats in data.items():
            mean = stats.get("mean")
            std = stats.get("std")
            if mean is not None and std is not None:
                txt = f"Average {col} is {mean:.2f} with standard deviation {std:.2f}"
                insights.append(
                    InsightItem(text=txt, category="general", importance="medium")
                )
                narrative_parts.append(
                    f"Basic descriptive statistics show that {col} has a mean value of {mean:.2f} (std={std:.2f})."
                )

                # KPI
                sparkline = df[col].dropna().tail(10).tolist()
                sparkline = [float(v) for v in sparkline]
                if not sparkline:
                    sparkline = [0.0] * 10
                elif len(sparkline) < 10:
                    sparkline = sparkline + [sparkline[-1]] * (10 - len(sparkline))
                kpi_metrics.append(
                    KPIMetric(
                        label=f"Average {col}",
                        value=round(float(mean), 2),
                        sparkline_data=sparkline,
                        format="number",
                    )
                )

                # Chart
                recommended_charts.append(
                    {
                        "type": "histogram",
                        "title": f"Distribution of {col}",
                        "x_col": col,
                        "reason": f"Visualize value frequency for column {col}.",
                    }
                )

    elif tool_name == "correlation_matrix":
        cols = data.get("columns", [])
        matrix = data.get("matrix", [])
        if cols and matrix:
            # Find strongest correlation
            strongest_r = 0.0
            strongest_pair = None
            for i in range(len(cols)):
                for j in range(i + 1, len(cols)):
                    r = matrix[i][j]
                    if r is not None and abs(r) > abs(strongest_r):
                        strongest_r = r
                        strongest_pair = (cols[i], cols[j])

            if strongest_pair:
                col1, col2 = strongest_pair
                corr_type = "positive" if strongest_r > 0 else "negative"
                strength = "Strong" if abs(strongest_r) >= 0.5 else "Moderate"
                txt = f"{strength} {corr_type} correlation (r={strongest_r:.2f}) between {col1} and {col2}"
                insights.append(
                    InsightItem(text=txt, category="correlation", importance="high")
                )
                narrative_parts.append(
                    f"Correlation analysis reveals a {corr_type} relationship between {col1} and {col2} with a Pearson coefficient of r={strongest_r:.2f}."
                )

            recommended_charts.append(
                {
                    "type": "heatmap",
                    "title": "Correlation Matrix",
                    "columns": cols,
                    "reason": "Analyze linear relationships across columns.",
                }
            )

    elif tool_name == "time_series_forecast":
        date_col = params.get("date_col")
        value_col = params.get("value_col")
        forecast_vals = data.get("forecast_values", [])
        forecast_dates = data.get("forecast_dates", [])
        method = data.get("method", "auto")

        if forecast_vals:
            last_forecast = forecast_vals[-1]
            periods = len(forecast_vals)
            txt = f"Forecast predicts {value_col} will reach {last_forecast:.2f} in next {periods} periods"
            insights.append(InsightItem(text=txt, category="trend", importance="high"))
            narrative_parts.append(
                f"Applying time series forecasting ({method}), {value_col} is expected to reach {last_forecast:.2f} by {forecast_dates[-1]}."
            )

            # KPI
            direction = "up" if forecast_vals[-1] > forecast_vals[0] else "down"
            kpi_metrics.append(
                KPIMetric(
                    label=f"Forecast Value ({forecast_dates[-1]})",
                    value=round(float(last_forecast), 2),
                    trend=direction,
                    comparison="vs baseline",
                    sparkline_data=[float(v) for v in forecast_vals],
                    format="number",
                )
            )

            recommended_charts.append(
                {
                    "type": "line",
                    "title": f"Forecast for {value_col} over {date_col}",
                    "x_col": date_col,
                    "y_col": value_col,
                    "reason": "View historical timeline and projected values.",
                }
            )

    elif tool_name == "kmeans_clustering":
        cols = params.get("columns", [])
        sizes = data.get("cluster_sizes", {})
        n_clusters = len(sizes)

        size_strs = [f"Group {k} ({v} items)" for k, v in sizes.items()]
        txt = f"Data segments into {n_clusters} groups: {', '.join(size_strs)}"
        insights.append(InsightItem(text=txt, category="general", importance="medium"))
        narrative_parts.append(
            f"K-Means clustering separated the observations into {n_clusters} segments."
        )

        recommended_charts.append(
            {
                "type": "scatter",
                "title": f"Cluster Segments: {cols[0]} vs {cols[1] if len(cols) > 1 else 'Index'}",
                "x_col": cols[0],
                "y_col": cols[1] if len(cols) > 1 else None,
                "columns": cols,
                "reason": "Visualize clustering patterns along core features.",
            }
        )

    elif tool_name == "linear_regression":
        x_col = params.get("x_col")
        y_col = params.get("y_col")
        r2 = data.get("r_squared", 0.0)
        sig = data.get("significant", False)
        slope = data.get("slope", 0.0)

        sig_str = "significant" if sig else "not significant"
        txt = f"{x_col} explains {r2 * 100:.1f}% of variance in {y_col} ({sig_str})"
        insights.append(
            InsightItem(text=txt, category="correlation", importance="high")
        )
        narrative_parts.append(
            f"Linear regression shows that variation in {x_col} drives {r2 * 100:.1f}% of the variance in {y_col} (slope={slope:.4f}, check={sig_str})."
        )

        recommended_charts.append(
            {
                "type": "scatter",
                "title": f"Regression: {y_col} vs {x_col}",
                "x_col": x_col,
                "y_col": y_col,
                "reason": "Plot data points with fitted linear regression line.",
            }
        )

    elif tool_name == "outlier_detection_iqr":
        col = params.get("column")
        count = data.get("outlier_count", 0)
        pct = data.get("outlier_pct", 0.0)
        bounds = data.get("bounds", {})

        if count > 0:
            txt = f"Found {count} outliers ({pct:.1f}%) in column {col}, ranging from {min(data.get('top_outliers', [0]))} to {max(data.get('top_outliers', [0]))}"
            insights.append(
                InsightItem(text=txt, category="anomaly", importance="high")
            )
            narrative_parts.append(
                f"Outlier detection flagged {count} records ({pct:.1f}%) as anomalies based on IQR bounds ({bounds.get('lower', 0):.1f} to {bounds.get('upper', 0):.1f})."
            )
        else:
            txt = f"Found 0 outliers (0.0%) in column {col}."
            insights.append(InsightItem(text=txt, category="anomaly", importance="low"))

        recommended_charts.append(
            {
                "type": "boxplot",
                "title": f"Boxplot of {col}",
                "x_col": col,
                "reason": "View range dispersion and check for anomalous items.",
            }
        )

    elif tool_name == "groupby_aggregation":
        group_col = params.get("group_col")
        agg_col = params.get("agg_col")
        agg_func = params.get("agg_func")
        groups = data.get("groups", [])
        values = data.get("values", [])

        if groups and values:
            top_cat = groups[0]
            top_val = values[0]
            second_cat = groups[1] if len(groups) > 1 else None

            if second_cat:
                txt = f"Category {top_cat} leads with {top_val:.2f} total, followed by {second_cat}"
            else:
                txt = f"Category {top_cat} leads with {top_val:.2f} total"

            insights.append(
                InsightItem(text=txt, category="general", importance="medium")
            )
            narrative_parts.append(
                f"Grouped breakdown reveals that '{top_cat}' yields the highest aggregated {agg_col} ({agg_func}={top_val:.2f})."
            )

            # KPI
            kpi_metrics.append(
                KPIMetric(
                    label=f"Top {group_col}: {top_cat}",
                    value=round(float(top_val), 2),
                    trend="up",
                    format="number",
                )
            )

            recommended_charts.append(
                {
                    "type": "bar",
                    "title": f"{agg_col} ({agg_func}) by {group_col}",
                    "x_col": group_col,
                    "y_col": agg_col,
                    "reason": "Compare values across categorical groups.",
                }
            )

    elif tool_name == "trend_analysis":
        date_col = params.get("date_col")
        value_col = params.get("value_col")
        direction = data.get("trend_direction", "flat")
        slope = data.get("slope", 0.0)
        r2 = data.get("r_squared", 0.0)

        txt = f"Trend is {direction} at rate {slope:.4f} per period (R²={r2:.4f})"
        insights.append(InsightItem(text=txt, category="trend", importance="high"))
        narrative_parts.append(
            f"Trend analysis highlights an overall {direction} slope ({slope:.4f} per unit time, R²={r2:.4f})."
        )

        # KPI
        kpi_metrics.append(
            KPIMetric(
                label=f"{value_col} Slope (rate)",
                value=round(float(slope), 4),
                trend="up" if slope > 0 else ("down" if slope < 0 else "flat"),
                format="number",
            )
        )

        recommended_charts.append(
            {
                "type": "line",
                "title": f"Temporal Trend: {value_col} vs {date_col}",
                "x_col": date_col,
                "y_col": value_col,
                "reason": "Plot raw dates against trend line.",
            }
        )

    elif tool_name == "top_n_analysis":
        col = params.get("column")
        by = params.get("by", "frequency")
        items = data.get("items", [])
        vals = data.get("values", [])

        if items:
            top_item = items[0]
            top_val = vals[0]
            txt = f"Top item in {col} is '{top_item}' with {top_val} ({by})"
            insights.append(
                InsightItem(text=txt, category="general", importance="medium")
            )
            narrative_parts.append(
                f"Rankings show '{top_item}' as the highest-ranking member in {col} ({by}={top_val})."
            )

            recommended_charts.append(
                {
                    "type": "bar",
                    "title": f"Top Items: {col}",
                    "x_col": col,
                    "reason": f"Bar chart of highest frequency counts for {col}.",
                }
            )

    elif tool_name == "distribution_analysis":
        col = params.get("column")
        skew = data.get("skewness", 0.0)
        norm = data.get("normality_test", {})

        skew_dir = "right" if skew > 0 else ("left" if skew < 0 else "symmetric")
        is_norm = norm.get("is_normal", False)
        norm_str = "normal" if is_norm else "not normal"

        txt = f"Distribution of {col} is skewed {skew_dir} (skewness={skew:.2f}), {norm_str}"
        insights.append(InsightItem(text=txt, category="general", importance="medium"))
        narrative_parts.append(
            f"Distribution analysis on {col} details a skewness of {skew:.2f} ({skew_dir}-tailed) and is classified as {norm_str} under tests."
        )

        recommended_charts.append(
            {
                "type": "histogram",
                "title": f"Distribution density of {col}",
                "x_col": col,
                "reason": "Explore value range clustering and skew.",
            }
        )
