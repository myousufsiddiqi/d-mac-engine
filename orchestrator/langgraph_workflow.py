# orchestrator/langgraph_workflow.py
"""LangGraph-based stateful orchestrator for Hybrid Multi-Agent Website Builder."""

import os
import json
import uuid
import sqlite3
from typing import TypedDict, Optional, List, Dict, Any, Literal

from agents.requirement_agent import extract_requirements
from agents.planner_agent import create_blueprint
from agents.database_agent import DatabaseAgent
from agents.backend_agent import BackendAgent
from agents.frontend_agent import FrontendAgent
from agents.testing_agent import TestingAgent
from schemas.requirement_schema import RequirementSchema
from schemas.blueprint_schema import BlueprintSchema
from schemas.api_contract_schema import ApiContractSchema
from schemas.launch_schema import LaunchStatusSchema
from utils.observability import AgentSpan, flush_observability
from utils.repair_memory import store_repair_solution
from utils.model_router import resolve_model, ModelTier


class WorkflowState(TypedDict, total=False):
    run_id: str
    prompt: str
    trace: Any
    requirements: Dict[str, Any]
    blueprint: Dict[str, Any]
    database_schema: str
    api_contract: Dict[str, Any]
    stage: str
    status: str  # "INITIALIZED", "RUNNING", "REPAIRING", "SUCCESS", "FAILED"
    test_report: Dict[str, Any]
    repair_targets: Dict[str, List[str]]
    repair_count: int
    max_repairs: int
    enable_testing: bool
    launch_status: Dict[str, Any]
    errors: List[str]
    isolated_run: bool
    workspace_dir: str


# ==============================================================================
# Graph Nodes
# ==============================================================================

def requirement_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 1: Extract domain requirements from user prompt."""
    print("\n[LangGraph:Step 1] Extracting Requirements...")
    prompt = state.get("prompt", "")
    try:
        req_dict = extract_requirements(prompt)
        # Validate through Pydantic
        validated = RequirementSchema.model_validate(req_dict)
        return {
            "requirements": validated.model_dump(),
            "stage": "requirements",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Requirement extraction error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "requirements",
            "status": "FAILED"
        }


def planning_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 2: Generate typed relational blueprint."""
    print("\n[LangGraph:Step 2] Creating Database Blueprint...")
    prompt = state.get("prompt", "")
    requirements = state.get("requirements", {})
    try:
        bp_dict = create_blueprint(prompt, requirements)
        # Validate through Pydantic
        validated = BlueprintSchema.model_validate(bp_dict)
        bp_dump = validated.model_dump(mode="json")

        # Guarantee image columns on showcase entities + capture image links from the prompt
        from utils.blueprint_enhancer import enhance_blueprint
        enhance_blueprint(bp_dump, prompt)
        bp_dump["user_prompt"] = prompt

        # Save blueprint artifact
        os.makedirs("outputs", exist_ok=True)
        with open("outputs/blueprint.json", "w", encoding="utf-8") as f:
            json.dump(bp_dump, f, indent=2)

        return {
            "blueprint": bp_dump,
            "stage": "planning",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Blueprint planning error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "planning",
            "status": "FAILED"
        }


def database_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 3: Generate and validate Prisma schema."""
    print("\n[LangGraph:Step 3] Generating Database Schema...")
    blueprint = state.get("blueprint", {})
    try:
        db_agent = DatabaseAgent(blueprint)
        schema = db_agent.run()
        return {
            "database_schema": schema,
            "stage": "database",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Database schema generation error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "database",
            "status": "FAILED"
        }


def backend_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 4: Generate Express controllers, routes, and app.js."""
    print("\n[LangGraph:Step 4] Generating Backend Code...")
    blueprint = state.get("blueprint", {})
    try:
        backend_agent = BackendAgent(blueprint)
        api_contract = backend_agent.run()
        # Validate API contract
        validated_contract = ApiContractSchema.model_validate(api_contract)
        return {
            "api_contract": validated_contract.model_dump(mode="json"),
            "stage": "backend",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Backend generation error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "backend",
            "status": "FAILED"
        }


