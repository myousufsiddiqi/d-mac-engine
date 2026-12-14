# schemas/test_schema.py
from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field


class TestReportSchema(BaseModel):
    project_name: str
    timestamp: str
    status: Literal["PASS", "FAIL"] = "PASS"
    phases: Dict[str, Any] = Field(default_factory=dict)
    tests_run: List[str] = Field(default_factory=list)
    passed: List[str] = Field(default_factory=list)
    failed: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    critical_errors: List[Dict[str, Any]] = Field(default_factory=list)
    affected_files: List[str] = Field(default_factory=list)
    affected_agents: List[str] = Field(default_factory=list)
    failed_endpoints: List[str] = Field(default_factory=list)
    repair_recommended: bool = False
    summary: str = ""
