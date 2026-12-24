import threading
from types import SimpleNamespace
from PIL import Image
from board.care_review import Review
from board.caremotion import CareMotion


def case(eid=1,kind='possible_fall'):
    return {'events':[{'id':eid,'age':0,'kind':kind}]}


def test_opt_in_only_and_no_old_images():
    calls=[]
    frame=Image.new('RGB',(40,40))
    local=Review(False,lambda *a:calls.append(1))
    local.update(frame,case(),0)
    cloud=Review(True,lambda *a:calls.append(2))
    cloud.update(frame,case(kind='repeated_rise'),0)
    old=case(2);old['events'][0]['age']=3
    cloud.update(frame,old,4)
    cloud.close(); cloud.update(frame,case(3),5)
    assert local.worker is cloud.worker is None and not calls


def test_review_cannot_block_or_clear_event_and_deduplicates():
    started=threading.Event();release=threading.Event()
    def stub(image, stopped):
        started.set();release.wait(2)
        return {'model':'MiniCPM-V','code':'FURNITURE'}
    review=Review(True,stub);frame=Image.new('RGB',(40,40))
    care=case();review.update(frame,care,0)
    assert started.wait(1) and care['events'][0]['review']['state']=='pending'
    review.update(frame,case(2),1)
    assert review.results[2]['state']=='limited'
    release.set();review.worker.join(2)
    care=case();review.update(frame,care,22)
    e=care['events'][0]
    assert e['kind']=='possible_fall' and e['review']['text']=='疑似在床或沙发上休息'
    assert review.count==1


def test_fail_closed_and_quota():
    def fail(*a):raise TimeoutError('do not log')
    review=Review(True,fail);frame=Image.new('RGB',(40,40))
    for i in range(1,14):
        review.update(frame,case(i,'long_posture'),i*50)
        review.worker.join(1)
    assert review.count==12 and review.results[12]=={'state':'error'} and review.results[13]=={'state':'limited'}


def test_tracking_resets_on_jump_but_preserves_rapid_horizontal_transition():
    observer=CareMotion()
    tracker=observer.tracker
    tr=SimpleNamespace(id=1,lost=False)
    tracker.backend=SimpleNamespace(ByteTracker=lambda *a:SimpleNamespace(update=lambda objs:[tr]),Object=lambda *a:None)
    ob={'rect':[25,10,50,100],'score':90,'points':[0]*34}
    assert not tracker.update(ob,0) and ob['trackId']==1
    tr.id=2; ob['rect']=[20,80,145,60]
    assert not tracker.update(ob,.4)
    ob['rect']=[420,80,145,60]
    assert tracker.update(ob,.5)
    observer.process([ob,ob],.7,'stable')
    assert tracker.track_id is None


def test_pose_preference_and_fallback(monkeypatch,tmp_path):
    from pathlib import Path
    import sys
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'board'))
    import vision
    (tmp_path/'yolo11s_pose.mud').touch()
    monkeypatch.setattr(vision,'MODEL_DIR',tmp_path)
    monkeypatch.setattr(vision,'read_local',lambda:vision.DEFAULT.copy())
    calls=[]
    def fake(model,dual_buff):
        calls.append(Path(model).name)
        if len(calls)==1:raise IOError
        return object()
    monkeypatch.setitem(sys.modules,'maix',SimpleNamespace(nn=SimpleNamespace(YOLO11=fake)))
    engine=vision.Engine(force_pose=True);engine.refresh()
    assert calls==['yolo11s_pose.mud','yolo11n_pose.mud'] and engine.model_name=='yolo11n_pose'


def test_only_care_uses_lower_threshold_and_does_not_round_up_weak_boxes(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'board'))
    import vision
    thresholds = []
    def detect(raw, **kwargs):
        thresholds.append(kwargs['conf_th'])
        return [SimpleNamespace(score=.4499, class_id=0, x=10,y=20,w=52,h=130,points=[1]*34)]
    monkeypatch.setattr(vision,'read_local',lambda:dict(vision.DEFAULT,engine='pose',confidence=60))
    for care in (True,False):
        engine=vision.Engine(force_pose=care)
        engine.cfg['engine']='pose'
        engine.detector=SimpleNamespace(detect=detect, labels=['person'])
        result=engine.process(None)
        if care: assert result['objects'][0]['score']==44
    assert thresholds==[.25,.60]


def test_runtime_inference_failure_releases_s_and_tries_n_after_backoff(monkeypatch, tmp_path):
    from pathlib import Path
    import sys
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'board'))
    import vision
    (tmp_path/'yolo11s_pose.mud').touch()
    now = [0.]
    loads = []
    def detector(model, dual_buff):
        name = Path(model).stem
        loads.append(name)
        def detect(*args, **kwargs):
            if name=='yolo11s_pose': raise RuntimeError('simulated failure')
            return []
        return SimpleNamespace(detect=detect)
    monkeypatch.setattr(vision,'time',SimpleNamespace(monotonic=lambda:now[0]))
    monkeypatch.setattr(vision,'MODEL_DIR',tmp_path)
    monkeypatch.setattr(vision,'read_local',lambda:vision.DEFAULT.copy())
    monkeypatch.setitem(sys.modules,'maix',SimpleNamespace(nn=SimpleNamespace(YOLO11=detector)))
    engine=vision.Engine(force_pose=True)
    assert engine.process(None)['issue'] and engine.detector is None
    now[0]=.8
    assert engine.process(None)['engine']=='motion' and len(loads)==1
    now[0]=1.1
    result=engine.process(None)
    assert not result['issue'] and result['modelName']=='yolo11n_pose'
    assert loads==['yolo11s_pose','yolo11n_pose']
