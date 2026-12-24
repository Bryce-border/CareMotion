"""No camera, display or real network traffic."""
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import pytest
from PIL import Image
from tools.care_smoke import trajectory
from board.cam_lstm import BoardMotion
from board.caremotion import CareMotion
from fall_vision import weights_dir


@pytest.fixture
def ui(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'board'))
    import caremotion_main as cm
    return cm


def test_slow_jpeg_drops_superseded_output_not_analysis(ui,monkeypatch):
    entered=threading.Event();release=threading.Event();done=threading.Event()
    sent=[]; shells=[]
    def send(frame,info):
        sent.append((frame.getpixel((0,0))[0],info['id']))
        if len(sent)==1:
            entered.set();release.wait(2)
        else:
            done.set()
    def screen(*args,**kwargs):
        shells.append(args[2]);return Image.new('RGB',(640,480),'white')
    monkeypatch.setattr(ui,'screen',screen)
    worker=ui.OutputWorker({18:None},SimpleNamespace(connected=True,send=send),False)
    def push(i):
        worker.submit(Image.new('RGB',(640,480),(i,0,0)),{'draw':False,'id':i},'test','auto',False,'',False)
    try:
        push(1)
        assert entered.wait(1)
        assert worker.take() is not None and worker.take() is None
        for i in range(2,15): push(i)
        release.set()
        assert done.wait(1)
        assert sent==[(1,1),(14,14)] and shells==['test']
    finally:
        release.set();worker.close()
    assert not worker.worker.is_alive() and worker.take() is None


def test_exposure_change_invalidates_pending_and_rendering_frames(ui,monkeypatch):
    rendering=threading.Event();release=threading.Event();sent=[]
    def screen(*args,**kwargs):
        rendering.set();release.wait(2);return Image.new('RGB',(640,480))
    monkeypatch.setattr(ui,'screen',screen)
    sink=SimpleNamespace(connected=True,send=lambda frame,info:sent.append(info['id']))
    worker=ui.OutputWorker({18:None},sink,False)
    try:
        for i in [1,2]:
            worker.submit(Image.new('RGB',(640,480)),dict(draw=False,id=i),'x','auto',False,'',False)
            assert rendering.wait(1)
        worker.invalidate();release.set()
        worker.submit(Image.new('RGB',(640,480)),dict(draw=False,id=3),'x','dim',False,'',False)
        until=time.monotonic()+2
        while not sent and time.monotonic()<until:time.sleep(.01)
        assert sent==[3]
    finally:
        release.set();worker.close()


@pytest.mark.parametrize('fps',[8,15,20,25,30])
def test_rapid_drop_vs_gradual_lowering_at_each_rate(pinned_models,fps):
    motion=BoardMotion(weights_dir())
    for duration in (1,3):
        obs=CareMotion(False,motion)
        for i in range(42+duration*fps):
            fraction=max(0.,min(1.,(i-32)/(fps*duration)))
            row=obs.process([trajectory(fraction)],i/fps)
        assert row['fps']==fps
        assert row['boardTemporal']['windowSeconds']==round(29/fps,3)
        assert row['events'][0]['kind']=='motion_falling'
        assert [e['source'] for e in row['events'] if e['kind']!='motion_falling']==(['cam_lstm'] if duration==1 else [])
