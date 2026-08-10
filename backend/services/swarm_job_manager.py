"""
swarm_job_manager.py — Job lifecycle management + WebSocket broadcasting.

Manages swarm analysis jobs:
  - In-memory job store (sufficient for dev; swap with Redis for prod)
  - Background pipeline execution
  - WebSocket event broadcasting per job
  - Auto-cleanup of temp files after 24 hours
"""

import asyncio
import logging
import os
import time
from typing import Any

from services.swarm_graph import run_swarm_pipeline
from services.swarm_models import SwarmJob, SwarmLogEntry, SwarmWSMessage

logger = logging.getLogger("julius.swarm.jobs")

# ── In-memory job store ──────────────────────────────────────────────
_jobs: dict[str, SwarmJob] = {}

# ── WebSocket connections per job ────────────────────────────────────
# Maps job_id → set of asyncio.Queue (one per connected WebSocket client)
_ws_subscribers: dict[str, set[asyncio.Queue]] = {}

# ── Cleanup constants ────────────────────────────────────────────────
JOB_TTL_SECONDS = 86400  # 24 hours
CLEANUP_INTERVAL_SECONDS = 3600  # Run cleanup every hour


# ═══════════════════════════════════════════════════════════════════════
# Job CRUD
# ═══════════════════════════════════════════════════════════════════════


def create_job(
    user_query: str,
    data_source_path: str,
    data_source_type: str = "csv",
    options: dict[str, Any] | None = None,
) -> SwarmJob:
    """Create a new swarm analysis job."""
    job = SwarmJob(
        user_query=user_query,
        data_source_path=data_source_path,
        data_source_type=data_source_type,
        options=options or {"dashboard_style": "grid", "theme": "dark"},
    )
    _jobs[job.job_id] = job
    logger.info(f"🚀 Job created: {job.job_id}")
    return job


def get_job(job_id: str) -> SwarmJob | None:
    """Get a job by ID."""
    return _jobs.get(job_id)


