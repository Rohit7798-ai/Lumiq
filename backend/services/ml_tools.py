"""
services/ml_tools.py — A comprehensive library of pre-built, tested ML/analysis functions.

These tools are deterministic and run on pandas DataFrames.
LLMs select tools and parameters to execute. Direct code execution is avoided.
"""

import logging
import time
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger("julius.ml_tools")

# ═══════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════


def _validate_columns(df: pd.DataFrame, columns: list[str]) -> tuple[bool, str | None]:
    """Verify all requested columns exist in the DataFrame."""
    for col in columns:
        if col not in df.columns:
            return False, f"Column '{col}' does not exist in the dataset."
    return True, None


def _clean_numeric_series(df: pd.DataFrame, col: str) -> pd.Series:
    """Coerce column to numeric, dropping NaNs."""
    return pd.to_numeric(df[col], errors="coerce").dropna()


def _safe_json_numeric(val: Any) -> Any:
    """Sanitize float values for JSON compliance (no NaN, Inf)."""
    if val is None:
        return None
    if isinstance(val, (float, np.floating)):
        if np.isnan(val) or np.isinf(val):
            return None
        return float(val)
    if isinstance(val, (int, np.integer)):
        return int(val)
    return val


# ═══════════════════════════════════════════════════════════════════════
# TOOL 1: descriptive_stats
# ═══════════════════════════════════════════════════════════════════════


