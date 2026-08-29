"""Stage 6: Outlier Detection (Non-destructive flag only, IQR + Z-Score)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import numpy as np

from .config import CleaningConfig
from .rules import ChangeRecord, ReviewItem


class OutlierDetectorEngine:
    """Detects numeric outliers via IQR and/or Z-score and adds boolean flag columns."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.outliers

    def process(
        self,
        df: pd.DataFrame,
        detected_types: Optional[Dict[str, str]] = None
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], Dict[str, Dict[str, Any]]]:
        """
        Flag outliers without deleting rows.
        Returns: (df_with_flags, change_records, outlier_stats)
        """
        if not self.cfg.enabled or df.empty:
            return df.copy(), [], {}

        out_df = df.copy()
        changes: List[ChangeRecord] = []
        outlier_stats: Dict[str, Dict[str, Any]] = {}
        types = detected_types or {}

        target_cols = self.cfg.columns
        if not target_cols:
            target_cols = [
                col for col in out_df.columns
                if (pd.api.types.is_numeric_dtype(out_df[col]) or types.get(col) == "numeric")
                and not pd.api.types.is_bool_dtype(out_df[col])
                and types.get(col) not in {"boolean", "phone", "email", "text", "categorical"}
                and not col.startswith("is_outlier_")
                and "phone" not in col.lower()
                and "mobile" not in col.lower()
            ]

        for col in target_cols:
            if col not in out_df.columns:
                continue

            if pd.api.types.is_bool_dtype(out_df[col]) or types.get(col) in {"boolean", "phone", "email", "text", "categorical"}:
                continue

            s = pd.to_numeric(out_df[col], errors="coerce")
            valid_s = s.dropna()
            if len(valid_s) < 4:
                continue

            q1 = float(valid_s.quantile(0.25))
            q3 = float(valid_s.quantile(0.75))
            iqr = q3 - q1
            iqr_lower = q1 - (self.cfg.iqr_multiplier * iqr)
            iqr_upper = q3 + (self.cfg.iqr_multiplier * iqr)

            mean = float(valid_s.mean())
            std = float(valid_s.std()) if len(valid_s) > 1 else 0.0
            z_thresh = self.cfg.zscore_threshold

            iqr_outlier_mask = (s < iqr_lower) | (s > iqr_upper)

            if std > 0:
                z_scores = np.abs((s - mean) / std)
                z_outlier_mask = z_scores > z_thresh
            else:
                z_outlier_mask = pd.Series(False, index=s.index)

            if self.cfg.method == "zscore":
                final_outlier_mask = z_outlier_mask
            elif self.cfg.method == "both":
                final_outlier_mask = iqr_outlier_mask & z_outlier_mask
            else:  # default IQR
                final_outlier_mask = iqr_outlier_mask

            outlier_count = int(final_outlier_mask.sum())
            flag_col_name = f"is_outlier_{col}"
            out_df[flag_col_name] = final_outlier_mask.fillna(False)

            outlier_stats[col] = {
                "count": outlier_count,
                "percentage": round((outlier_count / len(out_df)) * 100, 2) if len(out_df) > 0 else 0.0,
                "q1": round(q1, 2),
                "q3": round(q3, 2),
                "iqr_bounds": (round(iqr_lower, 2), round(iqr_upper, 2)),
                "mean": round(mean, 2),
                "std": round(std, 2),
                "sample_outlier_values": [float(x) for x in s[final_outlier_mask].head(5).tolist()]
            }

            if outlier_count > 0:
                for idx in out_df[final_outlier_mask].index:
                    changes.append(ChangeRecord(
                        stage="outliers",
                        column=flag_col_name,
                        row_index=idx,
                        old_value=False,
                        new_value=True,
                        rule=f"flag_outlier_{self.cfg.method}",
                        confidence=0.90
                    ))

        return out_df, changes, outlier_stats


def detect_outliers(
    df: pd.DataFrame,
    config: CleaningConfig | None = None,
    detected_types: Optional[Dict[str, str]] = None
) -> Tuple[pd.DataFrame, List[ChangeRecord], Dict[str, Dict[str, Any]]]:
    """Pure functional helper for Stage 6."""
    engine = OutlierDetectorEngine(config=config)
    return engine.process(df, detected_types=detected_types)