def frontend_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 5: Generate React 18 UI components and pages."""
    print("\n[LangGraph:Step 5] Generating Frontend Code...")
    blueprint = state.get("blueprint", {})
    api_contract = state.get("api_contract", {})
    try:
        frontend_agent = FrontendAgent(blueprint, api_contract)
        frontend_agent.run()
        return {
            "stage": "frontend",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Frontend generation error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "frontend",
            "status": "FAILED"
        }


def testing_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 6 (Optional/Conditional): Automated verification."""
    print("\n[LangGraph:Step 6] Running Automated Tests...")
    blueprint = state.get("blueprint", {})
    api_contract = state.get("api_contract", {})

    try:
        testing_agent = TestingAgent(blueprint, api_contract)
        test_report = testing_agent.run()
        repair_targets = testing_agent.get_repair_targets() if hasattr(testing_agent, "get_repair_targets") else {}

        return {
            "test_report": test_report,
            "repair_targets": repair_targets,
            "stage": "testing",
            "status": "SUCCESS" if test_report.get("status") == "PASS" else "REPAIRING"
        }
    except Exception as e:
        err = f"Testing execution error: {e}"
        print(f"   [WARN] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "testing",
            "status": "REPAIRING"
        }


def repair_node(state: WorkflowState) -> Dict[str, Any]:
    """Targeted repair loop for failing components using ChromaDB RAG Episodic Memory."""
    from utils.repair_memory import query_repair_solution
    repair_count = state.get("repair_count", 0) + 1
    max_repairs = state.get("max_repairs", 2)
    print(f"\n[LangGraph:Repair] Attempt {repair_count}/{max_repairs}...")

    blueprint = state.get("blueprint", {})
    api_contract = state.get("api_contract", {})
    targets = state.get("repair_targets", {})
    test_report = state.get("test_report", {})

    # Query RAG Episodic Memory for past incident fixes matching current critical errors
    critical_errors = test_report.get("critical_errors", [])
    for err_item in critical_errors:
        err_text = str(err_item.get("detail", ""))
        if err_text:
            rag_match = query_repair_solution(err_text)
            if rag_match:
                print(f"   [RAG MEMORY] Found matching past fix for '{err_text[:60]}' -> {rag_match.get('code_fix', '')[:80]}")

    try:
        if "FrontendAgent" in targets or any(e.get("agent") == "FrontendAgent" or e.get("step") == "frontend_build" for e in critical_errors):
            entities = [e for e in targets.get("FrontendAgent", []) if e]
            frontend_agent = FrontendAgent(blueprint, api_contract)
            frontend_agent.repair_from_errors(critical_errors, fallback_entities=entities)
            store_repair_solution(
                error_trace=f"Frontend failure: {critical_errors[0].get('detail', '')[:120] if critical_errors else entities}",
                code_fix=f"Surgically healed frontend files via windowed AI snippet repair",
                component="FrontendAgent"
            )

        if "BackendAgent" in targets:
            entities = [e for e in targets["BackendAgent"] if e]
            if entities:
                backend_agent = BackendAgent(blueprint)
                backend_agent.regenerate_entities(entities)
                store_repair_solution(
                    error_trace=f"Backend failure on entities: {', '.join(entities)}",
                    code_fix=f"Regenerated Express controllers & routes for: {entities}",
                    component="BackendAgent"
                )

        if "DatabaseAgent" in targets:
            db_agent = DatabaseAgent(blueprint)
            schema = db_agent.run()
            os.makedirs("generated/backend/prisma", exist_ok=True)
            with open("generated/backend/prisma/schema.prisma", "w", encoding="utf-8") as f:
                f.write(schema)
            store_repair_solution(
                error_trace="Database schema mismatch or Prisma failure",
                code_fix="Re-synthesized schema.prisma via 100% dynamic AI generation",
                component="DatabaseAgent"
            )

        return {
            "repair_count": repair_count,
            "stage": "repair",
            "status": "RUNNING"
        }
    except Exception as e:
        err = f"Repair error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "repair_count": repair_count,
            "errors": state.get("errors", []) + [err],
            "stage": "repair",
            "status": "FAILED"
        }


def launch_node(state: WorkflowState) -> Dict[str, Any]:
    """Step 7: Launch verified full-stack application."""
    print("\n[LangGraph:Step 7] Local Application Launch...")
    blueprint = state.get("blueprint", {})
    isolated = state.get("isolated_run", False)

    if isolated:
        print("   [INFO] Isolated benchmark mode: skipping interactive browser launch.")
        return {
            "stage": "launch",
            "status": "SUCCESS",
            "launch_status": {"status": "LIVE", "isolated": True}
        }

    from orchestrator.pipeline import _launch_local
    try:
        _launch_local(blueprint)
        launch_status = {}
        try:
            with open("outputs/launch_status.json", "r", encoding="utf-8") as f:
                launch_status = json.load(f)
        except Exception:
            pass

        return {
            "launch_status": launch_status,
            "stage": "launch",
            "status": "SUCCESS" if launch_status.get("status") == "LIVE" else "FAILED"
        }
    except Exception as e:
        err = f"Launch error: {e}"
        print(f"   [ERROR] {err}")
        return {
            "errors": state.get("errors", []) + [err],
            "stage": "launch",
            "status": "FAILED"
        }


