"""Stage 5: Deduplication (Exact + Fuzzy record deduplication)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple
import pandas as pd
import numpy as np

try:
    from rapidfuzz import fuzz
except ImportError:
    import difflib
    class FuzzFallback:
        @staticmethod
        def token_sort_ratio(s1: str, s2: str) -> float:
            words1 = " ".join(sorted(str(s1).lower().split()))
            words2 = " ".join(sorted(str(s2).lower().split()))
            return difflib.SequenceMatcher(None, words1, words2).ratio() * 100.0
    fuzz = FuzzFallback()

from .config import CleaningConfig
from .rules import ChangeRecord, ReviewItem


class DeduplicatorEngine:
    """Handles exact and fuzzy near-duplicate detection and resolution."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.dedup

    def process(
        self, df: pd.DataFrame
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
        """
        Deduplicate dataset.
        Returns: (deduplicated_df, change_records, review_items)
        """
        if not self.cfg.enabled or df.empty:
            return df.copy(), [], []

        out_df = df.copy()
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []

        # 1. Exact Duplicate Rows
        if self.cfg.drop_exact_duplicates:
            exact_dupe_mask = out_df.duplicated(keep="first")
            dupe_indices = list(out_df[exact_dupe_mask].index)
            if dupe_indices:
                for idx in dupe_indices:
                    changes.append(ChangeRecord(
                        stage="dedup",
                        column="[ALL_COLUMNS]",
                        row_index=idx,
                        old_value="duplicate_row",
                        new_value="[ROW_DROPPED]",
                        rule="drop_exact_duplicate_row",
                        confidence=1.0
                    ))
                out_df = out_df.drop(index=dupe_indices)

        # 2. Fuzzy Deduplication on Key Columns
        if self.cfg.fuzzy_dedup_enabled and len(out_df) > 1:
            key_cols = self.cfg.fuzzy_key_columns
            if not key_cols:
                # Auto-detect key identifier columns: e.g. email, phone, name
                key_cols = [c for c in ["email", "phone", "name"] if c in out_df.columns]

            if key_cols:
                out_df, fuzzy_changes, fuzzy_reviews = self._fuzzy_dedup_records(out_df, key_cols)
                changes.extend(fuzzy_changes)
                reviews.extend(fuzzy_reviews)

        return out_df, changes, reviews

    def _fuzzy_dedup_records(
        self, df: pd.DataFrame, key_cols: List[str]
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []

        # Build blocking index if email or phone exists
        # If email exists, records with identical email and near-identical name are prime candidates
        rows_to_drop: Set[Any] = set()
        df_reset = df.copy()

        # Compare pairs within blocking groups (e.g. matching email or matching first word of name)
        email_col = next((c for c in key_cols if "email" in c.lower()), None)
        name_col = next((c for c in key_cols if "name" in c.lower()), None)

        if email_col and name_col and email_col in df.columns and name_col in df.columns:
            # Group by non-null email
            valid_emails = df_reset[df_reset[email_col].notna()]
            grouped = valid_emails.groupby(email_col)

            for email_val, group in grouped:
                if len(group) < 2:
                    continue

                indices = list(group.index)
                for i in range(len(indices)):
                    idx1 = indices[i]
                    if idx1 in rows_to_drop:
                        continue
                    row1 = df_reset.loc[idx1]

                    for j in range(i + 1, len(indices)):
                        idx2 = indices[j]
                        if idx2 in rows_to_drop:
                            continue
                        row2 = df_reset.loc[idx2]

                        # Compute name similarity
                        name1 = str(row1[name_col])
                        name2 = str(row2[name_col])
                        sim = fuzz.token_sort_ratio(name1, name2)

                        if sim >= self.cfg.fuzzy_similarity_threshold:
                            # Auto-merge: keep row with more non-null cells, drop other
                            nulls1 = int(row1.isna().sum())
                            nulls2 = int(row2.isna().sum())

                            keep_idx, drop_idx = (idx1, idx2) if nulls1 <= nulls2 else (idx2, idx1)
                            rows_to_drop.add(drop_idx)

                            changes.append(ChangeRecord(
                                stage="dedup",
                                column=name_col,
                                row_index=drop_idx,
                                old_value=str(df_reset.loc[drop_idx, name_col]),
                                new_value=f"[MERGED_INTO_ROW_{keep_idx}]",
                                rule=f"fuzzy_dedup_merged_key_{email_col}",
                                confidence=round(sim / 100.0, 2)
                            ))
                        elif sim >= self.cfg.fuzzy_review_threshold_min:
                            reviews.append(ReviewItem(
                                row_id=f"{idx1}<->{idx2}",
                                column=f"{name_col}+{email_col}",
                                old_value=f"'{name1}' vs '{name2}' (email: {email_val})",
                                suggested_value=f"merge_rows_{idx1}_and_{idx2}",
                                reason=f"Fuzzy duplicate candidate similarity {sim:.1f}% within review range [88, 92)",
                                confidence=round(sim / 100.0, 2)
                            ))

        if rows_to_drop:
            df_reset = df_reset.drop(index=list(rows_to_drop))

        return df_reset, changes, reviews


def deduplicate_dataset(
    df: pd.DataFrame, config: CleaningConfig | None = None
) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
    """Pure functional helper for Stage 5."""
    engine = DeduplicatorEngine(config=config)
    return engine.process(df)
