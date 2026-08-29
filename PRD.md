# Product Requirement Document (PRD) — Lumiq Intelligence (Julius AI Clone)

**Product Name:** Lumiq Intelligence (Multi-Agent Data Analyst Swarm & Interactive Analytics System)  
**Document Version:** 1.0.0  
**Date:** August 9, 2026  
**Status:** Approved / Active  
**Author:** AI Systems Engineering Team  

---

## 1. Executive Summary & Product Vision

### 1.1 Overview
**Lumiq Intelligence** is an enterprise-grade, AI-powered conversational data analyst and interactive dashboard generator. Modeled after Julius AI, Lumiq enables users—ranging from business analysts to data scientists—to upload raw tabular datasets (`.csv`, `.xlsx`), ask natural language queries, run automated machine learning/statistical analyses, execute dynamic Python code in a secure sandbox, and receive interactive, Power BI-style dashboards with real-time streaming progress updates.

### 1.2 Core Value Proposition
- **Democratized Data Analytics:** Converts complex data queries into executive-level statistical insights and interactive Plotly visualizations without requiring manual SQL or Python scripting.
- **Collaborative Multi-Agent Swarm Engine:** Leverages an 8-agent LangGraph swarm architecture (Decomposer, Router, Data, Analysis, Visualization, Critic, Judge, Dashboard Assembler) to auto-clean, profile, analyze, visualize, and review data iteratively.
- **Secure Containerized Execution:** Runs arbitrary or generated Python analytical scripts in an isolated, network-restricted container sandbox with strictly enforced memory caps and process pool pre-warming.
- **Real-Time Streaming Experience:** Utilizes Server-Sent Events (SSE) and WebSockets to stream granular agent actions, progress percentages, code generation tokens, and live logs directly to the frontend.
- **Production Export Capabilities:** Supports one-click exports of analysis sessions into reproducible `.ipynb` (Jupyter Notebook) files and formatted `.pdf` executive summary reports.

---

## 2. System Architecture & High-Level Design

### 2.1 Technology Stack

| Layer | Technology / Framework | Description / Purpose |
| :--- | :--- | :--- |
| **Frontend UI** | Next.js 14 (React, TypeScript), Tailwind CSS | Dynamic, responsive web interface for single queries and multi-agent swarm dashboards. |
| **Animation & Styling** | Framer Motion, Lucide Icons | Smooth UI transitions, glassmorphic dark-mode aesthetics, micro-animations. |
| **Visualizations** | Plotly.js (`react-plotly.js`) | Interactive 2D/3D charting, heatmap renders, time-series projection plots. |
| **Backend API** | FastAPI (Python 3.11+), Uvicorn | High-performance asynchronous REST endpoints, SSE streams, and WebSocket servers. |
| **Orchestration** | LangGraph, LangChain | State machine routing, multi-agent coordination loops, feedback retry cycles. |
| **LLM Provider** | NVIDIA NIM LLM API | High-throughput, low-latency shared LLM client for intent extraction and code generation. |
| **Data & ML Suite** | Pandas, NumPy, Statsmodels, Scikit-learn | Deterministic statistical analysis, forecasting, clustering, and outlier detection. |
| **Execution Sandbox** | Docker, Subprocess Process Pool | Containerized code execution (`--network none`, 512MB RAM limit, 90s timeout). |
| **Caching & Messaging**| Redis 7 | Event broker for swarm status streaming and file schema caching. |
| **Document Generation**| ReportLab, nbformat | Automated generation of `.pdf` and `.ipynb` export bundles. |

### 2.2 System Architecture Diagram

