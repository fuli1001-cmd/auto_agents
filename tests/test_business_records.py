"""Behavioral tests for project-owned state."""
from pathlib import Path
from types import SimpleNamespace
import ast
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import pytest
from auto_agents.business_state import BusinessStore, BusinessStateError, bind_model, read_projection, save_model, migrate
from auto_agents.business_calls import provider
from auto_agents.models import AgentRequest, AgentResult, ExecutionConfig
def test_business_state_is_local_and_rejects_stale_writes(tmp_path):
    store = BusinessStore(tmp_path)
    value = {'session_id': 's', 'mode': 'collab', 'status': 'paused', 'goal': 'original'}
    reference = store.save('sessions/s/session_state.json', value)
    first = store.get('sessions/s/session_state.json')
    second = store.get('sessions/s/session_state.json')
    store.save('sessions/s/session_state.json', {**first, 'status': 'executing'}, first.reference)
    with pytest.raises(BusinessStateError, match='changed'):
        store.save('sessions/s/session_state.json', {**second, 'goal': 'replacement'}, second.reference)
    assert store.path == tmp_path / '.auto-agents/state/business.sqlite3'
    assert store.get('sessions/s/session_state.json')['goal'] == 'original'

def test_provider_receipt_prevents_duplicate_dispatch(tmp_path):
    owner = SimpleNamespace(project_root=tmp_path)
    request = AgentRequest('implement', 'deep', 'original task', tmp_path, tmp_path / 'output', purpose='fix', attempt_id='attempt-1', usage_context={'workflow_kind': 'fix', 'subject_id': 's'})
    calls = []

    def execute(request):
        calls.append(request)
        return AgentResult(True, ['fake'], request.output_path, summary='done')
    assert provider(owner, request, execute).ok
    assert provider(owner, request, execute).ok
    assert len(calls) == 1

def test_unconfirmed_external_call_blocks_other_calls(tmp_path):
    store = BusinessStore(tmp_path)
    store.reserve('original', 's', 'implement', model=True)
    with pytest.raises(BusinessStateError, match='Reconcile'):
        store.reserve('replacement', 's', 'implement', model=True)
    assert len(store.pending()) == 1

def test_local_migration_preserves_cancelled_and_unknown_calls(tmp_path):
    project = tmp_path / 'project'
    state = project / '.auto-agents/state'
    state.mkdir(parents=True)
    control = tmp_path / 'legacy'
    control.mkdir()
    value = {'session_id': 'original', 'mode': 'collab', 'status': 'blocked', 'goal': 'approved goal', 'current_attempt': 28, 'authorization_policy': {'scope': 'original'}}
    raw = json.dumps(value, sort_keys=True).encode()
    identity = hashlib.sha256(raw).hexdigest()
    folder = control / 'kernel-objects' / identity[:2]
    folder.mkdir(parents=True)
    (folder / identity).write_bytes(raw)
    snapshot = {'project': str(project), 'projections': {'session:original': {'blob': identity}}, 'tasks': {'business': {'contract': {'kind': 'collab', 'parent_task': 'original'}}}, 'commands': {'cancelled': {'operation_key': 'cancelled', 'task_id': 'business', 'model_call': True, 'phase': 'route', 'status': 'finished', 'outcome': {'kind': 'cancelled', 'reason': 'User cancelled', 'details': {}}}, 'unknown': {'operation_key': 'unknown', 'task_id': 'business', 'model_call': True, 'phase': 'route', 'status': 'unknown'}}}
    with sqlite3.connect(control / 'control.sqlite3') as db:
        db.executescript('CREATE TABLE kernel_streams(id TEXT,snapshot TEXT);CREATE TABLE kernel_bindings(project TEXT,stream TEXT);CREATE TABLE kernel_project_heads(project TEXT,kind TEXT,name TEXT);')
        db.execute('INSERT INTO kernel_streams VALUES(?,?)', ('stream', json.dumps(snapshot)))
        db.execute('INSERT INTO kernel_bindings VALUES(?,?)', (str(project), 'stream'))
    marker = state / 'recovery-kernel.json'
    marker.write_text(json.dumps({'project': str(project), 'control_root': str(control)}))
    before = (control / 'control.sqlite3').read_bytes()
    report = migrate(project, check=True)
    assert report['pending_calls'] == 1 and marker.exists()
    assert (control / 'control.sqlite3').read_bytes() == before
    report = migrate(project)
    assert report['status'] == 'migrated' and (not marker.exists())
    assert BusinessStore(project).get('sessions/original/session_state.json') == value
    pending = BusinessStore(project).pending()
    assert len(pending) == 1 and pending[0]['id'] == 'unknown'
    assert (Path(report['backup']) / 'control.sqlite3').exists()

def test_business_record_corruption_is_rejected(tmp_path):
    store = BusinessStore(tmp_path)
    store.save('sessions/s/session_state.json', {'goal': 'original'})
    with store.connect() as db:
        db.execute("UPDATE records SET payload='{}'")
    with pytest.raises(BusinessStateError, match='checksum'):
        store.get('sessions/s/session_state.json')

@pytest.mark.parametrize('physical_failure', [False, True])
@pytest.mark.parametrize('repair_scope', ['', 'target_project', 'execution_environment'])
def test_browser_content_prerequisite_stays_failed_without_hiding_real_infrastructure(physical_failure, repair_scope):
    from auto_agents.gates import classify_reported_infrastructure_failure, extract_failure_info
    from auto_agents.models import CommandResult, GateResult
    marker = 'AUTO_AGENTS_INFRA_FAILURE id=browser_verification_infrastructure_failed capability=chrome contract=cdp-v1' + (f' repair_scope={repair_scope}' if repair_scope else '') + ': '
    output = 'FAIL src/e2e/page.test.ts > approved prototype\n' + marker + 'Timed out waiting for expression: document.querySelectorAll(".card").length === 3\n'
    if physical_failure:
        output += marker + 'Browser launch attempt 3/3 failed\n'
    result = CommandResult(command='vitest run page.test.ts', ok=False, returncode=1, stderr=output)
    classify_reported_infrastructure_failure(result)
    info = extract_failure_info(GateResult(ok=False, commands=[result]))
    assert result.ok is False and result.returncode == 1
    infrastructure = physical_failure or repair_scope == 'execution_environment'
    assert result.infrastructure_error is infrastructure
    assert info.comparable is (not infrastructure)
    if not infrastructure:
        assert info.failure_ids == ['src/e2e/page.test.ts > approved prototype']
