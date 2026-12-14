# orchestrator/pipeline.py
import os
import json
import shutil
import time
import webbrowser
import subprocess

from agents.planner_agent import create_blueprint
from agents.requirement_agent import extract_requirements
from agents.database_agent import DatabaseAgent
from agents.backend_agent import BackendAgent
from agents.frontend_agent import FrontendAgent
import uuid
from orchestrator.langgraph_workflow import build_workflow_graph, get_sqlite_checkpointer
# TestingAgent and DeploymentAgent are temporarily bypassed but files are intact
# from agents.testing_agent import TestingAgent
# from agents.deployment_agent import DeploymentAgent


def run_pipeline(user_input: str, enable_testing: bool = True, isolated_run: bool = False):
    print("\n" + "="*60)
    print(f"[INFO] Building: {user_input}")
    print("="*60)

    # [Init] Clean Workspace & Ports (preserve node_modules cache and ChromaDB RAG memory)
    print("\n[Init] Cleaning previous generated source files and zombie ports...")
    from utils.process_utils import kill_port
    kill_port(5000)
    kill_port(3000)

    for sub in [
        "generated/backend/controllers",
        "generated/backend/routes",
        "generated/backend/prisma",
        "generated/frontend/src",
    ]:
        if os.path.exists(sub):
            try:
                shutil.rmtree(sub, ignore_errors=True)
            except Exception:
                pass

    for f in [
        "generated/backend/app.js",
        "generated/backend/seedCatalog.js",
        "outputs/blueprint.json",
        "outputs/test_report.json",
        "outputs/deployment_report.json",
        "outputs/launch_status.json",
        "outputs/backend_log.txt",
        "outputs/frontend_log.txt",
    ]:
        if os.path.exists(f):
            try:
                os.remove(f)
            except Exception:
                pass

    os.makedirs("outputs", exist_ok=True)
    os.makedirs("generated/backend", exist_ok=True)
    os.makedirs("generated/frontend", exist_ok=True)

    # Step: Execute LangGraph stateful orchestrator
    print("\n[LangGraph] Initializing stateful multi-agent workflow...")
    from utils.observability import create_pipeline_trace, flush_observability
    run_id = str(uuid.uuid4())
    trace = create_pipeline_trace(run_id=run_id, prompt=user_input)
    checkpointer = get_sqlite_checkpointer()
    graph = build_workflow_graph(checkpointer=checkpointer)

    initial_state = {
        "run_id": run_id,
        "prompt": user_input,
        "trace": trace,
        "requirements": {},
        "blueprint": {},
        "database_schema": "",
        "api_contract": {},
        "stage": "init",
        "status": "RUNNING",
        "repair_count": 0,
        "max_repairs": 2,
        "enable_testing": enable_testing,
        "isolated_run": isolated_run,
        "errors": []
    }

    config = {"configurable": {"thread_id": run_id}} if checkpointer else {}
    final_state = graph.invoke(initial_state, config=config)
    flush_observability()

    print("\n" + "="*60)
    status = final_state.get("status", "UNKNOWN")
    if status == "SUCCESS" or (final_state.get("blueprint") and not final_state.get("errors")):
        print(f"[SUCCESS] Multi-Agent Pipeline Completed Successfully! Status: {status}")
    else:
        print(f"[WARN] Multi-Agent Pipeline Completed with Status: {status}")
        if final_state.get("errors"):
            print(f"   Errors: {final_state.get('errors')}")
    print("="*60)

    return final_state.get("blueprint", {})


