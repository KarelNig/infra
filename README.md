# 🛡️ InfraGuard

Real-time infrastructure monitoring platform with a Grafana-style dashboard, alert engine, and dual-database backend.

---

## 🚀 What is this?

InfraGuard collects live server metrics (CPU, RAM, disk, network), evaluates alert rules, triggers incidents, and streams everything to a browser dashboard over WebSockets — no page reload needed.

---

## 🧰 Stack

| Layer | Technology |
|---|---|
| API | FastAPI + Uvicorn (async) |
| Real-time | WebSockets |
| Relational DB | PostgreSQL 15 + SQLAlchemy 2.0 (asyncpg) |
| Time-series DB | MongoDB 6 + Motor (async) |
| Metrics source | psutil traffic generator |
| Validation | Pydantic v2 |
| Infra | Docker Compose |

---

## 📐 Architecture

```
Browser Dashboard (HTML/JS)
        │  WebSocket  │  REST
        ▼             ▼
   FastAPI App (Uvicorn)
    ├── /servers   — CRUD servers         → PostgreSQL
    ├── /metrics   — write/read metrics   → MongoDB
    ├── /alerts    — alert rules          → PostgreSQL
    ├── /incidents — incident log         → PostgreSQL
    └── /ws        — live metric stream   → WebSocket broadcast
         │
    Alert Worker (background task)
         └── evaluates rules, fires incidents
```

---

## ⚡ Quick Start

### Prerequisites

- Docker & Docker Compose
- Python 3.11+

### 1. Start databases

```bash
docker compose up -d
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env   # edit DATABASE_URL / MONGO_URL if needed
```

Default values work out-of-the-box with Docker Compose.

### 4. Run the server

```bash
uvicorn app.main:app --reload
```

### 5. Open the dashboard

```
http://localhost:8000/static/dashboard.html
```

### 6. Generate synthetic metrics (optional)

```bash
python scripts/traffic_generator.py
```

---

## 📊 Dashboard Features

- Live CPU / RAM / Disk / Network charts (auto-refresh via WebSocket)
- Per-server metric history
- Active alert rules panel
- Incident timeline
- Grafana-inspired dark theme

---

## 🧪 Tests

```bash
pytest
```

---

## 📁 Project Structure

```
app/
  api/          — REST & WebSocket routers
  domain/       — Pydantic models
  infrastructure/ — DB repos, ORM models, DB init
  services/     — alerting, websocket manager, terraform
  workers/      — background alert evaluation loop
scripts/
  traffic_generator.py  — synthetic psutil-style metric producer
tests/          — pytest test suite
docker-compose.yml
```
