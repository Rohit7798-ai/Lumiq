"""Stage 3: Standardizer (Text, categories, dates, phones, emails normalization)."""

from __future__ import annotations

import re
import unicodedata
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


class StandardizerEngine:
    """Standardizes text, categories (fuzzy matching), dates, phones, and emails."""

    def __init__(self, config: CleaningConfig | None = None):
        self.config = config or CleaningConfig()
        self.cfg = self.config.standardizer

    def process(
        self,
        df: pd.DataFrame,
        detected_types: Optional[Dict[str, str]] = None
    ) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
        """
        Apply standardization rules across all relevant columns.
        Returns: (standardized_df, change_records, review_items)
        """
        if not self.cfg.enabled or df.empty:
            return df.copy(), [], []

        out_df = df.copy()
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        types = detected_types or {}

        email_regex = re.compile(self.cfg.email_regex)

        for col in out_df.columns:
            s = out_df[col]
            col_lower = col.lower()
            col_type = types.get(col, "text")

            # 1. Email columns
            if "email" in col_lower:
                new_s, col_changes, col_reviews = self._standardize_emails(s, col, email_regex)
                out_df[col] = new_s
                changes.extend(col_changes)
                reviews.extend(col_reviews)
                continue

            # 2. Phone columns
            if "phone" in col_lower or "mobile" in col_lower or "fax" in col_lower:
                new_s, col_changes, col_reviews = self._standardize_phones(s, col)
                out_df[col] = new_s
                changes.extend(col_changes)
                reviews.extend(col_reviews)
                continue

            # 3. Datetime columns
            if pd.api.types.is_datetime64_any_dtype(s) or col_type == "datetime":
                new_s, col_changes = self._standardize_dates(s, col)
                out_df[col] = new_s
                changes.extend(col_changes)
                continue

            # 4. Categorical / Text columns
            if col_type in {"categorical", "text"} or s.dtype == "object" or s.dtype == "string":
                # First clean whitespace and unicode
                new_s, col_changes = self._clean_text_strings(s, col)
                out_df[col] = new_s
                changes.extend(col_changes)

                # Fuzzy merge categories
                if col_type == "categorical" or s.dropna().nunique() <= 100:
                    cat_s, cat_changes, cat_reviews = self._fuzzy_merge_categories(out_df[col], col)
                    out_df[col] = cat_s
                    changes.extend(cat_changes)
                    reviews.extend(cat_reviews)

        return out_df, changes, reviews

    def _clean_text_strings(
        self, s: pd.Series, col: str
    ) -> Tuple[pd.Series, List[ChangeRecord]]:
        changes: List[ChangeRecord] = []
        new_s = s.copy()

        for idx, val in s.items():
            if pd.isna(val):
                continue
            orig = str(val)
            cleaned = orig
            if self.cfg.normalize_unicode:
                cleaned = unicodedata.normalize("NFKC", cleaned)
            if self.cfg.normalize_whitespace:
                cleaned = " ".join(cleaned.strip().split())

            if cleaned != orig:
                new_s[idx] = cleaned
                changes.append(ChangeRecord(
                    stage="standardizer",
                    column=col,
                    row_index=idx,
                    old_value=orig,
                    new_value=cleaned,
                    rule="normalize_whitespace_and_unicode",
                    confidence=1.0
                ))

        return new_s, changes

    def _fuzzy_merge_categories(
        self, s: pd.Series, col: str
    ) -> Tuple[pd.Series, List[ChangeRecord], List[ReviewItem]]:
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        new_s = s.copy()

        valid_vals = s.dropna().unique()
        if len(valid_vals) <= 1:
            return new_s, changes, reviews

        # Count frequencies to pick canonical cluster centroids
        val_counts = s.value_counts()
        sorted_vals = list(val_counts.index)

        # Build mapping from variant -> canonical
        canonical_map: Dict[str, str] = {}
        processed: Set[str] = set()

        for target in sorted_vals:
            target_str = str(target)
            if target_str in processed:
                continue

            target_norm = target_str.lower().replace("-", " ").replace("_", " ").strip()
            # Find all matching candidates
            for candidate in sorted_vals:
                cand_str = str(candidate)
                if cand_str in processed or cand_str == target_str:
                    continue

                cand_norm = cand_str.lower().replace("-", " ").replace("_", " ").strip()
                score = fuzz.token_sort_ratio(target_norm, cand_norm)

                if score >= self.cfg.fuzzy_category_merge_threshold:
                    # Choose standard casing (e.g. Title Case if target was title case)
                    canonical_map[cand_str] = target_str
                    processed.add(cand_str)
                elif score >= self.cfg.review_queue_similarity_min:
                    reviews.append(ReviewItem(
                        row_id="category_cluster",
                        column=col,
                        old_value=cand_str,
                        suggested_value=target_str,
                        reason=f"Fuzzy match similarity {score:.1f}% in category '{col}' below auto-threshold",
                        confidence=round(score / 100.0, 2)
                    ))

            processed.add(target_str)

        # Apply canonical mapping
        if canonical_map:
            for idx, val in s.items():
                if pd.isna(val):
                    continue
                v_str = str(val)
                if v_str in canonical_map:
                    rep = canonical_map[v_str]
                    new_s[idx] = rep
                    changes.append(ChangeRecord(
                        stage="standardizer",
                        column=col,
                        row_index=idx,
                        old_value=v_str,
                        new_value=rep,
                        rule="fuzzy_category_normalization",
                        confidence=0.92
                    ))

        return new_s, changes, reviews

    def _standardize_emails(
        self, s: pd.Series, col: str, regex: re.Pattern
    ) -> Tuple[pd.Series, List[ChangeRecord], List[ReviewItem]]:
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        new_s = pd.Series(index=s.index, dtype="object")

        for idx, val in s.items():
            if pd.isna(val):
                new_s[idx] = np.nan
                continue

            orig_str = str(val)
            cleaned = orig_str.strip().lower()

            if not regex.match(cleaned):
                # Invalid email -> NaN + flag
                new_s[idx] = np.nan
                changes.append(ChangeRecord(
                    stage="standardizer",
                    column=col,
                    row_index=idx,
                    old_value=orig_str,
                    new_value=np.nan,
                    rule="drop_invalid_email",
                    confidence=0.95
                ))
                reviews.append(ReviewItem(
                    row_id=idx,
                    column=col,
                    old_value=orig_str,
                    suggested_value=np.nan,
                    reason=f"Invalid email format: '{orig_str}'",
                    confidence=0.95
                ))
            else:
                new_s[idx] = cleaned
                if cleaned != orig_str:
                    changes.append(ChangeRecord(
                        stage="standardizer",
                        column=col,
                        row_index=idx,
                        old_value=orig_str,
                        new_value=cleaned,
                        rule="lowercase_and_trim_email",
                        confidence=1.0
                    ))

        return new_s, changes, reviews

    def _standardize_phones(
        self, s: pd.Series, col: str
    ) -> Tuple[pd.Series, List[ChangeRecord], List[ReviewItem]]:
        changes: List[ChangeRecord] = []
        reviews: List[ReviewItem] = []
        new_s = pd.Series(index=s.index, dtype="object")

        for idx, val in s.items():
            if pd.isna(val):
                new_s[idx] = np.nan
                continue

            orig_str = str(val)
            digits = re.sub(r"\D", "", orig_str)

            if len(digits) < self.cfg.min_phone_digits:
                # Invalid phone -> NaN + flag
                new_s[idx] = np.nan
                changes.append(ChangeRecord(
                    stage="standardizer",
                    column=col,
                    row_index=idx,
                    old_value=orig_str,
                    new_value=np.nan,
                    rule="drop_invalid_phone",
                    confidence=0.90
                ))
                reviews.append(ReviewItem(
                    row_id=idx,
                    column=col,
                    old_value=orig_str,
                    suggested_value=np.nan,
                    reason=f"Phone has fewer than {self.cfg.min_phone_digits} digits: '{orig_str}'",
                    confidence=0.90
                ))
            else:
                new_s[idx] = digits
                if digits != orig_str:
                    changes.append(ChangeRecord(
                        stage="standardizer",
                        column=col,
                        row_index=idx,
                        old_value=orig_str,
                        new_value=digits,
                        rule="standardize_phone_digits_only",
                        confidence=0.98
                    ))

        return new_s, changes, reviews

    def _standardize_dates(
        self, s: pd.Series, col: str
    ) -> Tuple[pd.Series, List[ChangeRecord]]:
        changes: List[ChangeRecord] = []
        new_s = s.copy()

        # If it's already datetime, convert to ISO 8601 string or normalized date
        if pd.api.types.is_datetime64_any_dtype(s):
            dt_s = pd.to_datetime(s)
            formatted = dt_s.dt.strftime("%Y-%m-%d")
            for idx, val in s.items():
                if pd.notna(val):
                    iso_val = formatted[idx]
                    if str(val) != str(iso_val):
                        changes.append(ChangeRecord(
                            stage="standardizer",
                            column=col,
                            row_index=idx,
                            old_value=str(val),
                            new_value=iso_val,
                            rule="format_date_iso8601",
                            confidence=1.0
                        ))
            new_s = formatted
        return new_s, changes


def standardize_dataset(
    df: pd.DataFrame,
    config: CleaningConfig | None = None,
    detected_types: Optional[Dict[str, str]] = None
) -> Tuple[pd.DataFrame, List[ChangeRecord], List[ReviewItem]]:
    """Pure functional helper for Stage 3."""
    engine = StandardizerEngine(config=config)
    return engine.process(df, detected_types=detected_types)
