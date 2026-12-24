"""Synthetic end-to-end evidence checks; never use a live camera."""
import io
import json
import time
from PIL import Image
from fastapi.testclient import TestClient
from board.pinesight_sdk import Evidence, encode_packet
from board.fall_core import MotionSigns
from board.caremotion import CareMotion
from tools.care_smoke import body,check_evidence
import server


def test_exact_window():
    check_evidence()


def test_label_edges_without_waiting_for_confirmation():
    m=MotionSigns()
    def feed(label,t): return m.observe(dict(state='ready',label=label),t)
    assert feed('fallen',0)[0]=='motion_low'
    assert not feed('fallen',.1)
    assert feed('falling',.2)[0]=='motion_falling'
    assert not feed('normal',.3) and not feed('fallen',.4)
    assert not feed('normal',.5) and not feed('normal',1.6)
    assert feed('fallen',1.7)[0]=='motion_low'


def test_static_boundary_and_rearming():
    o=CareMotion(False)
    for i in range(650):
        t=i/10
        row=o.process([body(not 310<=i<320)],t)
        expected=[k for at,k in ((15,'posture_warning'),(30,'long_posture'),(47,'posture_warning'),(62,'long_posture')) if t>=at]
        assert [e['kind'] for e in row['events'] if e['kind']!='possible_fall']==expected


def test_proof_only_for_current_session(monkeypatch,tmp_path):
    bridge=server.Bridge();bridge.fall.enabled=False
    sharing=server.Sharing();sharing.host='127.0.0.1:8732';sharing.code='single';sharing.until=time.monotonic()+100
    monkeypatch.setattr(server,'DB',tmp_path/'test.db')
    monkeypatch.setattr(server,'cam',bridge);monkeypatch.setattr(server,'share',sharing)
    proof=Evidence()
    def feed(eid,kind):
        e=dict(id=eid,kind=kind,source='cam_sign' if kind=='motion_low' else 'rules',at=eid,age=0)
        frame=Image.new('RGB',(640,480),'orange')
        for i in range(30):proof.capture(frame,dict(tracks=[{}],events=[e] if i==29 else []),True)
        for i in range(5 if kind=='motion_low' else 1):
            packet=proof.attach(encode_packet(frame,dict(app='caremotion',care=dict(events=[e]))))
            head,jpeg=packet[4:].split(b'\n',1)
            bridge.accept(json.loads(head),jpeg)
            assert '_evidence' not in bridge.meta
            handle=bridge.meta['care']['events'][0]['proof']
            assert handle['received']==((i+1)*6 if kind=='motion_low' else 1)
        return '/api/care/proof/'+handle['key']+'/'
    base='http://127.0.0.1:8731'; phone='http://'+sharing.host
    with TestClient(server.app,base_url=base,client=('127.0.0.1',12345)) as c:
        a=feed(1,'motion_low')
        assert c.get(phone+a+'29').status_code==403
        assert c.post(phone+'/api/pair',headers={'Origin':phone},json={'code':'single'}).status_code==200
        assert c.get(phone+a+'29').status_code==404
        assert c.get(a+'29').status_code==200
        b=feed(2,'motion_low')
        for i in range(30):
            response=c.get(phone+b+str(i))
            assert response.headers['cache-control']=='no-store'
            assert Image.open(io.BytesIO(response.content)).size==(320,240)
        assert c.get(b+'30').status_code==404
        d=feed(3,'long_posture')
        assert c.get(d+'0').status_code==200 and c.get(d+'1').status_code==404
        sharing.until=0
        assert c.get(phone+b+'0').status_code==403
        bridge.clear('waiting')
        assert c.get(b+'0').status_code==404 and not bridge.proof.entries
