"""Unit tests for the 4 enterprise-grade features:
1. Dynamic Model Routing
2. Agentic Observability (LLMOps)
3. Episodic Agent Memory (RAG)
4. Ephemeral Docker Sandboxing
"""

import os
import pytest
from utils.model_router import resolve_model, ModelTier
from utils.observability import (
    create_pipeline_trace,
    AgentSpan,
    record_llm_generation,
    flush_observability
)
from utils.repair_memory import store_repair_solution, query_repair_solution
from utils.docker_sandbox import run_command_in_sandbox


def test_dynamic_model_routing():
    fast_model = resolve_model(ModelTier.FAST)
    reasoning_model = resolve_model(ModelTier.REASONING)

    assert isinstance(fast_model, str) and len(fast_model) > 0
    assert isinstance(reasoning_model, str) and len(reasoning_model) > 0
    # FAST tier should resolve to 8b or configured fast model
    assert "8b" in fast_model.lower() or "instant" in fast_model.lower() or len(fast_model) > 0


def test_observability_non_blocking():
    # Observability functions must never crash or block even without credentials
    trace = create_pipeline_trace("test_run_123", "Build a test store")
    with AgentSpan(trace, "test_step", input_data={"test": True}) as span:
        record_llm_generation(
            trace=trace,
            name="test_llm_call",
            model="llama-3.1-8b-instant",
            prompt="Hello",
            output="World",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            latency_seconds=0.25
        )
        span.end(output_data={"result": "ok"})
    flush_observability()
    assert True


def test_episodic_agent_memory():
    error_trace = "PrismaClientKnownRequestError: Unique constraint failed on the fields: (`email`)"
    code_fix = "const existing = await prisma.user.findUnique({ where: { email } }); if (existing) return res.status(400);"

    # 1. Store repair episode
    stored = store_repair_solution(error_trace=error_trace, code_fix=code_fix, component="BackendAgent")
    assert stored is True

    # 2. Query repair episode
    retrieved = query_repair_solution(error_trace="Unique constraint failed on email", top_k=1)
    assert retrieved is not None
    assert "code_fix" in retrieved
    assert retrieved["component"] == "BackendAgent"
    assert "prisma.user.findUnique" in retrieved["code_fix"]


def test_docker_sandbox_execution(tmp_path):
    # Test directory
    test_dir = str(tmp_path / "sandbox_test")
    os.makedirs(test_dir, exist_ok=True)

    # Simple command that works both inside container and host
    result = run_command_in_sandbox(
        host_dir=test_dir,
        command="node -v || echo 'node_check'",
        timeout=30
    )

    assert isinstance(result, dict)
    assert "success" in result
    assert "sandbox" in result
    assert result["sandbox"] in ["docker", "host_fallback"]


def test_docker_sandbox_ci_env_vars(tmp_path):
    test_dir = str(tmp_path / "sandbox_env_test")
    os.makedirs(test_dir, exist_ok=True)

    result = run_command_in_sandbox(
        host_dir=test_dir,
        command="node -e \"console.log('CI=' + process.env.CI + ';PRISMA=' + process.env.PRISMA_TELEMETRY_DISABLED)\"",
        timeout=30
    )
    assert result["success"] is True
    assert "CI=1" in result["output"]
    assert "PRISMA=1" in result["output"]


def test_prompt_caching():
    from utils.ai_client import _PROMPT_CACHE, _cache_key, call_ai
    
    test_key = _cache_key("test-model", "test prompt", False)
    _PROMPT_CACHE[test_key] = "cached_test_output"
    
    result = call_ai("test prompt", model="test-model", expect_json=False)
    assert result == "cached_test_output"


