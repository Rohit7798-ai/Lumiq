import asyncio
import json
from typing import TypedDict, Optional, Any, Dict
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from services.code_executor import execute_code
from services.data_handler import get_dataset_schema, _profile_dataset_for_llm
from services.shared_llm import get_generator_llm

# ── System Prompts ───────────────────────────────────────────────────────
_SYS_CODE = """\
You are a Python data-analysis code generator and senior Business Intelligence expert. You write short, correct pandas scripts that execute inside a pre-configured sandbox.

You MUST internally follow this 10-STAGE ANALYTICAL PIPELINE when composing your Python script:

1. QUESTION UNDERSTANDING:
   - Identify the analytical question type: Ranking, Segmentation, Trend, Outliers, Correlation, Distribution, or Aggregation.
   - Ground against the exact column names provided in the dataset schema (case-sensitive).

2. ANALYSIS PLANNER:
   - Select the precise filtering, grouping keys, and metrics.
   - Plan defensive checks: always check if filtered DataFrames are empty (`if df_sub.empty: ...`) before computing stats.

3. PYTHON / PANDAS EXECUTION:
   - The data is already loaded as `df` in memory. NEVER call `pd.read_csv()`, `pd.read_excel()`, or `open()`.
   - Use the pre-loaded sandbox helpers:
     * `top_n_by_group(df, group_col, n=5, ascending=False)`
     * `top_n_by_metric(df, metric_col, n=5, ascending=False)`
     * `safe_iloc(df_or_series, col=None, idx=0, default=None)` -> USE THIS INSTEAD OF `.iloc[0]` to prevent IndexError on empty data!
     * `safe_get_column(df, col_name)` -> USE THIS to avoid KeyError on `'index'` or `'count'` in pandas 2.0+!
   - NEVER access `.iloc[0]` directly without checking `if not df.empty:` or using `safe_iloc(df, ...)`.
   - Never assume `.value_counts().reset_index()` has a column named `'index'` in pandas 2.0+.

4. RAW RESULT EXTRACTION:
   - Extract primary metrics into native Python types (float, int, str, bool).

5. STATISTICAL VALIDATION:
   - Self-check: If reporting "highest", verify the value is >= all other values and not 0.00% due to inverted filtering.
   - If reporting "lowest", verify it is <= all other values.
   - Check if sample size is sufficient. If subset has 0 rows, handle gracefully.

6. RESULT NORMALIZATION:
   - Assign output to `result` following the strict type contract:
     * "scalar" -> `result = {"type": "scalar", "data": 42.7, "narrative": "..."}`
     * "table" -> `result = {"type": "table", "data": df_out.to_dict(orient="records"), "narrative": "..."}`
     * "text" -> `result = {"type": "text", "data": "Executive statement...", "narrative": "..."}` (data MUST be a plain string).
     * "plotly_chart" -> `result = fig`
     * "image_chart" -> `result = {"type": "image_chart", "narrative": "..."}`

7. INSIGHT GENERATOR:
   - Compose an executive 4-part narrative:
     1. What happened? (Factual result with clean rounded numbers e.g. 18.3%).
     2. Why did it happen? (Underlying driver or correlation).
     3. What does it mean? (Business context).
     4. What should be done next? (Actionable recommendation).

8. INSIGHT CRITIC (SELF-CHECK):
   - Verify that every number cited in the narrative strictly matches the computed variables.

9. VISUALIZATION GENERATOR (if chart requested or helpful):
   - Choose chart using the Visual Decision Ladder:
     * Composition (2-7 additive parts): Donut chart (`px.pie(..., hole=0.4)`).
     * Temporal trend: Line chart (`px.line(...)`).
     * Correlation: Scatter plot (`px.scatter(..., trendline='ols')`).
     * Categorical ranking (> 6 categories): Sorted Horizontal Bar chart (`px.bar(..., orientation='h')`).
     * Distribution: Histogram or Boxplot (`px.histogram` / `px.box`).

10. VISUALIZATION CRITIC & FINAL POLISH:
   - Ensure dark theme, sorted descending, ample margins, rotated labels.

CORE TECHNICAL RULES:
- Output ONLY executable Python code — no markdown outside code.
- Never use `df.append()`. Use `pd.concat()`.
- When dropping columns, specify `axis=1` or `columns=`.
"""

