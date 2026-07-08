# Multi-Agent Data Analyst Swarm — Lumiq Intelligence

This module implements a collaborative swarm of 6 specialized AI agents to automate the process of turning a raw dataset and analysis query into an interactive, premium, Power BI-like dashboard.

---

## Architecture Overview

The pipeline is built using **LangGraph** to coordinate deterministic routing, loops, and quality checks.

```mermaid
graph TD
    subgraph "Frontend (Next.js)"
        UI["Swarm Page (/swarm)"]
        WS["WebSocket Client"]
        DB["SwarmDashboard"]
    end

    subgraph "Backend (FastAPI)"
        API["POST /api/swarm/analyze"]
        WSS["WS /ws/swarm/{job_id}"]
        JM["Job Manager"]
        
        subgraph "LangGraph Swarm Pipeline"
            R["🧭 Router Agent"]
            D["🔧 Data Agent"]
            A["🔬 Analysis Agent"]
            V["📊 Viz Agent"]
            C["🔍 Critic Agent"]
            DA["📋 Dashboard Assembler"]
        end
        
        LLM["Shared NVIDIA LLM Client"]
    end

    UI -->|"POST query + file"| API
    API --> JM
    JM --> R
    R --> D
    D --> A
    A --> V
    V --> C
    C -->|"approved"| DA
    C -->|"revision (max 3)"| V
    DA -->|"dashboard_config"| JM
    JM -->|"real-time events"| WSS
    WSS --> WS
    WS --> UI
    JM -->|"final result"| DB
    
    R --> LLM
    D --> LLM
    A --> LLM
    V --> LLM
    C --> LLM
    DA --> LLM
```

### The 6 Specialized Agents

1. **🧭 Router Agent**: Parses the user's intent, determines needed data sources (CSV/Excel), and outlines the analysis types and chart layout to execute.
2. **🔧 Data Agent**: Auto-cleans the dataset, imputes/flags missing values, detects and flags outliers (IQR method), converts column data types, and outputs a structured dataset profile.
3. **🔬 Analysis Agent**: Generates descriptive stats, runs correlation matrices, and synthesizes analytical findings into executive-level insights and KPI card metrics.
4. **📊 Visualization Agent**: Selects visual encodings and constructs Plotly JSON specs, applying consistent dark-theme colors, titles, axis labels, and tooltip annotations.
5. **🔍 Critic Agent**: Reviews the visualization specifications and statistical accuracy. If issues are found (e.g. inappropriate chart type), it issues feedback and triggers a revision loop back to the Viz Agent.
6. **📋 Dashboard Assembler**: Aggregates the approved charts, KPIs, filters, and narrative insights into a unified `DashboardConfig` schema.

---

## Getting Started

### Prerequisites
- Node.js (v18+)
- Python (v3.11+)
- NVIDIA NIM API Key (Set `NVIDIA_NIM_API_KEY` in `.env`)

### Local Running

#### 1. Backend Setup
```bash
cd backend
python -m venv venv
# Activate virtual environment:
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

#### 2. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Navigate to `http://localhost:3000/swarm` to use the Swarm dashboard.

### Run with Docker Compose (Highly Recommended)
Docker compose sets up the frontend, backend, and a Redis container automatically:
```bash
docker-compose up --build
```

---

## API Documentation

### 1. Submit Job
- **Endpoint**: `POST /api/swarm/analyze`
- **Payload**:
  ```json
  {
    "query": "Show me student score distribution and key stats",
    "filename": "test_dataset.csv",
    "options": {
      "dashboard_style": "grid",
      "theme": "dark"
    }
  }
  ```
- **Response**:
  ```json
  {
    "job_id": "8a9f3b17-817c...",
    "status": "queued"
  }
  ```

### 2. Poll Status
- **Endpoint**: `GET /api/swarm/status/{job_id}`
- **Response**:
  ```json
  {
    "status": "running",
    "current_agent": "analysis_agent",
    "progress": 45,
    "logs": [
      {
        "timestamp": 1718386380.12,
        "agent": "data_agent",
        "action": "complete",
        "message": "🔧 Data cleaned: 0 null fixes, 0 outlier flags",
        "progress": 30
      }
    ]
  }
  ```

### 3. Get Result
- **Endpoint**: `GET /api/swarm/result/{job_id}`
- **Response**: Returns the fully compiled `dashboard_config` ready to render.

### 4. Real-time Streaming (WebSocket)
- **URL**: `ws://localhost:8000/ws/swarm/{job_id}`
- Streams agent log entries as they complete their steps:
  ```json
  {
    "agent": "analysis_agent",
    "action": "complete",
    "message": "🔬 Generated 2 insights, 1 KPIs",
    "progress": 50,
    "status": "running"
  }
  ```

---

## Testing

Run the automated test suite testing the 5 core scenarios (happy path, missing data handling, critic revision loop, timeouts, and follow-ups):
```bash
cd backend
python -m pytest tests/test_swarm.py -v
```
