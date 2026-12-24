from fastapi.testclient import TestClient
import json
import time

from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server


def test_mobile_config_is_off_by_default_and_edge_only(monkeypatch):
    old=(server.share.host,server.share.session,server.share.until,server.share.can_edit)
    server.share.host='127.0.0.1:8734'
    server.share.session='test-session'
    server.share.until=time.monotonic()+60
    server.share.can_edit=False
    try:
        with TestClient(server.app,base_url='http://127.0.0.1:8734') as client:
            client.cookies.set('pine','test-session')
            origin={'Origin':'http://127.0.0.1:8734'}
            assert client.post('/api/board/edge/read',headers=origin,json={}).status_code==403
            assert client.post('/api/board/o5/read',headers=origin,json={}).status_code==403
            server.share.can_edit=True
            class FakeProcess:
                returncode=0
                async def communicate(self,data):
                    return json.dumps({'rev':'safe-rev','undo':False,'legacy':True,
                      'profile':{'engine':'motion','confidence':45,'interval':3,'target':'all','draw':True},
                      'available':['motion','objects','pose']}).encode(),b''
            async def fake_exec(*args,**kwargs):
                assert args[0]=='ssh'
                assert '/maixapp/apps/pinesight/profiles.py' in args
                return FakeProcess()
            monkeypatch.setattr(server.asyncio,'create_subprocess_exec',fake_exec)
            result=client.post('/api/board/edge/read',headers=origin,json={})
            assert result.status_code==200 and result.json()['available']==['motion','objects','pose']
            assert client.post('/api/board/o5/read',headers=origin,json={}).status_code==403
    finally:
        server.share.host,server.share.session,server.share.until,server.share.can_edit=old
