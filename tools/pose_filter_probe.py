"""Exercise the production filter with synthetic keypoints; no camera needed."""
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from board.pose_track import OneEuro


if __name__=='__main__':
    axes=[OneEuro() for _ in range(34)]
    samples=[]
    start=time.perf_counter()
    for i in range(1000):
        x=(100 if i<80 else 240)+(-3 if i%2 else 3)
        for axis in axes: y=axis.update(x,i/10)
        samples.append(y)
    print('synthetic ms/frame, 34 coordinates:',round(time.perf_counter()-start,4))
    print('static jitter peak-to-peak, input 6 px, output:',round(max(samples[30:80])-min(samples[30:80]),2))
    print('step at t=8s, target 240 px, first two filtered:',[round(x,1) for x in samples[80:82]])
