# agents/testing_agent.py
"""
TestingAgent -- Three-phase validation of generated applications.

Phase 1: Static analysis (file existence, completeness, known bugs)
Phase 2: Build validation (npm install, prisma, react-scripts build)
Phase 3: Runtime tests (start server, CRUD every entity via HTTP)

All test logic is deterministic -- zero LLM calls during test execution.
"""
import os
import re
import json
import shutil
import time
import subprocess
import requests as http_requests
from datetime import datetime
from utils.process_utils import (
    find_npm, find_npx, kill_port, wait_for_server, run_command,
    BACKEND_PATH, FRONTEND_PATH, BACKEND_PORT
)
from utils.docker_sandbox import run_command_in_sandbox
from utils.repair_memory import query_repair_solution


class TestingAgent:
    def __init__(self, blueprint, api_contract):
        self.blueprint = blueprint
        self.api_contract = api_contract or {"endpoints": []}
        self.project_name = blueprint.get("project_name", "App")
        self.entities = blueprint.get("entities", [])
        self.backend_path = BACKEND_PATH
        self.frontend_path = FRONTEND_PATH
        self.npm = find_npm()
        self.npx = find_npx()
        self.base_url = f"http://localhost:{BACKEND_PORT}"
        self.report = self._empty_report()

    # ================================================================
    # PUBLIC API
    # ================================================================

    def run(self):
        """Execute all three test phases sequentially. Returns report dict."""
        print(f"\n{'='*60}")
        print(f"[TEST] Testing: {self.project_name}")
        print(f"{'='*60}")

        self.report = self._empty_report()

        # Phase 1 -- Static Analysis
        print("\n[Phase 1] Static Analysis...")
        phase1 = self._phase_static()
        self.report["phases"]["static"] = phase1
        if not phase1["passed"]:
            self.report["status"] = "FAIL"
            self._finalize_report()
            return self.report

        # Phase 2 -- Build
        print("\n[Phase 2] Build & Install Validation...")
        phase2 = self._phase_build()
        self.report["phases"]["build"] = phase2
        if not phase2["passed"]:
            self.report["status"] = "FAIL"
            self._finalize_report()
            return self.report

        # Phase 3 -- Runtime
        print("\n[Phase 3] Runtime Integration Tests...")
        phase3 = self._phase_runtime()
        self.report["phases"]["runtime"] = phase3
        if not phase3["passed"]:
            self.report["status"] = "FAIL"
        else:
            self.report["status"] = "PASS"

        self._finalize_report()
        return self.report

    # ================================================================
    # PHASE 1 -- STATIC ANALYSIS
    # ================================================================

    def _phase_static(self):
        errors = []
        warnings = []

        # 1. Backend files exist and are complete
        for entity in self.entities:
            name = entity["name"]
            lower = name.lower()

            ctrl = os.path.join(self.backend_path, "controllers", f"{lower}Controller.js")
            route = os.path.join(self.backend_path, "routes", f"{lower}Routes.js")

            # Controller checks
            if not os.path.exists(ctrl):
                errors.append({"file": f"controllers/{lower}Controller.js", "issue": "missing",
                               "detail": f"Controller file for {name} does not exist",
                               "agent": "BackendAgent", "entity": name})
            elif os.path.getsize(ctrl) == 0:
                errors.append({"file": f"controllers/{lower}Controller.js", "issue": "empty",
                               "detail": f"Controller file for {name} is 0 bytes",
                               "agent": "BackendAgent", "entity": name})
            else:
                content = self._read_file(ctrl)
                if content and "module.exports" not in content:
                    errors.append({"file": f"controllers/{lower}Controller.js", "issue": "truncated",
                                   "detail": "Missing module.exports -- likely truncated by AI",
                                   "agent": "BackendAgent", "entity": name})
                if content and re.search(r'^\s*import\s+', content, re.MULTILINE):
                    errors.append({"file": f"controllers/{lower}Controller.js", "issue": "esm",
                                   "detail": "Uses ESM import syntax -- backend requires CommonJS",
                                   "agent": "BackendAgent", "entity": name})

            # Route checks
            if not os.path.exists(route):
                errors.append({"file": f"routes/{lower}Routes.js", "issue": "missing",
                               "detail": f"Route file for {name} does not exist",
                               "agent": "BackendAgent", "entity": name})
            elif os.path.getsize(route) == 0:
                errors.append({"file": f"routes/{lower}Routes.js", "issue": "empty",
                               "detail": f"Route file for {name} is 0 bytes",
                               "agent": "BackendAgent", "entity": name})
            else:
                content = self._read_file(route)
                if content and "module.exports" not in content:
                    errors.append({"file": f"routes/{lower}Routes.js", "issue": "truncated",
                                   "detail": "Missing module.exports",
                                   "agent": "BackendAgent", "entity": name})

        # 2. app.js exists and mounts all routes
        app_js = os.path.join(self.backend_path, "app.js")
        if not os.path.exists(app_js):
            for candidate in ["index.js", "server.js", "api.js"]:
                cand_path = os.path.join(self.backend_path, candidate)
                if os.path.exists(cand_path):
                    shutil.copyfile(cand_path, app_js)
                    break

        if not os.path.exists(app_js) or os.path.getsize(app_js) == 0:
            errors.append({"file": "app.js", "issue": "missing_or_empty",
                           "detail": "app.js does not exist or is empty",
                           "agent": "BackendAgent", "entity": None})
        else:
            content = self._read_file(app_js)
            if content:
                for entity in self.entities:
                    lower = entity["name"].lower()
                    if f"/api/{lower}" not in content and f"/{lower}" not in content:
                        warnings.append({"file": "app.js", "issue": "route_not_mounted",
                                         "detail": f"Route for {entity['name']} may not be mounted",
                                         "agent": "BackendAgent", "entity": entity["name"]})

        # 3. Prisma schema exists and has models
        schema_path = os.path.join(self.backend_path, "prisma", "schema.prisma")
        if not os.path.exists(schema_path):
            errors.append({"file": "prisma/schema.prisma", "issue": "missing",
                           "detail": "Prisma schema file does not exist",
                           "agent": "DatabaseAgent", "entity": None})
        else:
            content = self._read_file(schema_path)
            if content:
                for entity in self.entities:
                    if f"model {entity['name']}" not in content:
                        errors.append({"file": "prisma/schema.prisma", "issue": "missing_model",
                                       "detail": f"Model {entity['name']} not found in schema",
                                       "agent": "DatabaseAgent", "entity": entity["name"]})

        # 4. Frontend files -- check for TypeScript hallucination and undefined JSX icons/props
        from agents.frontend_agent import FrontendAgent
        fe_helper = FrontendAgent(self.blueprint, self.api_contract)
        for sub_dir in ["pages", "components"]:
            target_dir = os.path.join(self.frontend_path, "src", sub_dir)
            if os.path.isdir(target_dir):
                for fname in os.listdir(target_dir):
                    if fname.endswith(".jsx"):
                        fpath = os.path.join(target_dir, fname)
                        content = self._read_file(fpath)
                        if not content:
                            continue
                        orig_content = content
                        content = fe_helper._strip_typescript_syntax(content)
                        content = fe_helper._sanitize_lucide_imports(content)
                        if "icon: Icon" in content and re.search(r'\bicon\b(?!\s*:)', content) and "<Icon" not in content:
                            content = content.replace("icon: Icon", "icon")
                        if len(re.findall(r'^\s*export\s+default\b', content, flags=re.MULTILINE)) > 1:
                            if re.search(r'^\s*export\s+default\s+(?:async\s+)?function\b', content, flags=re.MULTILINE):
                                content = re.sub(r'^\s*export\s+default\s+[A-Za-z_$][\w$]*\s*;?\s*$', '', content, flags=re.MULTILINE)
                        if content != orig_content:
                            print(f"   [AUTO-HEAL] Sanitized JSX imports/types/props in src/{sub_dir}/{fname}...")
                            with open(fpath, "w", encoding="utf-8") as fh:
                                fh.write(content)
                        if sub_dir == "pages":
                            if re.search(r'useState<\w', content):
                                errors.append({"file": f"src/pages/{fname}", "issue": "typescript",
                                               "detail": "Contains TypeScript generics (useState<Type>)",
                                               "agent": "FrontendAgent",
                                               "entity": fname.replace("List.jsx", "").replace("Form.jsx", "")})
                            if "export default" not in content and len(content) > 50:
                                errors.append({"file": f"src/pages/{fname}", "issue": "truncated",
                                               "detail": "Missing export default -- likely truncated",
                                               "agent": "FrontendAgent",
                                               "entity": fname.replace("List.jsx", "").replace("Form.jsx", "")})

        # 5. Package.json validity
        for pkg_path, label in [(os.path.join(self.backend_path, "package.json"), "backend"),
                                 (os.path.join(self.frontend_path, "package.json"), "frontend")]:
            if os.path.exists(pkg_path):
                try:
                    with open(pkg_path, "r", encoding="utf-8") as f:
                        json.load(f)
                except Exception as e:
                    errors.append({"file": f"{label}/package.json", "issue": "invalid_json",
                                   "detail": str(e), "agent": "BackendAgent" if label == "backend" else "FrontendAgent",
                                   "entity": None})

        # 6. prismaClient.js
        pc = os.path.join(self.backend_path, "prismaClient.js")
        if not os.path.exists(pc) or os.path.getsize(pc) == 0:
            errors.append({"file": "prismaClient.js", "issue": "missing_or_empty",
                           "detail": "prismaClient.js does not exist or is empty",
                           "agent": "BackendAgent", "entity": None})

        passed = len(errors) == 0
        status = "[OK] Static analysis passed" if passed else f"[FAIL] Static analysis found {len(errors)} error(s)"
        print(f"   {status}")
        for e in errors:
            print(f"      [X] {e['file']}: {e['detail']}")
        for w in warnings:
            print(f"      [WARN] {w['file']}: {w['detail']}")

        return {"passed": passed, "errors": errors, "warnings": warnings}

    # ================================================================
    # PHASE 2 -- BUILD VALIDATION
    # ================================================================

    def _phase_build(self):
        errors = []
        is_windows = (os.name == "nt")

        # 1. Backend npm install (reuse cached Windows/POSIX-native node_modules if valid)
        express_pkg = os.path.join(self.backend_path, "node_modules", "express")
        prisma_pkg = os.path.join(self.backend_path, "node_modules", "@prisma", "client")
        prisma_bin = os.path.join(
            self.backend_path, "node_modules", ".bin",
            "prisma.cmd" if is_windows else "prisma"
        )
        if os.path.exists(express_pkg) and os.path.exists(prisma_pkg) and os.path.exists(prisma_bin):
            print("   [OK] Backend dependencies already installed (cached)")
        else:
            if is_windows:
                print("   [INSTALL] Installing Windows-native backend dependencies...")
                ok, stdout, stderr = run_command(
                    [self.npm, "install", "--no-audit", "--no-fund"],
                    cwd=self.backend_path, timeout=300
                )
                sandbox_res = {
                    "success": ok,
                    "output": ((stdout or "") + "\n" + (stderr or "")).strip(),
                    "sandbox": "host_windows"
                }
            else:
                print("   [SANDBOX] Installing backend dependencies in isolated container...")
                sandbox_res = run_command_in_sandbox(
                    host_dir=self.backend_path,
                    command="npm install --no-audit --no-fund",
                    image="node:18-alpine",
                    timeout=300
                )
            if not sandbox_res["success"]:
                err_detail = sandbox_res["output"][:500]
                past_sol = query_repair_solution(err_detail)
                errors.append({
                    "step": "backend_npm_install",
                    "detail": err_detail,
                    "agent": "BackendAgent",
                    "past_solution": past_sol
                })
                print(f"   [FAIL] Backend npm install failed ({sandbox_res['sandbox']})")
            else:
                print(f"   [OK] Backend dependencies installed via {sandbox_res['sandbox']}")

        # 2. Prisma db push & generate
        if not errors:
            kill_port(BACKEND_PORT)
            if is_windows:
                print("   [DB] Running Prisma generate & db push on Windows host...")
                ok_gen, out_gen, err_gen = run_command(
                    [self.npx, "--yes", "prisma@5", "generate", "--no-hints"],
                    cwd=self.backend_path, timeout=300
                )
                ok_push, out_push, err_push = run_command(
                    [self.npx, "--yes", "prisma@5", "db", "push", "--force-reset", "--accept-data-loss"],
                    cwd=self.backend_path, timeout=300
                )
                prisma_res = {
                    "success": ok_gen and ok_push,
                    "output": ((out_gen or "") + "\n" + (err_gen or "") + "\n" + (out_push or "") + "\n" + (err_push or "")).strip(),
                    "sandbox": "host_windows"
                }
            else:
                print("   [SANDBOX] Running Prisma migrations in isolated container...")
                prisma_res = run_command_in_sandbox(
                    host_dir=self.backend_path,
                    command="npx --yes prisma@5 generate --no-hints && npx --yes prisma@5 db push --force-reset --accept-data-loss",
                    image="node:18-alpine",
                    timeout=300
                )
            if not prisma_res["success"]:
                err_detail = prisma_res["output"][:500]
                past_sol = query_repair_solution(err_detail)
                errors.append({
                    "step": "prisma_db_push",
                    "detail": err_detail,
                    "agent": "DatabaseAgent",
                    "past_solution": past_sol
                })
                print(f"   [FAIL] Prisma db push failed ({prisma_res['sandbox']})")
            else:
                print(f"   [OK] Prisma database synced via {prisma_res['sandbox']}")

        # 3. Frontend npm install (reuse cached Windows/POSIX-native node_modules if valid)
        vite_pkg = os.path.join(self.frontend_path, "node_modules", "vite")
        react_pkg = os.path.join(self.frontend_path, "node_modules", "react")
        vite_bin = os.path.join(
            self.frontend_path, "node_modules", ".bin",
            "vite.cmd" if is_windows else "vite"
        )
        if os.path.exists(vite_pkg) and os.path.exists(react_pkg) and os.path.exists(vite_bin):
            print("   [OK] Frontend dependencies already installed (cached)")
        else:
            if is_windows:
                print("   [INSTALL] Installing Windows-native frontend dependencies...")
                ok, stdout, stderr = run_command(
                    [self.npm, "install", "--no-audit", "--no-fund"],
                    cwd=self.frontend_path, timeout=300
                )
                fe_res = {
                    "success": ok,
                    "output": ((stdout or "") + "\n" + (stderr or "")).strip(),
                    "sandbox": "host_windows"
                }
            else:
                print("   [SANDBOX] Installing frontend dependencies in isolated container...")
                fe_res = run_command_in_sandbox(
                    host_dir=self.frontend_path,
                    command="npm install --no-audit --no-fund",
                    image="node:18-alpine",
                    timeout=300
                )
            if not fe_res["success"]:
                err_detail = fe_res["output"][:500]
                past_sol = query_repair_solution(err_detail)
                errors.append({
                    "step": "frontend_npm_install",
                    "detail": err_detail,
                    "agent": "FrontendAgent",
                    "past_solution": past_sol
                })
                print(f"   [FAIL] Frontend npm install failed ({fe_res['sandbox']})")
            else:
                print(f"   [OK] Frontend dependencies installed via {fe_res['sandbox']}")

        # 4. Frontend build check
        if not any(e["step"] == "frontend_npm_install" for e in errors):
            print("   Building frontend (this validates JSX compilation)...")
            build_cmd = [self.npm, "run", "build"]
            ok, stdout, stderr = run_command(
                build_cmd,
                cwd=self.frontend_path, timeout=300
            )
            if not ok:
                combined = re.sub(r'\x1b\[[0-9;]*m', '', stdout + stderr)
                lines = [l.strip() for l in combined.split("\n") if l.strip()]
                detail = "\n".join(lines[-12:]) if lines else "Frontend build failed"
                for idx, line in enumerate(lines):
                    if any(k in line for k in ["SyntaxError", "Module not found", "Parsing error", "error during build", "Transform failed", "Rollup failed"]):
                        detail = "\n".join(lines[idx:idx + 10])
                        break
                file_match = re.search(r'(src[/\\][A-Za-z0-9_/\\]+\.(?:jsx|js))', detail)
                failed_file = file_match.group(1).replace("\\", "/") if file_match else None
                failed_entity = None
                if failed_file:
                    raw_base = os.path.splitext(os.path.basename(failed_file))[0]
                    failed_entity = re.sub(r'(List|Form)$', '', raw_base)
                past_sol = query_repair_solution(detail)
                errors.append({
                    "step": "frontend_build",
                    "file": failed_file,
                    "entity": failed_entity,
                    "detail": detail[:500],
                    "agent": "FrontendAgent",
                    "past_solution": past_sol
                })
                print(f"   [FAIL] Frontend build failed: {detail.splitlines()[0] if detail else ''}")
            else:
                print("   [OK] Frontend build succeeded")

        passed = len(errors) == 0
        return {"passed": passed, "errors": errors}

    # ================================================================
    # PHASE 3 -- RUNTIME INTEGRATION TESTS
    # ================================================================

    def _phase_runtime(self):
        results = []
        errors = []
        backend_proc = None

        try:
            # Kill any ghost processes
            print("   Clearing ports...")
            kill_port(BACKEND_PORT)
            time.sleep(2)

            # Start backend
            print("   Starting backend server...")
            node_path = shutil.which("node") or "node"
            backend_entry = "app.js"
            for candidate in ["app.js", "index.js", "server.js", "api.js"]:
                if os.path.exists(os.path.join(self.backend_path, candidate)):
                    backend_entry = candidate
                    break
            backend_proc = subprocess.Popen(
                [node_path, backend_entry], cwd=self.backend_path,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=False
            )

            # Wait for backend to be ready
            health_url = f"{self.base_url}/health"
            if not wait_for_server(health_url, timeout=20, interval=2):
                errors.append({"step": "backend_startup", "detail": "Backend did not start within 20s"})
                print("   [FAIL] Backend failed to start")
                return {"passed": False, "errors": errors, "results": [], "total": 0,
                        "passed_count": 0, "failed_count": 0}

            print("   [OK] Backend is running")

            # Sign an ephemeral Admin JWT for automated CRUD verification (no pre-made DB accounts required)
            self._admin_auth_headers = {}
            try:
                jwt_script = (
                    "require('dotenv').config();"
                    "const jwt=require('jsonwebtoken');"
                    "const secret=process.env.JWT_SECRET||'dmac_dev_jwt_secret_change_in_prod';"
                    "console.log(jwt.sign({id:999999,email:'autotest@local',role:'ADMIN',name:'AutoTest Admin',is_verified:true,"
                    "permissions:{can_read:true,can_create:true,can_update:true,can_delete:true,can_manage_users:true}},secret,{expiresIn:'1h'}));"
                )
                tok_res = subprocess.run([node_path, "-e", jwt_script], cwd=self.backend_path, capture_output=True, text=True, timeout=10)
                if tok_res.returncode == 0 and tok_res.stdout.strip():
                    self._admin_auth_headers = {"Authorization": f"Bearer {tok_res.stdout.strip().splitlines()[-1]}"}
                    print("   [OK] Authenticated CRUD test session with ephemeral ADMIN JWT")
            except Exception as auth_err:
                print(f"   [WARN] Could not generate ephemeral admin test JWT: {auth_err}")

            # Run CRUD tests for each entity
            for endpoint in self.api_contract.get("endpoints", []):
                entity_name = endpoint["entity"]
                api_path = endpoint["path"]
                full_url = f"{self.base_url}{api_path}"

                # Find entity fields from blueprint
                entity = next((e for e in self.entities if e["name"] == entity_name), None)
                if not entity:
                    continue

                print(f"\n   Testing {entity_name} ({api_path})...")

                # Generate test payload from field types
                test_data = self._generate_test_payload(entity)

                # TEST 1: GET all (should return array)
                r1 = self._api_test(entity_name, "GET_ALL", "GET", full_url,
                                    expected_status=[200], expect_array=True)
                results.append(r1)

                # TEST 2: CREATE
                r2 = self._api_test(entity_name, "CREATE", "POST", full_url,
                                    json_data=test_data, expected_status=[200, 201])
                results.append(r2)

                created_id = None
                if r2["status"] == "pass" and r2.get("response"):
                    created_id = r2["response"].get("id")

                # TEST 3: GET by ID
                if created_id is not None:
                    r3 = self._api_test(entity_name, "GET_BY_ID", "GET",
                                        f"{full_url}/{created_id}", expected_status=[200])
                    results.append(r3)
                else:
                    results.append({"entity": entity_name, "test": "GET_BY_ID",
                                    "status": "skip", "detail": "No ID from CREATE"})

                # TEST 4: UPDATE
                if created_id is not None:
                    update_data = {}
                    for k, v in test_data.items():
                        if isinstance(v, str) and not v.endswith("Z"):
                            update_data[k] = v + " Updated"
                        else:
                            update_data[k] = v
                    r4 = self._api_test(entity_name, "UPDATE", "PUT",
                                        f"{full_url}/{created_id}",
                                        json_data=update_data, expected_status=[200])
                    results.append(r4)
                else:
                    results.append({"entity": entity_name, "test": "UPDATE",
                                    "status": "skip", "detail": "No ID from CREATE"})

                # TEST 5: GET all (should have at least 1)
                r5 = self._api_test(entity_name, "GET_ALL_AFTER_CREATE", "GET", full_url,
                                    expected_status=[200], expect_array=True, expect_non_empty=True)
                results.append(r5)

                # TEST 6: DELETE
                if created_id is not None:
                    r6 = self._api_test(entity_name, "DELETE", "DELETE",
                                        f"{full_url}/{created_id}", expected_status=[200, 204])
                    results.append(r6)
                else:
                    results.append({"entity": entity_name, "test": "DELETE",
                                    "status": "skip", "detail": "No ID from CREATE"})

                # Print entity summary
                entity_results = [r for r in results if r.get("entity") == entity_name]
                entity_passed = sum(1 for r in entity_results if r["status"] == "pass")
                entity_total = len(entity_results)
                icon = "[OK]" if entity_passed == entity_total else "[WARN]"
                print(f"   {icon} {entity_name}: {entity_passed}/{entity_total} passed")

        except Exception as e:
            errors.append({"step": "runtime_exception", "detail": str(e)})
            print(f"   [FAIL] Runtime exception: {e}")
        finally:
            # Cleanup
            if backend_proc:
                try:
                    backend_proc.terminate()
                    backend_proc.wait(timeout=5)
                except Exception:
                    try:
                        backend_proc.kill()
                    except Exception:
                        pass
            kill_port(BACKEND_PORT)

        total = len(results)
        passed_count = sum(1 for r in results if r["status"] == "pass")
        failed_count = sum(1 for r in results if r["status"] == "fail")
        skipped = sum(1 for r in results if r["status"] == "skip")

        runtime_passed = failed_count == 0 and len(errors) == 0

        print(f"\n   Runtime Results: {passed_count} passed, {failed_count} failed, {skipped} skipped")

        return {
            "passed": runtime_passed,
            "errors": errors,
            "results": results,
            "total": total,
            "passed_count": passed_count,
            "failed_count": failed_count,
            "skipped": skipped
        }

    # ================================================================
    # HELPERS
    # ================================================================

    def _generate_test_payload(self, entity):
        """Generate a test data payload from blueprint field definitions."""
        test_data = {}
        for field in entity.get("fields", []):
            fname = field["name"]
            raw_t = field.get("type", "String")
            ftype = str(getattr(raw_t, "value", raw_t)).replace("FieldType.", "").capitalize()
            if fname == "id":
                continue  # Skip auto-increment ID
            if field.get("primary"):
                continue
            if ftype == "String":
                test_data[fname] = f"Test_{fname}"
            elif ftype == "Int":
                test_data[fname] = 1
            elif ftype == "Float":
                test_data[fname] = 9.99
            elif ftype in ("Boolean", "Bool"):
                test_data[fname] = True
            elif ftype in ("Datetime", "DateTime"):
                test_data[fname] = "2026-01-15T00:00:00.000Z"
            else:
                test_data[fname] = f"test_{fname}"
        return test_data

    def _api_test(self, entity, test_name, method, url,
                  json_data=None, expected_status=None,
                  expect_array=False, expect_non_empty=False):
        """Execute a single HTTP test and return a result dict."""
        headers = getattr(self, "_admin_auth_headers", None) or {}
        try:
            if method == "GET":
                r = http_requests.get(url, headers=headers, timeout=10)
            elif method == "POST":
                r = http_requests.post(url, json=json_data, headers=headers, timeout=10)
            elif method == "PUT":
                r = http_requests.put(url, json=json_data, headers=headers, timeout=10)
            elif method == "DELETE":
                r = http_requests.delete(url, headers=headers, timeout=10)
            else:
                return {"entity": entity, "test": test_name, "status": "fail",
                        "detail": f"Unknown method {method}"}

            status_ok = r.status_code in (expected_status or [200])

            response_data = None
            try:
                response_data = r.json()
            except Exception:
                pass

            # Additional validation
            if status_ok and expect_array and not isinstance(response_data, list):
                return {"entity": entity, "test": test_name, "status": "fail",
                        "response_code": r.status_code,
                        "detail": f"Expected array, got {type(response_data).__name__}",
                        "response": response_data}

            if status_ok and expect_non_empty and isinstance(response_data, list) and len(response_data) == 0:
                return {"entity": entity, "test": test_name, "status": "fail",
                        "response_code": r.status_code,
                        "detail": "Expected non-empty array after create",
                        "response": response_data}

            if status_ok:
                return {"entity": entity, "test": test_name, "status": "pass",
                        "response_code": r.status_code, "response": response_data}
            else:
                detail = f"Expected {expected_status}, got {r.status_code}"
                if response_data and isinstance(response_data, dict):
                    detail += f" -- {response_data.get('error', response_data.get('message', ''))}"
                return {"entity": entity, "test": test_name, "status": "fail",
                        "response_code": r.status_code, "detail": detail,
                        "response": response_data, "agent": "BackendAgent"}

        except Exception as e:
            return {"entity": entity, "test": test_name, "status": "fail",
                    "detail": f"Request error: {e}", "agent": "BackendAgent"}

    def _read_file(self, path):
        """Safely read a file as UTF-8."""
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            return None

    def _empty_report(self):
        return {
            "project_name": self.project_name,
            "timestamp": datetime.now().isoformat(),
            "status": "PENDING",
            "phases": {"static": {}, "build": {}, "runtime": {}},
            "tests_run": [],
            "passed": [],
            "failed": [],
            "warnings": [],
            "critical_errors": [],
            "affected_files": [],
            "affected_agents": [],
            "failed_endpoints": [],
            "repair_recommended": False,
            "summary": ""
        }

    def _finalize_report(self):
        """Flatten phase results into the top-level report."""
        all_errors = []
        all_warnings = []

        for phase_name, phase_data in self.report["phases"].items():
            for e in phase_data.get("errors", []):
                all_errors.append(e)
                agent = e.get("agent")
                entity = e.get("entity")
                if agent and agent not in self.report["affected_agents"]:
                    self.report["affected_agents"].append(agent)
                if e.get("file") and e["file"] not in self.report["affected_files"]:
                    self.report["affected_files"].append(e["file"])
            for w in phase_data.get("warnings", []):
                all_warnings.append(w)

        # Process runtime results
        runtime = self.report["phases"].get("runtime", {})
        for r in runtime.get("results", []):
            self.report["tests_run"].append(f"{r['entity']}.{r['test']}")
            if r["status"] == "pass":
                self.report["passed"].append(f"{r['entity']}.{r['test']}")
            elif r["status"] == "fail":
                self.report["failed"].append(f"{r['entity']}.{r['test']}")
                self.report["failed_endpoints"].append(r.get("entity", "unknown"))
                agent = r.get("agent")
                if agent and agent not in self.report["affected_agents"]:
                    self.report["affected_agents"].append(agent)

        self.report["critical_errors"] = all_errors
        self.report["warnings"] = all_warnings
        self.report["repair_recommended"] = self.report["status"] == "FAIL" and len(self.report["affected_agents"]) > 0

        # Summary
        total = len(self.report["tests_run"])
        passed = len(self.report["passed"])
        failed = len(self.report["failed"])
        self.report["summary"] = (
            f"{self.project_name}: {self.report['status']} -- "
            f"{passed}/{total} tests passed, {failed} failed, "
            f"{len(all_errors)} errors, {len(all_warnings)} warnings"
        )

        # Save report
        os.makedirs("outputs", exist_ok=True)
        with open("outputs/test_report.json", "w", encoding="utf-8") as f:
            json.dump(self.report, f, indent=2, default=str)

        print(f"\n{'='*60}")
        if self.report["status"] == "PASS":
            print(f"[SUCCESS] ALL TESTS PASSED -- {self.project_name}")
        else:
            print(f"[ERROR] TESTS FAILED -- {self.project_name}")
            print(f"   Affected agents: {', '.join(self.report['affected_agents'])}")
        print(f"   {self.report['summary']}")
        print(f"   Report saved: outputs/test_report.json")
        print(f"{'='*60}")

    # ================================================================
    # REPAIR HELPER -- identifies which agent to fix
    # ================================================================

    def get_repair_targets(self):
        """Analyze the report and return a list of (agent, entities) that need repair."""
        targets = {}  # agent_name -> set of entity names

        for phase_data in self.report["phases"].values():
            for e in phase_data.get("errors", []):
                agent = e.get("agent")
                entity = e.get("entity")
                if agent:
                    if agent not in targets:
                        targets[agent] = set()
                    if entity:
                        targets[agent].add(entity)

            for r in phase_data.get("results", []):
                if r.get("status") == "fail":
                    agent = r.get("agent")
                    entity = r.get("entity")
                    if agent:
                        if agent not in targets:
                            targets[agent] = set()
                        if entity:
                            targets[agent].add(entity)

        return {agent: list(entities) for agent, entities in targets.items()}
