from concurrent.futures import Future
import pytest
from board.cam_lstm import BoardMotion, badge
from board.caremotion import CareMotion
from fall_vision import FallChannel, weights_dir
from tools.care_smoke import trajectory


def test_native_smoke(pinned_models):
    from tools.care_smoke import check_lstm
    check_lstm(weights_dir())


def test_missing_or_changed_native_model_preserves_rules(tmp_path):
    motion=BoardMotion(tmp_path)
    assert motion.failure=='weights'
    (tmp_path/'fall_detector.onnx').write_bytes(b'wrong version')
    motion=BoardMotion(tmp_path)
    assert motion.failure=='mismatch'
    assert badge(motion.result)=='规则回退'
    obs=CareMotion(False,motion)
    for i in range(310):
        c=obs.process([trajectory(1.)],i/10)
    assert [e['kind'] for e in c['events']]==['posture_warning','long_posture']


@pytest.mark.parametrize('reason',['moving','missing','weak','multiple','overexposed','gap','bad_points'])
def test_native_discontinuity_resets_without_inventing_frames(tmp_path,reason):
    motion=BoardMotion(tmp_path)
    motion.failure=None
    obs=CareMotion(False,motion)
    for i in range(28):
        c=obs.process([trajectory(0.)],i/10)
    assert c['boardTemporal']['frames']==28
    person=trajectory(0.)
    if reason=='weak': person['score']=35
    if reason=='bad_points': person['points']=[-1]*34
    people={'missing':[], 'multiple':[person,trajectory(1.)]}.get(reason,[person])
    t=3.6 if reason=='gap' else 2.8
    c=obs.process(people,t,'moving' if reason=='moving' else 'stable',
                  'overexposed' if reason=='overexposed' else '')
    assert not c['events'] and c['boardTemporal']['frames']==int(reason=='gap')
    c=obs.process([trajectory(0.)],t+.1)
    assert not c['events'] and c['boardTemporal']['frames']==1+int(reason=='gap')


def test_dynamic_decision_is_native_and_static_is_independent(tmp_path):
    class Normal:
        def classify(self, samples): return 'normal',.999
    motion=BoardMotion(tmp_path)
    motion.model, motion.failure=Normal(),None
    obs=CareMotion(False,motion)
    for i in range(350):
        c=obs.process([trajectory(float(i>=32))],i/10)
    assert c['boardTemporal']['label']=='normal'
    assert [e['kind'] for e in c['events']]==['posture_warning','long_posture']


def test_native_takes_priority_even_when_desktop_disabled_or_stale():
    f=FallChannel()
    f.job=Future()
    f.submitted=f.generation
    f.job.set_result({'candidate':True})
    native=dict(state='warming',source='cam',frames=12)
    event=dict(kind='possible_fall',source='cam_lstm',age=0)
    for f.enabled in (True,False):
        info=dict(app='caremotion',care=dict(boardTemporal=native,events=[event]))
        f.update(info,b'',10)
        assert info['care']['temporal']==native
        assert info['care']['events']==[event]
        assert f.pool is None and f.job is None and not f.events
    f.close()
