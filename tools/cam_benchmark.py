"""Compare installed CareMotion loops on CAM without camera, screen or network video."""
import argparse
import ipaddress
from pathlib import Path
import subprocess


def measure(count):
    from main import (Motion,Engine,CareMotion,BoardMotion,ownership,annotate,
                      ImageFont,Image,FONT,screen)
    from maix import image
    from pinesight_sdk import encode_packet, Evidence
    from types import SimpleNamespace
    import time, statistics, resource
    from pathlib import Path
    from collections import defaultdict
    if Path('/run/pinesight.sock').exists():
        raise SystemExit('CAM is sharing')
    class Sink:
        connected=True
        count=0
        fps=None
        def send(self,frame,meta):
            encode_packet(frame,meta)
            self.count+=1
    fonts={s:ImageFont.truetype(FONT,s) for s in (18,22,25,30)}
    exp=SimpleNamespace(label='自动曝光')
    times=defaultdict(list)
    clock=time.monotonic
    with ownership():
        engine=Engine(force_pose=True)
        worker=None
        try:
            import main
            m=BoardMotion()
            if hasattr(main,'SceneObserver'):
                o=main.SceneObserver(m)
            else:
                assert count==1, 'CareMotion 0.6+ required'
                o=CareMotion(motion=m)
            def people():
                return [subject((i+.5)*640/count,0.,min(1.,2/count)) for i in range(count)]
            light=Motion(); sink=Sink(); proof=Evidence()
            raw=image.from_bytes(640,480,image.Format.FMT_RGB888,bytes([128])*(640*480*3))
            info=engine.process(raw)
            assert info['engine']=='pose' and not info['issue'] and not info['objects']
            for i in range(32):
                c=o.process(people(),clock()-(32-i)/20)
            assert c['boardTemporal']['state']=='ready',c
            if hasattr(main,'OutputWorker'):
                worker=main.OutputWorker(fonts,sink,False)
            draws=0
            note='共享 · 站立 · LSTM · 常态'
            at=clock()
            for j in range(80):
                a=clock()
                frame=Image.frombytes('RGB',(raw.width(),raw.height()),bytes(raw.to_bytes()))
                b=clock();info=light.measure(frame); d=clock()
                info.update(engine.process(raw));e=clock()
                info.update(objects=people(),draw=True,app='caremotion')
                for person in info['objects']:person['name']='人员'
                info['care']=o.process(info['objects'],a)
                proof.capture(frame,info['care'],True)
                f=clock()
                if worker:
                    worker.submit(frame,info,note,exp.label,False,'',False)
                    buf=worker.take()
                else:
                    frame=annotate(frame,info,fonts[18]);sink.send(frame,info)
                    buf=screen(fonts,frame,note,False,exp).tobytes()
                if buf is not None:
                    draws+=1
                    image.from_bytes(640,480,image.Format.FMT_RGB888,buf,copy=False)
                g=clock()
                for name,duration in [('rgb',b-a),('light',d-b),('npu',e-d),('pose+lstm',f-e),('output',g-f),('work',g-a)]:
                    times[name].append(duration*1000)
                time.sleep(max(.001 if worker else .003, (1/30 if worker else .1)-(clock()-a)))
            seconds=clock()-at
            if hasattr(main,'SceneObserver'):
                rows=info['care']['tracks']
                assert len(rows)==count and all(r['boardTemporal']['state']=='ready' for r in rows)
            print('people',count,'model',info['modelName'],'ready',info['care']['boardTemporal'],'n=80')
            print('median ms', {k:round(statistics.median(v),2) for k,v in times.items()})
            print('analysis fps',round(80/seconds,2),'render fps',round(draws/seconds,2),'jpeg fps',round(sink.count/seconds,2),'peak KiB', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        finally:
            if worker: worker.close()
            engine.close()


if __name__=='__main__':
    import inspect
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from tools.care_smoke import trajectory,subject
    cli=argparse.ArgumentParser()
    cli.add_argument('--device',required=True,type=ipaddress.IPv4Address)
    cli.add_argument('--people',type=int,choices=range(1,5),default=1)
    args=cli.parse_args()
    payload=inspect.getsource(trajectory)+'\n'+inspect.getsource(subject)+'\n'+inspect.getsource(measure)+f'\nmeasure({args.people})'
    subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=5',
                    'root@'+str(args.device),'cd /maixapp/apps/caremotion && /usr/local/bin/python3 -B -'],
                   input=payload.encode(),check=True,timeout=60)

