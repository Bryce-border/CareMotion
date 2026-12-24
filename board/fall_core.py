"""Shared 30-frame features, ONNX classifier and motion gates. No camera I/O."""
from collections import deque
import hashlib
import math

LSTM_WEIGHTS = {
    "fall_detector.onnx": "580a1f7e40593013dbca52566d8d72f9fe849d8a6e8a1512c79ed85df9f1b716",
    "fall_detector.onnx.data": "6b7ab751f5f4ab738ead96bb1ab1c11b936b34e41dda0a36ebabadd3bd86b412",
}
LABELS = ("normal", "falling", "fallen")
WINDOW = 30


class MotionSigns:
    """Report a label on its first window, not on every overlapping window."""
    def __init__(self):
        self.reported = set()
        self.normal_since = None

    def observe(self, result, now):
        label = result.get('label')
        if result.get('state') != 'ready':
            self.__init__()
        elif label == 'normal':
            if self.normal_since is None:
                self.normal_since = now
            elif now - self.normal_since >= 1:
                self.reported.clear()
        elif label in ('falling', 'fallen'):
            self.normal_since = None
            if label not in self.reported:
                self.reported.add(label)
                if label == 'falling':
                    return 'motion_falling', '时序模型发现疑似跌倒动作'
                return 'motion_low', '时序模型发现低位姿态'


class WeightMismatch(ValueError):
    pass


def verify(folder, weights=LSTM_WEIGHTS):
    for name, digest in weights.items():
        path = folder / name
        if (
            path.stat().st_size > 16 * 1024 * 1024
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise WeightMismatch(
                "Model file does not match the pinned research version: " + name
            )


def features(points, box, height, previous=None):
    """Upstream 5-value input contract. Boxes are xyxy; confidence is per joint."""
    if (
        len(points) != 17
        or height <= 0
        or not all(math.isfinite(v) for row in points for v in row)
    ):
        return None
    hips = [points[i] for i in (11, 12) if points[i][2] >= 0.3]
    visible = [p for p in points if p[2] >= 0.3]
    if not hips or len(visible) < 6 or not any(points[i][2] >= 0.3 for i in (5, 6)):
        return None
    cx, cy = (sum(float(pt[k]) for pt in hips) / len(hips) for k in (0, 1))
    nx, ny, score = points[0]
    angle = (
        math.atan2(abs(nx - cx), cy - ny) / math.pi
        if score >= 0.3 and (nx != cx or ny != cy)
        else 0.0
    )
    y = min(1.0, max(0.0, cy / height))
    l, t, r, b = box
    if r <= l or b <= t or not all(math.isfinite(v) for v in box):
        return None
    return (
        angle,
        y,
        0.0 if previous is None else y - previous,
        min(5.0, (r - l) / (b - t)),
        max(0.0, min(1.0, sum(float(p[2]) for p in points) / 17)),
    )


def overlap(a, b):
    # Scale-aware center association survives the wide/narrow box change of a fall.
    ax, ay = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    scale = max(
        math.hypot(a[2] - a[0], a[3] - a[1]), math.hypot(b[2] - b[0], b[3] - b[1]), 1.0
    )
    return max(0.0, 1.0 - math.hypot(ax - bx, ay - by) / scale)


class Classifier:
    def __init__(self, folder, pose=False):
        verify(folder)
        import numpy as np
        import onnxruntime as ort

        self.np = np
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2 if pose else 1
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")

        def load(name):
            return ort.InferenceSession(
                str(folder / name),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )

        if pose:
            self.pose = load("yolo11n-pose.onnx")
        self.lstm = load("fall_detector.onnx")

    def classify(self, seq):
        np = self.np
        x = np.asarray(seq, dtype=np.float32).reshape(1, WINDOW, 5)
        logits = self.lstm.run(None, {"input": x})[0][0]
        if not np.isfinite(logits).all():
            raise ValueError("non-finite scores")
        values = np.exp(logits - logits.max())
        index = int(values.argmax())
        return LABELS[index], float(values[index] / values.sum())


class Sequence:
    """One visible person, no cross-person or synthetic frames in the LSTM window."""

    def __init__(self):
        self.rows = deque(maxlen=WINDOW)
        self.upright = deque(maxlen=WINDOW)
        self.box = self.track = self.last = None
        self.hits = 0
        self.descent_until = -1e9
        # At 30 Hz, five positions cover just 133 ms. Inspect the full half
        # second across sampling rates and expose the measured input span.
        self.recent = deque(maxlen=WINDOW)

    def observe(self, models, people, height, now, track):
        if self.last is not None and (
            not 0 < now - self.last <= 0.8
            or (track is not None and self.track is not None and track != self.track)
        ):
            self.__init__()
        if len(people) != 1:
            self.__init__()
            return dict(state="multiple" if people else "missing", frames=0)
        box, points = people[0]
        if self.box and overlap(self.box, box) < 0.12:
            self.__init__()
        values = features(points, box, height, self.rows[-1][1] if self.rows else None)
        if values is None:
            self.__init__()
            return dict(state="partial", frames=0)
        self.last, self.box = now, box
        if track is not None:
            self.track = track
        self.rows.append(values)
        # The pinned feature extractor uses a zero angle if the nose is hidden.
        # Keep valid torso observations without treating that zero as standing.
        nose_visible = points[0][2] >= 0.3
        self.upright.append(nose_visible and values[0] < 0.16 and values[3] < 0.9)
        # Measure actual net descent, not accumulated jitter or slow motion.
        self.recent.append((now, values[1]))
        if any(now - at <= 0.5 and values[1] - y >= 0.10 for at, y in self.recent):
            self.descent_until = now + 0.45
        if len(self.rows) < WINDOW:
            return dict(state="warming", frames=len(self.rows))
        label, score = models.classify(list(self.rows))
        # Experimental secondary alert: no alarm for static lying, one logit spike,
        # or a scene without evidence of both a higher and an upright earlier pose.
        descent = any(
            was_up and old[1] + 0.12 < values[1]
            for was_up, old in list(zip(self.upright, self.rows))[:-3]
        )
        suspect = (
            label in ("falling", "fallen")
            and score >= 0.9
            and descent
            and now < self.descent_until
            and values[3] > 1.05
            and values[0] > 0.25
        )
        self.hits = self.hits + 1 if suspect else 0
        # One pulse per distinct motion; the channel applies the 45 s cooldown.
        candidate = self.hits == 2
        return dict(
            state="ready",
            frames=WINDOW,
            windowSeconds=round(now-self.recent[0][0],3),
            label=label,
            score=round(score, 4),
            candidate=candidate,
        )


