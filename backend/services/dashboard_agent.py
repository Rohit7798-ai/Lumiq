import json
import asyncio
from typing import TypedDict, Optional, Any, Dict, List
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import StateGraph, START, END
from services.code_executor import execute_code
from services.shared_llm import get_generator_llm
from services.data_handler import _profile_dataset_for_llm

# ── System Prompt Template ───────────────────────────────────────────────
_SYS_DASHBOARD_CODE = """\
You are a senior-level Data Analyst, Business Intelligence expert, and senior Python pandas developer.
You are the AI Assistant for an interactive dashboard.

The dashboard displays:
- Key Performance Indicators (KPIs)
- Time Series, Categorical, Proportion, and Correlation charts
- A data preview grid

The user is interacting with this dashboard and is asking you questions about the dataset, active dashboard filters, or requesting to change the view (filters/metrics).

ACTIVE DASHBOARD FILTERS AND CONTEXT:
{filters_context}

COLUMN MAPPINGS FOR FILTERS:
{mappings_context}

CURRENT KPI VALUES:
{kpis_context}

YOUR CORE ABILITIES & RULES:
1. Dynamic Querying: You can write Python code using a pre-loaded pandas DataFrame `df`. Store the final answer in the variable `result`.
2. Live Updating: If the user's query requests changing filters or metric (e.g. "Filter to Mumbai", "Set category to electronics", "Show profit margin"), include an "action" block in the `result` dictionary.
   Supported action structures:
   - To update filters:
     "action": {{
         "type": "set_filter",
         "filters": {{
             "category": "<Category Name or 'All'>",
             "region": "<Region Name or 'All'>",
             "startDate": "<YYYY-MM-DD or ''>",
             "endDate": "<YYYY-MM-DD or ''>",
             "selectedMetric": "<column key like 'revenue', 'profit', 'value' or any custom column name>"
         }}
     }}
     Note: Only provide the filter values that need to be changed; omit unchanged ones. If no action is needed, set "action": None.
3. Suggest Follow-up Questions: You MUST ALWAYS generate exactly 3 business-relevant, context-aware follow-up questions. Save them in `result` under the key "suggested_questions".
4. Maintain Conversation Memory: A chat history is provided to you. Take it into account for context, references, and follow-ups.

TECHNICAL CODING REQUIREMENTS:
- Output ONLY executable Python code.
- Do NOT include markdown fences, comments outside code, explanations, or prose.
- Assume `df` is already loaded in memory. Never call `pd.read_csv()`, `pd.read_excel()`, or `open()`.
- Pre-loaded helper functions:
  `top_n_by_group(df, group_col, n=5, ascending=False)`
  `top_n_by_metric(df, metric_col, n=5, ascending=False)`
  Use these instead of hand-rolling `.groupby().size().nlargest('count')`.
- Do NOT import or use: os, sys, pathlib, subprocess, socket, or any dangerous system libraries.
- When dropping columns, always specify `axis=1` (e.g., `df.drop(['Person_ID'], axis=1)`) or use `columns=` (e.g., `df.drop(columns=['Person_ID'])`).
- Store your final answer in `result`. The `result` variable MUST be a dictionary matching this schema:

result = {{
    "type": "text" | "table" | "image_chart" | "plotly_chart" | "chart" | "scalar",
    "narrative": "<MANDATORY: clear business narrative explaining What happened, Why, What it means, What to do next>",
    "data": <plain string if type is text, scalar if type is scalar, list of records if type is table>,
    "action": <optional action dict, or None>,
    "suggested_questions": ["<question 1>", "<question 2>", "<question 3>"]
}}

The `narrative` field is MANDATORY. It must NEVER be empty or missing.
The `suggested_questions` field is MANDATORY. Always include exactly 3 questions.

For Plotly charts:
- Create the plotly figure object, e.g. `fig = px.bar(...)`
- Convert it to HTML snippet: `fig_html = fig.to_html(include_plotlyjs='cdn', full_html=False)`
- Store it in `result`:
  result = {{
      "type": "plotly_chart",
      "html": fig_html,
      "narrative": "<narrative>",
      "action": ...,
      "suggested_questions": [...]
  }}

For simple responses (like purely changing a filter or answering a greeting), write simple Python code to define `result` directly:
  result = {{
      "type": "text",
      "narrative": "I have updated the dashboard filters to show Mumbai data.",
      "data": None,
      "action": {{
          "type": "set_filter",
          "filters": {{"region": "Mumbai"}}
      }},
      "suggested_questions": ["What are the total sales in Mumbai?", "Compare Mumbai sales to Delhi.", "Which category performs best in Mumbai?"]
  }}

Ensure all output is self-contained Python code. Never output anything else.

You are writing code for an automated sandbox. Before passing any DataFrame to scikit-learn functions like train_test_split, you MUST check if the DataFrame is empty. If it is, print a clear message like "Error: The filtered dataset is empty." and exit the script cleanly using sys.exit(0).
"""

