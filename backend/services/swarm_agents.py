"""
swarm_agents.py — The 8 specialized agents for the Multi-Agent Data Analyst Swarm.

Each agent is a LangGraph node function that:
  1. Reads from SwarmState
  2. Calls the shared NVIDIA LLM (or executes code directly)
  3. Returns a partial state update

Agent Pipeline: Decomposer → Router → Data → Analysis → Visualization → Critic → Judge → Dashboard Assembler
"""

import ast
import asyncio
import datetime
import json
import logging
import os
import re
import time
import uuid
from collections import OrderedDict
from typing import Any

import numpy as np
import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage

from services.shared_llm import get_creative_llm, get_swarm_llm
from services.swarm_models import (
    ChartSpec,
    ColumnProfile,
    CriticReview,
    DashboardConfig,
    DashboardHeader,
    DataProfile,
    FilterConfig,
    InsightItem,
    KPIMetric,
    RouterPlan,
    SwarmState,
)
from services.validators import (
    _is_mock,
    _self_consistent_invoke,
    _validated_llm_call,
    router_success_cache,
)

logger = logging.getLogger("julius.swarm")

# ── Data profile cache (keyed by file path + mtime + size) ────────────
_PROFILE_CACHE_MAX = 20
_profile_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()


def _file_cache_key(path: str) -> str:
    """Fast cache key from file path, mtime, and size (avoids hashing content)."""
    try:
        stat = os.stat(path)
        return f"{path}|{int(stat.st_mtime)}|{stat.st_size}"
    except OSError:
        return path


def _is_hashable_series(series: pd.Series) -> bool:
    """Check if the series contains only hashable elements (no lists/dicts)."""
    try:
        series.dropna().head(50).unique()
        return True
    except (TypeError, ValueError):
        return False


def _safe_nunique(series: pd.Series) -> int:
    """Safely calculate nunique, handling unhashable types like lists/dicts."""
    if _is_hashable_series(series):
        try:
            return int(series.nunique())
        except (TypeError, ValueError):
            pass
    try:
        return int(series.astype(str).nunique())
    except Exception:
        return 0


def _log_entry(
    agent: str, action: str, message: str, progress: int = 0
) -> dict[str, Any]:
    """Create a structured log entry."""
    return {
        "timestamp": time.time(),
        "agent": agent,
        "action": action,
        "message": message,
        "progress": progress,
        "status": "running",
    }


# =======================================================================
# SECTION 0: SHARED UTILITIES & STATE GUARDS (Top of File)
# =======================================================================


def _ensure_dict(val: Any, name: str) -> dict[str, Any]:
    """Ensures that a value is a dictionary. If not, returns coerced or empty dictionary."""
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    logger.warning(
        f"Guard: field '{name}' was not a dict (type: {type(val)}). Coercing to empty dict."
    )
    return {}


def _ensure_list(val: Any, name: str) -> list[Any]:
    """Ensures that a value is a list. If not, returns coerced or empty list."""
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    logger.warning(
        f"Guard: field '{name}' was not a list (type: {type(val)}). Coercing to empty list."
    )
    return []


def _coerce_dict(val: Any) -> dict[str, Any]:
    """Coerce value to dictionary, parsing JSON if it's a string."""
    if isinstance(val, dict):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def _coerce_list(val: Any) -> list[Any]:
    """Coerce value to list, parsing JSON if it's a string."""
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    return []


def _safe_kpi_metric(kpi_raw: Any) -> KPIMetric:
    """Create a KPIMetric from raw dict/str with defensive mapping and defaults."""
    kpi = _coerce_dict(kpi_raw)

    # Map name, title, id, metric etc to label
    if "label" not in kpi:
        for k in ["name", "title", "metric_name", "metric", "id"]:
            if k in kpi and kpi[k] is not None:
                kpi["label"] = str(kpi[k])
                break
    if "label" not in kpi:
        kpi["label"] = "Metric"

    # Map val, amount, count, metric to value
    if "value" not in kpi:
        for k in ["val", "amount", "count", "metric", "number"]:
            if k in kpi and kpi[k] is not None:
                kpi["value"] = kpi[k]
                break
    if "value" not in kpi:
        kpi["value"] = 0.0

    # Ensure format and sparkline_data are clean
    fmt = str(kpi.get("format") or "number")
    if fmt not in ["number", "currency", "percent"]:
        fmt = "number"

    spark = kpi.get("sparkline_data")
    if not isinstance(spark, list):
        if spark is not None:
            if isinstance(spark, (int, float)):
                spark = [float(spark)]
            elif isinstance(spark, str):
                try:
                    parsed = json.loads(spark)
                    if isinstance(parsed, list):
                        spark = parsed
                    else:
                        spark = []
                except Exception:
                    spark = []
            else:
                spark = []
        else:
            spark = []

    # Clean the list elements to floats
    cleaned_spark = []
    for item in spark:
        try:
            cleaned_spark.append(float(item))
        except (ValueError, TypeError):
            pass

    return KPIMetric(
        label=str(kpi["label"]),
        value=kpi["value"],
        change_pct=kpi.get("change_pct"),
        trend=kpi.get("trend"),
        comparison=kpi.get("comparison"),
        sparkline_data=cleaned_spark,
        format=fmt,
    )


def _safe_insight_item(insight_raw: Any) -> InsightItem:
    """Create an InsightItem from raw dict/str with defensive mapping and defaults."""
    item = _coerce_dict(insight_raw)

    if "text" not in item:
        for k in ["insight", "desc", "description", "content", "message"]:
            if k in item and item[k] is not None:
                item["text"] = str(item[k])
                break
    if "text" not in item:
        item["text"] = "Key discovery in the dataset"

    category = str(item.get("category") or "general")
    if category not in ["trend", "anomaly", "correlation", "recommendation", "general"]:
        category = "general"

    importance = str(item.get("importance") or "medium")
    if importance not in ["high", "medium", "low"]:
        importance = "medium"

    return InsightItem(text=str(item["text"]), category=category, importance=importance)


def _safe_chart_spec(chart_raw: Any) -> ChartSpec:
    """Create a ChartSpec from raw dict/str with defensive mapping and defaults."""
    c = _coerce_dict(chart_raw)

    if "chart_type" not in c and "type" in c:
        c["chart_type"] = c["type"]
    if "chart_type" not in c:
        c["chart_type"] = "bar"

    if "title" not in c:
        for k in ["chart_title", "name", "label"]:
            if k in c and c[k] is not None:
                c["title"] = str(c[k])
                break
    if "title" not in c:
        c["title"] = "Data Visualization"

    return ChartSpec(
        chart_id=str(c.get("chart_id") or str(uuid.uuid4())[:8]),
        chart_type=str(c["chart_type"]),
        title=str(c["title"]),
        plotly_json=_coerce_dict(c.get("plotly_json")),
        insight_annotation=str(c.get("insight_annotation") or ""),
        width=int(c.get("width") or 1),
        height=int(c.get("height") or 1),
    )


