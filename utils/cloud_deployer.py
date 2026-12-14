"""
utils/cloud_deployer.py — Automated Cloud Deployment & Single-Slot CI/CD Pipeline
Orchestrates unified deployment to Vercel (Frontend Edge + Express Serverless /api) and Supabase (PostgreSQL DB).
Automatically resets and migrates previous website state upon generating a new application.
"""

import os
import sys
import json
import shutil
import subprocess
import requests
from utils.process_utils import find_npm, find_npx, run_command

CONFIG_FILE = "cloud_deployment_config.json"

DEFAULT_CONFIG = {
    "git_remote_url": "",
    "supabase_database_url": "",
    "render_deploy_hook_url": "",
    "vercel_project_name": "d-mac-engine",
    "cloudinary": {
        "cloud_name": "",
        "api_key": "",
        "api_secret": ""
    },
    "live_urls": {
        "frontend": "https://d-mac-engine.vercel.app",
        "backend": "https://d-mac-engine.vercel.app/api"
    }
}


def load_cloud_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_cloud_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def reset_cloud_database(postgres_url: str = None, direct_url: str = None) -> bool:
    """
    Wipes all existing tables and data in the cloud PostgreSQL database (Supabase/Neon)
    and applies the brand-new generated Prisma schema, ensuring zero residue from old sites.
    """
    cfg = load_cloud_config()
    db_url = postgres_url or cfg.get("supabase_database_url", "")
    dir_url = direct_url or cfg.get("supabase_direct_url", "")

    if not db_url and not dir_url:
        print("   [CLOUD DB] No cloud DATABASE_URL provided. Skipping remote schema reset.")
        return False

    print(f"\n{'='*60}")
    print(" [CLOUD PERSISTENCE] Wiping Previous Database & Pushing New Schema")
    print(f"{'='*60}")
    
    npx = find_npx()
    if not npx:
        print("   [ERROR] npx not found for Prisma remote push.")
        return False

    backend_dir = os.path.abspath("generated/backend")
    schema_path = os.path.join(backend_dir, "prisma", "schema.prisma")

    try:
        # Ensure schema.prisma uses postgresql datasource for cloud deployment
        if os.path.exists(schema_path):
            with open(schema_path, "r", encoding="utf-8") as f:
                s = f.read()
            import re
            pg_header = """generator client {
  provider = "prisma-client-js"
  binaryTargets = ["native", "linux-musl-openssl-3.0.x", "linux-musl", "debian-openssl-3.0.x", "rhel-openssl-3.0.x"]
}

datasource db {
  provider  = "postgresql"
  url       = env("DATABASE_URL")
  directUrl = env("DIRECT_URL")
}
"""
            new_s = re.sub(r'generator client\s*\{[^}]*\}\s*datasource db\s*\{[^}]*\}', pg_header, s, flags=re.DOTALL)
            with open(schema_path, "w", encoding="utf-8") as f:
                f.write(new_s)

        env = os.environ.copy()
        target_direct = dir_url or db_url
        env["DATABASE_URL"] = db_url or dir_url
        env["DIRECT_URL"] = target_direct

        print("   [1/2] Dropping obsolete tables on cloud Supabase instance...")
        cmd = [npx, "--yes", "prisma@5", "db", "push", "--force-reset", "--accept-data-loss"]
        ok, stdout, stderr = run_command(cmd, cwd=backend_dir, env=env, timeout=120)

        if ok:
            print("   [OK] Cloud database completely purged and recreated with new schema!")
            # Remove any stale seed script from older generated apps (database must start empty)
            stale_seed = os.path.join(backend_dir, "seedCatalog.js")
            if os.path.exists(stale_seed):
                try:
                    os.remove(stale_seed)
                    print("   [CLEAN] Removed stale seedCatalog.js from a previous app.")
                except Exception:
                    pass
            # Create ONLY the role login accounts - no sample records
            print("   [2/2] Creating login accounts (database otherwise empty)...")
            seed_js = (
                "require('./controllers/authController').seedDefaultUsers()"
                ".then(()=>process.exit(0)).catch(e=>{console.error(e&&e.message);process.exit(1)})"
            )
            seed_ok, seed_out, seed_err = run_command(["node", "-e", seed_js], cwd=backend_dir, env=env, timeout=60)
            if seed_ok:
                print("   [OK] Login accounts ready.")
            else:
                print(f"   [WARN] Login account setup failed (accounts are also created on first login): {(seed_err or seed_out)[:200]}")
        else:
            print(f"   [WARN] Database reset notice: {stderr[:200]}")

        return ok
    except Exception as e:
        print(f"   [ERROR] Cloud DB reset error: {e}")
        return False


def trigger_render_redeploy(deploy_hook_url: str) -> bool:
    """
    Triggers Render to pull the latest code and deploy the backend.
    """
    if not deploy_hook_url:
        print("   [RENDER] No Deploy Hook URL configured.")
        return False

    try:
        print("   [RENDER] Triggering automated zero-downtime redeploy hook...")
        res = requests.post(deploy_hook_url, timeout=15)
        if res.status_code in [200, 201, 202]:
            print("   [OK] Render backend deployment triggered successfully!")
            return True
        print(f"   [WARN] Render hook response: {res.status_code}")
        return False
    except Exception as e:
        print(f"   [WARN] Render hook connection failed: {e}")
        return False


