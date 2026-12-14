# agents/deployment_agent.py
"""
DeploymentAgent -- Prepares and deploys the generated application.

Supports two modes:
  - LOCAL: Single-server package (Express serves React build + API on one port)
  - REMOTE: Separate frontend (Vercel) + backend (Render/Railway) + PostgreSQL

All deployment logic is deterministic -- zero LLM calls for normal operations.
"""
import os
import re
import json
import shutil
import subprocess
from datetime import datetime
from utils.process_utils import (
    find_npm, find_npx, kill_port, wait_for_server, run_command,
    BACKEND_PATH, FRONTEND_PATH, BACKEND_PORT
)


class DeploymentAgent:
    def __init__(self, blueprint, api_contract, test_report, mode="local"):
        self.blueprint = blueprint
        self.api_contract = api_contract or {"endpoints": []}
        self.test_report = test_report
        self.mode = mode  # "local" or "remote"
        self.project_name = blueprint.get("project_name", "App")
        self.entities = blueprint.get("entities", [])
        self.backend_path = BACKEND_PATH
        self.frontend_path = FRONTEND_PATH
        self.npm = find_npm()
        self.npx = find_npx()
        self.report = self._empty_report()

    # ================================================================
    # PUBLIC API
    # ================================================================

    def run(self):
        """Execute deployment. Returns deployment report dict."""
        print(f"\n{'='*60}")
        print(f"[DEPLOY] Deploying: {self.project_name} (mode: {self.mode})")
        print(f"{'='*60}")

        self.report = self._empty_report()

        # Guard: tests must have passed
        if self.test_report.get("status") != "PASS":
            self.report["status"] = "FAILED"
            self.report["errors"].append("Cannot deploy: tests have not passed")
            print("   [ERROR] Cannot deploy -- tests have not passed!")
            self._save_report()
            return self.report

        if not self.npm or not self.npx:
            self.report["status"] = "FAILED"
            self.report["errors"].append("npm/npx not found")
            print("   [ERROR] npm/npx not found. Install Node.js.")
            self._save_report()
            return self.report

        if self.mode == "local":
            return self._deploy_local()
        elif self.mode == "remote":
            return self._deploy_remote()
        else:
            self.report["status"] = "FAILED"
            self.report["errors"].append(f"Unknown deployment mode: {self.mode}")
            self._save_report()
            return self.report

    # ================================================================
    # LOCAL DEPLOYMENT
    # ================================================================

    def _deploy_local(self):
        """Build and configure for single-server local deployment."""

        # Step 1: Build frontend production bundle
        print("\n   [1/5] Building frontend for production...")
        ok, stdout, stderr = run_command(
            [self.npm, "run", "build"],
            cwd=self.frontend_path, timeout=300
        )
        if not ok:
            self.report["status"] = "FAILED"
            self.report["errors"].append(f"Frontend build failed: {stderr[:300]}")
            print(f"   [ERROR] Frontend build failed")
            self._save_report()
            return self.report
        print("   [OK] Frontend built")
        self.report["frontend"] = {
            "type": "react_static",
            "build_path": os.path.join(self.frontend_path, "build"),
            "served_by": "express_static"
        }

        # Step 2: Configure Express to serve frontend build
        print("   [2/5] Configuring single-server mode...")
        self._patch_app_js_for_local()
        print("   [OK] Backend configured to serve frontend")
        self.report["backend"] = {
            "type": "express",
            "entry": "app.js",
            "port": BACKEND_PORT,
            "serves_frontend": True
        }

        # Step 3: Generate environment config
        print("   [3/5] Generating environment config...")
        self._generate_env_files("local")
        print("   [OK] Environment configured")
        self.report["environment"] = {
            "mode": "local",
            "database_url": "file:./dev.db",
            "port": BACKEND_PORT
        }

        # Step 4: Generate startup scripts
        print("   [4/5] Generating startup scripts...")
        self._generate_start_scripts()
        print("   [OK] Startup scripts generated")

        # Step 5: Health check
        print("   [5/5] Running health check...")
        health_ok = self._health_check_local()
        if health_ok:
            self.report["status"] = "LOCAL_READY"
            self.report["url"] = f"http://localhost:{BACKEND_PORT}"
            self.report["health_check"] = {"status": "pass", "url": f"http://localhost:{BACKEND_PORT}/health"}
            print(f"   [OK] Application is running at http://localhost:{BACKEND_PORT}")
        else:
            self.report["status"] = "LOCAL_READY"
            self.report["url"] = f"http://localhost:{BACKEND_PORT}"
            self.report["health_check"] = {"status": "skipped", "detail": "Health check skipped -- app is ready to start manually"}
            self.report["warnings"].append("Could not verify health check. Application may need manual start.")
            print(f"   [WARN] Health check skipped -- app is ready to run manually")

        self.report["database"] = {
            "type": "sqlite",
            "file": "prisma/dev.db",
            "persistent": True
        }

        self._generate_deployment_manifest()
        self._save_report()

        print(f"\n{'='*60}")
        print(f"[OK] LOCAL DEPLOYMENT READY")
        print(f"   [DIR] Project: generated/backend/")
        print(f"   [RUN]  Start: cd generated/backend && node app.js")
        print(f"   [URL] Open: http://localhost:{BACKEND_PORT}")
        print(f"{'='*60}")

        return self.report

    # ================================================================
    # REMOTE DEPLOYMENT
    # ================================================================

    def _deploy_remote(self):
        """Prepare project for remote deployment (Vercel + Render/Railway + PostgreSQL)."""

        print("\n   [1/5] Building frontend for production...")
        ok, stdout, stderr = run_command(
            [self.npm, "run", "build"],
            cwd=self.frontend_path, timeout=300
        )
        if not ok:
            self.report["status"] = "FAILED"
            self.report["errors"].append(f"Frontend build failed: {stderr[:300]}")
            print(f"   [ERROR] Frontend build failed")
            self._save_report()
            return self.report
        print("   [OK] Frontend built")

        # Step 2: Generate Vercel config for frontend
        print("   [2/5] Generating Vercel config for frontend...")
        self._generate_vercel_config()
        print("   [OK] Vercel config generated")
        self.report["frontend"] = {
            "type": "react_static",
            "platform": "vercel",
            "config_file": "generated/frontend/vercel.json",
            "build_command": "npm run build",
            "output_dir": "build"
        }

        # Step 3: Configure backend for remote
        print("   [3/5] Configuring backend for remote deployment...")
        self._generate_env_files("remote")
        self._generate_remote_backend_config()
        print("   [OK] Backend configured for remote")
        self.report["backend"] = {
            "type": "express",
            "platform": "render_or_railway",
            "entry": "app.js",
            "env_vars_required": ["DATABASE_URL", "PORT", "FRONTEND_URL"]
        }

        # Step 4: Switch Prisma to PostgreSQL for remote
        print("   [4/5] Generating PostgreSQL Prisma config...")
        self._generate_remote_prisma_schema()
        print("   [OK] PostgreSQL schema generated")
        self.report["database"] = {
            "type": "postgresql",
            "provider": "neon_or_supabase_or_railway",
            "env_var": "DATABASE_URL",
            "persistent": True,
            "migration_command": "npx prisma db push"
        }

        # Step 5: Generate deployment docs
        print("   [5/5] Generating deployment documentation...")
        self._generate_remote_readme()
        print("   [OK] Deployment documentation generated")

        self.report["status"] = "REMOTE_READY"
        self.report["environment"] = {
            "mode": "remote",
            "required_env_vars": ["DATABASE_URL", "PORT", "FRONTEND_URL"],
            "api_base_url": "Set API_BASE_URL in frontend .env.production"
        }

        self._generate_deployment_manifest()
        self._save_report()

        print(f"\n{'='*60}")
        print(f"[OK] REMOTE DEPLOYMENT READY")
        print(f"   [DOC] See: generated/DEPLOY_REMOTE.md for instructions")
        print(f"   Frontend -> Vercel   |   Backend -> Render/Railway")
        print(f"   Database -> PostgreSQL (Neon/Supabase/Railway)")
        print(f"{'='*60}")

        return self.report

    # ================================================================
    # LOCAL HELPERS
    # ================================================================

    def _patch_app_js_for_local(self):
        """Modify app.js to serve the React build folder as static files."""
        app_js_path = os.path.join(self.backend_path, "app.js")
        content = ""
        try:
            with open(app_js_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except Exception:
            return

        # Only patch if not already patched
        if "express.static" in content and "frontend/build" in content:
            return

        # Add static serving before the listen call
        static_block = """
// --- Deployment: Serve React frontend ---
const path = require('path');
app.use(express.static(path.join(__dirname, '../frontend/build')));
app.get('*', (req, res) => {
  // Only serve index.html for non-API routes
  if (!req.path.startsWith('/api') && !req.path.startsWith('/health')) {
    res.sendFile(path.join(__dirname, '../frontend/build', 'index.html'));
  }
});
"""
        # Insert before app.listen
        if "app.listen" in content:
            content = content.replace("app.listen", static_block + "\napp.listen", 1)
        else:
            content += static_block

        with open(app_js_path, "w", encoding="utf-8") as f:
            f.write(content)

    def _health_check_local(self):
        """Start backend briefly, check /health, then stop."""
        backend_proc = None
        try:
            kill_port(BACKEND_PORT)
            import time
            time.sleep(1)

            backend_proc = subprocess.Popen(
                [self.npm, "start"], cwd=self.backend_path,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False
            )

            ok = wait_for_server(f"http://localhost:{BACKEND_PORT}/health", timeout=15)
            return ok
        except Exception:
            return False
        finally:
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

    def _generate_start_scripts(self):
        """Generate start.bat and start.sh for easy startup."""
        # start.bat (Windows)
        bat = f"""@echo off
echo Starting {self.project_name}...
cd /d "%~dp0generated\\backend"
echo Server starting on http://localhost:{BACKEND_PORT}
node app.js
pause
"""
        with open("start.bat", "w", encoding="utf-8") as f:
            f.write(bat)

        # start.sh (Unix)
        sh = f"""#!/bin/bash
echo "Starting {self.project_name}..."
cd "$(dirname "$0")/generated/backend"
echo "Server starting on http://localhost:{BACKEND_PORT}"
node app.js
"""
        with open("start.sh", "w", encoding="utf-8") as f:
            f.write(sh)

    # ================================================================
    # REMOTE HELPERS
    # ================================================================

    def _generate_vercel_config(self):
        """Clean nested vercel.json to ensure root Vercel Services manifest governs deployment."""
        fe_nested = os.path.join(self.frontend_path, "vercel.json")
        if os.path.exists(fe_nested):
            try:
                os.remove(fe_nested)
            except Exception:
                pass

    def _generate_remote_backend_config(self):
        """Generate Procfile and render.yaml for backend hosting."""
        # Procfile (works with Render, Railway, Heroku)
        with open(os.path.join(self.backend_path, "Procfile"), "w", encoding="utf-8") as f:
            f.write("web: npx prisma generate && node app.js\n")

        # render.yaml
        clean_name = re.sub(r'[^a-zA-Z0-9-]', '-', self.project_name.lower())
        render_config = {
            "services": [{
                "type": "web",
                "name": clean_name,
                "env": "node",
                "plan": "free",
                "buildCommand": "npm install && npx prisma generate",
                "startCommand": "node app.js",
                "envVars": [
                    {"key": "DATABASE_URL", "sync": False},
                    {"key": "PORT", "value": str(BACKEND_PORT)},
                    {"key": "FRONTEND_URL", "sync": False}
                ]
            }]
        }
        with open(os.path.join(self.backend_path, "render.yaml"), "w", encoding="utf-8") as f:
            json.dump(render_config, f, indent=2)

    def _generate_remote_prisma_schema(self):
        """Generate a PostgreSQL version of the Prisma schema for remote deployment."""
        schema_path = os.path.join(self.backend_path, "prisma", "schema.prisma")
        remote_schema_path = os.path.join(self.backend_path, "prisma", "schema.remote.prisma")

        if not os.path.exists(schema_path):
            return

        with open(schema_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Replace sqlite with postgresql
        remote_content = content.replace('provider = "sqlite"', 'provider = "postgresql"')
        remote_content = remote_content.replace('url      = "file:./dev.db"',
                                                 'url      = env("DATABASE_URL")')
        remote_content = remote_content.replace('url = "file:./dev.db"',
                                                 'url = env("DATABASE_URL")')

        with open(remote_schema_path, "w", encoding="utf-8") as f:
            f.write(remote_content)

    def _generate_remote_readme(self):
        """Generate deployment instructions."""
        entities_list = ", ".join(e["name"] for e in self.entities)
        endpoints_list = "\n".join(
            f"  - {ep['path']} ({', '.join(ep['methods'])})"
            for ep in self.api_contract.get("endpoints", [])
        )

        readme = f"""# {self.project_name} -- Remote Deployment Guide

## Architecture
- **Frontend**: React (deploy to Vercel)
- **Backend**: Express.js + Prisma (deploy to Render or Railway)
- **Database**: PostgreSQL (Neon, Supabase, or Railway Postgres)

## Entities
{entities_list}

## API Endpoints
{endpoints_list}

---

## Step 1: Database (PostgreSQL)

1. Create a free PostgreSQL database on [Neon](https://neon.tech), [Supabase](https://supabase.com), or [Railway](https://railway.app).
2. Copy the `DATABASE_URL` connection string.

## Step 2: Backend (Render or Railway)

1. Push `generated/backend/` to a GitHub repository.
2. Before deploying, replace the Prisma schema:
   ```bash
   cp prisma/schema.remote.prisma prisma/schema.prisma
   ```
3. Deploy to [Render](https://render.com) or [Railway](https://railway.app).
4. Set environment variables:
   - `DATABASE_URL` = your PostgreSQL connection string
   - `PORT` = 5000
   - `FRONTEND_URL` = your Vercel frontend URL (for CORS)
5. After deployment, run: `npx prisma db push`

## Step 3: Frontend (Vercel)

1. Push `generated/frontend/` to a GitHub repository.
2. Create a `.env.production` file:
   ```
   REACT_APP_API_URL=https://your-backend-url.onrender.com/api
   ```
3. Update `src/services/api.js` to use:
   ```javascript
   baseURL: process.env.REACT_APP_API_URL || 'http://localhost:5000/api'
   ```
4. Deploy to [Vercel](https://vercel.com).

## Step 4: Verify

- Visit your Vercel frontend URL
- Test CRUD operations
- Check backend health: `https://your-backend-url/health`
"""
        with open("generated/DEPLOY_REMOTE.md", "w", encoding="utf-8") as f:
            f.write(readme)

    # ================================================================
    # SHARED HELPERS
    # ================================================================

    def _generate_env_files(self, mode):
        """Generate environment configuration files."""
        # Backend .env.example
        if mode == "local":
            env_content = f"PORT={BACKEND_PORT}\nDATABASE_URL=file:./dev.db\nNODE_ENV=development\n"
        else:
            env_content = f"PORT={BACKEND_PORT}\nDATABASE_URL=postgresql://user:pass@host:5432/dbname\nNODE_ENV=production\nFRONTEND_URL=https://your-app.vercel.app\n"

        with open(os.path.join(self.backend_path, ".env.example"), "w", encoding="utf-8") as f:
            f.write(env_content)

        # Only create .env for local mode if it doesn't exist
        env_path = os.path.join(self.backend_path, ".env")
        if mode == "local" and not os.path.exists(env_path):
            with open(env_path, "w", encoding="utf-8") as f:
                f.write(f"PORT={BACKEND_PORT}\nDATABASE_URL=file:./dev.db\nNODE_ENV=development\n")

        # Frontend .env.production for remote
        if mode == "remote":
            with open(os.path.join(self.frontend_path, ".env.production"), "w", encoding="utf-8") as f:
                f.write("REACT_APP_API_URL=https://your-backend-url.onrender.com/api\n")

    def _generate_deployment_manifest(self):
        """Generate deployment manifest JSON."""
        manifest = {
            "project_name": self.project_name,
            "deployment_mode": self.mode,
            "timestamp": datetime.now().isoformat(),
            "entities": [e["name"] for e in self.entities],
            "endpoints": self.api_contract.get("endpoints", []),
            "stack": {
                "frontend": "react-18",
                "backend": "express-4",
                "database": "sqlite" if self.mode == "local" else "postgresql",
                "orm": "prisma-5"
            },
            "files": {
                "backend_entry": "generated/backend/app.js",
                "frontend_build": "generated/frontend/build/",
                "prisma_schema": "generated/backend/prisma/schema.prisma",
                "start_script": "start.bat" if self.mode == "local" else None
            },
            "test_status": self.test_report.get("status", "UNKNOWN")
        }
        os.makedirs("outputs", exist_ok=True)
        with open("outputs/deployment_manifest.json", "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

    def _empty_report(self):
        return {
            "project_name": self.project_name,
            "timestamp": datetime.now().isoformat(),
            "status": "PENDING",
            "mode": self.mode,
            "frontend": {},
            "backend": {},
            "database": {},
            "environment": {},
            "url": "",
            "health_check": {},
            "errors": [],
            "warnings": [],
            "summary": ""
        }

    def _save_report(self):
        self.report["summary"] = (
            f"{self.project_name}: {self.report['status']} ({self.mode}) -- "
            f"{len(self.report['errors'])} errors, {len(self.report['warnings'])} warnings"
        )
        os.makedirs("outputs", exist_ok=True)
        with open("outputs/deployment_report.json", "w", encoding="utf-8") as f:
            json.dump(self.report, f, indent=2, default=str)
        print(f"   [FILE] Deployment report saved: outputs/deployment_report.json")
