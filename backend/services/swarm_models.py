"""
swarm_models.py — Pydantic v2 data models & LangGraph state for the Multi-Agent Swarm.

Defines the typed contracts between every agent in the pipeline:
  Router → Data → Analysis → Visualization → Critic → Dashboard Assembler

All agents read/write through the shared SwarmState TypedDict.
"""

import time
import uuid
from typing import Any, TypedDict

from pydantic import BaseModel, Field

# ═══════════════════════════════════════════════════════════════════════
# LangGraph State — shared across all agents
# ═══════════════════════════════════════════════════════════════════════


class SwarmState(TypedDict):
    """Central state that flows through the entire LangGraph swarm pipeline."""

    # User input
    user_query: str
    data_source_path: str  # path to uploaded file
    data_source_type: str  # "csv" | "excel"
    options: dict[str, Any]  # dashboard_style, theme, etc.

    # Pipeline tracking
    active_agent: str
    iteration_count: int  # critic revision loop counter (max 3)
    judge_iteration_count: int | None  # judge revision loop counter (max 2)
    job_id: str

    # Agent outputs (populated as pipeline progresses)
    decomposed_queries: list[str] | None
    router_plan: dict[str, Any] | None
    data_profile: dict[str, Any] | None
    cleaned_data_path: str | None
    analysis_results: dict[str, Any] | None
    charts: list[dict[str, Any]] | None
    critic_feedback: dict[str, Any] | None
    dashboard_config: dict[str, Any] | None

    # Tool Execution outputs
    tool_plan: list[dict[str, Any]] | None
    tool_results: list[dict[str, Any]] | None
    execution_method: str | None  # "tools" | "sandbox" | "fallback"
    sandbox_code: str | None

    # Error tracking
    error: str | None
    agent_logs: list[dict[str, Any]]


# ═══════════════════════════════════════════════════════════════════════
# Router Agent output
# ═══════════════════════════════════════════════════════════════════════


class RouterPlan(BaseModel):
    """JSON plan output from the Router Agent."""

    data_sources: list[str] = Field(
        default_factory=list, description="Types of data sources needed"
    )
    analysis_types: list[str] = Field(
        default_factory=list,
        description="descriptive, diagnostic, predictive, prescriptive",
    )
    chart_types: list[str] = Field(
        default_factory=list, description="Recommended chart types"
    )
    dashboard_layout: str = Field(
        default="grid", description="grid | story | kpi-focused"
    )
    special_requirements: list[str] = Field(default_factory=list)
    summary: str = Field(default="", description="Brief summary of the analysis plan")


# ═══════════════════════════════════════════════════════════════════════
# Data Agent output
# ═══════════════════════════════════════════════════════════════════════


class ColumnProfile(BaseModel):
    """Profile for a single column."""

    name: str
    dtype: str
    null_count: int
    null_pct: float
    unique_count: int
    sample_values: list[Any] = Field(default_factory=list)


class DataProfile(BaseModel):
    """Complete data profile from the Data Agent."""

    status: str = "cleaned"
    row_count: int = 0
    column_count: int = 0
    columns: list[ColumnProfile] = Field(default_factory=list)
    missing_value_actions: list[str] = Field(default_factory=list)
    outlier_actions: list[str] = Field(default_factory=list)
    type_conversions: list[str] = Field(default_factory=list)
    sample_rows: list[dict[str, Any]] = Field(default_factory=list)
    file_path: str = ""
    schema_summary: str = ""


# ═══════════════════════════════════════════════════════════════════════
# Analysis Agent output
# ═══════════════════════════════════════════════════════════════════════


class KPIMetric(BaseModel):
    """A single KPI card metric."""

    label: str
    value: Any
    change_pct: float | None = None
    trend: str | None = None  # "up" | "down" | "flat"
    comparison: str | None = None  # "vs last month", "vs target"
    sparkline_data: list[float] = Field(default_factory=list)
    format: str = "number"  # "number" | "currency" | "percent"


class InsightItem(BaseModel):
    """A single insight from the analysis."""

    text: str
    category: str = "general"  # "trend", "anomaly", "correlation", "recommendation"
    importance: str = "medium"  # "high", "medium", "low"


class AnalysisResult(BaseModel):
    """Complete analysis output from the Analysis Agent."""

    descriptive_stats: dict[str, Any] = Field(default_factory=dict)
    correlations: dict[str, Any] | None = None
    time_series: dict[str, Any] | None = None
    clustering: dict[str, Any] | None = None
    regression: dict[str, Any] | None = None
    insights: list[InsightItem] = Field(default_factory=list)
    recommended_charts: list[dict[str, Any]] = Field(default_factory=list)
    kpi_metrics: list[KPIMetric] = Field(default_factory=list)
    statistical_significance: dict[str, Any] = Field(default_factory=dict)
    narrative_summary: str = ""


