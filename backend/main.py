import asyncio
import json
import logging
import os
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from fastapi import (
    BackgroundTasks,
    FastAPI,
    File,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from services.ai_engine import (
    generate_auto_charts_code,
)
from services.analysis_dashboard import generate_analysis_dashboard
from services.code_executor import execute_code
from services.dashboard_agent import dashboard_agent_graph
from services.dashboard_generator import generate_dashboard_data
from services.data_handler import get_dataset_preview, get_dataset_schema
from services.langgraph_agent import agent_graph
from services.schema_cache import invalidate as invalidate_cache
from services.swarm_job_manager import (
    cleanup_old_jobs,
    create_job,
    get_job,
    run_job,
    subscribe_ws,
    unsubscribe_ws,
)

# ── Swarm Module Imports ─────────────────────────────────────────────
from services.swarm_models import (
    SwarmAnalyzeRequest,
    SwarmAnalyzeResponse,
    SwarmFeedbackRequest,
    SwarmStatusResponse,
)

# ── Logging Setup ────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger("julius.api")

# ── Constants ────────────────────────────────────────────────────────────
MAX_RETRIES = 3
MAX_UPLOAD_SIZE_BYTES = 200 * 1024 * 1024  # 200 MB
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ── Rate limiting (simple in-memory per-IP counter) ──────────────────────
# Limit: 30 requests per minute per IP (resets every 60 seconds)
_rate_limit_store: dict[str, list[float]] = {}
RATE_LIMIT_MAX = 30
RATE_LIMIT_WINDOW = 60.0  # seconds


def _check_rate_limit(ip: str) -> bool:
    """Returns True if the request is allowed, False if rate-limited."""
    now = time.monotonic()
    window_start = now - RATE_LIMIT_WINDOW
    timestamps = _rate_limit_store.get(ip, [])
    # Evict old timestamps
    timestamps = [t for t in timestamps if t > window_start]
    if len(timestamps) >= RATE_LIMIT_MAX:
        _rate_limit_store[ip] = timestamps
        return False
    timestamps.append(now)
    _rate_limit_store[ip] = timestamps
    return True


def _prune_rate_limit_store() -> None:
    """Remove stale IPs with no recent requests from the rate limit store."""
    now = time.monotonic()
    window_start = now - RATE_LIMIT_WINDOW
    stale_ips = [
        ip for ip, ts in _rate_limit_store.items() if not ts or ts[-1] < window_start
    ]
    for ip in stale_ips:
        _rate_limit_store.pop(ip, None)


# ── Bounded thread pool for code execution ───────────────────────────────
# Reuse the executor from code_executor to avoid duplicate thread pools.
from services.code_executor import _executor as _sandbox_executor


async def _run_sync(func, *args):
    """Run a synchronous function in the bounded sandbox thread pool."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_sandbox_executor, partial(func, *args))


# ── App lifespan (replaces deprecated @app.on_event) ────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup/shutdown lifecycle."""
    # Startup: launch background cleanup task
    cleanup_task = asyncio.create_task(cleanup_old_jobs())
    logger.info("🤖 Swarm job cleanup task started")

    # Pre-warm code sandbox execution process pool
    try:
        from services.code_sandbox import prewarm_sandbox

        prewarm_sandbox()
        logger.info("Sandbox pre-warmed successfully")
    except Exception as e:
        logger.error(f"Failed to pre-warm sandbox: {e}")

    yield
    # Shutdown: cancel cleanup task
    cleanup_task.cancel()

    # Clean up any warm sandbox processes
    try:
        from services.code_sandbox import shutdown_sandbox

        shutdown_sandbox()
        logger.info("Sandbox shutdown completed successfully")
    except Exception as e:
        logger.error(f"Failed to shutdown sandbox: {e}")


# ── App setup ────────────────────────────────────────────────────────────
app = FastAPI(title="Julius AI Clone Backend", version="1.0.0", lifespan=lifespan)

# CORS: restrict to localhost in dev; can be overridden via env
ALLOWED_ORIGINS = os.getenv(
    "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


# ── Rate limiting middleware ─────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    # Skip rate limiting for health checks and OPTIONS preflight
    if request.method == "OPTIONS" or request.url.path == "/health":
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    if not _check_rate_limit(client_ip):
        logger.warning(f"Rate limit exceeded for IP: {client_ip}")
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please wait before retrying."},
        )

    # Periodically prune stale entries (every ~100 requests is sufficient)
    if len(_rate_limit_store) > 200:
        _prune_rate_limit_store()

    return await call_next(request)


# ── Request ID middleware ────────────────────────────────────────────────
@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = str(uuid.uuid4())[:8]
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# ── Pydantic Models ──────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    query: str
    filename: str


class MessageModel(BaseModel):
    role: str
    content: Any
    code: str | None = None


class DashboardFiltersModel(BaseModel):
    category: str
    region: str
    startDate: str
    endDate: str
    selectedMetric: str


class DashboardStateModel(BaseModel):
    filters: DashboardFiltersModel
    kpis: dict[str, Any]
    mappings: dict[str, Any]


class DashboardChatRequest(BaseModel):
    query: str
    filename: str
    history: list[MessageModel] = []
    dashboard_state: DashboardStateModel | None = None


class AutoChartRequest(BaseModel):
    filename: str


class DashboardRequest(BaseModel):
    filename: str


class AnalysisDashboardRequest(BaseModel):
    filename: str
    artifacts: list[dict[str, Any]]


# ── Helper: SSE formatting ───────────────────────────────────────────────
def _sse(data: dict) -> str:
    """Format a dict as an SSE event string."""
    return f"data: {json.dumps(data)}\n\n"


# ── Helper: validate file path ───────────────────────────────────────────
def _get_file_path(filename: str) -> str:
    """Safely resolve a filename to its upload path. Raises 404 if missing."""
    # Sanitize: prevent path traversal
    safe_name = os.path.basename(filename)
    file_path = os.path.join(UPLOAD_DIR, safe_name)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    return file_path


# ── Endpoints ────────────────────────────────────────────────────────────


@app.get("/health")
async def health_check():
    """Health check endpoint for load balancers and uptime monitoring."""
    return {"status": "ok", "timestamp": time.time()}


@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    # Validate file extension
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported")

    # Sanitize filename (prevent path traversal)
    safe_name = os.path.basename(file.filename)
    file_path = os.path.join(UPLOAD_DIR, safe_name)

    # Stream to disk in 1 MB chunks — never loads the whole file into RAM.
    # Running byte counter lets us reject oversized files mid-stream.
    CHUNK = 1024 * 1024  # 1 MB
    total_bytes = 0
    try:
        with open(file_path, "wb") as buffer:
            while True:
                chunk = await file.read(CHUNK)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_SIZE_BYTES:
                    buffer.close()
                    os.remove(file_path)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large. Maximum size is {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB",
                    )
                buffer.write(chunk)
    except HTTPException:
        raise
    except Exception as exc:
        # Clean up partial file on unexpected error
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Upload failed: {exc}")

    # Invalidate any stale cache entries for this file
    invalidate_cache(file_path)

    logger.info(f"File uploaded: {safe_name} ({total_bytes:,} bytes)")

    # Get preview (will be cached)
    preview = get_dataset_preview(file_path)

    return {
        "message": "File uploaded successfully",
        "filename": safe_name,
        "preview": preview,
    }


# ── SSE streaming chat endpoint ──────────────────────────────────────────


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest):
    """
    SSE endpoint that streams progress updates using LangGraph.
    Phases: generating → executing → (retrying) → done
    """
    file_path = _get_file_path(request.filename)
    schema = get_dataset_schema(file_path)

    async def event_generator():
        t_start = time.perf_counter()
        queue: asyncio.Queue = asyncio.Queue(maxsize=2000)

        async def on_token(token: str):
            await queue.put({"type": "token", "token": token})

        async def run_graph():
            try:
                initial_state = {
                    "query": request.query,
                    "file_path": file_path,
                    "schema": schema,
                    "code": None,
                    "result": None,
                    "error": None,
                    "output_type": None,
                }
                config = {"configurable": {"on_token": on_token}}
                state = initial_state
                async for event in agent_graph.astream(initial_state, config=config):
                    for node_name, state_update in event.items():
                        state = {**state, **state_update}
                        await queue.put(
                            {
                                "type": "node_done",
                                "node": node_name,
                                "state": state_update,
                            }
                        )
                await queue.put({"type": "graph_done"})
                return state
            except Exception as e:
                await queue.put(
                    {
                        "type": "error",
                        "error": str(e),
                        "traceback": traceback.format_exc(),
                    }
                )
                return None

        graph_task = asyncio.create_task(run_graph())
        yield _sse({"phase": "generating", "message": "Generating code..."})

        current_code = ""

        while True:
            item = await queue.get()
            if item["type"] == "token":
                yield _sse({"phase": "generating", "token": item["token"]})
            elif item["type"] == "node_done":
                node = item["node"]
                state = item["state"]
                if node == "generate_code":
                    current_code = state.get("code", current_code)
                elif node == "execute_code":
                    yield _sse({"phase": "executing", "message": "Running code..."})
            elif item["type"] == "graph_done":
                break
            elif item["type"] == "error":
                yield _sse({"phase": "done", "error": item["error"]})
                break

        elapsed = time.perf_counter() - t_start
        final_state = await graph_task
        logger.info(f"chat/stream completed in {elapsed:.1f}s")

        if final_state:
            res = final_state.get("result")
            output_type = final_state.get("output_type") or "text"
            if isinstance(res, dict) and "type" in res:
                output_type = res["type"]
            elif isinstance(res, list):
                output_type = "chart_list"

            yield _sse(
                {
                    "phase": "done",
                    "query": request.query,
                    "generated_code": final_state.get("code"),
                    "result": res,
                    "type": output_type,
                    "attempts": 1,
                    "elapsed_seconds": round(elapsed, 1),
                }
            )
        else:
            yield _sse(
                {
                    "phase": "done",
                    "query": request.query,
                    "generated_code": "",
                    "result": {"error": "Graph execution failed"},
                    "type": "text",
                    "attempts": 1,
                    "elapsed_seconds": round(elapsed, 1),
                }
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/dashboard-chat/stream")
async def dashboard_chat_stream(request: DashboardChatRequest):
    """
    SSE endpoint that streams progress updates using the dashboard LangGraph.
    Phases: generating → executing → (retrying) → done
    """
    file_path = _get_file_path(request.filename)
    schema = get_dataset_schema(file_path)

    async def event_generator():
        t_start = time.perf_counter()
        queue: asyncio.Queue = asyncio.Queue(maxsize=2000)

        async def on_token(token: str):
            await queue.put({"type": "token", "token": token})

        history_list = [
            {"role": msg.role, "content": msg.content, "code": msg.code}
            for msg in request.history
        ]

        dashboard_state_dict = {}
        if request.dashboard_state:
            dashboard_state_dict = {
                "filters": request.dashboard_state.filters.model_dump(),
                "kpis": request.dashboard_state.kpis,
                "mappings": request.dashboard_state.mappings,
            }

        async def run_graph():
            try:
                initial_state = {
                    "query": request.query,
                    "file_path": file_path,
                    "schema": schema,
                    "dashboard_state": dashboard_state_dict,
                    "history": history_list,
                    "code": None,
                    "result": None,
                    "error": None,
                    "output_type": None,
                }
                config = {"configurable": {"on_token": on_token}}
                state = initial_state
                async for event in dashboard_agent_graph.astream(
                    initial_state, config=config
                ):
                    for node_name, state_update in event.items():
                        state = {**state, **state_update}
                        await queue.put(
                            {
                                "type": "node_done",
                                "node": node_name,
                                "state": state_update,
                            }
                        )
                await queue.put({"type": "graph_done"})
                return state
            except Exception as e:
                import traceback

                await queue.put(
                    {
                        "type": "error",
                        "error": str(e),
                        "traceback": traceback.format_exc(),
                    }
                )
                return None

        graph_task = asyncio.create_task(run_graph())
        yield _sse({"phase": "generating", "message": "Generating code..."})

        current_code = ""

        while True:
            item = await queue.get()
            if item["type"] == "token":
                yield _sse({"phase": "generating", "token": item["token"]})
            elif item["type"] == "node_done":
                node = item["node"]
                state = item["state"]
                if node == "generate_code":
                    current_code = state.get("code", current_code)
                elif node == "execute_code":
                    yield _sse({"phase": "executing", "message": "Running code..."})
            elif item["type"] == "graph_done":
                break
            elif item["type"] == "error":
                yield _sse({"phase": "done", "error": item["error"]})
                break

        elapsed = time.perf_counter() - t_start
        final_state = await graph_task
        logger.info(f"dashboard-chat/stream completed in {elapsed:.1f}s")

        if final_state:
            res = final_state.get("result")
            output_type = final_state.get("output_type") or "text"
            if isinstance(res, dict) and "type" in res:
                output_type = res["type"]
            elif isinstance(res, list):
                output_type = "chart_list"

            yield _sse(
                {
                    "phase": "done",
                    "query": request.query,
                    "generated_code": final_state.get("code"),
                    "result": res,
                    "type": output_type,
                    "attempts": 1,
                    "elapsed_seconds": round(elapsed, 1),
                }
            )
        else:
            yield _sse(
                {
                    "phase": "done",
                    "query": request.query,
                    "generated_code": "",
                    "result": {"error": "Graph execution failed"},
                    "type": "text",
                    "attempts": 1,
                    "elapsed_seconds": round(elapsed, 1),
                }
            )

    # ── CRITICAL BUG FIX: was missing `return` — endpoint did nothing ────
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Non-streaming fallback chat ──────────────────────────────────────────


@app.post("/chat")
async def chat(request: ChatRequest):
    file_path = _get_file_path(request.filename)
    schema = get_dataset_schema(file_path)
    t0 = time.perf_counter()

    initial_state = {
        "query": request.query,
        "file_path": file_path,
        "schema": schema,
        "code": None,
        "result": None,
        "error": None,
        "output_type": None,
    }

    final_state = await agent_graph.ainvoke(initial_state)
    elapsed = time.perf_counter() - t0
    logger.info(f"chat (non-streaming) completed in {elapsed:.1f}s")

    res = final_state.get("result")
    output_type = final_state.get("output_type") or "text"
    if isinstance(res, dict) and "type" in res:
        output_type = res["type"]
    elif isinstance(res, list):
        output_type = "chart_list"

    return {
        "query": request.query,
        "generated_code": final_state.get("code"),
        "result": res,
        "type": output_type,
        "attempts": 1,
        "elapsed_seconds": round(elapsed, 1),
    }


@app.post("/auto-charts")
async def auto_charts(request: AutoChartRequest):
    file_path = _get_file_path(request.filename)
    schema = get_dataset_schema(file_path)
    preview = get_dataset_preview(file_path)
    sample = str(preview.get("data", [])[:3])

    code = await generate_auto_charts_code(schema, sample)
    logger.info("Auto-charts code generated")
    result = await _run_sync(execute_code, code, file_path)
    return {"generated_code": code, "charts": result, "attempts": 1}


@app.post("/dashboard")
async def get_dashboard(request: DashboardRequest):
    file_path = _get_file_path(request.filename)
    data = await generate_dashboard_data(file_path)
    if isinstance(data, dict) and "error" in data:
        raise HTTPException(status_code=500, detail=data["error"])
    return data


@app.post("/analysis-dashboard")
async def get_analysis_dashboard(request: AnalysisDashboardRequest):
    file_path = _get_file_path(request.filename)
    data = await generate_analysis_dashboard(file_path, request.artifacts)
    if isinstance(data, dict) and "error" in data:
        raise HTTPException(status_code=500, detail=data["error"])
    return data


# ═══════════════════════════════════════════════════════════════════════
# SWARM API ENDPOINTS 🤖
# ═══════════════════════════════════════════════════════════════════════

# (Startup task is now handled by the lifespan context manager above)


@app.post("/api/swarm/analyze", response_model=SwarmAnalyzeResponse)
async def swarm_analyze(
    request: SwarmAnalyzeRequest, background_tasks: BackgroundTasks
):
    """Submit a new swarm analysis job.

    Creates a job, queues the 6-agent pipeline to run in the background,
    and returns a job_id for status polling or WebSocket streaming.
    """
    file_path = _get_file_path(request.filename)

    # Detect file type
    data_source_type = "csv"
    if request.filename.lower().endswith((".xlsx", ".xls")):
        data_source_type = "excel"

    # Create the job
    job = create_job(
        user_query=request.query,
        data_source_path=file_path,
        data_source_type=data_source_type,
        options=request.options,
    )

    logger.info(f"🤖 Swarm job queued: {job.job_id} | query='{request.query[:80]}...'")

    # Run pipeline in background
    background_tasks.add_task(run_job, job.job_id)

    return SwarmAnalyzeResponse(job_id=job.job_id, status="queued")


@app.get("/api/swarm/status/{job_id}", response_model=SwarmStatusResponse)
async def swarm_status(job_id: str):
    """Poll the current status of a swarm analysis job."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return SwarmStatusResponse(
        status=job.status,
        current_agent=job.current_agent,
        progress=job.progress,
        logs=job.logs[-20:],  # Last 20 log entries
    )


@app.get("/api/swarm/result/{job_id}")
async def swarm_result(job_id: str):
    """Get the final dashboard result of a completed swarm job."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status == "running":
        return JSONResponse(
            status_code=202,
            content={
                "status": "running",
                "progress": job.progress,
                "message": "Pipeline still running...",
            },
        )

    if job.status == "failed":
        return JSONResponse(
            status_code=500,
            content={"status": "failed", "error": job.error or "Unknown error"},
        )

    result = job.result or {}
    return {
        "status": "completed",
        "dashboard_config": result.get("dashboard_config", {}),
        "charts": result.get("charts", []),
        "insights": result.get("insights", []),
    }


@app.post("/api/swarm/feedback")
async def swarm_feedback(
    request: SwarmFeedbackRequest, background_tasks: BackgroundTasks
):
    """Submit feedback to trigger a revision cycle on an existing job."""
    job = get_job(request.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status != "completed":
        raise HTTPException(
            status_code=400, detail="Can only provide feedback on completed jobs"
        )

    logger.info(
        f"🔄 Swarm feedback received for job {request.job_id}: {request.feedback[:80]}..."
    )

    # Create a new follow-up job with the feedback as the query
    follow_up = create_job(
        user_query=f"Follow-up: {request.feedback}. Previous query: {job.user_query}",
        data_source_path=job.data_source_path,
        data_source_type=job.data_source_type,
        options=job.options,
    )

    background_tasks.add_task(run_job, follow_up.job_id)

    return {
        "job_id": follow_up.job_id,
        "status": "queued",
        "message": "Follow-up analysis queued",
    }


# ── WebSocket: Real-time swarm progress streaming ────────────────────


@app.websocket("/ws/swarm/{job_id}")
async def swarm_websocket(websocket: WebSocket, job_id: str):
    """WebSocket endpoint for real-time swarm pipeline progress.

    Streams JSON messages as each agent processes:
    {"agent": "analysis_agent", "action": "running_forecast", "message": "...", "progress": 45}
    """
    await websocket.accept()
    logger.info(f"📡 WebSocket connected for job {job_id}")

    # Subscribe to job updates
    queue = subscribe_ws(job_id)

    try:
        while True:
            try:
                # Wait for a message with timeout (heartbeat)
                message = await asyncio.wait_for(queue.get(), timeout=30.0)
                await websocket.send_json(message)

                # If pipeline is done, close the connection
                if message.get("status") in ("completed", "failed"):
                    await websocket.close()
                    break

            except asyncio.TimeoutError:
                # Send heartbeat ping to keep connection alive
                try:
                    await websocket.send_json(
                        {
                            "agent": "system",
                            "action": "heartbeat",
                            "message": "ping",
                            "progress": -1,
                        }
                    )
                except Exception:
                    break

    except WebSocketDisconnect:
        logger.info(f"📡 WebSocket disconnected for job {job_id}")
    except Exception as e:
        logger.warning(f"📡 WebSocket error for job {job_id}: {e}")
    finally:
        unsubscribe_ws(job_id, queue)


# ── Export Endpoint ─────────────────────────────────────────────────────────
from services.export_service import (
    build_conversation_notebook,
    build_conversation_pdf,
    build_notebook,
    build_pdf,
)


class ExportRequest(BaseModel):
    problem: str
    user_code: str
    solution: str
    title: str = "Coding Problem Export"
    format: str = "pdf"  # "notebook" | "pdf"


@app.post("/api/export")
async def export_solution(req: ExportRequest):
    """Generate and return an .ipynb or PDF export of the problem/code/solution."""
    fmt = req.format.lower()
    if fmt not in ("notebook", "pdf"):
        raise HTTPException(
            status_code=400, detail="format must be 'notebook' or 'pdf'"
        )

    if fmt == "notebook":
        data = build_notebook(req.problem, req.user_code, req.solution, req.title)
        filename = "export.ipynb"
        media_type = "application/x-ipynb+json"
    else:
        data = build_pdf(req.problem, req.user_code, req.solution, req.title)
        filename = "export.pdf"
        media_type = "application/pdf"

    return StreamingResponse(
        iter([data]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class ConversationMessage(BaseModel):
    role: str
    content: Any
    code: str = ""


class ConversationExportRequest(BaseModel):
    messages: list[ConversationMessage]
    filename: str = ""
    title: str = "Analysis Export"
    format: str = "pdf"  # "notebook" | "pdf"


@app.post("/api/export/conversation")
async def export_conversation(req: ConversationExportRequest):
    """Export the full chat conversation as a notebook or PDF."""
    fmt = req.format.lower()
    if fmt not in ("notebook", "pdf"):
        raise HTTPException(
            status_code=400, detail="format must be 'notebook' or 'pdf'"
        )

    msgs = [m.model_dump() for m in req.messages]

    if fmt == "notebook":
        data = build_conversation_notebook(msgs, req.filename, req.title)
        dl_name = f"{req.title}.ipynb"
        media_type = "application/x-ipynb+json"
    else:
        data = build_conversation_pdf(msgs, req.filename, req.title)
        dl_name = f"{req.title}.pdf"
        media_type = "application/pdf"

    return StreamingResponse(
        iter([data]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{dl_name}"'},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        log_level="info",
        access_log=True,
    )
