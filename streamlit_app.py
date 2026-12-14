"""Root launcher for cloud deployments (e.g., Streamlit Community Cloud).

Starts the FastAPI backend (uvicorn app:app) inside the container when an
external DELIVERY_API_URL is not configured, then runs the Streamlit console
in mini_amazon_delivery/frontend.py without bypassing the REST API layer.
"""
import atexit
import os
import socket
import subprocess
import sys
import tempfile
import time

import requests
import streamlit as st

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(ROOT_DIR, "mini_amazon_delivery")
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)


def _api_healthy(base_url, timeout=1.5):
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/", timeout=timeout)
        return resp.status_code == 200 and resp.json().get("status") == "ok"
    except Exception:
        return False


def _pick_port(preferred=8000):
    if preferred:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.bind(("127.0.0.1", preferred))
                return preferred
        except OSError:
            pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _resolve_db_path():
    if os.environ.get("DELIVERY_DB"):
        return os.environ["DELIVERY_DB"]
    default_db = os.path.join(APP_DIR, "delivery.db")
    target_dir = APP_DIR if os.access(APP_DIR, os.W_OK) else tempfile.gettempdir()
    return default_db if target_dir == APP_DIR else os.path.join(target_dir, "delivery.db")


def _launch_uvicorn(port, db_path):
    base_url = f"http://127.0.0.1:{port}"
    log_path = os.path.join(tempfile.gettempdir(), f"delivery_api_{port}.log")
    log_file = open(log_path, "w", encoding="utf-8")
    env = {**os.environ, "DELIVERY_DB": db_path}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=APP_DIR,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )

    def _cleanup():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        log_file.close()

    atexit.register(_cleanup)

    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return base_url, False
        if _api_healthy(base_url, timeout=1.0):
            return base_url, True
        time.sleep(0.25)
    return base_url, _api_healthy(base_url, timeout=1.0)


@st.cache_resource
def ensure_backend_running():
    """Ensure a FastAPI backend instance is reachable and return its base URL."""
    configured = os.environ.get("DELIVERY_API_URL", "").strip()
    if configured:
        return configured.rstrip("/")

    default_url = "http://127.0.0.1:8000"
    if not os.environ.get("DELIVERY_DB") and _api_healthy(default_url):
        return default_url

    db_path = _resolve_db_path()
    port = _pick_port(8000)
    base_url, ready = _launch_uvicorn(port, db_path)
    if not ready:
        fallback_port = _pick_port(0)
        if fallback_port != port:
            base_url, _ = _launch_uvicorn(fallback_port, db_path)
    return base_url


def main():
    api_url = ensure_backend_running()
    os.environ["DELIVERY_API_URL"] = api_url
    import frontend  # noqa: E402

    frontend.main()


if __name__ == "__main__":
    main()
