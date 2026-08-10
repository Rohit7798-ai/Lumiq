import asyncio
import json
import os
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
from services.swarm_graph import run_swarm_pipeline

# Mock API Key to bypass environment check
os.environ["NVIDIA_NIM_API_KEY"] = "dummy_key_for_testing"


@pytest.fixture(autouse=True)
def clear_profile_cache():
    from services.swarm_agents import _profile_cache

    _profile_cache.clear()
    yield
    _profile_cache.clear()


# Helper to create temporary CSV files
def create_temp_csv(data: dict) -> str:
    temp_dir = os.path.join("uploads", "test_temp")
    os.makedirs(temp_dir, exist_ok=True)
    temp_file = tempfile.NamedTemporaryFile(dir=temp_dir, suffix=".csv", delete=False)
    df = pd.DataFrame(data)
    df.to_csv(temp_file.name, index=False)
    temp_file.close()
    return temp_file.name


# ── Mock LLM Outputs ──────────────────────────────────────────────────

MOCK_ROUTER_PLAN = {
    "data_sources": ["csv"],
    "analysis_types": ["descriptive"],
    "chart_types": ["bar"],
    "dashboard_layout": "grid",
    "special_requirements": [],
    "summary": "Descriptive score analysis",
}

MOCK_ANALYSIS_RESULT = {
    "insights": [
        {
            "text": "Bob has the highest score of 95",
            "category": "anomaly",
            "importance": "high",
        },
        {
            "text": "Average class score is 85.75",
            "category": "trend",
            "importance": "medium",
        },
    ],
    "kpi_metrics": [
        {
            "label": "Average Score",
            "value": 85.75,
            "change_pct": 2.5,
            "trend": "up",
            "comparison": "vs last class",
            "format": "number",
            "sparkline_data": [],
        }
    ],
    "recommended_charts": [
        {
            "type": "bar",
            "title": "Score by Name",
            "x_col": "Name",
            "y_col": "Score",
            "reason": "Compare scores",
        }
    ],
    "narrative_summary": "Overall student performance review.",
}

MOCK_VIZ_SPEC_BAR = [
    {
        "chart_id": "ch1",
        "chart_type": "bar",
        "title": "Score by Name",
        "plotly_json": {
            "data": [
                {
                    "type": "bar",
                    "x": ["Alice", "Bob", "Charlie", "David"],
                    "y": [88, 95, 70, 90],
                }
            ],
            "layout": {"title": {"text": "Score by Name"}},
        },
        "insight_annotation": "Bob leads the class.",
        "width": 1,
        "height": 1,
    }
]

MOCK_VIZ_SPEC_PIE = [
    {
        "chart_id": "ch1",
        "chart_type": "pie",
        "title": "Score Distribution by Student",
        "plotly_json": {
            "data": [
                {
                    "type": "pie",
                    "labels": ["Alice", "Bob", "Charlie", "David"],
                    "values": [88, 95, 70, 90],
                }
            ],
            "layout": {"title": {"text": "Score Distribution"}},
        },
        "insight_annotation": "Pie distribution of scores.",
        "width": 1,
        "height": 1,
    }
]

MOCK_CRITIC_APPROVED = {
    "status": "approved",
    "issues": [],
    "revision_notes": "",
    "data_accuracy_score": 1.0,
    "chart_quality_score": 1.0,
    "insight_quality_score": 1.0,
}

MOCK_CRITIC_REJECTED = {
    "status": "revision_needed",
    "issues": [
        {
            "severity": "warning",
            "category": "chart",
            "description": "Pie chart is inappropriate for comparison of absolute score values",
            "target_agent": "visualization_agent",
            "suggestion": "Convert to a bar chart",
        }
    ],
    "revision_notes": "Pie charts should not be used to display direct test scores. Use a bar chart.",
    "data_accuracy_score": 0.9,
    "chart_quality_score": 0.4,
    "insight_quality_score": 0.9,
}

