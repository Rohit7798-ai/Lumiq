import os
import asyncio
import logging
import time
import json
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("julius.ai_engine")

NVIDIA_NIM_API_KEY = os.getenv("NVIDIA_NIM_API_KEY", "")
NVIDIA_NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"
NVIDIA_NIM_MODEL = os.getenv("NVIDIA_NIM_MODEL", "qwen/qwen2.5-coder-32b-instruct")

# ── Async clients (generator client only) ──────────────────────────────────
_clients: dict[str, AsyncOpenAI] = {}

def _get_client() -> AsyncOpenAI:
    """Lazily initialize and return the async NVIDIA NIM client."""
    global _clients
    if "generator" not in _clients:
        _clients["generator"] = AsyncOpenAI(
            base_url=NVIDIA_NIM_BASE_URL,
            api_key=NVIDIA_NIM_API_KEY,
            timeout=90.0,
            max_retries=1,
        )
    return _clients["generator"]


def _get_model_for_role(role: str) -> str:
    """Gets the configured model name for a specific role."""
    return NVIDIA_NIM_MODEL


# ── Core API caller ──────────────────────────────────────────────────────
async def _call_nim(
    system_message: str,
    user_message: str,
    max_tokens: int = 1200,
    role: str = "generator",
    model: str = None,
) -> str:
    """
    Async call to NVIDIA NIM API.
    Returns the assistant's response text.
    """
    client = _get_client()
    model_name = model or _get_model_for_role(role)
    t0 = time.perf_counter()

    response = await client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message},
        ],
        temperature=0.15 if role != "judge" else 0.0,
        top_p=0.9,
        max_tokens=max_tokens,
    )

    elapsed = time.perf_counter() - t0
    logger.info(f"LLM responded in {elapsed:.1f}s  (role={role}, model={model_name})")

    return response.choices[0].message.content


# ── Streaming API caller ─────────────────────────────────────────────────
async def _stream_nim(
    system_message: str,
    user_message: str,
    max_tokens: int = 1200,
    role: str = "generator",
    model: str = None,
):
    """
    Async streaming call to NVIDIA NIM API.
    Yields token chunks as they arrive.
    """
    client = _get_client()
    model_name = model or _get_model_for_role(role)
    t0 = time.perf_counter()

    stream = await client.chat.completions.create(
        model=model_name,
        messages=[
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message},
        ],
        temperature=0.15,
        top_p=0.9,
        max_tokens=max_tokens,
        stream=True,
    )

    full_text = ""
    async for chunk in stream:
        delta = chunk.choices[0].delta
        if delta and delta.content:
            full_text += delta.content
            yield delta.content

    elapsed = time.perf_counter() - t0
    logger.info(f"LLM stream finished in {elapsed:.1f}s  (role={role}, model={model_name})")


# ── System prompts ───────────────────────────────────────────────────────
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


# ── Shared prompt builder ────────────────────────────────────────────────
def _build_code_prompt(query: str, schema: str) -> str:
    return f"""\
DATASET SCHEMA:
{schema}

USER QUESTION: {query}

Write Python code to answer the question. Pick the best output type (text/table/chart) \
based on what would be most useful. Include a clear `narrative` explaining the key insight.
"""


# ── Public functions ─────────────────────────────────────────────────────

async def generate_pandas_code(query: str, schema: str) -> str:
    """
    Generates pandas code to answer the user's query using NVIDIA NIM.
    """
    if not NVIDIA_NIM_API_KEY or NVIDIA_NIM_API_KEY == "your_nvidia_api_key_here":
        return "result = {'type': 'text', 'narrative': 'API key missing.', 'data': 'Error: Please add your NVIDIA NIM API key to the backend/.env file.'}"

    prompt = _build_code_prompt(query, schema)

    try:
        code = await _call_nim(_SYS_CODE, prompt, max_tokens=1200, role="generator")
        code = code.replace("```python", "").replace("```", "").strip()
        return code
    except Exception as e:
        return f"result = {{'type': 'text', 'narrative': 'API error.', 'data': 'Error calling NVIDIA NIM API: {str(e)}'}}"


async def generate_pandas_code_stream(query: str, schema: str):
    """
    Streaming version – yields code tokens as they arrive from the LLM.
    """
    if not NVIDIA_NIM_API_KEY or NVIDIA_NIM_API_KEY == "your_nvidia_api_key_here":
        yield "result = {'type': 'text', 'narrative': 'API key missing.', 'data': 'Error: Please add your NVIDIA NIM API key to the backend/.env file.'}"
        return

    prompt = _build_code_prompt(query, schema)

    try:
        async for token in _stream_nim(_SYS_CODE, prompt, max_tokens=1200, role="generator"):
            yield token
    except Exception as e:
        yield f"result = {{'type': 'text', 'narrative': 'API error.', 'data': 'Error calling NVIDIA NIM API: {str(e)}'}}"