def deploy_frontend_to_vercel(frontend_dir: str = "generated/frontend") -> dict:
    """
    Deploys the static Vite frontend bundle to Vercel.
    Uses Vercel CLI if installed, or creates production static bundle ready for git push.
    """
    print(f"\n{'='*60}")
    print(" [VERCEL EDGE] Synchronizing Frontend Deployment")
    print(f"{'='*60}")

    npx = find_npx()
    npm = find_npm()
    abs_dir = os.path.realpath(frontend_dir)

    # 1. Build the production React distribution
    print("   [1/2] Compiling production React Vite bundle...")
    run_command([npm, "run", "build"], cwd=abs_dir, timeout=180)

    # 2. Check if Vercel CLI is accessible
    vercel_bin = shutil.which("vercel")
    if vercel_bin:
        print("   [2/2] Found Vercel CLI. Deploying directly to production slot...")
        cmd = [vercel_bin, "--prod", "--yes"]
        ok, stdout, stderr = run_command(cmd, cwd=abs_dir, timeout=120)
        if ok:
            print("   [OK] Deployed directly to Vercel!")
            return {"status": "DEPLOYED", "output": stdout[:300]}

    print("   [OK] Frontend production bundle compiled and ready in generated/frontend/dist/")
    print("   [INFO] Push to connected GitHub repository to update live Vercel domain.")
    return {"status": "BUNDLE_READY", "output_dir": "dist"}


