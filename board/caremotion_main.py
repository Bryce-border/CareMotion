"""One camera owner; the only consumer is the SSH bridge on this device."""
import os
import time
import threading
from types import SimpleNamespace
from contextlib import contextmanager, ExitStack
from pathlib import Path
from vision import Engine, annotate
from caremotion import CareMotion, MountGuard
from cam_lstm import BoardMotion, badge
from scene_observer import SceneObserver
from care_review import Review, Periodic
from activity import Activity
from pose_track import TRUSTED
from pinesight_sdk import ExposureControl, FrameChannel, approved_camera
from PIL import Image, ImageChops, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SOCK = '/run/pinesight.sock'
BUSY = Path('/maixapp/modelbest/run/busy')
FONT = '/maixapp/share/font/SourceHanSansCN-Regular.otf'


class Motion:
    def __init__(self):
        self.previous = None
        self.bright_frames = 0

    def measure(self, frame):
        # Exact box averages on 640x480 avoid a full bicubic pass on every frame.
        small = (frame.reduce(10) if frame.size == (640,480) else frame.resize((64,48))).convert('L')
        prev, self.previous = self.previous, small
        diff = ImageChops.difference(small, prev or small).point(lambda x: 255 if x > 26 else 0)
        changed = round(diff.histogram()[255] * 100 / 3072, 1)
        box = diff.getbbox() if changed >= 2 else None
        # Ignore isolated bright windows. Only flag widespread near-white areas.
        clipped = sum(small.histogram()[248:]) * 100 / 3072
        self.bright_frames = self.bright_frames + 1 if clipped >= 35 else 0
        return {'motion': changed, 'box': box, 'light': round(sum(small.tobytes())/3072/2.55),
                'whitePct': round(clipped, 1), 'tooBright': self.bright_frames >= 3}


@contextmanager
def ownership():
    pid = str(os.getpid())
    with BUSY.open('x') as marker:
        marker.write(pid)
    try:
        yield
    finally:
        if BUSY.exists() and BUSY.read_text().strip() == pid:
            BUSY.unlink()


