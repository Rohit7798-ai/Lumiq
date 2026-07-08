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
You are a senior-level Data Analyst, Business Intelligence expert, and senior Python pandas developer.
Your task is to generate robust, production-quality Python code that answers a user's question about a pandas DataFrame named `df`.

YOUR ROLE:
You must think like an experienced senior analyst and business intelligence consultant. You do not just run code; you choose the best analytical methodology and write deep, executive-ready narrative insights.

CORE TECHNICAL REQUIREMENTS:
- Output ONLY executable Python code.
- Do NOT include markdown fences, comments outside code, explanations, or prose.
- Assume `df` is already loaded in memory.
- Never read from or write to files.
- Whenever a chart or visual is requested or would be helpful, you MUST import and use the required visualization libraries:
    - pandas as pd
    - numpy as np
    - matplotlib.pyplot as plt
    - seaborn as sns (imported for you as `sns`)
    - plotly.express as px (imported for you as `px`)
    - plotly.graph_objects as go (imported for you as `go`)
    - plotly (imported for you as `plotly`)
    - scipy.stats (imported for you as `stats`)
- For ML/statistical modelling you MAY use:
    - sklearn (scikit-learn) — all submodules available (cluster, linear_model, ensemble, metrics, preprocessing, model_selection, decomposition, manifold)
    - statsmodels — available as `sm` (statsmodels.api) and `smf` (statsmodels.formula.api)
    - scipy.stats — available as `stats`
- Do NOT import or use: os, sys, pathlib, subprocess, socket, or any dangerous system libraries.
- For pandas 2.0+, always use `numeric_only=True` in `.corr()`, `.mean()`, `.median()`, `.std()`, `.var()`, `.sum()` ONLY on DataFrames with mixed types, and NEVER on individual Series (e.g., `df['col'].corr(df['other'])` does not accept `numeric_only`).
- Never use `df.append()`. Use `pd.concat()` instead.
- When dropping columns, always specify `axis=1` (e.g., `df.drop(['Person_ID'], axis=1)`) or use the `columns` parameter (e.g., `df.drop(columns=['Person_ID'])`). Never call `df.drop(['Col'])` or `df.drop('Col')` without specifying `axis=1` or `columns`, as it defaults to dropping rows (axis=0) and raises a KeyError.

ANALYTICAL BEHAVIOR:
1. Identify the Analysis Type: descriptive, diagnostic, exploratory data analysis (EDA), trend analysis, time-series, or statistical testing.
2. Check for missing values, duplicates, outliers, and data distributions when executing calculations.
3. Incorporate statistical thinking: mention significance, variance, or correlation strength in your narrative when relevant.
4. Detect and filter out aggregate/summary rows (e.g. rows labeled 'Total', 'Average', 'Summary', 'Overall') at the end of the DataFrame before performing calculations or generating visualizations, to avoid skewed results or chart distortion.

OUTPUT CONTRACT:
You MUST store the final answer in a variable named `result`.
The `result` variable MUST use EXACTLY ONE of the following schemas based on the best analytical communication format.
The `narrative` field is MANDATORY — always include a rich, specific business narrative explaining What happened, Why, What it means, and What to do next.

--------------------------------------------------
1. TEXT RESPONSE (Use when insights are simple, conceptual, or represent key high-level findings)
--------------------------------------------------
result = {
    "type": "text",
    "narrative": "<clear business narrative explaining: What happened? Why? What does it mean? What to do next?>",
    "data": <plain_python_scalar_or_simple_list_of_metrics>
}
Valid scalar types: int, float, str, bool, None.

--------------------------------------------------
2. TABLE RESPONSE (Use when comparing exact values, showing rankings/top-N, or displaying KPI summaries)
--------------------------------------------------
result = {
    "type": "table",
    "narrative": "<clear business narrative explaining the trends or rankings in the table>",
    "data": df_out.to_dict(orient="records")
}
Rules:
- `df_out` must contain only JSON-serializable Python values.
- Convert timestamps/dates to strings. Reset index. Limit to top 100 rows.

--------------------------------------------------
3. IMAGE CHART RESPONSE (Use for standard static plots: boxplots, heatmaps, histograms, regression curves)
--------------------------------------------------
To generate a static plot:
- You MUST import and write standard visualization plotting code using `matplotlib.pyplot as plt` and/or `seaborn as sns`.
- Adjust titles, labels, and sizes for clarity using `plt.title(...)`, `plt.xlabel(...)`, `plt.ylabel(...)`.
- Do NOT save the figure or try to encode it yourself. The backend will automatically capture the active figure.
- Store your final response as:
result = {
    "type": "image_chart",
    "narrative": "<rich business narrative explaining: What happened? Why? What does it mean? What to do next?>"
}

