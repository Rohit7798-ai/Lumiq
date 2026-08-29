"""Comprehensive pytest suite for data cleaning pipeline (Stages 1 through 8 + End-to-End)."""

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import pytest
import pandas as pd
import numpy as np

from data_cleaning.config import CleaningConfig, ColumnOverrideConfig
from data_cleaning.rules import ChangeRecord, CleaningResult, ReviewItem
from data_cleaning.profiler import DataProfiler, profile_dataset
from data_cleaning.type_inference import TypeInferenceEngine, infer_and_convert_types
from data_cleaning.standardizer import StandardizerEngine, standardize_dataset
from data_cleaning.missing import MissingValueEngine, handle_missing_values
from data_cleaning.dedup import DeduplicatorEngine, deduplicate_dataset
from data_cleaning.outliers import OutlierDetectorEngine, detect_outliers
from data_cleaning.validator import DatasetValidator, validate_cleaning_result
from data_cleaning.report import ReportGenerator
from data_cleaning.pipeline import CleaningPipeline, clean_dataset


@pytest.fixture
def messy_fixture_df():
    """Load messy test fixture CSV (~2000 rows)."""
    csv_path = Path(__file__).parent / "fixtures" / "messy_data.csv"
    assert csv_path.exists(), "Messy fixture CSV must exist before running tests"
    return pd.read_csv(csv_path)


# ==========================================================
# STAGE 1: PROFILER TESTS
# ==========================================================
def test_profiler_non_destructive():
    df = pd.DataFrame({
        "num": [10, 20, 30, np.nan],
        "cat": ["A", "B", "A", "C"],
        "date": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]
    })
    df_copy = df.copy(deep=True)
    profiler = DataProfiler()
    prof = profiler.profile(df)

    # DataFrame must not be mutated
    pd.testing.assert_frame_equal(df, df_copy)

    # Check metrics
    ds = prof["dataset"]
    assert ds["row_count"] == 4
    assert ds["column_count"] == 3
    assert ds["total_missing_cells"] == 1
    assert "num" in prof["columns"]
    assert prof["columns"]["num"]["min"] == 10.0
    assert prof["columns"]["num"]["max"] == 30.0


# ==========================================================
# STAGE 2: TYPE INFERENCE TESTS
# ==========================================================
def test_type_inference_numeric_and_boolean():
    df = pd.DataFrame({
        "salary": ["$50,000", "$60,000", "70000", "$80,000 ", "N/A"],
        "active": ["yes", "no", "y", "true", "n"],
        "city": ["New York", "Chicago", "Boston", "Austin", "Denver"]
    })
    engine = TypeInferenceEngine()
    out_df, changes, reviews, types = engine.process(df)

    assert types["salary"] == "numeric"
    assert pd.api.types.is_numeric_dtype(out_df["salary"])
    assert out_df["salary"].iloc[0] == 50000.0

    assert types["active"] == "boolean"
    assert out_df["active"].iloc[0] == True
    assert out_df["active"].iloc[1] == False

    assert types["city"] in {"categorical", "text"}
    assert len(changes) > 0


# ==========================================================
# STAGE 3: STANDARDIZER TESTS
# ==========================================================
def test_standardizer_fuzzy_categories_and_emails():
    df = pd.DataFrame({
        "city": ["New York", "new york ", "NEW-YORK", "New York  ", "Chicago"],
        "email": [" USER@DOMAIN.COM ", "invalid-email", "test@test.org", "bad@@domain", "alice@example.com"],
        "phone": ["+1 (555) 019-2834", "123", "555-019-2835", "5550192836", "12"]
    })
    engine = StandardizerEngine()
    out_df, changes, reviews = engine.process(df, detected_types={"city": "categorical"})

    # Check city fuzzy deduplication
    ny_variants = out_df["city"].iloc[:4].unique()
    assert len(ny_variants) == 1
    assert ny_variants[0] == "New York"

    # Check email normalization and invalid dropping
    assert out_df["email"].iloc[0] == "user@domain.com"
    assert pd.isna(out_df["email"].iloc[1])  # invalid email dropped to NaN
    assert pd.isna(out_df["email"].iloc[3])

    # Check phone digits normalization
    assert out_df["phone"].iloc[0] == "15550192834"
    assert pd.isna(out_df["phone"].iloc[1])  # <7 digits dropped to NaN


