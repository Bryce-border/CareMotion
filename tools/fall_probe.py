"""Local-only smoke/replay of pinned fall-detection-vison ONNX exports. No live camera."""
from pathlib import Path
import sys
import statistics
import time
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fall_vision import Models,Sequence,weights_dir


def run():
    m=Models(weights_dir())
    upright=[.01,.50,0.,.4,.90]
    low=[.50,.81,0.,2.4,.78]
    transition=[]
    for i in range(1,11):
        x=[a+(b-a)*i/10 for a,b in zip(upright,low)]
        x[2]=.031
        transition.append(x)
    for label,seq in [('normal',[upright]*30),('falling',[upright]*20+transition),('fallen',[low]*30)]:
        got,score=m.classify(seq)
        print('synthetic',label,'=>',got,round(score,4))
        assert label==got
    if '--replay' not in sys.argv:return
    import cv2
    for step in (1, 3):
        source=weights_dir().parents[1]/'output'/'test_result.avi'
        if not source.is_file():raise FileNotFoundError('Upstream annotated demonstration AVI not found')
        cap=cv2.VideoCapture(str(source)); fps=cap.get(cv2.CAP_PROP_FPS)
        assert cap.isOpened() and fps>0
        stats=Counter();elapsed=[];hits=[];seq=Sequence(); frame=0
        while cap.grab():
            frame+=1
            if (frame-1)%step:continue
            ok,im=cap.retrieve();assert ok
            rgb=cv2.resize(im,(640,338),interpolation=cv2.INTER_AREA)
            ok,data=cv2.imencode('.jpg',rgb,[cv2.IMWRITE_JPEG_QUALITY,78]);assert ok
            start=time.perf_counter()
            people,h=m.detect(data.tobytes())
            result=seq.observe(m,people,h,frame/fps,None)
            elapsed.append(1000*(time.perf_counter()-start))
            stats[result.get('label',result['state'])]+=1
            if result.get('candidate'):hits.append(frame)
        cap.release()
        assert elapsed
        print('annotated replay',round(fps/step,2),'fps;', dict(stats),'candidate frames', hits[:5], 'total',len(hits), 'median ms',round(statistics.median(elapsed),2))


if __name__=='__main__':run()
