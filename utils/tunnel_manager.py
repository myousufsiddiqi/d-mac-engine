"""
utils/tunnel_manager.py — Live Cloud Deployment & Network Manager
Provides permanent 24/7 cloud showcase URLs (Vercel) and local network access (LAN).
Replaces legacy temporary localhost tunnels with permanent production cloud URLs.
"""

import os
import json
import time
import socket
import urllib.request
import urllib.error

TUNNEL_STATUS_FILE = os.path.join("outputs", "tunnel_status.json")


def get_cloud_showcase_url() -> str:
    """Returns the permanent live Vercel production URL from cloud deployment config."""
    try:
        config_path = os.path.abspath("cloud_deployment_config.json")
        if os.path.exists(config_path):
            with open(config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                url = data.get("live_urls", {}).get("frontend")
                if url:
                    return url
    except Exception:
        pass
    return "https://d-mac-engine.vercel.app"


def get_lan_ip() -> str:
    """Get the local Wi-Fi / LAN IP address so devices on the same network can connect."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "localhost"


def get_lan_clickable_url(port: int = 3000) -> str:
    """
    Returns a clickable .nip.io wildcard domain URL that phone camera QR scanners
    (iOS Camera, Google Lens, Samsung Camera) immediately recognize as a
    CLICKABLE web link.
    """
    ip = get_lan_ip()
    if ip and ip != "localhost" and not ip.startswith("127."):
        return f"http://{ip}.nip.io:{port}/"
    return f"http://localhost:{port}/"


def is_tunnel_process_alive() -> bool:
    """Cloud deployment is permanent and always online."""
    return True


def probe_url_healthy(url: str, timeout: float = 2.0) -> bool:
    """Probe an HTTP URL to verify it returns a successful HTTP 200 response."""
    if not url:
        return False
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "D-MAC-Health-Check/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status in (200, 301, 302)
    except Exception:
        return False


def get_active_tunnel_info(port: int = 3000) -> dict:
    """
    Returns the live production cloud URL alongside the local Wi-Fi IP.
    """
    cloud_url = get_cloud_showcase_url()
    lan_url = get_lan_clickable_url(port)
    return {
        "status": "ACTIVE",
        "public_url": cloud_url,
        "lan_url": lan_url,
        "mode": "cloud_production_vercel",
        "provider": "Vercel Edge Global Network",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
    }


def start_public_tunnel(port: int = 3000, wait_seconds: int = 2) -> dict:
    """
    Activates the public cloud access link.
    Points immediately to the live production Vercel deployment.
    """
    info = get_active_tunnel_info(port)
    _save_tunnel_info(info)
    print(f"   [CLOUD DEPLOYMENT] Permanent Live URL: {info['public_url']}")
    print(f"   [LAN NETWORK] Local Network URL: {info['lan_url']}")
    return info


def stop_tunnel():
    """No background tunnel process to stop — cloud deployment is serverless."""
    if os.path.exists(TUNNEL_STATUS_FILE):
        try:
            os.remove(TUNNEL_STATUS_FILE)
        except Exception:
            pass


def _save_tunnel_info(info: dict):
    try:
        os.makedirs("outputs", exist_ok=True)
        with open(TUNNEL_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(info, f, indent=2)
        if os.path.exists("outputs/launch_status.json"):
            with open("outputs/launch_status.json", "r", encoding="utf-8") as f:
                ls = json.load(f)
            ls["public_url"] = info.get("public_url")
            ls["lan_url"] = info.get("lan_url")
            with open("outputs/launch_status.json", "w", encoding="utf-8") as f:
                json.dump(ls, f, indent=2)
    except Exception:
        pass
