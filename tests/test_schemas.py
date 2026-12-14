"""Unit tests for Pydantic v2 schemas across the multi-agent pipeline."""

import pytest
from pydantic import ValidationError
from schemas.requirement_schema import RequirementSchema
from schemas.blueprint_schema import BlueprintSchema, EntityModel, EntityField, FieldType
from schemas.api_contract_schema import ApiContractSchema, ApiEndpoint, HttpMethod
from schemas.launch_schema import LaunchStatusSchema
from schemas.test_schema import TestReportSchema


def test_requirement_schema_valid():
    data = {
        "entities": ["User", "Post"],
        "features": ["User authentication", "Post creation"],
        "summary": "Social blog application"
    }
    req = RequirementSchema.model_validate(data)
    assert req.entities == ["User", "Post"]
    assert len(req.features) == 2
    assert req.summary == "Social blog application"


def test_requirement_schema_defaults():
    req = RequirementSchema.model_validate({"entities": []})
    assert req.entities == []
    assert req.features == []
    assert req.summary is None


def test_blueprint_schema_valid():
    data = {
        "project_name": "TaskFlow",
        "description": "Task management system",
        "entities": [
            {
                "name": "Task",
                "fields": [
                    {"name": "id", "type": "Int", "is_primary": True},
                    {"name": "title", "type": "String", "is_required": True},
                    {"name": "completed", "type": "Boolean", "default": False}
                ],
                "relationships": []
            }
        ]
    }
    bp = BlueprintSchema.model_validate(data)
    assert bp.project_name == "TaskFlow"
    assert len(bp.entities) == 1
    assert bp.entities[0].name == "Task"
    assert bp.entities[0].fields[0].is_primary is True


def test_blueprint_type_coercion():
    # Database agent / LLM might emit lowercase or SQL types like "varchar", "bool", "integer"
    field1 = EntityField(name="title", type="varchar")
    assert field1.type == FieldType.STRING

    field2 = EntityField(name="count", type="integer")
    assert field2.type == FieldType.INT

    field3 = EntityField(name="is_done", type="bool")
    assert field3.type == FieldType.BOOLEAN


def test_api_contract_schema_valid():
    data = {
        "endpoints": [
            {
                "path": "/api/tasks",
                "method": "GET",
                "entity": "Task",
                "description": "List all tasks"
            },
            {
                "path": "/api/tasks",
                "method": "POST",
                "entity": "Task",
                "description": "Create a task",
                "request_body": {"title": "String"}
            }
        ]
    }
    contract = ApiContractSchema.model_validate(data)
    assert len(contract.endpoints) == 2
    assert contract.endpoints[0].method == HttpMethod.GET
    assert contract.endpoints[1].method == HttpMethod.POST


def test_launch_status_schema():
    valid_launch = {
        "status": "LIVE",
        "backend_url": "http://localhost:5000",
        "frontend_url": "http://localhost:3000",
        "errors": []
    }
    ls = LaunchStatusSchema.model_validate(valid_launch)
    assert ls.status == "LIVE"
    assert ls.frontend_url == "http://localhost:3000"


def test_launch_status_schema_invalid_status():
    with pytest.raises(ValidationError):
        LaunchStatusSchema.model_validate({
            "status": "UNKNOWN_STATUS",
            "errors": []
        })


def test_test_report_schema():
    report_data = {
        "project_name": "TaskFlow",
        "timestamp": "2026-10-13T12:00:00",
        "status": "PASS",
        "passed": ["health_check"],
        "failed": [],
        "warnings": [],
        "repair_recommended": False,
        "summary": "All tests passed"
    }
    report = TestReportSchema.model_validate(report_data)
    assert report.status == "PASS"
    assert "health_check" in report.passed
    assert not report.repair_recommended


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
