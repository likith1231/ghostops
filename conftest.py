"""Test-wide setup: no test may touch the real knowledge base.

Runs before any test module imports ``agents.knowledge_base``, which reads
GHOSTOPS_DB_PATH at import time.
"""

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="ghostops-tests-")
os.environ["GHOSTOPS_DB_PATH"] = os.path.join(_tmp, "incidents.db")
os.environ["GHOSTOPS_DISABLE_WATCHER"] = "1"  # tests drive verification.tick() themselves


import pytest  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "real_sandbox: let the pipeline run regression tests in the real Docker sandbox")


@pytest.fixture(autouse=True)
def _no_regression_sandbox(request, monkeypatch):
    """Unit tests fake the sandbox; the regression-test proof would run it for real. Opt in with
    @pytest.mark.real_sandbox (the end-to-end tests do)."""
    if request.node.get_closest_marker("real_sandbox"):
        return
    try:
        from agents import crew
    except Exception:  # noqa: BLE001 - modules that never import the pipeline
        return
    monkeypatch.setattr(crew, "run_replay", lambda *a, **k: {"verdict": "not_applicable", "summary": "faked in unit tests"})
    monkeypatch.setattr(
        crew,
        "verify_regression_test",
        lambda *a, **k: {"path": "x", "content": "", "source": "fake", "failed_before": False, "passed_after": False, "verified": False},
    )


_FIXTURES = os.path.join(os.path.dirname(__file__), "agents", "tests", "fixtures", "buggy_sample_app")


@pytest.fixture(scope="session")
def _buggy_repo(tmp_path_factory):
    """A frozen copy of the sample app *with its intentional bugs*.

    The scenarios and their tests need a known-buggy app to prove a fix works. The live
    ``sample-app/`` is what GhostOps patches, so once a fix PR is merged it stops being buggy
    and those tests would fail for every later PR. Tests use this snapshot instead.
    """
    import shutil

    root = tmp_path_factory.mktemp("buggy_repo")
    app = root / "sample-app"
    app.mkdir()
    for name in os.listdir(_FIXTURES):
        shutil.copy(os.path.join(_FIXTURES, name), app / name.removesuffix(".fixture"))
    return root


@pytest.fixture(autouse=True)
def _scenarios_use_buggy_snapshot(_buggy_repo, monkeypatch):
    try:
        from agents import scenarios
    except Exception:  # noqa: BLE001
        return
    monkeypatch.setattr(scenarios, "ROOT", _buggy_repo)
