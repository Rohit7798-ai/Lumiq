import logging
import os
import time

from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

logger = logging.getLogger("julius.ai_engine")

NVIDIA_NIM_API_KEY = os.getenv("NVIDIA_NIM_API_KEY", "")
NVIDIA_NIM_BASE_URL = "https://integrate.api.nvidia.com/v1"
NVIDIA_NIM_MODEL = os.getenv("NVIDIA_NIM_MODEL", "meta/llama-3.1-8b-instruct")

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
    logger.info(
        f"LLM stream finished in {elapsed:.1f}s  (role={role}, model={model_name})"
    )


# ── System prompts ───────────────────────────────────────────────────────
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
- Do NOT import or use: os, sys, pathlib, sklearn, or any dangerous system libraries.
- For pandas 2.0+, always use `numeric_only=True` in `.corr()`, `.mean()`, `.median()`, `.std()`, `.var()`, `.sum()` ONLY on DataFrames with mixed types, and NEVER on individual Series (e.g., `df['col'].corr(df['other'])` does not accept `numeric_only`).
- Never use `df.append()`. Use `pd.concat()` instead.

ANALYTICAL BEHAVIOR:
1. Identify the Analysis Type: descriptive, diagnostic, exploratory data analysis (EDA), trend analysis, time-series, or statistical testing.
2. Check for missing values, duplicates, outliers, and data distributions when executing calculations.
3. Incorporate statistical thinking: mention significance, variance, or correlation strength in your narrative when relevant.
4. Detect and filter out aggregate/summary rows (e.g. rows labeled 'Total', 'Average', 'Summary', 'Overall') at the end of the DataFrame before performing calculations or generating visualizations, to avoid skewed results or chart distortion.

OUTPUT CONTRACT:
You MUST store the final answer in a variable named `result`.
The `result` variable MUST use EXACTLY ONE of the following schemas based on the best analytical communication format.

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
- You MUST import and write standard visualization plotting code using `matplotlib.pyplot as plt` and/or `seaborn as sns` (e.g. `sns.boxplot(x='col1', y='col2', data=df)` or `plt.hist(...)` or `plt.plot(...)`).
- Adjust titles, labels, and sizes for clarity using `plt.title(...)`, `plt.xlabel(...)`, `plt.ylabel(...)`.
- Do NOT save the figure or try to encode it yourself. The backend will automatically capture the active figure, convert it to a high-quality base64 PNG, and render it.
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
- BAR CHART: Use for comparing numerical metrics across discrete categories (e.g., px.bar(df, x='category', y='value', title='...')).
- STACKED BAR CHART: Use to compare category compositions across subgroups (e.g., px.bar(df, x='category', y='value', color='subgroup', title='...')).
- LINE CHART: Use for trends over time/sequences where direction and rate of change matter (e.g., px.line(df, x='date', y='value', title='...')).
- AREA CHART: Use for displaying cumulative totals/volume changes over time (e.g., px.area(df, x='date', y='value', color='group', title='...')).
- PIE / DONUT CHART: Use to illustrate proportional composition of a whole. Prefer Donut for high-end look (e.g., px.pie(df, names='category', values='value', hole=0.4, title='...')). Limit to <= 7 sectors.
- SCATTER PLOT: Use to analyze the relationship/distribution between two continuous numerical variables (e.g., px.scatter(df, x='var1', y='var2', title='...')).
- BUBBLE CHART: Use to analyze relationships among three continuous numerical variables, mapping the third to marker size (e.g., px.scatter(df, x='var1', y='var2', size='var3', color='category', title='...')).
- BOXPLOT: Use to show distribution ranges, quartiles, median, and highlight statistical outliers across categories (e.g., px.box(df, x='category', y='value', title='...')).
- HISTOGRAM: Use to analyze the frequency distribution of a single numerical variable (e.g., px.histogram(df, x='value', title='...')).
- CORRELATION HEATMAP: Use to visualize the correlation matrix of multiple numerical variables (e.g., fig = px.imshow(df.corr(numeric_only=True), text_auto=True, color_continuous_scale='RdBu_r', title='Correlation Heatmap')).
- RADAR CHART: Use to compare multi-attribute profiles of different categories across 3+ numerical dimensions (e.g., fig = px.line_polar(df, r='value', theta='attribute', color='category', line_close=True, title='...')).
- FUNNEL CHART: Use to visualize stages of a sequential process, pipelines, or drop-off rates (e.g., px.funnel(df, x='stage', y='value', title='...')).
- TREEMAP: Use to display hierarchical proportions and relative sizing (e.g., px.treemap(df, path=['parent', 'child'], values='value', title='...')).
- WATERFALL CHART: Use to show the cumulative effect of sequentially introduced positive and negative values (e.g., fig = go.Figure(go.Waterfall(name="Cumulative Effect", x=labels, y=values, measure=["relative"]*len(labels), text=values))).
- GAUGE CHART: Use to track a single metric value relative to a target or maximum threshold (e.g., fig = go.Figure(go.Indicator(mode="gauge+number", value=current_val, title={'text': 'KPI Name'}, gauge={'axis': {'range': [0, max_val]}}))).
- CANDLESTICK CHART: Use for financial/temporal data with Open, High, Low, Close (e.g., fig = go.Figure(go.Candlestick(x=df['date'], open=df['open'], high=df['high'], low=df['low'], close=df['close']))).

