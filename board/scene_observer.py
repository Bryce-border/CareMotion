"""Session-local, bounded person association. No face, biometric or persistent IDs."""
from collections import deque
from copy import copy
import math

if __package__:
    from .caremotion import CareMotion
    from . import pose_track as pt
else:
    from caremotion import CareMotion
    import pose_track as pt

LIMIT = 4


def overlap(a,b):
    x,y,w,h = a
    u,v,p,q = b
    area = max(0,min(x+w,u+p)-max(x,u))*max(0,min(y+h,v+q)-max(y,v))
    return area/min(w*h,p*q)


def cost(a,b):
    """Compare real measurements, allowing a vertical drop and box rotation."""
    x,y,w,h = a
    u,v,p,q = b
    dx = abs(x+w/2-u-p/2)
    dy = abs(y+h/2-v-q/2)
    scale = max(w,h,p,q)
    if dx > max(24,.55*max(w,p),.22*scale) or dy > .78*scale:
        return None
    return math.hypot(dx,dy)/scale + .3*(1-overlap(a,b))


def associate(previous, boxes, weak):
    # Ambiguous matches are discarded on BOTH sides rather than assigned by
    # detector order. Unrelated people keep their own evidence and timers.
    unsafe = set()
    for i,a in enumerate(boxes):
        for j,b in enumerate(boxes[:i]):
            if overlap(a,b) >= .5:
                unsafe.update((i,j))
        if any(overlap(a,b) >= .5 for b in weak):
            unsafe.add(i)
    by_id = {k:[] for k in previous}
    by_box = [[] for _ in boxes]
    for k,a in previous.items():
        for i,b in enumerate(boxes):
            d = cost(a,b)
            if d is not None:
                by_id[k].append((d,i))
                by_box[i].append((d,k))
    for options in by_id.values():
        options.sort()
        if len(options)>1 and options[1][0]-options[0][0]<.12:
            unsafe.update(i for d,i in options if d-options[0][0]<.12)
    matches = {}
    for i,options in enumerate(by_box):
        if not options or i in unsafe:
            continue
        options.sort()
        d,k = options[0]
        if len(options)>1 and options[1][0]-d<.12:
            unsafe.add(i)
        elif by_id[k][0][1] == i:
            matches[i] = k
    return matches,unsafe


class DwellTracker:
    """One fixed image-space zone per temporary identity, independent of pose votes."""
    WARNING, ALARM = 3600, 7200
    MOVE_CONFIRM = 2.0

    def __init__(self):
        self.anchor = self.since = None
        self.elapsed = 0.
        self.last = self.outside = None
        self.level = 'normal'

    def pause(self):
        # No time credit across missed detections or discontinuous movement.
        self.last = self.outside = None

    def near(self, rect):
        # Feet can be occluded when sitting. Use bottom centre, not the box
        # centroid (which drops considerably on sitting/lying). When the box
        # rotates, allow for its extra width without sliding the original zone.
        x,y,w,h = self.anchor
        u,v,p,q = rect
        scale = max(w,h)
        rx = max(18, .19*scale) + .35*abs(p-w)
        ry = max(16, .15*scale) + .12*abs(q-h)
        return ((u+p/2-x-w/2)/rx)**2 + ((v+q-y-h)/ry)**2 <= 1

    def update(self, rect, t, row, emit):
        reliable = row['validPoints'] >= 4 and row['reason'] != 'small'
        if not reliable:
            self.pause()
        elif self.anchor is None:
            self.anchor, self.last, self.since = tuple(rect), t, t
        elif self.near(rect):
            if self.last is not None and 0 < t-self.last <= pt.HOLD:
                self.elapsed += t-self.last
            self.last, self.outside = t, None
        else:
            self.last = None
            if self.outside is None:
                self.outside = t
            elif t-self.outside >= self.MOVE_CONFIRM:
                self.__init__()
                self.anchor, self.last, self.since = tuple(rect), t, t
        seconds = int(self.elapsed + 1e-6)
        if seconds >= self.ALARM and self.level != 'alarm':
            self.level = 'alarm'
            emit('dwell_alarm','原地停留已满 2 小时，请立即核实',t,'dwell')
        elif seconds >= self.WARNING and self.level == 'normal':
            self.level = 'warning'
            emit('dwell_warning','原地停留已满 1 小时，提醒适当活动',t,'dwell')
        row.update(dwellSince=self.since,dwellSeconds=seconds,dwellLevel=self.level,dwellPaused=self.last is None)


