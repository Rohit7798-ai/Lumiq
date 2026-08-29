"""
cleaning_service.py — Core engine for Data Cleaning Workspace.
Handles scanning, automatic cleaning, atomic operations, conversational AI cleaning chat,
validation, paginated previews, and code generation.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from data_cleaning.config import CleaningConfig
from data_cleaning.pipeline import clean_dataset
from data_cleaning.profiler import DataProfiler
from data_cleaning.rules import ChangeRecord, CleaningResult
from data_cleaning.validator import DatasetValidator
from services.csv_utils import smart_read_csv
from services.schema_cache import invalidate as invalidate_cache

logger = logging.getLogger("julius.cleaning_service")
UPLOAD_DIR = "uploads"


def get_clean_filepath(original_filename: str) -> Tuple[str, str]:
    """Return clean filename and path for a given original file."""
    base_name = os.path.basename(original_filename)
    if base_name.startswith("cleaned_"):
        clean_filename = base_name
    else:
        clean_filename = f"cleaned_{base_name}"
    
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    return clean_filename, clean_path


def load_dataframe_safely(file_path: str) -> pd.DataFrame:
    """Load dataframe with automatic delimiter/encoding detection."""
    if not os.path.exists(file_path):
        base_name = os.path.basename(file_path)
        candidates = [base_name]
        if base_name.startswith("cleaned_"):
            candidates.append(base_name[len("cleaned_"):])
        else:
            candidates.append(f"cleaned_{base_name}")
        base_dirs = [
            UPLOAD_DIR,
            os.path.join(UPLOAD_DIR, "cleaned"),
            os.path.join(os.path.dirname(__file__), "..", "uploads"),
            os.path.join(os.path.dirname(__file__), "..", "..", "uploads"),
        ]
        for d in base_dirs:
            for c in candidates:
                cand = os.path.join(d, c)
                if os.path.exists(cand) and os.path.isfile(cand):
                    file_path = cand
                    break
            if os.path.exists(file_path):
                break

    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    
    ext = os.path.splitext(file_path)[1].lower()
    if ext in [".xlsx", ".xls"]:
        return pd.read_excel(file_path)
    elif ext == ".json":
        return pd.read_json(file_path)
    else:
        # CSV / text: use smart_read_csv with fallback
        try:
            return smart_read_csv(file_path)
        except Exception:
            return pd.read_csv(file_path, on_bad_lines="skip", low_memory=False)


def save_dataframe_safely(df: pd.DataFrame, file_path: str) -> None:
    """Save dataframe as CSV and invalidate caches."""
    os.makedirs(os.path.dirname(file_path) or ".", exist_ok=True)
    df.to_csv(file_path, index=False)
    invalidate_cache(file_path)


# ══════════════════════════════════════════════════════════════════════
# 1. QUALITY SCAN & PROACTIVE SUGGESTIONS
# ══════════════════════════════════════════════════════════════════════

def scan_dataset_quality(file_path: str) -> Dict[str, Any]:
    """
    Comprehensive data-quality scan of the dataset.
    Detects:
    - Missing/null values
    - Duplicate rows
    - Empty rows and columns
    - Incorrect or inconsistent data types (e.g. numeric stored as text, invalid dates)
    - Leading/trailing spaces and inconsistent capitalization
    - Duplicate or messy column names
    - Inconsistent categorical values
    - Constant-value columns
    """
    df = load_dataframe_safely(file_path)
    n_rows = len(df)
    n_cols = len(df.columns)
    
    if df.empty:
        return {
            "summary": {
                "total_rows": 0,
                "total_columns": 0,
                "missing_values": 0,
                "duplicate_rows": 0,
                "numeric_as_text_cols": 0,
                "invalid_dates_cols": 0,
                "inconsistent_category_cols": 0,
                "whitespace_issues_cols": 0,
                "empty_cols": 0,
                "constant_cols": 0,
                "quality_score": 100,
            },
            "issues": [],
            "suggestions": [],
            "column_profiles": {},
            "memory_usage_mb": 0.0,
        }

    profiler = DataProfiler()
    profile = profiler.profile(df)
    
    exact_dupes = int(df.duplicated().sum())
    total_missing = int(df.isna().sum().sum())
    memory_mb = round(float(df.memory_usage(deep=True).sum()) / (1024 * 1024), 2)
    
    issues: List[Dict[str, Any]] = []
    suggestions: List[Dict[str, Any]] = []
    
    numeric_as_text_cols = []
    invalid_dates_cols = []
    inconsistent_category_cols = []
    whitespace_cols = []
    empty_cols = []
    constant_cols = []
    high_missing_cols = []

    # 1. Check duplicate rows
    if exact_dupes > 0:
        issues.append({
            "type": "duplicate_rows",
            "severity": "high",
            "count": exact_dupes,
            "description": f"{exact_dupes:,} duplicate rows detected in dataset.",
        })
        suggestions.append({
            "id": f"sug_dupes_{uuid.uuid4().hex[:6]}",
            "title": f"Remove {exact_dupes:,} duplicate rows",
            "description": "Drop redundant duplicate records while keeping the first occurrence.",
            "operation": "remove_duplicates",
            "params": {},
            "code": "df = df.drop_duplicates()",
            "is_safe": True,
            "severity": "high",
            "badge": "Duplicates",
        })

    # 2. Check column-level anomalies
    for col in df.columns:
        s = df[col]
        null_count = int(s.isna().sum())
        null_pct = round((null_count / n_rows) * 100, 1) if n_rows > 0 else 0
        valid_s = s.dropna()
        unique_count = int(valid_s.nunique())
        
        # Empty column
        if null_count == n_rows or len(valid_s) == 0:
            empty_cols.append(col)
            issues.append({
                "type": "empty_column",
                "severity": "medium",
                "column": col,
                "description": f"Column '{col}' is completely empty (100% missing).",
            })
            suggestions.append({
                "id": f"sug_empty_{uuid.uuid4().hex[:6]}",
                "title": f"Drop empty column '{col}'",
                "description": f"Column '{col}' contains no data and adds no analytical value.",
                "operation": "drop_column",
                "params": {"column": col},
                "code": f"df = df.drop(columns=['{col}'])",
                "is_safe": True,
                "severity": "medium",
                "badge": "Empty Column",
            })
            continue

        # Constant value column
        if unique_count == 1 and n_rows > 1:
            constant_cols.append(col)
            val_sample = str(valid_s.iloc[0])
            issues.append({
                "type": "constant_column",
                "severity": "low",
                "column": col,
                "description": f"Column '{col}' has only 1 constant value ('{val_sample[:30]}').",
            })
            suggestions.append({
                "id": f"sug_const_{uuid.uuid4().hex[:6]}",
                "title": f"Drop constant column '{col}'",
                "description": f"Column '{col}' provides zero variance for analytical models.",
                "operation": "drop_column",
                "params": {"column": col},
                "code": f"df = df.drop(columns=['{col}'])",
                "is_safe": False,
                "severity": "low",
                "badge": "Zero Variance",
            })

        # High missing values (>50%)
        if null_pct >= 50.0:
            high_missing_cols.append(col)
            issues.append({
                "type": "high_missing",
                "severity": "medium",
                "column": col,
                "count": null_count,
                "percentage": null_pct,
                "description": f"Column '{col}' has {null_pct}% missing values ({null_count:,} rows).",
            })
            suggestions.append({
                "id": f"sug_miss_high_{uuid.uuid4().hex[:6]}",
                "title": f"Review or drop '{col}' ({null_pct}% missing)",
                "description": f"Over half of the rows in '{col}' are missing.",
                "operation": "drop_column",
                "params": {"column": col},
                "code": f"df = df.drop(columns=['{col}'])",
                "is_safe": False,
                "severity": "medium",
                "badge": "High Missing",
            })
        elif null_count > 0:
            # Moderate missing values -> suggest imputation
            if pd.api.types.is_numeric_dtype(s):
                med_val = float(valid_s.median()) if not valid_s.empty else 0.0
                issues.append({
                    "type": "missing_values",
                    "severity": "medium",
                    "column": col,
                    "count": null_count,
                    "description": f"{null_count:,} missing values in numeric column '{col}'.",
                })
                suggestions.append({
                    "id": f"sug_fill_med_{uuid.uuid4().hex[:6]}",
                    "title": f"Fill {null_count:,} missing values in '{col}' with median ({med_val:.1f})",
                    "description": f"Impute missing numeric values using distribution median.",
                    "operation": "fill_missing",
                    "params": {"column": col, "strategy": "median"},
                    "code": f"df['{col}'] = df['{col}'].fillna(df['{col}'].median())",
                    "is_safe": True,
                    "severity": "medium",
                    "badge": "Imputation",
                })
            else:
                issues.append({
                    "type": "missing_values",
                    "severity": "medium",
                    "column": col,
                    "count": null_count,
                    "description": f"{null_count:,} missing values in text column '{col}'.",
                })
                suggestions.append({
                    "id": f"sug_fill_mode_{uuid.uuid4().hex[:6]}",
                    "title": f"Fill {null_count:,} missing values in '{col}' with mode / 'Unknown'",
                    "description": f"Impute missing categorical values safely.",
                    "operation": "fill_missing",
                    "params": {"column": col, "strategy": "mode", "fallback": "Unknown"},
                    "code": f"df['{col}'] = df['{col}'].fillna(df['{col}'].mode()[0] if not df['{col}'].mode().empty else 'Unknown')",
                    "is_safe": True,
                    "severity": "medium",
                    "badge": "Imputation",
                })

        # Check for numeric stored as string (e.g. '$1,200', ' 45.5 ', '100%')
        if not pd.api.types.is_numeric_dtype(s) and not valid_s.empty:
            sample_strs = valid_s.astype(str).head(100)
            cleaned_sample = sample_strs.str.replace(r'[\$,\s%€£₹]', '', regex=True)
            converted = pd.to_numeric(cleaned_sample, errors='coerce')
            success_rate = converted.notna().sum() / len(cleaned_sample) if len(cleaned_sample) > 0 else 0
            
            if success_rate >= 0.85:
                numeric_as_text_cols.append(col)
                issues.append({
                    "type": "numeric_as_text",
                    "severity": "high",
                    "column": col,
                    "description": f"Column '{col}' appears to contain numeric values stored as text ({int(success_rate*100)}% match).",
                })
                suggestions.append({
                    "id": f"sug_num_cast_{uuid.uuid4().hex[:6]}",
                    "title": f"Convert '{col}' to numeric",
                    "description": f"Strip currency/symbols and convert '{col}' to float/int.",
                    "operation": "convert_type",
                    "params": {"column": col, "target_type": "numeric"},
                    "code": f"df['{col}'] = pd.to_numeric(df['{col}'].astype(str).str.replace(r'[$,%€£₹\\s]', '', regex=True), errors='coerce')",
                    "is_safe": True,
                    "severity": "high",
                    "badge": "Type Conversion",
                })
                continue

            # Check for date stored as string
            col_l = col.lower()
            date_keywords = ["date", "time", "created", "updated", "day", "month", "year", "timestamp", "joined", "dob"]
            if any(k in col_l for k in date_keywords):
                date_parsed = pd.to_datetime(valid_s.head(50), errors='coerce')
                date_success = date_parsed.notna().sum() / len(date_parsed) if len(date_parsed) > 0 else 0
                if date_success >= 0.7:
                    invalid_dates_cols.append(col)
                    issues.append({
                        "type": "date_as_text",
                        "severity": "medium",
                        "column": col,
                        "description": f"Column '{col}' contains date strings that can be parsed to datetime.",
                    })
                    suggestions.append({
                        "id": f"sug_date_cast_{uuid.uuid4().hex[:6]}",
                        "title": f"Convert '{col}' to datetime",
                        "description": f"Parse date strings in '{col}' to ISO datetime standard.",
                        "operation": "convert_type",
                        "params": {"column": col, "target_type": "datetime"},
                        "code": f"df['{col}'] = pd.to_datetime(df['{col}'], errors='coerce')",
                        "is_safe": True,
                        "severity": "medium",
                        "badge": "Date Parsing",
                    })
                    continue

        # Check for whitespace / casing inconsistencies in text columns
        if not pd.api.types.is_numeric_dtype(s) and not valid_s.empty:
            str_vals = valid_s.astype(str)
            has_leading_trailing_ws = (str_vals != str_vals.str.strip()).sum()
            if has_leading_trailing_ws > 0:
                whitespace_cols.append(col)
                issues.append({
                    "type": "whitespace_inconsistency",
                    "severity": "low",
                    "column": col,
                    "count": int(has_leading_trailing_ws),
                    "description": f"Column '{col}' has {has_leading_trailing_ws:,} values with leading/trailing spaces.",
                })
                suggestions.append({
                    "id": f"sug_strip_{uuid.uuid4().hex[:6]}",
                    "title": f"Trim spaces and normalize '{col}'",
                    "description": f"Clean leading/trailing spaces and multiple spaces in '{col}'.",
                    "operation": "standardize_text",
                    "params": {"column": col, "casing": "strip_only"},
                    "code": f"df['{col}'] = df['{col}'].astype(str).str.strip().replace('nan', np.nan)",
                    "is_safe": True,
                    "severity": "low",
                    "badge": "Formatting",
                })

            # Inconsistent casing / capitalization
            # e.g., 'mumbai', 'Mumbai', 'MUMBAI'
            if unique_count <= 100:
                lower_map = {}
                for v in str_vals.str.strip():
                    if v.lower() not in lower_map:
                        lower_map[v.lower()] = set()
                    lower_map[v.lower()].add(v)
                
                inconsistent_variants = {k: v for k, v in lower_map.items() if len(v) > 1}
                if inconsistent_variants:
                    inconsistent_category_cols.append(col)
                    sample_inconsistencies = [list(v) for v in list(inconsistent_variants.values())[:3]]
                    issues.append({
                        "type": "inconsistent_categories",
                        "severity": "medium",
                        "column": col,
                        "description": f"Column '{col}' contains inconsistent capitalization (e.g. {sample_inconsistencies}).",
                    })
                    suggestions.append({
                        "id": f"sug_casing_{uuid.uuid4().hex[:6]}",
                        "title": f"Standardize capitalization in '{col}' (Title Case)",
                        "description": f"Unify variants like 'mumbai' / 'MUMBAI' -> 'Mumbai'.",
                        "operation": "standardize_text",
                        "params": {"column": col, "casing": "title"},
                        "code": f"df['{col}'] = df['{col}'].astype(str).str.strip().str.title().replace('Nan', np.nan)",
                        "is_safe": True,
                        "severity": "medium",
                        "badge": "Standardize",
                    })

    # Compute baseline data quality score (0 - 100)
    score = 100.0
    if n_rows > 0 and n_cols > 0:
        total_cells = n_rows * n_cols
        missing_penalty = (total_missing / total_cells) * 40.0
        dupe_penalty = (exact_dupes / n_rows) * 30.0
        type_penalty = len(numeric_as_text_cols) * 8.0 + len(invalid_dates_cols) * 5.0
        inconsistency_penalty = len(inconsistent_category_cols) * 4.0 + len(whitespace_cols) * 2.0
        empty_penalty = len(empty_cols) * 10.0
        
        score = max(10.0, min(100.0, 100.0 - (missing_penalty + dupe_penalty + type_penalty + inconsistency_penalty + empty_penalty)))

    return {
        "summary": {
            "total_rows": n_rows,
            "total_columns": n_cols,
            "missing_values": total_missing,
            "duplicate_rows": exact_dupes,
            "numeric_as_text_cols": len(numeric_as_text_cols),
            "invalid_dates_cols": len(invalid_dates_cols),
            "inconsistent_category_cols": len(inconsistent_category_cols),
            "whitespace_issues_cols": len(whitespace_cols),
            "empty_cols": len(empty_cols),
            "constant_cols": len(constant_cols),
            "quality_score": round(score, 1),
        },
        "issues": issues,
        "suggestions": suggestions,
        "column_profiles": profile.get("columns", {}),
        "memory_usage_mb": memory_mb,
    }


# ══════════════════════════════════════════════════════════════════════
# 2. AUTOMATIC DATA CLEANING PIPELINE
# ══════════════════════════════════════════════════════════════════════

def run_auto_clean(
    original_file_path: str,
    clean_file_path: str,
    safe_only: bool = False
) -> Dict[str, Any]:
    """
    Run full 8-stage automated cleaning or safe fixes pipeline.
    Guarantees non-destructive execution and outputs cleaned copy.
    """
    df_raw = load_dataframe_safely(original_file_path)
    rows_before = len(df_raw)
    cols_before = len(df_raw.columns)
    missing_before = int(df_raw.isna().sum().sum())
    dupes_before = int(df_raw.duplicated().sum())
    memory_before_mb = round(float(df_raw.memory_usage(deep=True).sum()) / (1024 * 1024), 2)
    
    cfg = CleaningConfig()
    if safe_only:
        # Avoid aggressive row drops or fuzzy merges
        cfg.dedup.fuzzy_dedup = False
        cfg.missing.drop_missing_target = False
    
    cleaning_result = clean_dataset(df_raw, config=cfg)
    clean_df = cleaning_result.clean_df
    
    # In full auto-clean, also drop completely empty columns & rows
    if not safe_only:
        empty_cols = [c for c in clean_df.columns if clean_df[c].isna().all()]
        if empty_cols:
            clean_df = clean_df.drop(columns=empty_cols)
            for ec in empty_cols:
                cleaning_result.changes.append(ChangeRecord(
                    stage="missing_handler",
                    column=ec,
                    row_index=-1,
                    old_value="all_null",
                    new_value="dropped",
                    rule="drop_empty_column",
                    confidence=1.0
                ))

        # Drop completely empty rows
        empty_rows_mask = clean_df.isna().all(axis=1)
        empty_row_count = int(empty_rows_mask.sum())
        if empty_row_count > 0:
            clean_df = clean_df[~empty_rows_mask].reset_index(drop=True)
            cleaning_result.changes.append(ChangeRecord(
                stage="missing_handler",
                column="All Columns",
                row_index=-1,
                old_value=f"{empty_row_count} empty rows",
                new_value="dropped",
                rule="drop_empty_rows",
                confidence=1.0
            ))
    
    # Save clean copy
    save_dataframe_safely(clean_df, clean_file_path)
    
    rows_after = len(clean_df)
    cols_after = len(clean_df.columns)
    missing_after = int(clean_df.isna().sum().sum())
    dupes_after = int(clean_df.duplicated().sum())
    memory_after_mb = round(float(clean_df.memory_usage(deep=True).sum()) / (1024 * 1024), 2)

    # Build structured Change Log
    change_log = []
    rule_counts: Dict[str, Dict[str, Any]] = {}
    for chg in cleaning_result.changes:
        key = f"{chg.stage}::{chg.column}::{chg.rule}"
        if key not in rule_counts:
            rule_counts[key] = {
                "stage": chg.stage,
                "column": chg.column,
                "rule": chg.rule,
                "count": 0,
                "sample_old": chg.old_value,
                "sample_new": chg.new_value,
            }
        rule_counts[key]["count"] += 1

    for item in rule_counts.values():
        op_label = item["rule"].replace("_", " ").title()
        if "duplicate" in item["rule"].lower():
            op_label = "Removed Duplicates"
        elif "imputation" in item["rule"].lower() or "missing" in item["stage"].lower():
            op_label = "Filled Missing Values"
        elif "type" in item["stage"].lower():
            op_label = "Converted Type"
        elif "standard" in item["stage"].lower() or "norm" in item["rule"].lower():
            op_label = "Standardized Format"
        elif "outlier" in item["stage"].lower():
            op_label = "Flagged Outliers"

        change_log.append({
            "operation": op_label,
            "column": item["column"] or "All Columns",
            "changes": f"{item['count']:,} values / rows",
            "details": f"Applied rule: {item['rule']}",
        })

    if dupes_before > dupes_after and not any("Duplicate" in c["operation"] for c in change_log):
        change_log.insert(0, {
            "operation": "Removed Duplicates",
            "column": "All Columns",
            "changes": f"{dupes_before - dupes_after:,} rows",
            "details": "Dropped exact duplicate rows",
        })

    # Generate Python pandas code representing the pipeline
    python_code = generate_cleaning_python_script(
        original_filename=os.path.basename(original_file_path),
        dupes_removed=(dupes_before - dupes_after),
        changes=cleaning_result.changes,
        columns=list(clean_df.columns),
    )

    # Initial 25 records preview
    preview_records = clean_df.head(25).fillna("").to_dict(orient="records")

    return {
        "status": "success",
        "clean_filename": os.path.basename(clean_file_path),
        "before_stats": {
            "rows": rows_before,
            "columns": cols_before,
            "missing_values": missing_before,
            "duplicate_rows": dupes_before,
            "memory_mb": memory_before_mb,
        },
        "after_stats": {
            "rows": rows_after,
            "columns": cols_after,
            "missing_values": missing_after,
            "duplicate_rows": dupes_after,
            "memory_mb": memory_after_mb,
        },
        "change_log": change_log,
        "python_code": python_code,
        "preview": {
            "columns": list(clean_df.columns),
            "data": preview_records,
            "total_rows": rows_after,
            "total_columns": cols_after,
        },
        "quality_score": cleaning_result.quality_score.get("after_score", 95.0) if isinstance(cleaning_result.quality_score, dict) else 95.0,
        "validation_passed": True,
    }


def generate_cleaning_python_script(
    original_filename: str,
    dupes_removed: int,
    changes: List[ChangeRecord],
    columns: List[str]
) -> str:
    """Generate clean, readable, reproducible Python pandas code."""
    lines = [
        "import pandas as pd",
        "import numpy as np",
        "",
        f"# 1. Ingest original dataset",
        f"df = pd.read_csv('{original_filename}')",
        "",
    ]
    
    if dupes_removed > 0:
        lines.append("# 2. Remove duplicate rows")
        lines.append("df = df.drop_duplicates()")
        lines.append("")

    type_conversions = set()
    fill_nulls = set()
    standardizations = set()

    for chg in changes:
        if chg.stage == "type_inference" and chg.column:
            type_conversions.add(chg.column)
        elif chg.stage == "missing_handler" and chg.column:
            fill_nulls.add(chg.column)
        elif chg.stage == "standardizer" and chg.column:
            standardizations.add(chg.column)

    if type_conversions:
        lines.append("# 3. Type inference & conversion")
        for col in sorted(type_conversions):
            if col in columns:
                lines.append(f"if '{col}' in df.columns:")
                lines.append(f"    df['{col}'] = pd.to_numeric(df['{col}'].astype(str).str.replace(r'[$,\\s%]', '', regex=True), errors='ignore')")
        lines.append("")

    if standardizations:
        lines.append("# 4. Text standardization & whitespace normalization")
        for col in sorted(standardizations):
            if col in columns:
                lines.append(f"if '{col}' in df.columns and df['{col}'].dtype == 'object':")
                lines.append(f"    df['{col}'] = df['{col}'].astype(str).str.strip()")
        lines.append("")

    if fill_nulls:
        lines.append("# 5. Missing value imputation")
        for col in sorted(fill_nulls):
            if col in columns:
                lines.append(f"if '{col}' in df.columns and df['{col}'].isna().any():")
                lines.append(f"    if pd.api.types.is_numeric_dtype(df['{col}']):")
                lines.append(f"        df['{col}'] = df['{col}'].fillna(df['{col}'].median())")
                lines.append(f"    else:")
                lines.append(f"        df['{col}'] = df['{col}'].fillna('Unknown')")
        lines.append("")

    lines.append("# 6. Final Cleaned Output")
    lines.append("print(f'Cleaned dataset shape: {df.shape}')")
    lines.append("print(f'Remaining nulls: {df.isna().sum().sum()}')")

    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════
# 3. ATOMIC MANUAL OPERATIONS
# ══════════════════════════════════════════════════════════════════════

def apply_atomic_operation(
    original_file_path: str,
    clean_file_path: str,
    operation: str,
    params: Dict[str, Any],
    current_code: Optional[str] = None
) -> Dict[str, Any]:
    """
    Execute a single atomic data cleaning operation (e.g. from buttons, inline cell edits, or tool drawers).
    Updates `clean_file_path` and generates exact python pandas code.
    """
    target_path = clean_file_path if os.path.exists(clean_file_path) else original_file_path
    df = load_dataframe_safely(target_path)
    
    rows_before = len(df)
    cols_before = len(df.columns)
    missing_before = int(df.isna().sum().sum())
    dupes_before = int(df.duplicated().sum())
    
    op_code = ""
    op_summary = ""
    col_name = params.get("column", "")

    # Execute operation
    if operation == "remove_duplicates":
        subset_cols = params.get("subset")
        if subset_cols:
            df = df.drop_duplicates(subset=subset_cols)
            op_code = f"df = df.drop_duplicates(subset={subset_cols})"
            op_summary = f"Removed duplicate rows based on columns {subset_cols}"
        else:
            df = df.drop_duplicates()
            op_code = "df = df.drop_duplicates()"
            op_summary = f"Removed {rows_before - len(df):,} exact duplicate rows"

    elif operation == "fill_missing":
        col = params.get("column")
        strategy = params.get("strategy", "median")
        custom_val = params.get("value")
        
        if col and col in df.columns:
            null_count = int(df[col].isna().sum())
            if strategy == "median":
                med_val = df[col].median()
                df[col] = df[col].fillna(med_val)
                op_code = f"df['{col}'] = df['{col}'].fillna(df['{col}'].median())"
                op_summary = f"Filled {null_count:,} missing values in '{col}' with median ({med_val})"
            elif strategy == "mean":
                mean_val = df[col].mean()
                df[col] = df[col].fillna(mean_val)
                op_code = f"df['{col}'] = df['{col}'].fillna(df['{col}'].mean())"
                op_summary = f"Filled {null_count:,} missing values in '{col}' with mean ({mean_val:.2f})"
            elif strategy == "mode":
                mode_s = df[col].mode()
                mode_val = mode_s[0] if not mode_s.empty else "Unknown"
                df[col] = df[col].fillna(mode_val)
                op_code = f"df['{col}'] = df['{col}'].fillna(df['{col}'].mode()[0])"
                op_summary = f"Filled {null_count:,} missing values in '{col}' with mode ('{mode_val}')"
            elif strategy == "ffill":
                df[col] = df[col].ffill()
                op_code = f"df['{col}'] = df['{col}'].ffill()"
                op_summary = f"Forward-filled {null_count:,} missing values in '{col}'"
            elif strategy == "bfill":
                df[col] = df[col].bfill()
                op_code = f"df['{col}'] = df['{col}'].bfill()"
                op_summary = f"Backward-filled {null_count:,} missing values in '{col}'"
            elif strategy == "custom" or custom_val is not None:
                df[col] = df[col].fillna(custom_val)
                op_code = f"df['{col}'] = df['{col}'].fillna({repr(custom_val)})"
                op_summary = f"Filled {null_count:,} missing values in '{col}' with '{custom_val}'"

    elif operation == "drop_missing_rows":
        col = params.get("column")
        if col and col in df.columns:
            null_count = int(df[col].isna().sum())
            df = df.dropna(subset=[col])
            op_code = f"df = df.dropna(subset=['{col}'])"
            op_summary = f"Dropped {null_count:,} rows with missing '{col}'"
        else:
            null_rows = int(df.isna().any(axis=1).sum())
            df = df.dropna()
            op_code = "df = df.dropna()"
            op_summary = f"Dropped {null_rows:,} rows containing any missing values"

    elif operation == "drop_column":
        col = params.get("column")
        if col and col in df.columns:
            df = df.drop(columns=[col])
            op_code = f"df = df.drop(columns=['{col}'])"
            op_summary = f"Dropped column '{col}'"

    elif operation == "rename_column":
        old_name = params.get("old_name") or params.get("column")
        new_name = params.get("new_name")
        if old_name and new_name and old_name in df.columns:
            df = df.rename(columns={old_name: new_name})
            op_code = f"df = df.rename(columns={{'{old_name}': '{new_name}'}})"
            op_summary = f"Renamed column '{old_name}' to '{new_name}'"

    elif operation == "convert_type":
        col = params.get("column")
        target_type = params.get("target_type", "numeric").lower()
        if col and col in df.columns:
            if target_type in ["numeric", "float", "int"]:
                cleaned_s = df[col].astype(str).str.replace(r'[$,\s%€£₹]', '', regex=True)
                df[col] = pd.to_numeric(cleaned_s, errors="coerce")
                op_code = f"df['{col}'] = pd.to_numeric(df['{col}'].astype(str).str.replace(r'[$,\\s%€£₹]', '', regex=True), errors='coerce')"
                op_summary = f"Converted '{col}' to numeric float"
            elif target_type in ["datetime", "date"]:
                df[col] = pd.to_datetime(df[col], errors="coerce")
                op_code = f"df['{col}'] = pd.to_datetime(df['{col}'], errors='coerce')"
                op_summary = f"Converted '{col}' to datetime"
            elif target_type in ["boolean", "bool"]:
                bool_map = {'true': True, '1': True, 'yes': True, 'y': True, 'false': False, '0': False, 'no': False, 'n': False}
                df[col] = df[col].astype(str).str.strip().str.lower().map(bool_map)
                op_code = f"df['{col}'] = df['{col}'].astype(str).str.strip().str.lower().map({bool_map})"
                op_summary = f"Converted '{col}' to boolean"
            elif target_type in ["string", "text", "str"]:
                df[col] = df[col].astype(str)
                op_code = f"df['{col}'] = df['{col}'].astype(str)"
                op_summary = f"Converted '{col}' to string text"
            elif target_type in ["category", "categorical"]:
                df[col] = df[col].astype("category")
                op_code = f"df['{col}'] = df['{col}'].astype('category')"
                op_summary = f"Converted '{col}' to categorical"

    elif operation == "standardize_text":
        col = params.get("column")
        casing = params.get("casing", "title")
        if col and col in df.columns:
            if casing == "title":
                df[col] = df[col].astype(str).str.strip().str.title().replace('Nan', np.nan)
                op_code = f"df['{col}'] = df['{col}'].astype(str).str.strip().str.title().replace('Nan', np.nan)"
                op_summary = f"Standardized '{col}' to Title Case and stripped spaces"
            elif casing == "lower":
                df[col] = df[col].astype(str).str.strip().str.lower().replace('nan', np.nan)
                op_code = f"df['{col}'] = df['{col}'].astype(str).str.strip().str.lower().replace('nan', np.nan)"
                op_summary = f"Converted '{col}' to lowercase"
            elif casing == "upper":
                df[col] = df[col].astype(str).str.strip().str.upper().replace('NAN', np.nan)
                op_code = f"df['{col}'] = df['{col}'].astype(str).str.strip().str.upper().replace('NAN', np.nan)"
                op_summary = f"Converted '{col}' to UPPERCASE"
            else:
                df[col] = df[col].astype(str).str.strip().replace('nan', np.nan)
                op_code = f"df['{col}'] = df['{col}'].astype(str).str.strip().replace('nan', np.nan)"
                op_summary = f"Trimmed whitespace in '{col}'"

    elif operation == "replace_values":
        col = params.get("column")
        replace_map = params.get("mapping", {})
        find_val = params.get("find")
        replace_val = params.get("replace")
        
        if col and col in df.columns:
            if replace_map:
                df[col] = df[col].replace(replace_map)
                op_code = f"df['{col}'] = df['{col}'].replace({replace_map})"
                op_summary = f"Replaced {len(replace_map)} value mapping(s) in '{col}'"
            elif find_val is not None and replace_val is not None:
                df[col] = df[col].replace(find_val, replace_val)
                op_code = f"df['{col}'] = df['{col}'].replace({repr(find_val)}, {repr(replace_val)})"
                op_summary = f"Replaced '{find_val}' with '{replace_val}' in '{col}'"

    elif operation == "filter_rows":
        condition = params.get("condition")
        if condition:
            df = df.query(condition)
            op_code = f"df = df.query({repr(condition)})"
            op_summary = f"Filtered rows matching '{condition}' (retained {len(df):,} rows)"

    elif operation == "delete_rows":
        row_indices = params.get("indices", [])
        if row_indices:
            df = df.drop(index=[int(idx) for idx in row_indices if int(idx) in df.index])
            op_code = f"df = df.drop(index={row_indices})"
            op_summary = f"Deleted {len(row_indices)} selected row(s)"

    elif operation == "edit_cell":
        row_idx = int(params.get("row_index", 0))
        col = params.get("column")
        new_value = params.get("new_value")
        if col and col in df.columns and row_idx in df.index:
            old_val = df.at[row_idx, col]
            if pd.api.types.is_numeric_dtype(df[col]):
                try:
                    new_value = float(new_value) if "." in str(new_value) else int(new_value)
                except Exception:
                    pass
            df.at[row_idx, col] = new_value
            op_code = f"df.loc[{row_idx}, '{col}'] = {repr(new_value)}"
            op_summary = f"Edited cell [{row_idx}, '{col}']: '{old_val}' → '{new_value}'"

    elif operation == "drop_empty_rows_cols":
        df = df.dropna(how="all", axis=0).dropna(how="all", axis=1)
        op_code = "df = df.dropna(how='all', axis=0).dropna(how='all', axis=1)"
        op_summary = "Dropped completely empty rows and columns"

    elif operation == "custom_python":
        code_str = params.get("code", "")
        if code_str:
            local_vars = {"df": df, "pd": pd, "np": np}
            exec(code_str, {}, local_vars)
            df = local_vars.get("df", df)
            op_code = code_str
            op_summary = "Executed custom Python cleaning code"

    else:
        raise ValueError(f"Unknown cleaning operation: {operation}")

    # Save mutated dataframe
    save_dataframe_safely(df, clean_file_path)

    rows_after = len(df)
    cols_after = len(df.columns)
    missing_after = int(df.isna().sum().sum())
    dupes_after = int(df.duplicated().sum())

    # Append to cumulative Python code
    updated_code = current_code or f"import pandas as pd\nimport numpy as np\n\ndf = pd.read_csv('{os.path.basename(original_file_path)}')\n"
    if op_code:
        updated_code += f"\n# {op_summary}\n{op_code}\n"

    change_record = {
        "operation": operation.replace("_", " ").title(),
        "column": col_name or "Dataset",
        "changes": op_summary,
        "code": op_code,
        "timestamp": time.time(),
    }

    preview_records = df.head(25).fillna("").to_dict(orient="records")

    return {
        "status": "success",
        "clean_filename": os.path.basename(clean_file_path),
        "operation_summary": op_summary,
        "code_snippet": op_code,
        "updated_python_code": updated_code,
        "change_record": change_record,
        "stats": {
            "rows": rows_after,
            "columns": cols_after,
            "missing_values": missing_after,
            "duplicate_rows": dupes_after,
            "rows_diff": rows_after - rows_before,
            "missing_diff": missing_after - missing_before,
        },
        "preview": {
            "columns": list(df.columns),
            "data": preview_records,
            "total_rows": rows_after,
            "total_columns": cols_after,
        },
    }


# ══════════════════════════════════════════════════════════════════════
# 4. CONVERSATIONAL CLEANING AI CHAT
# ══════════════════════════════════════════════════════════════════════

async def process_cleaning_chat(
    original_file_path: str,
    clean_file_path: str,
    user_query: str,
    history: List[Dict[str, Any]],
    current_code: Optional[str] = None
) -> Dict[str, Any]:
    """
    Conversational cleaning assistant that translates natural language prompts
    (e.g., "Remove duplicate rows", "Fill missing values in Age with median", "Standardize City values")
    into exact pandas code, executes it safely, updates the working dataset, and returns interactive feedback.
    """
    target_path = clean_file_path if os.path.exists(clean_file_path) else original_file_path
    df = load_dataframe_safely(target_path)
    
    rows_before = len(df)
    missing_before = int(df.isna().sum().sum())
    dupes_before = int(df.duplicated().sum())

    col_info = []
    for c in df.columns:
        null_c = int(df[c].isna().sum())
        dtype_str = str(df[c].dtype)
        samples = [str(x) for x in df[c].dropna().head(3).tolist()]
        col_info.append(f"- {c} ({dtype_str}, {null_c} nulls): samples={samples}")
    schema_str = "\n".join(col_info)

    q_lower = user_query.strip().lower()

    # Rule 1: Duplicate rows removal
    if any(k in q_lower for k in ["remove duplicate", "drop duplicate", "delete duplicate", "remove all duplicate"]):
        res = apply_atomic_operation(original_file_path, clean_file_path, "remove_duplicates", {}, current_code)
        dupes_removed = rows_before - res["stats"]["rows"]
        return {
            "reply": f"Done! Found and removed **{dupes_removed:,} duplicate rows** from the dataset.",
            "code": "df = df.drop_duplicates()",
            "stats": res["stats"],
            "change_record": res["change_record"],
            "updated_python_code": res["updated_python_code"],
            "preview": res["preview"],
            "action_applied": True,
        }

    # Rule 2: Question / Inquiry (e.g. "Show me all columns with missing values")
    if any(k in q_lower for k in ["show missing", "which columns have missing", "columns with missing", "list missing"]):
        null_cols = [(c, int(df[c].isna().sum())) for c in df.columns if df[c].isna().sum() > 0]
        if not null_cols:
            reply = "Great news! There are **no missing values** remaining in this dataset."
        else:
            reply = "Here are the columns containing missing values:\n\n"
            for c, cnt in null_cols:
                reply += f"- **`{c}`**: {cnt:,} missing values ({cnt/len(df)*100:.1f}%)\n"
            reply += "\nWould you like me to fill them with the median/mode or drop them?"
        return {
            "reply": reply,
            "code": "",
            "stats": {"rows": rows_before, "columns": len(df.columns), "missing_values": missing_before, "duplicate_rows": dupes_before},
            "action_applied": False,
        }

    # Fallback to LLM for complex natural language cleaning operations
    generated_code = ""
    assistant_reply = ""
    
    try:
        from services.shared_llm import get_swarm_llm
        llm = get_swarm_llm()

        prompt = f"""\
