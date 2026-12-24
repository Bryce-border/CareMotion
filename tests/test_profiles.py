import json
from pathlib import Path

from board import profiles

def configure_test(monkeypatch,tmp_path):
    monkeypatch.setattr(profiles,'STORE',tmp_path/'store')
    profiles.STORE.mkdir()
    monkeypatch.setattr(profiles,'installed',lambda engine: True)
    monkeypatch.setattr(profiles,'harness_active',lambda: False)

def test_edge_apply_undo_and_revision_guard(monkeypatch,tmp_path):
    configure_test(monkeypatch,tmp_path)
    initial=profiles.handle({'target':'edge','op':'read'})
    changed={'engine':'objects','confidence':65,'interval':3,'target':'people','draw':True}
    applied=profiles.handle({'target':'edge','op':'apply','rev':initial['rev'],'changes':changed})
    assert applied['profile']==changed and applied['undo']
    try:
        profiles.handle({'target':'edge','op':'apply','rev':initial['rev'],'changes':changed})
    except profiles.Invalid:
        pass
    else:
        raise AssertionError('stale revision must be rejected')
    restored=profiles.handle({'target':'edge','op':'undo','rev':applied['rev']})
    assert restored['profile']==profiles.DEFAULT

def test_o5_only_changes_frontend_and_never_returns_secret(monkeypatch,tmp_path):
    configure_test(monkeypatch,tmp_path)
    path=tmp_path/'o5.json'
    original={'foreground':{'protocolVersion':5,'mode':'omni','voice':'builtin:zh-female-calm','taskPrompt':'existing persona'},
              'backend':{'provider':'keep-me','apiKey':'super-secret-test-value'},'tools':['keep-tool']}
    path.write_text(json.dumps(original),encoding='utf-8')
    monkeypatch.setattr(profiles,'OFFICIAL',path)
    monkeypatch.setattr(profiles,'TEMPLATE',tmp_path/'missing-template.json')
    initial=profiles.handle({'target':'o5','op':'read'})
    change={'mode':'keep','voice':'keep','preset':'kitchen','note':''}
    applied=profiles.handle({'target':'o5','op':'apply','rev':initial['rev'],'changes':change})
    saved=json.loads(path.read_text(encoding='utf-8'))
    assert saved['backend']==original['backend'] and saved['tools']==original['tools']
    assert 'existing persona' in saved['foreground']['taskPrompt']
    assert 'super-secret-test-value' not in json.dumps(applied)
    assert 'apiKey' not in json.dumps(applied)
    undone=profiles.handle({'target':'o5','op':'undo','rev':applied['rev']})
    assert undone['undo']
    saved=json.loads(path.read_text(encoding='utf-8'))
    assert saved['foreground']['taskPrompt']=='existing persona'
    assert saved['backend']==original['backend']


def test_original_harness_roundtrip_and_guards(monkeypatch,tmp_path):
    import pytest
    configure_test(monkeypatch,tmp_path)
    active = tmp_path/'o5.json'
    default = tmp_path/'default.json'
    monkeypatch.setattr(profiles,'OFFICIAL',active)
    monkeypatch.setattr(profiles,'TEMPLATE',default)
    default.write_text(json.dumps({'foreground':{'protocolVersion':'5','mode':'omni'}}))
    raw=json.dumps({'foreground':{'protocolVersion':'5','taskPrompt':'锅仔'},
        'tools':{'custom':{'http':[{'name':'cooker_recipe'},{'name':'cooker_step'}]}},
        'background':{'apiKey':'dummy-no-export','enabled':True}}).encode()
    active.write_bytes(raw)
    template=default.read_bytes()
    def read():return profiles.handle(dict(target='o5',op='read'))
    def swap(mode):return profiles.handle(dict(target='o5',op='apply',rev=read()['rev'],changes={'harnessProfile':mode}))
    assert read()['profile']=='cooker'
    monkeypatch.setattr(profiles,'harness_active',lambda:True)
    with pytest.raises(profiles.Invalid):swap('official')
    monkeypatch.setattr(profiles,'harness_active',lambda:False)
    status=swap('official')
    assert status['profile']=='official' and status['savedCooker'] and not active.exists()
    assert profiles.parked().read_bytes()==raw and 'dummy-no-export' not in json.dumps(status)
    active.write_bytes(template)
    with pytest.raises(profiles.Invalid):swap('cooker')
    with pytest.raises(profiles.Invalid):swap('official')
    assert profiles.parked().read_bytes()==raw and active.read_bytes()==template
    active.unlink()
    assert swap('cooker')['profile']=='cooker'
    assert not profiles.parked().exists() and active.read_bytes()==raw and default.read_bytes()==template