Do NOT generate charts blindly. If no comparison, trend, or distribution exists, fall back to TEXT or TABLE.

NARRATIVE INSIGHT RULES (MANDATORY & STRICTION-DRIVEN):
- The `narrative` field is mandatory and must not be generic.
- Never write plain robotic descriptions (e.g. "Sales increased by 12%").
- Always write high-level business interpretations (e.g. "Sales increased by 12%, mainly driven by strong performance in the electronics category during the holiday season, indicating successful promotional targeting. We recommend scaling this campaign for Q1.").
- Explain:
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
        return f"result = {{'type': 'text', 'narrative': 'API error.', 'data': 'Error calling NVIDIA NIM API: {e!s}'}}"


async def generate_pandas_code_stream(query: str, schema: str):
    """
    Streaming version – yields code tokens as they arrive from the LLM.
    """
    if not NVIDIA_NIM_API_KEY or NVIDIA_NIM_API_KEY == "your_nvidia_api_key_here":
        yield "result = {'type': 'text', 'narrative': 'API key missing.', 'data': 'Error: Please add your NVIDIA NIM API key to the backend/.env file.'}"
        return

    prompt = _build_code_prompt(query, schema)

    try:
        async for token in _stream_nim(
            _SYS_CODE, prompt, max_tokens=1200, role="generator"
        ):
            yield token
    except Exception as e:
        yield f"result = {{'type': 'text', 'narrative': 'API error.', 'data': 'Error calling NVIDIA NIM API: {e!s}'}}"