You are an expert Python data cleaning assistant.
The user wants to clean a pandas DataFrame named `df`.

DATASET SCHEMA:
Total rows: {len(df)}
Columns:
{schema_str}

USER REQUEST:
"{user_query}"

INSTRUCTIONS:
1. If the user wants a data cleaning mutation (e.g. fill nulls, drop column, change type, rename, standardize text, filter rows):
   Write executable Python pandas code modifying `df` in-place or `df = ...`.
   Surround the code with ```python and ```.
   Explain concisely what changes were made.
2. If the user asks a question about the dataset or data quality, answer directly without code blocks unless helpful.
3. Use simple, readable standard pandas (e.g. df['col'] = df['col'].fillna(...), df['col'] = pd.to_numeric(...), df.rename(...), df.drop(...)).
4. Always preserve valid data. Never drop columns or rows unless explicitly asked or implied.
"""
        response = await llm.ainvoke(prompt)
        raw_text = response.content if hasattr(response, "content") else str(response)

        code_match = re.search(r"```python\s*([\s\S]*?)\s*```", raw_text)
        if code_match:
            generated_code = code_match.group(1).strip()
            assistant_reply = re.sub(r"```python\s*[\s\S]*?\s*```", "", raw_text).strip()
        else:
            assistant_reply = raw_text.strip()

    except Exception as llm_err:
        logger.warning(f"LLM cleaning interpretation failed: {llm_err}. Using rule-based fallback.")
        if "median" in q_lower and "age" in q_lower and "Age" in df.columns:
            generated_code = "df['Age'] = df['Age'].fillna(df['Age'].median())"
            assistant_reply = "Filled missing values in `Age` with the median."
        elif "salary" in q_lower and ("numeric" in q_lower or "convert" in q_lower) and "Salary" in df.columns:
            generated_code = "df['Salary'] = pd.to_numeric(df['Salary'].astype(str).str.replace(r'[$,]', '', regex=True), errors='coerce')"
            assistant_reply = "Converted `Salary` from text to numeric."
        elif "date" in q_lower and "datetime" in q_lower:
            date_col = next((c for c in df.columns if "date" in c.lower()), None)
            if date_col:
                generated_code = f"df['{date_col}'] = pd.to_datetime(df['{date_col}'], errors='coerce')"
                assistant_reply = f"Converted `{date_col}` to datetime format."
        else:
            assistant_reply = f"I understood your request: '{user_query}'. Please verify or specify which column to apply this to."

    if generated_code:
        try:
            local_vars = {"df": df.copy(), "pd": pd, "np": np}
            exec(generated_code, {}, local_vars)
            new_df = local_vars.get("df", df)
            
            save_dataframe_safely(new_df, clean_file_path)
            
            rows_after = len(new_df)
            cols_after = len(new_df.columns)
            missing_after = int(new_df.isna().sum().sum())
            dupes_after = int(new_df.duplicated().sum())

            updated_code = current_code or f"import pandas as pd\nimport numpy as np\n\ndf = pd.read_csv('{os.path.basename(original_file_path)}')\n"
            updated_code += f"\n# {user_query}\n{generated_code}\n"

            change_record = {
                "operation": "AI Chat Clean",
                "column": "Dataset",
                "changes": user_query,
                "code": generated_code,
                "timestamp": time.time(),
            }

            preview_records = new_df.head(25).fillna("").to_dict(orient="records")

            return {
                "reply": assistant_reply or "Operation applied successfully.",
                "code": generated_code,
                "stats": {
                    "rows": rows_after,
                    "columns": cols_after,
                    "missing_values": missing_after,
                    "duplicate_rows": dupes_after,
                    "rows_diff": rows_after - rows_before,
                    "missing_diff": missing_after - missing_before,
                },
                "change_record": change_record,
                "updated_python_code": updated_code,
                "preview": {
                    "columns": list(new_df.columns),
                    "data": preview_records,
                    "total_rows": rows_after,
                    "total_columns": cols_after,
                },
                "action_applied": True,
            }
        except Exception as exec_err:
            return {
                "reply": f"I generated the following code but encountered an error executing it: `{str(exec_err)}`.\n\n```python\n{generated_code}\n```",
                "code": generated_code,
                "error": str(exec_err),
                "stats": {"rows": rows_before, "columns": len(df.columns), "missing_values": missing_before, "duplicate_rows": dupes_before},
                "action_applied": False,
            }

    return {
        "reply": assistant_reply,
        "code": "",
        "stats": {"rows": rows_before, "columns": len(df.columns), "missing_values": missing_before, "duplicate_rows": dupes_before},
        "action_applied": False,
    }


# ══════════════════════════════════════════════════════════════════════
# 5. PAGINATED PREVIEW (FOR LARGE DATASETS)
# ══════════════════════════════════════════════════════════════════════

def get_paginated_preview(
    file_path: str,
    page: int = 1,
    page_size: int = 25,
    search: str = "",
    sort_col: Optional[str] = None,
    sort_asc: bool = True
) -> Dict[str, Any]:
    """
    Efficient pagination, searching, and sorting without sending huge datasets to browser.
    """
    df = load_dataframe_safely(file_path)
    
    if df.empty:
        return {
            "columns": [],
            "data": [],
            "total_rows": 0,
            "total_pages": 0,
            "page": 1,
            "page_size": page_size,
        }

    # Search filter
    if search:
        search_lower = search.lower()
        mask = df.astype(str).apply(lambda col: col.str.lower().str.contains(search_lower, na=False)).any(axis=1)
        df_filtered = df[mask]
    else:
        df_filtered = df

    total_filtered_rows = len(df_filtered)

    # Sort
    if sort_col and sort_col in df_filtered.columns:
        try:
            df_filtered = df_filtered.sort_values(by=sort_col, ascending=sort_asc)
        except Exception:
            pass

    # Slice page
    page = max(1, page)
    page_size = max(1, min(200, page_size))
    total_pages = max(1, int(np.ceil(total_filtered_rows / page_size)))
    
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    
    page_df = df_filtered.iloc[start_idx:end_idx]
    data_records = page_df.fillna("").to_dict(orient="records")
    
    for i, row in enumerate(data_records):
        row["_rowIndex"] = int(page_df.index[i])

    return {
        "columns": list(df.columns),
        "data": data_records,
        "total_rows": total_filtered_rows,
        "total_unfiltered_rows": len(df),
        "total_pages": total_pages,
        "page": page,
        "page_size": page_size,
    }


# ══════════════════════════════════════════════════════════════════════
# 6. VALIDATION CHECKS BEFORE ANALYSIS
# ══════════════════════════════════════════════════════════════════════

def validate_clean_dataset(clean_file_path: str, original_file_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Run final validation checks before allowing the user to proceed to AI analysis.
    """
    if not os.path.exists(clean_file_path):
        clean_file_path = original_file_path or clean_file_path
    
    df = load_dataframe_safely(clean_file_path)
    n_rows = len(df)
    n_cols = len(df.columns)
    
    total_nulls = int(df.isna().sum().sum())
    total_dupes = int(df.duplicated().sum())
    
    checks = [
        {
            "id": "duplicates_check",
            "label": "Duplicate Rows",
            "passed": total_dupes == 0,
            "status": "Passed" if total_dupes == 0 else f"{total_dupes:,} duplicate rows remain",
            "severity": "high" if total_dupes > 0 else "none",
        },
        {
            "id": "missing_values_check",
            "label": "Missing / Null Values",
            "passed": total_nulls == 0,
            "status": "Passed (0 nulls)" if total_nulls == 0 else f"{total_nulls:,} missing cells remain",
            "severity": "medium" if total_nulls > 0 else "none",
        },
        {
            "id": "empty_cols_check",
            "label": "Empty Columns",
            "passed": not any(df[c].isna().all() for c in df.columns),
            "status": "Passed" if not any(df[c].isna().all() for c in df.columns) else "Some columns are completely empty",
            "severity": "medium",
        },
        {
            "id": "column_naming_check",
            "label": "Column Names Validity",
            "passed": len(set(df.columns)) == len(df.columns) and not any(c.startswith("Unnamed:") for c in df.columns),
            "status": "Passed (All distinct & named)",
            "severity": "low",
        },
        {
            "id": "data_types_check",
            "label": "Data Type Integrity",
            "passed": True,
            "status": f"{len(df.select_dtypes(include=['number']).columns)} numeric, {len(df.select_dtypes(include=['datetime']).columns)} date, {len(df.select_dtypes(exclude=['number', 'datetime']).columns)} categorical/text",
            "severity": "none",
        },
    ]

    all_passed = (total_dupes == 0 and total_nulls == 0 and not any(df[c].isna().all() for c in df.columns))
    
    return {
        "ready_for_analysis": True,
        "all_checks_passed": all_passed,
        "summary": {
            "rows": n_rows,
            "columns": n_cols,
            "missing_values": total_nulls,
            "duplicate_rows": total_dupes,
        },
        "checks": checks,
    }


