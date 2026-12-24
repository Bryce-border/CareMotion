"""Synthetic installation check: local Python and board staging, no image, NPU or cloud."""
from pathlib import Path
import sys

# On CAM, the installer supplies the staged module directory on PYTHONPATH.
if __name__ == '__main__' and Path(__file__).parent.name == 'tools':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'board'))
if __package__:
    from board.caremotion import CareMotion
    from board.activity import Activity
    from board.care_review import Review, Periodic
    from board.cam_lstm import BoardMotion
    from board.scene_observer import SceneObserver, DwellTracker
else:
    from caremotion import CareMotion
    from activity import Activity
    from care_review import Review, Periodic
    from cam_lstm import BoardMotion
    from scene_observer import SceneObserver, DwellTracker


def body(horizontal=False, score=92):
    rect = [55,300,245,80] if horizontal else [95,90,90,255]
    points = [-1]*34
    joints = ((82,330),(87,350),(189,331),(194,350),(245,333),(250,352)) if horizontal else (
              (115,140),(165,140),(120,205),(160,205),(120,263),(160,263))
    for i, pair in zip((5,6,11,12,13,14),joints):
        points[i*2:i*2+2] = pair
    return dict(rect=rect,points=points,score=score)


def check_dwell():
    # A simulated monotonic clock; no production threshold or real camera changes.
    tracker = DwellTracker()
    events = []
    row = dict(validPoints=14, reason='')
    def emit(kind, title, t, source):
        events.append((kind,t,source))
    for i in range(14601):
        t = i/2
        if t < 1800:
            rect = [228+i%3,60,144,360]
        elif t < 5400:
            rect = [228,180,144,240]
        else:
            rect = [178,333,264,110]
        tracker.update(rect,t,row,emit)
        assert row['dwellSeconds']==int(t)
        assert row['dwellLevel']==('normal' if t<3600 else 'warning' if t<7200 else 'alarm')
    assert events==[('dwell_warning',3600,'dwell'),('dwell_alarm',7200,'dwell')]
    print('CAM simulated 2h: standing / sitting / lying; one warning, one alarm: PASS')


def check_evidence():
    if __package__:
        from board.pinesight_sdk import Evidence, encode_packet
    else:
        from pinesight_sdk import Evidence, encode_packet
    import io,json,base64,struct
    from PIL import Image
    proof=Evidence()
    for i in range(36):
        frame=Image.new('RGB',(640,480),(i*6,30,35))
        events=[dict(id=41,kind='motion_low',source='cam_sign')] if i==35 else []
        proof.capture(frame,dict(tracks=[{}],events=events),True)
    packet=encode_packet(frame,dict(app='caremotion'))
    frames=[None]*30
    for _ in range(5):
        data=proof.attach(packet)
        assert struct.unpack('!I',data[:4])[0]==len(data)-4
        chunk=json.loads(data[4:].split(b'\n',1)[0])['_evidence']
        assert chunk['ids']==[41] and chunk['total']==30
        for k,jpg in enumerate(chunk['jpg'],chunk['start']):
            im=Image.open(io.BytesIO(base64.b64decode(jpg)))
            assert im.size==(320,240)
            frames[k]=im.getpixel((10,10))[0]
    assert all(abs(x-6*(i+6))<=3 for i,x in enumerate(frames))
    assert proof.attach(packet)==packet
    print('CAM evidence: 30 ordered JPEGs, exact triggering window: PASS')


def check():
    check_evidence()
    check_dwell()
    observer = CareMotion(use_classifier=False)
    for i in range(8):
        status = observer.process([body()], i/10)
    assert status['pose']=='standing' and not status['events']
    assert observer.process([body(score=40)],.8)['reason']=='weak'
    assert observer.process([],.9)['quality']=='temporarily_lost'
    for i in range(10,22):
        status = observer.process([body(True)],i/10)
    assert [e['kind'] for e in status['events']]==['possible_fall']
    assert observer.process([body(),body(True)],2.2)['quality']=='blocked'
    log = Activity(0)
    log.update(status,0)
    log.update(status,1)
    periodic = Periodic(False,0)
    periodic.update(None,status,300,log,Review(False),False)
    assert status['activity']['rows'][0]['lying']==1 and periodic.count==0
    print('Synthetic CareMotion transitions: PASS; tracker:', status['tracker'])