```mermaid
graph TD
    subgraph "Frontend Layer (Next.js 14)"
        UI["Chat & Swarm UI (/swarm, /)"]
        WSClient["WebSocket & SSE Client"]
        Dashboard["Plotly Interactive Dashboard"]
    end

    subgraph "Backend API Gateway (FastAPI)"
        API["REST Gateway & Rate Limiter"]
        WSServer["WebSocket Server (/ws/swarm)"]
        JobMgr["Swarm Job Manager"]
    end

    subgraph "LangGraph Agent Swarm Pipeline"
        Decomposer["1. Decomposer Agent"]
        Router["2. Router Agent"]
        DataAgent["3. Data Agent"]
        AnalysisAgent["4. Analysis Agent"]
        VizAgent["5. Visualization Agent"]
        CriticAgent["6. Critic Agent"]
        JudgeAgent["7. Judge Agent"]
        Assembler["8. Dashboard Assembler"]
    end

    subgraph "Analytics & Execution Layer"
        MLTools["Deterministic ML Tools Library"]
        Sandbox["Containerized Code Sandbox (512MB RAM)"]
        LLM["Shared NVIDIA NIM LLM Client"]
    end

    subgraph "Data Storage & Export"
        Uploads["Uploads Storage (Uploads Dir)"]
        Exports["Export Engine (PDF / IPYNB)"]
        Redis["Redis Cache & Broker"]
    end

    UI -->|"File Upload / Query"| API
    API --> JobMgr
    JobMgr --> Decomposer
    Decomposer --> Router --> DataAgent --> AnalysisAgent --> VizAgent --> CriticAgent
    CriticAgent -->|"Approved"| JudgeAgent --> Assembler
    CriticAgent -->|"Revision Needed (Max 3)"| VizAgent
    Assembler -->|"DashboardConfig"| JobMgr
    JobMgr -->|"Events"| WSServer
    WSServer --> WSClient
    WSClient --> UI
    
    DataAgent & AnalysisAgent --> MLTools
    VizAgent --> Sandbox
    Decomposer & Router & AnalysisAgent & VizAgent & CriticAgent & JudgeAgent --> LLM
    API --> Uploads
    API --> Exports
```

---

## 3. Core Functional Requirements

### 3.1 Data Ingestion & Storage Management
- **File Upload Support:** Upload `.csv` and `.xlsx` files up to **200 MB**.
- **Chunked File Streaming:** Files are written to disk in 1 MB chunks to prevent RAM overflow on large files.
- **Path Traversal Protection:** File basenames are sanitized using `os.path.basename` to prevent directory traversal attacks.
- **In-Memory Rate Limiting:** Enforces max 30 requests/minute per IP, with automatic eviction of stale client timestamps.
- **Sample Datasets:** Pre-packaged sample datasets (e.g., `Sales_Q4.csv`) accessible instantly for demo and testing.

### 3.2 Conversational Chat & Streaming Engine
- **LangGraph SSE Stream (`POST /chat/stream`):** Real-time Server-Sent Events streaming token generation, execution status updates, and node state transitions (`generating` → `executing` → `done`).
- **Dashboard Interactive Chat (`POST /dashboard-chat/stream`):** Context-aware conversation stream accepting historical message lists, active dataset filters, and KPI state mappings.
- **Fallback Non-Streaming API (`POST /chat`):** Synchronous endpoint for legacy integration.

### 3.3 Multi-Agent Swarm Engine (8 Specialized Agents)
1. **Decomposer Agent:** Breaks down complex, ambiguous multi-part user prompts into discrete sub-tasks.
2. **Router Agent:** Analyzes query intent, identifies required data attributes, and formulates the optimal visualization layout.
3. **Data Agent:** Automatically cleans data, imputes/flags missing values, detects outliers using the Interquartile Range (IQR) method, and computes column schema metrics.
4. **Analysis Agent:** Computes summary statistics, computes correlation matrices, and synthesizes analytical findings into executive insights and KPI cards.
5. **Visualization Agent:** Generates Plotly JSON chart specifications, applying high-contrast dark themes (`plotly_dark`), custom color scales, and precise tooltip annotations.
6. **Critic Agent:** Audits visualization specs for accuracy, appropriateness of chart types, and visual clarity. Issues structured revision suggestions if defects are found.
7. **Judge Agent:** Evaluates Critic feedback to determine if quality criteria are satisfied or if a revision loop (up to 3 iterations) is required.
8. **Dashboard Assembler:** Combines approved Plotly visual specs, KPI cards, filter configurations, and narrative insights into a unified `DashboardConfig` schema.

