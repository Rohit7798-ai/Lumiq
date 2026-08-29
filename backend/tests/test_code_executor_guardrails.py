import pytest
import pandas as pd
import os
import tempfile
from services.code_executor import (
    execute_code, top_n_by_group, top_n_by_metric,
    safe_iloc, safe_get_column, normalize_analysis_result
)
from services.langgraph_agent import finalize_narrative_node


@pytest.fixture
def sample_csv():
    df = pd.DataFrame({
        "country": ["Germany", "Germany", "Australia", "USA", "USA", "USA"],
        "churn": [1, 0, 0, 1, 1, 0],
        "spend": [1463.73, 500.0, 300.0, 1200.0, 950.0, 1100.0]
    })
    temp_file = tempfile.NamedTemporaryFile(suffix=".csv", delete=False, mode="w", newline="")
    df.to_csv(temp_file.name, index=False)
    temp_file.close()
    yield temp_file.name
    if os.path.exists(temp_file.name):
        os.remove(temp_file.name)


def test_safe_iloc_empty_df():
    empty_df = pd.DataFrame(columns=["country", "churn"])
    # Must not raise IndexError
    assert safe_iloc(empty_df, "country", 0, default="Unknown") == "Unknown"
    assert safe_iloc(empty_df, None, 0, default=None) is None


def test_safe_iloc_valid_df():
    df = pd.DataFrame({"country": ["Germany", "USA"], "churn": [0, 1]})
    assert safe_iloc(df, "country", 0) == "Germany"
    assert safe_iloc(df, "churn", 1) == 1
    assert safe_iloc(df, "country", 5, default="N/A") == "N/A"


def test_safe_get_column():
    df = pd.DataFrame({"category": ["A", "B"], "count": [10, 20]})
    # In pandas 2.0+ value_counts().reset_index() has category and count
    col = safe_get_column(df, "index")
    assert col.tolist() == ["A", "B"]  # fallbacks to first column


def test_top_n_by_group():
    df = pd.DataFrame({
        "country": ["Germany", "Germany", "Australia", "USA", "USA", "USA"]
    })
    res = top_n_by_group(df, "country", n=2, ascending=False)
    assert "count" in res.columns
    assert len(res) == 2
    assert res.iloc[0]["country"] == "USA"
    assert res.iloc[0]["count"] == 3


def test_top_n_by_metric():
    df = pd.DataFrame({
        "country": ["Germany", "Australia", "USA"],
        "spend": [1463.73, 300.0, 1200.0]
    })
    res = top_n_by_metric(df, "spend", n=1, ascending=False)
    assert res.iloc[0]["country"] == "Germany"
    assert res.iloc[0]["spend"] == 1463.73


def test_safe_read_csv_in_sandbox(sample_csv):
    # Test that code calling pd.read_csv('your_data.csv') does NOT throw FileNotFoundError
    code = """
import pandas as pd
data = pd.read_csv('your_data.csv')
top = top_n_by_group(data, 'country', n=1)
result = {
    'type': 'table',
    'data': top.to_dict(orient='records'),
    'narrative': 'Top country calculated.'
}
"""
    res = execute_code(code, sample_csv)
    assert "error" not in res
    assert res.get("type") == "table"
    assert len(res.get("data", [])) == 1
    assert res["data"][0]["country"] == "USA"


def test_result_normalization_type_safety():
    # If type is 'text' but data is a list of records, it must be normalized to 'table'
    raw_res = {
        "type": "text",
        "narrative": "Segment breakdown",
        "data": [{"country": "Germany", "val": 100}, {"country": "Australia", "val": 50}]
    }
    normalized = normalize_analysis_result(raw_res)
    assert normalized["type"] == "table"


@pytest.mark.asyncio
async def test_finalize_narrative_surfaces_errors():
    state = {
        "query": "Test query",
        "file_path": "fake.csv",
        "error": "KeyError: 'count'",
        "result": {"error": "KeyError: 'count'"}
    }
    output = await finalize_narrative_node(state)
    res = output["result"]
    assert res["type"] == "error"
    assert "Analysis could not be completed" in res["narrative"]
    assert "Analysis complete for" not in res["narrative"]
