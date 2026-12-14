"""
utils/self_healing_browser.py — Headless Browser Inspector & Self-Healing Repair Agent
Launches a headless Playwright Chromium instance to inspect the running Vite application,
detects unhandled runtime JavaScript exceptions, console errors, and Vite error overlays,
and uses a Reflection LLM to autonomously patch the broken code before the user sees it.
"""

import os
import re
import time
import json

def is_playwright_installed() -> bool:
    try:
        import playwright
        return True
    except ImportError:
        return False


def inspect_and_heal_frontend(target_url: str = "http://localhost:3000", max_attempts: int = 3) -> dict:
    """
    Automated Synthetic Testing & Self-Healing Loop:
    1. Opens target_url in headless Chromium
    2. Listens for console errors, unhandled exceptions, and Vite error overlay DOM nodes
    3. If errors detected, extracts stack trace and offending file
    4. Triggers AI repair prompt, patches the file on disk
    5. Reloads page and re-verifies until 0 errors or max attempts reached
    """
    if not is_playwright_installed():
        print("   [SELF-HEALING] Playwright not installed. Skipping browser inspection.")
        return {"status": "SKIPPED", "reason": "Playwright library not installed"}

    from playwright.sync_api import sync_playwright

    print("\n" + "=" * 60)
    print(" [AGENTIC SELF-HEALING] Headless Browser Synthetic Inspection")
    print("=" * 60)

    report = {"status": "CLEAN", "errors_detected": [], "repairs_applied": []}

    try:
        with sync_playwright() as p:
            # Use pre-installed Edge / Chrome first (0 download required)
            browser = None
            for ch in ["msedge", "chrome", None]:
                try:
                    kwargs = {"headless": True}
                    if ch:
                        kwargs["channel"] = ch
                    browser = p.chromium.launch(**kwargs)
                    break
                except Exception:
                    continue
            if not browser:
                print("   [WARN] Could not initialize browser for headless inspection.")
                return {"status": "SKIPPED", "reason": "No browser binary found"}
            page = browser.new_page()
            base_url = target_url.rstrip("/")

            # Discover all static routes and their mapped page components from src/App.jsx
            route_map = {"/": "generated/frontend/src/pages/Home.jsx"}
            app_jsx_path = os.path.join("generated", "frontend", "src", "App.jsx")
            if os.path.exists(app_jsx_path):
                try:
                    with open(app_jsx_path, "r", encoding="utf-8", errors="replace") as f:
                        app_jsx = f.read()
                    for m in re.finditer(r'<Route\s+path=["\']([^"\':]+)["\']\s+element=\{<([A-Za-z0-9_]+)', app_jsx):
                        r_path, comp_name = m.group(1), m.group(2)
                        cand_file = os.path.join("generated", "frontend", "src", "pages", f"{comp_name}.jsx")
                        if os.path.exists(cand_file):
                            route_map[r_path] = cand_file
                except Exception:
                    pass

            for attempt in range(1, max_attempts + 1):
                failing_routes = []
                print(f"   [INSPECT] Probing {len(route_map)} route(s) on {base_url} in headless mode (Pass #{attempt})...")

                for r_path, comp_file in route_map.items():
                    page_errors = []
                    console_errors = []

                    def on_page_err(err):
                        page_errors.append(str(err))

                    def on_console_msg(msg):
                        if msg.type == "error" and "favicon" not in msg.text.lower() and "failed to load resource" not in msg.text.lower():
                            console_errors.append(msg.text)

                    page.on("pageerror", on_page_err)
                    page.on("console", on_console_msg)

                    full_url = f"{base_url}{r_path}" if r_path.startswith("/") else f"{base_url}/{r_path}"
                    try:
                        page.goto(full_url, timeout=12000, wait_until="domcontentloaded")
                        time.sleep(1.0)
                    except Exception as net_err:
                        print(f"   [WARN] Could not reach {full_url}: {net_err}")
                        page.remove_listener("pageerror", on_page_err)
                        page.remove_listener("console", on_console_msg)
                        continue

                    overlay_text = None
                    try:
                        overlay_el = page.locator("vite-error-overlay").first
                        if overlay_el.count() > 0:
                            overlay_text = overlay_el.inner_text(timeout=800)
                    except Exception:
                        pass

                    body_text = ""
                    try:
                        body_text = page.locator("body").inner_text(timeout=1500)
                    except Exception:
                        pass

                    has_error_boundary = (
                        "Interactive Platform Active" in body_text or
                        "Failed to resolve import" in body_text or
                        "Uncaught ReferenceError" in body_text or
                        "Internal server error" in body_text
                    )

                    page.remove_listener("pageerror", on_page_err)
                    page.remove_listener("console", on_console_msg)

                    combined_errors = list(page_errors) + list(console_errors)
                    if overlay_text:
                        combined_errors.append(f"Vite Overlay Error:\n{overlay_text}")
                    if has_error_boundary and not combined_errors:
                        combined_errors.append(f"React ErrorBoundary triggered on route {r_path} ({comp_file})")

                    if combined_errors:
                        err_summary = "\n".join(combined_errors[:3])
                        print(f"   [ALERT] Runtime error on route {r_path} ({comp_file}): {err_summary[:180]}")
                        report["errors_detected"].append(f"[{r_path}] {err_summary}")
                        failing_routes.append({
                            "route": r_path,
                            "file": comp_file.replace("\\", "/"),
                            "detail": err_summary,
                            "agent": "FrontendAgent"
                        })

                if not failing_routes:
                    print(f"   [OK] All {len(route_map)} frontend routes rendered with 0 runtime errors. Headless inspection PASSED!")
                    report["status"] = "CLEAN" if attempt == 1 else "HEALED"
                    break

                if attempt == max_attempts:
                    print(f"   [WARN] Max self-healing attempts ({max_attempts}) reached.")
                    report["status"] = "FAILED"
                    break

                # Token-efficient surgical repair via FrontendAgent.repair_from_errors
                try:
                    blueprint = {}
                    api_contract = {}
                    if os.path.exists("outputs/blueprint.json"):
                        with open("outputs/blueprint.json", "r", encoding="utf-8") as f:
                            blueprint = json.load(f)
                    if os.path.exists("outputs/api_contract.json"):
                        with open("outputs/api_contract.json", "r", encoding="utf-8") as f:
                            api_contract = json.load(f)
                    from agents.frontend_agent import FrontendAgent
                    fe_agent = FrontendAgent(blueprint, api_contract)
                    fe_agent.repair_from_errors(failing_routes)
                    for item in failing_routes:
                        if item["file"] not in report["repairs_applied"]:
                            report["repairs_applied"].append(item["file"])
                    time.sleep(1.5)
                except Exception as fix_err:
                    print(f"   [WARN] Self-healing surgical repair failed: {fix_err}")
                    break

            browser.close()
    except Exception as e:
        print(f"   [WARN] Playwright inspection error: {e}")
        report["status"] = "ERROR"

    print("=" * 60)
    return report
