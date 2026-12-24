"""Conservative, local single-person observation. Not a medical detector."""
from collections import deque
import math
import sys

if __package__:
    from . import pose_track as pt
    from .fall_core import MotionSigns
else:
    import pose_track as pt
    from fall_core import MotionSigns

class MountGuard:
    """Suppress transitions during camera rotation; this is not a wearable sensor."""
    def __init__(self):
        self.until = 0
        self.sensor = None
        try:
            from maix.ext_dev import imu
            self.sensor = imu.IMU('default')
        except Exception:
            pass

    def sample(self, t):
        if self.sensor is None:
            return 'unavailable'
        try:
            gyro = self.sensor.read_all(calib_gryo=False, radian=False).gyro
            speed = math.hypot(gyro.x, gyro.y, gyro.z)
            if speed > 15:
                self.until = t + 2
            return 'moving' if t < self.until else 'stable'
        except Exception:
            self.sensor = None
            return 'unavailable'


LOW = ('lying', 'leaning')
CONFIRM = .3


class CareMotion:
    def __init__(self, use_classifier=True, motion=None):
        self.motion = motion
        self.events = deque(maxlen=20)
        self.last_event = {}
        self.seq = 0
        self.tracker = pt.PersonTracker()
        self.frames = deque(maxlen=60)
        self.last_visible = None
        self.reset_tracking()
        self.classifier = None
        if not use_classifier:
            return
        try:
            folder = '/maixapp/apps/human_pose_classifier'
            if folder not in sys.path:
                sys.path.insert(0, folder)
            from PoseEstimation import PoseEstimation
            self.classifier = PoseEstimation()
        except Exception:
            pass

    def emit(self, kind, text, t, source="rules"):
        if kind in ('possible_fall','repeated_rise') and t-self.last_event.get(kind, -1000) < 45:
            return
        self.last_event[kind] = t
        self.seq += 1
        self.events.append(dict(id=self.seq, kind=kind, source=source, title=text, at=round(t,1)))

    def reset_tracking(self, keep_box=False):
        if self.motion:
            self.motion.reset()
        if not keep_box:
            self.tracker.reset()
        self.signs = MotionSigns()
        self.filters = pt.PoseFilter()
        self.last_seen = self.candidate = self.stable = None
        self.candidate_time = self.low_time = 0.
        self.previous_low = self.interrupted = False
        self.low_level = 0
        self.last_low = None
        self.standing = deque(maxlen=120)
        self.recent_stands = deque(maxlen=90)
        self.current_classification = ''
        self.classified_at = -1.

    def _vote(self, pose, center, h, t):
        # Only intervals bounded by consecutive real observations earn time.
        dt = 0. if self.interrupted or self.last_seen is None else t-self.last_seen
        self.interrupted = False
        self.last_seen = self.last_visible = t
        if pose != self.candidate:
            self.candidate, self.candidate_time = pose, 0.
        else:
            self.candidate_time += dt
        if pose in LOW:
            if self.last_low is not None and not self.previous_low and t-self.last_low > pt.HOLD:
                self.low_time = 0.
                self.low_level = 0
            if self.previous_low:
                self.low_time += dt
            self.last_low = t
        self.previous_low = pose in LOW
        if self.candidate_time + 1e-6 < CONFIRM:
            return False
        if pose not in LOW:
            self.low_time = 0.
            self.low_level = 0
        if pose == 'standing':
            self.standing.append((t,center,h))
            if self.stable == 'sitting':
                self.recent_stands.append(t)
                if len(self.recent_stands) >= 3:
                    self.emit('repeated_rise','90 秒内多次起身，请关注',t)
        elif pose == 'sitting':
            self.standing.clear()
        self.stable = pose
        # A long lean is not a substitute for confirmed time lying down.
        # Static monitoring never depends on LSTM. Legacy rapid-drop detection
        # is only a fallback during warm-up, unusable poses or model failure.
        ready = self.motion and self.motion.result['state'] == 'ready'
        if not ready and pose == 'lying' and self.candidate_time + 1e-6 >= .6:
            if any(.3 <= t-at <= 2.5 and center-y > .22*height
                   for at,y,height in self.standing):
                self.emit('possible_fall','快速下降后转为横卧，请人工确认',t)
        if pose in LOW and self.low_time + 1e-6 >= 30 and self.low_level < 2:
            self.emit('long_posture','横卧或倾斜已满 30 秒，请立即核实',t)
            self.low_level = 2
        elif pose in LOW and self.low_time + 1e-6 >= 15 and self.low_level == 0:
            self.emit('posture_warning','横卧或倾斜已满 15 秒，请留意',t)
            self.low_level = 1
        return True

    def process(self, objects, t, mount='unavailable', blocked=''):
        if self.frames and (t <= self.frames[-1] or t-self.frames[-1] > pt.MAX_INTERVAL):
            self.reset_tracking()
            self.frames.clear()
            if self.last_visible is not None and t <= self.last_visible:
                self.last_visible = None
        self.frames.append(t)
        while len(self.frames)>2 and t-self.frames[0]>2:
            self.frames.popleft()
        if self.interrupted:
            anchor = self.last_seen if self.last_seen is not None else self.tracker.started
            if anchor is not None and t-anchor > pt.HOLD:
                self.reset_tracking()
        while self.recent_stands and t-self.recent_stands[0] > 90:
            self.recent_stands.popleft()
        while self.standing and t-self.standing[0][0] > 2.5:
            self.standing.popleft()
        candidates = [o for o in objects if o.get('score',0) >= pt.CANDIDATE and
                      len(o.get('rect',())) == 4 and min(o['rect'][2:]) > 0]
        people = [o for o in candidates if o['score'] >= pt.TRUSTED]
        self.score = max((o['score'] for o in candidates), default=None)
        self.valid = 0
        if blocked or mount == 'moving' or len(people)>1:
            self.reset_tracking()
            self.last_visible = None
            reason = blocked or ('moving' if mount=='moving' else 'multiple')
            return self.output(t,len(people),'blocked',reason,reason if not blocked else 'unknown')
        if not people:
            if self.motion:
                self.motion.reset('missing')
            weak = [o for o in candidates if self.tracker.rect and
                    pt.plausible(self.tracker.rect,o['rect'],True)]
            if len(weak)==1 and self.last_seen is not None and t-self.last_seen <= pt.HOLD:
                self.tracker.update(weak[0],t,weak=True)
                self.valid = sum(p is not None for p in pt.keypoints(weak[0]))
                return self._uncertain(t,0,'weak')
            return self._uncertain(t,0,'no_target')
        ob = people[0]
        if self.tracker.update(ob,t):
            self.reset_tracking(keep_box=True)
            self.last_visible = None
        w,h = ob['rect'][2:]
        points = pt.keypoints(ob)
        self.valid = sum(p is not None for p in points)
        # A full-length horizontal person may have a very short bounding box.
        if min(w,h)<20 or max(w,h)<50:
            if self.motion:
                self.motion.reset('partial')
            return self._uncertain(t,1,'small')
        # Feed raw measurements before the static filter's transition veto.
        if self.motion:
            if len(candidates) != 1:
                self.motion.reset('multiple')
            else:
                self.motion.observe(ob, points, t)
            sign = self.signs.observe(self.motion.result,t)
            if self.motion.result.get('candidate') and t-self.last_event.get('possible_fall',-1000)>=45:
                self.emit('possible_fall','CAM LSTM：快速下降后疑似跌倒，请人工确认',t,'cam_lstm')
            elif sign:
                self.emit(*sign,t,'cam_sign')
        raw_pose, center = pt.posture(points,w,h)
        if raw_pose == 'unknown':
            return self._uncertain(t,1,'keypoints')
        filtered = self.filters.apply(points,t)
        pose,_ = pt.posture(filtered,w,h)
        ob['points'] = [round(v) for pair in filtered for v in (pair or (-1,-1))]
        if pose != raw_pose:
            return self._uncertain(t,1,'transition')
        confirmed = self._vote(pose,center,h,t)
        if not confirmed:
            return self.output(t,1,'partial','confirming')
        if self.classifier and self.valid == 17 and t-self.classified_at >= .5:
            try:
                self.current_classification = self.classifier.evaluate_pose(filtered)
            except Exception:
                self.current_classification = ''
            self.classified_at = t
        if self.valid < 17:
            self.current_classification = ''
        return self.output(t,1,'tracking','',pose)

    def _uncertain(self,t,n,reason):
        self.interrupted = True
        if self.last_seen is not None and t-self.last_seen > pt.HOLD:
            self.reset_tracking()
        if reason == 'no_target':
            state = 'temporarily_lost' if self.last_seen is not None else 'lost'
        else:
            state = 'partial'
        return self.output(t,n,state,reason)

    def output(self,t,n,quality,reason,pose='unknown'):
        if quality != 'tracking':
            self.current_classification = ''
        duration = self.frames[-1]-self.frames[0]
        return dict(boardTemporal=dict(self.motion.result) if self.motion else None,
                    pose=pose, people=n, quality=quality, reason=reason,
                    score=self.score, validPoints=self.valid,
                    fps=round((len(self.frames)-1)/duration,1) if duration else None,
                    trackSeconds=round(t-self.tracker.started,1) if self.tracker.started is not None else 0,
                    lostSeconds=round(t-self.last_visible,1) if self.last_visible is not None else None,
                    tracker='ByteTrack' if self.tracker.backend else 'basic', trackId=self.tracker.track_id,
                    elapsed=int(self.low_time+1e-6), rises=len(self.recent_stands),
                    classification=self.current_classification,
                    events=[dict(e,age=int(t-e['at'])) for e in self.events if t-e['at']<300])
