import json
from PIL import Image
from board.activity import Activity
from board.care_review import Review,Periodic


def reading(**kw):
    return dict(dict(people=1,pose='standing',quality='tracking',events=[]),**kw)


def test_only_real_continuous_intervals_count_and_memory_is_bounded():
    log=Activity(0,1000)
    for i in range(300):log.update(reading(),i)
    data=reading();log.update(data,300.2)
    assert data['activity']['rows'][0]['standing']==300
    log.update(reading(quality='partial'),301)
    log.update(reading(people=2),302)
    log.update(data,303)
    assert data['activity']['rows'][1]['unknown']==2.8
    log.update(data,30000)
    rows=data['activity']['rows']
    assert len(rows)==13 and all(r['unknown']==300 for r in rows[:-1])
    assert 'trackId' not in json.dumps(rows)
    assert Activity(0,2000).bins[0]['standing']==0


def test_no_periodic_without_both_consents_no_retroactive_or_untrusted_samples():
    log=Activity(0,500); frame=Image.new('RGB',(16,16)); sent=[]
    def send(*a,**kw):sent.append(1);return dict(code='READ')
    review=Review(True)
    for allowed,cloud in ((False,True),(True,False)):
        data=reading();log.update(data,300)
        worker=Periodic(allowed,0,send);worker.update(frame,data,300,log,Review(cloud),True)
        assert worker.count==0
    worker=Periodic(True,300,send)
    for i,data in enumerate((reading(quality='partial'),reading(people=2),reading(quality='blocked')),2):
        log.update(data,i*300);worker.update(frame,data,i*300,log,review,True)
    data=reading();log.update(data,1500);worker.update(frame,data,1500,log,review,False)
    assert not sent and not worker.count
    data=reading();log.update(data,2400);worker.update(frame,data,2400,log,review,True)
    worker.worker.join(1)
    assert sent==[1] and log.bins[-1]['sample']==dict(code='READ',at=2900,state='done')
    worker.close();log.update(data,2700);worker.update(frame,data,2700,log,review,True)
    assert worker.count==1 and not data['activity']['periodic']


def test_event_priority_separate_quota_and_constrained_result():
    log=Activity(0,1000); frame=Image.new('RGB',(16,16)); review=Review(True)
    worker=Periodic(True,0,lambda *a,**kw:dict(code='untrusted content'))
    review.next_allowed=320
    for i in range(1,10):
        data=reading();log.update(data,i*300);worker.update(frame,data,i*300,log,review,True)
        if i==1:assert worker.count==0 and worker.status=='skipped'
        else:worker.worker.join(1)
    assert worker.count==6 and review.count==0
    assert log.bins[1].get('sample') is None and log.bins[2]['sample']['code']=='UNKNOWN'
    assert 'untrusted' not in json.dumps(data)
