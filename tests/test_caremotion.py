from board.caremotion import CareMotion

def pose(kind):
    points=[100.0,100.0]*17
    if kind=='standing':
        coords={5:(48,20),6:(52,20),11:(48,50),12:(52,50),13:(48,85),14:(52,85)}
        rect=[25,10,50,100]
    elif kind=='sitting':
        coords={5:(48,25),6:(52,25),11:(48,50),12:(52,50),13:(48,55),14:(52,55)}
        rect=[25,15,50,75]
    else:
        coords={5:(30,100),6:(35,102),11:(100,105),12:(105,107),13:(120,106),14:(125,108)}
        rect=[20,80,145,60]
    for idx,(x,y) in coords.items():points[idx*2:idx*2+2]=[x,y]
    return {'score':95,'points':points,'rect':rect}

def test_possible_fall_is_only_a_candidate_after_transition():
    m=CareMotion();m.classifier=None
    m.process([pose('standing')],.6)
    m.process([pose('standing')],1.0)
    m.process([pose('lying')],1.5)
    out=m.process([pose('lying')],2.2)
    assert any(e['kind']=='possible_fall' for e in out['events'])
    assert '人工确认' in out['events'][0]['title']

def test_repeated_sit_stand_requires_three_transitions():
    m=CareMotion();m.classifier=None
    seq=[('sitting',0),('standing',.5),('sitting',1.0),('standing',1.5),('sitting',2.0),('standing',2.5)]
    out=None
    for kind,t in seq:
        for i in range(5):out=m.process([pose(kind)],t+i*.1)
    assert out['rises']==3
    assert any(e['kind']=='repeated_rise' for e in out['events'])

def test_multiple_people_pause_behavior_classification():
    m=CareMotion();m.classifier=None
    out=m.process([pose('standing'),pose('lying')],2)
    assert out['pose']=='multiple' and out['people']==2 and out['events']==[]
from types import SimpleNamespace
from board.caremotion import MountGuard


def test_motion_sensor_suppresses_false_fall_and_resets_history():
    g=MountGuard()
    gyro=SimpleNamespace(x=0,y=16,z=0)
    g.sensor=SimpleNamespace(read_all=lambda **kwargs:SimpleNamespace(gyro=gyro))
    assert g.sample(10)=='moving'
    gyro.y=1
    assert g.sample(11)=='moving' and g.sample(12.1)=='stable'
    m=CareMotion()
    m.process([pose('standing')],.6)
    m.process([pose('standing')],1)
    assert m.process([pose('lying')],1.5,'moving')['pose']=='moving'
    m.process([pose('lying')],1.8)
    assert m.process([pose('lying')],2.6)['events']==[]


def test_long_posture_needs_continuity_and_is_not_a_fall():
    m=CareMotion()
    for t in range(31): out=m.process([pose('lying')],t)
    assert [e['kind'] for e in out['events']]==['posture_warning','long_posture']
    assert m.process([pose('lying')],34)['elapsed']==0
    assert m.process([],35)['pose']=='unknown'


def test_small_person_and_missing_points_clear_stale_classification():
    m=CareMotion();m.current_classification='standing'
    small=pose('lying');small['rect']=[20,80,40,18]
    result=m.process([small],1)
    assert not result['classification'] and result['pose']=='unknown'


import pytest


def upright():
    m = CareMotion()
    m.classifier = None
    for i in range(6):
        m.process([pose('standing')], i / 10)
    return m


def follow_fall(m, h=60, shift=0):
    for i in range(8, 19):
        ob = pose('lying')
        ob['rect'][3] = h
        ob['rect'][0] += shift
        ob['points'][::2] = [x + shift for x in ob['points'][::2]]
        result = m.process([ob], i / 10)
    return result


@pytest.mark.parametrize('gap', ['absent', 'weak', 'missing', 'one_shoulder', 'thin'])
def test_fall_survives_brief_uncertainty(gap):
    m = upright()
    ob = pose('standing')
    if gap == 'weak': ob['score'] = 44
    if gap == 'missing': ob['points'][10:14] = [-1]*4
    if gap == 'one_shoulder': ob['points'][10:12] = [-1]*2
    m.process([] if gap == 'absent' else [ob], .6)
    result = follow_fall(m, 48 if gap == 'thin' else 60)
    assert [e['kind'] for e in result['events']] == ['possible_fall']


def test_jitter_does_not_count_rises():
    m = CareMotion()
    for i in range(20):
        result = m.process([pose('standing' if i%2 else 'sitting')], i/10)
    assert result['rises'] == 0 and not result['events']


