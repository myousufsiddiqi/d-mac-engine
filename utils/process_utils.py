# utils/process_utils.py
"""Shared process utilities for Testing and Deployment agents."""
import os
import shutil
import subprocess
import time
import requests as http_requests


def find_npm():
    npm_path = shutil.which("npm")
    if npm_path:
        return npm_path
    common_paths = [
        r"C:\Program Files\nodejs\npm.cmd",
        r"C:\Program Files (x86)\nodejs\npm.cmd",
        os.path.expanduser(r"~\AppData\Roaming\npm\npm.cmd"),
    ]
    for path in common_paths:
        if os.path.exists(path):
            return path
    return None


def find_npx():
    npx_path = shutil.which("npx")
    if npx_path:
        return npx_path
    common_paths = [
        r"C:\Program Files\nodejs\npx.cmd",
        r"C:\Program Files (x86)\nodejs\npx.cmd",
        os.path.expanduser(r"~\AppData\Roaming\npm\npx.cmd"),
    ]
    for path in common_paths:
        if os.path.exists(path):
            return path
    return None


FLASK_PORT = int(os.getenv("FLASK_PORT", "5001"))
DASHBOARD_PORT = 5173
BACKEND_PORT = 5000
FRONTEND_PORT = 3000
PROTECTED_PORTS = {FLASK_PORT, DASHBOARD_PORT}


def kill_port(port):
    """Forcefully kill any process using the given port, strictly protecting running services."""
    try:
        port = int(port)
        if port in PROTECTED_PORTS:
            # Never kill the Flask orchestration server or Vite dashboard!
            return

        my_pid = os.getpid()

        if os.name == 'nt':
            result = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True, text=True, errors="replace"
            )
            import re
            pids_to_kill = set()
            protected_pids = {my_pid}

            # Find all protected PIDs using FLASK_PORT (5001) or DASHBOARD_PORT (5173)
            for line in result.stdout.strip().split('\n'):
                line = line.strip()
                if "LISTENING" in line:
                    parts = re.split(r'\s+', line)
                    if len(parts) >= 5:
                        local_addr = parts[1]
                        state = parts[3]
                        pid_str = parts[4]
                        try:
                            p = int(pid_str)
                            for prot_port in PROTECTED_PORTS:
                                if local_addr.endswith(f":{prot_port}") and state == "LISTENING":
                                    protected_pids.add(p)
                        except ValueError:
                            pass

            for line in result.stdout.strip().split('\n'):
                line = line.strip()
                if "LISTENING" in line:
                    parts = re.split(r'\s+', line)
                    if len(parts) >= 5:
                        local_addr = parts[1]
                        state = parts[3]
                        pid_str = parts[4]
                        # Exact port match: must end with :{port}
                        if local_addr.endswith(f":{port}") and state == "LISTENING":
                            try:
                                pid = int(pid_str)
                                if pid > 0 and pid not in protected_pids:
                                    pids_to_kill.add(pid)
                            except ValueError:
                                pass

            for pid in pids_to_kill:
                # Do NOT use /T: killing the process tree will take down parent agent runners or siblings
                subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
            if pids_to_kill:
                time.sleep(1)
        else:
            npx = find_npx()
            if npx:
                subprocess.run([npx, "kill-port", str(port)], capture_output=True, timeout=15)
    except Exception:
        pass


def wait_for_server(url, timeout=30, interval=2):
    """Poll a URL until it returns 200 or timeout is reached.
    Returns True if server is up, False otherwise."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = http_requests.get(url, timeout=3)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def run_command(cmd, cwd, timeout=300, env=None):
    """Run a subprocess command with non-interactive CI env and return (success, stdout, stderr)."""
    try:
        cmd_env = os.environ.copy()
        cmd_env["PRISMA_TELEMETRY_DISABLED"] = "1"
        cmd_env["CI"] = "1"
        cmd_env["PRISMA_HIDE_UPDATE_MESSAGE"] = "true"
        cmd_env["npm_config_yes"] = "true"
        if env:
            cmd_env.update(env)
        result = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True,
            timeout=timeout, encoding="utf-8", errors="replace",
            env=cmd_env, stdin=subprocess.DEVNULL
        )
        return result.returncode == 0, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return False, "", f"Command timed out after {timeout}s"
    except Exception as e:
        return False, "", str(e)


BACKEND_PATH = os.path.abspath("generated/backend")
FRONTEND_PATH = os.path.abspath("generated/frontend")
