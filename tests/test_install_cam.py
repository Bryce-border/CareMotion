from types import SimpleNamespace
import subprocess
import pytest
from tools import install_cam


@pytest.fixture
def fake_ssh(monkeypatch, tmp_path):
    for name in ('fall_detector.onnx','fall_detector.onnx.data'):
        (tmp_path/name).write_bytes(b'test fixture')
    monkeypatch.setenv('PINE_FALL_MODELS',str(tmp_path))
    monkeypatch.setattr(install_cam.shutil,'which',lambda name:name)
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        assert 'StrictHostKeyChecking=yes' in args and 'BatchMode=yes' in args
        assert kwargs['check'] and not kwargs.get('shell')
        return SimpleNamespace(stdout=b'/root/pinesight-v3-stage.TmP023\n')
    return calls,run


def test_offline_and_verified_install(fake_ssh):
    calls,run=fake_ssh
    install_cam.deploy('192.0.2.10',True,run)
    assert not calls
    install_cam.deploy('192.0.2.10',False,run)
    assert sum(c[0]=='scp' for c in calls)==28
    assert all(any(v.startswith('root@192.0.2.10') for v in c) for c in calls)
    assert calls[-2][-1]=="sh '/root/pinesight-v3-stage.TmP023/deploy-v3.sh' '/root/pinesight-v3-stage.TmP023' 'all'"
    assert calls[-1][-1].startswith('rm -f ') and 'rm -rf' not in calls[-1][-1]


def test_bad_stage_no_upload(fake_ssh):
    calls,run=fake_ssh
    def malformed(*args,**kwargs):
        run(*args,**kwargs)
        return SimpleNamespace(stdout=b'/root/elsewhere')
    with pytest.raises(ValueError):install_cam.deploy('192.0.2.10',runner=malformed)
    assert len(calls)==1


def test_incomplete_upload_is_not_deployed(fake_ssh):
    calls,run=fake_ssh
    def abort(args,**kwargs):
        result=run(args,**kwargs)
        if args[0]=='scp': raise subprocess.CalledProcessError(1,args)
        return result
    with pytest.raises(subprocess.CalledProcessError):install_cam.deploy('192.0.2.10',runner=abort)
    assert len(calls)==3 and calls[-1][0]=='scp'
