"""Stage 1: Dataset Profiler (Inspect without mutation)."""

from __future__ import annotations

from typing import Any, Dict, List
import pandas as pd
import numpy as np
from .config import CleaningConfig


class DataProfiler:
    """Computes comprehensive column-level and dataset-level profile metrics."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()

    def profile(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Profile dataset without mutating the input DataFrame."""
        if df.empty:
            return {
                "dataset": {
                    "row_count": 0,
                    "column_count": 0,
                    "duplicate_rows": 0,
                    "memory_bytes": 0,
                    "total_missing_cells": 0,
                    "missing_cell_percentage": 0.0,
                },
                "columns": {}
            }

        n_rows = len(df)
        n_cols = len(df.columns)
        exact_dupes = int(df.duplicated().sum())
        memory_bytes = int(df.memory_usage(deep=True).sum())
        total_cells = n_rows * n_cols if n_rows * n_cols > 0 else 1
        total_missing = int(df.isna().sum().sum())
        missing_pct = round((total_missing / total_cells) * 100, 2)

        column_profiles: Dict[str, Dict[str, Any]] = {}

        for col in df.columns:
            series = df[col]
            null_count = int(series.isna().sum())
            null_pct = round((null_count / n_rows) * 100, 2)
            unique_count = int(series.nunique(dropna=True))
            unique_ratio = round(unique_count / n_rows, 4) if n_rows > 0 else 0.0

            valid_series = series.dropna()
            samples = [str(x) for x in valid_series.head(5).tolist()]

            col_prof: Dict[str, Any] = {
                "name": col,
                "dtype": str(series.dtype),
                "null_count": null_count,
                "null_percentage": null_pct,
                "unique_count": unique_count,
                "unique_ratio": unique_ratio,
                "samples": samples,
            }

            # Numeric metrics
            if pd.api.types.is_numeric_dtype(series):
                numeric_valid = pd.to_numeric(valid_series, errors="coerce").dropna()
                if not numeric_valid.empty:
                    col_prof.update({
                        "is_numeric": True,
                        "min": float(numeric_valid.min()),
                        "max": float(numeric_valid.max()),
                        "mean": float(numeric_valid.mean()),
                        "median": float(numeric_valid.median()),
                        "std": float(numeric_valid.std()) if len(numeric_valid) > 1 else 0.0,
                        "skew": float(numeric_valid.skew()) if len(numeric_valid) > 2 else 0.0,
                    })
                else:
                    col_prof["is_numeric"] = True
            else:
                col_prof["is_numeric"] = False

            # Frequency of top-10 values
            if not valid_series.empty:
                val_counts = valid_series.value_counts().head(10)
                col_prof["top_values"] = [
                    {"value": str(k), "count": int(v), "percentage": round((int(v) / n_rows) * 100, 2)}
                    for k, v in val_counts.items()
                ]
            else:
                col_prof["top_values"] = []

            column_profiles[col] = col_prof

        return {
            "dataset": {
                "row_count": n_rows,
                "column_count": n_cols,
                "duplicate_rows": exact_dupes,
                "memory_bytes": memory_bytes,
                "total_missing_cells": total_missing,
                "missing_cell_percentage": missing_pct,
            },
            "columns": column_profiles
        }


def profile_dataset(df: pd.DataFrame, config: CleaningConfig | None = None) -> Dict[str, Any]:
    """Pure functional helper for Stage 1 profiling."""
    profiler = DataProfiler(config=config)
    return profiler.profile(df)
