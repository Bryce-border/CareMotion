import pytest
from board.scene_observer import SceneObserver
from board.cam_lstm import BoardMotion
from board.care_review import Review
from tools.care_smoke import subject
from fall_vision import weights_dir


@pytest.fixture
def scene(tmp_path):
    return SceneObserver(BoardMotion(tmp_path),False)


def test_independent_alerts_and_shared_session(pinned_models):
    scene=SceneObserver(BoardMotion(weights_dir()),False)
    for i in range(64):
        f=lambda start:min(1.,max(0.,(i-start)/10))
        obs=[subject(155,f(32),1.),subject(480,f(43),1.)]
        row=scene.process(obs[::-1] if i%2 else obs,i/16)
    assert [(e['id'],e['trackId'],e['source']) for e in row['events']]==[(1,1,'cam_sign'),(2,1,'cam_lstm'),(3,2,'cam_sign'),(4,2,'cam_lstm')]
    a,b=[o.motion for r,o,t in scene.tracks.values()]
    assert a.model is b.model and a.seq is not b.seq and a.seq.rows is not b.seq.rows
    assert scene.process([],5)['events'][-1]['trackId']==2


def test_static_timers_not_merged_and_newcomer_does_not_reset(scene):
    for i in range(127):
        people=[subject(155,1.,1.)]
        if i>=20:people.insert(0,subject(480,0.,1.))
        row=scene.process(people,i/4)
    assert [r['elapsed'] for r in row['tracks']]==[31,0]
    assert [(e['kind'],e['trackId']) for e in row['events']]==[('posture_warning',1),('long_posture',1)]
    assert row['people']==2 and row['quality']=='tracking'
    alone=scene.process([subject(480,0.,1.)],32)
    assert alone['trackId']==2 and alone['elapsed']==0


def test_overlapping_subjects_reset_only_affected_tracks(scene):
    for i in range(12):scene.process([subject(x) for x in (120,280,510)],i/10)
    row=scene.process([subject(x) for x in (190,210,510)],1.2)
    assert row['ambiguous']==2 and row['people']==3
    assert [r['trackId'] for r in row['tracks']]==[3]
    out=scene.process([subject(120,1.),subject(280,1.),subject(510)],1.3)
    assert [r['trackId'] for r in out['tracks']]==[3,4,5]
    assert out['tracks'][0]['trackSeconds']>=1.2
    assert not out['events']


def test_unresolved_overlap_does_not_invent_transition(scene):
    scene.process([subject(180),subject(260)],0)
    c=scene.process([subject(220)],.1)
    assert not c['tracks'] and c['reason']=='overlap'
    for i in range(2,12):c=scene.process([subject(220,1.)],i/10)
    assert not c['events'] and c['trackId']>2


def test_capacity_and_global_motion_block(scene):
    people=[subject(x) for x in (64,190,310,450,570)]
    c=scene.process(people,0)
    assert c['overflow']==1 and c['people']==5 and len(c['tracks'])==4
    assert people[-1]['name']=='未跟踪'
    c=scene.process(people,.1,mount='moving')
    assert c['quality']=='blocked' and c['tracks']==[] and not scene.tracks
    c=scene.process(people,.2,blocked='overexposed')
    assert c['quality']=='blocked' and not c['tracks']
    assert scene.process([],1)['people']==0


def test_no_automatic_cloud_review_for_multi_even_after_people_leave(scene):
    for i in range(124):
        row=scene.process([subject(155,1.,1.),subject(480,1.,1.)],i/4)
    assert [e['trackId'] for e in row['events']]==[1,2,1,2]
    review=Review(True,lambda *a:pytest.fail('No cloud call for multi'))
    review.update(None,row,31)
    assert review.worker is None and review.count==0
    assert [e.get('review',{}).get('state') for e in row['events']]==[None,None,'skipped','skipped']
    row=scene.process([subject(155,1.,1.)],31.)
    review.update(None,row,31.)
    assert review.worker is None and review.count==0


def test_weak_and_disappearing_people_cannot_vote(scene):
    for i in range(10):
        row=scene.process([subject(125),subject(450)],i/10)
    for i in range(10,20):
        weak=subject(125);weak['score']=35
        row=scene.process([weak,subject(450)],i/10)
        assert [r['trackId'] for r in row['tracks']]==[2] and not row['singleCandidate']
    row=scene.process([subject(125,1.),subject(450)],2.)
    assert [r['trackId'] for r in row['tracks']]==[2,3]
    assert not row['events']


def test_full_dwell_boundaries_and_pose_changes():
    from tools.care_smoke import check_dwell
    check_dwell()


def test_independent_dwell_warning_and_alarm(scene):
    scene.process([subject(140),subject(460)],0.)
    scene.dwell[1].elapsed = 3599.5
    scene.dwell[2].elapsed = 7199.5
    scene.dwell[2].level = 'warning'
    row = scene.process([subject(460,1.),subject(140)],.5)
    assert [r['dwellLevel'] for r in row['tracks']]==['warning','alarm']
    assert {(e['trackId'],e['kind']) for e in row['events']}=={(1,'dwell_warning'),(2,'dwell_alarm')}
    assert all(e['dwellSince']==0 for e in row['events'])
    review=Review(True,lambda *a:pytest.fail('dwell is not a cloud trigger'))
    review.update(None,row,.5)
    assert review.count==0 and review.worker is None
    for i in range(2,164):
        row = scene.process([subject(140),subject(460,1.)],i/2)
    # One independent low-posture reminder, not repeated every 45s.
    assert [e['kind'] for e in row['events']].count('long_posture')==1
    assert len([e for e in row['events'] if e['source']=='dwell'])==2


def test_dwell_drift_confirm_and_short_excursion(scene):
    for i in range(11): row=scene.process([subject(125)],i/2)
    assert row['dwellSeconds']==5
    assert scene.process([subject(195)],5.5)['dwellPaused']
    assert scene.process([subject(125)],6.)['dwellSeconds']==5
    for i in range(1,21): row=scene.process([subject(125+5*i)],6+i/2)
    assert row['trackId']==1 and row['dwellSeconds']<3 and row['dwellSince']>6
    scene.dwell[1].elapsed=3600
    assert scene.process([subject(225)],16.5)['dwellLevel']=='warning'
    for i in range(1,10): row=scene.process([subject(225+15*i)],16.5+i/2)
    assert row['dwellLevel']=='normal' and row['dwellSeconds']==0


def test_dwell_untrusted_time_and_discontinuity(scene):
    scene.process([subject(150)],0.)
    scene.dwell[1].elapsed=3599.9
    scene.process([],.2)
    row=scene.process([subject(150)],.4)
    assert not row['events'] and row['dwellSeconds']==3599
    bad=subject(150);bad['points']=[-1]*34
    assert scene.process([bad],.6)['dwellPaused']
    assert not scene.process([subject(150)],.8)['events']
    scene.process([subject(150),subject(155)],1.)
    row=scene.process([subject(150)],1.2)
    assert row['trackId']!=1 and row['dwellSeconds']==0 and not row['events']
    for kwargs in ({'mount':'moving'},{'blocked':'overexposed'}):
        scene.process([subject(150)],scene.times[-1]+.2,**kwargs)
        assert not scene.dwell
        scene.process([subject(150)],scene.times[-1]+.2)
    row=scene.process([subject(150)],500.)
    assert row['dwellSeconds']==0 and len(scene.dwell)==1