# ==============================================================================
# Conditional Edges / Routing Logic
# ==============================================================================

def route_after_requirements(state: WorkflowState) -> str:
    if state.get("status") == "FAILED" or not state.get("requirements", {}).get("entities"):
        return "failed_end"
    return "planning"


def route_after_planning(state: WorkflowState) -> str:
    if state.get("status") == "FAILED" or not state.get("blueprint", {}).get("entities"):
        return "failed_end"
    return "database"


def route_after_database(state: WorkflowState) -> str:
    if state.get("status") == "FAILED" or not state.get("database_schema"):
        return "failed_end"
    return "backend"


def route_after_backend(state: WorkflowState) -> str:
    if state.get("status") == "FAILED":
        return "failed_end"
    return "frontend"


def route_after_frontend(state: WorkflowState) -> str:
    if state.get("status") == "FAILED":
        return "failed_end"
    if state.get("enable_testing", False):
        return "testing"
    return "launch"


def route_after_testing(state: WorkflowState) -> str:
    test_report = state.get("test_report", {})
    if test_report.get("status") == "PASS":
        return "launch"

    repair_count = state.get("repair_count", 0)
    max_repairs = state.get("max_repairs", 2)
    if repair_count < max_repairs and test_report.get("repair_recommended"):
        return "repair"
    return "launch"


def route_after_repair(state: WorkflowState) -> str:
    if state.get("status") == "FAILED":
        return "failed_end"
    return "testing"


# ==============================================================================
# Workflow Construction
# ==============================================================================

def build_workflow_graph(checkpointer=None):
    """Compile and return the complete LangGraph StateGraph."""
    from langgraph.graph import StateGraph, START, END

    builder = StateGraph(WorkflowState)

    # Register nodes
    builder.add_node("requirements", requirement_node)
    builder.add_node("planning", planning_node)
    builder.add_node("database", database_node)
    builder.add_node("backend", backend_node)
    builder.add_node("frontend", frontend_node)
    builder.add_node("testing", testing_node)
    builder.add_node("repair", repair_node)
    builder.add_node("launch", launch_node)

    # Failed terminal node
    def failed_end_node(state: WorkflowState) -> Dict[str, Any]:
        print("\n[LangGraph] Workflow ended with status: FAILED")
        return {"status": "FAILED"}

    builder.add_node("failed_end", failed_end_node)

    # Normal and conditional edges
    builder.add_edge(START, "requirements")

    builder.add_conditional_edges(
        "requirements",
        route_after_requirements,
        {"planning": "planning", "failed_end": "failed_end"}
    )

    builder.add_conditional_edges(
        "planning",
        route_after_planning,
        {"database": "database", "failed_end": "failed_end"}
    )

    builder.add_conditional_edges(
        "database",
        route_after_database,
        {"backend": "backend", "failed_end": "failed_end"}
    )

    builder.add_conditional_edges(
        "backend",
        route_after_backend,
        {"frontend": "frontend", "failed_end": "failed_end"}
    )

    builder.add_conditional_edges(
        "frontend",
        route_after_frontend,
        {"launch": "launch", "testing": "testing", "failed_end": "failed_end"}
    )

    builder.add_conditional_edges(
        "testing",
        route_after_testing,
        {"launch": "launch", "repair": "repair"}
    )

    builder.add_conditional_edges(
        "repair",
        route_after_repair,
        {"testing": "testing", "failed_end": "failed_end"}
    )

    builder.add_edge("launch", END)
    builder.add_edge("failed_end", END)

    if checkpointer:
        return builder.compile(checkpointer=checkpointer)
    return builder.compile()


def get_sqlite_checkpointer(db_path: str = "outputs/checkpoints.sqlite"):
    """Initialize persistent SQLite checkpointer."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        conn = sqlite3.connect(db_path, check_same_thread=False)
        saver = SqliteSaver(conn)
        saver.setup()
        return saver
    except Exception as e:
        print(f"[WARN] SqliteSaver initialization notice: {e}. Falling back to MemorySaver.")
        try:
            from langgraph.checkpoint.memory import MemorySaver
            return MemorySaver()
        except Exception:
            return None
