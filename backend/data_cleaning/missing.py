"""Stage 4: Missing Value Strategy Engine (Context-aware imputation & row dropping)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple
import pandas as pd
import numpy as np

from .config import CleaningConfig
from .rules import ChangeRecord, ReviewItem


class MissingValueEngine:
    """Strategy engine for handling missing values with domain judgment."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.missing

    def process(
        self,
        df: pd.DataFrame,
        detected_types: Optional[Dict[str, str]] = None
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
        """
        Execute prioritized missing-value strategy.
        Returns: (imputed_df, change_records, review_items)
        """
        if not self.cfg.enabled or df.empty:
            return df.copy(), [], []

        out_df = df.copy()
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        types = detected_types or {}
        n_initial_rows = len(out_df)

        # 1. Target / Label columns: Never impute -> drop row immediately
        target_cols = [c for c in self.cfg.target_columns if c in out_df.columns]
        for t_col in target_cols:
            missing_mask = out_df[t_col].isna()
            if missing_mask.any():
                dropped_indices = list(out_df[missing_mask].index)
                for idx in dropped_indices:
                    changes.append(ChangeRecord(
                        stage="missing_handler",
                        column=t_col,
                        row_index=idx,
                        old_value=np.nan,
                        new_value="[ROW_DROPPED]",
                        rule="drop_missing_target_label",
                        confidence=1.0
                    ))
                out_df = out_df.drop(index=dropped_indices)

        # 2. Check for columns with > 50% missing values -> Flag in review queue, DO NOT auto-impute
        high_missing_cols: Set[str] = set()
        for col in out_df.columns:
            override = self.config.column_overrides.get(col)
            if override and override.skip_imputation:
                high_missing_cols.add(col)
                continue

            null_pct = out_df[col].isna().sum() / len(out_df) if len(out_df) > 0 else 0.0
            if null_pct > self.cfg.high_missing_threshold:
                high_missing_cols.add(col)
                reviews.append(ReviewItem(
                    row_id="column_level",
                    column=col,
                    old_value=f"{null_pct * 100:.1f}% missing",
                    suggested_value="consider_dropping_column",
                    reason=f"Column '{col}' has {null_pct * 100:.1f}% missing values (> {int(self.cfg.high_missing_threshold*100)}% threshold). Auto-imputation skipped.",
                    confidence=0.99
                ))

        # Detect natural grouping categorical column for group-wise imputation (e.g. 'city', 'department', 'country')
        group_candidate = None
        for cand in ["city", "department", "region", "country", "category", "group"]:
            matching = [c for c in out_df.columns if cand in c.lower() and c not in high_missing_cols]
            if matching:
                group_candidate = matching[0]
                break

        # 3. Impute columns <= 50% missing according to their semantic type
        for col in out_df.columns:
            if col in high_missing_cols or col in target_cols:
                continue

            s = out_df[col]
            missing_mask = s.isna()
            missing_count = int(missing_mask.sum())
            if missing_count == 0:
                continue

            missing_ratio = missing_count / len(out_df)
            col_type = types.get(col, "text")

            # Check for per-column override
            override = self.config.column_overrides.get(col)
            group_by_col = override.group_by if (override and override.group_by) else self.cfg.group_imputation_keys.get(col, group_candidate)

            # A. Numeric Columns
            if pd.api.types.is_numeric_dtype(s) or col_type == "numeric":
                num_s = pd.to_numeric(s, errors="coerce")
                skew = num_s.dropna().skew() if len(num_s.dropna()) > 2 else 0.0

                # Group-wise median if grouping column available
                if group_by_col and group_by_col in out_df.columns and group_by_col != col:
                    global_median = float(num_s.median()) if pd.notna(num_s.median()) else 0.0
                    group_median_map = num_s.groupby(out_df[group_by_col]).median().to_dict()

                    for idx in out_df[missing_mask].index:
                        g_val = out_df.at[idx, group_by_col]
                        val = group_median_map.get(g_val)
                        imputed_val = float(val) if pd.notna(val) else global_median
                        out_df.at[idx, col] = imputed_val
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=imputed_val,
                            rule=f"median_imputation_grouped_by_{group_by_col}",
                            confidence=0.92
                        ))
                elif abs(skew) > self.cfg.skewness_threshold:
                    # Skewed -> Median
                    median_val = float(num_s.median()) if pd.notna(num_s.median()) else 0.0
                    for idx in out_df[missing_mask].index:
                        out_df.at[idx, col] = median_val
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=median_val,
                            rule="global_median_imputation_skewed",
                            confidence=0.88
                        ))
                else:
                    # Normal -> Mean
                    mean_val = float(num_s.mean()) if pd.notna(num_s.mean()) else 0.0
                    for idx in out_df[missing_mask].index:
                        out_df.at[idx, col] = mean_val
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=mean_val,
                            rule="global_mean_imputation_normal",
                            confidence=0.88
                        ))

            # B. Datetime / Time Series
            elif pd.api.types.is_datetime64_any_dtype(s) or col_type == "datetime":
                # Forward-fill then back-fill
                filled_s = s.ffill().bfill()
                for idx in out_df[missing_mask].index:
                    imp_val = filled_s[idx]
                    if pd.notna(imp_val):
                        out_df.at[idx, col] = imp_val
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=str(imp_val),
                            rule="ffill_bfill_datetime_imputation",
                            confidence=0.85
                        ))

            # C. Categorical / Boolean / Text
            else:
                if self.cfg.categorical_strategy == "unknown":
                    for idx in out_df[missing_mask].index:
                        out_df.at[idx, col] = self.cfg.unknown_placeholder
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=self.cfg.unknown_placeholder,
                            rule="literal_unknown_categorical_imputation",
                            confidence=0.90
                        ))
                else:
                    # Mode imputation
                    mode_vals = s.dropna().mode()
                    mode_val = mode_vals.iloc[0] if not mode_vals.empty else self.cfg.unknown_placeholder
                    for idx in out_df[missing_mask].index:
                        out_df.at[idx, col] = mode_val
                        changes.append(ChangeRecord(
                            stage="missing_handler",
                            column=col,
                            row_index=idx,
                            old_value=np.nan,
                            new_value=mode_val,
                            rule="mode_categorical_imputation",
                            confidence=0.85
                        ))

        return out_df, changes, reviews


def handle_missing_values(
    df: pd.DataFrame,
    config: CleaningConfig | None = None,
    detected_types: Optional[Dict[str, str]] = None
) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
    """Pure functional helper for Stage 4."""
    engine = MissingValueEngine(config=config)
    return engine.process(df, detected_types=detected_types)
