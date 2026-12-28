import importlib.util
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from main import app
from routes.analytics import clusters

client = TestClient(app)


def _cluster_script():
    path = Path(__file__).parent.parent / "scripts" / "cluster_and_cache.py"
    spec = importlib.util.spec_from_file_location("cluster_and_cache", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_refresh_starts_the_job_and_frees_the_slot_afterwards():
    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")) as run:
        resp = client.post("/api/analytics/clusters/refresh")

    assert resp.json()["status"] == "started"
    run.assert_called_once()
    assert clusters._refresh_running is False


def test_a_second_refresh_while_one_runs_starts_nothing(monkeypatch):
    monkeypatch.setattr(clusters, "_refresh_running", True)
    with patch("subprocess.run") as run:
        resp = client.post("/api/analytics/clusters/refresh")

    assert resp.json()["status"] == "already_running"
    run.assert_not_called()


def test_a_crashing_job_still_frees_the_slot():
    with patch("subprocess.run", side_effect=RuntimeError("boom")):
        client.post("/api/analytics/clusters/refresh")

    assert clusters._refresh_running is False


def test_write_cache_replaces_the_file_in_one_step(tmp_path):
    script = _cluster_script()
    target = tmp_path / "state.json"

    script.write_cache({"v": 1}, target)
    script.write_cache({"v": 2}, target)

    assert json.loads(target.read_text()) == {"v": 2}
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]


def test_a_failed_write_leaves_the_old_cache_untouched(tmp_path):
    script = _cluster_script()
    target = tmp_path / "state.json"
    script.write_cache({"v": 1}, target)

    with patch.object(script.json, "dump", side_effect=OSError("disk full")):
        with pytest.raises(OSError):
            script.write_cache({"v": 2}, target)

    assert json.loads(target.read_text()) == {"v": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]