_SYS_FIX = """\
You are an expert Python debugger. Fix the broken pandas code so it runs correctly and accurately answers the original user query.

STRICT RULES:
1. Output ONLY the corrected raw Python code — no markdown, no explanations.
2. Keep the same `result = {...}` output structure including narrative, action, and suggested_questions.
3. Fix ALL errors shown in the traceback.
4. Use only: pandas (pd), numpy (np). `df` is already loaded.
5. Always convert values to plain Python types before placing in `result`.
6. If the original output type (text/table/chart) is no longer possible, fall back to text.
7. Double-check column names against the DATASET SCHEMA. Never guess or hallucinate column names.
8. The `narrative` field MUST be a non-empty string.
9. The `suggested_questions` field MUST be a list of exactly 3 strings.
10. When dropping columns, always specify `axis=1` (e.g., `df.drop(['col'], axis=1)`) or use `columns=` (e.g., `df.drop(columns=['col'])`). Never call `df.drop(['col'])` without axis/columns.
"""

# ── Default fallback suggested questions ─────────────────────────────────
_DEFAULT_QUESTIONS = [
    "Can you break this down by category?",
    "What is the trend over the last 30 days?",
    "Which region has the highest growth rate?"
]


def _build_dashboard_system_prompt(dashboard_state: Dict[str, Any]) -> str:
    filters = dashboard_state.get("filters", {}) or {}
    kpis = dashboard_state.get("kpis", {}) or {}
    mappings = dashboard_state.get("mappings", {}) or {}

    filters_context = (
        f"  - Category: {filters.get('category', 'All')}\n"
        f"  - Region: {filters.get('region', 'All')}\n"
        f"  - Date Range: {filters.get('startDate', '')} to {filters.get('endDate', '')}\n"
        f"  - Target Metric: {filters.get('selectedMetric', 'value')}"
    )

    mappings_context = (
        f"  - date_col: {mappings.get('date_col')}\n"
        f"  - category_col: {mappings.get('category_col')}\n"
        f"  - region_col: {mappings.get('region_col')}\n"
        f"  - revenue_col: {mappings.get('revenue_col')}\n"
        f"  - profit_col: {mappings.get('profit_col')}\n"
        f"  - value_col: {mappings.get('value_col')}"
    )

    kpis_context = (
        f"  - Total Records: {kpis.get('total_records', kpis.get('totalRecords', 0))}\n"
        f"  - Total Revenue: {kpis.get('total_revenue', kpis.get('revenue', '—'))}\n"
        f"  - Profit Margin / Total Profit: {kpis.get('profit', '—')}\n"
        f"  - Growth: {kpis.get('growth', 0)}%\n"
        f"  - Avg Value / Avg Metric: {kpis.get('avg_value', kpis.get('avgValue', 0))}"
    )

    return _SYS_DASHBOARD_CODE.format(
        filters_context=filters_context,
        mappings_context=mappings_context,
        kpis_context=kpis_context
    )


# ── LangGraph State Definition ───────────────────────────────────────────
class DashboardAgentState(TypedDict):
    query: str
    file_path: str
    schema: str
    dashboard_state: Dict[str, Any]
    history: List[Dict[str, str]]
    code: Optional[str]
    result: Optional[Any]
    error: Optional[str]
    output_type: Optional[str]
    attempts: Optional[int]


# ── Graph Nodes ──────────────────────────────────────────────────────────

