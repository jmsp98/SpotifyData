"""Focused tests for the synthetic browser benchmark."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import benchmark_dashboard_browser as benchmark


def test_worker_refuses_direct_invocation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DASHBOARD_BENCHMARK_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="orchestrator"):
        benchmark._worker("cold", "desktop")


def test_existing_output_is_not_overwritten(tmp_path):
    output = tmp_path / "result.json"
    output.write_text("do not overwrite")
    with pytest.raises(FileExistsError):
        benchmark.main(["--sizes", "1000", "--repeats", "1", "--json-out", str(output)])
    assert output.read_text() == "do not overwrite"


@pytest.mark.skipif(
    os.environ.get("RUN_BROWSER_TESTS") != "1", reason="Browser tests are opt-in"
)
def test_synthetic_browser_campaign(tmp_path):
    """Exercise both cache states and viewports in independent subprocesses."""
    output = tmp_path / "results.json"
    subprocess.run(
        [
            sys.executable,
            str(benchmark.ROOT / "scripts/benchmark_dashboard_browser.py"),
            "--sizes",
            "1000",
            "--repeats",
            "1",
            "--json-out",
            str(output),
        ],
        cwd=tmp_path,
        check=True,
        timeout=180,
    )
    result = json.loads(output.read_text())
    runs = result["sizes"]["1000"]["runs"]
    assert [(run["viewport"], run["kind"]) for run in runs] == [
        ("desktop", "cold"),
        ("desktop", "warm"),
        ("mobile", "cold"),
        ("mobile", "warm"),
    ]
    for run in runs:
        assert run["sample"]["records_all"] + run["sample"]["overlong_records"] == 1000
        assert run["blocked_external_requests"] >= 2
        assert set(run["timings_s"]) == {
            "navigation_home",
            "library_first",
            "songs_first",
            "next_page",
            "previous_page",
            "search_no_match",
        }
        assert all(value > 0 for value in run["timings_s"].values())
