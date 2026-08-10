import time

import numpy as np
import pandas as pd
import pytest
from services.code_sandbox import execute_in_sandbox


@pytest.fixture
def tiny_df():
    return pd.DataFrame(
        {"sales": [10, 20, 30], "cost": [5, 10, 15], "hours": [2, 2, 2]}
    )


def test_ast_validation_success():
    # Valid mathematical operation
    code = "result = (df['sales'] - df['cost']) / df['hours']"
    res = execute_in_sandbox(
        code, pd.DataFrame({"sales": [10], "cost": [5], "hours": [2]})
    )
    assert res["status"] == "success"
    assert res["result"] == [2.5]


def test_ast_validation_syntax_error(tiny_df):
    code = "result = (df['sales'] - "
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] in ("error", "security_error")
    # For AST errors, the message can be in 'error' or 'traceback'/'details'
    err_msg = (
        res.get("error", "") + str(res.get("details", "")) + res.get("traceback", "")
    )
    assert "syntax" in err_msg.lower()


def test_ast_validation_restricted_imports(tiny_df):
    code = "import os\nos.system('echo hi')"
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] in ("error", "security_error")
    err_msg = (
        res.get("error", "") + str(res.get("details", "")) + res.get("traceback", "")
    )
    assert any(
        word in err_msg.lower() for word in ("import", "restricted", "block", "system")
    )


def test_ast_validation_restricted_from_imports(tiny_df):
    code = "from sys import modules"
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] == "error"
    assert "import" in res["error"].lower()


def test_ast_validation_restricted_calls(tiny_df):
    # Call to open()
    code = "f = open('file.txt', 'r')"
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] in ("error", "security_error")
    err_msg = (
        res.get("error", "") + str(res.get("details", "")) + res.get("traceback", "")
    )
    assert "open" in err_msg.lower()

    # Call to eval()
    code = "eval('1+1')"
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] in ("error", "security_error")
    err_msg2 = (
        res.get("error", "") + str(res.get("details", "")) + res.get("traceback", "")
    )
    assert "eval" in err_msg2.lower()


def test_ast_validation_dunder_protection(tiny_df):
    code = "result = df.__class__.__bases__"
    res = execute_in_sandbox(code, tiny_df)
    assert res["status"] in ("error", "security_error")
    err_msg = (
        res.get("error", "") + str(res.get("details", "")) + res.get("traceback", "")
    )
    assert "dunder" in err_msg.lower() or "attribute" in err_msg.lower()


def test_sandbox_timeout(tiny_df):
    # Infinite loop code
    code = """
x = 0
while True:
    x += 1
"""
    res = execute_in_sandbox(code, tiny_df, timeout=2)
    assert res["status"] == "error"
    assert "timed out" in res["error"].lower()


def test_sandbox_memory_sampling():
    # Make a large dataframe (> 100K rows)
    large_df = pd.DataFrame({"sales": np.random.randint(0, 100, 150000)})
    code = "result = len(df)"
    res = execute_in_sandbox(code, large_df)
    assert res["status"] == "success"
    # Large DataFrame should be sampled to 100,000 rows
    assert res["result"] == 100000


def test_sandbox_performance(tiny_df):
    # Verify that multiple consecutive executions are fast (using pre-warmed processes)
    code = "result = 1 + 1"

    # Run once to ensure manager is initialized and has pre-warmed the queue
    execute_in_sandbox(code, tiny_df)
    # Let's wait a tiny bit to make sure both warm workers are fully booted in the queue
    time.sleep(2.5)

    # Measure next two runs
    start_time = time.perf_counter()

    res1 = execute_in_sandbox(code, tiny_df)
    assert res1["status"] == "success"
    assert res1["result"] == 2

    res2 = execute_in_sandbox(code, tiny_df)
    assert res2["status"] == "success"
    assert res2["result"] == 2

    duration = time.perf_counter() - start_time
    # Two consecutive executions with warm workers should take < 1.0 second total (allow more on Windows)
    import sys

    max_allowed = 10.0 if sys.platform == "win32" else 1.0
    assert duration < max_allowed


def test_sandbox_dataframe_truncation():
    # Make a DataFrame with 150 rows
    df = pd.DataFrame({"val": range(150)})
    code = "result = df"
    res = execute_in_sandbox(code, df)
    assert res["status"] == "success"
    # Result should be cleaned and truncated to 100 rows
    assert isinstance(res["result"], list)
    assert len(res["result"]) == 100
    assert res["result"][0]["val"] == 0


def test_execute_code_value_error_interception():
    import os
    import tempfile

    from services.code_executor import execute_code

    # Create temp CSV
    fd, path = tempfile.mkstemp(suffix=".csv")
    try:
        with os.fdopen(fd, "w") as f:
            f.write("col1,col2\n1,2\n")

        # Create a code block that raises ValueError with 'n_samples=0'
        code = "raise ValueError('With n_samples=0, the dataset is empty.')"
        res = execute_code(code, path)

        assert res["success"] is False
        assert "empty dataset" in res["error"]
    finally:
        os.remove(path)
