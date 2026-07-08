"""
swarm_models.py — Pydantic v2 data models & LangGraph state for the Multi-Agent Swarm.

Defines the typed contracts between every agent in the pipeline:
  Router → Data → Analysis → Visualization → Critic → Dashboard Assembler

All agents read/write through the shared SwarmState TypedDict.
"""

import time
import uuid
from typing import Any, Dict, List, Optional, TypedDict

from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════
# LangGraph State — shared across all agents
# ═══════════════════════════════════════════════════════════════════════

class SwarmState(TypedDict):
    """Central state that flows through the entire LangGraph swarm pipeline."""
    # User input
    user_query: str
    data_source_path: str           # path to uploaded file
    data_source_type: str           # "csv" | "excel"
    options: Dict[str, Any]         # dashboard_style, theme, etc.

    # Pipeline tracking
    active_agent: str
    iteration_count: int            # critic revision loop counter (max 3)
    judge_iteration_count: Optional[int]  # judge revision loop counter (max 2)
    job_id: str

    # Agent outputs (populated as pipeline progresses)
    decomposed_queries: Optional[List[str]]
    router_plan: Optional[Dict[str, Any]]
    data_profile: Optional[Dict[str, Any]]
    cleaned_data_path: Optional[str]
    analysis_results: Optional[Dict[str, Any]]
    charts: Optional[List[Dict[str, Any]]]
    critic_feedback: Optional[Dict[str, Any]]
    dashboard_config: Optional[Dict[str, Any]]

    # Tool Execution outputs
    tool_plan: Optional[List[Dict[str, Any]]]
    tool_results: Optional[List[Dict[str, Any]]]
    execution_method: Optional[str]  # "tools" | "sandbox" | "fallback"
    sandbox_code: Optional[str]

    # Error tracking
    error: Optional[str]
    agent_logs: List[Dict[str, Any]]


# ═══════════════════════════════════════════════════════════════════════
# Router Agent output
# ═══════════════════════════════════════════════════════════════════════

class RouterPlan(BaseModel):
    """JSON plan output from the Router Agent."""
    data_sources: List[str] = Field(default_factory=list, description="Types of data sources needed")
    analysis_types: List[str] = Field(
        default_factory=list,
        description="descriptive, diagnostic, predictive, prescriptive"
    )
    chart_types: List[str] = Field(default_factory=list, description="Recommended chart types")
    dashboard_layout: str = Field(default="grid", description="grid | story | kpi-focused")
    special_requirements: List[str] = Field(default_factory=list)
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
    sample_values: List[Any] = Field(default_factory=list)


class DataProfile(BaseModel):
    """Complete data profile from the Data Agent."""
    status: str = "cleaned"
    row_count: int = 0
    column_count: int = 0
    columns: List[ColumnProfile] = Field(default_factory=list)
    missing_value_actions: List[str] = Field(default_factory=list)
    outlier_actions: List[str] = Field(default_factory=list)
    type_conversions: List[str] = Field(default_factory=list)
    sample_rows: List[Dict[str, Any]] = Field(default_factory=list)
    file_path: str = ""
    schema_summary: str = ""


# ═══════════════════════════════════════════════════════════════════════
# Analysis Agent output
# ═══════════════════════════════════════════════════════════════════════

class KPIMetric(BaseModel):
    """A single KPI card metric."""
    label: str
    value: Any
    change_pct: Optional[float] = None
    trend: Optional[str] = None     # "up" | "down" | "flat"
    comparison: Optional[str] = None  # "vs last month", "vs target"
    sparkline_data: List[float] = Field(default_factory=list)
    format: str = "number"          # "number" | "currency" | "percent"


class InsightItem(BaseModel):
    """A single insight from the analysis."""
    text: str
    category: str = "general"       # "trend", "anomaly", "correlation", "recommendation"
    importance: str = "medium"      # "high", "medium", "low"