def _detect_query_complexity(query: str) -> dict[str, Any]:
    """1. QUERY COMPLEXITY DETECTOR:
    - Word count > 50 OR contains multi-part keywords
    - Returns: {"is_complex": bool, "complexity_score": int (1-10), "detected_parts": int}
    """
    if not query:
        return {"is_complex": False, "complexity_score": 1, "detected_parts": 1}

    words = query.split()
    word_count = len(words)

    keywords = [
        "and",
        "also",
        "plus",
        "then",
        "additionally",
        "furthermore",
        "moreover",
        "first",
        "second",
        "third",
        "finally",
        "next",
        "after",
    ]

    detected_keywords = []
    for w in words:
        w_clean = w.lower().strip(".,?!;:")
        if w_clean in keywords:
            detected_keywords.append(w_clean)

    is_complex = (word_count > 50) or (len(detected_keywords) > 0)

    # Complexity score (1-10)
    score = 1
    if word_count > 50:
        score += min(4, (word_count - 50) // 10 + 1)
    score += len(detected_keywords)
    score = min(10, max(1, score))

    detected_parts = len(detected_keywords) + 1

    return {
        "is_complex": is_complex,
        "complexity_score": score,
        "detected_parts": detected_parts,
    }


def _truncate_string(text: str, max_chars: int) -> str:
    """Helper to truncate a string and preserve head and tail (20% first, 30% last)."""
    if len(text) <= max_chars:
        return text
    first_part = int(max_chars * 0.2)
    last_part = int(max_chars * 0.3)
    if first_part + last_part >= max_chars:
        return text[:first_part] + "...[truncated]..." + text[-last_part:]
    return text[:first_part] + "...[truncated]..." + text[-last_part:]


def truncate_context(val: Any, max_tokens: int) -> Any:
    """2. CONTEXT TRUNCATOR:
    - Takes any string, max_tokens estimate (1 token ≈ 4 chars)
    - If over limit, intelligently truncate: keep first 20% and last 30%
    - For structured data (JSON), preserve keys, truncate array values
    """
    max_chars = max_tokens * 4
    if isinstance(val, str):
        try:
            # Try to load as JSON to keep structure
            parsed = json.loads(val)
            truncated_parsed = truncate_context(parsed, max_tokens)
            return json.dumps(truncated_parsed)
        except Exception:
            return _truncate_string(val, max_chars)
    elif isinstance(val, dict):
        new_dict = {}
        for k, v in val.items():
            if isinstance(v, list):
                if len(v) > 10:
                    new_dict[k] = (
                        v[:5] + [f"...[truncated {len(v) - 10} elements]..."] + v[-5:]
                    )
                else:
                    new_dict[k] = [
                        truncate_context(item, max_tokens // 10) for item in v
                    ]
            elif isinstance(v, str):
                new_dict[k] = _truncate_string(v, max_chars // 5)
            elif isinstance(v, dict):
                new_dict[k] = truncate_context(v, max_tokens // 2)
            else:
                new_dict[k] = v
        return new_dict
    elif isinstance(val, list):
        if len(val) > 10:
            return val[:5] + [f"...[truncated {len(val) - 10} elements]..."] + val[-5:]
        return [truncate_context(item, max_tokens // len(val)) for item in val]
    else:
        return val


def _halve_messages_context(messages: list[Any]) -> list[Any]:
    """Helper to halve the character length of the HumanMessage content."""
    new_messages = []
    for msg in messages:
        if (
            hasattr(msg, "content")
            and isinstance(msg.content, str)
            and len(msg.content) > 100
        ):
            half_len = len(msg.content) // 2
            truncated = _truncate_string(msg.content, half_len)
            new_msg = type(msg)(content=truncated)
            new_messages.append(new_msg)
        else:
            new_messages.append(msg)
    return new_messages


async def _llm_call_with_retry(
    messages: list[Any], state: SwarmState = None, max_retries: int = 2, llm=None
) -> Any | None:
    """3. LLM CALL WRAPPER with Auto-Retry:
    - Try with full context first
    - On failure/timeout: halve context, retry (max 2 retries)
    - On final failure: return None
    - Log every attempt with emoji status
    """
    if llm is None:
        llm = get_swarm_llm()
    current_messages = list(messages)

    for attempt in range(max_retries + 1):
        try:
            status_msg = f"Attempt {attempt + 1}/{max_retries + 1}"
            if state:
                await _broadcast_progress(
                    state,
                    "llm_client",
                    "calling_llm",
                    f"Invoking LLM... ({status_msg}) 🤖",
                    0,
                    "running",
                )

            # Apply a 45s timeout to ainvoke to catch hanging states
            response = await asyncio.wait_for(
                llm.ainvoke(current_messages), timeout=45.0
            )

            if state:
                await _broadcast_progress(
                    state,
                    "llm_client",
                    "llm_success",
                    "LLM responded successfully ✅",
                    0,
                    "complete",
                )
            return response

        except Exception as e:
            logger.warning(f"⚠️ LLM call attempt {attempt + 1} failed: {e}")
            if attempt < max_retries:
                current_messages = _halve_messages_context(current_messages)
                if state:
                    await _broadcast_progress(
                        state,
                        "llm_client",
                        "llm_retry",
                        f"LLM call failed: {str(e)[:100]}. Halving context & retrying 🔄 ({status_msg}) 🔄",
                        0,
                        "retry",
                    )
            else:
                if state:
                    await _broadcast_progress(
                        state,
                        "llm_client",
                        "llm_failed",
                        f"LLM call failed after {max_retries + 1} attempts ❌",
                        0,
                        "error",
                    )
                return None


async def _broadcast_progress(
    state: SwarmState,
    agent: str,
    action: str,
    message: str,
    progress: int,
    status: str = "running",
):
    """4. PROGRESS BROADCASTER:
    - Append structured log entry to state
    - If state has "websocket_callback", call it async with the log entry
    - Format: {"timestamp": float, "agent": str, "action": str, "message": str, "progress": int, "status": "running|complete|error|retry"}
    """
    log_entry = {
        "timestamp": time.time(),
        "agent": agent,
        "action": action,
        "message": message,
        "progress": progress,
        "status": status,
    }

    if "agent_logs" not in state or state["agent_logs"] is None:
        state["agent_logs"] = []
    state["agent_logs"].append(log_entry)

    callback = state.get("websocket_callback")
    if callback:
        try:
            if asyncio.iscoroutinefunction(callback):
                await callback(log_entry)
            else:
                callback(log_entry)
        except Exception as e:
            logger.warning(f"Failed to execute websocket_callback: {e}")

    logger.info(
        f"[{agent.upper()} - {status.upper()}] {action}: {message} ({progress}%)"
    )
    return log_entry


def _safe_json_parse(text: str) -> Any | None:
    """5. SAFE JSON PARSER (improved):
    - Strip ALL markdown fences (```json, ```, `)
    - Find deepest nested JSON object/array
    - Try json.loads with strict=False first
    - On failure: try ast.literal_eval
    - On failure: use regex to extract key-value pairs
    - Return None only if absolutely unparseable and enforce dict/list returned
    """
    if not text or not isinstance(text, str):
        return None

    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    text = text.strip("`").strip()

    json_candidates = []

    # Try finding matching bracket pairs to find valid nested blocks
    def find_bracket_substrings(s, open_char, close_char):
        substrings = []
        stack = []
        for idx, char in enumerate(s):
            if char == open_char:
                stack.append(idx)
            elif char == close_char:
                if stack:
                    start = stack.pop()
                    substrings.append(s[start : idx + 1])
        return substrings

    json_candidates.extend(find_bracket_substrings(text, "{", "}"))
    json_candidates.extend(find_bracket_substrings(text, "[", "]"))
    json_candidates.append(text)

    # Clean and sort candidates by length descending
    json_candidates = sorted(
        list(set([c.strip() for c in json_candidates if c.strip()])),
        key=len,
        reverse=True,
    )

    for cand in json_candidates:
        try:
            res = json.loads(cand, strict=False)
            if isinstance(res, (dict, list)):
                return res
        except Exception:
            pass

        try:
            # Try literal eval (replacing json null/booleans)
            python_cand = (
                cand.replace("true", "True")
                .replace("false", "False")
                .replace("null", "None")
            )
            res = ast.literal_eval(python_cand)
            if isinstance(res, (dict, list)):
                return res
        except Exception:
            pass

    # Regex key-value pair extraction fallback (for simple dictionary/JSON object)
    for cand in json_candidates:
        if cand.startswith("{") and cand.endswith("}"):
            try:
                pairs = re.findall(
                    r'"([^"\\]*(?:\\.[^"\\]*)*)"\s*:\s*("(?:[^"\\]*(?:\\.[^"\\]*)*)"|\d+(?:\.\d+)?|true|false|null|\[[^\]]*\]|\{[^\}]*\})',
                    cand,
                )
                if pairs:
                    parsed_dict = {}
                    for k, v in pairs:
                        v = v.strip()
                        if v.startswith('"') and v.endswith('"'):
                            parsed_dict[k] = v[1:-1]
                        elif v == "true":
                            parsed_dict[k] = True
                        elif v == "false":
                            parsed_dict[k] = False
                        elif v == "null":
                            parsed_dict[k] = None
                        elif re.match(r"^\d+$", v):
                            parsed_dict[k] = int(v)
                        elif re.match(r"^\d+\.\d+$", v):
                            parsed_dict[k] = float(v)
                        else:
                            try:
                                parsed_dict[k] = json.loads(v, strict=False)
                            except Exception:
                                parsed_dict[k] = v
                    if isinstance(parsed_dict, dict):
                        return parsed_dict
            except Exception:
                pass

    return None


# =======================================================================
# SECTION 1: DECOMPOSER AGENT (Pre-Router)
# =======================================================================

_DECOMPOSER_SYSTEM = """
You are a Query Decomposer. Analyze the user's request and break it into manageable sub-tasks.

COMPLEXITY INDICATORS:
- Word count > 50
- Contains: and, also, plus, then, additionally, furthermore, moreover
- Contains numbered steps: first, second, third, 1., 2., 3.
- Multiple distinct analysis requests in one sentence
- Asks for both analysis AND visualization AND forecasting

OUTPUT FORMAT (strict JSON, no markdown):
{
  "is_complex": true,
  "complexity_score": 1-10,
  "sub_queries": [
    "Analyze monthly sales trends from the dataset",
    "Identify top 5 products by total revenue",
    "Forecast next quarter using 12-month historical data",
    "Create executive summary with 4 KPI cards"
  ],
  "main_goal": "One-sentence summary of overall objective",
  "execution_order": "sequential", // or "parallel" if sub-queries are independent
  "estimated_charts": 3-6,
  "estimated_kpis": 2-4
}

RULES:
- Each sub-query must be self-contained (< 20 words)
- Sub-queries should NOT depend on each other's output
- If simple query: sub_queries = [], is_complex = false
- NEVER hallucinate columns — use generic terms like "the dataset", "relevant columns"
"""


def _fallback_sub_queries(query: str) -> list[str]:
    """Fallback generator for sub-queries on LLM failure."""
    words = [
        w.strip("?,.!")
        for w in query.split()
        if len(w) > 4
        and w.lower() not in ["analyze", "dataset", "column", "correlation"]
    ]
    keywords = " ".join(words[:3]) if words else "the dataset"
    return [
        f"Perform descriptive analysis on {keywords}",
        f"Generate visualizations and key insights for {keywords}",
    ]


async def decomposer_agent_node(state: SwarmState) -> dict[str, Any]:
    """🕵️ Decomposer Agent — Pre-router node that breaks down complex queries."""
    logger.info("🕵️ Decomposer Agent: Analyzing query complexity...")

    # Guard state
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    query = str(state.get("user_query") or "")
    det = _detect_query_complexity(query)

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    log_entry = {
        "timestamp": time.time(),
        "agent": "decomposer",
        "action": "analyzing",
        "message": "Analyzing query complexity...",
        "progress": 2,
        "status": "running",
    }
    logs.append(log_entry)

    temp_state = {**state, "agent_logs": logs}

    # If simple: return immediately, skip to router
    if not det["is_complex"]:
        log_entry_complete = {
            "timestamp": time.time(),
            "agent": "decomposer",
            "action": "complete",
            "message": "Query is simple. Skipping to router.",
            "progress": 5,
            "status": "complete",
        }
        logs.append(log_entry_complete)
        return {
            "decomposed_queries": [],
            "active_agent": "router_agent",
            "agent_logs": logs,
        }

    await _broadcast_progress(
        temp_state,
        "decomposer",
        "decomposing",
        "Query is complex. Decomposing...",
        3,
        "running",
    )

    llm_msg = f"USER QUERY: {query}\n\nDecompose this query as JSON."
    sub_queries = []

    try:
        response = await _llm_call_with_retry(
            [SystemMessage(content=_DECOMPOSER_SYSTEM), HumanMessage(content=llm_msg)],
            state=temp_state,
        )

        if response:
            decomp_dict = _coerce_dict(_safe_json_parse(response.content))
            if decomp_dict:
                sub_queries = _coerce_list(decomp_dict.get("sub_queries"))

        if not sub_queries:
            sub_queries = _fallback_sub_queries(query)
    except Exception as e:
        logger.error(f"🕵️ Decomposer Agent failed: {e}")
        sub_queries = _fallback_sub_queries(query)

    await _broadcast_progress(
        temp_state,
        "decomposer",
        "complete",
        f"Decomposed query into {len(sub_queries)} sub-queries",
        5,
        "complete",
    )

    return {
        "decomposed_queries": _coerce_list(sub_queries),
        "active_agent": "router_agent",
        "agent_logs": temp_state["agent_logs"],
    }


# =======================================================================
# SECTION 2: ROUTER AGENT (ENHANCED)
# =======================================================================

_ROUTER_SYSTEM = """
You are the Router Agent. Parse the user's problem statement and plan the workflow.
Output a JSON plan with EXACTLY this schema:
{
  "data_sources": ["csv"],
  "analysis_types": ["descriptive"],
  "chart_types": ["bar"],
  "dashboard_layout": "grid",
  "special_requirements": [],
  "summary": "Brief description of the plan"
}

ALLOWED VALUES:
- data_sources: "csv"
- analysis_types: "descriptive", "diagnostic", "predictive", "prescriptive"
- chart_types: "line", "bar", "scatter", "heatmap", "donut", "pie", "histogram", "boxplot"
- dashboard_layout: "grid", "story", "executive"

PERFECT EXAMPLES:
Example 1:
{
  "data_sources": ["csv"],
  "analysis_types": ["descriptive", "diagnostic"],
  "chart_types": ["line", "bar"],
  "dashboard_layout": "grid",
  "special_requirements": [],
  "summary": "Descriptive and diagnostic analysis of monthly sales revenue trends"
}

Example 2:
{
  "data_sources": ["csv"],
  "analysis_types": ["descriptive", "predictive"],
  "chart_types": ["scatter", "line"],
  "dashboard_layout": "executive",
  "special_requirements": ["forecasting"],
  "summary": "Descriptive and forecasting analysis for product demand prediction"
}

BAD EXAMPLE:
{
  "summary": "I will perform a descriptive analysis on sales trends."
}
Explanation of bad example: Missing required JSON fields, not valid JSON plan, and contains free-form text outside JSON.

RULES:
- Output ONLY valid, raw JSON. Do not include markdown blocks, explanation text, or extra fields.
- Do not perform analysis. Just plan.
"""

_SUB_QUERY_ROUTER_SYSTEM = """
You are a Sub-Query Router. Analyze this sub-query and decide the data sources, analysis types, and chart types.

Output a JSON plan with EXACTLY this schema (no extra keys, no markdown, just raw JSON):
{
  "data_sources": ["csv"],
  "analysis_types": ["descriptive"],
  "chart_types": ["bar"],
  "dashboard_layout": "grid",
  "special_requirements": [],
  "summary": "Short sub-query plan description"
}
"""


def _compress_profile_for_router(profile: Any | None) -> str:
    """Context compression helper for router to prevent LLM overload."""
    profile_dict = _coerce_dict(profile)
    if not profile_dict:
        return "No data profile available."

    rep = str(profile_dict)
    if len(rep) <= 1000:
        return profile_dict.get("schema_summary", rep)

    cols = profile_dict.get("columns", [])
    col_desc = []
    for c in cols[:10]:
        c_dict = _coerce_dict(c)
        col_desc.append(f"  - {c_dict.get('name')} ({c_dict.get('dtype')})")

    summary = (
        f"Dataset Info:\n"
        f"Row Count: {profile_dict.get('row_count')}\n"
        f"Column Count: {profile_dict.get('column_count')}\n"
        f"Top 10 Columns:\n" + "\n".join(col_desc)
    )
    return summary


async def router_agent_node(state: SwarmState) -> dict[str, Any]:
    """🚀 Router Agent — Handles simple and decomposed queries."""
    logger.info("🚀 Router Agent: Planning analysis workflow...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state, "router", "routing", "Planning analysis workflow...", 6, "running"
    )

    sub_queries = _ensure_list(state.get("decomposed_queries"), "decomposed_queries")
    profile = _ensure_dict(state.get("data_profile"), "data_profile")

    profile_summary = _compress_profile_for_router(profile)

    fallback_plan = {
        "data_sources": ["csv"],
        "analysis_types": ["descriptive", "diagnostic"],
        "chart_types": ["bar", "line", "scatter"],
        "dashboard_layout": "grid",
        "special_requirements": [],
        "summary": "General exploratory data analysis with visualizations",
    }

    # Cache lookup
    col_names = []
    if profile:
        col_names = [
            c.get("name")
            for c in _ensure_list(profile.get("columns"), "columns")
            if isinstance(c, dict)
        ]

    cached_plan = router_success_cache.get(state["user_query"], col_names)
    if cached_plan:
        logger.info("Router Agent: SUCCESS CACHE HIT!")
        await _broadcast_progress(
            temp_state,
            "router",
            "cache_hit",
            "Reusing cached Router Plan.",
            10,
            "complete",
        )
        return {
            "router_plan": cached_plan,
            "active_agent": "data_agent",
            "agent_logs": temp_state["agent_logs"],
        }

    if not sub_queries:
        # For SIMPLE queries: call LLM with self-consistency voting
        user_msg = (
            f"USER QUERY: {state['user_query']}\n\n"
            f"DATA PROFILE:\n{profile_summary}\n\n"
            f"DATA SOURCE: {state.get('data_source_type', 'csv')} file at {state.get('data_source_path', 'unknown')}\n\n"
            "Create the analysis plan as JSON."
        )

        try:
            llm = get_swarm_llm()
            plan_dict = await _self_consistent_invoke(
                llm=llm,
                system_msg=_ROUTER_SYSTEM,
                human_msg=user_msg,
                pydantic_schema=RouterPlan,
                state=temp_state,
            )

            # Cache the successful plan
            router_success_cache.set(
                state["user_query"], col_names, plan_dict, score=1.0
            )

        except Exception as e:
            logger.error(f"🚀 Router Agent error: {e}")
            plan_dict = fallback_plan

        await _broadcast_progress(
            temp_state,
            "router",
            "complete",
            f"Plan ready: {plan_dict.get('summary', '')}",
            10,
            "complete",
        )

        return {
            "router_plan": _coerce_dict(plan_dict),
            "active_agent": "data_agent",
            "agent_logs": temp_state["agent_logs"],
        }

    else:
        # For COMPLEX queries: create a MASTER PLAN that unions all sub-query plans
        await _broadcast_progress(
            temp_state,
            "router",
            "routing",
            f"Processing {len(sub_queries)} sub-queries...",
            7,
            "running",
        )

        async def run_sub_query_router(sub_q):
            user_msg = (
                f"SUB-QUERY: {sub_q}\n\n"
                f"DATA PROFILE:\n{profile_summary}\n\n"
                "Create the sub-query analysis plan as JSON."
            )
            try:
                llm = get_swarm_llm()
                parsed = await _validated_llm_call(
                    llm=llm,
                    system_msg=_SUB_QUERY_ROUTER_SYSTEM,
                    human_msg=user_msg,
                    pydantic_schema=RouterPlan,
                    max_retries=1,
                )
                return parsed
            except Exception as e:
                logger.warning(f"Error routing sub-query '{sub_q}': {e}")
            return None

        tasks = [run_sub_query_router(q) for q in sub_queries]
        sub_plans = await asyncio.gather(*tasks)
        sub_plans = [_coerce_dict(p) for p in sub_plans if p]

        if not sub_plans:
            logger.warning(
                "🚀 Router: All sub-query routing failed, using fallback master plan"
            )
            master_plan = fallback_plan
        else:
            data_sources = list(
                set(sum([_coerce_list(p.get("data_sources")) for p in sub_plans], []))
            )
            analysis_types = list(
                set(sum([_coerce_list(p.get("analysis_types")) for p in sub_plans], []))
            )
            chart_types = list(
                set(sum([_coerce_list(p.get("chart_types")) for p in sub_plans], []))
            )

            if not data_sources:
                data_sources = ["csv"]
            if not analysis_types:
                analysis_types = ["descriptive"]
            if not chart_types:
                chart_types = ["bar", "line"]

            special_requirements = list(
                set(
                    sum(
                        [
                            _coerce_list(p.get("special_requirements"))
                            for p in sub_plans
                        ],
                        [],
                    )
                )
            )

            layouts = [p.get("dashboard_layout", "grid") for p in sub_plans]
            if len(chart_types) > 4:
                dashboard_layout = "grid"
            elif any("story" in str(lay) for lay in layouts):
                dashboard_layout = "story"
            elif any("executive" in str(lay) or "kpi" in str(lay) for lay in layouts):
                dashboard_layout = "executive"
            else:
                dashboard_layout = "grid"

            summaries = [p.get("summary", "") for p in sub_plans if p.get("summary")]
            combined_summary = "Combined master plan: " + "; ".join(summaries)
            if len(combined_summary) > 200:
                combined_summary = combined_summary[:197] + "..."

            master_plan = {
                "data_sources": data_sources,
                "analysis_types": analysis_types,
                "chart_types": chart_types,
                "dashboard_layout": dashboard_layout,
                "special_requirements": special_requirements,
                "summary": combined_summary,
            }

            # Cache the master plan
            router_success_cache.set(
                state["user_query"], col_names, master_plan, score=1.0
            )

        await _broadcast_progress(
            temp_state,
            "router",
            "complete",
            f"Master plan ready: {master_plan.get('summary', '')}",
            10,
            "complete",
        )

        return {
            "router_plan": _coerce_dict(master_plan),
            "active_agent": "data_agent",
            "agent_logs": temp_state["agent_logs"],
        }


# =======================================================================
# SECTION 3: DATA AGENT (ENHANCED)
# =======================================================================


async def data_agent_node(state: SwarmState) -> dict[str, Any]:
    """🔧 Data Agent — Loads, cleans, validates, and profiles the dataset."""
    logger.info("🔧 Data Agent: Loading and cleaning data...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state, "data_agent", "loading", "Loading dataset...", 15, "running"
    )

    file_path = str(state.get("data_source_path") or "")
    file_type = str(state.get("data_source_type") or "csv")

    if not file_path or not os.path.exists(file_path):
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "error",
            f"Dataset file not found at: {file_path}",
            15,
            "error",
        )
        return {
            "error": f"Dataset file not found at {file_path}. Please check the file path.",
            "active_agent": "error",
            "agent_logs": temp_state["agent_logs"],
        }

    # ── Check profile cache ──────────────────────────────────────────
    try:
        fkey = _file_cache_key(file_path)
        if fkey in _profile_cache:
            logger.info("🔧 Data Agent: Using cached profile")
            cached = _profile_cache[fkey]
            _profile_cache.move_to_end(fkey)  # LRU touch
            logs.append(
                _log_entry("data_agent", "cache_hit", "Using cached data profile", 30)
            )
            return {
                "data_profile": _coerce_dict(cached["profile"]),
                "cleaned_data_path": cached["cleaned_path"],
                "active_agent": "analysis_agent",
                "agent_logs": logs,
            }
    except Exception:
        fkey = None

    # ── Load and detect encoding ──────────────────────────────────────
    enc_worked = None
    if file_type == "excel":
        enc_worked = "excel"
    else:
        for enc in ["utf-8", "latin-1", "cp1252"]:
            try:
                pd.read_csv(file_path, encoding=enc, nrows=5)
                enc_worked = enc
                break
            except Exception:
                continue

        if not enc_worked:
            try:
                import chardet

                with open(file_path, "rb") as f:
                    raw_data = f.read(100000)
                    det = chardet.detect(raw_data)
                    enc_worked = det.get("encoding")
            except Exception as e:
                logger.warning(f"chardet failed: {e}")

        if not enc_worked:
            await _broadcast_progress(
                temp_state,
                "data_agent",
                "error",
                "Failed to load CSV with standard encodings.",
                15,
                "error",
            )
            return {
                "error": "Failed to load CSV with any encoding. Try saving as UTF-8 CSV.",
                "active_agent": "error",
                "agent_logs": temp_state["agent_logs"],
            }

    await _broadcast_progress(
        temp_state,
        "data_agent",
        "encoding_detected",
        f"Encoding detected: {enc_worked}",
        17,
        "running",
    )

    # ── Analyze dimensions and apply Large File Handling & Column Limits ──
    file_size = os.path.getsize(file_path)
    is_large_file = file_size > 100 * 1024 * 1024

    # Determine schema & columns via a sample
    if file_type == "excel":
        df_sample = pd.read_excel(file_path, nrows=1000)
    else:
        df_sample = pd.read_csv(file_path, encoding=enc_worked, nrows=10000)

    col_count = len(df_sample.columns)
    keep_cols = list(df_sample.columns)

    # Column limits: keep first 30 + datetime + numeric
    if col_count > 50:
        datetime_cols = []
        for col in df_sample.columns:
            col_lower = col.lower()
            if "date" in col_lower or "time" in col_lower or "dt" in col_lower:
                datetime_cols.append(col)
        numeric_cols = df_sample.select_dtypes(include=[np.number]).columns.tolist()

        keep_cols = list(df_sample.columns[:30])
        for col in datetime_cols + numeric_cols:
            if col not in keep_cols:
                keep_cols.append(col)

        df_sample = df_sample[keep_cols]
        msg = f"Truncated from {col_count} to {len(keep_cols)} columns for performance"
        logger.info(msg)
        await _broadcast_progress(
            temp_state, "data_agent", "columns_truncated", msg, 18, "running"
        )

    # ── Missing value configuration ───────────────────────────────────
    null_fills = {}
    missing_actions = []
    for col in keep_cols:
        null_pct = df_sample[col].isnull().mean() * 100
        if null_pct > 0:
            if pd.api.types.is_numeric_dtype(df_sample[col]):
                median_val = df_sample[col].median()
                if pd.isna(median_val):
                    median_val = 0.0
                null_fills[col] = median_val
                missing_actions.append(
                    f"Filled {col} nulls ({null_pct:.1f}%) with median={median_val:.2f}"
                )
            elif pd.api.types.is_string_dtype(
                df_sample[col]
            ) or pd.api.types.is_object_dtype(df_sample[col]):
                mode_val = df_sample[col].mode()
                fill_val = mode_val.iloc[0] if not mode_val.empty else "Unknown"
                null_fills[col] = fill_val
                missing_actions.append(
                    f"Filled {col} nulls ({null_pct:.1f}%) with mode='{fill_val}'"
                )
            else:
                null_fills[col] = "ffill_bfill"
                missing_actions.append(
                    f"Forward/back-filled {col} nulls ({null_pct:.1f}%)"
                )

    # ── Outlier detection configuration ──────────────────────────────
    outlier_bounds = {}
    outlier_actions = []
    for col in df_sample.select_dtypes(include=[np.number]).columns:
        Q1 = df_sample[col].quantile(0.25)
        Q3 = df_sample[col].quantile(0.75)
        IQR = Q3 - Q1
        if IQR > 0:
            lower = Q1 - 1.5 * IQR
            upper = Q3 + 1.5 * IQR
            outlier_bounds[col] = (lower, upper)
            outlier_count = ((df_sample[col] < lower) | (df_sample[col] > upper)).sum()
            if outlier_count > 0:
                outlier_actions.append(
                    f"{col}: {outlier_count} outliers detected in sample (IQR: {lower:.2f}–{upper:.2f}), flagged but kept"
                )

    # ── Type conversion configuration ──────────────────────────────────
    type_conversions = []
    datetime_conversions = []
    numeric_conversions = []
    category_conversions = []

    for col in keep_cols:
        if pd.api.types.is_object_dtype(df_sample[col]):
            col_lower = col.lower()
            is_date_like_name = any(
                w in col_lower
                for w in [
                    "date",
                    "time",
                    "year",
                    "month",
                    "day",
                    "created",
                    "updated",
                    "dt",
                    "timestamp",
                ]
            )
            sample_vals = df_sample[col].dropna().head(50)
            is_date_parseable = False
            if not sample_vals.empty:
                try:
                    pd.to_datetime(sample_vals, format="mixed", errors="raise")
                    is_date_parseable = True
                except (ValueError, TypeError):
                    pass

            if is_date_like_name or is_date_parseable:
                datetime_conversions.append(col)
                type_conversions.append(f"{col}: object → datetime")
                continue

            is_numeric_parseable = False
            if not sample_vals.empty:
                try:
                    pd.to_numeric(sample_vals, errors="raise")
                    is_numeric_parseable = True
                except (ValueError, TypeError):
                    pass

            if is_numeric_parseable:
                numeric_conversions.append(col)
                type_conversions.append(f"{col}: object → numeric")
                continue

            n_uniq = _safe_nunique(df_sample[col])
            if n_uniq < 20:
                category_conversions.append((col, n_uniq))
                type_conversions.append(f"{col}: object → category ({n_uniq} unique)")

    def clean_chunk(chunk_df: pd.DataFrame) -> pd.DataFrame:
        chunk_df = chunk_df[keep_cols].copy()

        # Fill nulls
        for col, fill_val in null_fills.items():
            if fill_val == "ffill_bfill":
                chunk_df[col] = chunk_df[col].ffill().bfill()
            else:
                chunk_df[col] = chunk_df[col].fillna(fill_val)

        # Type conversions
        for col in datetime_conversions:
            try:
                chunk_df[col] = pd.to_datetime(
                    chunk_df[col], format="mixed", errors="coerce"
                )
            except Exception:
                pass
        for col in numeric_conversions:
            try:
                chunk_df[col] = pd.to_numeric(chunk_df[col], errors="coerce")
            except Exception:
                pass
        for col, n_uniq in category_conversions:
            try:
                chunk_df[col] = chunk_df[col].astype("category")
            except Exception:
                pass

        return chunk_df

    # Estimate total rows
    total_rows_est = 0
    if file_type == "excel":
        total_rows_est = len(df_sample)
    else:
        try:
            with open(file_path, "r", encoding=enc_worked, errors="ignore") as f:
                total_rows_est = sum(1 for _ in f) - 1
        except Exception:
            total_rows_est = len(df_sample)

    use_chunksize = total_rows_est > 500000
    job_id = str(state.get("job_id") or "unknown")
    cleaned_dir = os.path.join("uploads", "cleaned")
    os.makedirs(cleaned_dir, exist_ok=True)
    cleaned_path = os.path.join(cleaned_dir, f"cleaned_{job_id}.csv")

    await _broadcast_progress(
        temp_state, "data_agent", "cleaning_nulls", "Cleaning nulls...", 20, "running"
    )

    if use_chunksize:
        logger.info(
            f"🔧 Data Agent: Processing {total_rows_est} rows using pandas chunksize"
        )
        first_chunk = True
        total_rows_cleaned = 0

        for chunk in pd.read_csv(file_path, encoding=enc_worked, chunksize=100000):
            cleaned = clean_chunk(chunk)
            total_rows_cleaned += len(cleaned)
            if first_chunk:
                cleaned.to_csv(cleaned_path, index=False, mode="w")
                first_chunk = False
            else:
                cleaned.to_csv(cleaned_path, index=False, mode="a", header=False)

        await _broadcast_progress(
            temp_state,
            "data_agent",
            "nulls_fixed",
            f"Nulls fixed across {total_rows_cleaned} rows",
            22,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "detecting_outliers",
            "Detecting outliers...",
            24,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "outliers_flagged",
            "Outliers checked and flagged",
            26,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "type_converting",
            "Converting column types...",
            28,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "types_converted",
            f"Converted {len(type_conversions)} columns",
            30,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "profiling",
            "Profiling large dataset...",
            32,
            "running",
        )

        # Sampling for profiling
        df_profile = pd.read_csv(cleaned_path, nrows=100000)
        outlier_actions.append("Large dataset detected, sampled for analysis")
    else:
        # Load and clean standard size dataset
        if file_type == "excel":
            df = pd.read_excel(file_path)
        else:
            df = pd.read_csv(file_path, encoding=enc_worked)

        df = clean_chunk(df)
        df.to_csv(cleaned_path, index=False)
        total_rows_cleaned = len(df)

        await _broadcast_progress(
            temp_state,
            "data_agent",
            "nulls_fixed",
            f"Nulls fixed across {total_rows_cleaned} rows",
            22,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "detecting_outliers",
            "Detecting outliers...",
            24,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "outliers_flagged",
            f"Outliers flagged ({len(outlier_actions)})",
            26,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "type_converting",
            "Converting column types...",
            28,
            "running",
        )
        await _broadcast_progress(
            temp_state,
            "data_agent",
            "types_converted",
            f"Converted {len(type_conversions)} columns",
            30,
            "running",
        )
        await _broadcast_progress(
            temp_state, "data_agent", "profiling", "Profiling dataset...", 32, "running"
        )

        if is_large_file and total_rows_cleaned > 100000:
            df_profile = df.head(100000).copy()
            outlier_actions.append("Large dataset detected, sampled for analysis")
        else:
            df_profile = df

    # ── Build profile from df_profile ────────────────────────────────
    columns_profile = []
    for col in df_profile.columns:
        col_dtype = str(df_profile[col].dtype)
        sample_vals = df_profile[col].dropna().head(3).tolist()
        safe_samples = []
        for v in sample_vals:
            if hasattr(v, "item"):
                safe_samples.append(v.item())
            elif isinstance(v, pd.Timestamp):
                safe_samples.append(str(v))
            else:
                safe_samples.append(v)
        columns_profile.append(
            ColumnProfile(
                name=col,
                dtype=col_dtype,
                null_count=int(df_profile[col].isnull().sum()),
                null_pct=float(df_profile[col].isnull().mean() * 100),
                unique_count=_safe_nunique(df_profile[col]),
                sample_values=safe_samples,
            )
        )

    # Sample rows for preview
    preview_df = df_profile.head(5).copy()
    for col in preview_df.columns:
        if isinstance(preview_df[col].dtype, pd.CategoricalDtype):
            preview_df[col] = preview_df[col].astype(str)
    sample_rows = preview_df.fillna("").to_dict(orient="records")
    safe_sample_rows = []
    for row in sample_rows:
        safe_row = {}
        for k, v in row.items():
            if hasattr(v, "item"):
                safe_row[k] = v.item()
            elif isinstance(v, pd.Timestamp):
                safe_row[k] = str(v)
            else:
                safe_row[k] = v
        safe_sample_rows.append(safe_row)

    schema_lines = []
    for cp in columns_profile:
        schema_lines.append(
            f"  - {cp.name} ({cp.dtype}): {cp.unique_count} unique, {cp.null_pct:.1f}% null"
        )
    schema_summary = (
        f"Dataset: {total_rows_cleaned} rows × {len(keep_cols)} cols\nColumns:\n"
        + "\n".join(schema_lines)
    )

    profile = DataProfile(
        status="cleaned",
        row_count=total_rows_cleaned,
        column_count=len(keep_cols),
        columns=columns_profile,
        missing_value_actions=missing_actions,
        outlier_actions=outlier_actions,
        type_conversions=type_conversions,
        sample_rows=safe_sample_rows,
        file_path=cleaned_path,
        schema_summary=schema_summary,
    )

    profile_dict = profile.model_dump()
    profile_dict["file_path"] = cleaned_path

    # Cache the profile (with LRU eviction)
    if fkey:
        _profile_cache[fkey] = {"profile": profile_dict, "cleaned_path": cleaned_path}
        _profile_cache.move_to_end(fkey)
        while len(_profile_cache) > _PROFILE_CACHE_MAX:
            _profile_cache.popitem(last=False)

    await _broadcast_progress(
        temp_state,
        "data_agent",
        "profile_complete",
        "Profiling complete",
        35,
        "complete",
    )

    return {
        "data_profile": _coerce_dict(profile_dict),
        "cleaned_data_path": cleaned_path,
        "active_agent": "analysis_agent",
        "agent_logs": temp_state["agent_logs"],
    }


# =======================================================================
# SECTION 4: ANALYSIS AGENT (SPLIT CHAIN OF FOCUSED PROMPTS)
# =======================================================================

_ANALYSIS_TOOL_PLAN_SYSTEM = """
You are the Analysis Agent. You analyze data by SELECTING from pre-built tools.
You do NOT write Python code in the default flow. You do NOT invent functions.
You ONLY choose which tools to run and what parameters to pass.

AVAILABLE TOOLS:
descriptive_stats — Basic statistics (mean, std, min, max, quartiles)
params: {"columns": ["col1", "col2"]}
correlation_matrix — Correlation heatmap data
params: {"columns": ["col1", "col2", "col3"]}
time_series_forecast — Forecast future values
params: {"date_col": "date", "value_col": "sales", "periods": 6}
kmeans_clustering — Segment data into groups
params: {"columns": ["age", "income"], "n_clusters": 3}
linear_regression — Relationship between two variables
params: {"x_col": "marketing", "y_col": "revenue"}
outlier_detection_iqr — Find anomalies
params: {"column": "price"}
groupby_aggregation — Summarize by category
params: {"group_col": "category", "agg_col": "sales", "agg_func": "sum"}
trend_analysis — Detect trends over time
params: {"date_col": "date", "value_col": "sales"}
top_n_analysis — Rank top items
params: {"column": "product", "n": 10, "by": "frequency"}
distribution_analysis — Understand value distribution
params: {"column": "age"}

RULES:
1. Output ONLY a JSON array of tool calls.
Each tool call: {"tool": "name", "params": {...}, "reason": "why this tool"}
Use ONLY column names from the provided data profile.
NEVER invent tools not in the list.
NEVER write Python code.
Select 2-5 tools maximum for any query.
Match tool to query intent:
"trends" → trend_analysis + time_series_forecast
"compare" → groupby_aggregation
"relationship" → correlation_matrix + linear_regression
"segments" → kmeans_clustering
"anomalies" → outlier_detection_iqr
"top" → top_n_analysis
"overview" → descriptive_stats + distribution_analysis

OUTPUT FORMAT FOR TOOL PLAN (JSON array of tool calls):
[
  {"tool": "descriptive_stats", "params": {"columns": ["Score", "Strike Rate"]}, "reason": "Understand basic statistics"},
  {"tool": "groupby_aggregation", "params": {"group_col": "Type of Match", "agg_col": "Score", "agg_func": "mean"}, "reason": "Compare average scores by match format"}
]

EMERGENCY CUSTOM CALCULATION RULE:
If and ONLY if the user request requires a custom calculation or mathematical formula that is NOT covered by any of the pre-built tools (for example, "Calculate custom metric: (sales - cost) / hours" or "Compute ratio of X to Y"), you may use the sandbox execution.
To use the sandbox execution, you MUST output a single JSON object instead of an array, formatted as follows:
{
  "execution_method": "sandbox",
  "sandbox_code": "result = (df['sales'] - df['cost']) / df['hours']",
  "reason": "Explain why pre-built tools do not cover this calculation."
}
Keep the sandbox code minimal, safe, and assign the final Pandas Series or DataFrame or Value to the 'result' variable. Do NOT import modules. When dropping columns, always specify axis=1 or use columns= (e.g., df.drop(columns=['col'])).
"""


def _score_and_select_columns(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Score each column by importance and select top 12 to compress context."""
    scores = []
    for col in df.columns:
        score = 0
        col_lower = col.lower()
        is_num = pd.api.types.is_numeric_dtype(df[col])
        is_dt = (
            pd.api.types.is_datetime64_any_dtype(df[col])
            or "date" in col_lower
            or "time" in col_lower
        )

        try:
            uniq = _safe_nunique(df[col])
        except Exception:
            uniq = 0

        if is_num:
            if any(
                kw in col_lower
                for kw in ["revenue", "sales", "profit", "amount", "price"]
            ):
                score += 10
            elif any(kw in col_lower for kw in ["count", "quantity", "volume"]):
                score += 8
            else:
                score += 5
        elif is_dt:
            score += 7
        elif uniq < 20:
            score += 3
        else:
            score -= 5

        scores.append((col, score))

    sorted_cols = sorted(scores, key=lambda x: x[1], reverse=True)
    top_12 = sorted_cols[:12]

    selected_profiles = []
    for col, score in top_12:
        col_type = str(df[col].dtype)
        null_pct = float(df[col].isnull().mean() * 100)
        uniq = _safe_nunique(df[col])

        info = {
            "name": col,
            "type": col_type,
            "unique_count": uniq,
            "null_pct": null_pct,
        }
        if pd.api.types.is_numeric_dtype(df[col]):
            col_data = df[col].dropna()
            if len(col_data) > 0:
                info["min"] = float(col_data.min())
                info["max"] = float(col_data.max())
                info["mean"] = float(col_data.mean())
        selected_profiles.append(info)

    return selected_profiles


def _compress_numeric_stats(df: pd.DataFrame) -> str:
    """Compress numeric statistics to prevent LLM token overflow."""
    numeric_scores = []
    for col in df.select_dtypes(include=[np.number]).columns:
        col_lower = col.lower()
        score = 0
        if any(
            kw in col_lower for kw in ["revenue", "sales", "profit", "amount", "price"]
        ):
            score += 10
        elif any(kw in col_lower for kw in ["count", "quantity", "volume"]):
            score += 8
        else:
            score += 5
        numeric_scores.append((col, score))

    top_6_numeric = sorted(numeric_scores, key=lambda x: x[1], reverse=True)[:6]

    stats_lines = []
    for col, _ in top_6_numeric:
        col_data = df[col].dropna()
        if len(col_data) > 0:
            mean = col_data.mean()
            median = col_data.median()
            std = col_data.std()
            cmin = col_data.min()
            cmax = col_data.max()
            stats_lines.append(
                f"{col}: mean={mean:.2f}, med={median:.2f}, std={std:.2f}, range=[{cmin:.2f}-{cmax:.2f}]"
            )

    return "\n".join(stats_lines) if stats_lines else "No numeric columns found"


def _filter_and_fix_hallucinations(text: str, columns: list[str]) -> str:
    """Filter out hallucinated column names and replace with generic terms."""
    words = re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_]*\b", text)
    columns_lower = {c.lower(): c for c in columns}

    for w in words:
        w_lower = w.lower()
        if w_lower in columns_lower:
            text = re.sub(rf"\b{w}\b", columns_lower[w_lower], text)
        elif "_" in w or w_lower in [
            "sales",
            "revenue",
            "profit",
            "amount",
            "price",
            "quantity",
            "discount",
            "id",
        ]:
            if w_lower not in columns_lower:
                text = re.sub(rf"\b{w}\b", "a key metric", text)
    return text


def _infer_charts_from_data(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Helper to recommend basic charts for fallback."""
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    date_cols = [
        col
        for col in df.columns
        if pd.api.types.is_datetime64_any_dtype(df[col])
        or "date" in col.lower()
        or "time" in col.lower()
    ]
    cat_cols = [
        col
        for col in df.columns
        if pd.api.types.is_object_dtype(df[col]) and _safe_nunique(df[col]) < 20
    ]

    charts = []
    if date_cols and numeric_cols:
        charts.append(
            {
                "type": "line",
                "title": f"{numeric_cols[0]} Over Time",
                "x_col": date_cols[0],
                "y_col": numeric_cols[0],
                "reason": "Temporal trend analysis",
            }
        )
    if cat_cols and numeric_cols:
        charts.append(
            {
                "type": "bar",
                "title": f"{numeric_cols[0]} by {cat_cols[0]}",
                "x_col": cat_cols[0],
                "y_col": numeric_cols[0],
                "reason": "Categorical breakdown",
            }
        )
    if len(numeric_cols) >= 2:
        charts.append(
            {
                "type": "scatter",
                "title": f"{numeric_cols[0]} vs {numeric_cols[1]}",
                "x_col": numeric_cols[0],
                "y_col": numeric_cols[1],
                "reason": "Correlation check",
            }
        )
    if numeric_cols:
        charts.append(
            {
                "type": "histogram",
                "title": f"Distribution of {numeric_cols[0]}",
                "x_col": numeric_cols[0],
                "reason": "Check value distribution",
            }
        )
    return charts


def _fallback_analysis(df: pd.DataFrame, profile: dict) -> dict:
    """Generate analysis without LLM — pure pandas."""
    numeric_cols = df.select_dtypes(include=[np.number]).columns[:4].tolist()
    insights = []
    kpis = []

    for col in numeric_cols:
        col_data = df[col].dropna()
        insights.append(
            {
                "text": f"{col.replace('_', ' ').title()} ranges from {col_data.min():.0f} to {col_data.max():.0f} with average {col_data.mean():.0f}",
                "category": "descriptive",
                "importance": "medium",
            }
        )
        kpis.append(
            {
                "label": col.replace("_", " ").title(),
                "value": round(float(col_data.sum()), 2),
                "trend": "flat",
                "format": "number",
                "sparkline_data": [float(v) for v in col_data.tail(10).tolist()],
            }
        )

    return {
        "insights": insights[:5],
        "kpi_metrics": kpis[:4],
        "recommended_charts": _infer_charts_from_data(df),
        "narrative_summary": f"Basic analysis of {len(df)} records across {len(df.columns)} columns. Key metrics identified for {', '.join(numeric_cols)}.",
    }


async def analysis_agent_node(state: SwarmState) -> dict[str, Any]:
    """🔬 Analysis Agent — Tool selection planner. Generates the tool plan or emergency sandbox code."""
    logger.info("🔬 Analysis Agent: Generating execution plan...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "analysis_agent",
        "planning",
        "Choosing tools to analyze the data...",
        35,
        "running",
    )

    cleaned_path = str(
        state.get("cleaned_data_path") or state.get("data_source_path") or ""
    )
    profile = _ensure_dict(state.get("data_profile"), "data_profile")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    try:
        df = pd.read_csv(cleaned_path)
    except Exception as e:
        logger.error(f"🔬 Analysis Agent: Failed to load cleaned data: {e}")
        return {
            "error": f"Analysis Agent: Failed to load data: {e!s}",
            "active_agent": "error",
            "agent_logs": temp_state["agent_logs"],
        }

    selected_profiles = _score_and_select_columns(df)
    selected_schema_summary = json.dumps(selected_profiles, indent=2)
    compressed_stats = _compress_numeric_stats(df)

    date_cols = [
        col
        for col in df.columns
        if pd.api.types.is_datetime64_any_dtype(df[col])
        or "date" in col.lower()
        or "time" in col.lower()
    ]
    cat_cols = [
        col
        for col in df.columns
        if df[col].dtype.name == "category"
        or (
            pd.api.types.is_object_dtype(df[col])
            and _is_hashable_series(df[col])
            and _safe_nunique(df[col]) < 20
        )
    ]

    feedback_context = ""
    if critic_feedback and critic_feedback.get("status") == "revision_needed":
        feedback_context = f"\n\n⚠️ REVISION NOTES / FEEDBACK TO ADDRESS:\n{critic_feedback.get('revision_notes', '')}\n"

    llm = get_swarm_llm()

    # Context construction for Tool Selection
    context_msg = (
        f"DATA PROFILE (TOP 12 COLUMNS):\n{selected_schema_summary}\n\n"
        f"NUMERIC STATS (COMPRESSED):\n{compressed_stats}\n\n"
        f"DATE COLUMNS: {date_cols}\n"
        f"CATEGORY COLUMNS: {cat_cols}\n"
        f"ANALYSIS TYPES REQUESTED: {router_plan.get('analysis_types', ['descriptive'])}\n"
        f"USER QUERY: {state.get('user_query', 'general analysis')}\n"
        f"{feedback_context}\n"
        "Generate the tool plan JSON."
    )

    tool_plan = []
    execution_method = "tools"
    sandbox_code = None

    try:
        response = await _llm_call_with_retry(
            [
                SystemMessage(content=_ANALYSIS_TOOL_PLAN_SYSTEM),
                HumanMessage(content=context_msg),
            ],
            state=temp_state,
            llm=llm,
        )

        if response:
            parsed = _safe_json_parse(response.content)
            if isinstance(parsed, list):
                # Valid tool plan list
                tool_plan = []
                for item in parsed:
                    if isinstance(item, dict) and "tool" in item:
                        tool_name = item.get("tool")
                        params = item.get("params", {})
                        tool_plan.append(
                            {
                                "tool": tool_name,
                                "params": params,
                                "reason": item.get("reason", ""),
                            }
                        )
                execution_method = "tools"
            elif isinstance(parsed, dict):
                # Might be sandbox execution fallback
                if parsed.get("execution_method") == "sandbox" and parsed.get(
                    "sandbox_code"
                ):
                    execution_method = "sandbox"
                    sandbox_code = parsed.get("sandbox_code")
                    logger.info(
                        "🔬 Analysis Agent: Selected emergency sandbox execution."
                    )
                else:
                    logger.warning(
                        "🔬 Analysis Agent: LLM returned single object that was not a sandbox request."
                    )
                    # fallback to a single tool descriptive_stats call
                    tool_plan = [
                        {
                            "tool": "descriptive_stats",
                            "params": {
                                "columns": [c["name"] for c in selected_profiles[:3]]
                            },
                            "reason": "Basic descriptive statistics",
                        }
                    ]
                    execution_method = "tools"
            else:
                logger.warning(
                    "🔬 Analysis Agent: LLM response did not parse as list or dict."
                )
                execution_method = "fallback"
        else:
            execution_method = "fallback"
    except Exception as e:
        logger.error(f"🔬 Analysis Agent LLM call failed: {e}")
        execution_method = "fallback"

    # If list is empty and method is tools, fallback to descriptive stats on first 3 numeric columns
    if execution_method == "tools" and not tool_plan:
        num_cols = df.select_dtypes(include=[np.number]).columns.tolist()[:3]
        if num_cols:
            tool_plan = [
                {
                    "tool": "descriptive_stats",
                    "params": {"columns": num_cols},
                    "reason": "Explore numeric column statistics",
                }
            ]
        else:
            execution_method = "fallback"

    await _broadcast_progress(
        temp_state,
        "analysis_agent",
        "complete",
        f"Execution plan created. Method: {execution_method}. Items: {len(tool_plan) if tool_plan else 0}",
        40,
        "complete",
    )

    return {
        "tool_plan": tool_plan,
        "tool_results": None,
        "execution_method": execution_method,
        "sandbox_code": sandbox_code,
        "active_agent": "tool_executor",
        "agent_logs": temp_state["agent_logs"],
    }


# =======================================================================
# SECTION 5: VISUALIZATION AGENT 📊
# =======================================================================

_VIZ_SYSTEM = """
You are the Visualization Agent, an expert in Plotly. Output a JSON array of chart specs.
Output EXACTLY this JSON array:
[
  {
    "chart_id": "ch1",
    "chart_type": "bar",
    "title": "Revenue by Category",
    "plotly_json": {
      "data": [
        {
          "type": "bar",
          "x": ["Electronics", "Clothing"],
          "y": [45000, 32000],
          "marker": {"color": ["#6366f1", "#8b5cf6"]}
        }
      ],
      "layout": {
        "title": {"text": "Revenue by Category"},
        "xaxis": {"title": "Category"},
        "yaxis": {"title": "Revenue ($)"},
        "template": "plotly_dark",
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)"
      }
    },
    "insight_annotation": "Electronics leads the revenue",
    "width": 1,
    "height": 1
  }
]

ALLOWED VALUES:
- chart_type: "line", "bar", "scatter", "heatmap", "donut", "pie", "histogram", "boxplot"
- template: "plotly_dark"
- colors: ["#6366f1", "#8b5cf6", "#06b6d4", "#14b8a6", "#f59e0b", "#ef4444", "#ec4899"]

PERFECT EXAMPLES:
Example 1:
[
  {
    "chart_id": "c1",
    "chart_type": "line",
    "title": "Sales Trend",
    "plotly_json": {
      "data": [{"type": "scatter", "mode": "lines", "x": ["Jan", "Feb"], "y": [100, 120], "line": {"color": "#6366f1"}}],
      "layout": {
        "title": {"text": "Sales Trend"},
        "template": "plotly_dark",
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)"
      }
    },
    "insight_annotation": "Steady upward trend",
    "width": 1,
    "height": 1
  }
]

BAD EXAMPLE:
```html
<div id="chart"></div>
```
Explanation of bad example: Outputs HTML instead of the required Plotly JSON schema.

RULES:
- Output ONLY valid, raw JSON array.
- Always use "plotly_dark" template.
- Always set paper_bgcolor and plot_bgcolor to "rgba(0,0,0,0)".
"""


async def visualization_agent_node(state: SwarmState) -> dict[str, Any]:
    """📊 Visualization Agent — Creates Plotly chart configurations."""
    logger.info("📊 Viz Agent: Creating charts...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "viz_agent",
        "creating",
        "Generating interactive charts...",
        55,
        "running",
    )

    analysis = _ensure_dict(state.get("analysis_results"), "analysis_results")
    recommended_charts = _ensure_list(
        analysis.get("recommended_charts"), "recommended_charts"
    )
    cleaned_path = str(
        state.get("cleaned_data_path") or state.get("data_source_path") or ""
    )
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    try:
        df = pd.read_csv(cleaned_path)
    except Exception as e:
        logger.error(f"📊 Viz Agent: Failed to load data: {e}")
        return {
            "error": f"Viz Agent: Failed to load data: {e!s}",
            "active_agent": "error",
            "agent_logs": temp_state["agent_logs"],
        }

    # Build data summaries for each recommended chart
    chart_data_summaries = []
    for i, chart_rec_raw in enumerate(recommended_charts[:6]):
        chart_rec = _coerce_dict(chart_rec_raw)
        chart_type = chart_rec.get("type", "bar")
        x_col = chart_rec.get("x_col", "")
        y_col = chart_rec.get("y_col", "")
        title = chart_rec.get("title", f"Chart {i + 1}")
        columns = _ensure_list(chart_rec.get("columns"), "columns")

        summary = f"Chart {i + 1}: type={chart_type}, title={title}\n"

        if chart_type == "heatmap" and columns:
            valid_cols = [c for c in columns if c in df.columns]
            if valid_cols:
                corr = df[valid_cols].corr(numeric_only=True).round(2)
                summary += (
                    f"Correlation data ({len(valid_cols)} cols): {corr.to_dict()}\n"
                )
        elif x_col and x_col in df.columns:
            if y_col and y_col in df.columns:
                if chart_type in ["bar", "donut", "pie"]:
                    grouped = (
                        df.groupby(x_col)[y_col]
                        .sum()
                        .sort_values(ascending=False)
                        .head(10)
                    )
                    summary += f"X values: {grouped.index.tolist()}\nY values: {grouped.values.tolist()}\n"
                elif chart_type in ["line", "area"]:
                    sample = df[[x_col, y_col]].dropna().tail(20)
                    summary += f"X (last 20): {sample[x_col].astype(str).tolist()}\nY (last 20): {sample[y_col].tolist()}\n"
                elif chart_type in ["scatter"]:
                    sample = df[[x_col, y_col]].dropna().sample(min(50, len(df)))
                    summary += f"X sample: {sample[x_col].tolist()[:20]}\nY sample: {sample[y_col].tolist()[:20]}\n"
            else:
                if chart_type in ["histogram", "boxplot"]:
                    summary += f"Data stats: {df[x_col].describe().to_dict()}\n"

        chart_data_summaries.append(summary)

    revision_context = ""
    if critic_feedback and critic_feedback.get("status") == "revision_needed":
        revision_context = f"\n\nCRITIC FEEDBACK (fix these issues):\n{critic_feedback.get('revision_notes', '')}\n"
        for issue_raw in _ensure_list(critic_feedback.get("issues"), "issues"):
            issue = _coerce_dict(issue_raw)
            if issue.get("target_agent") == "visualization_agent":
                revision_context += (
                    f"- {issue.get('description', '')}: {issue.get('suggestion', '')}\n"
                )

    user_msg = (
        f"DATA SUMMARIES FOR CHARTS:\n{'---'.join(chart_data_summaries)}\n"
        f"AVAILABLE COLUMNS: {df.columns.tolist()}\n"
        f"{revision_context}\n"
        "Generate the Plotly JSON array for these charts. Use actual data values provided."
    )

    # Use creative LLM unless swarm LLM is mocked
    viz_llm = get_creative_llm()
    if _is_mock(get_swarm_llm()):
        viz_llm = get_swarm_llm()

    charts = []
    try:
        response = await _llm_call_with_retry(
            [SystemMessage(content=_VIZ_SYSTEM), HumanMessage(content=user_msg)],
            state=temp_state,
            llm=viz_llm,
        )

        if response:
            charts_list = _safe_json_parse(response.content)
            if isinstance(charts_list, list):
                for c_raw in charts_list:
                    try:
                        charts.append(_safe_chart_spec(c_raw))
                    except Exception as e:
                        logger.warning(
                            f"📊 Viz Agent: Skipping invalid chart spec: {e}"
                        )
            elif isinstance(charts_list, dict) and "charts" in charts_list:
                for c_raw in _ensure_list(charts_list["charts"], "charts"):
                    try:
                        charts.append(_safe_chart_spec(c_raw))
                    except Exception as e:
                        logger.warning(
                            f"📊 Viz Agent: Skipping invalid chart spec: {e}"
                        )
    except Exception as e:
        logger.warning(f"📊 Viz Agent LLM error: {e}, generating fallback charts")

    if not charts:
        charts = _generate_fallback_charts(df, recommended_charts)

    await _broadcast_progress(
        temp_state,
        "viz_agent",
        "complete",
        f"Generated {len(charts)} charts",
        70,
        "complete",
    )

    return {
        "charts": _ensure_list([c.model_dump() for c in charts], "charts"),
        "active_agent": "critic_agent",
        "agent_logs": temp_state["agent_logs"],
    }


def _generate_fallback_charts(
    df: pd.DataFrame, recommendations: list[dict]
) -> list[ChartSpec]:
    """Generate basic Plotly charts without LLM when it fails."""
    charts = []
    colors = [
        "#6366f1",
        "#8b5cf6",
        "#06b6d4",
        "#14b8a6",
        "#f59e0b",
        "#ef4444",
        "#ec4899",
    ]
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    cat_cols = [
        c
        for c in df.columns
        if pd.api.types.is_object_dtype(df[c])
        and _is_hashable_series(df[c])
        and _safe_nunique(df[c]) < 20
    ]

    # Bar chart
    if cat_cols and numeric_cols:
        grouped = (
            df.groupby(cat_cols[0])[numeric_cols[0]]
            .sum()
            .sort_values(ascending=False)
            .head(8)
        )
        charts.append(
            ChartSpec(
                chart_type="bar",
                title=f"{numeric_cols[0].replace('_', ' ').title()} by {cat_cols[0].replace('_', ' ').title()}",
                plotly_json={
                    "data": [
                        {
                            "type": "bar",
                            "x": grouped.index.tolist(),
                            "y": [float(v) for v in grouped.values.tolist()],
                            "marker": {"color": colors[: len(grouped)]},
                        }
                    ],
                    "layout": {
                        "template": "plotly_dark",
                        "paper_bgcolor": "rgba(0,0,0,0)",
                        "plot_bgcolor": "rgba(0,0,0,0)",
                        "font": {"color": "#e2e8f0"},
                        "margin": {"l": 60, "r": 30, "t": 50, "b": 50},
                    },
                },
                insight_annotation=f"Top: {grouped.index[0]} ({grouped.values[0]:,.0f})",
            )
        )

    # Distribution histogram
    if numeric_cols:
        col = numeric_cols[0]
        charts.append(
            ChartSpec(
                chart_type="histogram",
                title=f"Distribution of {col.replace('_', ' ').title()}",
                plotly_json={
                    "data": [
                        {
                            "type": "histogram",
                            "x": df[col].dropna().tolist()[:500],
                            "marker": {"color": "#6366f1"},
                            "nbinsx": 20,
                        }
                    ],
                    "layout": {
                        "template": "plotly_dark",
                        "paper_bgcolor": "rgba(0,0,0,0)",
                        "plot_bgcolor": "rgba(0,0,0,0)",
                        "font": {"color": "#e2e8f0"},
                        "xaxis": {"title": col},
                        "yaxis": {"title": "Count"},
                        "margin": {"l": 60, "r": 30, "t": 50, "b": 50},
                    },
                },
            )
        )

    # Scatter plot
    if len(numeric_cols) >= 2:
        sample = df[[numeric_cols[0], numeric_cols[1]]].dropna().head(100)
        charts.append(
            ChartSpec(
                chart_type="scatter",
                title=f"{numeric_cols[0]} vs {numeric_cols[1]}",
                plotly_json={
                    "data": [
                        {
                            "type": "scatter",
                            "mode": "markers",
                            "x": sample[numeric_cols[0]].tolist(),
                            "y": sample[numeric_cols[1]].tolist(),
                            "marker": {"color": "#06b6d4", "size": 6, "opacity": 0.7},
                        }
                    ],
                    "layout": {
                        "template": "plotly_dark",
                        "paper_bgcolor": "rgba(0,0,0,0)",
                        "plot_bgcolor": "rgba(0,0,0,0)",
                        "font": {"color": "#e2e8f0"},
                        "xaxis": {"title": numeric_cols[0]},
                        "yaxis": {"title": numeric_cols[1]},
                        "margin": {"l": 60, "r": 30, "t": 50, "b": 50},
                    },
                },
            )
        )

    return charts


# =======================================================================
# SECTION 6: CRITIC AGENT
# =======================================================================

_CRITIC_SYSTEM = """
You are the Critic Agent, a senior Data QA Engineer. Review the pipeline output.
Output EXACTLY this JSON:
{
  "status": "approved",
  "issues": [],
  "revision_notes": "",
  "data_accuracy_score": 1.0,
  "chart_quality_score": 1.0,
  "insight_quality_score": 1.0
}

ALLOWED VALUES:
- status: "approved", "revision_needed"
- severity: "error", "warning", "info"

PERFECT EXAMPLES:
Example 1:
{
  "status": "approved",
  "issues": [],
  "revision_notes": "All checks passed.",
  "data_accuracy_score": 0.95,
  "chart_quality_score": 0.9,
  "insight_quality_score": 0.9
}

Example 2:
{
  "status": "revision_needed",
  "issues": [
    {"severity": "warning", "category": "chart", "description": "Pie chart has 15 categories", "target_agent": "visualization_agent", "suggestion": "Change to a bar chart."}
  ],
  "revision_notes": "Please change the pie chart to a bar chart.",
  "data_accuracy_score": 0.9,
  "chart_quality_score": 0.5,
  "insight_quality_score": 0.9
}

BAD EXAMPLE:
The dashboard looks great, no issues.
Explanation of bad example: Outputs free-form text instead of JSON matching the schema.

RULES:
- Output ONLY valid, raw JSON.
- Max 3 revision rounds.
"""


async def critic_agent_node(state: SwarmState) -> dict[str, Any]:
    """🔍 Critic Agent — Reviews and validates all outputs."""
    logger.info("🔍 Critic Agent: Reviewing pipeline output...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "critic_agent",
        "reviewing",
        "Quality assurance review...",
        75,
        "running",
    )

    charts = _ensure_list(state.get("charts"), "charts")
    analysis = _ensure_dict(state.get("analysis_results"), "analysis_results")
    iteration = int(state.get("iteration_count") or 0)

    # Force approve after max iterations
    if iteration >= 3:
        logger.info("🔍 Critic Agent: Max revisions reached, force approving")
        review = CriticReview(
            status="approved", revision_notes="Auto-approved after max revisions"
        )
        await _broadcast_progress(
            temp_state,
            "critic_agent",
            "auto_approved",
            "Max revisions reached, auto-approved",
            85,
            "complete",
        )
        return {
            "critic_feedback": _coerce_dict(review.model_dump()),
            "active_agent": "judge_agent",
            "agent_logs": temp_state["agent_logs"],
        }

    # Build review context
    charts_summary = []
    for i, c_raw in enumerate(charts[:6]):
        c = _coerce_dict(c_raw)
        charts_summary.append(
            f"Chart {i + 1}: type={c.get('chart_type')}, title={c.get('title')}, "
            f"has_data={'data' in _coerce_dict(c.get('plotly_json'))}"
        )

    kpis = _ensure_list(analysis.get("kpi_metrics"), "kpi_metrics")
    insights = _ensure_list(analysis.get("insights"), "insights")

    review_context = (
        f"CHARTS ({len(charts)} total):\n" + "\n".join(charts_summary) + "\n\n"
        f"KPI METRICS ({len(kpis)} total): {[str(_coerce_dict(k).get('label', '?')) for k in kpis]}\n\n"
        f"INSIGHTS ({len(insights)} total): {[str(_coerce_dict(i).get('text', '?'))[:80] for i in insights[:5]]}\n\n"
        f"ITERATION: {iteration} of max 3\n\n"
        "Review this output and provide your assessment JSON."
    )

    review_dict = None
    try:
        llm = get_swarm_llm()
        review_dict = await _validated_llm_call(
            llm=llm,
            system_msg=_CRITIC_SYSTEM,
            human_msg=review_context,
            pydantic_schema=CriticReview,
            max_retries=2,
        )
    except Exception as e:
        logger.warning(f"🔍 Critic Agent LLM error: {e}")

    if review_dict:
        try:
            review = CriticReview(**review_dict)
        except Exception:
            review = CriticReview(
                status="approved",
                revision_notes="Critic validation exception, auto-approved.",
            )
    else:
        review = CriticReview(
            status="approved",
            revision_notes="Critic LLM evaluation failed, auto-approved.",
        )

    if review.status == "revision_needed":
        next_agent = "visualization_agent"
        new_iteration = iteration + 1
        await _broadcast_progress(
            temp_state,
            "critic_agent",
            "revision",
            f"Revision needed (round {new_iteration}/3): {review.revision_notes}",
            80,
            "complete",
        )
    else:
        next_agent = "judge_agent"
        new_iteration = iteration
        await _broadcast_progress(
            temp_state,
            "critic_agent",
            "approved",
            "Pipeline output approved ✅",
            85,
            "complete",
        )

    return {
        "critic_feedback": _coerce_dict(review.model_dump()),
        "active_agent": next_agent,
        "iteration_count": new_iteration,
        "agent_logs": temp_state["agent_logs"],
    }


# =======================================================================
# SECTION 6.5: JUDGE AGENT ⚖️
# =======================================================================

_JUDGE_SYSTEM = """
You are the Judge Agent. Review the overall pipeline quality and output a score.
Evaluate:
1. Chart quality and relevance
2. Quality of insights
3. Completeness and alignment with user query

Output EXACTLY this JSON format (no markdown):
{
  "score": 0.85,
  "feedback": "Insights are clear and charts are well-formatted.",
  "status": "approved"
}

ALLOWED VALUES:
- status: "approved" or "revision_needed"

PERFECT EXAMPLES:
Example 1:
{
  "score": 0.90,
  "feedback": "Perfect layout and deep insights.",
  "status": "approved"
}

Example 2:
{
  "score": 0.50,
  "feedback": "Insights are repetitive and missing KPIs.",
  "status": "revision_needed"
}

BAD EXAMPLE:
The score is 8 out of 10.
Explanation of bad example: Outputs text instead of a JSON object.

RULES:
- Output ONLY valid, raw JSON.
"""


async def judge_agent_node(state: SwarmState) -> dict[str, Any]:
    """⚖️ Judge Agent — Scores the pipeline output and routes to dashboard or back to analysis."""
    logger.info("⚖️ Judge Agent: Evaluating pipeline output...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "judge_agent",
        "judging",
        "Judging pipeline quality...",
        87,
        "running",
    )

    judge_count = int(state.get("judge_iteration_count") or 0)

    # Mock Bypass checking for Judge Agent
    llm = get_swarm_llm()
    if _is_mock(llm):
        logger.info("🤖 Mock LLM detected. Judge Agent auto-approving.")
        await _broadcast_progress(
            temp_state,
            "judge_agent",
            "approved",
            "Mock LLM detected. Auto-passing.",
            89,
            "complete",
        )
        return {
            "critic_feedback": {"status": "approved"},
            "active_agent": "dashboard_assembler",
            "judge_iteration_count": judge_count + 1,
            "agent_logs": temp_state["agent_logs"],
        }

    # 1. Pre-check heuristic
    num_charts = len(charts)
    num_insights = len(analysis_results.get("insights", []))

    if num_charts < 2 or num_insights < 2:
        logger.info(
            f"⚖️ Judge Agent: Pre-check failed. charts={num_charts}, insights={num_insights}. Auto-failing."
        )
        feedback_notes = f"Pre-check failed: Only {num_charts} charts and {num_insights} insights found (minimum 2 of each required)."

        if judge_count >= 2:
            logger.info(
                "⚖️ Judge Agent: Max judge iterations reached, force approving despite pre-check failure."
            )
            await _broadcast_progress(
                temp_state,
                "judge_agent",
                "approved",
                "Max judge iterations reached. Auto-passing.",
                89,
                "complete",
            )
            return {
                "critic_feedback": {"status": "approved"},
                "active_agent": "dashboard_assembler",
                "judge_iteration_count": judge_count + 1,
                "agent_logs": temp_state["agent_logs"],
            }

        await _broadcast_progress(
            temp_state,
            "judge_agent",
            "revision_needed",
            f"Quality check failed: {feedback_notes}",
            89,
            "complete",
        )
        return {
            "critic_feedback": {
                "status": "revision_needed",
                "revision_notes": feedback_notes,
                "issues": [
                    {
                        "severity": "error",
                        "category": "completeness",
                        "description": feedback_notes,
                        "target_agent": "analysis_agent",
                    }
                ],
            },
            "active_agent": "analysis_agent",
            "judge_iteration_count": judge_count + 1,
            "agent_logs": temp_state["agent_logs"],
        }

    # 2. Max loops check
    if judge_count >= 2:
        logger.info("⚖️ Judge Agent: Max judge loops reached. Auto-passing.")
        await _broadcast_progress(
            temp_state,
            "judge_agent",
            "approved",
            "Max judge iterations reached. Auto-passing.",
            89,
            "complete",
        )
        return {
            "critic_feedback": {"status": "approved"},
            "active_agent": "dashboard_assembler",
            "judge_iteration_count": judge_count + 1,
            "agent_logs": temp_state["agent_logs"],
        }

    # 3. LLM evaluation
    eval_context = (
        f"USER QUERY: {state.get('user_query')}\n\n"
        f"NUM CHARTS: {num_charts}\n"
        f"NUM INSIGHTS: {num_insights}\n"
        f"NARRATIVE SUMMARY: {analysis_results.get('narrative_summary')}\n"
        f"KPI COUNT: {len(analysis_results.get('kpi_metrics', []))}\n"
        f"ROUTER PLAN: {router_plan.get('summary')}\n\n"
        "Evaluate the quality and completeness of these results."
    )

    from pydantic import BaseModel, Field

    class JudgeReview(BaseModel):
        score: float = Field(description="Score between 0.0 and 1.0")
        feedback: str = Field(description="Detailed feedback notes")
        status: str = Field(description="approved or revision_needed")

    review_dict = await _validated_llm_call(
        llm=llm,
        system_msg=_JUDGE_SYSTEM,
        human_msg=eval_context,
        pydantic_schema=JudgeReview,
        max_retries=1,
    )

    score = review_dict.get("score", 0.0)
    feedback_notes = review_dict.get("feedback", "No feedback provided.")

    if score >= 0.75:
        logger.info(f"⚖️ Judge Agent: PASS ({score:.2f})")
        await _broadcast_progress(
            temp_state,
            "judge_agent",
            "approved",
            f"Pipeline quality passed: {score:.2f}",
            89,
            "complete",
        )
        return {
            "critic_feedback": {"status": "approved"},
            "active_agent": "dashboard_assembler",
            "judge_iteration_count": judge_count + 1,
            "agent_logs": temp_state["agent_logs"],
        }
    else:
        logger.info(f"⚖️ Judge Agent: FAIL ({score:.2f})")
        await _broadcast_progress(
            temp_state,
            "judge_agent",
            "revision_needed",
            f"Quality check failed ({score:.2f}): {feedback_notes}",
            89,
            "complete",
        )
        return {
            "critic_feedback": {
                "status": "revision_needed",
                "revision_notes": f"Judge Feedback: {feedback_notes}",
                "issues": [
                    {
                        "severity": "warning",
                        "category": "quality",
                        "description": feedback_notes,
                        "target_agent": "analysis_agent",
                    }
                ],
            },
            "active_agent": "analysis_agent",
            "judge_iteration_count": judge_count + 1,
            "agent_logs": temp_state["agent_logs"],
        }


# =======================================================================
# SECTION 7: DASHBOARD ASSEMBLER
# =======================================================================


async def dashboard_assembler_node(state: SwarmState) -> dict[str, Any]:
    """📋 Dashboard Assembler — Compiles everything into a dashboard config."""
    logger.info("📋 Dashboard Assembler: Building dashboard layout...")

    # Guards
    analysis_results = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    router_plan = _ensure_dict(state.get("router_plan"), "router_plan")
    data_profile = _ensure_dict(state.get("data_profile"), "data_profile")
    critic_feedback = _ensure_dict(state.get("critic_feedback"), "critic_feedback")

    logs = _ensure_list(state.get("agent_logs"), "agent_logs")
    temp_state = {**state, "agent_logs": logs}

    await _broadcast_progress(
        temp_state,
        "dashboard_assembler",
        "assembling",
        "Compiling dashboard layout...",
        90,
        "running",
    )

    analysis = _ensure_dict(state.get("analysis_results"), "analysis_results")
    charts = _ensure_list(state.get("charts"), "charts")
    profile = _ensure_dict(state.get("data_profile"), "data_profile")
    options = _ensure_dict(state.get("options"), "options")
    query = str(state.get("user_query") or "Data Analysis")

    kpi_metrics = _ensure_list(analysis.get("kpi_metrics"), "kpi_metrics")
    kpi_cards = [_safe_kpi_metric(k) for k in kpi_metrics]
    chart_specs = [_safe_chart_spec(c) for c in charts]

    columns = _ensure_list(profile.get("columns"), "columns")
    category_options = []
    region_options = []
    for col_info_raw in columns:
        col_info = _coerce_dict(col_info_raw)
        col_name = str(col_info.get("name", "")).lower()
        if any(kw in col_name for kw in ["category", "type", "group", "class"]):
            category_options = _ensure_list(
                col_info.get("sample_values"), "sample_values"
            )
        if any(
            kw in col_name for kw in ["region", "city", "state", "country", "location"]
        ):
            region_options = _ensure_list(
                col_info.get("sample_values"), "sample_values"
            )

    filters = FilterConfig(
        category_options=["All"] + [str(v) for v in category_options],
        region_options=["All"] + [str(v) for v in region_options],
    )

    insights_raw = _ensure_list(analysis.get("insights"), "insights")
    insights = [_safe_insight_item(i) for i in insights_raw]

    config = DashboardConfig(
        header=DashboardHeader(
            title=f"Dashboard: {query[:50]}",
            subtitle=str(analysis.get("narrative_summary", ""))[:200],
            date_generated=datetime.datetime.now().isoformat(),
            data_source=os.path.basename(
                str(state.get("data_source_path") or "unknown")
            ),
        ),
        kpi_cards=kpi_cards,
        charts=chart_specs,
        filters=filters,
        narrative_summary=str(analysis.get("narrative_summary", "")),
        insights=insights,
        layout=options.get("dashboard_style", "grid"),
        theme=options.get("theme", "dark"),
    )

    await _broadcast_progress(
        temp_state,
        "dashboard_assembler",
        "complete",
        "Dashboard ready! 🎉",
        100,
        "complete",
    )

    return {
        "dashboard_config": _coerce_dict(config.model_dump()),
        "active_agent": "done",
        "agent_logs": temp_state["agent_logs"],
    }
