# D-MAC Engine

[![CI](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/myousufsiddiqi/d-mac-engine/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](.github/workflows/ci.yml)
[![MIT License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

D-MAC generates a full-stack web application from a plain-language description. It turns requirements into a shared plan, generates a Prisma schema, Express API and React interface, then checks whether the pieces build and work together.

**[View the engine demo](https://d-mac-engine.vercel.app/) · [Explore a generated application](https://fyp-live-showcase.vercel.app/) · [Run locally](#run-locally)**

## Architecture

A React dashboard sends the prompt to a Flask API and displays progress through Server-Sent Events (SSE). A LangGraph workflow coordinates nine nodes. Each stage reads the shared state and returns updates for the next stage.

```mermaid
flowchart TD
    A[Requirements and planning] --> B[Schema, API and React UI]
    B -->|Test| C[Validation]
    B -->|Skip tests| D[Launch]
    C -->|Pass or stop retrying| D
    C -->|Retry available| E[Repair]
    E --> C
    E -->|Error| F[Failed]
```

The diagram follows the main generation path. Each generation stage can also route directly to the failure node. The [workflow definition](orchestrator/langgraph_workflow.py) contains all seven conditional routers.

**Launch and test results are separate.** The default pipeline allows two repair attempts. If a check fails and the engine cannot retry, it can still attempt to launch the app. Check `outputs/test_report.json` alongside `outputs/launch_status.json`.

### How the components work together

| Component | Responsibility |
| --- | --- |
| [Requirements](agents/requirement_agent.py) and [planning](agents/planner_agent.py) | Convert the prompt into structured requirements and a blueprint shared by the generators. |
| [Pydantic schemas](schemas/) | Validate structured data such as entity definitions and API contracts. Normalize field types for Prisma. |
| [Database](agents/database_agent.py) and [backend](agents/backend_agent.py) | Generate the Prisma schema, Express routes, controllers and authentication middleware. Local generation uses SQLite. The cloud deployment path targets PostgreSQL on Supabase. |
| [Frontend](agents/frontend_agent.py) and [layouts](agents/ux_layout.py) | Generate React pages and navigation from the plan, check icon imports and clean up invalid JSX before building. |
| [Model routing](utils/model_router.py) and [AI client](utils/ai_client.py) | Select Gemini or Groq models by task. An in-memory cache reuses matching requests during a run. |
| [Orchestration](orchestrator/pipeline.py) | Initialize the workspace, run the graph and start the generated services. SQLite checkpoints preserve workflow state in `outputs/checkpoints.sqlite`. |

### Two levels of repair

The [frontend generator](agents/frontend_agent.py) can repair a component before the full application reaches testing. It can patch the lines around a reported error, complete a truncated file using its final 35 lines, or regenerate the component when a smaller edit fails.

The workflow can also retry after application-level checks. The [repair memory](utils/repair_memory.py) uses ChromaDB to retrieve previous error traces and suggested fixes. A retrieved fix still needs to pass the next test run.

### Generated application features

The backend templates include password hashing with bcryptjs, JWT sessions, role-based access checks and email verification. Email delivery requires SMTP configuration. The templates also support origin restrictions, request limits and a read-only showcase mode.

Review the generated permissions for each role before sharing a deployment. For example, check that a guest cannot modify a record and that a rejected update leaves the original record unchanged.

## Testing and results

The [testing agent](agents/testing_agent.py) checks generated code in three phases.

1. **Static checks** inspect controllers, routes, Prisma models, package files and frontend source for structural problems.
2. **Build checks** install dependencies, generate the Prisma client, apply the schema and build the Vite frontend.
3. **Runtime checks** start the Express server, check its health endpoint and exercise six operations per entity. The sequence lists records, creates one, fetches it by ID, updates it, lists records again and deletes it.

| Evidence | Result | Scope |
| --- | --- | --- |
| [Python tests](tests/) | 26 test functions across four files | The [CI workflow](.github/workflows/ci.yml) runs pytest on Python 3.12. It covers engine behavior such as schema validation, routing and checkpoints. |
| Replate Hub showcase | 72 of 72 HTTP checks reported as passing | One generated app with 12 entities and six checks per entity. |
| [Blog benchmark](evaluation/reports/summary.csv) | 66.65 seconds, 75% entity coverage, DeepEval error | One recorded prompt from the [benchmark dataset](evaluation/dataset.py). |

The blog run illustrates a limitation of the [benchmark runner](evaluation/benchmark_runner.py). It sets `final_success` from static checks alone. The blog example passed those checks even though entity coverage was incomplete and the separate model evaluation returned an error.

## Run locally

> [!WARNING]
> Use a disposable workspace and database. New runs clear earlier generated files and reports, and may stop processes on ports 3000 and 5000. Prisma checks can reset the database. The launch path can also attempt a Git push and a cloud database reset. Use the source ZIP below to keep the trial outside a Git checkout.

### 1. Prepare a clean workspace

Download the [source ZIP](https://github.com/myousufsiddiqi/d-mac-engine/archive/refs/heads/main.zip) and extract it into a new folder outside any Git repository. Open a terminal in the folder containing `server.py`.

Use Python 3.12, Node.js with npm and npx, and an isolated environment where generated code can run. Keep ports 3000, 5000, 5001 and 5173 available. Leave `cloud_deployment_config.json` absent for a local trial.

```bash
python -m venv venv
```

Activate the environment with the command for your shell.

| Shell | Command |
| --- | --- |
| Windows PowerShell | `.\venv\Scripts\Activate.ps1` |
| macOS or Linux | `source venv/bin/activate` |

Install the Python dependencies and run the engine tests.

```bash
python -m pip install -r requirements.txt
python -m pytest -v
```

### 2. Configure model access

Copy [.env.example](.env.example) to `.env` in the project root. Set `GEMINI_API_KEY` and `GROQ_API_KEY` for generation. Model availability, rate limits and costs depend on your provider accounts. Prompts and code may be sent to external services, so use sample data.

Keep `FLASK_PORT` at `5001` unless you also change the [Vite proxy](dashboard/vite.config.js). Optional settings cover model overrides, Langfuse tracing and SMTP delivery.

### 3. Start the dashboard

Start the Flask API in the activated environment.

```bash
python server.py
```

Open a second terminal in the same project root.

```bash
cd dashboard
npm install
npm run dev
```

Open [the dashboard](http://localhost:5173), submit a prompt such as “Build a reading list with authors and reading status” and follow the progress log. The generated frontend and API use [port 3000](http://localhost:3000) and [port 5000](http://localhost:5000/health) respectively. For a terminal-only run, use `python main.py` instead of starting the dashboard and Flask server.

### 4. Inspect the output

| Path | What to inspect |
| --- | --- |
| `outputs/blueprint.json` | Planned entities, fields and application structure |
| `generated/backend/` | Express application, routes, controllers and Prisma schema |
| `generated/frontend/` | React source and Vite configuration |
| `outputs/test_report.json` | Check results and errors that may remain after repair |
| `outputs/launch_status.json` | Service URLs and startup errors |

Copy any output you want to keep before starting another generation.

## Deployment considerations

The [cloud deployment helper](utils/cloud_deployer.py) supports a Supabase database and a Git staging repository connected to Vercel. It can reset the configured database and publish newly generated files. If `generated/` has no Git metadata, the helper can fall back to the engine repository. Review the destination before running with Git credentials or cloud configuration.

Docker support covers selected build commands. Other steps can run directly on the host, including dependency installation and the generated application. Review the output before connecting it to real data or exposing it publicly.

## License

Released under the [MIT License](LICENSE).