def screen(fonts, frame=None, status='仅在你点按后采集画面', preview_mode=False, exposure=None, cloud=False, review_note="", timed=False, shell=False):
    canvas = Image.new('RGB', (640,480), '#f2f6ff')
    d = ImageDraw.Draw(canvas)
    def text(x,y,s,size,color='#142441',anchor='mm'):
        d.text((x,y),s,font=fonts[size],fill=color,anchor=anchor)
    d.rounded_rectangle((24,23,73,72),15,'#3164f5')
    d.ellipse((35,34,62,61),outline='white',width=4)
    d.ellipse((44,43,53,52),fill='white')
    text(89,45,'通用预览 · 板端模型' if preview_mode else 'CareMotion  居家观察',25,anchor='lm')
    text(561,45,'退出',22,'#425779')
    active = exposure is not None or frame is not None
    if not active:
        d.rounded_rectangle((30,96,610,347),26,'white')
        if not preview_mode:
            text(320,121,'最多 4 人 · 共享时发送异常截图与 30 帧回放',22)
            text(320,159,'仅单人时云复核：异常发一张图到 MAP，最多 12 次',18)
            text(320,188,'须征得在场者同意，云分析可能消耗额度',18,'#9b561d')
            d.rounded_rectangle((45,208,595,291),14,'#dcf6ec' if timed else '#edf2fb')
            text(320,231,'额外定时云分析：'+('已选中' if timed else '关闭 · 点此选中'),18,'#08766c')
            text(320,265,'仅右侧启动生效 · 每 5 分钟向 MAP 发 1 张，最多 6 张',18)
            text(320,319,status,18,'#4561a0')
            d.rounded_rectangle((24,371,305,458),17,'#3064f3')
            d.rounded_rectangle((334,371,616,458),17,'#08766c')
            text(164,414,'本地识别并共享',22,'white')
            text(475,399,'同意云复核并共享',22,'white')
            text(475,432,'含定时分析' if timed else '仅异常事件',18,'white')
            return canvas
        text(320,148,'画面共享已关闭',30)
        text(320,210,'使用电脑或手机设置的板端模型' if preview_mode else '本机姿态观察，不能代替人工照护',22)
        text(320,258,'点按开始后，通过松果视界共享画面',22)
        text(320,309,status,18,'#4561a0')
    else:
        if frame is None:
            text(320,210,'正在稳定曝光…',25)
        else:
            if not shell:
                preview=frame.copy(); preview.thumbnail((360,270))
                canvas.paste(preview,((640-preview.width)//2,82+(270-preview.height)//2))
            if exposure is not None:
                text(569,136,exposure.label,18,'#395276')
                for y, title in ((164,'调暗'), (243,'自动')):
                    d.rounded_rectangle((514,y,624,y+64),16,'#dbe8ff')
                    text(569,y+31,title,22,'#224c9e')
        if not preview_mode:
            text(70,154,'MiniCPM-V' if cloud else '本地识别',18,'#08766c')
            if cloud:
                text(70,188,review_note or '等待事件',18,'#425779')
                if timed: text(70,219,'含定时分析',18,'#08766c')
                d.rounded_rectangle((10,242,131,306),14,'#dbe8ff')
                text(70,273,'停用云端',18,'#224c9e')
        color = '#ba253c' if status.startswith('警报') else '#985500' if status.startswith('预警') else '#155d6d'
        if status.startswith(('警报','预警')):
            d.rounded_rectangle((8,352,632,387),9,'#ffdce2' if status.startswith('警报') else '#ffed9e')
        text(320,368,status,18,color)
    d.rounded_rectangle((48,394,592,459),20,'#3064f3' if not active else '#ca3b50')
    text(320,425,'开始共享' if not active else '停止共享',25,'white')
    return canvas


ANALYSIS_HZ = 30
OUTPUT_HZ = 10


class OutputWorker:
    """One latest-only slot. No Maix objects or camera buffers leave the owner thread."""
    def __init__(self, fonts, channel, preview):
        self.fonts, self.channel, self.preview = fonts, channel, preview
        self.cv = threading.Condition()
        self.pending = self.ready = self.error = None
        self.epoch = 0
        self.stopped = False
        self.worker = threading.Thread(target=self._run, name='care-output',daemon=True)
        self.worker.start()

    def submit(self, frame, info, note, exposure, cloud, review, timed):
        # Each acquisition owns a fresh PIL image and a completed metadata snapshot.
        with self.cv:
            if not self.stopped:
                self.pending = (self.epoch, time.monotonic(), frame, info,
                                (note, exposure, cloud, review, timed))
                self.cv.notify()

    def take(self):
        with self.cv:
            if self.error:
                raise RuntimeError('preview rendering failed') from self.error
            ready, self.ready = self.ready, None
        if ready and time.monotonic()-ready[0] <= .5:
            return ready[1]

    def invalidate(self):
        with self.cv:
            self.epoch += 1
            self.pending = self.ready = None

    def close(self):
        with self.cv:
            self.stopped = True
            self.invalidate()
            self.cv.notify_all()
        self.worker.join()

    def _run(self):
        due = 0.
        key = None
        try:
            while True:
                with self.cv:
                    while not self.stopped:
                        delay = due-time.monotonic()
                        if self.pending and delay <= 0:
                            break
                        self.cv.wait(max(.001,delay) if self.pending else None)
                    if self.stopped:
                        return
                    epoch, stamp, frame, info, ui = self.pending
                    self.pending = None
                now = time.monotonic()
                if now-stamp > .5:
                    continue
                due = now + 1/OUTPUT_HZ
                frame = annotate(frame, info, self.fonts[18])
                if ui != key:
                    note, label, cloud, review, timed = ui
                    # Cache only chrome, never pixels from an earlier observation.
                    base = screen(self.fonts,frame,note,self.preview,
                                  SimpleNamespace(label=label),cloud,review,timed,shell=True)
                    key = ui
                canvas = base.copy()
                canvas.paste(frame.resize((360,270),Image.Resampling.BILINEAR),(140,82))
                buf = canvas.tobytes()
                with self.cv:
                    if epoch != self.epoch or time.monotonic()-stamp > .5:
                        continue
                    self.ready = (stamp, buf)
                if self.channel.connected:
                    self.channel.send(frame, info)
        except Exception as exc:
            with self.cv:
                self.error = exc


def main():
    from maix import app, camera, display, image, touchscreen
    preview_mode = app.get_start_param() == 'preview'
    fonts = {s: ImageFont.truetype(FONT,s) for s in (18,22,25,30)}
    disp = display.Display(width=640,height=480)
    stack = ExitStack()
    try:
        touch = touchscreen.TouchScreen()
        cam = frame = guard = observer = None
        note = '仅在你点按后采集画面'
        timed = cloud = False
        review_note = ''
        down = False
        last_tap = 0
        last_screen = None
        while not app.need_exit():
            start = time.monotonic()
            try:
                while touch.available():
                    x,y,pressed = touch.read()
                    tap = pressed and not down and start-last_tap > .5
                    down = bool(pressed)
                    if not tap:
                        continue
                    last_tap = start
                    if x > 490 and y < 78:
                        app.switch_app('pinesight')
                        return
                    if cam is not None and frame is not None and 514 <= x <= 624:
                        if 164 <= y <= 228 or 243 <= y <= 307:
                            if y <= 228:
                                exposure.dim()
                            else:
                                exposure.auto()
                            if exposure.remaining:
                                frame = None
                                output.invalidate()
                                motion = Motion()
                                if observer is not None:
                                    observer.reset_tracking()
                                note = '曝光调整中 · 暂停判断'
                        continue
                    if cam is not None and cloud and 10 <= x <= 131 and 242 <= y <= 306:
                        timed = cloud = False
                        output.invalidate()
                        periodic.close()
                        review.close()
                        review.enabled = False
                        continue
                    if cam is None and not preview_mode:
                        if 45 <= x <= 595 and 208 <= y <= 291:
                            timed = not timed
                            continue
                        if not (371 <= y <= 458 and (24 <= x <= 305 or 334 <= x <= 616)):
                            continue
                        cloud = x >= 334
                        timed = cloud and timed
                        review_note = ''
                    elif not (48 <= x <= 592 and 394 <= y <= 459):
                        continue
                    if cam is not None:
                        stack.close()
                        cam = frame = guard = observer = None
                        timed = cloud = False
                        note = '已停止传输，重新开启需再次确认'
                    else:
                        stack.enter_context(ownership())
                        channel = FrameChannel()
                        stack.callback(channel.close)
                        cam = approved_camera(640,480)
                        stack.callback(cam.close)
                        exposure = ExposureControl(cam, camera.AeMode)
                        stack.callback(exposure.auto)
                        note = '仅在曝光稳定后开始传输'
                        motion = Motion()
                        engine = Engine(force_pose=not preview_mode)
                        observer = None if preview_mode else SceneObserver(motion=BoardMotion())
                        guard = None if preview_mode else MountGuard()
                        stack.callback(engine.close)
                        if observer is not None:
                            log = Activity(start)
                            stack.callback(log.bins.clear)
                            periodic = Periodic(timed, start)
                            stack.callback(periodic.close)
                            review = Review(cloud)
                            stack.callback(review.close)
                        output = OutputWorker(fonts,channel,preview_mode)
                        stack.callback(output.close)
                        last_frame = time.monotonic()
                raw = None
                if cam is not None:
                    raw = cam.read(block=False)
                    if raw is not None:
                        start = last_frame = time.monotonic()
                        if exposure.warming():
                            raw = None
                    if raw is not None:
                        frame = Image.frombytes('RGB',(raw.width(),raw.height()),bytes(raw.to_bytes()))
                        info = motion.measure(frame)
                        info['exposure'] = exposure.label
                        detected_at = time.monotonic()
                        info.update(engine.process(raw))
                        inference_ms = round((time.monotonic()-detected_at)*1000,1)
                        if info['tooBright']:
                            info['issue'] = info['issue'] or '大面积过亮，请在 CAM 点调暗或调整机位'
                            info['objects'] = []
                        info['app']='preview' if preview_mode else 'caremotion'
                        if observer is not None:
                            mount = guard.sample(start)
                            blocked = 'overexposed' if info['tooBright'] else 'model_error' if info['issue'] else ''
                            care = observer.process(info['objects'], start, mount, blocked)
                            channel.evidence.capture(frame,care,channel.connected)
                            care.update(mount=mount, shareFps=channel.fps, inferenceMs=inference_ms if info['engine']=='pose' else None)
                            info['care'] = care
                            # Candidate boxes are internal: do not draw them as trusted people.
                            sole_candidate = len(info['objects']) == 1
                            info['objects'] = [ob for ob in info['objects'] if ob['score'] >= TRUSTED]
                            review.update(frame,care,start)
                            log.update(care,start)
                            periodic.update(frame,care,start,log,review,sole_candidate)
                            state = next((e['review']['state'] for e in reversed(care['events']) if 'review' in e), '')
                            review_note = {'pending':'复核中','error':'未完成','done':'已返回','limited':'已限频','skipped':'仅本地'}.get(state,'')
                        note = ('正在共享' if channel.connected else '本机观察 · 等待松果视界连接') + '  ·  ' + (info['issue'] or {'motion': '动态 %.1f%%' % info['motion'], 'objects':'目标检测 %d' % len(info['objects']), 'pose':'人体姿态 %d' % len(info['objects'])}[info['engine']])
                        if observer is not None and not info['issue']:
                            c=info['care']
                            label={'unknown':'关键点不足','multiple':'多人观察','standing':'站立','sitting':'坐姿','leaning':'倾斜','lying':'横卧','moving':'机身移动，暂停判断'}[c['pose']]
                            if c['pose']=='unknown':
                                label = {'confirming':'正在确认姿态','small':'目标过小，请调整机位',
                                         'weak':'置信度不足，暂停判断','transition':'姿态变化中','overlap':'目标重叠，等待分离',
                                         'no_target':'短暂丢失，暂停判断' if c['quality']=='temporarily_lost' else '未跟踪到人，暂停判断'}.get(c['reason'],label)
                            note=('共享' if channel.connected else '本机') + ' · ' + label + ' · ' + badge(c['boardTemporal'])
                            if c['people']>1:
                                count=len(c['tracks'])
                                ready=sum(r['boardTemporal']['state']=='ready' for r in c['tracks'])
                                note=f"可见 {c['people']} 人 · 跟踪 {count} · LSTM 就绪 {ready}"
                                if c['ambiguous']: note+=f" · 遮挡 {c['ambiguous']}"
                                if c['overflow']: note+=f" · 超限 {c['overflow']}"
                            recent = [e for e in c['events'] if e['age'] < 10 and e['source']!='dwell']
                            falls = [e for e in recent if e['kind'] in ('possible_fall','long_posture')]
                            alarms = [f"#{r['trackId']}" for r in c['tracks'] if r['dwellLevel']=='alarm']
                            warnings = [f"#{r['trackId']}" for r in c['tracks'] if r['dwellLevel']=='warning']
                            if falls:
                                note = '警报 · ' + falls[-1]['title']
                            elif alarms:
                                note = '警报 · '+','.join(alarms)+' 原地已满 2 小时，请核实'
                            elif any(r['elapsed']>=30 for r in c['tracks']):
                                ids=','.join(f"#{r['trackId']}" for r in c['tracks'] if r['elapsed']>=30)
                                note='警报 · '+ids+' 横卧或倾斜已满 30 秒，请核实'
                            elif recent:
                                note = '预警 · ' + recent[-1]['title']
                            elif warnings:
                                note = '预警 · '+','.join(warnings)+' 原地已满 1 小时，提醒活动'
                            elif len(c['tracks'])==1 and c['dwellSeconds']>=60:
                                note += f" · 原地 {c['dwellSeconds']//60} 分钟"
                        output.submit(frame,info,note,exposure.label,cloud,review_note,timed)
                    elif start-last_frame > 5:
                        raise TimeoutError('no frames')
                    if frame is not None:
                        last_screen = None
                        buf = output.take()
                        if buf is not None:
                            disp.show(image.from_bytes(640,480,image.Format.FMT_RGB888,buf,copy=False))
                        if raw is None:
                            time.sleep(.003)
                        else:
                            period = .1 if preview_mode else 1/ANALYSIS_HZ
                            time.sleep(max(.001,period-(time.monotonic()-start)))
                        continue

            except Exception as exc:
                timed = cloud = False
                stack.close()
                cam = frame = guard = observer = None
                note = '请检查相机占用或连接：' + type(exc).__name__
            # Idle and exposure warm-up have no video. Draw only on state changes.
            key = (cam is not None, note, cloud, review_note, timed)
            if key != last_screen:
                buf = screen(fonts,None,note,preview_mode,exposure if cam is not None else None,cloud,review_note,timed).tobytes()
                disp.show(image.from_bytes(640,480,image.Format.FMT_RGB888,buf,copy=False))
                last_screen = key
            time.sleep(.05 if cam is None else .01)
    finally:
        stack.close()
        disp.close()


if __name__ == '__main__':
    main()
