# D-MAC Engine — Deterministic Multi-Agent Web Compiler

[![CI](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml)
[![Live Showcase](https://img.shields.io/badge/Live%20Showcase-d--mac--engine.vercel.app-10b981?style=flat)](https://d-mac-engine.vercel.app/)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph%20StateGraph-6366f1?style=flat)](https://langchain-ai.github.io/langgraph/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)

An autonomous multi-agent software compiler that transforms natural-language product specifications into verified, full-stack **React 18 + Express + Prisma + PostgreSQL** web applications—backed by **LangGraph stateful orchestration**, **Pydantic v2 schema contracts**, **3-tier windowed JSX self-healing**, and a **3-phase deterministic QA verifier**.

**Live Production Showcase (Read-Only Demo):** [https://d-mac-engine.vercel.app/](https://d-mac-engine.vercel.app/)

---

## System Architecture

D-MAC runs as a **9-node, 7-conditional-edge LangGraph `StateGraph` (Directed Cyclic Graph)** persisted via `SqliteSaver` (`outputs/checkpoints.sqlite`), combining LLM synthesis with strict deterministic compiler gates and a bounded `testing ⇄ repair` self-healing cycle (`max_repairs = 2`).

```mermaid
flowchart TD
    START(["User Prompt<br/>CLI (main.py) · Flask SSE (server.py) · React Dashboard"]) --> REQ

    subgraph GRAPH["LangGraph StateGraph (9 Nodes · 7 Conditional Edges · SqliteSaver Checkpoints)"]
        direction TB
        REQ["1. requirements<br/>RequirementAgent + RequirementSchema<br/>(Gemini JSON Mode)"]
        PLAN["2. planning<br/>PlannerAgent + BlueprintSchema + UXIntent<br/>+ BlueprintEnhancer"]
        DB["3. database<br/>DatabaseAgent → Prisma 5 schema.prisma<br/>(Groq Reasoning/Fast)"]
        BE["4. backend<br/>BackendAgent → Express 4 + JWT/OTP<br/>Helmet · CORS · Rate Limits · node -c"]
        FE["5. frontend<br/>FrontendAgent → React 18 / Vite / Tailwind<br/>TS Stripper · 3,699 Lucide Whitelist · 3-Tier JSX Healer"]
        TEST["6. testing (Zero-LLM TestingAgent)<br/>Phase 1: Static · Phase 2: Docker/Host Build<br/>Phase 3: Live HTTP CRUD (6 ops/entity)"]
        REPAIR["7. repair<br/>Bounded Self-Healing (max_repairs = 2)<br/>ChromaDB MD5 Trace Lookup"]
        LAUNCH["8. launch (DeploymentAgent)<br/>Local Preview (+ Optional Playwright DOM Check)<br/>Supabase PostgreSQL + Vercel Serverless /api"]
        FAIL["9. failed_end<br/>Graceful Fatal-Error Termination"]

        REQ -->|valid| PLAN
        PLAN -->|valid| DB
        DB -->|valid| BE
        BE -->|valid| FE
        FE -->|valid| TEST

        TEST -->|"FAIL & repair_count < 2"| REPAIR
        REPAIR -->|"retry verification"| TEST
        TEST -->|"PASS (or cap reached)"| LAUNCH

        REQ & PLAN & DB & BE & FE -.->|"fatal error"| FAIL
    end

    LAUNCH --> END_NODE(["END — Deployed Full-Stack App"])
    FAIL --> END_NODE
```

---

## Core Engineering Highlights

### 1. Stateful Graph Orchestration & Typed Contracts
* **LangGraph `StateGraph` (`orchestrator/langgraph_workflow.py`):** 9 nodes (`requirements`, `planning`, `database`, `backend`, `frontend`, `testing`, `repair`, `launch`, `failed_end`), 7 conditional routers, 19-field typed `WorkflowState`, and persistent SQLite checkpointing.
* **Pydantic v2 Schema Enforcement (`schemas/`):** 5 schema modules (9 `BaseModel` classes, 2 `Enum` types) enforce contracts between every stage with bounded validation-error retries and automatic Prisma type normalization (`decimal`/`double`/`number` → `Float`, `date`/`timestamp` → `DateTime`, auto-injected primary key `id`).

### 2. Dual-Engine LLM Routing & Token Efficiency
* **Tiered Provider Routing (`utils/ai_client.py`, `utils/model_router.py`):**
  * **Google Gemini (`gemini-3.5-flash-lite`, fallback `gemini-3.5-flash`):** Native JSON mode for structured architecture extraction/planning and high-output-window React JSX generation/repair.
  * **Groq LPU (`openai/gpt-oss-120b` Reasoning tier, `openai/gpt-oss-20b` Fast tier, `qwen/qwen3.8-27b` rate-limit fallback):** Low-latency synthesis for Prisma schemas, Express controllers/routes, and delta refinements.
* **SHA-256 Prompt Cache:** Deduplicates identical `(model, expect_json, prompt)` calls in-session.
* **3-Tier Windowed JSX Self-Healing (`agents/frontend_agent.py`):**
  1. **Tier 1 — Snippet Surgery (`max_tokens=1200`):** Extracts a `±15`-line window around esbuild syntax/reference errors and splices only the repaired block.
  2. **Tier 2 — Tail Surgery (`max_tokens=1500`):** Completes truncated EOF components using the last 35 lines + header context.
  3. **Tier 3 — Full-Component Repair (`max_tokens=6000`):** Fallback full rewrite escalated to the Reasoning tier.

### 3. Adaptive UI Synthesis & Compiler Gates
* **Layout-Adaptive Shells (`agents/ux_layout.py`, `agents/frontend_agent.py`):** Dynamically adapts `App.jsx`, bespoke `Navbar.jsx`, and `Home.jsx` to `sidebar`, `top_nav`, or `full_bleed` layouts based on the planner's `UXIntent` archetype.
* **Frontend Sanitizers:** Automated regex TypeScript-to-JSX stripper and a **3,699-icon `lucide-react` whitelist** (`utils/valid_lucide_icons.json`) that catches and aliases hallucinated icons before Vite compilation.
* **Concurrent Media Seeding (`utils/image_seeder.py`):** Uses `ThreadPoolExecutor(max_workers=5)` to verify contextual assets with HTTP status and payload checks.

### 4. Deterministic 3-Phase Verification & Episodic Repair Memory
* **Zero-LLM `TestingAgent` (`agents/testing_agent.py`):**
  1. **Phase 1 — Static Analysis:** Verifies controllers, routes, Prisma models, CommonJS compliance, truncation, and JSX sanitization.
  2. **Phase 2 — Build & Schema Sync:** Runs `npm install`, `prisma@5 generate` + `db push`, and `vite build` (uses `docker` `node:18-alpine` sandbox on Linux/macOS with host fallback on Windows).
  3. **Phase 3 — Live Runtime CRUD:** Boots the generated Express server on `:5000`, checks `/health`, and executes **6 live HTTP CRUD requests per entity** (`GET_ALL`, `CREATE`, `GET_BY_ID`, `UPDATE`, `GET_ALL_AFTER_CREATE`, `DELETE`).
* **Episodic Repair Memory (`utils/repair_memory.py`):** Embedded ChromaDB (`outputs/repair_memory_db`) using deterministic 128-dim MD5 token hashing to store and retrieve matching error traces during repair runs.
* **Optional Runtime Browser Healer (`utils/self_healing_browser.py`):** Headless Playwright Chromium inspection for runtime DOM/Vite overlay errors on local launches.

### 5. Security-First Generated Applications
Every generated full-stack app ships with production middleware out of the box (`agents/backend_agent.py`):
* **Auth Entry Gate & Email OTP:** Sign In / Sign Up / Guest Explorer flow with `bcryptjs` password hashing, 7-day JWT sessions, RBAC middleware, and DNS MX + SMTP 6-digit email verification.
* **Zero Hardcoded Admin Backdoors:** No pre-seeded admin credentials or exposed admin surfaces.
* **Public Showcase Hardening:** Production deployments support strict `SHOWCASE_READ_ONLY` write protection, `helmet` security headers, strict `ALLOWED_ORIGINS` CORS, `16kb` JSON payload limits, and scoped IP rate limiters (`login`, `authAction`, `write`).

---

## Verified Test & Benchmark Results

All numbers below are measured directly from repository test runs and artifacts:

| Verification Layer | Measured Result | Scope / Notes |
| :--- | :--- | :--- |
| **Automated Unit & Contract Suite (`pytest -v`)** | **26 / 26 passed (0 warnings)** | 4 test files covering Pydantic schemas, LangGraph routing & SQLite checkpoints, deterministic checks, model routing, prompt caching, ChromaDB memory, Docker sandbox, archetype resolver, and Lucide sanitizer. |
| **Live Runtime CRUD Integration (`TestingAgent`)** | **72 / 72 passed (100%)** | Full Static + Build + Runtime pass on generated showcase app *Replate Hub* (12 entities × 6 live HTTP CRUD checks). |
| **Multi-Domain Benchmark Harness (`evaluation/`)** | **66.65s (`PROMPT_01_BLOG`)** | 10-domain benchmark dataset defined; baseline single-prompt run passed schema, Prisma, backend, and frontend structural gates with `0.75` entity coverage (full 10-prompt + DeepEval judge sweep on roadmap). |

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Orchestration & Contracts** | Python 3.12, LangGraph (`StateGraph` + `SqliteSaver`), Pydantic v2 |
| **LLM Providers & Memory** | Google Gemini (`gemini-3.5-flash-lite` / `flash`), Groq (`openai/gpt-oss-120b` / `20b`, `qwen/qwen3.8-27b`), ChromaDB |
| **Control Plane & Dashboard** | Flask + Flask-CORS (7 REST/SSE endpoints on `:5001`), React 18, Vite 6, Tailwind CSS 3.4, Framer Motion |
| **Generated App Stack** | React 18, Vite, Tailwind CSS, Lucide React, Node.js, Express 4, Prisma 5, PostgreSQL (Supabase), JWT, bcryptjs, Helmet, Nodemailer |
| **Verification & Deployment** | Pytest, GitHub Actions CI, Docker (`node:18-alpine`), Playwright (optional), Vercel Edge + Serverless `/api`, Supabase |

---

## Project Structure

```text
d-mac-engine/
├── .github/workflows/ci.yml        # Automated Python 3.12 pytest CI
├── agents/                         # 8 specialized agents + UX layout resolver
├── orchestrator/                   # LangGraph StateGraph & lifecycle pipeline
├── schemas/                        # 5 Pydantic v2 contract modules
├── utils/                          # Dual-engine AI router, ChromaDB memory, deployer, sanitizers
├── dashboard/                      # React 18 + Vite 6 real-time SSE operator UI
├── tests/                          # 4 pytest suites (26 tests)
├── evaluation/                     # 10-domain benchmark suite & deterministic checks
├── server.py                       # Flask orchestration & SSE streaming API
├── main.py                         # Interactive CLI runner
├── vercel.json                     # Unified Vercel frontend + /api rewrite config
├── requirements.txt                # Python dependencies
└── .env.example                    # Environment configuration template
```

---

## Quick Start

### 1. Clone & Configure Environment
```bash
git clone https://github.com/myousufsiddiqi/d-mac-engine.git
cd d-mac-engine
python -m venv venv
# Windows: venv\Scripts\activate   |   macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your GEMINI_API_KEY and GROQ_API_KEY in .env
```

### 2. Install Operator Dashboard Dependencies
```bash
cd dashboard && npm install && cd ..
```

### 3. Run Tests & Launch
```bash
# Verify offline test suite (26 tests, no API keys required)
pytest -v

# Start orchestrator API (:5001) and React dashboard (:5173)
python server.py
# In a second terminal:
cd dashboard && npm run dev
```


---

## License

Released under the [MIT License](./LICENSE).