# ==========================================================
# STAGE 4: MISSING VALUE ENGINE TESTS
# ==========================================================
def test_missing_handler_strategies():
    df = pd.DataFrame({
        "city": ["NYC", "NYC", "NYC", "SFO", "SFO", "SFO"],
        "salary": [100000.0, 110000.0, np.nan, 200000.0, 210000.0, np.nan],
        "category": ["Tech", "Tech", np.nan, "Finance", "Finance", "Finance"],
        "empty_col": [np.nan, np.nan, np.nan, np.nan, 10.0, np.nan]  # >50% empty
    })
    engine = MissingValueEngine()
    out_df, changes, reviews = engine.process(df, detected_types={"salary": "numeric", "category": "categorical"})

    # Salary in NYC group should impute NYC median (105000)
    assert out_df["salary"].iloc[2] == 105000.0
    # Salary in SFO group should impute SFO median (205000)
    assert out_df["salary"].iloc[5] == 205000.0
    # Category imputed with mode (Finance has 3 occurrences, Tech has 2)
    assert out_df["category"].iloc[2] == "Finance"
    # Column > 50% empty must not be auto-imputed
    assert out_df["empty_col"].isna().sum() == 5
    assert any(r.suggested_value == "consider_dropping_column" for r in reviews)


# ==========================================================
# STAGE 5: DEDUPLICATION TESTS
# ==========================================================
def test_deduplicator_exact_and_fuzzy():
    df = pd.DataFrame({
        "name": ["John Smith", "John Smith", "Jon Smith", "Alice Wonderland"],
        "email": ["john@example.com", "john@example.com", "john@example.com", "alice@example.com"],
        "phone": ["1234567890", "1234567890", "1234567890", "9876543210"]
    })
    engine = DeduplicatorEngine()
    out_df, changes, reviews = engine.process(df)

    # 1 exact duplicate dropped + 1 fuzzy dupe ("Jon Smith" vs "John Smith" on same email) merged/dropped
    assert len(out_df) == 2
    assert "John Smith" in out_df["name"].values
    assert "Alice Wonderland" in out_df["name"].values


# ==========================================================
# STAGE 6: OUTLIER DETECTION TESTS
# ==========================================================
def test_outlier_detection_flag_only():
    df = pd.DataFrame({
        "salary": [50000, 52000, 53000, 51000, 54000, 52000, 50000000]  # 50M is extreme outlier
    })
    engine = OutlierDetectorEngine()
    out_df, changes, stats = engine.process(df, detected_types={"salary": "numeric"})

    # Non-destructive: row count must remain identical
    assert len(out_df) == 7
    assert "is_outlier_salary" in out_df.columns
    assert out_df["is_outlier_salary"].iloc[-1] == True
    assert out_df["is_outlier_salary"].iloc[0] == False
    assert stats["salary"]["count"] == 1


# ==========================================================
# STAGE 7: VALIDATOR TESTS
# ==========================================================
def test_validator_assertions():
    df = pd.DataFrame({
        "name": ["Alice", "Bob"],
        "age": [30.0, 45.0],
        "email": ["alice@example.com", "bob@example.com"]
    })
    cfg = CleaningConfig()
    cfg.validator.required_columns = ["name", "email"]
    
    passed, failures, checks = validate_cleaning_result(
        df=df,
        rows_in=2,
        dropped_rows=0,
        exact_dupes_removed=0,
        fuzzy_dupes_removed=0,
        config=cfg
    )
    assert passed is True
    assert len(failures) == 0


