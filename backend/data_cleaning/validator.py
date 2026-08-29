"""Stage 7: Validator (Post-cleaning assertions & reconciliation)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import numpy as np

from .config import CleaningConfig
from .rules import ChangeRecord, ReviewItem


class DatasetValidator:
    """Validates post-cleaning assertions, domain constraints, and row reconciliation."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.validator

    def validate(
        self,
        df: pd.DataFrame,
        rows_in: int,
        dropped_rows: int,
        exact_dupes_removed: int,
        fuzzy_dupes_removed: int = 0
    ) -> Tuple[bool, List[str], Dict[str, Any]]:
        """
        Run validation checks.
        Returns: (all_passed, list_of_failure_reasons, validation_summary)
        """
        failures: List[str] = []
        checks: Dict[str, Any] = {}
        rows_out = len(df)

        # 1. Row count reconciliation: rows_in = rows_out + dropped_rows + dupes_removed
        expected_rows = rows_in - dropped_rows - exact_dupes_removed - fuzzy_dupes_removed
        reconciliation_passed = (rows_out == expected_rows)
        checks["row_reconciliation"] = {
            "passed": reconciliation_passed,
            "rows_in": rows_in,
            "rows_out": rows_out,
            "dropped_rows": dropped_rows,
            "exact_dupes_removed": exact_dupes_removed,
            "fuzzy_dupes_removed": fuzzy_dupes_removed,
            "discrepancy": rows_out - expected_rows
        }
        if not reconciliation_passed:
            failures.append(
                f"Row count reconciliation failed: {rows_in} in != {rows_out} out + {dropped_rows} dropped + {exact_dupes_removed + fuzzy_dupes_removed} dupes"
            )

        # 2. Required columns null check
        required_cols = self.cfg.required_columns
        checks["required_columns_nulls"] = {}
        for col in required_cols:
            if col in df.columns:
                nulls = int(df[col].isna().sum())
                passed = (nulls == 0)
                checks["required_columns_nulls"][col] = {"null_count": nulls, "passed": passed}
                if not passed:
                    failures.append(f"Required column '{col}' contains {nulls} unhandled null values")
            else:
                failures.append(f"Required column '{col}' is missing from output DataFrame")

        # 3. Domain Plausibility: Age range check
        age_cols = [c for c in df.columns if "age" in c.lower() and not c.startswith("is_outlier_")]
        checks["age_plausibility"] = {}
        for col in age_cols:
            if pd.api.types.is_numeric_dtype(df[col]):
                min_age, max_age = self.cfg.age_range
                s = df[col].dropna()
                invalid_ages = s[(s < min_age) | (s > max_age)]
                passed = len(invalid_ages) == 0
                checks["age_plausibility"][col] = {
                    "passed": passed,
                    "invalid_count": len(invalid_ages),
                    "invalid_samples": [float(x) for x in invalid_ages.head(5).tolist()]
                }
                if not passed:
                    failures.append(
                        f"Column '{col}' has {len(invalid_ages)} values outside plausible range [{min_age}, {max_age}]"
                    )

        # 4. Domain Plausibility: Email regex check
        email_cols = [c for c in df.columns if "email" in c.lower() and not c.startswith("is_outlier_")]
        email_regex = re.compile(self.config.standardizer.email_regex)
        checks["email_validity"] = {}
        for col in email_cols:
            s = df[col].dropna().astype(str)
            invalid_emails = s[~s.apply(lambda x: bool(email_regex.match(x)))]
            passed = len(invalid_emails) == 0
            checks["email_validity"][col] = {
                "passed": passed,
                "invalid_count": len(invalid_emails),
                "invalid_samples": list(invalid_emails.head(5))
            }
            if not passed:
                failures.append(f"Column '{col}' has {len(invalid_emails)} non-null invalid email addresses")

        # 5. Future Date Plausibility (if configured)
        if self.cfg.disallow_future_dates:
            dt_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
            now = pd.Timestamp.now()
            checks["future_dates"] = {}
            for col in dt_cols:
                future_dates = df[df[col] > now]
                passed = len(future_dates) == 0
                checks["future_dates"][col] = {"passed": passed, "future_count": len(future_dates)}
                if not passed:
                    failures.append(f"Column '{col}' contains {len(future_dates)} future date records")

        all_passed = len(failures) == 0
        return all_passed, failures, checks


def validate_cleaning_result(
    df: pd.DataFrame,
    rows_in: int,
    dropped_rows: int,
    exact_dupes_removed: int,
    fuzzy_dupes_removed: int = 0,
    config: CleaningConfig | None = None
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Pure functional helper for Stage 7."""
    validator = DatasetValidator(config=config)
    return validator.validate(
        df,
        rows_in=rows_in,
        dropped_rows=dropped_rows,
        exact_dupes_removed=exact_dupes_removed,
        fuzzy_dupes_removed=fuzzy_dupes_removed
    )