def sync_git_staging_repo(commit_message: str = "Automated AI Regeneration: Wipe previous & publish fresh site") -> bool:
    """
    Commits and pushes the clean generated code to the deployment repository.
    Overwrites previous commits so the live site always displays the newest generation.
    """
    target_dir = os.path.realpath("generated")
    if not os.path.exists(os.path.join(target_dir, ".git")):
        target_dir = os.path.realpath(".")
        if not os.path.exists(os.path.join(target_dir, ".git")):
            print("   [GIT] No git repository found. Skipping automated push.")
            return False

    # Ensure root vercel.json exists for bulletproof SPA deep routing & API proxying
    root_vercel = os.path.join(target_dir, "vercel.json")
    try:
        with open(root_vercel, "w", encoding="utf-8") as vf:
            json.dump({
                "services": {
                    "frontend": {
                        "root": "frontend",
                        "framework": "vite"
                    },
                    "backend": {
                        "root": "backend",
                        "entrypoint": "app.js"
                    }
                },
                "rewrites": [
                    {
                        "source": "/api/(.*)",
                        "destination": {
                            "service": "backend"
                        }
                    },
                    {
                        "source": "/assets/(.*)",
                        "destination": {
                            "service": "frontend",
                            "path": "/assets/$1"
                        }
                    },
                    {
                        "source": r"/(.*\.[a-zA-Z0-9]+)",
                        "destination": {
                            "service": "frontend",
                            "path": "/$1"
                        }
                    },
                    {
                        "source": "/(.*)",
                        "destination": {
                            "service": "frontend",
                            "path": "/index.html"
                        }
                    }
                ]
            }, vf, indent=2)
    except Exception:
        pass

    # Ensure root package.json has proven Prisma 5 scripts matching successful Vercel deployments
    root_pkg = os.path.join(target_dir, "package.json")
    try:
        if os.path.exists(root_pkg):
            with open(root_pkg, "r", encoding="utf-8") as pf:
                pkg_data = json.load(pf)
            pkg_data["scripts"] = pkg_data.get("scripts", {})
            pkg_data["scripts"]["build"] = "npx --yes prisma@5 generate --schema=backend/prisma/schema.prisma && cd backend && npx --yes prisma@5 generate && cd ../frontend && npm install && npm run build && cd .. && node -e \"require('fs').cpSync('frontend/dist', 'dist', {recursive:true})\""
            pkg_data["scripts"]["postinstall"] = "npx --yes prisma@5 generate --schema=backend/prisma/schema.prisma && cd backend && npm install && npx --yes prisma@5 generate"
            pkg_data["dependencies"] = pkg_data.get("dependencies", {})
            pkg_data["dependencies"].setdefault("nodemailer", "^6.9.15")
            with open(root_pkg, "w", encoding="utf-8") as pf:
                json.dump(pkg_data, pf, indent=2)
    except Exception:
        pass

    # Clean any stale nested vercel.json files that conflict with root rewrites
    for fe_sub in ["frontend/vercel.json", "dist/vercel.json", "frontend/dist/vercel.json", "frontend/public/vercel.json"]:
        fe_file = os.path.join(target_dir, fe_sub)
        if os.path.exists(fe_file):
            try:
                os.remove(fe_file)
            except Exception:
                pass

    # Clean stale route subdirectories inside frontend/public BEFORE running npm run build
    fe_public = os.path.join(target_dir, "frontend", "public")
    if os.path.exists(fe_public):
        for item in os.listdir(fe_public):
            if item in ("assets", "favicon.svg"):
                continue
            item_path = os.path.join(fe_public, item)
            try:
                if os.path.isdir(item_path):
                    shutil.rmtree(item_path)
                elif item == "404.html":
                    os.remove(item_path)
            except Exception:
                pass

    # Always compile fresh frontend/dist bundle from current (healed) src/ before syncing
    npm = find_npm()
    fe_dir = os.path.join(target_dir, "frontend")
    if npm and os.path.exists(fe_dir):
        print("   [BUILD] Compiling fresh production Vite bundle before Git sync...")
        run_command([npm, "run", "build"], cwd=fe_dir, timeout=180)

    # Mirror index.html to 404.html and all physical route directories for zero-404 CDN resolution
    fe_index = os.path.join(target_dir, "frontend", "dist", "index.html")
    root_dist = os.path.join(target_dir, "dist")
    fe_dist = os.path.join(target_dir, "frontend", "dist")

    if os.path.exists(fe_index):
        # 0. Clean root dist directory completely to remove stale leftover folders from prior apps
        if os.path.exists(root_dist):
            for item in os.listdir(root_dist):
                item_path = os.path.join(root_dist, item)
                try:
                    if os.path.isdir(item_path):
                        shutil.rmtree(item_path)
                    else:
                        os.remove(item_path)
                except Exception:
                    pass
        os.makedirs(root_dist, exist_ok=True)

        # 1. Copy entire freshly compiled frontend/dist into root dist
        if os.path.exists(fe_dist):
            for item in os.listdir(fe_dist):
                s = os.path.join(fe_dist, item)
                d = os.path.join(root_dist, item)
                if os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True)
                else:
                    shutil.copy2(s, d)

        # 2. Fallback 404.html mirrors
        for out_404 in [
            os.path.join(fe_dist, "404.html"),
            os.path.join(target_dir, "frontend", "public", "404.html"),
            os.path.join(root_dist, "404.html"),
        ]:
            try:
                os.makedirs(os.path.dirname(out_404), exist_ok=True)
                shutil.copyfile(fe_index, out_404)
            except Exception:
                pass

        # 2b. Clean stale route subdirectories inside frontend/public and frontend/dist from previous generations
        fe_public = os.path.join(target_dir, "frontend", "public")
        for clean_dir in [fe_public, fe_dist, root_dist]:
            if os.path.exists(clean_dir):
                for item in os.listdir(clean_dir):
                    if item == "assets":
                        continue
                    item_path = os.path.join(clean_dir, item)
                    if os.path.isdir(item_path):
                        try:
                            shutil.rmtree(item_path)
                        except Exception:
                            pass

        # 3. Detect all routes from App.jsx and pages directory and pre-generate static route folders (including hyphenated routes)
        import re
        all_route_paths = set()
        app_jsx_path = os.path.join(target_dir, "frontend", "src", "App.jsx")
        if os.path.exists(app_jsx_path):
            try:
                with open(app_jsx_path, "r", encoding="utf-8") as af:
                    app_code = af.read()
                for m in re.finditer(r'path="/([^"*:]+)"', app_code):
                    r_clean = m.group(1).strip("/")
                    if r_clean:
                        all_route_paths.add(r_clean)
            except Exception:
                pass

        pages_dir = os.path.join(target_dir, "frontend", "src", "pages")
        if os.path.exists(pages_dir):
            for pf in os.listdir(pages_dir):
                if pf.endswith(".jsx"):
                    raw_name = pf[:-4]
                    base_name = raw_name.lower()
                    hyphen_name = re.sub(r'(?<!^)(?=[A-Z])', '-', raw_name).lower()
                    route_names = [base_name, hyphen_name]
                    if base_name.endswith("list"):
                        ent = base_name[:-4]
                        route_names.extend([ent, ent + "s"])
                        if ent.endswith("y") and not ent.endswith(("ay", "ey", "oy", "uy")):
                            route_names.append(ent[:-1] + "ies")
                    for r_name in route_names:
                        all_route_paths.add(r_name)
                        all_route_paths.add(f"{r_name}/new")

        for r_path in sorted(all_route_paths):
            for base_out in [fe_dist, root_dist, fe_public]:
                td = os.path.join(base_out, *r_path.split("/"))
                try:
                    os.makedirs(td, exist_ok=True)
                    shutil.copyfile(fe_index, os.path.join(td, "index.html"))
                except Exception:
                    pass



    try:
        subprocess.run(["git", "add", "."], cwd=target_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", commit_message], cwd=target_dir, capture_output=True)
        res = subprocess.run(["git", "push", "origin", "main"], cwd=target_dir, capture_output=True, text=True)
        if res.returncode == 0:
            print("   [GIT] Successfully pushed clean generated codebase to live deployment slot.")
            return True
        else:
            print(f"   [GIT] Push warning: {res.stderr[:200]}")
            return False
    except Exception as e:
        print(f"   [GIT] Notice during commit/push: {e}")
        return False