### 3.4 Deterministic Analytical & Machine Learning Engine (`ml_tools.py`)
- **Descriptive Statistics:** Calculates mean, median, standard deviation, min, max, percentiles (25%, 50%, 75%), count, and null counts for numeric columns with overlay histograms.
- **Correlation Matrix:** Computes Pearson correlation matrices with fallback options, rendering Plotly heatmaps (`RdBu` scale).
- **Time Series Forecasting:** Offers Exponential Smoothing (ETS), Simple Moving Average (SMA), and Linear Trend Projection fallbacks for multi-period projections with historical vs. forecast trendlines.
- **K-Means Clustering:** Performs feature scaling, optimal centroid allocation, silhouette score calculations, and scatter plot cluster visual renderings.
- **Anomaly Detection:** Outlier tagging using IQR thresholds with anomaly scatter highlighting.
- **Group-By Aggregations:** Computes multi-level categorical aggregations (sum, mean, count) with automatic bar/pie chart generation.

### 3.5 Interactive Dashboard Frontend (Next.js 14)
- **Swarm Execution Monitor:** Visualizes real-time progress bars, agent status indicators, active step logs, and live step timings via WebSockets (`ws://localhost:8000/ws/swarm/{job_id}`).
- **Interactive Plotly Charts:** Full zoom, pan, hover tooltips, modebar toggles, and legend isolation.
- **Dynamic Filter Bar:** Filter dashboard components by category, region, and date range dynamically.
- **Executive KPI Cards:** Key performance indicator cards featuring metric values, trend indicators (up/down percentage), and context subtitles.
- **Narrative Insights Panel:** AI-generated summary bullet points outlining key trends, anomalies, and strategic action recommendations.

### 3.6 Secure Sandbox Code Execution
- **Container Isolation:** Sandboxed Python code execution using Docker containers with `--network none` and strict memory limits (`-m 512m`).
- **Timeout Management:** Enforces a 90-second execution timeout; automatically sends `docker kill` signal to containers exceeding execution bounds.
- **Process Pool Pre-Warming:** Pre-warms worker execution processes at application startup to eliminate cold-start latency.

### 3.7 PDF & Notebook Export Suite
- **Jupyter Notebook (`.ipynb`):** Serializes problem prompts, user scripts, generated visualization code, and Markdown analysis into valid JSON `.ipynb` format.
- **Executive PDF Summaries:** Generates printable PDF documents with custom typography, tabular data summaries, and code blocks using ReportLab.

---

## 4. REST & WebSocket API Specification

| Method | Path | Summary / Description | Payload / Parameters |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Application health check endpoint | None |
| `POST` | `/upload` | Upload `.csv` dataset (streaming up to 200MB) | `file: UploadFile` |
| `GET/POST`| `/upload/sample/{filename}` | Load pre-packaged sample dataset | `filename: string` |
| `POST` | `/chat/stream` | Stream code generation & execution progress (SSE) | `{ query, filename }` |
| `POST` | `/dashboard-chat/stream` | Multi-turn contextual chat stream (SSE) | `{ query, filename, history, dashboard_state }` |
| `POST` | `/chat` | Non-streaming single query execution | `{ query, filename }` |
| `POST` | `/auto-charts` | Automatically generate top 3 recommended charts | `{ filename }` |
| `POST` | `/dashboard` | Generate full dashboard data object | `{ filename }` |
| `POST` | `/api/swarm/analyze` | Submit a multi-agent swarm analysis job | `{ query, filename, options }` |
| `GET` | `/api/swarm/status/{job_id}` | Poll swarm job status, progress, and logs | `job_id: path parameter` |
| `GET` | `/api/swarm/result/{job_id}` | Fetch completed `DashboardConfig` result | `job_id: path parameter` |
| `POST` | `/api/swarm/feedback` | Submit feedback to trigger follow-up swarm cycle | `{ job_id, feedback }` |
| `WS` | `/ws/swarm/{job_id}` | Real-time WebSocket event stream for swarm job | `job_id: path parameter` |
| `POST` | `/api/export` | Export single query to PDF or `.ipynb` | `{ problem, user_code, solution, format }` |
| `POST` | `/api/export/conversation` | Export full conversation session | `{ messages, filename, title, format }` |