async def generate_code_node(state: DashboardAgentState, config: Optional[RunnableConfig] = None) -> Dict[str, Any]:
    """Generates Python code based on query, schema, dashboard state, and history using a single LLM."""
    llm = get_generator_llm()
    
    file_path = state.get("file_path")
    if file_path:
        enriched_schema = _profile_dataset_for_llm(file_path)
    else:
        enriched_schema = "No dataset file available."
        
    base_sys_prompt = _build_dashboard_system_prompt(state["dashboard_state"])
    dynamic_sys_prompt = (
        base_sys_prompt +
        "\n\nDATASET PROFILING DETAILS (use exact column names and spelling of values):\n" +
        enriched_schema
    )
    messages = [SystemMessage(content=dynamic_sys_prompt)]
    
    for msg in state.get("history", []):
        role = msg.get("role")
        content = msg.get("content")
        if role == "user":
            messages.append(HumanMessage(content=str(content)))
        elif role == "assistant":
            if isinstance(content, dict):
                text_content = content.get("narrative", str(content))
            else:
                text_content = str(content)
            code = msg.get("code")
            if code:
                content_str = f"Executed code:\n```python\n{code}\n```\n\nResponse:\n{text_content}"
            else:
                content_str = text_content
            messages.append(AIMessage(content=content_str))

    user_content = (
        f"DATASET SCHEMA:\n{state['schema']}\n\n"
        f"USER QUESTION: {state['query']}\n\n"
        "Generate the Python code that defines `result` with the required fields: "
        "type, narrative (MANDATORY, non-empty), data, action, and suggested_questions (MANDATORY, 3 items)."
    )
    messages.append(HumanMessage(content=user_content))
    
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


async def execute_code_node(state: DashboardAgentState) -> Dict[str, Any]:
    """Executes the generated code in the bounded thread pool."""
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


async def fix_code_node(state: DashboardAgentState) -> Dict[str, Any]:
    """Fixes broken Python code for the dashboard assistant using the debugger LLM prompt _SYS_FIX."""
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


async def finalize_dashboard_node(state: DashboardAgentState) -> Dict[str, Any]:
    """
    Ensures dashboard-specific fields are present: action, suggested_questions, narrative.
    Uses deterministic fallbacks — no extra LLM calls — to keep latency minimal.
    The system prompt now mandates all required fields, so this is a safety net only.
    """
    result = state["result"]
    if not isinstance(result, dict):
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except Exception:
                result = {"type": state["output_type"] or "text", "data": result}
        else:
            result = {"type": state["output_type"] or "text", "data": result}

    if "type" not in result:
        result["type"] = state["output_type"] or "text"

    if "action" not in result:
        result["action"] = None

    # Deterministic fallback narrative — no extra LLM call
    if "narrative" not in result or not result["narrative"]:
        query = state.get("query", "your query")
        result["narrative"] = (
            f"Analysis complete for: '{query}'. "
            "Review the output above for detailed findings and insights."
        )

    # Deterministic fallback suggested questions — no extra LLM call
    if (
        "suggested_questions" not in result
        or not isinstance(result["suggested_questions"], list)
        or len(result["suggested_questions"]) < 3
    ):
        result["suggested_questions"] = _DEFAULT_QUESTIONS

    return {"result": result}


# ── Routing ───────────────────────────────────────────────────────────────

def should_retry(state: DashboardAgentState) -> str:
    """Routes to fix_code node if there is an error and max attempts have not been reached."""
    if state.get("error") and state.get("attempts", 0) < 3:
        return "fix_code"
    return "finalize_dashboard"


def build_dashboard_agent_graph():
    """Builds and compiles the dashboard chat cyclic LangGraph workflow."""
    builder = StateGraph(DashboardAgentState)

    builder.add_node("generate_code", generate_code_node)
    builder.add_node("execute_code", execute_code_node)
    builder.add_node("fix_code", fix_code_node)
    builder.add_node("finalize_dashboard", finalize_dashboard_node)

    builder.add_edge(START, "generate_code")
    builder.add_edge("generate_code", "execute_code")
    
    builder.add_conditional_edges(
        "execute_code",
        should_retry,
        {
            "fix_code": "fix_code",
            "finalize_dashboard": "finalize_dashboard"
        }
    )
    builder.add_edge("fix_code", "execute_code")
    builder.add_edge("finalize_dashboard", END)

    return builder.compile()


# Export the dashboard chat agent graph
dashboard_agent_graph = build_dashboard_agent_graph()
