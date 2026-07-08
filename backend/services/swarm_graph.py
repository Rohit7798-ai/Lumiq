"""
swarm_graph.py — LangGraph StateGraph wiring for the Multi-Agent Swarm.

Pipeline:
  START → Router → Data → Analysis → Visualization → Critic
                                                        ↓
                                                approved / max revisions
                                                        ↓
                                        START ← Analysis ← Judge (fail score < 0.75)
                                                        ↓
                                                 (pass score >= 0.75)
                                                        ↓
                                                Dashboard Assembler → END
"""

import asyncio
import logging
from typing import Any, Dict

from langgraph.graph import END, START, StateGraph

from services.swarm_agents import (
    analysis_agent_node,
    critic_agent_node,
    dashboard_assembler_node,
    data_agent_node,
    decomposer_agent_node,
    router_agent_node,
    visualization_agent_node,
    judge_agent_node,
)
from services.tool_executor import tool_executor_node
from services.swarm_models import SwarmState

logger = logging.getLogger("julius.swarm.graph")

# ── Global pipeline timeout (5 minutes) ──────────────────────────────
PIPELINE_TIMEOUT_SECONDS = 300


# ── Conditional edge: Critic → next agent ────────────────────────────

def _critic_routing(state: SwarmState) -> str:
    """Routes from Critic Agent based on review outcome.

    - If approved → judge_agent
    - If revision_needed and iteration_count < 3 → visualization_agent
    - If revision_needed but iteration_count >= 3 → judge_agent (force)
    """
    feedback = state.get("critic_feedback", {})
    iteration = state.get("iteration_count", 0)

    if feedback.get("status") == "revision_needed" and iteration < 3:
        logger.info(f"🔄 Critic routing: revision round {iteration + 1}")
        return "visualization_agent"
    else:
        logger.info("✅ Critic routing: approved → judge_agent")
        return "judge_agent"


# ── Conditional edge: Judge → next agent ─────────────────────────────

def _judge_routing(state: SwarmState) -> str:
    """Routes from Judge Agent based on pipeline quality score.

    - If approved (status != "revision_needed") → dashboard_assembler
    - If revision_needed → analysis_agent
    """
    feedback = state.get("critic_feedback", {})
    if feedback.get("status") == "revision_needed":
        logger.info("⚖️ Judge routing: FAIL → loop back to analysis_agent")
        return "analysis_agent"
    else:
        logger.info("⚖️ Judge routing: PASS → dashboard_assembler")
        return "dashboard_assembler"


# ── Error check edge: skip pipeline on load failure ──────────────────

def _check_error(state: SwarmState) -> str:
    """If any agent set an error, skip to END."""
    if state.get("error"):
        logger.error(f"❌ Pipeline error: {state['error']}")
        return "end"
    return "continue"


# ── Build the compiled graph ─────────────────────────────────────────

