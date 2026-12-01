"""Launch and ownership checks across the installed process boundary, without accounts."""

from pathlib import Path
import sys
from auto_agents.config import save_project_config
from auto_agents.models import ProjectConfig, ProviderConfig, SMART_TIMEOUT_PROGRESS_PROTOCOL
from auto_agents.control.workspace import git
from test_control_engine import project


ENGINE=Path(__file__).resolve().parents[1]


def native_fixture(tmp_path):
    root=project(tmp_path)
    (root/'fixture_provider.py').write_text('''import json,os,sys
prompt=sys.stdin.read()
phase=os.environ['AUTO_AGENTS_STAGE']
if phase in {'classify','diagnose','implement','review'}:
 assert 'repository_map' in prompt
if phase=='diagnose':result={'action':'need_user','question':'Confirm the fixture goal'}
elif phase=='classify':result={'decision':'need_user','question':'Confirm the fixture issue'}
else:result={'questions':['Confirm the fixture goal']}
print(json.dumps(result))
''')
    git(root,'add','fixture_provider.py')
    git(root,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','local provider fixture')
    config=ProjectConfig('fixture')
    config.repo_map.enabled=True
    config.providers={'fixture':ProviderConfig(kind='shell',binary=sys.executable,
        extra_args=['./fixture_provider.py'],progress_protocol=SMART_TIMEOUT_PROGRESS_PROTOCOL)}
    config.active_provider='fixture'
    save_project_config(root,config)
    return root
