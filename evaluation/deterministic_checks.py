# evaluation/deterministic_checks.py
"""Objective, deterministic verification checks for generated applications."""

import os
import re
import subprocess
import time
import requests
from typing import Dict, Any, Tuple, List

from schemas.requirement_schema import RequirementSchema
from schemas.blueprint_schema import BlueprintSchema, FieldType
from schemas.api_contract_schema import ApiContractSchema
from utils.process_utils import kill_port, wait_for_server


def check_requirements_contract(requirements: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validate RequirementAgent output against RequirementSchema."""
    errors = []
    try:
        RequirementSchema.model_validate(requirements)
        if len(requirements.get("entities", [])) < 1:
            errors.append("Requirements must contain at least 1 entity.")
    except Exception as e:
        errors.append(f"RequirementSchema validation failed: {e}")
    return len(errors) == 0, errors


def check_blueprint_contract(blueprint: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validate PlannerAgent output against BlueprintSchema and SQLite rules."""
    errors = []
    if not isinstance(blueprint, dict) or not blueprint.get("entities"):
        return False, ["Blueprint must contain a non-empty list of entities."]
    try:
        # Check raw input to ensure Planner explicitly emitted an 'id' primary key
        for raw_entity in blueprint.get("entities", []):
            if isinstance(raw_entity, dict):
                raw_fields = raw_entity.get("fields", [])
                has_id = any(
                    isinstance(f, dict) and f.get("name", "").lower() == "id" and (f.get("primary") or f.get("is_primary"))
                    for f in raw_fields
                )
                if not has_id:
                    errors.append(f"Entity '{raw_entity.get('name')}' is missing an 'id' primary key.")

        validated = BlueprintSchema.model_validate(blueprint)
        for entity in validated.entities:
            for field in entity.fields:
                if field.type not in FieldType:
                    errors.append(f"Field '{entity.name}.{field.name}' has invalid type '{field.type}'.")
    except Exception as e:
        errors.append(f"BlueprintSchema validation failed: {e}")
    return len(errors) == 0, errors


def check_prisma_schema_file(schema_path: str, blueprint: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validate that generated Prisma schema is complete and valid for SQLite."""
    errors = []
    if not os.path.exists(schema_path):
        return False, [f"Prisma schema not found at: {schema_path}"]

    try:
        with open(schema_path, "r", encoding="utf-8") as f:
            content = f.read()

        if "provider = \"sqlite\"" not in content and "provider = 'sqlite'" not in content:
            errors.append("Prisma schema does not specify SQLite provider.")

        if "url      = \"file:./dev.db\"" not in content and "url = \"file:./dev.db\"" not in content:
            errors.append("Prisma schema does not point to file:./dev.db.")

        # Check all entities are declared
        for entity in blueprint.get("entities", []):
            name = entity.get("name") if isinstance(entity, dict) else getattr(entity, "name", "")
            if name and f"model {name}" not in content:
                errors.append(f"Prisma schema missing model definition for '{name}'.")

        # Disallow prohibited SQLite types
        for prohibited_pat in [r"@db\.Decimal", r"@db\.VarChar", r"\bDecimal\b", r"\bDate\b", r"FieldType\."]:
            if re.search(prohibited_pat, content):
                errors.append(f"Prisma schema contains incompatible type/annotation matching: '{prohibited_pat}'.")
    except Exception as e:
        errors.append(f"Failed to read/validate Prisma schema: {e}")

    return len(errors) == 0, errors


def check_backend_files(backend_dir: str, blueprint: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Verify all expected controllers, routes, and server files exist in backend."""
    errors = []
    # If app.js does not exist but an alternative entry point exists, alias it to app.js
    app_js_path = os.path.join(backend_dir, "app.js")
    if not os.path.exists(app_js_path):
        for candidate in ["index.js", "server.js", "api.js"]:
            cand_p = os.path.join(backend_dir, candidate)
            if os.path.exists(cand_p):
                import shutil
                shutil.copyfile(cand_p, app_js_path)
                break

    required_files = ["app.js", "package.json", "prismaClient.js"]
    for req in required_files:
        p = os.path.join(backend_dir, req)
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            errors.append(f"Missing or empty required backend file: {req}")

    for entity in blueprint.get("entities", []):
        name = entity.get("name") if isinstance(entity, dict) else getattr(entity, "name", "")
        if name:
            lower = name.lower()
            ctrl_path = os.path.join(backend_dir, "controllers", f"{lower}Controller.js")
            route_path = os.path.join(backend_dir, "routes", f"{lower}Routes.js")
            if not os.path.exists(ctrl_path):
                errors.append(f"Missing controller: {lower}Controller.js")
            if not os.path.exists(route_path):
                errors.append(f"Missing route: {lower}Routes.js")

    return len(errors) == 0, errors


def check_frontend_files(frontend_dir: str, blueprint: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Verify all expected React components, pages, and configs exist in frontend."""
    errors = []
    required_files = [
        "package.json",
        ".env",
        os.path.join("public", "index.html"),
        os.path.join("src", "index.js"),
        os.path.join("src", "App.jsx"),
        os.path.join("src", "services", "api.js"),
        os.path.join("src", "pages", "Home.jsx")
    ]
    for req in required_files:
        p = os.path.join(frontend_dir, req)
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            errors.append(f"Missing or empty required frontend file: {req}")

    for entity in blueprint.get("entities", []):
        name = entity.get("name") if isinstance(entity, dict) else getattr(entity, "name", "")
        if name:
            list_page = os.path.join(frontend_dir, "src", "pages", f"{name}List.jsx")
            form_page = os.path.join(frontend_dir, "src", "pages", f"{name}Form.jsx")
            if not os.path.exists(list_page):
                errors.append(f"Missing page: {name}List.jsx")
            if not os.path.exists(form_page):
                errors.append(f"Missing page: {name}Form.jsx")

    return len(errors) == 0, errors


def test_backend_runtime_and_crud(
    backend_dir: str,
    test_port: int = 5005,
    blueprint: Dict[str, Any] = None,
    timeout: int = 15
) -> Tuple[bool, Dict[str, Any]]:
    """
    Spawns backend on an isolated test port, verifies /health,
    executes real CRUD requests, and cleanly terminates the process.
    """
    results = {
        "health_check": False,
        "crud_passed": False,
        "endpoints_tested": 0,
        "endpoints_succeeded": 0,
        "errors": []
    }

    if not os.path.exists(backend_dir):
        results["errors"].append("Backend directory does not exist.")
        return False, results

    # Free test port
    kill_port(test_port)
    time.sleep(1)

    env = os.environ.copy()
    env["PORT"] = str(test_port)

    proc = None
    try:
        proc = subprocess.Popen(
            ["node", "app.js"],
            cwd=backend_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        health_url = f"http://localhost:{test_port}/health"
        is_up = wait_for_server(health_url, timeout=timeout, interval=1)

        if not is_up:
            results["errors"].append(f"Backend did not respond on {health_url} within {timeout}s.")
            return False, results

        results["health_check"] = True

        # Run CRUD tests if blueprint provided
        if blueprint and blueprint.get("entities"):
            first_entity = blueprint["entities"][0]
            name = first_entity.get("name") if isinstance(first_entity, dict) else getattr(first_entity, "name", "")
            lower = name.lower()
            endpoint_url = f"http://localhost:{test_port}/api/{lower}"

            # 1. GET all
            results["endpoints_tested"] += 1
            get_res = requests.get(endpoint_url, timeout=5)
            if get_res.status_code == 200 and isinstance(get_res.json(), list):
                results["endpoints_succeeded"] += 1
            else:
                results["errors"].append(f"GET {endpoint_url} returned {get_res.status_code}")

            # 2. POST create
            results["endpoints_tested"] += 1
            mock_payload = {}
            for f in first_entity.get("fields", []):
                fname = f.get("name")
                ftype = f.get("type", "String")
                if fname != "id":
                    if ftype == "String":
                        mock_payload[fname] = f"Test {fname}"
                    elif ftype in ["Int", "Float"]:
                        mock_payload[fname] = 10
                    elif ftype == "Boolean":
                        mock_payload[fname] = True
                    elif ftype == "DateTime":
                        mock_payload[fname] = "2026-10-13T12:00:00.000Z"

            post_res = requests.post(endpoint_url, json=mock_payload, timeout=5)
            created_id = None
            if post_res.status_code in [200, 201]:
                results["endpoints_succeeded"] += 1
                created_id = post_res.json().get("id")
            else:
                results["errors"].append(f"POST {endpoint_url} returned {post_res.status_code}")

            # 3. DELETE created
            if created_id is not None:
                results["endpoints_tested"] += 1
                del_res = requests.delete(f"{endpoint_url}/{created_id}", timeout=5)
                if del_res.status_code == 200:
                    results["endpoints_succeeded"] += 1
                else:
                    results["errors"].append(f"DELETE {endpoint_url}/{created_id} returned {del_res.status_code}")

            results["crud_passed"] = (results["endpoints_succeeded"] == results["endpoints_tested"])

    except Exception as e:
        results["errors"].append(f"Exception during backend test: {e}")
    finally:
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        kill_port(test_port)

    success = results["health_check"] and (results["crud_passed"] if blueprint else True)
    return success, results
