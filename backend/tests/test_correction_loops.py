import pytest
import os
import tempfile
import pandas as pd
from unittest.mock import AsyncMock, MagicMock, patch
from services.langgraph_agent import agent_graph
from services.dashboard_agent import dashboard_agent_graph

# Mock API Key to bypass environment check
os.environ["NVIDIA_NIM_API_KEY"] = "dummy_key_for_testing"

# Helper to create temporary CSV files
def create_temp_csv(data: dict) -> str:
    temp_dir = os.path.join("uploads", "test_temp")
    os.makedirs(temp_dir, exist_ok=True)
    temp_file = tempfile.NamedTemporaryFile(dir=temp_dir, suffix=".csv", delete=False)
    df = pd.DataFrame(data)
    df.to_csv(temp_file.name, index=False)
    temp_file.close()
    return temp_file.name

@pytest.mark.asyncio
async def test_langgraph_correction_loop():
    """Test that langgraph_agent successfully retries on error and self-corrects."""
    data_path = create_temp_csv({
        "Name": ["Alice", "Bob"],
        "Score": [88, 95]
    })

    # Sequential LLM calls:
    # 1. First code generation (will fail because of a syntax error)
    # 2. Second code generation (corrected code)
    mock_responses = [
        # Call 1: Generate bad code (missing closing quote/brace or invalid pandas code)
        MagicMock(content="result = {'type': 'text', 'narrative': 'Broken code..."),
        # Call 2: Generate corrected code
        MagicMock(content="result = {'type': 'text', 'narrative': 'Fixed code!', 'data': df['Score'].mean()}"),
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.langgraph_agent.get_generator_llm", return_value=mock_llm):
        initial_state = {
            "query": "What is the average score?",
            "file_path": data_path,
            "schema": "Name (object), Score (int64)",
            "code": None,
            "result": None,
            "error": None,
            "output_type": None,
            "attempts": 0
        }
        
        final_state = await agent_graph.ainvoke(initial_state)
        
        assert final_state["error"] is None
        assert final_state["attempts"] == 2
        assert final_state["result"]["data"] == 91.5
        assert final_state["result"]["narrative"] == "Fixed code!"

    if os.path.exists(data_path):
        os.remove(data_path)


@pytest.mark.asyncio
async def test_dashboard_correction_loop():
    """Test that dashboard_agent successfully retries on error and self-corrects."""
    data_path = create_temp_csv({
        "Name": ["Alice", "Bob"],
        "Score": [88, 95]
    })

    # Sequential LLM calls:
    # 1. First code generation (fails)
    # 2. Second code generation (succeeds)
    mock_responses = [
        MagicMock(content="result = {'type': 'text', 'narrative': 'Broken..."),
        MagicMock(content="result = {'type': 'text', 'narrative': 'Fixed!', 'data': df['Score'].max(), 'action': None, 'suggested_questions': ['q1', 'q2', 'q3']}"),
    ]

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=mock_responses)

    with patch("services.dashboard_agent.get_generator_llm", return_value=mock_llm):
        initial_state = {
            "query": "What is the max score?",
            "file_path": data_path,
            "schema": "Name (object), Score (int64)",
            "dashboard_state": {"filters": {}, "kpis": {}, "mappings": {}},
            "history": [],
            "code": None,
            "result": None,
            "error": None,
            "output_type": None,
            "attempts": 0
        }
        
        final_state = await dashboard_agent_graph.ainvoke(initial_state)
        
        assert final_state["error"] is None
        assert final_state["attempts"] == 2
        assert final_state["result"]["data"] == 95
        assert final_state["result"]["narrative"] == "Fixed!"
        assert len(final_state["result"]["suggested_questions"]) == 3

    if os.path.exists(data_path):
        os.remove(data_path)