# ═══════════════════════════════════════════════════════════════════════
# Visualization Agent output
# ═══════════════════════════════════════════════════════════════════════


class ChartSpec(BaseModel):
    """A single chart specification with Plotly JSON."""

    chart_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    chart_type: str  # "line", "bar", "scatter", "heatmap", etc.
    title: str
    plotly_json: dict[str, Any] = Field(default_factory=dict)
    insight_annotation: str = ""
    width: int = 1  # grid columns to span (1-3)
    height: int = 1  # grid rows to span


# ═══════════════════════════════════════════════════════════════════════
# Critic Agent output
# ═══════════════════════════════════════════════════════════════════════


class CriticIssue(BaseModel):
    """A single issue found by the Critic Agent."""

    severity: str = "warning"  # "error" | "warning" | "info"
    category: str = ""  # "data_accuracy", "chart", "statistics", "accessibility"
    description: str = ""
    target_agent: str = ""  # which agent should fix this
    suggestion: str = ""


class CriticReview(BaseModel):
    """Quality review from the Critic Agent."""

    status: str = "approved"  # "approved" | "revision_needed"
    issues: list[CriticIssue] = Field(default_factory=list)
    revision_notes: str = ""
    data_accuracy_score: float = 1.0  # 0.0–1.0
    chart_quality_score: float = 1.0
    insight_quality_score: float = 1.0


# ═══════════════════════════════════════════════════════════════════════
# Dashboard Assembler output
# ═══════════════════════════════════════════════════════════════════════


class DashboardHeader(BaseModel):
    """Dashboard header configuration."""

    title: str = "Data Analysis Dashboard"
    subtitle: str = ""
    date_generated: str = ""
    data_source: str = ""


class FilterConfig(BaseModel):
    """Filter bar configuration."""

    date_range_enabled: bool = True
    date_presets: list[str] = Field(
        default_factory=lambda: ["7d", "30d", "3mo", "1yr", "custom"]
    )
    category_options: list[str] = Field(default_factory=list)
    region_options: list[str] = Field(default_factory=list)
    additional_filters: list[dict[str, Any]] = Field(default_factory=list)


class DashboardConfig(BaseModel):
    """Complete dashboard layout configuration."""

    header: DashboardHeader = Field(default_factory=DashboardHeader)
    kpi_cards: list[KPIMetric] = Field(default_factory=list)
    charts: list[ChartSpec] = Field(default_factory=list)
    filters: FilterConfig = Field(default_factory=FilterConfig)
    narrative_summary: str = ""
    insights: list[InsightItem] = Field(default_factory=list)
    layout: str = "grid"  # "grid" | "story" | "kpi-focused"
    theme: str = "dark"


# ═══════════════════════════════════════════════════════════════════════
# Job Management
# ═══════════════════════════════════════════════════════════════════════


class SwarmLogEntry(BaseModel):
    """A single log entry from the swarm pipeline."""

    timestamp: float = Field(default_factory=time.time)
    agent: str
    action: str
    message: str
    progress: int = 0


class SwarmJob(BaseModel):
    """Tracks the lifecycle of a swarm analysis job."""

    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: str = "queued"  # "queued" | "running" | "completed" | "failed"
    current_agent: str = ""
    progress: int = 0  # 0-100
    logs: list[SwarmLogEntry] = Field(default_factory=list)
    user_query: str = ""
    data_source_path: str = ""
    data_source_type: str = "csv"
    options: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error: str | None = None
    created_at: float = Field(default_factory=time.time)
    completed_at: float | None = None


# ═══════════════════════════════════════════════════════════════════════
# API Request / Response Models
# ═══════════════════════════════════════════════════════════════════════


class SwarmAnalyzeRequest(BaseModel):
    """Request body for POST /api/swarm/analyze."""

    query: str
    filename: str
    options: dict[str, Any] = Field(
        default_factory=lambda: {
            "dashboard_style": "grid",
            "theme": "dark",
        }
    )


class SwarmAnalyzeResponse(BaseModel):
    """Response for POST /api/swarm/analyze."""

    job_id: str
    status: str = "queued"


class SwarmStatusResponse(BaseModel):
    """Response for GET /api/swarm/status/{job_id}."""

    status: str
    current_agent: str
    progress: int
    logs: list[SwarmLogEntry]


class SwarmResultResponse(BaseModel):
    """Response for GET /api/swarm/result/{job_id}."""

    dashboard_config: dict[str, Any] | None = None
    charts: list[dict[str, Any]] = Field(default_factory=list)
    insights: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None


class SwarmFeedbackRequest(BaseModel):
    """Request body for POST /api/swarm/feedback."""

    job_id: str
    feedback: str


class SwarmWSMessage(BaseModel):
    """WebSocket message sent to frontend during pipeline execution."""

    agent: str
    action: str
    message: str
    progress: int = 0
    status: str = "running"