# ==========================================================
# STAGE 8: REPORT & QUALITY SCORE TESTS
# ==========================================================
def test_report_generation():
    reporter = ReportGenerator()
    prof_b = {"dataset": {"row_count": 100, "duplicate_rows": 5, "missing_cell_percentage": 15.0}}
    prof_a = {"dataset": {"row_count": 95, "duplicate_rows": 0, "missing_cell_percentage": 0.0}}
    changes = [ChangeRecord("missing", "age", 1, np.nan, 30.0, "mean_imputation", 0.9)]
    reviews = [ReviewItem("row_1", "email", "bad", np.nan, "Invalid email", 0.95)]

    score = reporter.compute_quality_score(prof_b, prof_a, changes, reviews)
    assert score["overall_after"] > score["overall_before"]

    md = reporter.generate_markdown_report(prof_b, prof_a, changes, reviews, score, {"passed": True}, {})
    assert "Automated Data Cleaning Audit Report" in md
    assert "Overall Quality Score" in md


# ==========================================================
# END-TO-END PIPELINE & IDEMPOTENCY ACCEPTANCE TESTS
# ==========================================================
def test_end_to_end_on_messy_fixture(messy_fixture_df):
    """Verify acceptance criteria on ~2000 row messy fixture."""
    n_initial = len(messy_fixture_df)
    assert n_initial >= 1900

    cfg = CleaningConfig()
    cfg.validator.required_columns = ["name", "city"]
    cfg.export_reports = True
    cfg.output_dir = "tests/test_output"

    result = clean_dataset(messy_fixture_df, config=cfg)

    # 1. CleaningResult contains valid attributes
    assert isinstance(result, CleaningResult)
    assert not result.clean_df.empty
    assert len(result.changes) > 0
    assert isinstance(result.review_queue, pd.DataFrame)
    assert result.quality_score["overall_after"] >= 85.0

    # 2. Exact dupes removed
    assert result.clean_df.duplicated().sum() == 0

    # 3. Numeric salary parsed and typed
    assert pd.api.types.is_numeric_dtype(result.clean_df["salary"])

    # 4. City standardized (near-duplicates like "new york " merged)
    ny_count = result.clean_df["city"].value_counts().get("New York", 0)
    assert ny_count > 0
    assert "new york " not in result.clean_df["city"].values
    assert "NEW-YORK" not in result.clean_df["city"].values

    # 5. Outliers flagged without row deletion
    assert "is_outlier_salary" in result.clean_df.columns
    assert result.clean_df["is_outlier_salary"].sum() >= 3

    # 6. Review queue contains low-confidence/invalid decisions
    assert len(result.review_queue) > 0

    # 7. Reports generated
    assert Path(result.report_path).exists()


def test_pipeline_idempotency(messy_fixture_df):
    """Running clean_dataset twice yields identical output."""
    cfg = CleaningConfig()
    cfg.export_reports = False

    result1 = clean_dataset(messy_fixture_df, config=cfg)
    clean_once = result1.clean_df.copy(deep=True)

    result2 = clean_dataset(clean_once, config=cfg)
    clean_twice = result2.clean_df.copy(deep=True)

    # Compare values
    pd.testing.assert_frame_equal(clean_once, clean_twice, check_dtype=False)


@pytest.mark.asyncio
async def test_clean_api_endpoint():
    """Test POST /api/clean endpoint logic."""
    from main import clean_data_file
    from fastapi import UploadFile
    import io
    import json

    csv_content = (
        'name,salary,city\n'
        'Alice,"$50,000",New York\n'
        'Bob,"$60,000",new york \n'
        'Charlie,N/A,Chicago\n'
        'Alice,"$50,000",New York\n'
    ).encode("utf-8")

    upload_file = UploadFile(
        file=io.BytesIO(csv_content),
        filename="test_upload.csv"
    )

    response = await clean_data_file(file=upload_file)
    assert response.status_code == 200
    data = json.loads(response.body.decode("utf-8"))
    assert data["status"] == "success"
    assert data["rows_before"] == 4
    assert data["rows_after"] == 3  # 1 duplicate dropped
    assert "quality_score" in data
    assert "preview" in data
    assert "download_urls" in data

