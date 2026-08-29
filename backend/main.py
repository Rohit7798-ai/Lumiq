import logging
import os
import json
import time
import traceback
import uuid
import asyncio
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI, UploadFile, File, HTTPException, Request, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel
from typing import List, Dict, Any, Optional

from services.data_handler import get_dataset_preview, get_dataset_schema
from services.schema_cache import invalidate as invalidate_cache
from services.ai_engine import (
    generate_auto_charts_code,
)
from services.code_executor import execute_code
from services.langgraph_agent import agent_graph
from services.dashboard_generator import generate_dashboard_data
from services.dashboard_agent import dashboard_agent_graph
from services.analysis_dashboard import generate_analysis_dashboard

# ── Swarm Module Imports ─────────────────────────────────────────────
from services.swarm_models import (
    SwarmAnalyzeRequest, SwarmAnalyzeResponse,
    SwarmStatusResponse, SwarmResultResponse,
    SwarmFeedbackRequest, SwarmLogEntry,
)
from services.swarm_job_manager import (
    create_job, get_job, update_job, list_jobs,
    run_job, subscribe_ws, unsubscribe_ws,
    cleanup_old_jobs,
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
# Limit: 300 requests per minute per IP (resets every 60 seconds)
_rate_limit_store: Dict[str, List[float]] = {}
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", "300"))
RATE_LIMIT_WINDOW = 60.0   # seconds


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
        ip for ip, ts in _rate_limit_store.items()
        if not ts or ts[-1] < window_start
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
    "CORS_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001,http://localhost:3002,http://127.0.0.1:3002,http://localhost:5173,http://127.0.0.1:5173"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Rate limiting middleware ─────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    # Skip rate limiting for health checks, OpenAPI docs, and OPTIONS preflight
    if request.method == "OPTIONS" or request.url.path in ("/health", "/docs", "/openapi.json"):
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    # Exempt loopback / local dev from rate limiting
    if client_ip in ("127.0.0.1", "::1", "testclient", "localhost"):
        return await call_next(request)

    if not _check_rate_limit(client_ip):
        logger.warning(f"Rate limit exceeded for IP: {client_ip}")
        origin = request.headers.get("origin", "*")
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please wait before retrying."},
            headers={
                "Access-Control-Allow-Origin": origin,
                "Access-Control-Allow-Credentials": "true",
            },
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
    code: Optional[str] = None

class DashboardFiltersModel(BaseModel):
    category: str
    region: str
    startDate: str
    endDate: str
    selectedMetric: str

class DashboardStateModel(BaseModel):
    filters: DashboardFiltersModel
    kpis: Dict[str, Any]
    mappings: Dict[str, Any]

class DashboardChatRequest(BaseModel):
    query: str
    filename: str
    history: List[MessageModel] = []
    dashboard_state: Optional[DashboardStateModel] = None

class AutoChartRequest(BaseModel):
    filename: str

class DashboardRequest(BaseModel):
    filename: str

class AnalysisDashboardRequest(BaseModel):
    filename: str
    artifacts: List[Dict[str, Any]]


# ── Helper: SSE formatting ───────────────────────────────────────────────
def _sse(data: dict) -> str:
    """Format a dict as an SSE event string."""
    return f"data: {json.dumps(data)}\n\n"


# ── Helper: validate file path ───────────────────────────────────────────
def _get_file_path(filename: str) -> str:
    """Safely resolve a filename to its upload path. Raises 404 if missing."""
    if not filename:
        raise HTTPException(status_code=400, detail="Filename cannot be empty")

    safe_name = os.path.basename(filename.strip())

    # Candidate directories to inspect across relative and absolute locations
    base_dirs = [
        UPLOAD_DIR,
        os.path.join(UPLOAD_DIR, "cleaned"),
        os.path.abspath(UPLOAD_DIR),
        os.path.join(os.path.dirname(__file__), "uploads"),
        os.path.join(os.path.dirname(__file__), "uploads", "cleaned"),
        os.path.join(os.path.dirname(__file__), "..", "uploads"),
        os.path.join(os.path.dirname(__file__), "..", "uploads", "cleaned"),
    ]

    # Candidate filenames to test (exact match, original fallback if cleaned_, or cleaned_ version)
    candidates = [safe_name]
    if safe_name.startswith("cleaned_"):
        candidates.append(safe_name[len("cleaned_"):])
    else:
        candidates.append(f"cleaned_{safe_name}")

    for d in base_dirs:
        for c in candidates:
            cand_path = os.path.join(d, c)
            if os.path.exists(cand_path) and os.path.isfile(cand_path):
                return os.path.abspath(cand_path)

    raise HTTPException(status_code=404, detail=f"File not found: {safe_name}")


# ── Endpoints ────────────────────────────────────────────────────────────

@app.get("/health")
async def health_check():
    """Health check endpoint for load balancers and uptime monitoring."""
    return {"status": "ok", "timestamp": time.time()}


@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    # Validate file extension
    if not file.filename or not file.filename.lower().endswith('.csv'):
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
                        detail=f"File too large. Maximum size is {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB"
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
        "preview": preview
    }