def test_one_bad_standing_frame_cannot_arm_a_fall():
    m = CareMotion()
    for i in range(6): m.process([pose('lying')], i/10)
    m.process([pose('standing')], .6)
    assert not follow_fall(m)['events']


def test_standing_once_is_not_evidence():
    m = CareMotion()
    m.process([pose('standing')], .5)
    assert not follow_fall(m)['events']


def test_distant_subject_does_not_inherit_history():
    assert not follow_fall(upright(), shift=260)['events']


@pytest.mark.parametrize('reason', ['overexposed','model_error','multiple','moving'])
def test_hard_blocks_clear_evidence(reason):
    m = upright()
    obs = [pose('standing')] * (2 if reason == 'multiple' else 1)
    out = m.process(obs, .6, 'moving' if reason == 'moving' else 'stable',
                    blocked=reason if reason in ('overexposed','model_error') else '')
    assert out['quality']=='blocked' and out['reason']==reason
    assert not follow_fall(m)['events']


def test_weak_observation_cannot_create_or_extend_trusted_track():
    ob = dict(pose('standing'), score=44)
    m = CareMotion()
    assert m.process([ob], 0)['people'] == 0
    m = upright()
    out = m.process([ob], .6)
    assert out['quality']=='partial' and out['pose']=='unknown' and out['people']==0
    for i in range(7, 20):
        out = m.process([dict(pose('lying'),score=44)], i/10)
        assert not out['events']
    assert out['quality']=='lost' and not out['trackSeconds']


def test_blind_time_is_not_posture_evidence():
    m = CareMotion()
    for i in range(30): m.process([pose('lying')], i)
    assert m.process([],29.4)['quality']=='temporarily_lost'
    assert m.process([pose('lying')],29.7)['elapsed']==29
    assert [e['kind'] for e in m.process([pose('lying')],30.1)['events']]==['posture_warning']
    assert m.process([pose('lying')],30.8)['events'][-1]['kind']=='long_posture'


def test_expired_history_is_lost_not_secure():
    m = upright()
    out = m.process([], 1.6)
    assert out['quality']=='lost' and out['pose']=='unknown' and out['lostSeconds']>=1
    for i in range(17, 28):
        assert not m.process([pose('lying')], i/10)['events']


def test_weak_box_sent_to_native_only_for_overlapping_existing_person():
    m = CareMotion(use_classifier=False)
    scores = []
    def update(objects):
        scores.append(objects[0])
        return [SimpleNamespace(lost=False,id=3)]
    m.tracker.backend=SimpleNamespace(ByteTracker=lambda *args:SimpleNamespace(update=update),
                                      Object=lambda *args:args[-1])
    m.process([dict(pose('standing'),score=40)],0)
    assert not scores
    for i in range(1,6):m.process([pose('standing')],i/10)
    distant = dict(pose('standing'),score=40,rect=[400,10,50,100])
    assert m.process([distant],.6)['quality']=='temporarily_lost'
    out=m.process([dict(pose('standing'),score=40)],.7)
    assert out['trackId']==3 and out['quality']=='partial'
    assert scores==[.95]*5+[.4]


def test_missing_torso_does_not_vote_or_expose_stale_classification():
    m=upright()
    m.current_classification='standing'
    bad=pose('lying');bad['points'][22:26]=[-1]*4
    for i in range(6,23):
        out=m.process([bad],i/10)
        assert not out['events'] and not out['classification']
        assert out['validPoints']==15 and out['pose']=='unknown'
    for i in range(23,36):assert not m.process([pose('lying')],i/10)['events']


def test_one_euro_dampens_stationary_noise_but_follows_a_step():
    from board.pose_track import OneEuro
    f = OneEuro()
    series = [f.update(100+(-3 if i%2 else 3),i/10) for i in range(80)]
    assert max(series[30:])-min(series[30:]) < 3
    assert f.update(240,8) > 220


def test_unknown_frame_never_fires_even_after_posture_deadline():
    m = CareMotion(use_classifier=False)
    for i in range(300):m.process([pose('lying')],i/10)
    result = m.process([dict(pose('lying'),score=44)],30.1)
    assert [e['kind'] for e in result['events']]==['posture_warning'] and result['quality']=='partial'
    assert [e['kind'] for e in m.process([pose('lying')],30.3)['events']]==['posture_warning']
    assert m.process([pose('lying')],30.5)['events'][-1]['kind']=='long_posture'