def trajectory(f):
    """Interpolate a single subject's raw 640x480 pose from upright to horizontal."""
    y = 240 + 148*f
    w, h = 144+120*f, 360-250*f
    points = [300,round(y)]*17
    for i,dx,dy in ((0,-100,-110),(5,-72,-72),(6,-67,-72),
                    (11,-10,0),(12,10,0),(13,56,70),(14,64,70)):
        points[i*2:i*2+2] = [round(300+dx*f),round(y+dy*(1-f))]
    return dict(rect=[round(300-w/2),round(y-h/2),round(w),round(h)],
                score=round(90-12*f),points=points)


def subject(x, fraction=0., scale=.5):
    ob=trajectory(fraction)
    left,top,w,h=ob['rect']
    ob['rect']=[round(x+(left-300)*scale), top,round(w*scale),h]
    ob['points'][::2]=[round(x+(v-300)*scale) for v in ob['points'][::2]]
    return ob


def check_scene(motion):
    scene=SceneObserver(motion,False)
    for i in range(55):
        f=min(1.,max(0.,(i-32)/10))
        obs=[subject(155,f,1.),subject(480,0.,1.)]
        row=scene.process(obs[::-1] if i%2 else obs, i/16)
        assert len(row['tracks'])==2 and [o['trackId'] for o in obs]==[1,2]
    assert [(e['trackId'],e['source']) for e in row['events']]==[(1,'cam_sign'),(1,'cam_lstm')],row
    assert row['tracks'][1]['pose']=='standing'
    print('CAM two people: falling + standing, changing detector order: PASS')
    scene=SceneObserver(motion,False)
    for i in range(34):
        row=scene.process([subject(x) for x in (80,240,400,560)],i/14)
    assert len(row['tracks'])==4 and all(r['boardTemporal']['state']=='ready' for r in row['tracks']),row
    row=scene.process([subject(x) for x in (150,156,400,560)],34/14)
    assert row['ambiguous']==2 and [r['trackId'] for r in row['tracks']]==[3,4],row
    assert all(r['boardTemporal']['state']=='ready' for r in row['tracks'])
    print('CAM four people: two occluded, two remain active: PASS')


def check_lstm(folder=None):
    motion = BoardMotion(folder)
    assert not motion.failure, motion.result
    check_scene(motion)
    obs = CareMotion(False, motion)
    for i in range(50):
        c=obs.process([trajectory(min(1.,max(0.,(i-32)/6)))],i/8)
        if i==29:
            assert c['boardTemporal']['label']=='normal',c
    assert [(e['kind'],e['source']) for e in c['events']]==[('motion_falling','cam_sign'),('possible_fall','cam_lstm')],c
    print('CAM LSTM: dynamic sign then confirmed alarm: PASS;',c['tracker'],c['boardTemporal'])
    for rate in (20,30):
        obs=CareMotion(False,motion)
        for i in range(42+rate):
            c=obs.process([trajectory(min(1.,max(0.,(i-32)/rate)))],i/rate)
        assert [e['source'] for e in c['events']]==['cam_sign','cam_lstm'],c
        assert abs(c['boardTemporal']['windowSeconds']-29/rate)<.001
        print('CAM synthetic 1s descent at',rate,'Hz: PASS')
    obs=CareMotion(False,motion)
    for i in range(122):
        c=obs.process([trajectory(1.)],i/4)
    assert [(e['kind'],e['source']) for e in c['events']]==[('motion_low','cam_sign'),('posture_warning','rules'),('long_posture','rules')],c
    print('CAM low sign + 15s warning + 30s alarm: PASS')
    obs=CareMotion(False,motion)
    for i in range(50):
        ob=trajectory(0.)
        if i>=32:
            ob['rect']=[228,180,144,240]
            ob['points'][1::2]=[y+60 for y in ob['points'][1::2]]
            ob['points'][27]=ob['points'][29]=310
        c=obs.process([ob],i/8)
    assert c['pose']=='sitting' and all(e['kind']=='motion_falling' for e in c['events']) and c['boardTemporal']['state']=='ready',c
    print('CAM ordinary sit: classifier warning possible; no severe alarm: PASS')
    class Failed:
        def classify(self, rows):
            raise RuntimeError('simulated unavailable classifier')
    motion.model=Failed()
    obs=CareMotion(False,motion)
    for i in range(50):
        c=obs.process([trajectory(float(i>=32))],i/8)
    assert c['boardTemporal']['state']=='error' and [e['source'] for e in c['events']]==['rules'],c
    print('CAM classifier failure: original rules: PASS')


if __name__ == '__main__':
    check()
    if '--lstm' in sys.argv:
        check_lstm(Path(sys.argv[sys.argv.index('--lstm')+1]))