def descriptive_stats(df: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    """
    Computes summary statistics for numeric columns.

    Example Input: columns=["Score", "Strike Rate"]
    """
    start_time = time.perf_counter()

    # 1. Validation
    is_valid, err = _validate_columns(df, columns)
    if not is_valid:
        return {"status": "error", "tool": "descriptive_stats", "error": err}

    if df.empty:
        return {
            "status": "success",
            "tool": "descriptive_stats",
            "data": {},
            "chart_ready": {},
            "message": "DataFrame is empty.",
        }

    stats_data = {}
    chart_traces = []

    for col in columns:
        s = _clean_numeric_series(df, col)
        if s.empty:
            stats_data[col] = {
                "count": 0,
                "mean": None,
                "std": None,
                "min": None,
                "25%": None,
                "50%": None,
                "75%": None,
                "max": None,
            }
            continue

        desc = s.describe()
        stats_data[col] = {
            "count": int(desc["count"]),
            "mean": _safe_json_numeric(desc["mean"]),
            "std": _safe_json_numeric(desc["std"]),
            "min": _safe_json_numeric(desc["min"]),
            "25%": _safe_json_numeric(desc["25%"]),
            "50%": _safe_json_numeric(desc["50%"]),
            "75%": _safe_json_numeric(desc["75%"]),
            "max": _safe_json_numeric(desc["max"]),
        }

        # Limit trace size to 1000 rows
        chart_vals = s.tolist()[:1000]
        chart_traces.append(
            {"type": "histogram", "name": col, "x": chart_vals, "opacity": 0.75}
        )

    chart_ready = {
        "type": "histogram",
        "data": chart_traces,
        "layout": {
            "title": {"text": "Distribution of Numeric Columns"},
            "barmode": "overlay",
            "xaxis": {"title": "Value"},
            "yaxis": {"title": "Frequency"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"descriptive_stats executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "descriptive_stats",
        "data": stats_data,
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 2: correlation_matrix
# ═══════════════════════════════════════════════════════════════════════


def correlation_matrix(df: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    """
    Computes the Pearson correlation matrix for the specified columns.
    """
    start_time = time.perf_counter()

    # Validation
    is_valid, err = _validate_columns(df, columns)
    if not is_valid:
        return {"status": "error", "tool": "correlation_matrix", "error": err}

    if len(columns) < 2:
        return {
            "status": "error",
            "tool": "correlation_matrix",
            "error": "Correlation matrix requires at least 2 columns.",
        }

    cleaned_df = pd.DataFrame()
    for col in columns:
        cleaned_df[col] = pd.to_numeric(df[col], errors="coerce")

    # Calculate matrix
    try:
        corr_df = cleaned_df.corr(method="pearson")
        matrix = corr_df.values.tolist()
    except Exception as e:
        logger.warning(f"Pandas corr failed: {e}. Falling back to pure numpy.")
        # Numpy fallback
        try:
            arrs = []
            for col in columns:
                s = cleaned_df[col].fillna(
                    cleaned_df[col].mean() if not cleaned_df[col].isnull().all() else 0
                )
                arrs.append(s.values)
            np_corr = np.corrcoef(arrs)
            matrix = np_corr.tolist()
        except Exception as ex:
            return {
                "status": "error",
                "tool": "correlation_matrix",
                "error": f"Correlation calculation failed: {ex}",
            }

    # Sanitize for JSON
    sanitized_matrix = [[_safe_json_numeric(val) for val in row] for row in matrix]

    chart_ready = {
        "type": "heatmap",
        "data": [
            {
                "type": "heatmap",
                "z": sanitized_matrix,
                "x": columns,
                "y": columns,
                "colorscale": "RdBu",
                "zmin": -1.0,
                "zmax": 1.0,
            }
        ],
        "layout": {
            "title": {"text": "Correlation Heatmap"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"correlation_matrix executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "correlation_matrix",
        "data": {"columns": columns, "matrix": sanitized_matrix},
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 3: time_series_forecast
# ═══════════════════════════════════════════════════════════════════════


def time_series_forecast(
    df: pd.DataFrame,
    date_col: str,
    value_col: str,
    periods: int = 6,
    method: str = "auto",
) -> dict[str, Any]:
    """
    Forecasts future values using statsmodels ExponentialSmoothing or simple moving average/linear fallbacks.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [date_col, value_col])
    if not is_valid:
        return {"status": "error", "tool": "time_series_forecast", "error": err}

    periods = max(1, min(100, periods))  # bound forecasting periods

    # Clean data: drop nulls in date and values
    ts_df = df[[date_col, value_col]].copy()
    ts_df[value_col] = pd.to_numeric(ts_df[value_col], errors="coerce")
    ts_df = ts_df.dropna().sort_values(by=date_col)

    if len(ts_df) < 5:
        return {
            "status": "error",
            "tool": "time_series_forecast",
            "error": "Insufficient data points for forecasting (minimum 5 required).",
        }

    # Convert dates to string/datetime
    ts_df[date_col] = pd.to_datetime(ts_df[date_col], errors="coerce")
    ts_df = ts_df.dropna()

    if len(ts_df) < 5:
        return {
            "status": "error",
            "tool": "time_series_forecast",
            "error": "Could not parse date column.",
        }

    historical_y = ts_df[value_col].tolist()
    historical_x = ts_df[date_col].tolist()

    # We return the last 20 points of historical data
    hist_len = min(20, len(ts_df))
    hist_x_slice = historical_x[-hist_len:]
    hist_y_slice = historical_y[-hist_len:]

    forecast_y = []
    forecast_x = []

    # Project dates forward by calculating median diff
    time_diffs = pd.Series(historical_x).diff().dropna()
    if not time_diffs.empty:
        median_diff = time_diffs.median()
    else:
        median_diff = pd.Timedelta(days=1)

    last_date = historical_x[-1]
    for i in range(1, periods + 1):
        forecast_x.append(last_date + (median_diff * i))

    forecast_method_used = ""

    # Exponential Smoothing Attempt
    if method in ("auto", "ets"):
        try:
            from statsmodels.tsa.api import ExponentialSmoothing

            # We must set seasonal periods if enough data exists
            model = ExponentialSmoothing(
                np.array(historical_y), trend="add", seasonal=None
            )
            fit = model.fit(disp=False)
            pred = fit.forecast(periods)
            forecast_y = [float(v) for v in pred]
            forecast_method_used = "ExponentialSmoothing (ETS)"
        except Exception as e:
            logger.warning(
                f"ETS forecasting failed: {e}. Trying simple moving average."
            )

    # Simple Moving Average Fallback
    if not forecast_y and method in ("auto", "sma", "ets"):
        try:
            # Let's use last 3 periods average as the basis
            window_size = min(5, len(historical_y))
            avg_val = np.mean(historical_y[-window_size:])
            forecast_y = [float(avg_val)] * periods
            forecast_method_used = "Simple Moving Average"
        except Exception as e:
            logger.warning(f"SMA forecasting failed: {e}. Trying linear projection.")

    # Linear Trend Projection Fallback
    if not forecast_y:
        try:
            x_idx = np.arange(len(historical_y))
            slope, intercept = np.polyfit(x_idx, historical_y, 1)
            for i in range(periods):
                val = slope * (len(historical_y) + i) + intercept
                forecast_y.append(float(val))
            forecast_method_used = "Linear Trend Projection"
        except Exception:
            # Absolute fallback
            return {
                "status": "error",
                "tool": "time_series_forecast",
                "error": "insufficient_libraries",
                "message": f"Forecasting failed. Calculate manually using moving averages of {value_col} over {date_col}.",
            }

    # Prepare JSON structures
    hist_x_str = [dt.strftime("%Y-%m-%d") for dt in hist_x_slice]
    forecast_x_str = [dt.strftime("%Y-%m-%d") for dt in forecast_x]

    chart_ready = {
        "type": "line",
        "data": [
            {
                "type": "scatter",
                "mode": "lines+markers",
                "name": "Historical",
                "x": hist_x_str,
                "y": hist_y_slice,
                "line": {"color": "#6366f1"},
            },
            {
                "type": "scatter",
                "mode": "lines+markers",
                "name": "Forecast",
                "x": forecast_x_str,
                "y": forecast_y,
                "line": {"color": "#f59e0b", "dash": "dash"},
            },
        ],
        "layout": {
            "title": {"text": f"Forecast for {value_col} ({forecast_method_used})"},
            "xaxis": {"title": date_col},
            "yaxis": {"title": value_col},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"time_series_forecast executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "time_series_forecast",
        "data": {
            "method": forecast_method_used,
            "historical_dates": hist_x_str,
            "historical_values": hist_y_slice,
            "forecast_dates": forecast_x_str,
            "forecast_values": forecast_y,
            "periods": periods,
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 4: kmeans_clustering
# ═══════════════════════════════════════════════════════════════════════


def kmeans_clustering(
    df: pd.DataFrame, columns: list[str], n_clusters: int = 3
) -> dict[str, Any]:
    """
    Segments the dataset into distinct clusters using k-means.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, columns)
    if not is_valid:
        return {"status": "error", "tool": "kmeans_clustering", "error": err}

    # Cap n_clusters at min(5, len(df)//10)
    limit_clusters = max(2, min(5, len(df) // 10))
    n_clusters = min(n_clusters, limit_clusters)

    # Build clean numeric array
    clean_df = pd.DataFrame()
    for col in columns:
        clean_df[col] = pd.to_numeric(df[col], errors="coerce")
    clean_df = clean_df.dropna()

    if len(clean_df) < n_clusters:
        return {
            "status": "error",
            "tool": "kmeans_clustering",
            "error": "Insufficient rows to form clusters.",
        }

    X = clean_df.values
    labels = []
    centers = []
    method = ""

    # 1. Try sklearn KMeans
    try:
        from sklearn.cluster import KMeans

        kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init="auto")
        kmeans.fit(X)
        labels = [int(l) for l in kmeans.labels_]
        centers = [[float(val) for val in center] for center in kmeans.cluster_centers_]
        method = "scikit-learn"
    except Exception as e:
        logger.warning(
            f"sklearn KMeans failed or missing: {e}. Running manual numpy k-means."
        )
        # Manual numpy implementation
        try:
            # Centroid initialization (random choice)
            np.random.seed(42)
            indices = np.random.choice(X.shape[0], n_clusters, replace=False)
            curr_centers = X[indices]

            # Loop for refinement
            for _ in range(30):
                # Distances
                dists = np.linalg.norm(X[:, np.newaxis] - curr_centers, axis=2)
                curr_labels = np.argmin(dists, axis=1)

                # New centers
                new_centers = []
                for k in range(n_clusters):
                    points_in_cluster = X[curr_labels == k]
                    if len(points_in_cluster) > 0:
                        new_centers.append(points_in_cluster.mean(axis=0))
                    else:
                        new_centers.append(curr_centers[k])
                curr_centers = np.array(new_centers)

            labels = [int(l) for l in curr_labels]
            centers = [[float(val) for val in center] for center in curr_centers]
            method = "pure_numpy"
        except Exception as ex:
            return {
                "status": "error",
                "tool": "kmeans_clustering",
                "error": f"Manual K-Means implementation failed: {ex}",
            }

    # Calculate sizes
    sizes = {}
    for label in labels:
        sizes[label] = sizes.get(label, 0) + 1

    # Cap details output size for plotly chart
    chart_x = clean_df[columns[0]].tolist()[:1000]
    chart_y = (
        clean_df[columns[1]].tolist()[:1000] if len(columns) > 1 else [0] * len(chart_x)
    )
    chart_labels = labels[:1000]

    chart_ready = {
        "type": "scatter",
        "data": [
            {
                "type": "scatter",
                "mode": "markers",
                "x": chart_x,
                "y": chart_y,
                "marker": {"color": chart_labels, "colorscale": "Rainbow", "size": 8},
            }
        ],
        "layout": {
            "title": {"text": f"K-Means Clustering ({n_clusters} Clusters)"},
            "xaxis": {"title": columns[0]},
            "yaxis": {"title": columns[1] if len(columns) > 1 else "Value"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"kmeans_clustering executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "kmeans_clustering",
        "data": {
            "method": method,
            "cluster_sizes": sizes,
            "centers": centers,
            "labels": labels[:1000],  # Cap list length returned
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 5: linear_regression
# ═══════════════════════════════════════════════════════════════════════


def linear_regression(df: pd.DataFrame, x_col: str, y_col: str) -> dict[str, Any]:
    """
    Finds the linear relationship between x_col and y_col.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [x_col, y_col])
    if not is_valid:
        return {"status": "error", "tool": "linear_regression", "error": err}

    # Clean inputs
    reg_df = df[[x_col, y_col]].copy()
    reg_df[x_col] = pd.to_numeric(reg_df[x_col], errors="coerce")
    reg_df[y_col] = pd.to_numeric(reg_df[y_col], errors="coerce")
    reg_df = reg_df.dropna()

    n_points = len(reg_df)
    if n_points < 3:
        return {
            "status": "error",
            "tool": "linear_regression",
            "error": "Insufficient data points for linear regression (minimum 3 required).",
        }

    x = reg_df[x_col].values
    y = reg_df[y_col].values

    slope = 0.0
    intercept = 0.0
    r_squared = 0.0
    p_value = None
    significant = False
    method = ""

    # Try scipy.stats.linregress
    try:
        from scipy.stats import linregress

        res = linregress(x, y)
        slope = float(res.slope)
        intercept = float(res.intercept)
        r_squared = float(res.rvalue**2)
        p_value = float(res.pvalue)
        significant = bool(p_value < 0.05)
        method = "scipy"
    except Exception as e:
        logger.warning(f"scipy linregress failed: {e}. Using pure numpy polyfit.")
        # Pure numpy fallback
        try:
            poly = np.polyfit(x, y, 1)
            slope = float(poly[0])
            intercept = float(poly[1])
            y_pred = slope * x + intercept
            y_mean = np.mean(y)
            ssr = np.sum((y - y_pred) ** 2)
            sst = np.sum((y - y_mean) ** 2)
            r_squared = float(1.0 - (ssr / sst) if sst != 0 else 0)
            method = "numpy"
        except Exception as ex:
            return {
                "status": "error",
                "tool": "linear_regression",
                "error": f"Regression calculations failed: {ex}",
            }

    equation = f"y = {slope:.4f} * x + {intercept:.4f}"

    # Cap scatter points
    chart_x = x.tolist()[:1000]
    chart_y = y.tolist()[:1000]

    # Generate line points
    x_min, x_max = min(chart_x), max(chart_x)
    line_x = [x_min, x_max]
    line_y = [slope * x_min + intercept, slope * x_max + intercept]

    chart_ready = {
        "type": "scatter",
        "data": [
            {
                "type": "scatter",
                "mode": "markers",
                "name": "Data points",
                "x": chart_x,
                "y": chart_y,
                "marker": {"color": "#6366f1", "size": 6},
            },
            {
                "type": "scatter",
                "mode": "lines",
                "name": "Regression Line",
                "x": line_x,
                "y": line_y,
                "line": {"color": "#ef4444", "width": 2.5},
            },
        ],
        "layout": {
            "title": {
                "text": f"Linear Regression: {y_col} vs {x_col} (R² = {r_squared:.4f})"
            },
            "xaxis": {"title": x_col},
            "yaxis": {"title": y_col},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"linear_regression executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "linear_regression",
        "data": {
            "method": method,
            "equation": equation,
            "slope": slope,
            "intercept": intercept,
            "r_squared": r_squared,
            "p_value": p_value,
            "significant": significant,
            "n_points": n_points,
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 6: outlier_detection_iqr
# ═══════════════════════════════════════════════════════════════════════


def outlier_detection_iqr(df: pd.DataFrame, column: str) -> dict[str, Any]:
    """
    Identifies outliers in a numeric column using the Interquartile Range (IQR) method.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [column])
    if not is_valid:
        return {"status": "error", "tool": "outlier_detection_iqr", "error": err}

    s = _clean_numeric_series(df, column)
    if s.empty:
        return {
            "status": "error",
            "tool": "outlier_detection_iqr",
            "error": f"Column '{column}' contains no numeric data.",
        }

    q1 = s.quantile(0.25)
    q3 = s.quantile(0.75)
    iqr = q3 - q1
    lower_bound = q1 - 1.5 * iqr
    upper_bound = q3 + 1.5 * iqr

    outliers = s[(s < lower_bound) | (s > upper_bound)]
    outlier_count = len(outliers)
    outlier_pct = float(outlier_count / len(s) * 100) if len(s) > 0 else 0.0

    # Top 10 outliers
    top_10 = outliers.head(10).tolist()

    chart_ready = {
        "type": "boxplot",
        "data": [
            {
                "type": "box",
                "name": column,
                "y": s.tolist()[:1000],
                "boxpoints": "outliers",
                "marker": {"color": "#8b5cf6"},
            }
        ],
        "layout": {
            "title": {"text": f"Outlier Boxplot: {column}"},
            "yaxis": {"title": "Values"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"outlier_detection_iqr executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "outlier_detection_iqr",
        "data": {
            "bounds": {
                "lower": _safe_json_numeric(lower_bound),
                "upper": _safe_json_numeric(upper_bound),
            },
            "outlier_count": outlier_count,
            "outlier_pct": outlier_pct,
            "top_outliers": top_10,
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 7: groupby_aggregation
# ═══════════════════════════════════════════════════════════════════════


def groupby_aggregation(
    df: pd.DataFrame, group_col: str, agg_col: str, agg_func: str = "sum"
) -> dict[str, Any]:
    """
    Summarizes a numeric column grouped by a categorical column.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [group_col, agg_col])
    if not is_valid:
        return {"status": "error", "tool": "groupby_aggregation", "error": err}

    temp_df = df[[group_col, agg_col]].copy()
    temp_df[agg_col] = pd.to_numeric(temp_df[agg_col], errors="coerce")

    if agg_func not in ("sum", "mean", "count", "min", "max", "std"):
        agg_func = "sum"

    try:
        grouped = temp_df.groupby(group_col)[agg_col].agg(agg_func).reset_index()
        grouped = grouped.sort_values(by=agg_col, ascending=False).dropna()
        # Cap output at 1000 rows
        grouped = grouped.head(1000)
    except Exception as e:
        return {
            "status": "error",
            "tool": "groupby_aggregation",
            "error": f"Aggregation failed: {e}",
        }

    keys = grouped[group_col].astype(str).tolist()
    values = [_safe_json_numeric(v) for v in grouped[agg_col].tolist()]

    chart_ready = {
        "type": "bar",
        "data": [
            {
                "type": "bar",
                "x": keys[:20],  # show top 20 in chart
                "y": values[:20],
                "marker": {"color": "#06b6d4"},
            }
        ],
        "layout": {
            "title": {"text": f"{agg_col} ({agg_func}) by {group_col}"},
            "xaxis": {"title": group_col},
            "yaxis": {"title": f"{agg_func.capitalize()} of {agg_col}"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"groupby_aggregation executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "groupby_aggregation",
        "data": {
            "group_col": group_col,
            "agg_col": agg_col,
            "agg_func": agg_func,
            "groups": keys,
            "values": values,
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 8: trend_analysis
# ═══════════════════════════════════════════════════════════════════════


def trend_analysis(df: pd.DataFrame, date_col: str, value_col: str) -> dict[str, Any]:
    """
    Analyzes temporal trends in a numerical value.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [date_col, value_col])
    if not is_valid:
        return {"status": "error", "tool": "trend_analysis", "error": err}

    temp_df = df[[date_col, value_col]].copy()
    temp_df[value_col] = pd.to_numeric(temp_df[value_col], errors="coerce")
    temp_df[date_col] = pd.to_datetime(temp_df[date_col], errors="coerce")
    temp_df = temp_df.dropna().sort_values(by=date_col)

    if len(temp_df) < 5:
        return {
            "status": "error",
            "tool": "trend_analysis",
            "error": "Insufficient points for trend analysis (minimum 5).",
        }

    # Convert dates to ordinal values for fitting line
    x_dates = temp_df[date_col].tolist()
    y_vals = temp_df[value_col].tolist()

    x_ordinals = np.array([dt.toordinal() for dt in x_dates])
    y_arr = np.array(y_vals)

    try:
        slope, intercept = np.polyfit(x_ordinals, y_arr, 1)
        y_pred = slope * x_ordinals + intercept
        y_mean = np.mean(y_arr)
        ssr = np.sum((y_arr - y_pred) ** 2)
        sst = np.sum((y_arr - y_mean) ** 2)
        r_squared = float(1.0 - (ssr / sst) if sst != 0 else 0)
    except Exception as e:
        return {
            "status": "error",
            "tool": "trend_analysis",
            "error": f"Trend fit failed: {e}",
        }

    # Determine direction
    # Use standard deviation to gauge flat trend
    y_std = y_arr.std()
    total_change = slope * (x_ordinals[-1] - x_ordinals[0])

    if abs(total_change) < 0.05 * y_std or slope == 0:
        direction = "flat"
    elif slope > 0:
        direction = "increasing"
    else:
        direction = "decreasing"

    # Seasonal Strength estimation (using statsmodels if available, else simple check)
    seasonal_strength = None
    try:
        from statsmodels.tsa.seasonal import seasonal_decompose

        # Infer frequency
        inferred_freq = pd.infer_freq(temp_df[date_col])
        if inferred_freq:
            decomp = seasonal_decompose(
                y_vals, model="additive", period=min(12, len(y_vals) // 2)
            )
            # seasonal strength = var(trend+residual) / var(trend+seasonal+residual)
            detrended = y_arr - decomp.trend
            resid_var = np.nanvar(decomp.resid)
            seas_var = np.nanvar(decomp.seasonal)
            if resid_var + seas_var > 0:
                seasonal_strength = float(seas_var / (resid_var + seas_var))
    except Exception:
        pass  # Optional library

    chart_ready = {
        "type": "area",
        "data": [
            {
                "type": "scatter",
                "mode": "lines",
                "fill": "tozeroy",
                "name": "Value",
                "x": [dt.strftime("%Y-%m-%d") for dt in x_dates][:1000],
                "y": y_vals[:1000],
                "line": {"color": "#14b8a6"},
            },
            {
                "type": "scatter",
                "mode": "lines",
                "name": "Trendline",
                "x": [dt.strftime("%Y-%m-%d") for dt in x_dates][:1000],
                "y": y_pred.tolist()[:1000],
                "line": {"color": "#f59e0b", "dash": "dash"},
            },
        ],
        "layout": {
            "title": {"text": f"Trend Analysis: {value_col} over time ({direction})"},
            "xaxis": {"title": date_col},
            "yaxis": {"title": value_col},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"trend_analysis executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "trend_analysis",
        "data": {
            "trend_direction": direction,
            "slope": _safe_json_numeric(slope),
            "intercept": _safe_json_numeric(intercept),
            "r_squared": _safe_json_numeric(r_squared),
            "seasonal_strength": _safe_json_numeric(seasonal_strength),
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 9: top_n_analysis
# ═══════════════════════════════════════════════════════════════════════


def top_n_analysis(
    df: pd.DataFrame, column: str, n: int = 10, by: str = "frequency"
) -> dict[str, Any]:
    """
    Ranks items in a column by frequency or magnitude.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [column])
    if not is_valid:
        return {"status": "error", "tool": "top_n_analysis", "error": err}

    n = max(1, min(100, n))

    if by == "value":
        # Sum numeric values grouped by categorical values (fallback if not numeric)
        # We need a numeric column to sum. If no numeric column is specified, we look for one.
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        if not numeric_cols:
            by = "frequency"
        else:
            val_col = numeric_cols[0]  # use first numeric column
            # Group by
            grouped = df.groupby(column)[val_col].sum().reset_index()
            grouped = grouped.sort_values(by=val_col, ascending=False).dropna()
            items = grouped[column].astype(str).tolist()[:n]
            values = [_safe_json_numeric(v) for v in grouped[val_col].tolist()[:n]]
            metric_label = f"Total {val_col}"

    if by == "frequency":
        counts = df[column].value_counts()
        items = counts.index.astype(str).tolist()[:n]
        values = [int(v) for v in counts.values][:n]
        metric_label = "Frequency"

    chart_ready = {
        "type": "bar",
        "data": [
            {
                "type": "bar",
                "orientation": "h",
                "x": values[::-1],  # reverse order for horizontal chart
                "y": items[::-1],
                "marker": {"color": "#f59e0b"},
            }
        ],
        "layout": {
            "title": {"text": f"Top {n} {column} by {by}"},
            "xaxis": {"title": metric_label},
            "yaxis": {"title": column},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"top_n_analysis executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "top_n_analysis",
        "data": {"column": column, "by": by, "items": items, "values": values},
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# TOOL 10: distribution_analysis
# ═══════════════════════════════════════════════════════════════════════


def distribution_analysis(df: pd.DataFrame, column: str) -> dict[str, Any]:
    """
    Computes distribution traits including skewness, kurtosis, and normality tests.
    """
    start_time = time.perf_counter()

    is_valid, err = _validate_columns(df, [column])
    if not is_valid:
        return {"status": "error", "tool": "distribution_analysis", "error": err}

    s = _clean_numeric_series(df, column)
    if s.empty:
        return {
            "status": "error",
            "tool": "distribution_analysis",
            "error": f"Column '{column}' contains no numeric data.",
        }

    skewness = float(s.skew())
    kurtosis = float(s.kurtosis())

    # Normality test
    norm_p = None
    norm_stat = None
    try:
        from scipy.stats import normaltest

        stat, p = normaltest(s.values)
        norm_p = float(p)
        norm_stat = float(stat)
    except Exception:
        pass  # scipy might not be present

    # Histogram calculation
    hist_vals, bin_edges = np.histogram(s.values, bins="auto")
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2

    chart_ready = {
        "type": "histogram",
        "data": [
            {
                "type": "histogram",
                "x": s.tolist()[:1000],
                "marker": {"color": "#ec4899"},
            }
        ],
        "layout": {
            "title": {"text": f"Distribution analysis: {column}"},
            "xaxis": {"title": column},
            "yaxis": {"title": "Frequency"},
            "template": "plotly_dark",
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
        },
    }

    elapsed = time.perf_counter() - start_time
    logger.info(f"distribution_analysis executed in {elapsed:.4f}s")

    return {
        "status": "success",
        "tool": "distribution_analysis",
        "data": {
            "skewness": _safe_json_numeric(skewness),
            "kurtosis": _safe_json_numeric(kurtosis),
            "normality_test": {
                "p_value": _safe_json_numeric(norm_p),
                "statistic": _safe_json_numeric(norm_stat),
                "is_normal": bool(norm_p > 0.05) if norm_p is not None else None,
            },
            "hist_bins": [float(b) for b in bin_centers],
            "hist_counts": [int(c) for c in hist_vals],
        },
        "chart_ready": chart_ready,
        "execution_time_sec": elapsed,
    }


# ═══════════════════════════════════════════════════════════════════════
# MASTER REGISTRY AND EXECUTOR
# ═══════════════════════════════════════════════════════════════════════

TOOL_REGISTRY = {
    "descriptive_stats": descriptive_stats,
    "correlation_matrix": correlation_matrix,
    "time_series_forecast": time_series_forecast,
    "kmeans_clustering": kmeans_clustering,
    "linear_regression": linear_regression,
    "outlier_detection_iqr": outlier_detection_iqr,
    "groupby_aggregation": groupby_aggregation,
    "trend_analysis": trend_analysis,
    "top_n_analysis": top_n_analysis,
    "distribution_analysis": distribution_analysis,
}


def execute_ml_tool(
    tool_name: str, df: pd.DataFrame, params: dict[str, Any]
) -> dict[str, Any]:
    """
    Safe executor. ONLY calls registered tools. NEVER executes arbitrary code.
    Steps:
    1. Check tool_name exists in registry
    2. Validate params (required keys present)
    3. Validate columns exist in df
    4. Execute tool with try/except
    5. Return standardized result dict
    """
    if tool_name not in TOOL_REGISTRY:
        return {
            "status": "error",
            "tool": tool_name,
            "error": f"Tool '{tool_name}' not registered in registry.",
        }

    func = TOOL_REGISTRY[tool_name]

    try:
        # Resolve pandas dataframe row count limits
        df_exec = df
        if len(df) > 100000:
            df_exec = df.sample(n=100000, random_state=42)

        result = func(df_exec, **params)
        return result
    except TypeError as te:
        return {
            "status": "error",
            "tool": tool_name,
            "error": f"Parameter mismatch for tool '{tool_name}': {te}",
        }
    except Exception as e:
        return {
            "status": "error",
            "tool": tool_name,
            "error": f"Tool execution failed: {e}",
        }


# ═══════════════════════════════════════════════════════════════════════
# SECTION 4: EMERGENCY FALLBACK PIPELINE
# ═══════════════════════════════════════════════════════════════════════


def emergency_fallback_analysis(df: pd.DataFrame, query: str) -> dict[str, Any]:
    """
    Pure pandas/numpy analysis with ZERO external dependencies.
    Guaranteed to produce SOME output.
    """
    start_time = time.perf_counter()
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = [
        c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])
    ]

    stats_summary = {}
    for col in numeric_cols[:5]:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if not s.empty:
            stats_summary[col] = {
                "mean": float(s.mean()),
                "min": float(s.min()),
                "max": float(s.max()),
            }

    top_cat = {}
    for col in categorical_cols[:3]:
        counts = df[col].value_counts()
        if not counts.empty:
            top_cat[col] = {
                "top_value": str(counts.index[0]),
                "top_count": int(counts.values[0]),
            }

    # Simple Trend: first half mean vs second half mean
    simple_trends = {}
    for col in numeric_cols[:3]:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(s) >= 10:
            half = len(s) // 2
            mean_first = s.iloc[:half].mean()
            mean_second = s.iloc[half:].mean()
            diff = mean_second - mean_first
            if abs(diff) < 1e-5:
                direction = "flat"
            elif diff > 0:
                direction = "increasing"
            else:
                direction = "decreasing"
            simple_trends[col] = {
                "direction": direction,
                "first_half_mean": float(mean_first),
                "second_half_mean": float(mean_second),
            }

    # Generate generic insights
    insights = []
    for col, stat in stats_summary.items():
        insights.append(
            {
                "text": f"Metric {col} has an average of {stat['mean']:.2f}, ranging from {stat['min']:.2f} to {stat['max']:.2f}.",
                "category": "general",
                "importance": "medium",
            }
        )

    for col, trend in simple_trends.items():
        insights.append(
            {
                "text": f"Value of {col} is overall {trend['direction']} from first half mean ({trend['first_half_mean']:.1f}) to second half ({trend['second_half_mean']:.1f}).",
                "category": "trend",
                "importance": "high",
            }
        )

    for col, val in top_cat.items():
        insights.append(
            {
                "text": f"Categorical breakdown of {col} shows '{val['top_value']}' as most frequent ({val['top_count']} times).",
                "category": "general",
                "importance": "medium",
            }
        )

    # Basic KPI recommendation
    kpis = []
    for col in numeric_cols[:4]:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if not s.empty:
            kpis.append(
                {
                    "label": f"Average {col}",
                    "value": round(float(s.mean()), 2),
                    "trend": "flat",
                    "format": "number",
                    "sparkline_data": [float(v) for v in s.tail(10).tolist()],
                }
            )

    # Basic charts
    charts = []
    colors = ["#6366f1", "#8b5cf6", "#06b6d4"]
    for i, col in enumerate(numeric_cols[:3]):
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        charts.append(
            {
                "type": "histogram",
                "title": f"Distribution of {col}",
                "x_col": col,
                "plotly_json": {
                    "data": [
                        {
                            "type": "histogram",
                            "x": s.tolist()[:1000],
                            "marker": {"color": colors[i % len(colors)]},
                        }
                    ],
                    "layout": {
                        "template": "plotly_dark",
                        "paper_bgcolor": "rgba(0,0,0,0)",
                        "plot_bgcolor": "rgba(0,0,0,0)",
                    },
                },
            }
        )

    elapsed = time.perf_counter() - start_time

    return {
        "descriptive_stats": stats_summary,
        "insights": insights,
        "kpi_metrics": kpis,
        "recommended_charts": charts,
        "narrative_summary": f"Emergency fallback executed for query '{query}'. Computed descriptive stats, categorical top counts, and half-means trends.",
        "execution_time_sec": elapsed,
    }
