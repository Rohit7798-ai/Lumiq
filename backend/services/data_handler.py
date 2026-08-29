import pandas as pd
from services.code_executor import clean_value
from services.csv_utils import smart_read_csv
from services.schema_cache import (
    get_cached_schema, set_cached_schema,
    get_cached_preview, set_cached_preview,
    get_cached_profile, set_cached_profile
)


def _is_hashable_series(series: pd.Series) -> bool:
    """Check if the series contains only hashable elements (no lists/dicts)."""
    try:
        series.dropna().head(50).unique()
        return True
    except (TypeError, ValueError):
        return False


def _safe_nunique(series: pd.Series, dropna: bool = True) -> int:
    """Safely calculate nunique, handling unhashable types like lists/dicts."""
    if _is_hashable_series(series):
        try:
            return int(series.nunique(dropna=dropna))
        except (TypeError, ValueError):
            pass
    try:
        return int(series.astype(str).nunique(dropna=dropna))
    except Exception:
        return 0


def get_dataset_preview(file_path: str) -> dict:
    """Read the first few rows of the CSV to show a preview.

    Results are cached by (file_path, mtime) so repeated calls for the same
    unchanged file do not re-read from disk.
    """
    cached = get_cached_preview(file_path)
    if cached is not None:
        return cached

    try:
        # Only load what we need for the preview — never the whole file.
        df = smart_read_csv(file_path, nrows=200)
        preview_data = df.head(5).fillna("").to_dict(orient="records")
        columns = df.columns.tolist()

        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        categorical_cols = df.select_dtypes(exclude=['number']).columns.tolist()

        # Fast total-row count: binary line scan (same approach as get_dataset_schema).
        # ponytail: O(n) over bytes, not rows — good enough for 100 MB files.
        try:
            with open(file_path, "rb") as f:
                total_rows = sum(1 for _ in f) - 1  # subtract header
            total_rows = max(total_rows, len(df))
        except Exception:
            total_rows = len(df)

        result = {
            "columns": columns,
            "data": preview_data,
            "summary": {
                "total_rows": total_rows,
                "total_columns": len(columns),
                "numeric_cols_count": len(numeric_cols),
                "categorical_cols_count": len(categorical_cols),
            }
        }
        result = clean_value(result)
        set_cached_preview(file_path, result)
        return result
    except Exception as e:
        return {"error": str(e)}


def get_dataset_schema(file_path: str) -> str:
    """
    Return a rich schema description to help the LLM write correct code.
    Includes: column names, dtypes, null %, unique count, and sample values.

    Results are cached by (file_path, mtime) so repeated calls for the same
    unchanged file return instantly without re-reading the CSV.
    """
    cached = get_cached_schema(file_path)
    if cached is not None:
        return cached

    try:
        # Load a larger sample for better statistics
        df_sample = smart_read_csv(file_path, nrows=200)

        # Get accurate total row count (fast line-count minus header)
        try:
            with open(file_path, "rb") as f:
                total_rows = sum(1 for _ in f) - 1  # subtract header
            total_rows = max(total_rows, len(df_sample))
        except Exception:
            total_rows = len(df_sample)

        schema_info = []
        for col in df_sample.columns:
            dtype = str(df_sample[col].dtype)
            null_pct = round(df_sample[col].isna().sum() / max(len(df_sample), 1) * 100, 1)
            n_unique = _safe_nunique(df_sample[col], dropna=True)
            samples = df_sample[col].dropna().head(3).tolist()
            sample_str = ", ".join(repr(s) for s in samples) if samples else "—"
            schema_info.append(
                f"  - {col!r}: dtype={dtype}, nulls={null_pct}%, "
                f"unique={n_unique}, samples=[{sample_str}]"
            )
        header = f"DataFrame `df` — {total_rows} rows, {len(df_sample.columns)} columns:\n"
        schema = header + "\n".join(schema_info)
        set_cached_schema(file_path, schema)
        return schema
    except Exception as e:
        return f"Error reading schema: {e}"


def _profile_dataset_for_llm(file_path: str) -> str:
    """
    Profile the dataset to extract column list, dtypes, and up to 5 unique values
    for categorical columns to prevent filter hallucinations.
    Cached by (file_path, mtime).
    """
    cached = get_cached_profile(file_path)
    if cached is not None:
        return cached

    try:
        # ponytail: 500 rows is enough to profile dtypes and sample categoricals.
        df = smart_read_csv(file_path, nrows=500)
        columns = df.columns.tolist()
        dtypes = df.dtypes
        
        lines = []
        lines.append("DATASET COLUMNS, DTYPES, AND CATEGORICAL VALUES:")
        for col in columns:
            col_dtype = dtypes[col]
            # Categorical columns have object/category or non-numeric types
            if col_dtype == object or col_dtype.name == 'category' or not pd.api.types.is_numeric_dtype(col_dtype):
                try:
                    # Get up to 5 unique non-null values
                    unique_vals = df[col].dropna().unique().tolist()[:5]
                except Exception:
                    unique_vals = []
                val_str = f" | Up to 5 unique values (for exact filtering): {unique_vals}"
            else:
                val_str = ""
            lines.append(f"  - Column: '{col}' | Dtype: {col_dtype}{val_str}")
        result = "\n".join(lines)
        set_cached_profile(file_path, result)
        return result
    except Exception as e:
        return f"Error profiling dataset: {str(e)}"