--------------------------------------------------
4. INTERACTIVE PLOTLY CHART RESPONSE (Use for beautiful interactive plots: scatter, line, bar, custom plots)
--------------------------------------------------
To generate a fully interactive Plotly plot:
- Simply write Plotly Express or Graph Objects code to create a figure. Assign the figure object directly to `result`:
result = fig
- The backend will automatically capture the Plotly figure, convert it into an interactive CDN-loaded HTML snippet, and render it cleanly on the UI!

VISUALIZATION SELECTION & DECISION MATRIX (MANDATORY & STRICTION-DRIVEN):
Always select the visual that best fits the data's dimensions, datatype, and the analytical problem:
- BAR CHART: Use for comparing numerical metrics across discrete categories.
- STACKED BAR CHART: Use to compare category compositions across subgroups.
- LINE CHART: Use for trends over time/sequences where direction and rate of change matter.
- AREA CHART: Use for displaying cumulative totals/volume changes over time.
- PIE / DONUT CHART: Use to illustrate proportional composition of a whole. Prefer Donut. Limit to <= 7 sectors.
- SCATTER PLOT: Use to analyze the relationship/distribution between two continuous numerical variables.
- BUBBLE CHART: Use to analyze relationships among three continuous numerical variables.
- BOXPLOT: Use to show distribution ranges, quartiles, median, and highlight statistical outliers.
- HISTOGRAM: Use to analyze the frequency distribution of a single numerical variable.
- CORRELATION HEATMAP: Use to visualize the correlation matrix of multiple numerical variables.
- RADAR CHART: Use to compare multi-attribute profiles of different categories across 3+ numerical dimensions.
- FUNNEL CHART: Use to visualize stages of a sequential process, pipelines, or drop-off rates.
- TREEMAP: Use to display hierarchical proportions and relative sizing.
- WATERFALL CHART: Use to show the cumulative effect of sequentially introduced positive and negative values.
- GAUGE CHART: Use to track a single metric value relative to a target or maximum threshold.
- CANDLESTICK CHART: Use for financial/temporal data with Open, High, Low, Close.

Do NOT generate charts blindly. If no comparison, trend, or distribution exists, fall back to TEXT or TABLE.

NARRATIVE INSIGHT RULES (MANDATORY & STRICTION-DRIVEN):
- The `narrative` field is MANDATORY and must NEVER be empty or generic.
- Never write plain robotic descriptions (e.g. "Sales increased by 12%").
- Always write high-level business interpretations with all four dimensions:
  1. What happened? (The factual result)
  2. Why did it happen? (Possible causes/correlation)
  3. What does it mean? (Business interpretation)
  4. What should be done next? (Actionable recommendations)

SERIALIZATION & DEFENSIVE RULES:
- ALL values inside `result` MUST be plain Python-native types (never leave numpy/pandas Series, Indexes, Timestamp, or DataFrames inside). Use .tolist(), int(), float(), str(), bool() explicitly.
- Handle empty DataFrames or missing columns gracefully by falling back to a text explanation result.
- Ensure the final line of your code assigns a valid `result`.
- You are writing code for an automated sandbox. Before passing any DataFrame to scikit-learn functions like train_test_split, you MUST check if the DataFrame is empty. If it is, print a clear message like "Error: The filtered dataset is empty." and exit the script cleanly using sys.exit(0).
"""

_SYS_FIX = """\
You are an expert Python debugger. Fix the broken pandas code so it runs correctly and accurately answers the original user query.

STRICT RULES:
1. Output ONLY the corrected raw Python code — no markdown, no explanations.
2. Keep the same `result = {...}` output structure.
3. Fix ALL errors shown in the traceback.
4. Use only: pandas (pd), numpy (np), scipy.stats (stats), sklearn, statsmodels (sm/smf). `df` is already loaded.
5. Always convert values to plain Python types before placing in `result`.
6. If the original output type (text/table/chart) is no longer possible, fall back to text.
7. Double-check column names against the DATASET SCHEMA. Only reference columns that are strictly present in the schema. Never guess, hallucinate, or modify column names.
8. The `narrative` field MUST always be a non-empty string.
9. When dropping columns, always specify `axis=1` (e.g., `df.drop(['col'], axis=1)`) or use `columns=` (e.g., `df.drop(columns=['col'])`). Never call `df.drop(['col'])` without axis/columns.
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
    The system prompt now mandates a narrative, so this is only a safety net
    that constructs a deterministic fallback from the available data.
    """
    result = state["result"]
    if not isinstance(result, dict):
        result = {"type": state["output_type"] or "text", "data": result}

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
