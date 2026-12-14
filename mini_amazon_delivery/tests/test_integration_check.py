"""Tests for the logic inside integration_check.py (the server and Streamlit parts need
the full stack and are exercised by running `python integration_check.py` itself)."""
import integration_check as ic
from test_ui_helpers import FakeApi


def test_workflow_checks_all_pass_on_fresh_demo_data(tmp_path):
    api = FakeApi(str(tmp_path / "w.db"))
    api.request("POST", "/demo/reset")  # the real server seeds itself on first start
    results = ic.workflow_checks(api)
    assert len(results) == 10
    failed = [r for r in results if r["Result"] != "PASS"]
    assert not failed, failed


def test_workflow_checks_report_failures_without_raising(tmp_path):
    api = FakeApi(str(tmp_path / "empty.db"))  # no sample data: several checks must fail cleanly
    results = ic.workflow_checks(api)
    assert len(results) == 10
    assert any(r["Result"] == "FAIL" for r in results)
    assert all(r["Detail"] for r in results)


def test_report_counts_and_free_port(capsys):
    counts = ic.print_report([{"Check": "a", "Result": "PASS", "Detail": "x"},
                              {"Check": "b", "Result": "FAIL", "Detail": "y"},
                              {"Check": "c", "Result": "SKIP", "Detail": "z"}])
    assert counts == {"PASS": 1, "FAIL": 1, "SKIP": 1}
    assert "1 passed, 1 failed, 1 skipped" in capsys.readouterr().out
    assert 1024 < ic.free_port() < 65536