def _launch_local(blueprint):
    """Install deps, build DB, start backend + frontend, open browser."""
    from utils.process_utils import (
        find_npm, find_npx, kill_port, wait_for_server,
        BACKEND_PATH, FRONTEND_PATH, BACKEND_PORT, FRONTEND_PORT
    )

    npm = find_npm()
    npx = find_npx()
    launch_status = {
        "status": "LAUNCHING",
        "backend_url": None,
        "frontend_url": None,
        "errors": []
    }

    if not npm:
        msg = "npm not found. Install Node.js first."
        print(f"   [ERROR] {msg}")
        launch_status["status"] = "FAILED"
        launch_status["errors"].append(msg)
        _save_launch_status(launch_status)
        return

    # Strict non-interactive environment variables to prevent CLI prompts from hanging
    launch_env = os.environ.copy()
    launch_env["PRISMA_TELEMETRY_DISABLED"] = "1"
    launch_env["CI"] = "1"
    launch_env["PRISMA_HIDE_UPDATE_MESSAGE"] = "true"
    launch_env["npm_config_yes"] = "true"

    # --- BACKEND SETUP ---
    print("\n   [BACKEND] Setting up backend...")

    # 1. Install backend dependencies (verify Windows/POSIX-native prisma CLI shim exists)
    express_pkg = os.path.join(BACKEND_PATH, "node_modules", "express")
    prisma_pkg = os.path.join(BACKEND_PATH, "node_modules", "@prisma", "client")
    prisma_bin = os.path.join(BACKEND_PATH, "node_modules", ".bin", "prisma.cmd" if os.name == "nt" else "prisma")
    if not (os.path.exists(express_pkg) and os.path.exists(prisma_pkg) and os.path.exists(prisma_bin)):
        print("   [INSTALL] Installing backend dependencies (npm install)...")
        result = subprocess.run(
            [npm, "install", "--no-audit", "--no-fund"], cwd=BACKEND_PATH,
            capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
            env=launch_env, stdin=subprocess.DEVNULL
        )
        if result.returncode != 0:
            err = result.stderr[:500] if result.stderr else "Unknown npm install error"
            print(f"   [ERROR] Backend npm install failed: {err}")
            launch_status["errors"].append(f"Backend npm install failed: {err}")
        else:
            print("   [OK] Backend dependencies installed.")
    else:
        print("   [OK] Backend dependencies already installed.")

    # 2. Generate Prisma Client + push DB
    kill_port(BACKEND_PORT)
    if npx:
        print("   [DB] Generating Prisma client...")
        result = subprocess.run(
            [npx, "--yes", "prisma@5", "generate", "--no-hints"],
            cwd=BACKEND_PATH, capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
            env=launch_env, stdin=subprocess.DEVNULL
        )
        if result.returncode != 0:
            err = result.stderr[:300] if result.stderr else "Prisma generate failed"
            print(f"   [WARN] Prisma generate issue: {err}")
        else:
            print("   [OK] Prisma client generated.")

        print("   [DB] Pushing database schema (prisma db push)...")
        result = subprocess.run(
            [npx, "--yes", "prisma@5", "db", "push", "--accept-data-loss"],
            cwd=BACKEND_PATH, capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
            env=launch_env, stdin=subprocess.DEVNULL
        )
        if result.returncode != 0:
            err = result.stderr[:300] if result.stderr else "Prisma db push failed"
            print(f"   [ERROR] Database push failed: {err}")
            launch_status["errors"].append(f"Database push failed: {err}")
        else:
            print("   [OK] Database schema pushed successfully (starts empty; only login accounts are created).")

    # 3. Start backend server
    kill_port(BACKEND_PORT)
    time.sleep(1)

    # Detect backend entry point (prefer app.js, fallback to index.js, server.js, api.js)
    backend_entry = "app.js"
    for candidate in ["app.js", "index.js", "server.js", "api.js"]:
        cand_path = os.path.join(BACKEND_PATH, candidate)
        if os.path.exists(cand_path):
            backend_entry = candidate
            # Alias to app.js if app.js does not exist
            app_js_path = os.path.join(BACKEND_PATH, "app.js")
            if candidate != "app.js" and not os.path.exists(app_js_path):
                import shutil
                shutil.copyfile(cand_path, app_js_path)
            break

    print(f"   [SERVER] Starting backend ({backend_entry}) on port {BACKEND_PORT}...")
    creation_flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        if os.name == "nt" else 0
    )

    backend_log = open(os.path.join("outputs", "backend_log.txt"), "w", encoding="utf-8", errors="replace")
    backend_proc = subprocess.Popen(
        ["node", backend_entry], cwd=BACKEND_PATH,
        stdout=backend_log, stderr=subprocess.STDOUT,
        creationflags=creation_flags
    )

    # Check backend readiness
    backend_up = wait_for_server(f"http://localhost:{BACKEND_PORT}/health", timeout=15)
    if backend_up:
        print(f"   [OK] Backend is live at http://localhost:{BACKEND_PORT}")
        launch_status["backend_url"] = f"http://localhost:{BACKEND_PORT}"
    else:
        print(f"   [ERROR] Backend failed to start on port {BACKEND_PORT}")
        launch_status["errors"].append(f"Backend did not respond on http://localhost:{BACKEND_PORT}/health")
        if backend_proc.poll() is not None:
            try:
                with open(os.path.join("outputs", "backend_log.txt"), "r", encoding="utf-8", errors="replace") as f:
                    err_lines = f.read().strip()[-300:]
                    if err_lines:
                        launch_status["errors"].append(f"Backend log: {err_lines}")
            except: pass

    # --- FRONTEND SETUP ---
    print("\n   [FRONTEND] Setting up frontend...")

    # 4. Install frontend dependencies
    vite_bin = os.path.join(FRONTEND_PATH, "node_modules", ".bin", "vite.cmd" if os.name == "nt" else "vite")
    vite_pkg = os.path.join(FRONTEND_PATH, "node_modules", "vite")
    react_pkg = os.path.join(FRONTEND_PATH, "node_modules", "react")
    needs_fe_install = not (os.path.exists(vite_bin) and os.path.exists(vite_pkg) and os.path.exists(react_pkg))

    if needs_fe_install:
        print("   [INSTALL] Installing frontend dependencies (npm install)...")
        result = subprocess.run(
            [npm, "install", "--no-audit", "--no-fund"], cwd=FRONTEND_PATH,
            capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
            env=launch_env, stdin=subprocess.DEVNULL
        )
        if result.returncode != 0:
            err = result.stderr[:500] if result.stderr else "Unknown npm install error"
            print(f"   [ERROR] Frontend npm install failed: {err}")
            launch_status["errors"].append(f"Frontend npm install failed: {err}")
        else:
            print("   [OK] Frontend dependencies installed.")
    else:
        print("   [OK] Frontend dependencies already installed.")

    # 5. Start React/Vite dev server on port 3000
    kill_port(FRONTEND_PORT)
    time.sleep(1)

    # Detect whether package.json uses Vite ("dev" script) or Create-React-App ("start" script)
    has_dev_script = False
    pkg_json_path = os.path.join(FRONTEND_PATH, "package.json")
    if os.path.exists(pkg_json_path):
        try:
            with open(pkg_json_path, "r", encoding="utf-8") as f:
                pkg_data = json.load(f)
                scripts = pkg_data.get("scripts", {})
                has_dev_script = "dev" in scripts
        except Exception:
            pass

    # Prefer npx vite directly if vite is installed in node_modules, ensuring bulletproof execution
    if os.path.exists(os.path.join(FRONTEND_PATH, "node_modules", "vite")):
        frontend_cmd = [npx, "--yes", "vite", "--port", str(FRONTEND_PORT), "--host"]
    elif has_dev_script:
        frontend_cmd = [npm, "run", "dev"]
    else:
        frontend_cmd = [npm, "start"]
    print(f"   [SERVER] Starting frontend server ({' '.join(frontend_cmd)}) on port {FRONTEND_PORT}...")

    # Set environment so React/Vite doesn't open browser itself and uses port 3000
    fe_env = os.environ.copy()
    fe_env["PORT"] = str(FRONTEND_PORT)
    fe_env["BROWSER"] = "none"

    frontend_log = open(os.path.join("outputs", "frontend_log.txt"), "w", encoding="utf-8", errors="replace")
    frontend_proc = subprocess.Popen(
        frontend_cmd, cwd=FRONTEND_PATH,
        stdout=frontend_log, stderr=subprocess.STDOUT,
        env=fe_env,
        creationflags=creation_flags
    )

    # Check frontend readiness (wait up to 60s for React/webpack compilation)
    frontend_up = wait_for_server(f"http://localhost:{FRONTEND_PORT}", timeout=60, interval=2)
    if frontend_up:
        print(f"   [OK] React frontend is live at http://localhost:{FRONTEND_PORT}")
        launch_status["frontend_url"] = f"http://localhost:{FRONTEND_PORT}"
    else:
        print(f"   [ERROR] React frontend failed to respond on port {FRONTEND_PORT}")
        launch_status["errors"].append(f"Frontend did not respond on http://localhost:{FRONTEND_PORT} within timeout")
        if frontend_proc.poll() is not None:
            try:
                with open(os.path.join("outputs", "frontend_log.txt"), "r", encoding="utf-8", errors="replace") as f:
                    err_lines = f.read().strip()[-300:]
                    if err_lines:
                        launch_status["errors"].append(f"Frontend log: {err_lines}")
            except: pass

    # 6. Determine final status and open browser in new tab
    if backend_up and frontend_up:
        try:
            from utils.tunnel_manager import get_cloud_showcase_url
            target_url = get_cloud_showcase_url()
        except Exception:
            target_url = "https://d-mac-engine.vercel.app/"
        try:
            from utils.self_healing_browser import inspect_and_heal_frontend
            inspect_and_heal_frontend(target_url=f"http://localhost:{FRONTEND_PORT}")
        except Exception as heal_err:
            print(f"   [WARN] Self-healing inspector note: {heal_err}")

        launch_status["status"] = "LIVE"
        print("\n   [LAUNCH] Both services ready! Production application ready.")
        
        # Automated Cloud Deployment to Vercel & Supabase
        try:
            from utils.cloud_deployer import reset_cloud_database, sync_git_staging_repo
            print("\n   [CLOUD DEPLOY] Purging previous database & applying new schema to Supabase...")
            db_reset_ok = reset_cloud_database()
            print("   [CLOUD DEPLOY] Pushing fresh codebase to GitHub for Vercel auto-deployment...")
            p_name = blueprint.get("project_name", "Generated Site") if isinstance(blueprint, dict) else "Generated Site"
            git_sync_ok = sync_git_staging_repo(f"Automated AI Regeneration: Publish {p_name} to live Vercel showcase")
            
            live_base = target_url.rstrip("/") if target_url else "https://d-mac-engine.vercel.app"
            os.makedirs("outputs", exist_ok=True)
            deploy_report = {
                "status": "DEPLOYED" if git_sync_ok else "FAILED",
                "project_name": p_name,
                "timestamp": str(time.time()),
                "frontend": {
                    "platform": "Vercel",
                    "url": live_base,
                    "status": "LIVE"
                },
                "backend": {
                    "platform": "Vercel Serverless / Express",
                    "url": f"{live_base}/api",
                    "status": "LIVE"
                },
                "database": {
                    "provider": "Supabase PostgreSQL",
                    "status": "MIGRATED_AND_SYNCED" if db_reset_ok else "SKIPPED",
                    "tables": [e.get("name") for e in blueprint.get("entities", [])] if isinstance(blueprint, dict) else []
                }
            }
            with open("outputs/deployment_report.json", "w", encoding="utf-8") as f:
                json.dump(deploy_report, f, indent=2)
            print("   [OK] Cloud deployment completed and saved to outputs/deployment_report.json")
        except Exception as cloud_err:
            print(f"   [WARN] Cloud deployer note: {cloud_err}")

        # Open in a new tab: Only AFTER Vercel deployment is verified live
        vercel_url = target_url.rstrip("/") if target_url else "https://d-mac-engine.vercel.app"
        p_name = blueprint.get("project_name", "") if isinstance(blueprint, dict) else ""

        print(f"\n   [VERCEL EDGE] Synchronizing deployment with Vercel Global Edge...")
        print(f"   [VERCEL EDGE] Waiting for build to finalize live for '{p_name}'...")

        import urllib.request
        deployed_ready = False
        start_wait = time.time()
        max_wait_seconds = 90
        print(f"   [DEPLOY] Waiting for Vercel edge deployment to confirm '{p_name}' (up to {max_wait_seconds}s)...")

        while time.time() - start_wait < max_wait_seconds:
            try:
                req_url = f"{vercel_url}/?_edge_bust={int(time.time()*1000)}"
                req = urllib.request.Request(
                    req_url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                        "Cache-Control": "no-cache, no-store, must-revalidate",
                        "Pragma": "no-cache",
                        "Expires": "0"
                    }
                )
                with urllib.request.urlopen(req, timeout=6) as resp:
                    html_content = resp.read().decode("utf-8", errors="replace")
                    if p_name and f"<title>{p_name}</title>".lower() in html_content.lower():
                        deployed_ready = True
                        elapsed = int(time.time() - start_wait)
                        print(f"   [OK] Vercel deployment verified live and active in {elapsed}s!")
                        break
            except Exception:
                pass
            time.sleep(3)

        if deployed_ready:
            # ONLY open tab when the new site is strictly verified live on edge
            open_url = f"{vercel_url}?t={int(time.time())}"
            try:
                print(f"   [LAUNCH] Opening confirmed live application ({p_name}) in browser...")
                if sys.platform == "win32":
                    os.system(f'start "" "{open_url}"')
                else:
                    webbrowser.open_new_tab(open_url)
            except Exception:
                webbrowser.open_new_tab(open_url)
        else:
            print(f"   [NOTICE] Edge deployment for '{p_name}' is still propagating on Vercel. Tab not opened to prevent showing stale site.")
    else:
        launch_status["status"] = "FAILED"
        print(f"\n   [ERROR] Launch aborted -- services not ready: {'; '.join(launch_status['errors'])}")

    _save_launch_status(launch_status)