def build_swarm_graph():
    """Builds and compiles the 8-agent swarm StateGraph.

    Flow:
        START → decomposer → router → data → analysis → viz → critic
                                                                ↓
                                                     approved → judge
                                                                ↓
                                                      approved → assembler → END
                                                      revision → analysis (loop max 2)
    """
    builder = StateGraph(SwarmState)

    # ── Add nodes ────────────────────────────────────────────────────
    builder.add_node("decomposer_agent", decomposer_agent_node)
    builder.add_node("router_agent", router_agent_node)
    builder.add_node("data_agent", data_agent_node)
    builder.add_node("analysis_agent", analysis_agent_node)
    builder.add_node("tool_executor", tool_executor_node)
    builder.add_node("visualization_agent", visualization_agent_node)
    builder.add_node("critic_agent", critic_agent_node)
    builder.add_node("judge_agent", judge_agent_node)
    builder.add_node("dashboard_assembler", dashboard_assembler_node)

    # ── Add edges ────────────────────────────────────────────────────

    # START → Decomposer
    builder.add_edge(START, "decomposer_agent")

    # Decomposer → Router
    builder.add_edge("decomposer_agent", "router_agent")

    # Router → Data (always)
    builder.add_edge("router_agent", "data_agent")

    # Data → Analysis (conditional: skip if error)
    builder.add_conditional_edges(
        "data_agent",
        _check_error,
        {"continue": "analysis_agent", "end": END},
    )

    # Analysis → Tool Executor (conditional: skip if error)
    builder.add_conditional_edges(
        "analysis_agent",
        _check_error,
        {"continue": "tool_executor", "end": END},
    )

    # Tool Executor → Visualization (conditional: skip if error)
    builder.add_conditional_edges(
        "tool_executor",
        _check_error,
        {"continue": "visualization_agent", "end": END},
    )

    # Visualization → Critic (always)
    builder.add_edge("visualization_agent", "critic_agent")

    # Critic → Visualization (revision) or Judge (approved)
    builder.add_conditional_edges(
        "critic_agent",
        _critic_routing,
        {
            "visualization_agent": "visualization_agent",
            "judge_agent": "judge_agent",
        },
    )

    # Judge → Analysis (revision) or Dashboard Assembler (pass)
    builder.add_conditional_edges(
        "judge_agent",
        _judge_routing,
        {
            "analysis_agent": "analysis_agent",
            "dashboard_assembler": "dashboard_assembler",
        },
    )

    # Dashboard Assembler → END
    builder.add_edge("dashboard_assembler", END)

    # ── Compile ──────────────────────────────────────────────────────
    return builder.compile()


# Export the compiled graph singleton
swarm_graph = build_swarm_graph()


# ── Runner with timeout ──────────────────────────────────────────────

async def run_swarm_pipeline(
    user_query: str,
    data_source_path: str,
    data_source_type: str = "csv",
    job_id: str = "",
    options: Dict[str, Any] = None,
    on_state_update=None,
) -> Dict[str, Any]:
    """Runs the full swarm pipeline with global timeout.

    Args:
        user_query: The user's analysis request
        data_source_path: Path to the uploaded data file
        data_source_type: "csv" or "excel"
        job_id: Unique job identifier
        options: Dashboard style, theme, etc.
        on_state_update: Async callback for real-time state updates

    Returns:
        Final SwarmState dict with dashboard_config or error
    """
    if options is None:
        options = {"dashboard_style": "grid", "theme": "dark"}

    initial_state: SwarmState = {
        "user_query": user_query,
        "data_source_path": data_source_path,
        "data_source_type": data_source_type,
        "options": options,
        "active_agent": "decomposer_agent",
        "iteration_count": 0,
        "judge_iteration_count": 0,  # Initialize new judge iteration counter
        "job_id": job_id,
        "decomposed_queries": None,
        "router_plan": None,
        "data_profile": None,
        "cleaned_data_path": None,
        "analysis_results": None,
        "charts": None,
        "critic_feedback": None,
        "dashboard_config": None,
        "tool_plan": None,
        "tool_results": None,
        "execution_method": "tools",
        "sandbox_code": None,
        "error": None,
        "agent_logs": [],
    }

    try:
        final_state = initial_state.copy()

        async def _run():
            nonlocal final_state
            async for event in swarm_graph.astream(initial_state):
                for node_name, state_update in event.items():
                    final_state = {**final_state, **state_update}

                    # Broadcast state updates if callback provided
                    if on_state_update:
                        try:
                            await on_state_update(node_name, state_update, final_state)
                        except Exception as e:
                            logger.warning(f"State update callback error: {e}")

        await asyncio.wait_for(_run(), timeout=PIPELINE_TIMEOUT_SECONDS)
        return final_state

    except asyncio.TimeoutError:
        logger.error(f"⏰ Pipeline timed out after {PIPELINE_TIMEOUT_SECONDS}s")
        return {
            **initial_state,
            "error": f"Pipeline timed out after {PIPELINE_TIMEOUT_SECONDS} seconds. Partial results may be available.",
            "active_agent": "timeout",
        }
    except Exception as e:
        logger.error(f"💥 Pipeline crashed: {e}")
        return {
            **initial_state,
            "error": str(e),
            "active_agent": "error",
        }