class SceneObserver:
    """Assign unambiguous detections before running independent single-person pipelines."""
    def __init__(self, motion, use_classifier=True):
        self.motion = motion
        self.use_classifier = use_classifier
        self.serial = self.event_id = 0
        self.events = deque(maxlen=20)
        self.times = deque(maxlen=64)
        self.reset_tracking()

    def reset_tracking(self):
        self.tracks = {}
        self.dwell = {}
        self.times.clear()

    def _new(self):
        self.serial += 1
        # Share the read-only ONNX session. CareMotion resets the new
        # BoardMotion's sequence; no rows or classifier state cross tracks.
        return self.serial, CareMotion(self.use_classifier,copy(self.motion))

    def process(self, objects, t, mount='unavailable', blocked=''):
        if self.times and not 0 < t-self.times[-1] <= pt.HOLD:
            self.reset_tracking()
        self.times.append(t)
        while len(self.times)>2 and t-self.times[0]>2:
            self.times.popleft()
        valid = [o for o in objects if o.get('score',0)>=pt.CANDIDATE and
                 len(o.get('rect',()))==4 and min(o['rect'][2:])>0]
        people = [o for o in valid if o['score']>=pt.TRUSTED]
        weak = [o['rect'] for o in valid if o['score']<pt.TRUSTED]
        boxes = [o['rect'] for o in people]
        reason = blocked or ('moving' if mount=='moving' else '')
        if reason:
            self.tracks.clear()
        previous = {k:r for k,(r,obs,at) in self.tracks.items() if t-at<=pt.HOLD}
        matches,unsafe = associate(previous,boxes,weak)
        # Reserve slots for existing subjects first, then the strongest new detections.
        order = sorted((i for i in range(len(boxes)) if i not in unsafe),
                       key=lambda i:(i not in matches,-people[i]['score'],boxes[i][0]))
        selected = [] if reason else order[:LIMIT]
        active = {}
        rows = []
        for i in selected:
            ob = people[i]
            if i in matches:
                k = matches[i]
                obs = self.tracks[k][1]
            else:
                k,obs = self._new()
                self.dwell[k] = DwellTracker()
            active[k] = (tuple(boxes[i]),obs,t)
            row = obs.process([ob],t,mount)
            self.dwell[k].update(boxes[i],t,row,obs.emit)
            ob['trackId'] = row['trackId'] = k
            ob['name'] = f'#{k}'
            # Drain local events into a common ordered queue without sharing cooldowns.
            while obs.events:
                event = obs.events.popleft()
                if event['source']=='dwell':
                    event['dwellSince'] = row['dwellSince']
                self.event_id += 1
                self.events.append(dict(event,id=self.event_id,trackId=k,
                                         title=f"#{k} · {event['title']}",
                                         single=len(valid)==1))
            row.pop('events')
            rows.append(row)
        for i,ob in enumerate(people):
            if i not in selected:
                ob.pop('trackId',None)
                ob['name'] = '遮挡' if i in unsafe else '未跟踪'
        # A short clean absence may preserve static evidence only. Never re-use
        # a track spanning a collision, merged box or conflicting assignment.
        for k,r in previous.items():
            if k in active or len(active)>=LIMIT or any(cost(r,b) is not None for b in boxes):
                continue
            _,obs,at = self.tracks[k]
            near = [o for o in valid if o['score']<pt.TRUSTED and pt.plausible(r,o['rect'],True)]
            unambiguous = len(near)==1 and sum(pt.plausible(a,near[0]['rect'],True)
                                             for a in previous.values())==1
            obs.process(near if unambiguous else [],t,mount)
            self.dwell[k].pause()
            active[k]=(r,obs,at)
        self.tracks = active
        self.dwell = {k:self.dwell[k] for k in active}
        rows.sort(key=lambda r:r['trackId'])
        if rows:
            # Backward-compatible focus for old consoles. Per-track stats below
            # are authoritative; do not pool people into a single sequence.
            focus = max(rows,key=lambda r:(r['quality']=='tracking',r['elapsed'],r['rises']))
            out = dict(focus)
        else:
            state = 'blocked' if reason or unsafe else 'temporarily_lost' if active else 'lost'
            out = dict(pose='moving' if reason=='moving' else 'unknown',quality=state,
                       reason=reason or ('overlap' if unsafe else 'weak' if weak else 'no_target'),
                       score=None,validPoints=0,elapsed=0,rises=0,classification='',trackId=None,
                       tracker='basic',trackSeconds=0,lostSeconds=None,
                       boardTemporal=dict(source='cam',state=self.motion.failure or
                                          ('paused' if reason or unsafe else 'missing'),frames=0))
        dt = t-self.times[0]
        out.update(people=len(people),tracks=rows,capacity=LIMIT,ambiguous=len(unsafe),
                   overflow=max(0,len(order)-LIMIT),singleCandidate=len(valid)==1 and len(rows)==1,
                   fps=round((len(self.times)-1)/dt,1) if dt else None,
                   events=[dict(e,age=max(0,int(t-e['at']))) for e in self.events if t-e['at']<300])
        return out