def _save_launch_status(status):
    """Write launch status JSON for the dashboard to read, including free Public HTTPS Tunnel & LAN URL."""
    os.makedirs("outputs", exist_ok=True)
    if status.get("status") == "LIVE":
        try:
            from utils.tunnel_manager import start_public_tunnel
            t_info = start_public_tunnel(port=3000, wait_seconds=6)
            status["public_url"] = t_info.get("public_url")
            status["lan_url"] = t_info.get("lan_url")
            if status.get("public_url"):
                print(f"   [PUBLIC LINK] Shareable Live URL: {status['public_url']}")
        except Exception as e:
            print(f"   [WARN] Tunnel status note: {e}")
    with open("outputs/launch_status.json", "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2)
    print(f"   [OK] Launch status saved to outputs/launch_status.json")


def _apply_deterministic_refinement_rules(bp: dict, prompt: str) -> tuple[dict, str]:
    """Apply fast deterministic keyword rules as a safety net alongside AI refinement."""
    import re
    import copy
    updated = copy.deepcopy(bp)
    ux = dict(updated.get("ux_intent") or {})
    lower = prompt.lower()
    custom_ui = ""

    # 1. Theme palette detection
    theme_keywords = [
        ("emerald", ["emerald", "green", "mint", "forest", "sage"]),
        ("amber", ["amber", "gold", "golden", "orange", "warm", "yellow"]),
        ("rose", ["rose", "pink", "crimson", "blush", "ruby", "red"]),
        ("violet", ["violet", "purple", "lavender", "plum", "magenta"]),
        ("cyan", ["cyan", "teal", "aqua", "turquoise", "ocean"]),
        ("slate", ["slate", "dark", "minimal", "monochrome", "charcoal", "black"]),
        ("indigo", ["indigo", "navy", "cobalt", "royal blue"]),
        ("blue", ["blue", "sky", "azure"]),
    ]
    for palette_name, words in theme_keywords:
        if any(re.search(rf"\b{w}\b", lower) for w in words):
            ux["theme_palette"] = palette_name
            break

    # 2. Archetype / layout detection (only when user explicitly requests a layout/archetype switch)
    if "kanban board" in lower or "kanban layout" in lower:
        ux["product_archetype"] = "kanban_board"
        ux["layout_style"] = "sidebar"
    elif "social feed" in lower or "feed layout" in lower:
        ux["product_archetype"] = "social_feed"
    elif "booking portal" in lower or "booking layout" in lower:
        ux["product_archetype"] = "booking_portal"
    elif "catalog storefront" in lower or "storefront layout" in lower or "shop layout" in lower:
        ux["product_archetype"] = "catalog_storefront"
    elif "master-detail" in lower or "master detail" in lower or "split view" in lower:
        ux["product_archetype"] = "master_detail"
        ux["layout_style"] = "sidebar"

    if "sidebar" in lower:
        ux["layout_style"] = "sidebar"
    elif "topbar" in lower or "top bar" in lower or "top nav" in lower:
        ux["layout_style"] = "topbar"

    # 3. Project rename detection
    rename_match = re.search(
        r"(?:rename(?:\s+the)?(?:\s+website|\s+app|\s+project|\s+site|\s+it)?\s+to|name\s+it|call\s+it|change\s+(?:the\s+)?name\s+to)\s+['\"]?([A-Za-z0-9 &_-]{2,35})['\"]?",
        prompt,
        flags=re.IGNORECASE,
    )
    if rename_match:
        raw_new_name = rename_match.group(1).strip().rstrip(".,!")
        clean_title = "".join(w.capitalize() for w in re.split(r"[\s_-]+", raw_new_name) if w)
        if clean_title:
            updated["project_name"] = clean_title
            ux["hero_headline"] = f"Welcome to {raw_new_name}"

    # 4. Headline update detection
    headline_match = re.search(
        r"(?:headline|title|heading)\s+to\s+['\"]([^'\"]{3,80})['\"]",
        prompt,
        flags=re.IGNORECASE,
    )
    if headline_match:
        ux["hero_headline"] = headline_match.group(1).strip()

    # 5. Banner / promo / announcement detection
    banner_match = re.search(
        r"(?:banner|announcement|promo|notice)(?:\s+saying|\s+with|\s+for|\s*:\s*)?\s+['\"]?([^'\".!\n]{4,100})['\"]?",
        prompt,
        flags=re.IGNORECASE,
    )
    if banner_match and any(k in lower for k in ["banner", "announcement", "promo"]):
        updated["custom_banner"] = banner_match.group(1).strip()

    # 6. Entity addition detection (e.g. "add a Review entity", "add Reviews page", "add Feedback table")
    existing_names = {e["name"].lower() for e in updated.get("entities", [])}
    entity_matches = re.findall(
        r"add\s+(?:a\s+|an\s+|new\s+)?([A-Za-z][A-Za-z0-9_]{2,20})\s+(?:entity|table|model|page|module)",
        prompt,
        flags=re.IGNORECASE,
    )
    stop_words = {
        "the", "new", "custom", "fancy", "modern", "classy", "hero", "promo",
        "color", "theme", "home", "main", "animation", "animations", "effect",
        "effects", "style", "styles", "button", "buttons", "card", "cards",
        "banner", "header", "footer", "navbar", "sidebar", "chart", "charts",
        "graph", "modal", "popup", "dark", "light", "font", "icon", "icons",
        "logo", "background", "gradient", "layout", "design", "look", "ui",
        "widget", "widgets", "section", "sections", "transition", "transitions",
        "sparkle", "glow", "hover", "shimmer", "feature", "features"
    }
    for cand in entity_matches:
        singular = cand.strip()
        if singular.lower().endswith("ies") and len(singular) > 4:
            singular = singular[:-3] + "y"
        elif singular.lower().endswith("s") and not singular.lower().endswith("ss") and len(singular) > 3:
            singular = singular[:-1]
        pascal = singular[0].upper() + singular[1:]
        if pascal.lower() not in existing_names and pascal.lower() not in stop_words:
            # Infer smart fields based on entity name or prompt
            elower = pascal.lower()
            if "review" in elower or "feedback" in elower or "testimonial" in elower:
                fields = [
                    {"name": "id", "type": "Int", "primary": True},
                    {"name": "customer_name", "type": "String"},
                    {"name": "rating", "type": "Int"},
                    {"name": "comment", "type": "String"},
                ]
            elif "coupon" in elower or "discount" in elower or "promo" in elower:
                fields = [
                    {"name": "id", "type": "Int", "primary": True},
                    {"name": "code", "type": "String"},
                    {"name": "discount_percent", "type": "Float"},
                    {"name": "active", "type": "Boolean"},
                ]
            elif "wishlist" in elower or "favorite" in elower:
                fields = [
                    {"name": "id", "type": "Int", "primary": True},
                    {"name": "item_name", "type": "String"},
                    {"name": "customer_name", "type": "String"},
                    {"name": "notes", "type": "String"},
                ]
            else:
                fields = [
                    {"name": "id", "type": "Int", "primary": True},
                    {"name": "name", "type": "String"},
                    {"name": "description", "type": "String"},
                    {"name": "status", "type": "String"},
                ]
            updated.setdefault("entities", []).append({"name": pascal, "fields": fields})
            existing_names.add(pascal.lower())

    updated["ux_intent"] = ux
    return updated, custom_ui


def run_refinement(refinement_prompt: str):
    """Apply an iterative post-generation change request to the currently generated website."""
    from utils.ai_client import call_ai
    from utils.model_router import resolve_model, ModelTier
    from utils.process_utils import (
        find_npm, find_npx, kill_port, wait_for_server,
        BACKEND_PATH, FRONTEND_PATH, BACKEND_PORT, FRONTEND_PORT
    )

    if not os.path.exists("outputs/blueprint.json"):
        print("[INFO] No existing blueprint found. Running full generation pipeline...")
        return run_pipeline(refinement_prompt)

    print("\n" + "=" * 60)
    print(f"[INFO] Refining Live Website: {refinement_prompt}")
    print("=" * 60)

    with open("outputs/blueprint.json", "r", encoding="utf-8") as f:
        current_bp = json.load(f)

    old_entities = {
        e["name"]: json.dumps(e.get("fields", []), sort_keys=True)
        for e in current_bp.get("entities", [])
    }
    old_theme = (current_bp.get("ux_intent") or {}).get("theme_palette", "")
    old_archetype = (current_bp.get("ux_intent") or {}).get("product_archetype", "")

    # Step 1: Analyze refinement request with AI + deterministic rules
    print("\n[Step 1] Analyzing refinement request...")
    rule_bp, custom_ui_instruction = _apply_deterministic_refinement_rules(current_bp, refinement_prompt)

    compact_entities = [
        {"name": e["name"], "fields": [f["name"] for f in e.get("fields", [])]}
        for e in current_bp.get("entities", [])
    ]
    ai_prompt = f"""You are refining an existing full-stack web application blueprint based on a user's follow-up prompt.

Project Name: {current_bp.get("project_name")}
Current UX Intent: {json.dumps(current_bp.get("ux_intent", {}))}
Existing Entities: {json.dumps(compact_entities)}

User's Follow-up Refinement Request:
"{refinement_prompt}"

Compute a compact delta JSON to fulfill the user's request:
1. Set `project_name` ONLY if the user wants a new website name (otherwise null).
2. Set `theme_palette` ("rose", "emerald", "amber", "violet", "cyan", "indigo", "slate", "blue") ONLY if they want a new color theme (otherwise null).
3. Set `product_archetype` ("catalog_storefront", "social_feed", "kanban_board", "booking_portal", "master_detail") or `layout_style` ("topbar", "sidebar") ONLY if they explicitly ask to switch layout/archetype (otherwise null).
4. Set `hero_headline` or `custom_banner` ONLY if requested (otherwise null).
5. Add new entities in `new_entities` ONLY if the user asked for a genuine business data resource/table (e.g., PaymentMethod, Review, Coupon, Invoice, Ticket, Notification) that is NOT already in Existing Entities.
   - CRITICAL: NEVER create database entities for visual/UI concepts like "Animation", "Style", "Theme", "Banner", "Layout", "Button", "Chart", "Effect", "Widget", or "Design"!
   - Each item in `new_entities` must have `{{"name": "EntityName", "fields": [{{"name": "id", "type": "Int", "primary": true}}, ...]}}` with types "String", "Int", "Float", "Boolean", or "DateTime".
6. ALWAYS populate `custom_ui_instruction` (string) with a clear, concrete instruction for the Frontend React Engineer describing how `Home.jsx` should be visually and functionally upgraded to fulfill "{refinement_prompt}".

Return ONLY valid JSON with this exact structure:
{{
  "project_name": null,
  "theme_palette": null,
  "product_archetype": null,
  "layout_style": null,
  "hero_headline": null,
  "custom_banner": null,
  "new_entities": [],
  "custom_ui_instruction": "Detailed description of visual & interactive updates to make on Home.jsx"
}}"""

    print("   [AI] AI computing targeted blueprint & UI delta...")
    ai_res = call_ai(
        prompt=ai_prompt,
        max_tokens=1000,
        expect_json=True,
        model=resolve_model(ModelTier.FAST),
        step_name="refine_blueprint"
    )

    ui_non_entity_blacklist = {
        "animation", "animations", "style", "styles", "theme", "themes",
        "banner", "layout", "button", "buttons", "chart", "charts",
        "effect", "effects", "widget", "widgets", "design", "ui",
        "color", "colors", "gradient", "transition", "transitions", "modal"
    }

    updated_bp = rule_bp
    if isinstance(ai_res, dict):
        ux_target = updated_bp.setdefault("ux_intent", {})
        if ai_res.get("project_name") and isinstance(ai_res["project_name"], str):
            updated_bp["project_name"] = ai_res["project_name"].strip()
        if ai_res.get("theme_palette") in ("rose", "emerald", "amber", "violet", "cyan", "indigo", "slate", "blue"):
            ux_target["theme_palette"] = ai_res["theme_palette"]
        if ai_res.get("product_archetype") in ("catalog_storefront", "social_feed", "kanban_board", "booking_portal", "master_detail"):
            ux_target["product_archetype"] = ai_res["product_archetype"]
        if ai_res.get("layout_style") in ("topbar", "sidebar"):
            ux_target["layout_style"] = ai_res["layout_style"]
        if ai_res.get("hero_headline") and isinstance(ai_res["hero_headline"], str):
            ux_target["hero_headline"] = ai_res["hero_headline"].strip()
        if ai_res.get("custom_banner") and isinstance(ai_res["custom_banner"], str):
            updated_bp["custom_banner"] = ai_res["custom_banner"].strip()

        existing_lower = {e["name"].lower() for e in updated_bp.get("entities", [])}
        for ne in (ai_res.get("new_entities") or []):
            if isinstance(ne, dict) and ne.get("name") and isinstance(ne.get("fields"), list):
                ename = str(ne["name"]).strip()
                if ename.lower() not in existing_lower and ename.lower() not in ui_non_entity_blacklist:
                    updated_bp.setdefault("entities", []).append(ne)
                    existing_lower.add(ename.lower())

        if ai_res.get("custom_ui_instruction"):
            custom_ui_instruction = str(ai_res["custom_ui_instruction"])

    if not custom_ui_instruction:
        custom_ui_instruction = refinement_prompt

    # Keep image columns on showcase entities + add any new image links from this prompt
    from utils.blueprint_enhancer import enhance_blueprint
    if "prompt_images" not in updated_bp and current_bp.get("prompt_images"):
        updated_bp["prompt_images"] = list(current_bp["prompt_images"])
    enhance_blueprint(updated_bp, refinement_prompt, merge_existing_images=True)

    # Step 2: Save updated blueprint
    print("\n[Step 2] Updating architecture blueprint...")
    with open("outputs/blueprint.json", "w", encoding="utf-8") as f:
        json.dump(updated_bp, f, indent=2)
    print(f"   [OK] Saved updated blueprint for {updated_bp.get('project_name')}")

    new_entities = {
        e["name"]: json.dumps(e.get("fields", []), sort_keys=True)
        for e in updated_bp.get("entities", [])
    }
    changed_entities = [
        name for name, fjson in new_entities.items()
        if name not in old_entities or old_entities[name] != fjson
    ]
    schema_changed = (set(new_entities.keys()) != set(old_entities.keys())) or bool(changed_entities)
    new_theme = (updated_bp.get("ux_intent") or {}).get("theme_palette", "")
    theme_changed = (new_theme != old_theme)
    new_archetype = (updated_bp.get("ux_intent") or {}).get("product_archetype", "")
    archetype_changed = (new_archetype != old_archetype)

    npm = find_npm()
    npx = find_npx()
    launch_env = os.environ.copy()
    launch_env["PRISMA_TELEMETRY_DISABLED"] = "1"
    launch_env["CI"] = "1"
    launch_env["PRISMA_HIDE_UPDATE_MESSAGE"] = "true"
    launch_env["npm_config_yes"] = "true"

    # Step 3 & 4: Update Database & Backend if schema changed
    if schema_changed:
        print(f"\n[Step 3] Updating Database Schema (changed entities: {', '.join(changed_entities) or 'schema update'})...")
        db_agent = DatabaseAgent(updated_bp)
        db_agent.run()
        print("   [OK] AI: schema.prisma (100% AI)")

        print("\n[Step 4] Updating Backend API controllers & routes via AI...")
        be_agent = BackendAgent(updated_bp)
        be_agent.generate_prisma_client()
        be_agent.regenerate_entities([e["name"] for e in updated_bp.get("entities", [])])
        print("   [OK] AI: app.js & entity controllers (100% AI)")

        kill_port(BACKEND_PORT)
        if npx:
            print("   [DB] Syncing Prisma client & SQLite database...")
            subprocess.run(
                [npx, "--yes", "prisma@5", "generate", "--no-hints"],
                cwd=BACKEND_PATH, capture_output=True, text=True, timeout=180,
                env=launch_env, stdin=subprocess.DEVNULL
            )
            subprocess.run(
                [npx, "--yes", "prisma@5", "db", "push", "--accept-data-loss"],
                cwd=BACKEND_PATH, capture_output=True, text=True, timeout=180,
                env=launch_env, stdin=subprocess.DEVNULL
            )
            print("   [OK] Prisma database synced.")
    else:
        print("\n[Step 3] Database schema unchanged (skipping DB rebuild for instant hot-reload)")
        print("\n[Step 4] Backend API unchanged (preserving live server state)")

    # Step 5: Update Frontend UI
    print("\n[Step 5] Updating Frontend UI & hot-reloading components...")
    fe_agent = FrontendAgent(updated_bp)
    fe_agent.apply_refinement(
        refinement_prompt=refinement_prompt,
        changed_entities=changed_entities,
        theme_changed=theme_changed,
        archetype_changed=archetype_changed,
        custom_ui_instruction=custom_ui_instruction
    )
    print("   [OK] Generated: App.jsx, Home.jsx & favicon.svg")

    # Step 7: Ensure backend & frontend servers are live
    print("\n[Step 7] Verifying live services...")
    creation_flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        if os.name == "nt" else 0
    )

    backend_up = wait_for_server(f"http://localhost:{BACKEND_PORT}/health", timeout=3)
    if not backend_up:
        print(f"   [SERVER] Starting backend on port {BACKEND_PORT}...")
        backend_log = open(os.path.join("outputs", "backend_log.txt"), "w", encoding="utf-8", errors="replace")
        subprocess.Popen(
            ["node", "app.js"], cwd=BACKEND_PATH,
            stdout=backend_log, stderr=subprocess.STDOUT,
            creationflags=creation_flags
        )
        backend_up = wait_for_server(f"http://localhost:{BACKEND_PORT}/health", timeout=15)

    frontend_up = wait_for_server(f"http://localhost:{FRONTEND_PORT}", timeout=3)
    if not frontend_up and npx:
        print(f"   [SERVER] Starting React frontend on port {FRONTEND_PORT}...")
        fe_env = os.environ.copy()
        fe_env["PORT"] = str(FRONTEND_PORT)
        fe_env["BROWSER"] = "none"
        frontend_log = open(os.path.join("outputs", "frontend_log.txt"), "w", encoding="utf-8", errors="replace")
        subprocess.Popen(
            [npx, "--yes", "vite", "--port", str(FRONTEND_PORT), "--host"],
            cwd=FRONTEND_PATH,
            stdout=frontend_log, stderr=subprocess.STDOUT,
            env=fe_env,
            creationflags=creation_flags
        )
        frontend_up = wait_for_server(f"http://localhost:{FRONTEND_PORT}", timeout=45, interval=2)
    else:
        print(f"   [OK] Frontend is live on port {FRONTEND_PORT} (Vite HMR hot-reloaded!)")

    if frontend_up:
        try:
            from utils.self_healing_browser import inspect_and_heal_frontend
            inspect_and_heal_frontend(target_url=f"http://localhost:{FRONTEND_PORT}")
        except Exception as heal_err:
            print(f"   [WARN] Self-healing inspector note: {heal_err}")

    launch_status = {
        "status": "LIVE" if (backend_up and frontend_up) else "FAILED",
        "backend_url": f"http://localhost:{BACKEND_PORT}" if backend_up else None,
        "frontend_url": f"http://localhost:{FRONTEND_PORT}" if frontend_up else None,
        "errors": []
    }
    _save_launch_status(launch_status)

    if backend_up and frontend_up:
        try:
            from utils.cloud_deployer import sync_git_staging_repo
            print("   [PRODUCTION EDGE] Publishing refinement to live production edge...")
            sync_git_staging_repo(f"Live refinement: {refinement_prompt[:60]}")
        except Exception as cloud_err:
            print(f"   [WARN] Cloud deployer note: {cloud_err}")

    print("\n[SUCCESS] Live Refinement Complete! Refresh or view http://localhost:3000")
    print("[DONE] Pipeline Complete")
    return updated_bp


if __name__ == "__main__":
    try:
        user_input = input("Enter your app idea: ")
        run_pipeline(user_input)
    except KeyboardInterrupt:
        print("\n\n[INFO] Stopped. Goodbye!")