"""
Tests for cleaning_service and data cleaning API endpoints.
"""

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import pytest
import pandas as pd
import numpy as np
import os
import shutil

from services.cleaning_service import (
    scan_dataset_quality,
    run_auto_clean,
    apply_atomic_operation,
    process_cleaning_chat,
    get_paginated_preview,
    validate_clean_dataset,
    export_cleaning_asset,
    get_clean_filepath,
)

TEST_UPLOADS = "uploads"


@pytest.fixture
def sample_messy_csv(tmp_path):
    """Create a sample messy dataset for testing."""
    os.makedirs(TEST_UPLOADS, exist_ok=True)
    df = pd.DataFrame({
        "Name": ["John Doe", "Jane Smith", "John Doe", " Bob ", "Alice"],
        "Age": [25, np.nan, 25, 150, 29],
        "Salary": ["$50,000", "$60,000", "$50,000", "45000", "$75,000 "],
        "City": ["New York", "new york", "New York", "Chicago", "CHICAGO"],
        "Date": ["2024-01-01", "2024-01-02", "2024-01-01", "invalid_date", "2024-01-05"],
        "Empty_Col": [np.nan, np.nan, np.nan, np.nan, np.nan],
    })
    filename = "test_cleaning_fixture.csv"
    filepath = os.path.join(TEST_UPLOADS, filename)
    df.to_csv(filepath, index=False)
    yield filename, filepath
    if os.path.exists(filepath):
        os.remove(filepath)
    clean_f, clean_p = get_clean_filepath(filename)
    if os.path.exists(clean_p):
        os.remove(clean_p)


def test_scan_dataset_quality(sample_messy_csv):
    filename, filepath = sample_messy_csv
    scan = scan_dataset_quality(filepath)

    assert scan["summary"]["total_rows"] == 5
    assert scan["summary"]["total_columns"] == 6
    assert scan["summary"]["duplicate_rows"] == 1
    assert scan["summary"]["missing_values"] >= 5
    assert scan["summary"]["empty_cols"] >= 1
    assert len(scan["suggestions"]) > 0

    # Ensure suggestions contain duplicates and empty col
    sug_ops = [s["operation"] for s in scan["suggestions"]]
    assert "remove_duplicates" in sug_ops
    assert "drop_column" in sug_ops


def test_run_auto_clean(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)

    res = run_auto_clean(filepath, clean_fp)
    assert res["status"] == "success"
    assert res["after_stats"]["duplicate_rows"] == 0
    assert len(res["change_log"]) > 0
    assert len(res["python_code"]) > 0
    assert os.path.exists(clean_fp)

    clean_df = pd.read_csv(clean_fp)
    assert len(clean_df) < 5  # Duplicate removed


def test_apply_atomic_operation_remove_dupes(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)

    res = apply_atomic_operation(filepath, clean_fp, "remove_duplicates", {})
    assert res["status"] == "success"
    assert res["stats"]["rows"] == 4
    assert res["stats"]["duplicate_rows"] == 0


def test_apply_atomic_operation_fill_missing(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)

    res = apply_atomic_operation(filepath, clean_fp, "fill_missing", {"column": "Age", "strategy": "median"})
    assert res["status"] == "success"
    clean_df = pd.read_csv(clean_fp)
    assert clean_df["Age"].isna().sum() == 0


def test_apply_atomic_operation_edit_cell(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)

    res = apply_atomic_operation(filepath, clean_fp, "edit_cell", {"row_index": 0, "column": "Name", "new_value": "Johnny"})
    assert res["status"] == "success"
    clean_df = pd.read_csv(clean_fp)
    assert clean_df.at[0, "Name"] == "Johnny"


def test_get_paginated_preview(sample_messy_csv):
    filename, filepath = sample_messy_csv
    prev = get_paginated_preview(filepath, page=1, page_size=2)
    assert len(prev["data"]) == 2
    assert prev["total_pages"] == 3
    assert prev["total_rows"] == 5


def test_validate_clean_dataset(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)
    val = validate_clean_dataset(filepath)
    assert "checks" in val
    assert len(val["checks"]) >= 4


def test_export_cleaning_asset(sample_messy_csv):
    filename, filepath = sample_messy_csv
    clean_fn, clean_fp = get_clean_filepath(filename)
    
    # Export CSV
    csv_bytes, csv_name, csv_mime = export_cleaning_asset(filename, clean_fn, "csv")
    assert len(csv_bytes) > 0
    assert csv_mime == "text/csv"

    # Export Python
    py_bytes, py_name, py_mime = export_cleaning_asset(filename, clean_fn, "python")
    assert len(py_bytes) > 0
    assert b"import pandas as pd" in py_bytes

    # Export Notebook
    nb_bytes, nb_name, nb_mime = export_cleaning_asset(filename, clean_fn, "notebook")
    assert len(nb_bytes) > 0
    assert b"cells" in nb_bytes