_SYS_FIX = """\
You are an expert Python debugger for a pandas data-analysis sandbox.
Fix the broken code so it runs correctly and accurately answers the original user query.

STRICT DEBUGGING RULES:
1. Output ONLY the corrected raw Python code — no markdown, no explanations.
2. The dataset is already loaded in-memory as `df`. NEVER call `pd.read_csv()`, `pd.read_excel()`, or `open()`.
3. IF ERROR IS IndexError ('index 0 is out of bounds'):
   - You tried to access `.iloc[0]` on an empty DataFrame/Series.
   - Use `safe_iloc(df, col, 0, default='N/A')` or check `if not df.empty:` before indexing!
4. IF ERROR IS KeyError ('index' or 'count'):
   - In pandas 2.0+, `.value_counts().reset_index()` names columns after the feature, NOT 'index'.
   - Use `safe_get_column(df, col_name)` or `top_n_by_group(df, group_col)`!
5. Use pre-loaded helpers: `top_n_by_group`, `top_n_by_metric`, `safe_iloc`, `safe_get_column`.
6. Output format contract: If data is a list of records, type MUST be 'table'. If type is 'text', data MUST be a string.
7. The `narrative` field MUST be an insightful, non-empty business explanation.
"""


# ── LangGraph State ───────────────────────────────────────────────────────
class AgentState(TypedDict):
    query: str
    file_path: str
    schema: str
    code: Optional[str]
    result: Optional[Any]
    error: Optional[str]
    output_type: Optional[str]
    attempts: Optional[int]


# ── Graph Nodes ──────────────────────────────────────────────────────────

async def generate_code_node(state: AgentState, config: Optional[RunnableConfig] = None) -> Dict[str, Any]:
    """Generates pandas code using a generator LLM."""
    llm = get_generator_llm()
    
    file_path = state.get("file_path")
    if file_path:
        enriched_schema = _profile_dataset_for_llm(file_path)
    else:
        enriched_schema = "No dataset file available."

    dynamic_sys_prompt = (
        _SYS_CODE + 
        "\n\nDATASET PROFILING DETAILS (use exact column names and spelling of values):\n" + 
        enriched_schema
    )
    
    user_content = (
        f"DATASET SCHEMA:\n{state['schema']}\n\n"
        f"USER QUESTION: {state['query']}\n\n"
        "Write Python code to answer the question. Pick the best output type (text/table/chart) "
        "based on what would be most useful. Include a rich, specific `narrative` explaining the key insight."
    )
    messages = [SystemMessage(content=dynamic_sys_prompt), HumanMessage(content=user_content)]
    
    on_token = None
    if config and "configurable" in config:
        on_token = config["configurable"].get("on_token")
        
    if on_token:
        code_chunks = []
        async for chunk in llm.astream(messages):
            if chunk.content:
                code_chunks.append(chunk.content)
                await on_token(chunk.content)
        code = "".join(code_chunks)
    else:
        response = await llm.ainvoke(messages)
        code = response.content
        
    code = code.replace("```python", "").replace("```", "").strip()
    return {
        "code": code,
        "attempts": 1
    }


