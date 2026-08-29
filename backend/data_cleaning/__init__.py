"""Automated Human-Level Data Cleaning Module (>=90% Quality)."""

from .config import (
    CleaningConfig,
    TypeInferenceConfig,
    StandardizerConfig,
    MissingConfig,
    DedupConfig,
    OutlierConfig,
    ValidatorConfig,
    ColumnOverrideConfig,
)
from .rules import ChangeRecord, CleaningResult, ReviewItem, RuleRegistry
from .profiler import DataProfiler, profile_dataset
from .type_inference import TypeInferenceEngine, infer_and_convert_types
from .standardizer import StandardizerEngine, standardize_dataset
from .missing import MissingValueEngine, handle_missing_values
from .dedup import DeduplicatorEngine, deduplicate_dataset
from .outliers import OutlierDetectorEngine, detect_outliers
from .validator import DatasetValidator, validate_cleaning_result
from .report import ReportGenerator
from .pipeline import CleaningPipeline, clean_dataset

__all__ = [
    "clean_dataset",
    "CleaningPipeline",
    "CleaningConfig",
    "TypeInferenceConfig",
    "StandardizerConfig",
    "MissingConfig",
    "DedupConfig",
    "OutlierConfig",
    "ValidatorConfig",
    "ColumnOverrideConfig",
    "ChangeRecord",
    "CleaningResult",
    "ReviewItem",
    "RuleRegistry",
    "DataProfiler",
    "profile_dataset",
    "TypeInferenceEngine",
    "infer_and_convert_types",
    "StandardizerEngine",
    "standardize_dataset",
    "MissingValueEngine",
    "handle_missing_values",
    "DeduplicatorEngine",
    "deduplicate_dataset",
    "OutlierDetectorEngine",
    "detect_outliers",
    "DatasetValidator",
    "validate_cleaning_result",
    "ReportGenerator",
]
