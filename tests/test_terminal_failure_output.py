"""Interactive failures remain readable while machine diagnostics stay complete."""

import json
from pathlib import Path

from auto_agents import bootstrap


def test_business_exception_prints_summary_and_saves_full_diagnostics(
    tmp_path, monkeypatch, capsys
):
    from auto_agents.control import Store as BusinessStore
    from auto_agents.control.engine import Engine
    from auto_agents.control.workspace import Workspaces
    from auto_agents.config import save_project_config
    from auto_agents.models import ProjectConfig
    from test_control_engine import project

    root = project(tmp_path)
    save_project_config(root, ProjectConfig("failure"))
    store = BusinessStore(root)
    source = Workspaces(root, store).snapshot()
    work = store.create_workflow("collab", "Continue original goal", source)
    evidence = {"issue_seed": {"required_behavior": ["retained evidence"] * 500}}

    def failed(*args):
        error = RuntimeError("修复交付检查要求执行不存在的历史测试")
        error.evidence = evidence
        raise error

    monkeypatch.setattr(Engine, "resume", failed)
    assert (
        bootstrap.main(
            [
                "collab",
                "--project",
                str(root),
                "--session",
                work["id"],
            ]
        )
        == 3
    )
    output = capsys.readouterr()
    assert output.out == ""
    assert "执行已停止：修复交付检查要求执行不存在的历史测试" in output.err
    assert "详细诊断：" in output.err and len(output.err) < 1000
    assert "Traceback" not in output.err and "required_behavior" not in output.err
    diagnostics = next(
        (root / ".auto-agents/state/diagnostics").glob("*.json")
    )
    value = json.loads(diagnostics.read_text())
    assert value["evidence"]["exception_type"] == "RuntimeError"
    assert "Traceback" in value["evidence"]["traceback"]
    assert value["evidence"]["cause"] == evidence
    assert value["work_id"] == work["id"]
    assert work["id"] in value["resume_command"]


def test_business_blocker_has_bounded_summary_and_complete_resume_command(tmp_path,monkeypatch,capsys):
    import shlex
    from auto_agents.control import Store as BusinessStore
    from auto_agents.control import cli
    from auto_agents.control.engine import Engine
    from auto_agents.control.workspace import Workspaces
    from auto_agents.config import save_project_config
    from auto_agents.models import ProjectConfig
    from test_control_engine import project

    base=tmp_path/'directory with spaces';base.mkdir()
    root=project(base)
    config=ProjectConfig('failure');save_project_config(root,config)
    store=BusinessStore(root)
    source=Workspaces(root,store).snapshot()
    work=store.create_workflow('collab','Observe existing app',source)
    reason='图片供应商限流，验收停止。'+('完整业务证据。'*100)
    store.transition(work,'BLOCKED',failure={'code':'acceptance','category':'verification',
        'message':reason,'details':{}})
    monkeypatch.setattr(Engine,'resume',lambda self,identity:self.store.work(identity))
    assert cli.main(['collab','--project',str(root),'--session',work['id'],
        '--provider',config.active_provider,'--auto-approve'])==3
    output=capsys.readouterr()
    assert '任务已停止；会话：'+work['id'] in output.out
    line=next(line for line in output.out.splitlines() if line.startswith('恢复命令：'))
    assert shlex.split(line.removeprefix('恢复命令：'))==[
        'auto-agents','collab','--project',str(root),'--session',work['id'],
        '--provider',config.active_provider,'--auto-approve']
    assert '执行已停止：图片供应商限流' in output.err
    assert len(output.err.splitlines()[0])<=410 and reason not in output.err
    diagnostics=next((root/'.auto-agents/state/diagnostics').glob('*.json'))
    assert json.loads(diagnostics.read_text())['message']==reason


def test_explicit_project_fix_recovers_same_contract_after_engine_failure(tmp_path, monkeypatch, capsys):
    from auto_agents.config import save_project_config
    from auto_agents.control import cli
    from auto_agents.control.engine import Engine
    from auto_agents.control.workspace import git
    from auto_agents.models import ProjectConfig
    from test_control_engine import Worker, project

    root = project(tmp_path)
    monkeypatch.setenv("AUTO_AGENTS_ENGINE_SOURCE_ROOT", str(root))
    save_project_config(root, ProjectConfig("explicit-engine-project"))
    original = git(root, "rev-parse", "HEAD")
    worker = Worker()
    monkeypatch.setattr(cli, "Engine", lambda *a, **kw: Engine(*a, transport=worker, **kw))
    step = Engine.step

    def fail_before_write(engine, work, context):
        if work["phase"] == "implement":
            raise RuntimeError("Injected engine fault")
        return step(engine, work, context)

    args = ["fix", "--project", str(root), "--auto-approve", "--json"]
    with monkeypatch.context() as patch:
        patch.setattr(Engine, "step", fail_before_write)
        assert bootstrap.main([*args, "--goal", "Fix this explicitly selected project"]) == 3
    blocked = json.loads(capsys.readouterr().out)
    work = blocked["work"]
    assert work["status"] == "BLOCKED" and work["failure"]["category"] == "engine"
    assert Path(blocked["diagnostics_path"]).is_file()
    assert work["id"] in blocked["resume_command"]
    assert git(root, "rev-parse", "HEAD") == original
    assert [phase for _, phase in worker.calls] == ["classify"]

    assert bootstrap.main([*args, "--session", work["id"]]) == 0
    resumed = json.loads(capsys.readouterr().out)["work"]
    assert resumed["status"] == "COMPLETED" and resumed["contract"] == work["contract"]
    assert [phase for _, phase in worker.calls] == ["classify", "implement", "review"]
    assert (root / "value.py").read_text() == "VALUE = 1\n"