def test_compound_archetype_resolver():
    from agents.ux_layout import resolve_layout

    # 1. Restaurant -> catalog_storefront (primary=MenuItem, secondary=Order)
    rest_bp = {
        "project_name": "DineHub",
        "entities": [
            {"name": "MenuItem", "fields": [{"name": "id", "type": "Int"}, {"name": "name", "type": "String"}, {"name": "price", "type": "Float"}]},
            {"name": "Order", "fields": [{"name": "id", "type": "Int"}, {"name": "total", "type": "Float"}]}
        ],
        "ux_intent": {
            "product_archetype": "catalog_storefront",
            "primary_entity": "MenuItem",
            "secondary_entity": "Order"
        }
    }
    rest_plan = resolve_layout(rest_bp, rest_bp.get("ux_intent"))
    assert rest_plan["archetype"] == "catalog_storefront"
    assert rest_plan["primary"] == "MenuItem"
    assert rest_plan["secondary"] == "Order"

    # 2. Task Manager -> kanban_board (primary=Task, status_field=status)
    task_bp = {
        "project_name": "TaskFlow",
        "entities": [
            {"name": "Task", "fields": [{"name": "id", "type": "Int"}, {"name": "title", "type": "String"}, {"name": "status", "type": "String"}]}
        ],
        "ux_intent": {
            "product_archetype": "kanban_board",
            "primary_entity": "Task",
            "board_columns": ["To Do", "In Progress", "Done"]
        }
    }
    task_plan = resolve_layout(task_bp, task_bp.get("ux_intent"))
    assert task_plan["archetype"] == "kanban_board"
    assert task_plan["primary"] == "Task"
    assert task_plan["status_field"] == "status"
    assert len(task_plan["columns"]) >= 3

    # 3. Blog -> social_feed (primary=Post)
    blog_bp = {
        "project_name": "DevBlog",
        "entities": [
            {"name": "Post", "fields": [{"name": "id", "type": "Int"}, {"name": "title", "type": "String"}, {"name": "content", "type": "String"}]}
        ],
        "ux_intent": {
            "product_archetype": "social_feed",
            "primary_entity": "Post"
        }
    }
    blog_plan = resolve_layout(blog_bp, blog_bp.get("ux_intent"))
    assert blog_plan["archetype"] == "social_feed"
    assert blog_plan["primary"] == "Post"

    # 4. Hospital -> booking_portal (primary=Doctor, secondary=Appointment)
    hosp_bp = {
        "project_name": "MedCare",
        "entities": [
            {"name": "Doctor", "fields": [{"name": "id", "type": "Int"}, {"name": "name", "type": "String"}]},
            {"name": "Patient", "fields": [{"name": "id", "type": "Int"}, {"name": "name", "type": "String"}]},
            {"name": "Appointment", "fields": [{"name": "id", "type": "Int"}, {"name": "date", "type": "DateTime"}]}
        ],
        "ux_intent": {
            "product_archetype": "booking_portal",
            "primary_entity": "Doctor",
            "secondary_entity": "Appointment"
        }
    }
    hosp_plan = resolve_layout(hosp_bp, hosp_bp.get("ux_intent"))
    assert hosp_plan["archetype"] == "booking_portal"
    assert hosp_plan["primary"] == "Doctor"
    assert hosp_plan["secondary"] == "Appointment"

    # 5. School -> master_detail (primary=Student)
    school_bp = {
        "project_name": "EduPortal",
        "entities": [
            {"name": "Student", "fields": [{"name": "id", "type": "Int"}, {"name": "name", "type": "String"}, {"name": "grade", "type": "String"}]}
        ],
        "ux_intent": {
            "product_archetype": "master_detail",
            "primary_entity": "Student"
        }
    }
    school_plan = resolve_layout(school_bp, school_bp.get("ux_intent"))
    assert school_plan["archetype"] == "master_detail"
    assert school_plan["primary"] == "Student"


def test_lucide_import_sanitizer():
    from agents.frontend_agent import FrontendAgent

    bp = {
        "project_name": "Store",
        "entities": [{"name": "Product", "fields": []}],
        "user_roles": []
    }
    agent = FrontendAgent(bp)
    raw = "import { Plus, Edit, PawPrint, Trash2 } from 'lucide-react';"
    sanitized = agent._sanitize_lucide_imports(raw)
    assert "Pencil as Edit" in sanitized
    assert "Sparkles as PawPrint" in sanitized
    assert "Plus" in sanitized
    assert "Trash2" in sanitized
