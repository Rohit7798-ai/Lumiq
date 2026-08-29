"""Configuration schema and defaults for data cleaning pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import json
import yaml


@dataclass
class TypeInferenceConfig:
    """Config for Stage 2: Type Inference."""
    enabled: bool = True
    parse_success_threshold: float = 0.90  # 90% threshold before committing conversion
    categorical_max_unique_ratio: float = 0.05  # <5% unique ratio -> categorical
    categorical_max_cardinality: int = 50  # or max 50 unique items
    datetime_formats: List[str] = field(default_factory=lambda: [
        "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y",
        "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
        "%d-%m-%Y", "%d.%m.%Y", "%b %d %Y", "%B %d, %Y",
        "%d %b %Y", "%d %B %Y", "%Y%m%d"
    ])
    boolean_true_values: Set[str] = field(default_factory=lambda: {
        "true", "yes", "y", "1", "t", "1.0"
    })
    boolean_false_values: Set[str] = field(default_factory=lambda: {
        "false", "no", "n", "0", "f", "0.0"
    })


@dataclass
class StandardizerConfig:
    """Config for Stage 3: Standardizer."""
    enabled: bool = True
    normalize_whitespace: bool = True
    normalize_unicode: bool = True
    fuzzy_category_merge_threshold: float = 88.0  # token-sort similarity >= 88
    review_queue_similarity_min: float = 80.0     # 80 <= score < 88 sent to review queue
    min_phone_digits: int = 7
    email_regex: str = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    date_target_format: str = "ISO8601"


@dataclass
class MissingConfig:
    """Config for Stage 4: Missing Value Strategy Engine."""
    enabled: bool = True
    high_missing_threshold: float = 0.50  # >50% missing -> do not impute, flag for drop
    row_drop_threshold: float = 0.02      # <2% total missing rows -> drop row
    skewness_threshold: float = 1.0       # |skew| > 1.0 -> median, else mean
    categorical_strategy: str = "mode"    # "mode" or "unknown"
    unknown_placeholder: str = "Unknown"
    group_imputation_keys: Dict[str, str] = field(default_factory=dict)  # e.g. {"salary": "city"}
    target_columns: List[str] = field(default_factory=list)  # Label/target columns -> never impute, drop


@dataclass
class DedupConfig:
    """Config for Stage 5: Deduplication."""
    enabled: bool = True
    drop_exact_duplicates: bool = True
    fuzzy_dedup_enabled: bool = True
    fuzzy_key_columns: List[str] = field(default_factory=list)
    fuzzy_similarity_threshold: float = 92.0  # >= 92 auto-merge
    fuzzy_review_threshold_min: float = 88.0  # 88 - 92 -> review queue


@dataclass
class OutlierConfig:
    """Config for Stage 6: Outlier Detection."""
    enabled: bool = True
    method: str = "iqr"  # "iqr", "zscore", or "both"
    iqr_multiplier: float = 1.5
    zscore_threshold: float = 3.0
    columns: Optional[List[str]] = None  # None = all numeric columns


@dataclass
class ValidatorConfig:
    """Config for Stage 7: Validator."""
    enabled: bool = True
    required_columns: List[str] = field(default_factory=list)
    age_range: tuple[float, float] = (0.0, 120.0)
    disallow_future_dates: bool = False
    strict_schema: bool = False


@dataclass
class ColumnOverrideConfig:
    """Per-column configuration overrides."""
    semantic_type: Optional[str] = None  # force e.g. "numeric", "datetime", "categorical", "email", "phone"
    skip_imputation: bool = False
    imputation_strategy: Optional[str] = None
    group_by: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    required: bool = False


@dataclass
class CleaningConfig:
    """Master configuration for the data cleaning pipeline."""
    type_inference: TypeInferenceConfig = field(default_factory=TypeInferenceConfig)
    standardizer: StandardizerConfig = field(default_factory=StandardizerConfig)
    missing: MissingConfig = field(default_factory=MissingConfig)
    dedup: DedupConfig = field(default_factory=DedupConfig)
    outliers: OutlierConfig = field(default_factory=OutlierConfig)
    validator: ValidatorConfig = field(default_factory=ValidatorConfig)
    column_overrides: Dict[str, ColumnOverrideConfig] = field(default_factory=dict)
    export_reports: bool = True
    output_dir: str = "cleaning_output"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> CleaningConfig:
        """Create CleaningConfig from a nested dictionary."""
        cfg = cls()
        if "type_inference" in data and isinstance(data["type_inference"], dict):
            cfg.type_inference = TypeInferenceConfig(**data["type_inference"])
        if "standardizer" in data and isinstance(data["standardizer"], dict):
            cfg.standardizer = StandardizerConfig(**data["standardizer"])
        if "missing" in data and isinstance(data["missing"], dict):
            cfg.missing = MissingConfig(**data["missing"])
        if "dedup" in data and isinstance(data["dedup"], dict):
            cfg.dedup = DedupConfig(**data["dedup"])
        if "outliers" in data and isinstance(data["outliers"], dict):
            cfg.outliers = OutlierConfig(**data["outliers"])
        if "validator" in data and isinstance(data["validator"], dict):
            cfg.validator = ValidatorConfig(**data["validator"])
        if "column_overrides" in data and isinstance(data["column_overrides"], dict):
            overrides = {}
            for col, col_data in data["column_overrides"].items():
                if isinstance(col_data, dict):
                    overrides[col] = ColumnOverrideConfig(**col_data)
                elif isinstance(col_data, ColumnOverrideConfig):
                    overrides[col] = col_data
            cfg.column_overrides = overrides
        if "export_reports" in data:
            cfg.export_reports = bool(data["export_reports"])
        if "output_dir" in data:
            cfg.output_dir = str(data["output_dir"])
        return cfg

    @classmethod
    def from_yaml_or_json(cls, file_path: str | Path) -> CleaningConfig:
        """Load configuration from a YAML or JSON file."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {file_path}")
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in {".yaml", ".yml"}:
            data = yaml.safe_load(text) or {}
        else:
            data = json.loads(text) or {}
        return cls.from_dict(data)
