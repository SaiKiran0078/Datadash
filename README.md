<div align="center">

# DataDash

### Turn raw data into clear, evidence-backed decisions.

A browser-based analytics workspace to **profile, prepare, explore, visualize, and share tabular data**.

[![Version](https://img.shields.io/badge/version-6.0.29-2563eb?style=flat-square)](VERSION)
[![CI](https://github.com/SaiKiran0078/Datadash/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SaiKiran0078/Datadash/actions/workflows/ci.yml)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-informational?style=flat-square)](LICENSE)

[Features](#features) · [Workflow](#workflow) · [Quick start](#quick-start) · [Architecture](#architecture) · [Documentation](#documentation)

**Demo:** No public demo is currently published. Run DataDash locally with Docker Compose.

</div>

---

## Overview

DataDash brings common data-analyst tasks into one workflow. Import a dataset, understand its structure and quality, apply deliberate transformations, investigate patterns, build dashboards, and prepare reports for sharing.

## Features

| Area | Capabilities |
|---|---|
| **Import** | Load CSV, TSV, and XLSX files; select workbook sheets and inspect dataset dimensions. |
| **Profile** | Review inferred column types, missing values, duplicates, distributions, and data-quality signals. |
| **Prepare** | Preview and apply cleaning operations, transform columns, calculate fields, and use undo/redo snapshots. |
| **Explore** | Inspect descriptive summaries, category breakdowns, quartiles, skew, correlations, and outliers. |
| **Ask questions** | Ask natural-language questions and receive calculation-backed answers when the dataset supports them, with evidence and limitations. |
| **Visualize** | Build bar, line, pie, histogram, and scatter charts with chart recommendations. |
| **Dashboards** | Save multi-widget dashboards, apply filters, and create read-only share links. |
| **Model** | Build pivot tables and calculated columns with a restricted formula engine. |
| **Export** | Generate narrative reports and portable Excel, PowerPoint, Power BI PBIP, and Tableau TWBX outputs. Some exports may require validation in their target desktop applications. |
| **Protect** | Authenticate users, scope resources by owner, apply rate limits, and share dashboards read-only. |

### Analytical integrity

- The Insight Assistant uses deterministic, dataset-based rules; it is not presented as a connected generative-AI model.
- Correlation does not establish causation.
- Outliers are investigation signals, not automatic proof of incorrect data.
- If a question cannot be answered from the available fields, DataDash should explain the limitation rather than invent a result.
- The data-quality indicator is a prioritisation heuristic, not a certified data-quality standard.

## Workflow

```mermaid
flowchart LR
    A[Upload] --> B[Profile]
    B --> C[Prepare]
    C --> D[Analyze]
    D --> E[Visualize]
    E --> F[Dashboard]
    F --> G[Share and export]
```

1. **Upload** a CSV, TSV, or Excel workbook.
2. **Understand** the dataset with profiles, inferred types, and quality diagnostics.
3. **Prepare** data using previewable, explicit cleaning operations.
4. **Analyze** distributions, segments, relationships, and outliers.
5. **Visualize** measures with configurable charts.
6. **Build** dashboards from saved visualizations and filters.
7. **Deliver** reports, portable exports, or read-only dashboard links.

## Architecture

```mermaid
flowchart TB
    U[Analyst / Browser] --> FE[React + Vite frontend]
    FE --> API[FastAPI application]
    API --> ENG[Profiling, cleaning, analysis and Q&A]
    API --> DB[(PostgreSQL in Docker)]
    API --> FS[(Dataset file storage)]
    FE --> U
```

| Layer | Technologies |
|---|---|
| Frontend | React 18, Vite, React Router, Chart.js |
| API | Python, FastAPI, Uvicorn, Pydantic |
| Data processing | pandas, NumPy, openpyxl |
| Persistence | SQLAlchemy; PostgreSQL with Docker Compose; SQLite for local development |
| Export | openpyxl, python-pptx, Power BI and Tableau project packages |
| Delivery | Docker, Docker Compose, Nginx; optional Caddy HTTPS reverse proxy |
| Quality | pytest, Node.js test runner, Ruff, GitHub Actions |

## Quick start

Docker Compose is the recommended way to run the complete application.

### Requirements

- Docker Desktop (Windows/macOS) or Docker Engine with the Compose plugin
- Git
- A modern web browser

### 1. Clone the repository

```bash
git clone https://github.com/SaiKiran0078/Datadash.git
cd Datadash
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

On Windows PowerShell, use:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set unique values for `POSTGRES_PASSWORD` and `SECRET_KEY`. Use URL-safe characters for the database password because it is included in `DATABASE_URL`. Keep `.env` private; it is excluded from Git.

Default local web settings:

```dotenv
CORS_ORIGINS=http://localhost:8081
DATADASH_PORT=8081
```

If port `8081` is already in use, choose another free port (for example, `8082`) for `DATADASH_PORT` and set `CORS_ORIGINS` to the matching browser origin, such as `http://localhost:8082`.

### 3. Build and start

```bash
docker compose up --build -d
docker compose ps
```

Open the URL matching your configured port. With the default settings, use **http://localhost:8081**.

### Useful Docker commands

```bash
# Follow service logs
docker compose logs -f backend frontend db

# Rebuild the application services after source changes
docker compose up -d --build backend frontend

# Stop containers while preserving named volumes
docker compose down
```

> **Data safety:** Avoid `docker compose down -v` unless you intentionally want to delete the named PostgreSQL and dataset-storage volumes.

## Local development (without Docker)

Use Python 3.12+ and Node.js 20+.

### Backend — PowerShell

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:get_app --factory --reload --port 8000
```

The backend uses SQLite by default for local development. API health: `http://localhost:8000/api/health`. Interactive API documentation: `http://localhost:8000/api/docs`.

### Frontend — second terminal

```powershell
cd frontend
npm ci
npm run dev
```

Open the Vite development URL printed in the terminal. The frontend development server uses the Vite configuration to proxy API requests to the local backend; set `VITE_API_URL` only when using a separate API origin.

## Quality checks

Run backend checks from `backend/`:

```bash
python -m compileall -q app tests
ruff check app tests
pytest -q
```

Run frontend checks from `frontend/`:

```bash
npm ci
npm test
npm run build
```

GitHub Actions runs backend tests, frontend tests and the production frontend build, and Docker image builds. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml) for the workflow definition.

## Repository structure

```text
DataDash/
├── .github/
│   ├── workflows/              # Continuous integration
│   └── PULL_REQUEST_TEMPLATE.md
├── backend/
│   ├── app/
│   │   ├── api/routes/         # Authentication, datasets, dashboards, reports
│   │   ├── core/               # Settings, security and rate limiting
│   │   ├── db/                 # SQLAlchemy models and database setup
│   │   ├── engine/             # Loading, profiling, cleaning, analysis and Q&A
│   │   └── services/           # Dataset storage and dashboard services
│   └── tests/                  # Backend test suite
├── deploy/                     # Reverse-proxy configuration examples
├── docs/
│   ├── releases/               # Version-specific release notes
│   └── *.md                    # Architecture, API, workflow and feature guides
├── frontend/
│   ├── public/                 # Static public files and favicon
│   ├── src/
│   │   ├── components/         # Reusable interface components
│   │   ├── context/            # Authentication context
│   │   ├── pages/              # Application pages and workflows
│   │   └── utils/              # Analytics, KPI and report utilities
│   └── tests/                  # Frontend test suite
├── sample_data/                # Small example CSV dataset
├── .env.example                # Docker Compose environment template
├── docker-compose.yml
├── render.yaml                 # Optional Render Blueprint
├── CHANGELOG.md                # Release-note index
├── CONTRIBUTING.md
├── LICENSE
├── README.md
└── VERSION
```

## Documentation

| Document | Description |
|---|---|
| [Analyst workflow](docs/ANALYST_WORKFLOW.md) | End-to-end workflow and analyst interpretation notes |
| [API reference](docs/API.md) | API endpoints and request/response details |
| [Architecture](docs/ARCHITECTURE.md) | Application design and components |
| [Dataset intelligence](docs/DATASET_INTELLIGENCE.md) | Dataset profiling and quality intelligence |
| [Q&A engine](docs/QA_ENGINE.md) | Calculation-backed question answering |
| [Modeling workbench](docs/MODELING_WORKBENCH.md) | Pivoting and calculated fields |
| [Portable exports](docs/PORTABLE_EXPORTS.md) | Export formats and limitations |
| [Deployment](docs/DEPLOYMENT.md) | Docker deployment and operational notes |
| [Render deployment](docs/RENDER_DEPLOYMENT.md) | Optional Render Blueprint notes |
| [Release notes](CHANGELOG.md) | Version history and release details |
| [Verification record](docs/FINAL_VERIFICATION.md) | Recorded automated and runtime checks |
| [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | Contribution and security policies |

## Security and data handling

- Uploads are constrained by configured file-size, row, and column limits.
- Workbook sheets are selected as individual sources; unrelated sheets are not silently combined.
- Cleaning operations are previewed before explicit application.
- Keep an independent copy of source files when rollback is important.
- Before public deployment, replace example secrets, configure exact CORS origins, enforce HTTPS, and establish backups and monitoring.
- Back up PostgreSQL and the dataset storage volume together; metadata alone is not a complete backup.

Read [SECURITY.md](SECURITY.md) before exposing an instance publicly.

## Contributing

Bug reports, ideas, and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md), include reproduction steps for bugs, and add or update tests when behavior changes.

## License

This project is distributed under the MIT License. See [LICENSE](LICENSE) for details.

---

<div align="center">

**Built to make data work clearer, more traceable, and easier to share.**

If DataDash is useful to you, consider giving the repository a star.

</div>