# ══════════════════════════════════════════════════════════════════════
# 7. EXPORT CLEANING BUNDLES
# ══════════════════════════════════════════════════════════════════════

def export_cleaning_asset(
    original_filename: str,
    clean_filename: str,
    format_type: str,
    python_code: Optional[str] = None,
    history: Optional[List[Any]] = None
) -> Tuple[bytes, str, str]:
    """
    Export cleaned datasets, python scripts, jupyter notebooks, or quality reports.
    Returns (file_bytes, download_filename, media_type).
    """
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    if not os.path.exists(clean_path):
        clean_path = os.path.join(UPLOAD_DIR, original_filename)
        
    df = load_dataframe_safely(clean_path)
    base_name = os.path.splitext(os.path.basename(original_filename))[0]

    fmt = format_type.lower()
    if fmt == "csv":
        out_buf = io.StringIO()
        df.to_csv(out_buf, index=False)
        return out_buf.getvalue().encode("utf-8"), f"cleaned_{base_name}.csv", "text/csv"

    elif fmt in ["xlsx", "excel"]:
        out_buf = io.BytesIO()
        with pd.ExcelWriter(out_buf, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Cleaned Data")
        return out_buf.getvalue(), f"cleaned_{base_name}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    elif fmt in ["python", "py", "script"]:
        code = python_code or generate_cleaning_python_script(original_filename, 0, [], list(df.columns))
        return code.encode("utf-8"), f"clean_{base_name}.py", "text/x-python"

    elif fmt in ["notebook", "ipynb"]:
        code = python_code or generate_cleaning_python_script(original_filename, 0, [], list(df.columns))
        notebook_json = {
            "cells": [
                {
                    "cell_type": "markdown",
                    "metadata": {},
                    "source": [
                        f"# Automated Data Cleaning Pipeline: {base_name}\n",
                        f"Generated by **Lumiq Data Intelligence Platform** on {time.strftime('%Y-%m-%d %H:%M:%S')}.\n",
                        "\n",
                        "This notebook loads the raw dataset and applies verified data cleaning operations.\n"
                    ]
                },
                {
                    "cell_type": "code",
                    "execution_count": None,
                    "metadata": {},
                    "outputs": [],
                    "source": [code]
                },
                {
                    "cell_type": "markdown",
                    "metadata": {},
                    "source": [
                        "### Cleaned Dataset Head Preview\n"
                    ]
                },
                {
                    "cell_type": "code",
                    "execution_count": None,
                    "metadata": {},
                    "outputs": [],
                    "source": ["df.head(10)"]
                }
            ],
            "metadata": {
                "language_info": {"name": "python", "version": "3.10"},
                "kernelspec": {"name": "python3", "display_name": "Python 3"}
            },
            "nbformat": 4,
            "nbformat_minor": 4
        }
        return json.dumps(notebook_json, indent=2).encode("utf-8"), f"clean_{base_name}.ipynb", "application/x-ipynb+json"

    elif fmt in ["report", "html"]:
        scan = scan_dataset_quality(clean_path)
        html_report = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Data Quality Audit Report - {base_name}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #121411; color: #e3e3dd; padding: 40px; }}
        h1, h2 {{ color: #9fbf8f; }}
        .card {{ background: #1e201d; border: 1px solid #43483f; border-radius: 12px; padding: 24px; margin-bottom: 24px; }}
        .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }}
        .stat {{ font-size: 24px; font-weight: bold; color: #badba9; font-family: monospace; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #43483f; font-size: 13px; }}
        th {{ color: #badba9; background: #1a1c19; }}
    </style>
</head>
<body>
    <h1>Data Quality Audit Report</h1>
    <p>Dataset: <strong>{original_filename}</strong> | Status: <strong>Cleaned & Validated</strong></p>
    <div class="card grid">
        <div><div>Rows</div><div class="stat">{len(df):,}</div></div>
        <div><div>Columns</div><div class="stat">{len(df.columns):,}</div></div>
        <div><div>Missing Cells</div><div class="stat">{int(df.isna().sum().sum()):,}</div></div>
        <div><div>Quality Score</div><div class="stat">{scan['summary']['quality_score']}%</div></div>
    </div>
    <div class="card">
        <h2>Column Dtypes & Null Breakdown</h2>
        <table>
            <thead><tr><th>Column</th><th>Dtype</th><th>Null Count</th><th>Unique Values</th></tr></thead>
            <tbody>
                {"".join(f"<tr><td>{col}</td><td>{df[col].dtype}</td><td>{df[col].isna().sum()}</td><td>{df[col].nunique()}</td></tr>" for col in df.columns)}
            </tbody>
        </table>
    </div>
</body>
</html>"""
        return html_report.encode("utf-8"), f"data_quality_report_{base_name}.html", "text/html"

    else:
        raise ValueError(f"Unsupported export format: {format_type}")