def update_job(
    job_id: str,
    status: str | None = None,
    current_agent: str | None = None,
    progress: int | None = None,
    log_entry: SwarmLogEntry | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> SwarmJob | None:
    """Update job fields. Returns updated job or None if not found."""
    job = _jobs.get(job_id)
    if not job:
        return None

    if status is not None:
        job.status = status
    if current_agent is not None:
        job.current_agent = current_agent
    if progress is not None:
        job.progress = progress
    if log_entry is not None:
        job.logs.append(log_entry)
    if result is not None:
        job.result = result
    if error is not None:
        job.error = error

    if status in ("completed", "failed"):
        job.completed_at = time.time()

    return job


def list_jobs(limit: int = 50) -> list[SwarmJob]:
    """List recent jobs, most recent first."""
    sorted_jobs = sorted(_jobs.values(), key=lambda j: j.created_at, reverse=True)
    return sorted_jobs[:limit]


# ═══════════════════════════════════════════════════════════════════════
# WebSocket Broadcasting
# ═══════════════════════════════════════════════════════════════════════


def subscribe_ws(job_id: str) -> asyncio.Queue:
    """Subscribe a WebSocket client to job updates. Returns a Queue to read from."""
    if job_id not in _ws_subscribers:
        _ws_subscribers[job_id] = set()
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    _ws_subscribers[job_id].add(queue)
    logger.info(
        f"📡 WS subscriber added for job {job_id} (total: {len(_ws_subscribers[job_id])})"
    )
    return queue


def unsubscribe_ws(job_id: str, queue: asyncio.Queue) -> None:
    """Remove a WebSocket subscriber."""
    if job_id in _ws_subscribers:
        _ws_subscribers[job_id].discard(queue)
        if not _ws_subscribers[job_id]:
            del _ws_subscribers[job_id]
    logger.info(f"📡 WS subscriber removed for job {job_id}")


async def broadcast_ws(job_id: str, message: SwarmWSMessage) -> None:
    """Broadcast a message to all WebSocket subscribers of a job."""
    subscribers = _ws_subscribers.get(job_id, set())
    dead_queues = set()

    for queue in subscribers:
        try:
            queue.put_nowait(message.model_dump())
        except asyncio.QueueFull:
            dead_queues.add(queue)

    # Clean up dead queues
    for q in dead_queues:
        subscribers.discard(q)


# ═══════════════════════════════════════════════════════════════════════
# Pipeline Execution (Background Task)
# ═══════════════════════════════════════════════════════════════════════


async def run_job(job_id: str) -> None:
    """Run the swarm pipeline for a job as a background task.

    Updates job status and broadcasts WebSocket events as agents execute.
    """
    job = get_job(job_id)
    if not job:
        logger.error(f"❌ Job not found: {job_id}")
        return

    # Mark as running
    update_job(job_id, status="running", current_agent="router_agent", progress=5)
    await broadcast_ws(
        job_id,
        SwarmWSMessage(
            agent="system",
            action="pipeline_started",
            message="🚀 Swarm pipeline starting...",
            progress=5,
            status="running",
        ),
    )

    # ── State update callback for real-time broadcasting ─────────────
    async def on_state_update(node_name: str, state_update: dict, full_state: dict):
        """Called after each agent node completes."""
        # Extract latest log entry for progress info
        logs = full_state.get("agent_logs", [])
        latest_log = logs[-1] if logs else {}
        progress = latest_log.get("progress", 0)
        message = latest_log.get("message", f"Agent {node_name} processing...")
        agent_name = latest_log.get("agent", node_name)

        # Update job
        log_entry = SwarmLogEntry(
            agent=agent_name,
            action=latest_log.get("action", "processing"),
            message=message,
            progress=progress,
        )
        update_job(
            job_id, current_agent=agent_name, progress=progress, log_entry=log_entry
        )

        # Broadcast to WebSocket subscribers
        await broadcast_ws(
            job_id,
            SwarmWSMessage(
                agent=agent_name,
                action=latest_log.get("action", "processing"),
                message=message,
                progress=progress,
                status="running",
            ),
        )

    # ── Run the pipeline ─────────────────────────────────────────────
    try:
        final_state = await run_swarm_pipeline(
            user_query=job.user_query,
            data_source_path=job.data_source_path,
            data_source_type=job.data_source_type,
            job_id=job_id,
            options=job.options,
            on_state_update=on_state_update,
        )

        # ── Handle result ────────────────────────────────────────────
        if final_state.get("error"):
            update_job(
                job_id,
                status="failed",
                progress=100,
                error=final_state["error"],
            )
            await broadcast_ws(
                job_id,
                SwarmWSMessage(
                    agent="system",
                    action="pipeline_failed",
                    message=f"❌ Pipeline failed: {final_state['error']}",
                    progress=100,
                    status="failed",
                ),
            )
        else:
            dashboard_config = final_state.get("dashboard_config", {})
            charts = final_state.get("charts", [])
            insights = final_state.get("analysis_results", {}).get("insights", [])

            result = {
                "dashboard_config": dashboard_config,
                "charts": charts,
                "insights": insights,
            }

            update_job(
                job_id,
                status="completed",
                progress=100,
                result=result,
                current_agent="done",
            )
            await broadcast_ws(
                job_id,
                SwarmWSMessage(
                    agent="system",
                    action="pipeline_completed",
                    message="🎉 Dashboard ready!",
                    progress=100,
                    status="completed",
                ),
            )

    except Exception as e:
        logger.error(f"💥 Job {job_id} crashed: {e}")
        update_job(job_id, status="failed", error=str(e), progress=100)
        await broadcast_ws(
            job_id,
            SwarmWSMessage(
                agent="system",
                action="pipeline_error",
                message=f"💥 Unexpected error: {e!s}",
                progress=100,
                status="failed",
            ),
        )


# ═══════════════════════════════════════════════════════════════════════
# Cleanup Background Task
# ═══════════════════════════════════════════════════════════════════════


async def cleanup_old_jobs() -> None:
    """Remove jobs and temp files older than 24 hours. Run periodically."""
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        now = time.time()
        expired_ids = []

        for job_id, job in _jobs.items():
            age = now - job.created_at
            if age > JOB_TTL_SECONDS:
                expired_ids.append(job_id)

        for job_id in expired_ids:
            job = _jobs.pop(job_id, None)
            if job:
                # Clean up temp files
                cleaned_path = os.path.join(
                    "uploads", "cleaned", f"cleaned_{job_id}.csv"
                )
                if os.path.exists(cleaned_path):
                    try:
                        os.remove(cleaned_path)
                    except OSError:
                        pass
                logger.info(f"🧹 Cleaned up expired job: {job_id}")

        if expired_ids:
            logger.info(f"🧹 Cleanup: removed {len(expired_ids)} expired jobs")