@app.post("/upload/sample/{filename}")
@app.get("/upload/sample/{filename}")
async def load_sample_file(filename: str):
    """Load a pre-packaged sample dataset for instant analysis."""
    safe_name = os.path.basename(filename)
    if not safe_name.lower().endswith('.csv'):
        safe_name += '.csv'
    
    file_path = os.path.join(UPLOAD_DIR, safe_name)
    if not os.path.exists(file_path):
        # Fallback to Sales_Q4.csv if missing
        fallback = os.path.join(UPLOAD_DIR, "Sales_Q4.csv")
        if os.path.exists(fallback):
            file_path = fallback
            safe_name = "Sales_Q4.csv"
        else:
            raise HTTPException(status_code=404, detail=f"Sample file {safe_name} not found")

    preview = get_dataset_preview(file_path)
    return {
        "message": "Sample file loaded successfully",
        "filename": safe_name,
        "preview": preview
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
                    "output_type": None
                }
                config = {"configurable": {"on_token": on_token}}
                state = initial_state
                async for event in agent_graph.astream(initial_state, config=config):
                    for node_name, state_update in event.items():
                        state = {**state, **state_update}
                        await queue.put({"type": "node_done", "node": node_name, "state": state_update})
                await queue.put({"type": "graph_done"})
                return state
            except Exception as e:
                await queue.put({"type": "error", "error": str(e), "traceback": traceback.format_exc()})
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

            yield _sse({
                "phase": "done",
                "query": request.query,
                "generated_code": final_state.get("code"),
                "result": res,
                "type": output_type,
                "attempts": 1,
                "elapsed_seconds": round(elapsed, 1),
            })
        else:
            yield _sse({
                "phase": "done",
                "query": request.query,
                "generated_code": "",
                "result": {"error": "Graph execution failed"},
                "type": "text",
                "attempts": 1,
                "elapsed_seconds": round(elapsed, 1),
            })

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
                "mappings": request.dashboard_state.mappings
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
                    "output_type": None
                }
                config = {"configurable": {"on_token": on_token}}
                state = initial_state
                async for event in dashboard_agent_graph.astream(initial_state, config=config):
                    for node_name, state_update in event.items():
                        state = {**state, **state_update}
                        await queue.put({"type": "node_done", "node": node_name, "state": state_update})
                await queue.put({"type": "graph_done"})
                return state
            except Exception as e:
                import traceback
                await queue.put({"type": "error", "error": str(e), "traceback": traceback.format_exc()})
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

            yield _sse({
                "phase": "done",
                "query": request.query,
                "generated_code": final_state.get("code"),
                "result": res,
                "type": output_type,
                "attempts": 1,
                "elapsed_seconds": round(elapsed, 1),
            })
        else:
            yield _sse({
                "phase": "done",
                "query": request.query,
                "generated_code": "",
                "result": {"error": "Graph execution failed"},
                "type": "text",
                "attempts": 1,
                "elapsed_seconds": round(elapsed, 1),
            })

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
        "output_type": None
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
    return {
        "generated_code": code,
        "charts": result,
        "attempts": 1
    }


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
async def swarm_analyze(request: SwarmAnalyzeRequest, background_tasks: BackgroundTasks):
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
            content={"status": "running", "progress": job.progress, "message": "Pipeline still running..."}
        )

    if job.status == "failed":
        return JSONResponse(
            status_code=500,
            content={"status": "failed", "error": job.error or "Unknown error"}
        )

    result = job.result or {}
    return {
        "status": "completed",
        "dashboard_config": result.get("dashboard_config", {}),
        "charts": result.get("charts", []),
        "insights": result.get("insights", []),
    }


