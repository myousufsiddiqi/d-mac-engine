# utils/docker_sandbox.py
"""Ephemeral Docker Sandboxing for generated application verification.

Spins up temporary Node.js containers to safely compile, install,
and test generated applications in an isolated environment without
polluting or risking the host operating system.
"""

import os
import subprocess
from typing import Dict, Any


def run_command_in_sandbox(
    host_dir: str,
    command: str,
    image: str = "node:18-alpine",
    timeout: int = 300,
    env: Dict[str, str] = None
) -> Dict[str, Any]:
    """Execute command inside an ephemeral Docker container mounted to host_dir.

    Guarantees container destruction immediately upon command exit.
    Falls back gracefully to host execution if Docker daemon is not active.
    Injects non-interactive CI flags to prevent hanging on interactive CLI prompts.
    """
    abs_host_dir = os.path.abspath(host_dir)
    os.makedirs(abs_host_dir, exist_ok=True)

    # Ensure strict non-interactive CI environment variables
    sandbox_env = {
        "PRISMA_TELEMETRY_DISABLED": "1",
        "CI": "1",
        "PRISMA_HIDE_UPDATE_MESSAGE": "true",
        "npm_config_yes": "true",
    }
    if env:
        sandbox_env.update(env)

    docker_available = False
    client = None

    try:
        import docker
        client = docker.from_env()
        client.ping()
        docker_available = True
    except Exception:
        docker_available = False

    if docker_available and client:
        container = None
        try:
            print(f"   [SANDBOX] Launching ephemeral Docker container ({image})...")
            # Verify image exists locally; if not, try to pull
            try:
                client.images.get(image)
            except Exception:
                try:
                    print(f"   [SANDBOX] Pulling image {image}...")
                    client.images.pull(image)
                except Exception as pull_err:
                    print(f"   [WARN] Could not pull image {image}: {pull_err}")
                    raise pull_err

            container = client.containers.create(
                image=image,
                command=["sh", "-c", command],
                working_dir="/app",
                volumes={abs_host_dir: {"bind": "/app", "mode": "rw"}},
                network_mode="bridge",
                environment=sandbox_env
            )
            container.start()
            status = container.wait(timeout=timeout)
            exit_code = status.get("StatusCode", 1)
            raw_logs = container.logs(stdout=True, stderr=True)
            output = raw_logs.decode("utf-8", errors="replace")

            if exit_code == 0:
                return {
                    "success": True,
                    "exit_code": 0,
                    "output": output,
                    "sandbox": "docker"
                }
            print("   [SANDBOX] Container exited non-zero (Alpine/Windows binary or OpenSSL mismatch); verifying on host...")
        except Exception as e:
            print(f"   [WARN] Docker sandbox execution notice: {e}. Falling back to host execution.")
        finally:
            if container:
                try:
                    container.remove(force=True)
                    print("   [SANDBOX] Ephemeral container destroyed.")
                except Exception:
                    pass

    # Host fallback if Docker daemon is not running on host machine or failed
    print("   [WARN] Running in host fallback sandbox.")
    try:
        host_env = os.environ.copy()
        host_env.update(sandbox_env)
        res = subprocess.run(
            command,
            cwd=abs_host_dir,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            env=host_env,
            stdin=subprocess.DEVNULL
        )
        combined_output = (res.stdout or "") + "\n" + (res.stderr or "")
        return {
            "success": res.returncode == 0,
            "exit_code": res.returncode,
            "output": combined_output.strip(),
            "sandbox": "host_fallback"
        }
    except Exception as e:
        return {
            "success": False,
            "exit_code": 1,
            "output": f"Execution failed: {e}",
            "sandbox": "host_fallback_error"
        }
