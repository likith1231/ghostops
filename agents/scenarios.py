"""
GhostOps demo scenarios
=======================

Failure contexts for the demo incidents, built from a frozen copy of sample-app/
*with its intentional bugs* (agents/scenario_data/buggy_sample_app). The live
sample-app/ is what GhostOps patches: once a fix PR changes it, the scenarios
would have nothing left to fix, so CI (pytest and the e2e smoke test) would fail
on every fix PR. The validated fix is still opened as a PR against sample-app/:

* B1 ``leak_context()`` — /leak in sample-app/app.py keeps 10 MiB per request.
* C4 ``ci_context()``   — multiply() in sample-app/math_utils.py fails its test.
* A1 ``exception_context()`` — display_name() in sample-app/user_service.py
  raises on an empty upstream payload.
"""

from __future__ import annotations

import atexit
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_SNAPSHOT = Path(__file__).resolve().parent / "scenario_data" / "buggy_sample_app"


def _materialise_snapshot() -> Path:
    """Copy the frozen buggy sample app to a temp repo root (files are stored as *.fixture
    so pytest never collects them)."""
    root = Path(tempfile.mkdtemp(prefix="ghostops-scenarios-"))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    app = root / "sample-app"
    app.mkdir()
    for f in _SNAPSHOT.iterdir():
        shutil.copy(f, app / f.name.removesuffix(".fixture"))
    return root


ROOT = _materialise_snapshot()


def _read(*paths: str) -> dict[str, str]:
    return {p: (ROOT / p).read_text(encoding="utf-8") for p in paths}


def leak_context() -> dict:
    """The live alert's context, with representative logs and metrics."""
    return {
        "alert_type": "memory_high",
        "logs": [
            '10.244.0.1 - - "GET /leak HTTP/1.1" 200 -',
            '10.244.0.1 - - "GET /leak HTTP/1.1" 200 -',
            '10.244.0.1 - - "GET /leak HTTP/1.1" 200 -',
            '10.244.0.1 - - "GET /health HTTP/1.1" 200 -',
        ],
        "metrics": {
            "container_memory_working_set_bytes": [
                {"ts": "t-60s", "value": 27_000_000},
                {"ts": "t-30s", "value": 80_000_000},
                {"ts": "t", "value": 118_000_000},
            ],
            "container_spec_memory_limit_bytes": [{"ts": "t", "value": 134_217_728}],
        },
        "source_files": _read("sample-app/app.py", "sample-app/test_app.py"),
        "past_incidents": [],
    }


def ci_context() -> dict:
    """Run the failing test for real and hand its output to the agents."""
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "test_math_utils.py", "-v", "--tb=short", "-p", "no:cacheprovider"],
        cwd=ROOT / "sample-app", capture_output=True, text=True,
    )
    print(run.stdout)
    return {
        "alert_type": "ci_failure",
        "logs": ["$ pytest sample-app/test_math_utils.py -v", *run.stdout.splitlines()[-25:]],
        "metrics": {},
        "source_files": _read("sample-app/math_utils.py", "sample-app/test_math_utils.py"),
        "past_incidents": [],
    }


def exception_context() -> dict:
    """Trigger the unhandled exception for real and hand its traceback to the agents."""
    run = subprocess.run(
        [sys.executable, "-c", "from user_service import display_name; display_name(None)"],
        cwd=ROOT / "sample-app", capture_output=True, text=True,
    )
    return {
        "alert_type": "app_exception",
        # Repo-relative paths: absolute ones would leak the host's layout into PRs and the knowledge base.
        "logs": [
            '10.244.0.1 - - "GET /api/user/profile HTTP/1.1" 500 -',
            *run.stderr.replace(f"{ROOT}/", "").splitlines(),
        ],
        "metrics": {},
        "source_files": _read("sample-app/user_service.py", "sample-app/test_user_service.py"),
        "past_incidents": [],
    }


SCENARIOS = {
    "b1": ("Memory leak -> OOM", leak_context),
    "c4": ("CI test failure", ci_context),
    "a1": ("Unhandled exception (null safety)", exception_context),
}
