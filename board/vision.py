"""PineSight NPU runtime. Model changes load only while local sharing is enabled."""
import gc
import time
from profiles import read_local, revision, MODEL_DIR, MODELS, DEFAULT

FILTER = {'people':{'person'}, 'pets':{'cat','dog','bird'},
          'food':set('bottle cup fork knife spoon bowl banana apple sandwich orange broccoli carrot pizza cake'.split())}
NAMES = dict(zip('person bicycle car motorcycle airplane bus train truck boat cat dog bird cup bowl chair couch tv laptop book bottle keyboard mouse oven knife spoon fork apple pizza cake'.split(),
                 '人员 自行车 汽车 摩托车 飞机 公交车 火车 卡车 船 猫 狗 鸟 杯子 碗 椅子 沙发 电视 电脑 书 瓶子 键盘 鼠标 烤箱 刀 勺子 叉子 苹果 披萨 蛋糕'.split()))


class Engine:
    def __init__(self,force_pose=False):
        self.force_pose=force_pose
        self.prefer_small = True
        self.model_name=''
        self.cfg = DEFAULT.copy()
        self.next_check = 0
        self.rev = ''
        self.error = ''
        self.detector = None
        self.results = []
        self.count = 0

    def close(self):
        self.detector = None
        self.model_name = ''
        self.results = []
        gc.collect()

    def refresh(self):
        now = time.monotonic()
        if now < self.next_check:
            return
        self.next_check = now + 1
        try:
            cfg = read_local()
            if self.force_pose:
                from pose_track import CANDIDATE
                cfg.update(engine='pose',target='people',interval=1,confidence=CANDIDATE)
            token = revision(cfg)
        except Exception:
            self.close()
            self.error = '配置不可用，已回退动态检测'
            self.rev = ''
            return
        if token==self.rev and not (self.force_pose and self.error):
            return
        reload = self.cfg['engine']!=cfg['engine'] or self.error
        self.cfg,self.rev,self.error,self.count,self.results = cfg,token,'',0,[]
        if reload:
            self.close()
            if cfg['engine']!='motion':
                try:
                    from maix import nn
                    choices = [MODELS[cfg['engine']]]
                    if self.force_pose and self.prefer_small and (MODEL_DIR/'yolo11s_pose.mud').is_file():
                        choices.insert(0,'yolo11s_pose.mud')
                    for filename in choices:
                        try:
                            self.detector = nn.YOLO11(model=str(MODEL_DIR/filename),dual_buff=False)
                            self.model_name = filename.removesuffix('.mud')
                            break
                        except Exception:
                            self.close()
                    if self.detector is None:raise RuntimeError('no detector')
                except Exception:
                    self.error = '模型加载失败，已回退动态检测'
                    if self.force_pose:
                        self.next_check = now + 5
                        self.prefer_small = True

    def process(self, raw):
        self.refresh()
        cfg = self.cfg
        if self.detector is not None and self.count % cfg['interval']==0:
            try:
                pose = cfg['engine']=='pose'
                labels = FILTER.get(cfg['target']) if not pose else None
                found = []
                objs = self.detector.detect(raw,conf_th=cfg['confidence']/100,iou_th=.45,keypoint_th=.5)
                for item in objs:
                    label = self.detector.labels[item.class_id]
                    if labels and label not in labels: continue
                    entry = dict(name=NAMES.get(label,label),score=int(item.score*100) if self.force_pose else round(item.score*100),
                                 rect=[int(item.x),int(item.y),int(item.w),int(item.h)])
                    if pose:entry['points']=list(item.points)[:34]
                    found.append(entry)
                    if len(found)==12: break
                self.results=found
            except Exception:
                if self.force_pose:
                    # Release the failed model before trying the other size on a later frame.
                    self.prefer_small = self.model_name != 'yolo11s_pose'
                    self.next_check = time.monotonic() + (5 if self.prefer_small else 1)
                self.close()
                self.error='推理失败，已回退动态检测'
        self.count += 1
        return dict(engine=cfg['engine'] if not self.error else 'motion',rev=self.rev,
                    issue=self.error,modelName=self.model_name,draw=cfg['draw'],objects=self.results)


def annotate(frame,meta,font):
    if not meta['draw'] or not meta['objects']:return frame
    from PIL import ImageDraw
    frame = frame.copy()
    draw = ImageDraw.Draw(frame)
    for ob in meta['objects']:
        x,y,w,h = ob['rect']
        draw.rectangle((x,y,x+w,y+h),outline='#44f6cd',width=2)
        text = f"{ob['name']} {ob['score']}%"
        top = max(0,y-23)
        draw.rectangle((x,top,x+draw.textlength(text,font=font)+8,top+23),fill='#44f6cd')
        draw.text((x+4,top+10),text,font=font,anchor='lm',fill='#002c37')
        pts = ob.get('points',[])
        for a,b in zip(pts[::2],pts[1::2]):
            if min(a,b)>=0: draw.ellipse((a-3,b-3,a+3,b+3),fill='#ffbc4c')
    return frame