@app.post("/api/swarm/feedback")
async def swarm_feedback(request: SwarmFeedbackRequest, background_tasks: BackgroundTasks):
    """Submit feedback to trigger a revision cycle on an existing job."""
    job = get_job(request.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status != "completed":
        raise HTTPException(status_code=400, detail="Can only provide feedback on completed jobs")

    logger.info(f"🔄 Swarm feedback received for job {request.job_id}: {request.feedback[:80]}...")

    # Create a new follow-up job with the feedback as the query
    follow_up = create_job(
        user_query=f"Follow-up: {request.feedback}. Previous query: {job.user_query}",
        data_source_path=job.data_source_path,
        data_source_type=job.data_source_type,
        options=job.options,
    )

    background_tasks.add_task(run_job, follow_up.job_id)

    return {"job_id": follow_up.job_id, "status": "queued", "message": "Follow-up analysis queued"}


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
                    await websocket.send_json({"agent": "system", "action": "heartbeat", "message": "ping", "progress": -1})
                except Exception:
                    break

    except WebSocketDisconnect:
        logger.info(f"📡 WebSocket disconnected for job {job_id}")
    except Exception as e:
        logger.warning(f"📡 WebSocket error for job {job_id}: {e}")
    finally:
        unsubscribe_ws(job_id, queue)


# ── Canonical & Legacy Analysis Export Endpoints ──────────────────────────────
from services.analysis_report import build_report_from_payload, ExportConfig
from services.export_service import (
    generate_notebook,
    generate_pdf,
    generate_package,
    compute_export_preview,
    build_notebook,
    build_pdf,
    build_conversation_notebook,
    build_conversation_pdf,
)
import re
from datetime import datetime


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
        raise HTTPException(status_code=400, detail="format must be 'notebook' or 'pdf'")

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
        raise HTTPException(status_code=400, detail="format must be 'notebook' or 'pdf'")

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


class FullAnalysisExportRequest(BaseModel):
    report: Optional[Dict[str, Any]] = None
    payload: Optional[Dict[str, Any]] = None
    config: Optional[ExportConfig] = None


@app.post("/api/export/analysis")
async def export_full_analysis(req: FullAnalysisExportRequest):
    """Generate and download a canonical AnalysisReport as .ipynb, .pdf, or .zip package."""
    raw_data = req.report or req.payload or {}
    config = req.config or ExportConfig()
    
    report = build_report_from_payload(raw_data)
    
    fmt = (config.format or "both").lower()
    title_sanitized = re.sub(r'[^a-zA-Z0-9_-]', '_', report.title.replace(' ', '_'))
    ts = datetime.utcnow().strftime("%Y-%m-%d")

    # Read optional dataset file bytes if requested
    ds_bytes = None
    if config.includeDatasetFile and report.dataset.name:
        ds_path = os.path.join(UPLOAD_DIR, report.dataset.name)
        if os.path.exists(ds_path):
            with open(ds_path, "rb") as f:
                ds_bytes = f.read()

    if fmt == "notebook":
        data = generate_notebook(report, config)
        dl_name = f"Lumiq_{title_sanitized}_{ts}.ipynb"
        media_type = "application/x-ipynb+json"
    elif fmt == "pdf":
        data = generate_pdf(report, config)
        dl_name = f"Lumiq_{title_sanitized}_{ts}.pdf"
        media_type = "application/pdf"
    elif fmt in ("both", "package", "zip"):
        data = generate_package(report, config, dataset_bytes=ds_bytes)
        dl_name = f"Lumiq_{title_sanitized}_{ts}.zip"
        media_type = "application/zip"
    else:
        raise HTTPException(status_code=400, detail="Invalid format. Use 'notebook', 'pdf', or 'both'")

    return StreamingResponse(
        iter([data]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{dl_name}"'},
    )


@app.post("/api/export/preview")
async def export_preview_analysis(req: FullAnalysisExportRequest):
    """Compute and return estimated preview metrics for an AnalysisReport."""
    raw_data = req.report or req.payload or {}
    config = req.config or ExportConfig()
    report = build_report_from_payload(raw_data)
    preview = compute_export_preview(report, config)
    return preview.model_dump()


# ── Automated Data Cleaning Endpoints ─────────────────────────────────
from data_cleaning import clean_dataset, CleaningConfig
from services.cleaning_service import (
    scan_dataset_quality,
    run_auto_clean,
    apply_atomic_operation,
    process_cleaning_chat,
    get_paginated_preview,
    validate_clean_dataset,
    export_cleaning_asset,
    get_clean_filepath,
    save_dataframe_safely,
    load_dataframe_safely,
)
import pandas as pd
import io
import shutil


class CleanScanRequest(BaseModel):
    filename: str


class AutoCleanRequest(BaseModel):
    filename: str
    safe_only: bool = False


class CleanOperationRequest(BaseModel):
    filename: str
    clean_filename: Optional[str] = None
    operation: str
    params: Dict[str, Any] = {}
    current_code: Optional[str] = None


class CleanChatRequest(BaseModel):
    query: str
    filename: str
    clean_filename: Optional[str] = None
    history: List[Dict[str, Any]] = []
    current_code: Optional[str] = None


class CleanPreviewRequest(BaseModel):
    filename: str
    page: int = 1
    page_size: int = 25
    search: str = ""
    sort_col: Optional[str] = None
    sort_asc: bool = True


class CleanValidateRequest(BaseModel):
    filename: str
    clean_filename: Optional[str] = None


class CleanResetRequest(BaseModel):
    filename: str
    clean_filename: Optional[str] = None


class CleanExportRequest(BaseModel):
    filename: str
    clean_filename: Optional[str] = None
    format: str = "csv"
    code: Optional[str] = None
    history: Optional[List[Any]] = None


@app.post("/api/clean/scan")
async def api_clean_scan(req: CleanScanRequest):
    """Scan dataset for quality issues and return proactive suggestions."""
    file_path = _get_file_path(req.filename)
    return scan_dataset_quality(file_path)


@app.post("/api/clean/auto")
async def api_clean_auto(req: AutoCleanRequest):
    """Run full automated cleaning pipeline on the dataset."""
    file_path = _get_file_path(req.filename)
    clean_filename, clean_path = get_clean_filepath(req.filename)
    return run_auto_clean(file_path, clean_path, safe_only=req.safe_only)


@app.post("/api/clean/operation")
async def api_clean_operation(req: CleanOperationRequest):
    """Apply an atomic manual cleaning operation."""
    file_path = _get_file_path(req.filename)
    clean_filename = req.clean_filename or get_clean_filepath(req.filename)[0]
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    return apply_atomic_operation(
        original_file_path=file_path,
        clean_file_path=clean_path,
        operation=req.operation,
        params=req.params,
        current_code=req.current_code,
    )


@app.post("/api/clean/chat")
async def api_clean_chat(req: CleanChatRequest):
    """Process natural language conversational cleaning query."""
    file_path = _get_file_path(req.filename)
    clean_filename = req.clean_filename or get_clean_filepath(req.filename)[0]
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    return await process_cleaning_chat(
        original_file_path=file_path,
        clean_file_path=clean_path,
        user_query=req.query,
        history=req.history,
        current_code=req.current_code,
    )


@app.post("/api/clean/preview")
async def api_clean_preview(req: CleanPreviewRequest):
    """Return paginated, searchable, sorted records for dataset preview."""
    file_path = _get_file_path(req.filename)
    return get_paginated_preview(
        file_path=file_path,
        page=req.page,
        page_size=req.page_size,
        search=req.search,
        sort_col=req.sort_col,
        sort_asc=req.sort_asc,
    )


@app.post("/api/clean/validate")
async def api_clean_validate(req: CleanValidateRequest):
    """Run pre-analysis validation checks."""
    file_path = _get_file_path(req.filename)
    clean_filename = req.clean_filename or get_clean_filepath(req.filename)[0]
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    return validate_clean_dataset(clean_path, file_path)


@app.post("/api/clean/reset")
async def api_clean_reset(req: CleanResetRequest):
    """Reset clean working dataset back to immutable original."""
    file_path = _get_file_path(req.filename)
    clean_filename = req.clean_filename or get_clean_filepath(req.filename)[0]
    clean_path = os.path.join(UPLOAD_DIR, clean_filename)
    
    if os.path.exists(clean_path) and os.path.abspath(clean_path) != os.path.abspath(file_path):
        os.remove(clean_path)
    
    df_orig = load_dataframe_safely(file_path)
    save_dataframe_safely(df_orig, clean_path)
    
    preview = get_paginated_preview(clean_path, page=1, page_size=25)
    return {
        "status": "success",
        "clean_filename": clean_filename,
        "preview": preview,
        "message": "Reset to original dataset successfully.",
    }


@app.post("/api/clean/export")
async def api_clean_export(req: CleanExportRequest):
    """Export cleaned CSV, XLSX, Python script, or Jupyter Notebook."""
    clean_filename = req.clean_filename or req.filename
    file_bytes, dl_name, media_type = export_cleaning_asset(
        original_filename=req.filename,
        clean_filename=clean_filename,
        format_type=req.format,
        python_code=req.code,
        history=req.history,
    )
    return StreamingResponse(
        io.BytesIO(file_bytes),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{dl_name}"'},
    )


@app.post("/clean")
@app.post("/api/clean")
async def clean_data_file(
    file: UploadFile = File(...),
    config: Optional[str] = None
):
    """
    Automated human-level data cleaning endpoint (file upload version).
    """
    try:
        contents = await file.read()
        filename = file.filename or "dataset.csv"
        ext = os.path.splitext(filename)[1].lower()

        if ext in [".csv", ".txt"]:
            df = pd.read_csv(io.BytesIO(contents))
        elif ext in [".xlsx", ".xls"]:
            df = pd.read_excel(io.BytesIO(contents))
        elif ext == ".json":
            df = pd.read_json(io.BytesIO(contents))
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {ext}. Supported: CSV, Excel, JSON")

        cfg = CleaningConfig()
        if config:
            try:
                import json as json_lib
                cfg_data = json_lib.loads(config)
                cfg = CleaningConfig.from_dict(cfg_data)
            except Exception as e:
                logger.warning(f"Could not parse custom cleaning config: {e}")

        # Execute cleaning pipeline
        run_id = uuid.uuid4().hex[:10]
        run_output_dir = os.path.join(UPLOAD_DIR, f"clean_{run_id}")
        cfg.output_dir = run_output_dir
        cfg.export_reports = True

        result = clean_dataset(df, config=cfg)

        # Save clean dataset
        clean_filename = f"cleaned_{filename}"
        clean_file_path = os.path.join(UPLOAD_DIR, clean_filename)
        result.clean_df.to_csv(clean_file_path, index=False)

        # Build preview
        preview_records = result.clean_df.head(20).to_dict(orient="records")

        return JSONResponse({
            "status": "success",
            "run_id": run_id,
            "filename": filename,
            "clean_filename": clean_filename,
            "rows_before": len(df),
            "rows_after": len(result.clean_df),
            "quality_score": result.quality_score,
            "total_changes": len(result.changes),
            "review_queue_count": len(result.review_queue),
            "preview": preview_records,
            "columns": list(result.clean_df.columns),
            "report_path": result.report_path,
            "download_urls": {
                "clean_csv": f"/api/clean/download/{clean_filename}",
                "review_queue": f"/api/clean/download/clean_{run_id}/review_queue.csv",
                "html_report": f"/api/clean/download/clean_{run_id}/cleaning_report.html"
            }
        })
    except Exception as e:
        logger.error(f"Data cleaning failed: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"Data cleaning pipeline error: {str(e)}")


@app.get("/api/clean/download/{file_path:path}")
async def download_cleaned_asset(file_path: str):
    """Download cleaned datasets, audit reports, or review queues."""
    full_path = os.path.join(UPLOAD_DIR, file_path)
    if not os.path.exists(full_path):
        raise HTTPException(status_code=404, detail="Requested file not found")
    
    media_type = "application/octet-stream"
    if file_path.endswith(".csv"):
        media_type = "text/csv"
    elif file_path.endswith(".html"):
        media_type = "text/html"
    elif file_path.endswith(".json"):
        media_type = "application/json"

    with open(full_path, "rb") as f:
        data = f.read()

    return StreamingResponse(
        io.BytesIO(data),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{os.path.basename(file_path)}"'}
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


