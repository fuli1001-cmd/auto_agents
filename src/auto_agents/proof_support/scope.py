"""One goal-bound necessity receipt, shared by routing, planning and review."""
import json
from pathlib import Path
import re

from .store import digest
from .types import RepairBlocked

POLICY = 'goal-scope-v2'


def read_json(root, relative):
    root, path = Path(root).resolve(), Path(root) / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise RepairBlocked('scope_evidence', '范围依据引用了当前工作流以外的文件。')
    from ..io_utils import read_json as read_control_json
    return read_control_json(path)


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}', value):
        raise RepairBlocked('scope_identity', '无法确认当前任务的身份，已保留执行现场。')
    return value


def failure_condition(value):
    if isinstance(value, dict):
        return {k: failure_condition(v) for k, v in value.items() if k not in {
            'timestamp', 'at', 'attempt', 'created_at', 'updated_at', 'pid', 'start_ticks'}}
    if isinstance(value, list):
        return [failure_condition(item) for item in value]
    if isinstance(value, str):
        return re.sub(r'/tmp/[^\s]+|0x[0-9a-f]+', '<ephemeral>', value)
    return value


def context(target, payload):
    """Read goal/ownership from durable state, never the model's issue summary."""
    invocation = payload.get('invocation', {})
    session = invocation.get('session_id')
    project = str(Path(payload['project']).resolve())
    workflow = invocation.get('workflow_id') or ''
    prefix = '.auto-agents/state/'
    if session:
        state = read_json(target, prefix + f'sessions/{safe_id(session)}/session_state.json')
        workflow = state.get('workflow_id') or workflow
        if workflow:
            try:
                tree = read_json(target, prefix + f'workflows/{safe_id(workflow)}/workflow.json')
            except FileNotFoundError:
                tree = None
            if tree and tree.get('root', {}).get('kind') in ('collab', 'fix', 'provider_resolve'):
                session = safe_id(tree['root']['native_id'])
                state = read_json(target, prefix + f'sessions/{session}/session_state.json')
            elif tree and tree.get('root', {}).get('kind') == 'run':
                return context(target, {**payload, 'invocation': {
                    **invocation, 'session_id': '', 'run_id': safe_id(tree['root']['native_id']), 'workflow_id': workflow}})
        goal = state.get('goal', '')
        subject = 'session:' + safe_id(session)
    else:
        state = read_json(target, prefix + 'run_state.json')
        run = safe_id(invocation.get('run_id') or state.get('run_id'))
        if state.get('run_id') != run:
            raise RepairBlocked('scope_identity', '保存的执行记录属于另一项任务。')
        # Accepted task contracts are the durable goal for run entrypoints.
        tasks = [{**{k: task.get(k) for k in ('title', 'description', 'acceptance')},
                  'task_id': task.get('task_id') or task.get('id')}
                 for task in state.get('tasks', [])]
        spec = str(state.get('resume_context', {}).get('spec_file') or 'spec.md')
        relative = Path(spec)
        if relative.is_absolute():
            try: relative = relative.relative_to(project)
            except ValueError: relative = Path('__unavailable_spec__')
        path = Path(target) / relative
        spec_goal = ''
        if (relative.suffix in ('.md', '.txt', '.rst') and path.is_file() and not path.is_symlink()
                and path.resolve().is_relative_to(Path(target).resolve()) and path.stat().st_size <= 4 * 1024 * 1024):
            spec_goal = path.read_text()
        goal = state.get('goal') or spec_goal or (json.dumps(tasks, ensure_ascii=False) if tasks else '')
        subject = 'run:' + run
        from ..scope_decisions import Decisions
        goal = Decisions(target).original_goal({'project': project, 'subject': subject, 'workflow_id': workflow}) or goal
    if not goal:
        raise RepairBlocked('scope_goal_missing', '无法从原任务记录确认目标，暂不扩大修复范围。')
    from .incidents import resolve_subject, observation as failure_observation
    state, operation = resolve_subject(target, state, workflow)
    operation = operation or subject
    owner = {'project': project, 'subject': subject, 'workflow_id': workflow}
    observation, incident = failure_observation(state, owner, operation)
    if payload.get('error') and not observation:
        observation = {'exception': failure_condition(payload['error'])}
    from ..scope_decisions import Decisions
    approvals = Decisions(target).approvals(owner)
    from .incidents import condition
    current_condition = condition(observation['failure'], incident['phase']) if incident and 'failure' in observation else observation
    return {'policy': POLICY, 'owner': owner, 'original_goal': goal,
            'approved_changes': approvals, 'goal_version': digest([goal, approvals]),
            'blocker': {'operation': operation, 'boundary': payload.get('boundary', {}).get('kind', 'workflow'),
                        'condition': digest(current_condition),
                        'incident_id': incident['identity'] if incident else digest([owner, observation])},
            'incident': incident, 'observation': observation}
