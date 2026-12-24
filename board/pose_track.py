"""Camera-free pose preprocessing. Weak boxes may associate, never vote."""
import math

CANDIDATE = 25
TRUSTED = 45
HOLD = .8  # seconds from the last usable observation, not from the last weak box
MAX_INTERVAL = 1.2  # tolerate low frame rates; never bridge a long stream stall


# Adaptive low pass, Casiez et al., CHI 2012 (https://gery.casiez.net/1euro/).
class OneEuro:
    def __init__(self, cutoff=1.5, beta=.025):
        self.cutoff, self.beta = cutoff, beta
        self.t = None

    def update(self, x, t):
        if self.t is None or t <= self.t or t-self.t > .5:
            self.t, self.raw, self.smooth, self.speed = t, x, x, 0.
            return x
        dt=t-self.t
        weight=2*math.pi*dt
        self.speed+=weight/(1+weight)*((x-self.raw)/dt-self.speed)
        weight*=self.cutoff+self.beta*abs(self.speed)
        self.smooth+=weight/(1+weight)*(x-self.smooth)
        self.raw,self.t=x,t
        return self.smooth


def plausible(a, b, weak=False):
    """Allow aspect-ratio changes during falls, but not a jump across the room."""
    x, y, w, h = a
    u, v, p, q = b
    if weak:
        overlap = max(0, min(x+w, u+p)-max(x, u)) * max(0, min(y+h, v+q)-max(y, v))
        return overlap >= .25 * (w*h + p*q - overlap)
    return (abs(x+w/2-u-p/2) <= max(.5*(w+p), .75*h) and
            abs(y+h/2-v-q/2) <= max(h, q))


class PersonTracker:
    """Single-subject association; never use a predicted box as a measurement."""
    def __init__(self):
        try:
            from maix import tracker
            self.backend = tracker
        except ImportError:
            self.backend = None
        self.reset()

    def reset(self):
        self.tracker = self.track_id = self.rect = self.started = None

    def update(self, ob, t, weak=False):
        rect = ob['rect']
        if weak and (self.rect is None or not plausible(self.rect, rect, True)):
            return False
        jumped = self.rect is not None and not plausible(self.rect, rect)
        if jumped:
            self.reset()
        if not weak:
            self.rect = rect
            if self.started is None:
                self.started = t
        if self.backend:
            try:
                if self.tracker is None:
                    self.tracker = self.backend.ByteTracker(8, TRUSTED/100, TRUSTED/100, .85, 4)
                x, y, w, h = rect
                detection = self.backend.Object(x, y, w, h, 0, ob['score']/100)
                visible = [tr for tr in self.tracker.update([detection]) if not tr.lost]
                if not weak and len(visible) == 1:
                    current = visible[0].id
                    # Abrupt, spatially plausible horizontal transitions can change ID.
                    if self.track_id is not None and current != self.track_id and h > w:
                        jumped = True
                        self.started = t
                    self.track_id = ob['trackId'] = current
            except Exception:
                self.backend = self.tracker = self.track_id = None
        return jumped


def keypoints(ob):
    pts = ob.get('points') or []
    if len(pts) != 34:
        return [None]*17
    return [(x,y) if 0 <= x < 640 and 0 <= y < 480 and (x or y) else None
            for x,y in zip(pts[::2], pts[1::2])]


def midpoint(points, i):
    a, b = points[i:i+2]
    if not a or not b:
        return None
    return ((a[0]+b[0])/2, (a[1]+b[1])/2)


def posture(points, w, h):
    shoulder, hip, knee = (midpoint(points, i) for i in (5,11,13))
    if not shoulder or not hip:
        return 'unknown', None
    dx, dy = hip[0]-shoulder[0], hip[1]-shoulder[1]
    if math.hypot(dx, dy) < max(7, .1*max(w,h)):
        return 'unknown', None
    angle = math.degrees(math.atan2(abs(dx), abs(dy)))
    center = (shoulder[1]+hip[1])/2
    if angle >= 55 and w > 1.05*h:
        return 'lying', center
    if angle >= 40:
        return 'leaning', center
    if knee:
        if abs(knee[1]-hip[1]) < max(12, h*.13):
            return 'sitting', center
        if knee[1]-hip[1] > h*.13:
            return 'standing', center
    return 'unknown', None


class PoseFilter:
    def __init__(self):
        self.axes = [OneEuro() for _ in range(34)]

    def apply(self, points, t):
        return [tuple(self.axes[2*i+j].update(v,t) for j,v in enumerate(pair))
                if pair else None for i,pair in enumerate(points)]
