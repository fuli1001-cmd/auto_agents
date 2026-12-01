"""Public startup always uses the installed business controller."""

import json
import os
from pathlib import Path
import sys
import pytest

from auto_agents.control.policy import FEATURES


def test_invalid_legacy_preview_port_has_a_user_error(tmp_path):
    from types import SimpleNamespace
    from auto_agents.control.project_tools import dispatch

    with pytest.raises(ValueError, match="--port must be between"):
        dispatch(
            SimpleNamespace(
                command="prototype-preview", project=str(tmp_path), port=65536
            )
        )


@pytest.mark.parametrize("launcher", ["script", "module", "console"])
def test_launcher_ignores_retired_installation_and_watcher(tmp_path, launcher):
    import subprocess
    from auto_agents.local_io import digest
    from test_control_engine import project
    from auto_agents.config import save_project_config
    from auto_agents.models import ProjectConfig

    engine = Path(__file__).resolve().parents[1]
    source = tmp_path / "old"
    (source / "src/auto_agents").mkdir(parents=True)
    marker = tmp_path / "called"
    trap = tmp_path / "auto-agents-watch"
    trap.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\n")
    trap.chmod(0o700)
    pointer = tmp_path / "auto-agents/installations" / digest(str(engine))[:24] / "current.json"
    pointer.parent.mkdir(parents=True)
    pointer.write_text(json.dumps({"python": str(trap), "source": str(source), "revision": "old"}))
    root = project(tmp_path)
    save_project_config(root, ProjectConfig("fixture"))
    from auto_agents.control import Store
    store = Store(root)
    work = store.create_workflow("collab", "Retained goal", "source")
    store.transition(work, "READY", context={"children": [work["id"]]})
    cmd = {"script": [sys.executable, str(engine / "auto_agents.py")],
           "module": [sys.executable, "-m", "auto_agents"],
           "console": [sys.executable, "-c", "from auto_agents.bootstrap import main; raise SystemExit(main())"]}[launcher]
    env = {**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
           "PYTHONPATH": str(engine / "src"), "XDG_STATE_HOME": str(tmp_path)}
    result = subprocess.run([*cmd, "collab", "--project", str(root), "--session", work["id"], "--auto-approve", "--json"], env=env,
                            cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert result.returncode == 3, result.stderr
    error = json.loads(result.stdout)["error"]
    assert error["code"] == "work_cycle"
    diagnostic = json.loads(Path(error["details"]["diagnostics_path"]).read_text())
    assert diagnostic["root_id"] == work["id"] and diagnostic["category"] == "engine"
    assert store.work(work["id"])["status"] == "BLOCKED" and not store.operations()
    assert not marker.exists()


def test_capabilities_report_business_modes_without_creating_state(tmp_path, monkeypatch, capsys):
    from auto_agents.control.cli import main

    monkeypatch.chdir(tmp_path)
    assert main(["capabilities", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert set(result["features"]) == set(FEATURES)
    assert set(result["modes"]) == {"collab", "fix", "run", "provider_resolve"}
    assert list(tmp_path.iterdir()) == []


def test_retired_configuration_cannot_authorize_maintenance():
    from auto_agents.models import ProjectConfig
    from auto_agents.validation import validate_project_config_payload

    config = ProjectConfig("example").to_dict()
    config["efforts"]["self_repair"] = "max"
    config["execution"]["supervision"] = {"mode": "auto"}
    assert any("execution.supervision" in error for error in validate_project_config_payload(config))
    with pytest.raises(ValueError, match="execution.supervision"):
        ProjectConfig.from_dict(config)
