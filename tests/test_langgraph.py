"""Unit tests for LangGraph state machine, nodes, and SQLite checkpointing."""

import os
import sqlite3
import pytest
from orchestrator.langgraph_workflow import (
    build_workflow_graph,
    get_sqlite_checkpointer,
    route_after_requirements,
    route_after_planning,
    route_after_database,
    route_after_backend,
    route_after_frontend,
    route_after_testing,
    route_after_repair,
    WorkflowState
)


def test_build_workflow_graph():
    graph = build_workflow_graph()
    assert graph is not None


def test_route_after_requirements():
    # Valid requirements route to planning
    state_valid: WorkflowState = {
        "status": "RUNNING",
        "requirements": {"entities": ["User", "Order"]}
    }
    assert route_after_requirements(state_valid) == "planning"

    # Failed status routes to failed_end
    state_failed: WorkflowState = {
        "status": "FAILED",
        "requirements": {"entities": ["User"]}
    }
    assert route_after_requirements(state_failed) == "failed_end"

    # Empty entities routes to failed_end
    state_empty: WorkflowState = {
        "status": "RUNNING",
        "requirements": {"entities": []}
    }
    assert route_after_requirements(state_empty) == "failed_end"


def test_route_after_planning():
    state_valid: WorkflowState = {
        "status": "RUNNING",
        "blueprint": {"project_name": "App", "entities": [{"name": "Item"}]}
    }
    assert route_after_planning(state_valid) == "database"

    state_invalid: WorkflowState = {
        "status": "RUNNING",
        "blueprint": {"project_name": "App", "entities": []}
    }
    assert route_after_planning(state_invalid) == "failed_end"


def test_route_after_frontend():
    # When testing is disabled (default demo flow), route directly to launch
    state_no_test: WorkflowState = {
        "status": "RUNNING",
        "enable_testing": False
    }
    assert route_after_frontend(state_no_test) == "launch"

    # When testing is enabled, route to testing
    state_with_test: WorkflowState = {
        "status": "RUNNING",
        "enable_testing": True
    }
    assert route_after_frontend(state_with_test) == "testing"


def test_route_after_testing():
    # Passing test routes to launch
    state_pass: WorkflowState = {
        "test_report": {"status": "PASS"},
        "repair_count": 0
    }
    assert route_after_testing(state_pass) == "launch"

    # Failing test with repairs left and repair_recommended routes to repair
    state_fail: WorkflowState = {
        "test_report": {"status": "FAIL", "repair_recommended": True},
        "repair_count": 0,
        "max_repairs": 2
    }
    assert route_after_testing(state_fail) == "repair"

    # Max repairs exceeded routes to launch
    state_exhausted: WorkflowState = {
        "test_report": {"status": "FAIL", "repair_recommended": True},
        "repair_count": 2,
        "max_repairs": 2
    }
    assert route_after_testing(state_exhausted) == "launch"


def test_sqlite_checkpointer_persistence(tmp_path):
    db_file = str(tmp_path / "checkpoints_test.sqlite")
    checkpointer = get_sqlite_checkpointer(db_file)
    assert checkpointer is not None

    # Verify tables created
    conn = sqlite3.connect(db_file)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row[0] for row in cursor.fetchall()]
    conn.close()
    assert "checkpoints" in tables