---

## 5. Non-Functional Requirements (NFRs)

### 5.1 Performance & Latency
- **API Response Time:** Initial job submission (`POST /api/swarm/analyze`) returns `job_id` within `< 100ms`.
- **Pre-warmed Sandbox:** Sandbox startup latency reduced to `< 50ms` using process pre-warming.
- **Fast Plotly Render:** Frontend Plotly charts render in `< 300ms` post payload receipt.

### 5.2 Security & Isolation
- **No Internet Access in Execution Sandbox:** Containerized executions strictly isolated (`--network none`).
- **Memory & Resource Caps:** Hard limit of 512 MB RAM per execution job to prevent memory exhaustion / OOM host crashes.
- **Input Sanitization:** Upload filenames cleansed against path traversal tricks (`../`, `..\`).

### 5.3 Reliability & Fault Tolerance
- **Swarm Revision Loops:** Critic agent limits revisions to max 3 iterations to prevent infinite execution loops.
- **Graceful Tool Fallbacks:** ML tools (e.g., forecasting) fall back from statsmodels ETS to SMA to Linear Trend if libraries or data points are insufficient.
- **Auto Cleanup:** Background process periodically prunes old swarm jobs and temporary execution files older than 24 hours.

---

## 6. Deployment & Infrastructure Setup

### 6.1 Docker Compose Deployment
The entire stack is containerized and orchestrated via `docker-compose.yml`:
- **Frontend Service (`julius_frontend`):** Next.js application exposed on port `3000`.
- **Backend Service (`julius_backend`):** FastAPI application exposed on port `8000`.
- **Redis Service (`julius_redis`):** Redis 7 Alpine cache and pub/sub broker on port `6379`.

### 6.2 Environment Configuration
Required variables defined in `.env`:
```env
NVIDIA_NIM_API_KEY=nvapi-xxxxxxxxxxxxxxxxxxxxxxxx
NVIDIA_NIM_MODEL=meta/llama-3.1-70b-instruct
REDIS_HOST=redis
REDIS_PORT=6379
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

---

## 7. Verification & Quality Assurance

### 7.1 Automated Test Suite
- **Location:** `backend/tests/`
- **Core Test Files:**
  - `test_swarm.py`: Validates happy path, missing data handling, Critic revision loops, job timeouts, and user feedback cycles.
  - `test_ml_tools.py`: Tests accuracy of descriptive stats, correlation heatmaps, ETS forecasting, and K-Means clustering.
  - `test_sandbox.py`: Tests execution isolation, timeout handling (90s limit), and stdout/stderr capture.
  - `test_correction_loops.py`: Validates self-correction upon Python code runtime error.

---

## 8. Release Roadmap & Future Enhancements

- **Phase 1 (Current):** CSV/Excel support, 8-agent swarm pipeline, Plotly interactive dashboards, containerized execution sandbox, SSE/WS streaming, PDF/IPYNB export.
- **Phase 2 (Target Q4 2026):** Multi-file SQL database connector (PostgreSQL, Snowflake, BigQuery integration), automated dashboard layout customization, collaborative shareable links.
- **Phase 3 (Target Q1 2027):** Fine-tuned domain-specific statistical models, voice query capabilities, enterprise RBAC role management.
