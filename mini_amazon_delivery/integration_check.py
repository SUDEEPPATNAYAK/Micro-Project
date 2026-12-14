"""One-command integration check (Phase 5).

    python integration_check.py            # API + full workflow + Streamlit pages
    python integration_check.py --skip-ui  # API + full workflow only

What it does:
  1. Starts the real FastAPI server (uvicorn) on a free port with a temporary database.
  2. Walks through the application workflow over real HTTP: add packages (form and CSV),
     resolve the destination, calculate routes, sort, update status, dashboard counts,
     then the 7 required test cases.
  3. Runs the real Streamlit pages headless (streamlit.testing AppTest) against that server.
Your own delivery.db is never touched. Exit code 0 = everything passed.
"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_DIR)

import ui_helpers as ui  # noqa: E402


# ---------- starting and stopping the server ----------

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_api(port, db_path, log_path):
    """Start uvicorn in a subprocess. Output goes to log_path."""
    log = open(log_path, "w")
    env = {**os.environ, "DELIVERY_DB": db_path}
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port),
         "--log-level", "warning"],
        cwd=PROJECT_DIR, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    return proc, log


def wait_until_up(client, proc, log_path, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("The API process stopped at startup:\n" + tail(log_path))
        try:
            if client.get("/")[0] == 200:
                return
        except ui.ApiUnavailable:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"The API did not answer within {timeout} s:\n" + tail(log_path))


def tail(path, lines=6):
    """Last few lines of the server log (the error message is at the end)."""
    try:
        with open(path) as f:
            return "".join(f.readlines()[-lines:]).strip() or "(log is empty)"
    except OSError:
        return "(no log)"


def stop_api(proc, log):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


# ---------- checks ----------

def run_check(results, name, fn):
    """Run fn() -> (ok, detail); store the outcome without ever raising."""
    try:
        ok, detail = fn()
    except Exception as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    results.append({"Check": name, "Result": "PASS" if ok else "FAIL", "Detail": detail})


def workflow_checks(client):
    """The application workflow from the project brief, step by step, through `client`.

    Expects the sample data to be loaded (the API does this on first start).
    """
    results = []
    state = {}

    def health():
        status, data = client.get("/")
        return status == 200 and data == {"status": "ok"}, f"HTTP {status}"

    def seeded():
        status, data = client.get("/packages")
        return status == 200 and len(data) == 5, f"{len(data)} sample packages"

    def add_one():
        payload = {"package_id": "PKG300", "customer_name": "Integration Tester",
                   "address": "88 Lake View Road, Lakeside", "priority": 2,
                   "deadline": "2026-12-22T10:00:00"}
        status, data = client.post("/packages", json=payload)
        ok = status == 201 and data["node"] == "Lakeside" and data["status"] == "PENDING"
        return ok, f"HTTP {status}: " + (f"stop {data['node']}" if status == 201 else ui.error_text(data))

    def add_csv():
        rows, problems = ui.parse_package_csv(ui.SAMPLE_CSV)
        outcome = ui.import_rows(client.request, rows)
        added = sum(1 for r in outcome if r["Result"] == "Added")
        return not problems and added == len(rows) == 3, f"{added} of {len(rows)} rows added"

    def route():
        status, data = client.post("/packages/PKG300/route")
        ok = (status == 200 and data["reachable"] and data["path"][0] == "Hub"
              and data["path"][-1] == "Lakeside" and data["distance_km"] > 0)
        state["distance"] = data.get("distance_km") if status == 200 else None
        return ok, data["message"] if status == 200 else ui.error_text(data)

    def route_is_stored():
        status, data = client.get("/packages/PKG300")
        ok = status == 200 and data["route_distance"] == state.get("distance") and bool(data["route_path"])
        return ok, f"stored distance {data.get('route_distance')} km"

    def sorting():
        _, by_priority = client.get("/packages", params={"sort_by": "priority"})
        _, by_deadline = client.get("/packages", params={"sort_by": "deadline"})
        priorities = [p["priority"] for p in by_priority]
        deadlines = [datetime.fromisoformat(p["deadline"]) for p in by_deadline]
        ok = priorities == sorted(priorities) and deadlines == sorted(deadlines) and len(by_priority) == 9
        return ok, f"{len(by_priority)} packages sorted both ways"

    def status_flow():
        s1, _ = client.patch("/packages/PKG300/status", json={"status": "IN_TRANSIT"})
        s2, d2 = client.patch("/packages/PKG300/status", json={"status": "DELIVERED"})
        ok = s1 == 200 and s2 == 200 and d2["status"] == "DELIVERED"
        return ok, f"IN_TRANSIT HTTP {s1}, DELIVERED HTTP {s2}"

    def dashboard():
        status, stats = client.get("/stats")
        ok = status == 200 and stats["total"] == 9 and stats["delivered"] == 1 and stats["pending"] == 8
        return ok, str(stats)

    def required_cases():
        cases = ui.run_live_cases(client.request)
        failed = [f"case {c['Case']}" for c in cases if c["Result"] != "PASS"]
        return not failed, "all 7 passed" if not failed else "failed: " + ", ".join(failed)

    steps = [
        ("API health", health), ("Sample data loaded", seeded),
        ("Add package (form workflow)", add_one), ("Add packages (CSV workflow)", add_csv),
        ("Resolve destination and calculate route", route), ("Route stored in database", route_is_stored),
        ("Sort by priority and by deadline", sorting), ("Update delivery status", status_flow),
        ("Dashboard counts", dashboard), ("7 required test cases over HTTP", required_cases),
    ]
    for name, fn in steps:
        run_check(results, name, fn)
    return results


def streamlit_checks(base_url):
    """Run the real frontend headless against the running API (needs streamlit)."""
    results = []
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError:
        return [{"Check": "Streamlit pages", "Result": "SKIP",
                 "Detail": "streamlit is not installed (pip install -r requirements.txt)"}]

    os.environ["DELIVERY_API_URL"] = base_url
    at = AppTest.from_file(os.path.join(PROJECT_DIR, "frontend.py"), default_timeout=90)
    at.run()
    pages = list(at.sidebar.radio[0].options)

    def page_check(page):
        def check():
            at.sidebar.radio[0].set_value(page).run()
            problems = [str(e.value) for e in at.exception] + [str(e.value) for e in at.error]
            return not problems, "renders without errors" if not problems else "; ".join(problems)[:300]
        return check

    for page in pages:
        run_check(results, f"Streamlit page: {page}", page_check(page))

    def click(label, page, success_text):
        def check():
            at.sidebar.radio[0].set_value(page).run()
            buttons = [b for b in at.button if b.label == label]
            if not buttons:
                return False, f"button '{label}' not found"
            buttons[0].click().run()
            messages = [str(s.value) for s in at.success]
            ok = any(success_text in m for m in messages) and not at.exception
            return ok, "; ".join(messages)[:200] or "no success message"
        return check

    run_check(results, "Route Planner: calculate route",
              click("Calculate shortest route", "Route Planner", "Shortest route"))
    run_check(results, "Testing page: run 7 cases",
              click("Run the 7 required test cases", "Testing", "All 7 test cases passed"))
    return results


def print_report(results):
    width = max(len(r["Check"]) for r in results)
    for r in results:
        print(f"[{r['Result']:4}] {r['Check']:<{width}}  {r['Detail']}")
    counts = {k: sum(1 for r in results if r["Result"] == k) for k in ("PASS", "FAIL", "SKIP")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
    return counts


def main(argv):
    skip_ui = "--skip-ui" in argv
    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "integration.db")
        log_path = os.path.join(tmp, "api.log")
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        client = ui.ApiClient(base_url)
        try:
            proc, log = start_api(port, db_path, log_path)
        except OSError as exc:
            print(f"Could not start the API: {exc}")
            return 1
        try:
            try:
                wait_until_up(client, proc, log_path)
            except RuntimeError as exc:
                print(f"[FAIL] API startup  {exc}")
                return 1
            print(f"API running at {base_url} (temporary database)\n")
            results = workflow_checks(client)
            if not skip_ui:
                results += streamlit_checks(base_url)
            counts = print_report(results)
            return 1 if counts["FAIL"] else 0
        finally:
            stop_api(proc, log)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
