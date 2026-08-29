"""Orchestrator pipeline executing data cleaning stages 1 through 8."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Union
import pandas as pd
import time

from .config import CleaningConfig
from .rules import ChangeRecord, CleaningResult, ReviewItem, RuleRegistry
from .profiler import DataProfiler
from .type_inference import TypeInferenceEngine
from .standardizer import StandardizerEngine
from .missing import MissingValueEngine
from .dedup import DeduplicatorEngine
from .outliers import OutlierDetectorEngine
from .validator import DatasetValidator
from .report import ReportGenerator


class CleaningPipeline:
    """End-to-end automated human-level data cleaning pipeline."""

    def __init__(self, config: Optional[Union[CleaningConfig, Dict[str, Any], str, Path]] = None):
        if config is None:
            self.config = CleaningConfig()
        elif isinstance(config, CleaningConfig):
            self.config = config
        elif isinstance(config, dict):
            self.config = CleaningConfig.from_dict(config)
        elif isinstance(config, (str, Path)):
            self.config = CleaningConfig.from_yaml_or_json(config)
        else:
            self.config = CleaningConfig()

        self.rule_registry = RuleRegistry()
        self.profiler = DataProfiler(self.config)
        self.type_inferer = TypeInferenceEngine(self.config)
        self.standardizer = StandardizerEngine(self.config)
        self.missing_engine = MissingValueEngine(self.config)
        self.deduplicator = DeduplicatorEngine(self.config)
        self.outlier_detector = OutlierDetectorEngine(self.config)
        self.validator = DatasetValidator(self.config)
        self.reporter = ReportGenerator(self.config)

    def run(self, df: pd.DataFrame) -> CleaningResult:
        """
        Execute full 8-stage cleaning pipeline on input DataFrame.
        Guarantees non-destructive processing by working on a copy.
        """
        start_time = time.time()
        curr_df = df.copy(deep=True)
        rows_in = len(curr_df)
        all_changes: List[ChangeRecord] = []
        all_reviews: List[ReviewItem] = []

        # Stage 1: Profiler (Initial inspection, no mutation)
        profile_before = self.profiler.profile(curr_df)
        self.rule_registry.record_rule(
            stage="profiler",
            rule_name="initial_dataset_profile",
            description="Initial profiling of dataset metrics and column distributions",
            columns=list(curr_df.columns),
            applied_count=1
        )

        # Stage 2: Type Inference & Conversion
        curr_df, type_changes, type_reviews, detected_types = self.type_inferer.process(curr_df)
        all_changes.extend(type_changes)
        all_reviews.extend(type_reviews)
        self.rule_registry.record_rule(
            stage="type_inference",
            rule_name="semantic_type_inference",
            description="Inferred and cast column types with >=90% parse success threshold",
            columns=list(detected_types.keys()),
            parameters={"detected_types": detected_types},
            applied_count=len(type_changes)
        )

        # Stage 3: Standardizer (Whitespace, unicode, fuzzy categories, dates, phones, emails)
        curr_df, std_changes, std_reviews = self.standardizer.process(curr_df, detected_types)
        all_changes.extend(std_changes)
        all_reviews.extend(std_reviews)
        self.rule_registry.record_rule(
            stage="standardizer",
            rule_name="data_normalization",
            description="Normalized text whitespace, unicode, fuzzy categories, and formats",
            columns=list(curr_df.columns),
            applied_count=len(std_changes)
        )

        # Stage 4: Missing Value Engine
        rows_before_missing = len(curr_df)
        curr_df, miss_changes, miss_reviews = self.missing_engine.process(curr_df, detected_types)
        all_changes.extend(miss_changes)
        all_reviews.extend(miss_reviews)
        dropped_missing_rows = rows_before_missing - len(curr_df)
        self.rule_registry.record_rule(
            stage="missing_handler",
            rule_name="context_aware_missing_imputation",
            description="Heuristic group-wise and distribution-aware imputation",
            columns=list(curr_df.columns),
            applied_count=len(miss_changes)
        )

        # Stage 5: Deduplication (Exact + Fuzzy)
        rows_before_dedup = len(curr_df)
        curr_df, dedup_changes, dedup_reviews = self.deduplicator.process(curr_df)
        all_changes.extend(dedup_changes)
        all_reviews.extend(dedup_reviews)
        exact_dupes_removed = sum(1 for c in dedup_changes if c.rule == "drop_exact_duplicate_row")
        fuzzy_dupes_removed = sum(1 for c in dedup_changes if "fuzzy_dedup_merged" in c.rule)
        self.rule_registry.record_rule(
            stage="dedup",
            rule_name="exact_and_fuzzy_deduplication",
            description="Removed exact duplicates and merged fuzzy candidate records",
            columns=list(curr_df.columns),
            applied_count=len(dedup_changes)
        )

        # Stage 6: Outlier Detection (Non-destructive flag only)
        curr_df, outlier_changes, outlier_stats = self.outlier_detector.process(curr_df, detected_types)
        all_changes.extend(outlier_changes)
        self.rule_registry.record_rule(
            stage="outliers",
            rule_name="iqr_zscore_outlier_flagging",
            description="Flagged numeric outliers using IQR and Z-Score methods",
            columns=list(outlier_stats.keys()),
            applied_count=len(outlier_changes)
        )

        # Profiler (Post-cleaning inspection)
        profile_after = self.profiler.profile(curr_df)

        # Stage 7: Validator (Assertions and reconciliation)
        valid_passed, failures, val_checks = self.validator.validate(
            df=curr_df,
            rows_in=rows_in,
            dropped_rows=dropped_missing_rows,
            exact_dupes_removed=exact_dupes_removed,
            fuzzy_dupes_removed=fuzzy_dupes_removed
        )
        val_summary = {
            "passed": valid_passed,
            "failures": failures,
            "checks": val_checks
        }

        # Stage 8: Report and Review Queue Generation
        review_df = self.reporter.generate_review_queue_df(all_reviews)
        quality_score = self.reporter.compute_quality_score(
            profile_before=profile_before,
            profile_after=profile_after,
            changes=all_changes,
            reviews=all_reviews
        )

        md_report = self.reporter.generate_markdown_report(
            profile_before=profile_before,
            profile_after=profile_after,
            changes=all_changes,
            reviews=all_reviews,
            quality_score=quality_score,
            validation_results=val_summary,
            outlier_stats=outlier_stats
        )

        html_report = self.reporter.generate_html_report(
            markdown_text=md_report,
            quality_score=quality_score
        )

        # Output persistence if enabled
        report_file_path = ""
        if self.config.export_reports:
            out_dir = Path(self.config.output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            
            md_path = out_dir / "cleaning_report.md"
            html_path = out_dir / "cleaning_report.html"
            csv_review_path = out_dir / "review_queue.csv"
            rules_path = out_dir / "rules_applied.json"
            clean_data_path = out_dir / "clean_dataset.csv"

            md_path.write_text(md_report, encoding="utf-8")
            html_path.write_text(html_report, encoding="utf-8")
            review_df.to_csv(csv_review_path, index=False)
            self.rule_registry.save_to_json(rules_path)
            curr_df.to_csv(clean_data_path, index=False)

            report_file_path = str(html_path)

        return CleaningResult(
            clean_df=curr_df,
            changes=all_changes,
            review_queue=review_df,
            quality_score=quality_score,
            report_path=report_file_path,
            profile_before=profile_before,
            profile_after=profile_after,
            rules_applied=self.rule_registry.get_rules()
        )


def clean_dataset(
    df: pd.DataFrame,
    config: Optional[Union[CleaningConfig, Dict[str, Any], str, Path]] = None
) -> CleaningResult:
    """
    Public API: Run automated human-level data cleaning on a pandas DataFrame.
    """
    pipeline = CleaningPipeline(config=config)
    return pipeline.run(df)