class AnalysisResult(BaseModel):
    """Complete analysis output from the Analysis Agent."""
    descriptive_stats: Dict[str, Any] = Field(default_factory=dict)
    correlations: Optional[Dict[str, Any]] = None
    time_series: Optional[Dict[str, Any]] = None
    clustering: Optional[Dict[str, Any]] = None
    regression: Optional[Dict[str, Any]] = None
    insights: List[InsightItem] = Field(default_factory=list)
    recommended_charts: List[Dict[str, Any]] = Field(default_factory=list)
    kpi_metrics: List[KPIMetric] = Field(default_factory=list)
    statistical_significance: Dict[str, Any] = Field(default_factory=dict)
    narrative_summary: str = ""


# ═══════════════════════════════════════════════════════════════════════
# Visualization Agent output
# ═══════════════════════════════════════════════════════════════════════

class ChartSpec(BaseModel):
    """A single chart specification with Plotly JSON."""
    chart_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    chart_type: str                 # "line", "bar", "scatter", "heatmap", etc.
    title: str
    plotly_json: Dict[str, Any] = Field(default_factory=dict)
    insight_annotation: str = ""
    width: int = 1                  # grid columns to span (1-3)
    height: int = 1                 # grid rows to span


# ═══════════════════════════════════════════════════════════════════════
# Critic Agent output
# ═══════════════════════════════════════════════════════════════════════

class CriticIssue(BaseModel):
    """A single issue found by the Critic Agent."""
    severity: str = "warning"       # "error" | "warning" | "info"
    category: str = ""              # "data_accuracy", "chart", "statistics", "accessibility"
    description: str = ""
    target_agent: str = ""          # which agent should fix this
    suggestion: str = ""


class CriticReview(BaseModel):
    """Quality review from the Critic Agent."""
    status: str = "approved"        # "approved" | "revision_needed"
    issues: List[CriticIssue] = Field(default_factory=list)
    revision_notes: str = ""
    data_accuracy_score: float = 1.0    # 0.0–1.0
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
    date_presets: List[str] = Field(
        default_factory=lambda: ["7d", "30d", "3mo", "1yr", "custom"]
    )
    category_options: List[str] = Field(default_factory=list)
    region_options: List[str] = Field(default_factory=list)
    additional_filters: List[Dict[str, Any]] = Field(default_factory=list)


class DashboardConfig(BaseModel):
    """Complete dashboard layout configuration."""
    header: DashboardHeader = Field(default_factory=DashboardHeader)
    kpi_cards: List[KPIMetric] = Field(default_factory=list)
    charts: List[ChartSpec] = Field(default_factory=list)
    filters: FilterConfig = Field(default_factory=FilterConfig)
    narrative_summary: str = ""
    insights: List[InsightItem] = Field(default_factory=list)
    layout: str = "grid"            # "grid" | "story" | "kpi-focused"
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
    status: str = "queued"          # "queued" | "running" | "completed" | "failed"
    current_agent: str = ""
    progress: int = 0               # 0-100
    logs: List[SwarmLogEntry] = Field(default_factory=list)
    user_query: str = ""
    data_source_path: str = ""
    data_source_type: str = "csv"
    options: Dict[str, Any] = Field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: float = Field(default_factory=time.time)
    completed_at: Optional[float] = None


# ═══════════════════════════════════════════════════════════════════════
# API Request / Response Models
# ═══════════════════════════════════════════════════════════════════════

class SwarmAnalyzeRequest(BaseModel):
    """Request body for POST /api/swarm/analyze."""
    query: str
    filename: str
    options: Dict[str, Any] = Field(default_factory=lambda: {
        "dashboard_style": "grid",
        "theme": "dark",
    })


class SwarmAnalyzeResponse(BaseModel):
    """Response for POST /api/swarm/analyze."""
    job_id: str
    status: str = "queued"


class SwarmStatusResponse(BaseModel):
    """Response for GET /api/swarm/status/{job_id}."""
    status: str
    current_agent: str
    progress: int
    logs: List[SwarmLogEntry]


class SwarmResultResponse(BaseModel):
    """Response for GET /api/swarm/result/{job_id}."""
    dashboard_config: Optional[Dict[str, Any]] = None
    charts: List[Dict[str, Any]] = Field(default_factory=list)
    insights: List[Dict[str, Any]] = Field(default_factory=list)
    error: Optional[str] = None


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