async def generate_auto_charts_code(schema: str, sample: str) -> str:
    """
    Generates code to auto-create up to 4 complementary, diverse visualizations from the dataset
    using Plotly figures or ECharts options, enforcing the Visualization Selection Decision Ladder.
    """
    if not NVIDIA_NIM_API_KEY or NVIDIA_NIM_API_KEY == "your_nvidia_api_key_here":
        return "result = []"

    prompt = f"""\
DATASET SCHEMA:
{schema}

SAMPLE ROWS (first 3):
{sample}

Act as an expert Data Scientist and Lead BI Architect.
Your goal is to analyze the dataset schema and sample rows, select up to 4 complementary visualizations (prioritizing meaningful chart-type diversity, never forcing a chart if the dataset does not support it), and generate Python code that populates a list of dicts in `result`.

CORE PRINCIPLES & DECISION LADDER:
1. Generate UP TO 4 complementary visualizations, prioritizing meaningful chart-type diversity. Never generate a chart merely to satisfy the count. If the dataset supports fewer meaningful visualization types (e.g. 1 or 2), generate only those.
2. DIVERSITY ENFORCEMENT: Never generate duplicate chart types in the same response. At most ONE standard bar chart is allowed. Combine complementary types:
   - Part-to-Whole (2–7 categories with single additive total, e.g. Count of Orders, Revenue share) -> DONUT / PIE CHART.
     * Rule: Use Donut/Pie ONLY when categories represent components of a meaningful single total, NOT for averages/rates.
   - Temporal Trend (Time/Date column + Measure) -> LINE / AREA CHART.
   - Bivariate Correlation (Two continuous numerical variables) -> SCATTER PLOT.
   - Univariate Distribution (Continuous numerical column) -> HISTOGRAM.
   - Categorical Spread & Outliers (Categorical + Numerical spread) -> BOXPLOT.
   - Multi-Variable Correlation (3+ continuous numerical columns) -> CORRELATION HEATMAP.
   - Ranking / Discrete Comparison (Discrete categories, non-additive metrics, or > 7 items) -> SORTED HORIZONTAL BAR.

POLISH & LABELING:
- Always rotate long X-axis labels (e.g. `xaxis_tickangle=-45` in Plotly or `rotate: -35` in ECharts).
- Always sort comparison bars descending by value.
- Add descriptive titles and analytical narrative insights (1-2 sentences explaining what the visualization reveals).

For each chart, output EITHER:
- Option A: Plotly interactive chart (schema type "plotly_chart", converted to HTML via fig.to_html(include_plotlyjs='cdn', full_html=False))
- Option B: ECharts Option dictionary (schema type "chart")

Store the output as a list of dicts in `result`:
result = [
    # Example 1: Plotly Donut / Pie Chart (Part-to-whole composition):
    {{
        "type": "plotly_chart",
        "title": "<takeaway title>",
        "narrative": "Donut chart was selected to represent the proportional composition of <col>. <Key business takeaway>.",
        "html": fig_pie.to_html(include_plotlyjs='cdn', full_html=False)
    }},
    # Example 2: Plotly Line Chart (Trend over time):
    {{
        "type": "plotly_chart",
        "title": "<takeaway title>",
        "narrative": "Line chart was selected to track the temporal trajectory over <date_col>. <Key trend insight>.",
        "html": fig_line.to_html(include_plotlyjs='cdn', full_html=False)
    }},
    # Example 3: Plotly Scatter Plot (Correlation):
    {{
        "type": "plotly_chart",
        "title": "<takeaway title>",
        "narrative": "Scatter plot was selected to map the correlation between <num1> and <num2>. <Correlation finding>.",
        "html": fig_scatter.to_html(include_plotlyjs='cdn', full_html=False)
    }},
    # Example 4: ECharts or Plotly Boxplot / Histogram / Heatmap / Sorted Bar:
    {{
        "type": "plotly_chart",
        "title": "<takeaway title>",
        "narrative": "Selected to evaluate distribution spread and outliers. <Distribution insight>.",
        "html": fig_box.to_html(include_plotlyjs='cdn', full_html=False)
    }}
]

RULES:
- Only pandas, numpy, plotly.express as px, plotly.graph_objects as go, matplotlib. df is preloaded.
- Convert ALL data used in ECharts option dicts to plain Python lists.
- Always check for and filter out aggregate/summary rows (e.g. 'Total', 'Average', 'Summary') from columns before plotting.
- Handle NaN values gracefully (use dropna()).
"""

    try:
        code = await _call_nim(_SYS_CODE, prompt, max_tokens=2400, role="generator")
        code = code.replace("```python", "").replace("```", "").strip()
        return code
    except Exception:
        return "result = []"

