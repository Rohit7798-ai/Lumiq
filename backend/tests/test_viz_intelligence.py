"""
tests/test_viz_intelligence.py — Comprehensive unit tests for Visualization Intelligence & Diversity Controller.
"""

import pytest
import pandas as pd
import numpy as np

from services.viz_intelligence import (
    profile_dataframe_for_viz,
    is_additive_metric,
    select_optimal_chart_types,
    generate_deterministic_plotly_spec,
)


def test_profile_dataframe_for_viz():
    """Verify data types and cardinality classifications."""
    df = pd.DataFrame({
        "id": range(100),
        "order_date": pd.date_range("2023-01-01", periods=100, freq="D"),
        "region": ["North", "South", "East", "West"] * 25,
        "product_name": [f"Product_{i}" for i in range(100)],
        "revenue": np.random.uniform(100, 1000, size=100),
        "quantity": np.random.randint(1, 10, size=100),
    })

    profile = profile_dataframe_for_viz(df)
    assert "order_date" in profile["datetime_cols"]
    assert "region" in profile["low_card_cats"]  # 4 unique values -> low card
    assert "revenue" in profile["numeric_cols"]
    assert "quantity" in profile["numeric_cols"]
    assert "id" in profile["id_cols"]


def test_is_additive_metric():
    """Verify additivity detection for pie/donut suitability."""
    # Additive
    assert is_additive_metric("revenue") is True
    assert is_additive_metric("Sales_Total") is True
    assert is_additive_metric("order_count") is True
    assert is_additive_metric("quantity") is True
    assert is_additive_metric("amount", pd.Series([10, 20, 30])) is True

    # Non-additive
    assert is_additive_metric("average_salary") is False
    assert is_additive_metric("profit_margin_pct") is False
    assert is_additive_metric("conversion_rate") is False
    assert is_additive_metric("median_age") is False
    assert is_additive_metric("customer_score") is False
    # Negative values are not additive for pie charts
    assert is_additive_metric("net_income", pd.Series([100, -50, 200])) is False


def test_select_optimal_chart_types_sales_dataset():
    """
    Test rich sales dataset:
    Should select diverse, complementary chart types (Line for trend, Donut for region share, Scatter for correlation, Boxplot/Histogram for spread).
    """
    df = pd.DataFrame({
        "date": pd.date_range("2023-01-01", periods=60, freq="ME"),
        "region": ["North", "South", "East"] * 20,
        "revenue": np.random.uniform(1000, 5000, size=60),
        "marketing_spend": np.random.uniform(200, 1000, size=60),
    })

    recommended = select_optimal_chart_types(df, max_charts=4)
    chart_types = [r["type"] for r in recommended]

    # Must contain complementary chart types
    assert "line" in chart_types
    assert "donut" in chart_types
    assert "scatter" in chart_types
    # Must enforce uniqueness (no duplicate chart types)
    assert len(chart_types) == len(set(chart_types))


def test_select_optimal_chart_types_non_additive():
    """
    Test dataset where categorical metric is non-additive (e.g. Average Salary by Department):
    Should NOT generate a pie chart, and instead choose a Bar chart or Boxplot.
    """
    df = pd.DataFrame({
        "department": ["Engineering", "HR", "Sales", "Marketing"],
        "average_salary": [120000, 75000, 90000, 85000],
    })

    recommended = select_optimal_chart_types(df, max_charts=4)
    chart_types = [r["type"] for r in recommended]

    # Donut with average_salary should not be recommended; should use bar or frequency donut
    donut_charts = [r for r in recommended if r["type"] == "donut" and r.get("y_col") == "average_salary"]
    assert len(donut_charts) == 0


def test_select_optimal_chart_types_minimal_dataset():
    """
    Test minimal dataset with only 2 columns:
    Should NOT artificially force 4 charts when only 1-2 meaningful charts exist.
    """
    df = pd.DataFrame({
        "category": ["A", "B", "C"],
        "count": [10, 20, 30]
    })

    recommended = select_optimal_chart_types(df, max_charts=4)
    # Only 1 or 2 meaningful charts
    assert len(recommended) <= 2
    chart_types = [r["type"] for r in recommended]
    assert len(chart_types) == len(set(chart_types))


def test_generate_deterministic_plotly_spec():
    """Verify deterministic Plotly JSON generation for all chart types."""
    df = pd.DataFrame({
        "date": pd.date_range("2023-01-01", periods=30, freq="D"),
        "region": ["North", "South", "East"] * 10,
        "revenue": np.random.uniform(500, 1500, size=30),
        "profit": np.random.uniform(50, 300, size=30),
    })

    # Donut
    donut_spec = generate_deterministic_plotly_spec(df, {"type": "donut", "title": "Regional Share", "x_col": "region", "y_col": "revenue"})
    assert donut_spec["data"][0]["type"] == "pie"
    assert donut_spec["data"][0]["hole"] == 0.45
    assert donut_spec["layout"]["template"] == "plotly_dark"

    # Line
    line_spec = generate_deterministic_plotly_spec(df, {"type": "line", "title": "Revenue Trend", "x_col": "date", "y_col": "revenue"})
    assert line_spec["data"][0]["type"] == "scatter"
    assert "lines" in line_spec["data"][0]["mode"]
    assert line_spec["layout"]["xaxis"]["tickangle"] == -35

    # Scatter
    scatter_spec = generate_deterministic_plotly_spec(df, {"type": "scatter", "title": "Profit vs Revenue", "x_col": "revenue", "y_col": "profit"})
    assert scatter_spec["data"][0]["type"] == "scatter"
    assert scatter_spec["data"][0]["mode"] == "markers"

    # Histogram
    hist_spec = generate_deterministic_plotly_spec(df, {"type": "histogram", "title": "Revenue Distribution", "x_col": "revenue"})
    assert hist_spec["data"][0]["type"] == "histogram"

    # Boxplot
    box_spec = generate_deterministic_plotly_spec(df, {"type": "boxplot", "title": "Revenue by Region", "x_col": "region", "y_col": "revenue"})
    assert box_spec["data"][0]["type"] == "box"

    # Bar
    bar_spec = generate_deterministic_plotly_spec(df, {"type": "bar", "title": "Revenue by Region", "x_col": "region", "y_col": "revenue"})
    assert bar_spec["data"][0]["type"] == "bar"
