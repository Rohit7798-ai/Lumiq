import os
import pytest
import pandas as pd
import numpy as np
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_test_files():
    os.makedirs("uploads", exist_ok=True)
    df = pd.DataFrame({
        "ID": [1, 2, 2, 3, 4, 5, 6],
        "Customer_Name": ["  Alice ", "BOB", "BOB", "Charlie", "  David", np.nan, "Frank  "],
        "Age": ["25", "30", "30", np.nan, "45", "50", "invalid_age"],
        "Salary": ["$50,000", "$60,000", "$60,000", "$75,000", "$100,000", "$120,000", "$80,000"],
        "Join_Date": ["2023-01-15", "2023/02/20", "2023/02/20", "15-03-2023", "2023-04-01", "2023-05-01", "2023-06-01"],
        "Active": ["yes", "no", "no", "TRUE", "false", "Y", "N"],
        "Empty_Col": [np.nan, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan],
    })
    test_path = os.path.join("uploads", "test_e2e_dirty.csv")
    df.to_csv(test_path, index=False)
    yield
    if os.path.exists(test_path):
        try:
            os.remove(test_path)
        except:
            pass
    clean_path = os.path.join("uploads", "cleaned_test_e2e_dirty.csv")
    if os.path.exists(clean_path):
        try:
            os.remove(clean_path)
        except:
            pass

def test_complete_cleaning_api_flow():
    # 1. Quality scan
    res = client.post("/api/clean/scan", json={"filename": "test_e2e_dirty.csv"})
    assert res.status_code == 200
    scan_json = res.json()
    assert scan_json["summary"]["duplicate_rows"] >= 1
    assert scan_json["summary"]["empty_cols"] >= 1
    assert len(scan_json["suggestions"]) >= 2

    # 2. Auto-clean
    res_auto = client.post("/api/clean/auto", json={
        "filename": "test_e2e_dirty.csv",
        "safe_only": False
    })
    assert res_auto.status_code == 200
    auto_json = res_auto.json()
    assert auto_json["clean_filename"] == "cleaned_test_e2e_dirty.csv"
    assert auto_json["after_stats"]["duplicate_rows"] == 0
    assert "Empty_Col" not in auto_json["preview"]["columns"]
    assert auto_json["quality_score"] > 80

    # 3. Paginated Preview
    res_prev = client.post("/api/clean/preview", json={
        "filename": "cleaned_test_e2e_dirty.csv",
        "page": 1,
        "page_size": 10
    })
    assert res_prev.status_code == 200
    prev_json = res_prev.json()
    assert prev_json["total_rows"] > 0
    assert len(prev_json["data"]) > 0

    # 4. Atomic operation (e.g. text standardization)
    res_op = client.post("/api/clean/operation", json={
        "filename": "test_e2e_dirty.csv",
        "clean_filename": "cleaned_test_e2e_dirty.csv",
        "operation": "standardize_text",
        "params": {"column": "Customer_Name", "casing": "title"}
    })
    assert res_op.status_code == 200
    op_json = res_op.json()
    assert "Customer_Name" in op_json["change_record"]["column"]

    # 5. Validation Check
    res_val = client.post("/api/clean/validate", json={
        "filename": "test_e2e_dirty.csv",
        "clean_filename": "cleaned_test_e2e_dirty.csv"
    })
    assert res_val.status_code == 200
    val_json = res_val.json()
    assert val_json["ready_for_analysis"] is True

    # 6. Reset to original
    res_reset = client.post("/api/clean/reset", json={
        "filename": "test_e2e_dirty.csv",
        "clean_filename": "cleaned_test_e2e_dirty.csv"
    })
    assert res_reset.status_code == 200
    reset_json = res_reset.json()
    assert reset_json["preview"]["total_rows"] == 7
