import asyncio
import io
import time
import json
from PIL import Image
from fastapi.testclient import TestClient
from board.pinesight_sdk import encode_packet
import server


def test_role_sync_is_restricted_and_persists(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DEVICE_PROFILES", tmp_path / "devices.json")

    class Stub:
        returncode = 0

        async def communicate(self, data):
            assert json.loads(data) == {
                "label": "客厅",
                "app": "caremotion",
                "role": "居家观察",
            }
            return b"OK\n", b""

    async def spawn(*args, **kwargs):
        assert args[-1] == "/maixapp/apps/pinesight/hub_profile.py"
        return Stub()

    monkeypatch.setattr(server.asyncio, "create_subprocess_exec", spawn)
    with TestClient(
        server.app, base_url="http://127.0.0.1:8731", client=("127.0.0.1", 12345)
    ) as c:
        h = {"Origin": "http://127.0.0.1:8731"}
        p = {
            "host": server.cam.host,
            "label": "客厅",
            "app": "caremotion",
            "role": "居家观察",
        }
        assert (
            c.post(
                "/api/devices/profile", headers=h, json={**p, "app": "a/b"}
            ).status_code
            == 400
        )
        assert c.post("/api/devices/profile", headers=h, json=p).status_code == 200
        assert c.get("/api/devices").json()["devices"][0] == p


def test_phone_pairing_stream_and_expiry(monkeypatch, tmp_path):
    sharing = server.Sharing()
    cam = server.Bridge()
    monkeypatch.setattr(server, "share", sharing)
    monkeypatch.setattr(server, "cam", cam)
    monkeypatch.setattr(server, "DB", tmp_path / "events.db")
    server.cam.fall.enabled = False
    sharing.host = "127.0.0.1:8732"
    sharing.code = "one-use"
    sharing.until = time.monotonic() + 30
    base = "http://" + sharing.host
    h = {"Origin": base}
    meta = {"app": "caremotion", "care": {"pose": "sitting"}, "motion": 0, "light": 45}
    packet = encode_packet(Image.new("RGB", (640, 480), "teal"), meta)

    async def read():
        reader = asyncio.StreamReader()
        reader.feed_data(packet)
        reader.feed_eof()
        return await server.read_frame(reader)

    info, jpeg = asyncio.run(read())
    assert info == meta
    with TestClient(server.app, base_url=base, headers=h) as c:
        assert c.get("/api/state").status_code == 403
        assert c.post("/api/pair", json={"code": "one-use"}).status_code == 200
        assert c.post("/api/pair", json={"code": "one-use"}).status_code == 403
        cam.accept(info, jpeg)
        assert c.get("/api/state").json()["meta"] == {
            **meta,
            "care": {**meta["care"], "temporal": {"state": "off", "frames": 0}},
        }
        assert c.get("/api/state").json()["consoleVersion"] == "0.8.0"
        assert c.get("/api/state").json()["temporalEnabled"] is False
        assert c.get("/api/state").json()["temporalStatus"] == "off"
        assert c.get("/api/devices").status_code == 200
        assert c.post("/api/devices/profile", json={}).status_code == 403
        assert c.get("/api/events").status_code == 403
        assert c.post("/api/connect", json={}).status_code == 403
        with c.websocket_connect("ws://" + sharing.host + "/stream", headers=h) as ws:
            assert Image.open(io.BytesIO(ws.receive_bytes())).size == (640, 480)
            sharing.until = 0
        assert c.get("/api/state").status_code == 403



def test_extended_read_only_pairing(monkeypatch,tmp_path):
    sharing=server.Sharing()
    monkeypatch.setattr(server,'share',sharing)
    monkeypatch.setattr(server,'DB',tmp_path/'share.db')
    assert not server.ShareConfig().observation
    sharing.host='127.0.0.1:8732'
    sharing.observation=True
    sharing.until=time.monotonic()+1800
    sharing.code='test'
    with TestClient(server.app,base_url='http://127.0.0.1:8731',client=('127.0.0.1',12345)) as c:
        h={'Origin':'http://127.0.0.1:8731'}
        assert c.get('/api/share').json()['left']<=1800
        assert c.post('/api/share/edit',headers=h,json={'allow':True}).status_code==403
        url='http://'+sharing.host
        pair=c.post(url+'/api/pair',headers={'Origin':url},json={'code':'test'})
        assert pair.status_code==200 and 'Max-Age=10800' in pair.headers['set-cookie']
        assert 10798<sharing.until-time.monotonic()<=10800
        assert c.post('/api/share/edit',headers=h,json={'allow':True}).status_code==403
        assert not sharing.can_edit
        assert c.post('/api/share',headers=h,json={'host':''}).status_code==200
        assert not sharing.active() and not sharing.observation and not sharing.session