MOCK_DASHBOARD_CONFIG = {
    "header": {
        "title": "Student Performance Dashboard",
        "subtitle": "Class overview",
        "date_generated": "2026-06-14",
        "data_source": "dataset.csv",
    },
    "kpi_cards": [
        {
            "label": "Average Score",
            "value": 85.75,
            "change_pct": 2.5,
            "trend": "up",
            "comparison": "vs last class",
            "sparkline_data": [88, 95, 70, 90],
            "format": "number",
        }
    ],
    "charts": MOCK_VIZ_SPEC_BAR,
    "filters": {
        "date_range_enabled": False,
        "date_presets": [],
        "category_options": [],
        "region_options": [],
        "additional_filters": [],
    },
    "narrative_summary": "Overall student performance review.",
    "insights": [
        {
            "text": "Bob has the highest score of 95",
            "category": "anomaly",
            "importance": "high",
        },
        {
            "text": "Average class score is 85.75",
            "category": "trend",
            "importance": "medium",
        },
    ],
    "layout": "grid",
    "theme": "dark",
}

# ── Test Scenarios ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_scenario_1_happy_path():
    """Scenario 1: Happy path sales/scores CSV -> all agents succeed."""
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", "Charlie", "David"],
            "Age": [24, 30, 22, 28],
            "Score": [88, 95, 70, 90],
        }
    )

    # Prepare Mock LLM responses sequentially
    mock_responses = [
        MagicMock(content=json.dumps(MOCK_ROUTER_PLAN)),  # Router
        MagicMock(content=json.dumps(MOCK_ANALYSIS_RESULT)),  # Analysis
        MagicMock(content=json.dumps(MOCK_VIZ_SPEC_BAR)),  # Visualization
        MagicMock(content=json.dumps(MOCK_CRITIC_APPROVED)),  # Critic
        MagicMock(content=json.dumps(MOCK_DASHBOARD_CONFIG)),  # Dashboard Assembler
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
        result = await run_swarm_pipeline(
            user_query="What is the average score?",
            data_source_path=data_path,
            data_source_type="csv",
            job_id="test_happy_path",
        )

        assert result["error"] is None
        assert result["dashboard_config"] is not None
        assert (
            result["dashboard_config"]["header"]["title"]
            == "Dashboard: What is the average score?"
        )
        assert len(result["dashboard_config"]["insights"]) == 2
        assert result["active_agent"] == "done"
        assert os.path.exists(result["cleaned_data_path"])

    # Clean up temp file
    if os.path.exists(data_path):
        os.remove(data_path)
    if os.path.exists(result["cleaned_data_path"]):
        os.remove(result["cleaned_data_path"])


@pytest.mark.asyncio
async def test_scenario_2_missing_data_graceful():
    """Scenario 2: CSV with 50% nulls -> Data Agent handles gracefully."""
    # Create CSV with missing values in numeric and string fields
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", None, "David"],
            "Age": [24, None, 22, 28],
            "Score": [88, 95, None, None],
        }
    )

    # Since we only want to verify the Data Agent cleans it properly, we can mock the rest of the flow
    mock_responses = [
        MagicMock(content=json.dumps(MOCK_ROUTER_PLAN)),  # Router
        MagicMock(content=json.dumps(MOCK_ANALYSIS_RESULT)),  # Analysis
        MagicMock(content=json.dumps(MOCK_VIZ_SPEC_BAR)),  # Visualization
        MagicMock(content=json.dumps(MOCK_CRITIC_APPROVED)),  # Critic
        MagicMock(content=json.dumps(MOCK_DASHBOARD_CONFIG)),  # Dashboard Assembler
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
        result = await run_swarm_pipeline(
            user_query="Analyze dataset with nulls",
            data_source_path=data_path,
            data_source_type="csv",
            job_id="test_missing_data",
        )

        assert result["error"] is None
        assert result["data_profile"] is not None
        profile = result["data_profile"]

        # Verify missing value actions were recorded
        assert len(profile["missing_value_actions"]) > 0
        assert any("nulls" in action for action in profile["missing_value_actions"])

        # Load the cleaned dataset and verify no nulls exist
        cleaned_df = pd.read_csv(result["cleaned_data_path"])
        assert cleaned_df.isnull().sum().sum() == 0

    if os.path.exists(data_path):
        os.remove(data_path)
    if os.path.exists(result["cleaned_data_path"]):
        os.remove(result["cleaned_data_path"])


@pytest.mark.asyncio
async def test_scenario_3_critic_revision_loop():
    """Scenario 3: Wrong chart type -> Critic rejects -> revision loops to viz -> approved."""
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", "Charlie", "David"],
            "Age": [24, 30, 22, 28],
            "Score": [88, 95, 70, 90],
        }
    )

    # Sequential LLM calls:
    # 1. Router
    # 2. Analysis
    # 3. Viz Agent (gives Pie chart)
    # 4. Critic Agent (rejects, asks for revision)
    # 5. Viz Agent (gives Bar chart instead)
    # 6. Critic Agent (approves)
    # 7. Dashboard Assembler
    mock_responses = [
        MagicMock(content=json.dumps(MOCK_ROUTER_PLAN)),  # Router
        MagicMock(content=json.dumps(MOCK_ANALYSIS_RESULT)),  # Analysis
        MagicMock(content=json.dumps(MOCK_VIZ_SPEC_PIE)),  # Viz (Round 1)
        MagicMock(
            content=json.dumps(MOCK_CRITIC_REJECTED)
        ),  # Critic (Round 1 -> Reject)
        MagicMock(content=json.dumps(MOCK_VIZ_SPEC_BAR)),  # Viz (Round 2 -> Fix)
        MagicMock(
            content=json.dumps(MOCK_CRITIC_APPROVED)
        ),  # Critic (Round 2 -> Approve)
        MagicMock(content=json.dumps(MOCK_DASHBOARD_CONFIG)),  # Dashboard Assembler
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
        result = await run_swarm_pipeline(
            user_query="Compare class score distribution",
            data_source_path=data_path,
            data_source_type="csv",
            job_id="test_critic_loop",
        )

        assert result["error"] is None
        assert result["iteration_count"] == 1  # We did 1 revision loop
        assert result["active_agent"] == "done"

    if os.path.exists(data_path):
        os.remove(data_path)
    if os.path.exists(result["cleaned_data_path"]):
        os.remove(result["cleaned_data_path"])


@pytest.mark.asyncio
async def test_scenario_4_timeout_graceful():
    """Scenario 4: Pipeline timeout -> partial results / graceful handling."""
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", "Charlie", "David"],
            "Age": [24, 30, 22, 28],
            "Score": [88, 95, 70, 90],
        }
    )

    # We will patch build_swarm_graph or astream to raise a timeout / run very slowly
    # Let's mock astream to delay and trigger the wait_for TimeoutError
    async def slow_astream(*args, **kwargs):
        await asyncio.sleep(5.0)
        yield {}

    # We temporarily set the global timeout to 0.1 seconds to trigger it instantly
    with patch("services.swarm_graph.PIPELINE_TIMEOUT_SECONDS", 0.1):
        with patch(
            "services.swarm_graph.swarm_graph.astream", side_effect=slow_astream
        ):
            result = await run_swarm_pipeline(
                user_query="Take too long",
                data_source_path=data_path,
                data_source_type="csv",
                job_id="test_timeout",
            )

            assert result["error"] is not None
            assert "timed out" in result["error"]
            assert result["active_agent"] == "timeout"

    if os.path.exists(data_path):
        os.remove(data_path)


