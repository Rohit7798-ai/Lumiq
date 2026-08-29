"""Stage 2: Type Inference & Conversion (Semantic type detection + ≥90% threshold)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple
import pandas as pd
import numpy as np
from dateutil import parser as date_parser

from .config import CleaningConfig
from .rules import ChangeRecord, ReviewItem


class TypeInferenceEngine:
    """Detects and commits semantic column types with safety thresholds."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.type_inference

    def process(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem], Dict[str, str]]:
        """
        Infer semantic types and convert columns if parse success >= threshold.
        Returns: (transformed_df, change_records, review_items, detected_types_map)
        """
        if not self.cfg.enabled or df.empty:
            return df.copy(), [], [], {col: str(df[col].dtype) for col in df.columns}

        out_df = df.copy()
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        detected_types: Dict[str, str] = {}

        for col in out_df.columns:
            # Check for per-column override
            override = self.config.column_overrides.get(col)
            if override and override.semantic_type:
                target_type = override.semantic_type.lower()
                success, converted_s, col_changes, col_reviews = self._apply_forced_type(
                    out_df[col], col, target_type
                )
                if success:
                    out_df[col] = converted_s
                    changes.extend(col_changes)
                    reviews.extend(col_reviews)
                    detected_types[col] = target_type
                    continue

            # Auto inference
            s = out_df[col]
            valid_mask = s.notna() & (s.astype(str).str.strip().str.lower().isin(["", "nan", "none", "null", "n/a"]) == False)
            valid_count = int(valid_mask.sum())

            if valid_count == 0:
                detected_types[col] = "empty"
                continue

            # If already typed properly
            if pd.api.types.is_numeric_dtype(s):
                detected_types[col] = "numeric"
                continue
            if pd.api.types.is_datetime64_any_dtype(s):
                detected_types[col] = "datetime"
                continue
            if pd.api.types.is_bool_dtype(s):
                detected_types[col] = "boolean"
                continue

            # Check if column is clearly phone/email/id semantic type
            col_l = col.lower()
            if "email" in col_l:
                detected_types[col] = "email"
                continue
            if "phone" in col_l or "mobile" in col_l or "fax" in col_l:
                detected_types[col] = "phone"
                continue
            if col_l.endswith("_id") or col_l == "id" or "zip" in col_l or "postal" in col_l:
                detected_types[col] = "text"
                continue

            # 1. Test Boolean
            bool_success, bool_s, bool_parsed = self._try_boolean(s, valid_mask, valid_count)
            if bool_success:
                out_df[col] = bool_s
                detected_types[col] = "boolean"
                for idx, old_val, new_val in bool_parsed:
                    changes.append(ChangeRecord(
                        stage="type_inference",
                        column=col,
                        row_index=idx,
                        old_value=old_val,
                        new_value=new_val,
                        rule="cast_to_boolean",
                        confidence=1.0
                    ))
                continue

            # 2. Test Numeric (currency, commas, percentages, exponential)
            num_success, num_s, num_parsed, num_failed = self._try_numeric(s, valid_mask, valid_count)
            if num_success:
                out_df[col] = num_s
                detected_types[col] = "numeric"
                for idx, old_val, new_val in num_parsed:
                    changes.append(ChangeRecord(
                        stage="type_inference",
                        column=col,
                        row_index=idx,
                        old_value=old_val,
                        new_value=new_val,
                        rule="parse_numeric_strings",
                        confidence=0.98
                    ))
                continue

            # 3. Test Datetime
            dt_success, dt_s, dt_parsed, dt_failed = self._try_datetime(s, valid_mask, valid_count)
            if dt_success:
                out_df[col] = dt_s
                detected_types[col] = "datetime"
                for idx, old_val, new_val in dt_parsed:
                    changes.append(ChangeRecord(
                        stage="type_inference",
                        column=col,
                        row_index=idx,
                        old_value=old_val,
                        new_value=new_val,
                        rule="parse_multiformat_datetime",
                        confidence=0.95
                    ))
                continue

            # 4. Fallback to Text / Categorical
            unique_count = s.dropna().nunique()
            unique_ratio = unique_count / len(s) if len(s) > 0 else 1.0

            # If it had high partial numeric or datetime matching (e.g. 40-89%), escalate to review queue
            if num_failed and (len(num_parsed) / valid_count) >= 0.40:
                reviews.append(ReviewItem(
                    row_id="column_level",
                    column=col,
                    old_value=f"{len(num_parsed)}/{valid_count} valid numeric",
                    suggested_value="convert_to_numeric",
                    reason=f"Column '{col}' is mixed-type ({round(len(num_parsed)/valid_count*100, 1)}% numeric), below {int(self.cfg.parse_success_threshold*100)}% threshold",
                    confidence=round(len(num_parsed) / valid_count, 2)
                ))
            elif dt_failed and (len(dt_parsed) / valid_count) >= 0.40:
                reviews.append(ReviewItem(
                    row_id="column_level",
                    column=col,
                    old_value=f"{len(dt_parsed)}/{valid_count} valid datetime",
                    suggested_value="convert_to_datetime",
                    reason=f"Column '{col}' is mixed-type ({round(len(dt_parsed)/valid_count*100, 1)}% datetime), below {int(self.cfg.parse_success_threshold*100)}% threshold",
                    confidence=round(len(dt_parsed) / valid_count, 2)
                ))

            if unique_ratio <= self.cfg.categorical_max_unique_ratio or unique_count <= self.cfg.categorical_max_cardinality:
                detected_types[col] = "categorical"
            else:
                detected_types[col] = "text"

        return out_df, changes, reviews, detected_types

    def _try_boolean(
        self, s: pd.Series, valid_mask: pd.Series, valid_count: int
    ) -> Tuple[bool, pd.Series, List[Tuple[Any, Any, Any]]]:
        if valid_count == 0:
            return False, s, []

        true_vals = self.cfg.boolean_true_values
        false_vals = self.cfg.boolean_false_values
        
        parsed_records: List[Tuple[Any, Any, Any]] = []
        new_series = pd.Series(index=s.index, dtype="object")
        success_count = 0

        for idx, val in s[valid_mask].items():
            str_val = str(val).strip().lower()
            if str_val in true_vals:
                new_series[idx] = True
                success_count += 1
                if val is not True:
                    parsed_records.append((idx, val, True))
            elif str_val in false_vals:
                new_series[idx] = False
                success_count += 1
                if val is not False:
                    parsed_records.append((idx, val, False))
            else:
                new_series[idx] = val

        if success_count / valid_count >= self.cfg.parse_success_threshold:
            # Commit boolean type nullable
            bool_out = pd.Series(index=s.index, dtype="boolean")
            for idx in s.index:
                if pd.isna(new_series[idx]):
                    bool_out[idx] = pd.NA
                elif new_series[idx] is True or new_series[idx] is False:
                    bool_out[idx] = new_series[idx]
                else:
                    bool_out[idx] = pd.NA
            return True, bool_out, parsed_records

        return False, s, []

    def _try_numeric(
        self, s: pd.Series, valid_mask: pd.Series, valid_count: int
    ) -> Tuple[bool, pd.Series, List[Tuple[Any, Any, Any]], List[Tuple[Any, Any]]]:
        clean_pattern = re.compile(r"[\$,€,£,₹,¥,%,\s]")
        parsed_records: List[Tuple[Any, Any, Any]] = []
        failed_records: List[Tuple[Any, Any]] = []
        new_series = pd.Series(index=s.index, dtype=float)

        for idx, val in s[valid_mask].items():
            str_val = str(val).strip()
            # Remove symbols
            cleaned = clean_pattern.sub("", str_val)
            # Handle parenthesis negative numbers: (500) -> -500
            if cleaned.startswith("(") and cleaned.endswith(")"):
                cleaned = "-" + cleaned[1:-1]
            try:
                num = float(cleaned)
                new_series[idx] = num
                if str(val) != str(num):
                    parsed_records.append((idx, val, num))
            except (ValueError, TypeError):
                new_series[idx] = np.nan
                failed_records.append((idx, val))

        success_ratio = len(parsed_records) / valid_count if valid_count > 0 else 0.0
        # If successfully parsed matches count of valid items
        if len(parsed_records) + (valid_count - len(parsed_records) - len(failed_records)) >= valid_count * self.cfg.parse_success_threshold:
            return True, new_series, parsed_records, failed_records

        return False, s, parsed_records, failed_records

    def _try_datetime(
        self, s: pd.Series, valid_mask: pd.Series, valid_count: int
    ) -> Tuple[bool, pd.Series, List[Tuple[Any, Any, Any]], List[Tuple[Any, Any]]]:
        parsed_records: List[Tuple[Any, Any, Any]] = []
        failed_records: List[Tuple[Any, Any]] = []
        new_series = pd.Series(index=s.index, dtype="datetime64[ns]")

        for idx, val in s[valid_mask].items():
            str_val = str(val).strip()
            # Skip short pure numbers like "123" that shouldn't be parsed as dates
            if str_val.isdigit() and len(str_val) < 8:
                failed_records.append((idx, val))
                continue
            try:
                dt = date_parser.parse(str_val)
                new_series[idx] = dt
                parsed_records.append((idx, val, dt.isoformat()))
            except Exception:
                failed_records.append((idx, val))

        if len(parsed_records) / valid_count >= self.cfg.parse_success_threshold:
            return True, new_series, parsed_records, failed_records

        return False, s, parsed_records, failed_records

    def _apply_forced_type(
        self, s: pd.Series, col: str, target_type: str
    ) -> Tuple[bool, pd.Series, List[ChangeRecord], List[ReviewItem]]:
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        if target_type == "numeric":
            clean_pattern = re.compile(r"[\$,€,£,₹,¥,%,\s]")
            new_s = pd.Series(index=s.index, dtype=float)
            for idx, val in s.items():
                if pd.isna(val):
                    new_s[idx] = np.nan
                    continue
                try:
                    num = float(clean_pattern.sub("", str(val)))
                    new_s[idx] = num
                    changes.append(ChangeRecord(
                        stage="type_inference",
                        column=col,
                        row_index=idx,
                        old_value=val,
                        new_value=num,
                        rule="forced_numeric_cast",
                        confidence=1.0
                    ))
                except Exception:
                    new_s[idx] = np.nan
                    reviews.append(ReviewItem(
                        row_id=idx,
                        column=col,
                        old_value=val,
                        suggested_value=np.nan,
                        reason="Forced numeric cast failed",
                        confidence=0.5
                    ))
            return True, new_s, changes, reviews
        return False, s, changes, reviews


def infer_and_convert_types(
    df: pd.DataFrame, config: CleaningConfig | None = None
) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem], Dict[str, str]]:
    """Pure functional helper for Stage 2."""
    engine = TypeInferenceEngine(config=config)
    return engine.process(df)