async def generate_auto_charts_code(schema: str, sample: str) -> str:
    """
    Generates code to auto-create 4 useful charts from the dataset using either ECharts option objects or Plotly figure HTML snippets, enforcing the Automatic Visualization Selection Engine rules.
    """
    if not NVIDIA_NIM_API_KEY or NVIDIA_NIM_API_KEY == "your_nvidia_api_key_here":
        return "result = []"

    prompt = f"""\
DATASET SCHEMA:
{schema}

SAMPLE ROWS (first 3):
{sample}

Act as an expert Data Scientist. You are building an Automatic Visualization Selection Engine.
Your goal is to analyze the dataset schema and sample rows, select exactly 4 distinct visualizations following the Selection Rules below, and generate Python code that populates a list of 4 dicts in `result`.

STRICT SELECTION RULES:
1. If the dataset has a Time/Date column -> Recommend a LINE CHART.
   - Narrative rule: The narrative MUST start with: "Line chart was selected because a Time column ('<column_name>') was detected in the dataset."
2. If the dataset has a Categorical column (but no associated continuous value is specified for grouping) -> Recommend a BAR CHART showing counts.
   - Narrative rule: The narrative MUST start with: "Bar chart was selected because a Categorical column ('<column_name>') was detected to compare counts/frequencies."
3. If the dataset has a Category column + a continuous numerical Value column -> Recommend a BAR CHART showing the values per category.
   - Narrative rule: The narrative MUST start with: "Bar chart was selected because a Category column ('<column_name>') and a numerical Value column ('<column_name>') were detected."
4. If the dataset has a part-of-whole composition column (e.g. segments, status, stages) -> Recommend a DONUT CHART (a pie chart with a hole, radius: ["40%", "70%"]).
   - Narrative rule: The narrative MUST start with: "Donut chart was selected to represent the part-of-whole composition of the column ('<column_name>')."
5. If the dataset has two continuous numerical columns -> Recommend a SCATTER CHART showing their correlation.
   - Narrative rule: The narrative MUST start with: "Scatter chart was selected because two continuous numerical columns ('<column_name>' and '<column_name>') were detected to map correlation."
6. If the dataset has a continuous numerical column -> Recommend a HISTOGRAM showing its frequency distribution.
   - Narrative rule: The narrative MUST start with: "Histogram was selected to analyze the frequency distribution of the numerical column ('<column_name>')."

Select exactly 4 visualizations that match these rules (pick the best 4 fits based on the schema).
For each generated visualization, you MUST follow the rule-specific narrative starting string exactly. Fill in the correct column name(s). After that starting explanation, you should append a 1-2 sentence analytical business insight describing what the data shows.

For each chart, you can choose to output EITHER:
- An ECharts option dict (schema type "chart")
- A Plotly interactive chart (schema type "plotly_chart", with figure converted to HTML using fig.to_html(include_plotlyjs='cdn', full_html=False))

Store the output as a list of 4 dicts in `result`:
result = [
    # Option A: Plotly Interactive Chart (RECOMMENDED for scatter plots, histograms, donut charts):
    {{
        "type": "plotly_chart",
        "title": "<short descriptive title>",
        "narrative": "<Selection reason explanation as mandated by the rules. Then 1-2 sentences explaining the statistical/business insight>",
        "html": fig.to_html(include_plotlyjs='cdn', full_html=False)
    }},
    # Option B: ECharts Option dictionary:
    # 1. Bar/Line/Area Chart:
    {{
        "type": "chart",
        "title": "<short descriptive title>",
        "narrative": "<Selection reason explanation as mandated by the rules. Then 1-2 sentences explaining the statistical/business insight>",
        "option": {{
            "title": {{"text": "<chart title>"}},
            "tooltip": {{"trigger": "axis"}},
            "xAxis": {{"type": "category", "data": list(categories)}},
            "yAxis": {{"type": "value"}},
            "series": [
                {{"name": "<series name>", "type": "bar"|"line", "data": list(values), "areaStyle": {{}} # optional areaStyle
                }}
            ]
        }}
    }},
    # 2. Pie/Donut Chart (No xAxis/yAxis/grid!):
    {{
        "type": "chart",
        "title": "<short descriptive title>",
        "narrative": "<Selection reason explanation as mandated by the rules. Then 1-2 sentences explaining the statistical/business insight>",
        "option": {{
            "title": {{"text": "<chart title>"}},
            "tooltip": {{"trigger": "item"}},
            "series": [{{
                "name": "<series name>", 
                "type": "pie", 
                "radius": ["40%", "70%"], # donut hole
                "data": [{{"name": name1, "value": val1}}, {{"name": name2, "value": val2}}, ...]
            }}]
        }}
    }}
]

RULES:
- Only pandas/numpy/plotly/matplotlib. df is preloaded.
- Convert ALL data used in ECharts option dicts to plain Python lists of int/float/str. Avoid numpy types (like np.int64) or pandas Series/Indexes inside ECharts option. Use `.tolist()`, `int()`, `float()`, `str()` explicitly.
- Always check for and filter out aggregate/summary rows (e.g. rows labeled 'Total', 'Average', 'Summary') from columns before extracting labels/values to prevent skewed visualizations.
- Each of the 4 charts must explore a DIFFERENT aspect of the data and use a different rule selection.
- Handle NaN values gracefully (use dropna() or fillna()).
"""

    try:
        code = await _call_nim(_SYS_CODE, prompt, max_tokens=2200, role="generator")
        code = code.replace("```python", "").replace("```", "").strip()
        return code
    except Exception:
        return "result = []"