@pytest.mark.asyncio
async def test_scenario_5_follow_up_context():
    """Scenario 5: Follow-up query -> swarm pipeline receives previous query context."""
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", "Charlie", "David"],
            "Age": [24, 30, 22, 28],
            "Score": [88, 95, 70, 90],
        }
    )

    # Follow-up query structure
    follow_up_query = (
        "Follow-up: Focus on Bob only. Previous query: Compare student scores."
    )

    mock_responses = [
        MagicMock(content=json.dumps(MOCK_ROUTER_PLAN)),  # Router
        MagicMock(content=json.dumps(MOCK_ANALYSIS_RESULT)),  # Analysis
        MagicMock(content=json.dumps(MOCK_VIZ_SPEC_BAR)),  # Viz
        MagicMock(content=json.dumps(MOCK_CRITIC_APPROVED)),  # Critic
        MagicMock(content=json.dumps(MOCK_DASHBOARD_CONFIG)),  # Assembler
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
        result = await run_swarm_pipeline(
            user_query=follow_up_query,
            data_source_path=data_path,
            data_source_type="csv",
            job_id="test_follow_up",
        )

        assert result["error"] is None
        assert "Follow-up" in result["user_query"]
        assert "Previous query" in result["user_query"]
        assert result["active_agent"] == "done"

    if os.path.exists(data_path):
        os.remove(data_path)
    if os.path.exists(result["cleaned_data_path"]):
        os.remove(result["cleaned_data_path"])


@pytest.mark.asyncio
async def test_unhashable_columns():
    """Verify that columns containing unhashable lists/dicts do not crash profiling or dashboard generation."""
    df_with_lists = pd.DataFrame(
        {
            "ID": [1, 2, 3],
            "Tags": [["sports", "news"], ["tech"], ["finance", "sports"]],
            "Value": [10.5, 20.0, 15.0],
        }
    )

    # We still need a temporary CSV path for function signatures, even though we mock read
    data_path = create_temp_csv(
        {
            "ID": [1, 2, 3],
            "Tags": ["['sports', 'news']", "['tech']", "['finance', 'sports']"],
            "Value": [10.5, 20.0, 15.0],
        }
    )

    try:
        with (
            patch("services.data_handler.smart_read_csv", return_value=df_with_lists),
            patch(
                "services.dashboard_generator.smart_read_csv",
                return_value=df_with_lists,
            ),
            patch("services.swarm_agents.pd.read_csv", return_value=df_with_lists),
        ):
            # 1. Test get_dataset_schema
            from services.data_handler import get_dataset_schema

            schema = get_dataset_schema(data_path)
            assert "Error reading schema" not in schema
            assert "Tags" in schema

            # 2. Test generate_dashboard_data
            from services.dashboard_generator import generate_dashboard_data

            dashboard_res = await generate_dashboard_data(data_path)
            assert "error" not in dashboard_res

            # 3. Test swarm pipeline
            mock_responses = [
                MagicMock(content=json.dumps(MOCK_ROUTER_PLAN)),  # Router
                MagicMock(content=json.dumps(MOCK_ANALYSIS_RESULT)),  # Analysis
                MagicMock(content=json.dumps(MOCK_VIZ_SPEC_BAR)),  # Viz
                MagicMock(content=json.dumps(MOCK_CRITIC_APPROVED)),  # Critic
                MagicMock(content=json.dumps(MOCK_DASHBOARD_CONFIG)),  # Assembler
            ]
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

            with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
                result = await run_swarm_pipeline(
                    user_query="Analyze dataset with tags",
                    data_source_path=data_path,
                    data_source_type="csv",
                    job_id="test_unhashable_job",
                )
                assert result["error"] is None
                assert result["active_agent"] == "done"
    finally:
        if os.path.exists(data_path):
            os.remove(data_path)


@pytest.mark.asyncio
async def test_swarm_complex_decomposer():
    """Scenario: Complex query -> decomposer decomposes, router creates master plan."""
    data_path = create_temp_csv(
        {
            "Name": ["Alice", "Bob", "Charlie", "David"],
            "Age": [24, 30, 22, 28],
            "Score": [88, 95, 70, 90],
        }
    )

    # Prepare Mock LLM responses sequentially:
    # 1. Decomposer (returns 2 sub-queries)
    # 2. Router for sub-query 1
    # 3. Router for sub-query 2
    # 4. Analysis Agent (returns a tool plan JSON array containing the tool calls)
    # 5. Viz Agent (generates Plotly chart specs list containing "Score Trend")
    # 6. Critic Agent (returns approved review)
    mock_responses = [
        # 1. Decomposer response
        MagicMock(
            content=json.dumps(
                {
                    "is_complex": True,
                    "complexity_score": 8,
                    "sub_queries": [
                        "Analyze monthly score trends from the dataset",
                        "Identify top performing students by score",
                    ],
                    "main_goal": "Understand score distribution and top performers",
                    "execution_order": "sequential",
                    "estimated_charts": 2,
                    "estimated_kpis": 2,
                }
            )
        ),
        # 2. Router for sub-query 1
        MagicMock(
            content=json.dumps(
                {
                    "data_sources": ["csv"],
                    "analysis_types": ["descriptive"],
                    "chart_types": ["line"],
                    "dashboard_layout": "grid",
                    "special_requirements": [],
                    "summary": "Descriptive score trend analysis",
                }
            )
        ),
        # 3. Router for sub-query 2
        MagicMock(
            content=json.dumps(
                {
                    "data_sources": ["csv"],
                    "analysis_types": ["diagnostic"],
                    "chart_types": ["bar"],
                    "dashboard_layout": "grid",
                    "special_requirements": [],
                    "summary": "Top students identification",
                }
            )
        ),
        # 4. Analysis Agent tool plan
        MagicMock(
            content=json.dumps(
                [
                    {
                        "tool": "trend_analysis",
                        "params": {"date_col": "Name", "value_col": "Score"},
                        "reason": "Analyze monthly score trends",
                    },
                    {
                        "tool": "top_n_analysis",
                        "params": {"column": "Name", "n": 3, "by": "frequency"},
                        "reason": "Identify top performing students",
                    },
                ]
            )
        ),
        # 5. Viz Agent response (generates charts)
        MagicMock(
            content=json.dumps(
                [
                    {
                        "chart_id": "ch1",
                        "chart_type": "line",
                        "title": "Score Trend",
                        "plotly_json": {
                            "data": [
                                {
                                    "type": "line",
                                    "x": ["Alice", "Bob", "Charlie", "David"],
                                    "y": [88, 95, 70, 90],
                                }
                            ],
                            "layout": {"title": {"text": "Score Trend"}},
                        },
                        "insight_annotation": "Trend line",
                        "width": 1,
                        "height": 1,
                    },
                    {
                        "chart_id": "ch2",
                        "chart_type": "bar",
                        "title": "Top Scorers",
                        "plotly_json": {
                            "data": [{"type": "bar", "x": ["Bob"], "y": [95]}],
                            "layout": {"title": {"text": "Top Scorers"}},
                        },
                        "insight_annotation": "Bar chart",
                        "width": 1,
                        "height": 1,
                    },
                ]
            )
        ),
        # 6. Critic approved response
        MagicMock(content=json.dumps(MOCK_CRITIC_APPROVED)),
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.swarm_agents.get_swarm_llm", return_value=mock_llm):
        result = await run_swarm_pipeline(
            user_query="Please analyze the monthly score trends and also identify top performing students by score using the dataset.",
            data_source_path=data_path,
            data_source_type="csv",
            job_id="test_complex_decomposer",
        )

        assert result["error"] is None
        assert result["dashboard_config"] is not None
        assert result["active_agent"] == "done"
        assert len(result["decomposed_queries"]) == 2
        assert "Score Trend" in [
            c["title"] for c in result["dashboard_config"]["charts"]
        ]

    if os.path.exists(data_path):
        os.remove(data_path)
    if os.path.exists(result["cleaned_data_path"]):
        os.remove(result["cleaned_data_path"])


def test_safe_coercion_helpers():
    """Verify that _safe_kpi_metric, _safe_insight_item, and _safe_chart_spec handle dirty/incomplete data cleanly."""
    from services.swarm_agents import (
        _safe_chart_spec,
        _safe_insight_item,
        _safe_kpi_metric,
    )

    # 1. KPIMetric safe coercion
    kpi_raw = {
        "id": 1,
        "name": "Revenue",
        "value": 150.0,
        "sparkline_data": [45.0, 46.0],
    }
    kpi = _safe_kpi_metric(kpi_raw)
    assert kpi.label == "Revenue"
    assert kpi.value == 150.0
    assert kpi.sparkline_data == [45.0, 46.0]

    # No label/name case
    kpi_raw_no_label = {"value": 99.9}
    kpi2 = _safe_kpi_metric(kpi_raw_no_label)
    assert kpi2.label == "Metric"

    # No value case
    kpi_raw_no_value = {"label": "Score", "val": 100}
    kpi3 = _safe_kpi_metric(kpi_raw_no_value)
    assert kpi3.value == 100

    # 2. InsightItem safe coercion
    insight_raw = {
        "insight": "High growth in sales",
        "category": "trend",
        "importance": "high",
    }
    insight = _safe_insight_item(insight_raw)
    assert insight.text == "High growth in sales"
    assert insight.category == "trend"

    # 3. ChartSpec safe coercion
    chart_raw = {
        "type": "bar",
        "chart_title": "Monthly Sales",
        "plotly_json": {"data": []},
    }
    chart = _safe_chart_spec(chart_raw)
    assert chart.chart_type == "bar"
    assert chart.title == "Monthly Sales"
