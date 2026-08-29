"""Data structures, ChangeRecord, CleaningResult, and RuleRegistry."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional
import pandas as pd
import json
from pathlib import Path


@dataclass
class ChangeRecord:
    """Audit log record of a single data transformation."""
    stage: str              # e.g. "missing_handler", "type_inference"
    column: str
    row_index: Any
    old_value: Any
    new_value: Any
    rule: str               # e.g. "median_imputation_grouped_by_city"
    confidence: float       # 0.0–1.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage,
            "column": self.column,
            "row_index": str(self.row_index),
            "old_value": None if pd.isna(self.old_value) else str(self.old_value),
            "new_value": None if pd.isna(self.new_value) else str(self.new_value),
            "rule": self.rule,
            "confidence": float(self.confidence),
        }


@dataclass
class ReviewItem:
    """Item requiring human analyst review/decision."""
    row_id: Any
    column: str
    old_value: Any
    suggested_value: Any
    reason: str
    confidence: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "row_id": self.row_id,
            "column": self.column,
            "old_value": self.old_value,
            "suggested_value": self.suggested_value,
            "reason": self.reason,
            "confidence": float(self.confidence),
        }


@dataclass
class CleaningResult:
    """Complete output of the data cleaning pipeline."""
    clean_df: pd.DataFrame
    changes: List[ChangeRecord]
    review_queue: pd.DataFrame      # rows/values needing human decision
    quality_score: Dict[str, Any]   # before/after completeness, validity, uniqueness
    report_path: str                # human-readable HTML/Markdown report
    profile_before: Dict[str, Any] = field(default_factory=dict)
    profile_after: Dict[str, Any] = field(default_factory=dict)
    rules_applied: List[Dict[str, Any]] = field(default_factory=list)


class RuleRegistry:
    """Registry to track, persist, and export applied cleaning rules."""

    def __init__(self):
        self._rules: List[Dict[str, Any]] = []

    def record_rule(
        self,
        stage: str,
        rule_name: str,
        description: str,
        columns: List[str] | str,
        parameters: Optional[Dict[str, Any]] = None,
        applied_count: int = 0
    ) -> None:
        if isinstance(columns, str):
            columns = [columns]
        self._rules.append({
            "stage": stage,
            "rule_name": rule_name,
            "description": description,
            "columns": columns,
            "parameters": parameters or {},
            "applied_count": applied_count
        })

    def get_rules(self) -> List[Dict[str, Any]]:
        return list(self._rules)

    def save_to_json(self, file_path: str | Path) -> None:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self._rules, indent=2, default=str), encoding="utf-8")
