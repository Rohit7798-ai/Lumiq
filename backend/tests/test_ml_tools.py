import datetime

import numpy as np
import pandas as pd
import pytest
from services.ml_tools import (
    correlation_matrix,
    descriptive_stats,
    distribution_analysis,
    emergency_fallback_analysis,
    execute_ml_tool,
    groupby_aggregation,
    kmeans_clustering,
    linear_regression,
    outlier_detection_iqr,
    time_series_forecast,
    top_n_analysis,
    trend_analysis,
)


@pytest.fixture
def sample_df():
    # Make a deterministic data frame
    np.random.seed(42)
    rows = 50
    dates = [
        datetime.datetime(2026, 1, 1) + datetime.timedelta(days=i) for i in range(rows)
    ]
    data = {
        "date": [d.strftime("%Y-%m-%d") for d in dates],
        "sales": [float(100 + i * 2.5 + np.random.normal(0, 5)) for i in range(rows)],
        "cost": [float(50 + i * 1.2 + np.random.normal(0, 3)) for i in range(rows)],
        "region": ["North", "South", "East", "West"] * 12 + ["North", "South"],
        "category": ["A", "B"] * 25,
        "score": [float(i % 10) for i in range(rows)],
    }
    return pd.DataFrame(data)


def test_descriptive_stats(sample_df):
    res = descriptive_stats(sample_df, ["sales", "cost"])
    assert res["status"] == "success"
    assert res["tool"] == "descriptive_stats"
    assert "sales" in res["data"]
    assert "mean" in res["data"]["sales"]
    assert res["chart_ready"]["type"] == "histogram"

    # Validation check
    bad_res = descriptive_stats(sample_df, ["non_existent"])
    assert bad_res["status"] == "error"


def test_correlation_matrix(sample_df):
    res = correlation_matrix(sample_df, ["sales", "cost", "score"])
    assert res["status"] == "success"
    assert res["tool"] == "correlation_matrix"
    assert len(res["data"]["matrix"]) == 3
    assert res["chart_ready"]["type"] == "heatmap"

    # Error cases
    bad_res = correlation_matrix(sample_df, ["sales"])  # too few columns
    assert bad_res["status"] == "error"


def test_time_series_forecast(sample_df):
    res = time_series_forecast(sample_df, "date", "sales", periods=6)
    assert res["status"] == "success"
    assert res["tool"] == "time_series_forecast"
    assert len(res["data"]["forecast_values"]) == 6
    assert "historical_values" in res["data"]
    assert res["chart_ready"]["type"] == "line"


def test_kmeans_clustering(sample_df):
    res = kmeans_clustering(sample_df, ["sales", "cost"], n_clusters=3)
    assert res["status"] == "success"
    assert res["tool"] == "kmeans_clustering"
    assert len(res["data"]["cluster_sizes"]) == 3
    assert len(res["data"]["centers"]) == 3
    assert len(res["data"]["labels"]) == 50
    assert res["chart_ready"]["type"] == "scatter"


def test_linear_regression(sample_df):
    res = linear_regression(sample_df, "cost", "sales")
    assert res["status"] == "success"
    assert res["tool"] == "linear_regression"
    assert res["data"]["slope"] > 0
    assert "r_squared" in res["data"]
    assert res["chart_ready"]["type"] == "scatter"


def test_outlier_detection_iqr(sample_df):
    # Add an outlier
    df = sample_df.copy()
    df.loc[0, "sales"] = 1000.0
    res = outlier_detection_iqr(df, "sales")
    assert res["status"] == "success"
    assert res["tool"] == "outlier_detection_iqr"
    assert res["data"]["outlier_count"] >= 1
    assert res["chart_ready"]["type"] == "boxplot"


def test_groupby_aggregation(sample_df):
    res = groupby_aggregation(sample_df, "region", "sales", agg_func="sum")
    assert res["status"] == "success"
    assert res["tool"] == "groupby_aggregation"
    assert len(res["data"]["groups"]) == 4
    assert res["chart_ready"]["type"] == "bar"


def test_trend_analysis(sample_df):
    res = trend_analysis(sample_df, "date", "sales")
    assert res["status"] == "success"
    assert res["tool"] == "trend_analysis"
    assert res["data"]["trend_direction"] == "increasing"
    assert res["chart_ready"]["type"] == "area"


def test_top_n_analysis(sample_df):
    res = top_n_analysis(sample_df, "region", n=3, by="frequency")
    assert res["status"] == "success"
    assert res["tool"] == "top_n_analysis"
    assert len(res["data"]["items"]) == 3
    assert res["chart_ready"]["type"] == "bar"


def test_distribution_analysis(sample_df):
    res = distribution_analysis(sample_df, "sales")
    assert res["status"] == "success"
    assert res["tool"] == "distribution_analysis"
    assert "skewness" in res["data"]
    assert "kurtosis" in res["data"]
    assert res["chart_ready"]["type"] == "histogram"


def test_execute_ml_tool(sample_df):
    res = execute_ml_tool("descriptive_stats", sample_df, {"columns": ["sales"]})
    assert res["status"] == "success"

    # Try invalid tool
    bad_res = execute_ml_tool("non_existent_tool", sample_df, {})
    assert bad_res["status"] == "error"


def test_emergency_fallback_analysis(sample_df):
    res = emergency_fallback_analysis(sample_df, "Show sales trends")
    assert "descriptive_stats" in res
    assert "insights" in res
    assert "kpi_metrics" in res
    assert "recommended_charts" in res
    assert "narrative_summary" in res
