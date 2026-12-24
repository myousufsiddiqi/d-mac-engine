# D-MAC Engine — AI-Powered Full-Stack Application Generator

[![CI](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-6366F1)](https://github.com/langchain-ai/langgraph)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=white)](https://react.dev/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

D-MAC Engine is a multi-agent application generation platform that transforms natural language requirements into full-stack web applications.

The system coordinates specialized AI agents to generate database schemas, backend APIs and frontend interfaces, incorporating automated testing, error recovery and deployment support.

Built as a Final Year Project at FAST-NUCES Karachi, D-MAC explores the intersection of applied AI, software engineering and automated quality assurance.

**[Live Engine Demo](https://d-mac-engine.vercel.app/)** · **[Generated Application Showcase](https://fyp-live-showcase.vercel.app/)** · **[Installation](#getting-started)**

---

## Key Features

- **Multi-Agent Orchestration** — Coordinates specialized generation stages using LangGraph.
- **Full-Stack Generation** — Generates React interfaces, Express APIs and Prisma database schemas.
- **Real-Time Dashboard** — Displays generation progress using Server-Sent Events (SSE).
- **Automated Testing** — Performs static analysis, build validation and runtime API testing.
- **Automated Error Recovery** — Attempts to repair generated code when validation fails.
- **Model Routing** — Selects between Gemini and Groq models according to task requirements.
- **State Persistence** — Stores workflow checkpoints and previous repair information.
- **Deployment Support** — Integrates with Supabase and Vercel for cloud deployment.

---

## System Architecture

D-MAC uses a LangGraph StateGraph consisting of nine workflow nodes and seven conditional routers. The workflow maintains shared state across generation stages and supports a bounded testing and repair cycle.

```mermaid
flowchart TD
    A[User Requirements] --> B[Requirements Analysis]
    B --> C[Application Planning]
    C --> D[Database Generation]
    D --> E[Backend Generation]
    E --> F[Frontend Generation]
    F -->|Testing Enabled| G[Automated Testing]
    F -->|Testing Disabled| I[Application Launch]
    G -->|Repair Required| H[Code Repair]
    H -->|Retry| G
    G -->|Pass or No Retry Available| I
    H -->|Repair Error| J[Failed]
```

Workflow state is persisted through SQLite checkpoints, allowing intermediate results to be stored throughout execution.

The default workflow supports up to two repair attempts. Application launch and test success are tracked separately.

[View Workflow Implementation](orchestrator/langgraph_workflow.py)

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Programming Languages | Python 3.12, JavaScript |
| AI Orchestration | LangGraph, Pydantic v2 |
| LLM Providers | Google Gemini, Groq |
| Backend | Flask, Node.js, Express.js |
| Frontend | React 18, Vite, Tailwind CSS, Framer Motion |
| Databases | SQLite, PostgreSQL, Supabase |
| ORM | Prisma |
| Memory & Retrieval | ChromaDB, SQLite Checkpointing |
| Authentication | JWT, bcryptjs, Email OTP |
| Testing | Pytest, HTTP Integration Testing, Playwright |
| DevOps | Docker, GitHub Actions, Vercel |

---

## Technical Implementation

### 1. Multi-Agent Orchestration

The generation pipeline uses specialized components with clearly defined responsibilities.

| Component | Responsibility |
|---|---|
| Requirements Agent | Converts natural language input into structured requirements. |
| Planning Agent | Generates an application blueprint and architectural specifications. |
| Database Agent | Generates Prisma schemas and database relationships. |
| Backend Agent | Generates Express controllers, routes and authentication middleware. |
| Frontend Agent | Generates React components, pages and application layouts. |
| Testing Agent | Performs static, build and runtime validation. |
| Repair Node | Coordinates corrective actions for detected errors. |
| Launch Node | Starts generated application services. |
| Failure Node | Handles unsuccessful workflow execution. |

Pydantic schemas validate structured data exchanged between stages, including application blueprints and API contracts.

### 2. Model Routing & Prompt Caching

The AI client supports multiple model providers and configurable model tiers.

- Google Gemini for selected planning and frontend generation tasks.
- Groq-hosted models for code generation and refinement.
- Task-based model selection and fallback handling.
- SHA-256-based prompt caching to reuse identical requests within a session.
- Configurable token limits for individual generation tasks.

[AI Client](utils/ai_client.py) · [Model Router](utils/model_router.py)

### 3. Frontend Generation & Error Recovery

The frontend generator supports multiple application layouts and automated JSX validation.

A three-tier repair strategy handles selected generation errors.

| Tier | Strategy |
|---|---|
| 1 | Repair the affected code block surrounding a reported error. |
| 2 | Complete truncated components using the final portion of the source file. |
| 3 | Regenerate the complete component when smaller repairs fail. |

Additional frontend processing includes:

- JSX syntax cleanup.
- Lucide React icon import validation.
- Dynamic navigation and layout generation.
- API integration with generated backend services.

[Frontend Implementation](agents/frontend_agent.py)

### 4. Automated Testing Pipeline

Generated applications undergo three phases of verification when testing is enabled.

#### Phase 1 — Static Analysis

- Controller and route validation.
- Prisma schema inspection.
- Package configuration checks.
- JSX syntax and import validation.
- Detection of incomplete generated files.

#### Phase 2 — Build Validation

- Dependency installation.
- Prisma client generation.
- Database schema synchronization.
- Vite production build.
- Selected Docker-based build execution.

#### Phase 3 — Runtime API Testing

The testing agent starts the generated Express server and performs HTTP checks against generated entities.

| Operation | HTTP Method |
|---|---|
| Retrieve all records | GET |
| Create a record | POST |
| Retrieve a record by ID | GET |
| Update a record | PUT |
| Verify updated collection | GET |
| Delete a record | DELETE |

The workflow can use recorded failures to trigger automated repair attempts.

[Testing Agent](agents/testing_agent.py)

### 5. Repair Memory

D-MAC uses ChromaDB to store and retrieve previous error traces and suggested fixes.

This allows the repair workflow to reference previously encountered problems during subsequent generation attempts.

Retrieved solutions remain subject to validation.

[Repair Memory Implementation](utils/repair_memory.py)

### 6. Authentication & Application Features

Generated backend templates support:

- User registration and authentication.
- Password hashing using bcryptjs.
- JWT-based sessions.
- Role-based access control (RBAC).
- Email OTP verification with SMTP configuration.
- Configurable CORS policies.
- Request rate limiting.
- Read-only showcase mode.

Generated applications should undergo additional security and functional reviews before production deployment.

---

## Testing & Benchmark Results

### Recorded Results

| Verification Layer | Result | Scope |
|---|---|---|
| Python Test Suite | 26 test functions | Schema validation, workflow routing, checkpoints and utility testing |
| Runtime CRUD Testing | 72/72 checks passed | Recorded Replate Hub showcase with 12 entities |
| Benchmark Execution | 66.65 seconds | Single blog application benchmark |
| Entity Coverage | 75% | Recorded blog benchmark |
| Continuous Integration | GitHub Actions | Automated Python test execution |

### Test Coverage

The Python test suite covers:

- Pydantic schema validation.
- LangGraph workflow routing.
- SQLite checkpointing.
- Model routing and prompt caching.
- Repair memory.
- Frontend sanitization.
- Structural application checks.

### Benchmark Scope

The evaluation directory contains a multi-domain benchmark dataset, deterministic structural checks and an optional LLM-based evaluation component.

The current recorded benchmark covers one application prompt. Structural checks passed, while entity coverage remained incomplete and the DeepEval evaluation returned an error.

The recorded showcase results represent a specific generated application and do not guarantee identical results for every generation.

[View Test Suite](tests/) · [Benchmark Implementation](evaluation/) · [Benchmark Results](evaluation/reports/summary.csv)

---

## Project Structure

```text
d-mac-engine/
├── .github/
│   └── workflows/
│       └── ci.yml             # Automated Python testing
├── agents/                    # Application generation components
│   ├── requirement_agent.py
│   ├── planner_agent.py
│   ├── database_agent.py
│   ├── backend_agent.py
│   ├── frontend_agent.py
│   ├── testing_agent.py
│   ├── deployment_agent.py
│   └── ux_layout.py
├── orchestrator/              # Workflow coordination
│   ├── langgraph_workflow.py
│   └── pipeline.py
├── schemas/                   # Pydantic data contracts
├── utils/                     # Model routing, memory and deployment
├── dashboard/                 # React-based operator dashboard
├── tests/                     # Python test suite
├── evaluation/                # Benchmarking and evaluation
├── server.py                  # Flask API and SSE server
├── main.py                    # Command-line entry point
├── requirements.txt           # Python dependencies
├── pytest.ini                 # Pytest configuration
├── vercel.json                # Deployment configuration
├── .env.example               # Environment variable template
└── LICENSE
```

---

## Getting Started

### Prerequisites

- Python 3.12
- Node.js and npm
- Google Gemini API key
- Groq API key
- Docker for supported sandboxed build operations

> [!WARNING]
> Run the engine in an isolated development environment with disposable data. Generation can overwrite previous output, reset databases, stop processes on ports 3000 and 5000, and execute generated code. The deployment workflow can also attempt Git pushes when a repository is configured.

### 1. Download the Repository

[Download Source Code](https://github.com/myousufsiddiqi/d-mac-engine/archive/refs/heads/main.zip)

Extract the ZIP into a separate development directory outside an existing Git repository.

Open a terminal in the project root.

### 2. Create a Python Virtual Environment

```bash
python -m venv venv
```

**Windows (PowerShell)**

```powershell
.\venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source venv/bin/activate
```

### 3. Install Python Dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file using `.env.example` as the template.

```env
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key
FLASK_PORT=5001
```

Optional configurations include model overrides, SMTP credentials and Langfuse observability.

Keep API credentials private and exclude `.env` from version control.

### 5. Install Dashboard Dependencies

```bash
cd dashboard
npm install
cd ..
```

### 6. Run the Automated Tests

```bash
python -m pytest -v
```

### 7. Start the Application

**Terminal 1 — Flask Server**

```bash
python server.py
```

**Terminal 2 — React Dashboard**

```bash
cd dashboard
npm run dev
```

### Local Services

| Service | Address |
|---|---|
| Operator Dashboard | http://localhost:5173 |
| Flask Orchestration API | http://localhost:5001 |
| Generated Frontend | http://localhost:3000 |
| Generated Backend | http://localhost:5000 |

Alternatively, launch the command-line interface:

```bash
python main.py
```

---

## Generated Output

The engine creates application files and execution reports during generation.

| Path | Description |
|---|---|
| `generated/backend/` | Generated Express backend and Prisma schema |
| `generated/frontend/` | Generated React application |
| `outputs/blueprint.json` | Structured application blueprint |
| `outputs/test_report.json` | Automated verification results |
| `outputs/launch_status.json` | Application launch status |
| `outputs/deployment_report.json` | Deployment execution report |
| `outputs/checkpoints.sqlite` | Persistent workflow checkpoints |
| `outputs/repair_memory_db/` | ChromaDB repair memory |

Preserve any required generated files before starting another generation.

---

## Deployment

D-MAC includes deployment utilities supporting:

- Supabase PostgreSQL integration.
- Prisma database synchronization.
- Vercel frontend and backend deployment.
- Git-based deployment workflows.
- Generated application showcase configuration.

Cloud deployment requires additional configuration through `cloud_deployment_config.json`.

Review the deployment configuration before connecting cloud services. The deployment helper can reset the configured database and publish generated files to a Git repository.

[Deployment Implementation](utils/cloud_deployer.py)

---

## Known Limitations

- Generated application quality depends on prompt clarity and model responses.
- Automated repairs cannot resolve every generation failure.
- Model availability, rate limits and API costs depend on external providers.
- Selected build operations can execute directly on the host machine.
- A successful application launch does not guarantee that all automated checks passed.
- Current benchmark results cover a limited number of application scenarios.
- Generated applications require manual review before real-world deployment.

---

## Future Improvements

- Expand evaluation across multiple application domains.
- Improve API contract validation between generated components.
- Extend automated browser-based end-to-end testing.
- Improve error recovery and generation reliability.
- Strengthen execution isolation and deployment controls.
- Expand generation performance and token usage monitoring.

---

## Author

**Muhammad Yousuf Siddiqi**

BS Computer Science — FAST-NUCES Karachi

[GitHub](https://github.com/myousufsiddiqi) · [LinkedIn](https://www.linkedin.com/in/muhammad-yousuf-siddiqi-b81416296/) · [Portfolio](https://myousufsiddiqi.vercel.app/)

---

## License

This project is released under the [MIT License](LICENSE).