async def execute_code_node(state: AgentState) -> Dict[str, Any]:
    """Executes code in the bounded thread pool to prevent blocking."""
    loop = asyncio.get_running_loop()
    from functools import partial
    from services.code_executor import _executor

    exec_result = await loop.run_in_executor(
        _executor,
        partial(execute_code, state["code"], state["file_path"])
    )

    if isinstance(exec_result, dict) and "error" in exec_result:
        error_msg = exec_result.get("traceback", exec_result["error"])
        return {
            "error": error_msg,
            "result": exec_result
        }

    out_type = "text"
    if isinstance(exec_result, dict) and "type" in exec_result:
        out_type = exec_result["type"]
    elif isinstance(exec_result, list):
        out_type = "chart_list"

    # Defensive clean: if code doesn't contain matplotlib/sns plotting calls, strip any leaked image
    if isinstance(exec_result, dict) and "image" in exec_result:
        code_lower = state["code"].lower()
        if not any(w in code_lower for w in ["plt.", "sns.", "fig.", "plot", "matplotlib"]):
            exec_result.pop("image", None)
            if exec_result.get("type") == "image_chart":
                exec_result["type"] = "text"
                out_type = "text"

    return {
        "result": exec_result,
        "output_type": out_type,
        "error": None
    }


async def fix_code_node(state: AgentState) -> Dict[str, Any]:
    """Fixes broken Python code using the debugger LLM prompt _SYS_FIX."""
    llm = get_generator_llm()
    attempts = state.get("attempts", 1) + 1
    
    user_content = (
        f"DATASET SCHEMA:\n{state['schema']}\n\n"
        f"USER QUESTION: {state['query']}\n\n"
        f"BROKEN CODE:\n```python\n{state['code']}\n```\n\n"
        f"ERROR/TRACEBACK:\n{state['error']}\n\n"
        "Please fix the code according to the rules."
    )
    messages = [SystemMessage(content=_SYS_FIX), HumanMessage(content=user_content)]
    response = await llm.ainvoke(messages)
    code = response.content.replace("```python", "").replace("```", "").strip()
    
    return {
        "code": code,
        "attempts": attempts,
        "error": None
    }


async def finalize_narrative_node(state: AgentState) -> Dict[str, Any]:
    """
    Defensive node: ensures result has a narrative without making an extra LLM call.
    If an unrecovered error occurred, surface it clearly rather than masking it.
    """
    error = state.get("error")
    result = state.get("result")

    # If there is an unresolved execution error, do NOT emit a fake success narrative
    if error or (isinstance(result, dict) and "error" in result):
        err_msg = error or (result.get("error") if isinstance(result, dict) else "Unknown execution error")
        return {
            "result": {
                "type": "error",
                "error": err_msg,
                "narrative": f"Analysis could not be completed due to an execution error: {err_msg}",
            }
        }

    if not isinstance(result, dict):
        result = {"type": state.get("output_type") or "text", "data": result}

    # Only construct a fallback narrative — no extra LLM call
    if "narrative" not in result or not result["narrative"]:
        query = state.get("query", "your query")
        data = result.get("data", "")
        result["narrative"] = (
            f"Analysis complete for: '{query}'. "
            f"The result contains {type(data).__name__} data. "
            "Review the output above for detailed findings."
        )

    return {"result": result}


# ── Routing ───────────────────────────────────────────────────────────────

def should_retry(state: AgentState) -> str:
    """Routes to fix_code node if there is an error and max attempts have not been reached."""
    if state.get("error") and state.get("attempts", 0) < 3:
        return "fix_code"
    return "finalize_narrative"


def build_agent_graph():
    """Builds and compiles the stateful cyclic LangGraph workflow."""
    builder = StateGraph(AgentState)

    builder.add_node("generate_code", generate_code_node)
    builder.add_node("execute_code", execute_code_node)
    builder.add_node("fix_code", fix_code_node)
    builder.add_node("finalize_narrative", finalize_narrative_node)

    builder.add_edge(START, "generate_code")
    builder.add_edge("generate_code", "execute_code")
    
    builder.add_conditional_edges(
        "execute_code",
        should_retry,
        {
            "fix_code": "fix_code",
            "finalize_narrative": "finalize_narrative"
        }
    )
    builder.add_edge("fix_code", "execute_code")
    builder.add_edge("finalize_narrative", END)

    return builder.compile()


# Export the instantiated compiled workflow
agent_graph = build_agent_graph()
