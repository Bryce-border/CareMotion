"""Local research adapter for fall-detection-vison (1e2bf261). No upstream Python is imported."""

from collections import deque
from pathlib import Path
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor

from board.fall_core import (Classifier, LSTM_WEIGHTS, Sequence, WeightMismatch, MotionSigns,
                             features, overlap, WINDOW, LABELS, verify as verify_files)

ROOT = Path(__file__).resolve().parent
WEIGHTS = {**LSTM_WEIGHTS,
    "yolo11n-pose.onnx": "67386efc31bc6be3c21bfed058fc98e8dc62a11632d1eaa4443766266126d0f9",
}


def verify(folder):
    verify_files(folder, WEIGHTS)


def weights_dir():
    return Path(
        os.getenv("PINE_FALL_MODELS")
        or ROOT.parent / "work" / "fall-detection-vison" / "models" / "exports"
    )


def iou(a, b):
    # Spatial NMS is separate from temporal association: side-by-side people
    # can have close centers but non-overlapping boxes.
    inter = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[3], b[3]) - max(a[1], b[1])
    )
    return inter / (
        (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    )


class Models(Classifier):
    def __init__(self, folder):
        verify(folder)
        super().__init__(folder, pose=True)

    def detect(self, jpeg):
        from PIL import Image

        np = self.np
        with Image.open(io.BytesIO(jpeg)) as image:
            width, height = image.size
            if image.format != "JPEG" or width * height > 4096 * 2160:
                raise ValueError("frame size")
            scale = 640 / max(width, height)
            size = int(width * scale), int(height * scale)
            left, top = (640 - size[0]) // 2, (640 - size[1]) // 2
            canvas = Image.new("RGB", (640, 640), (114, 114, 114))
            canvas.paste(
                image.convert("RGB").resize(size, Image.Resampling.BILINEAR),
                (left, top),
            )
        pixels = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
        anchors = self.pose.run(None, {"images": pixels})[0][0].T
        hits = anchors[anchors[:, 4] >= 0.35]
        if not len(hits):
            return [], height
        people = []
        for row in hits[np.argsort(-hits[:, 4])]:
            if not np.isfinite(row).all():
                continue
            x, y, w, h = map(float, row[:4])
            box = (
                max(0.0, (x - w / 2 - left) / scale),
                max(0.0, (y - h / 2 - top) / scale),
                min(width, (x + w / 2 - left) / scale),
                min(height, (y + h / 2 - top) / scale),
            )
            if (
                box[2] <= box[0]
                or box[3] <= box[1]
                or any(iou(box, b) > 0.45 for b, _ in people)
            ):
                continue
            joints = row[5:].reshape(17, 3).copy()
            joints[:, :2] = (joints[:, :2] - (left, top)) / scale
            people.append((box, joints.tolist()))
            if len(people) > 1:
                break
        return people, height

class FallChannel:
    """One outstanding job, no JPEG backlog. Called only by the bridge event loop."""

    def __init__(self, folder=None):
        self.folder = folder or weights_dir()
        self.enabled = os.getenv("PINE_FALL_ENABLED", "1") != "0"
        self.pool = None
        self.models = self.job = None
        self.generation = 0
        self.failure = None
        self.reset()

    def reset(self):
        self.generation += 1
        self.sequence = Sequence()
        self.signs = MotionSigns()
        self.images = deque(maxlen=WINDOW)
        self.pending_image = None
        self.latest = None
        self.last_sample = self.last_alert = -1e9
        self.events = deque(maxlen=8)
        self.clips = {}
        self.gated = False
        self.track = None

    def close(self):
        # A running worker owns its sequence. Invalidate its generation rather
        # than racing its model loader or spawning a second inference worker.
        self.reset()
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)
        self.pool = self.job = None
        self.failure = None

    def prepare(self):
        """Check both pinned CPU sessions without opening or reading a camera."""
        if not self.enabled or self.models is not None:
            return
        try:
            self.models = Models(self.folder)
        except FileNotFoundError:
            self.failure = "weights"
        except ImportError:
            self.failure = "runtime"
        except WeightMismatch:
            self.failure = "mismatch"
        except Exception:
            self.failure = "error"

    @property
    def status(self):
        if not self.enabled:
            return "off"
        return self.failure or ("idle" if self.models is not None else "loading")

    def _infer(self, seq, jpeg, timestamp, track):
        if self.models is None:
            self.models = Models(self.folder)
        start = time.monotonic()
        people, height = self.models.detect(jpeg)
        result = seq.observe(self.models, people, height, timestamp, track)
        result["ms"] = round((time.monotonic() - start) * 1000, 1)
        return result

    def _invalidate(self):
        self.generation += 1
        self.sequence = Sequence()
        self.signs = MotionSigns()
        self.images = deque(maxlen=WINDOW)
        self.pending_image = None
        self.latest = None

    def _poll(self, now):
        if not self.job or not self.job.done():
            return
        submitted = self.submitted
        job, self.job = self.job, None
        if self.generation != submitted or job.cancelled():
            return
        try:
            result = job.result()
        except FileNotFoundError:
            self.failure = "weights"
        except ImportError:
            self.failure = "runtime"
        except WeightMismatch:
            self.failure = "mismatch"
        except Exception:
            self.failure = "error"
        else:
            if now - self.sent > 0.8:
                self._invalidate()
                return
            self.latest, self.last_sample = result, self.sent
            if result.get('frames',0) <= 1:
                self.images.clear()
            if result.get('frames') and self.pending_image:
                self.images.append(self.pending_image)
            signal = self.signs.observe(result, self.sent)
            if result.get('candidate') and now - self.last_alert >= 45:
                self.last_alert = now
                signal = ('temporal_fall','电脑时序模型发现疑似跌倒，请人工确认')
            if signal:
                eid = -int(self.sent*1000000)-1
                self.events.append((now,eid,self.track,*signal))
                self.clips[eid] = tuple(self.images)

    def update(self, info, jpeg, now):
        care = info.get("care")
        if info.get("app") != "caremotion" or not isinstance(care, dict):
            if self.latest or self.events or self.job or self.track is not None:
                self.reset()
            self._poll(now)
            return
        # Do not infer the same motion again on an annotated JPEG.
        native = care.get("boardTemporal")
        if isinstance(native, dict) and native.get("state") in (
            "warming", "ready", "paused", "partial", "missing", "multiple", "idle"
        ):
            if (self.latest or self.events or self.sequence.rows or self.track is not None
                    or (self.job and self.generation == self.submitted)):
                self.reset()
            self._poll(now)
            care["temporal"] = dict(native, source="cam")
            return
        events = list(care.get("events", ()))
        if any(
            e.get("kind") == "possible_fall" and 0 <= e.get("age", 999) < 45
            for e in events
        ):
            self.last_alert = max(
                self.last_alert,
                max(
                    now - e.get("age", 999)
                    for e in events
                    if e.get("kind") == "possible_fall"
                ),
            )
        if not self.enabled:
            care["temporal"] = dict(state="off", frames=0)
            return
        track = care.get("trackId")
        # CAM temporarily reports unknown during a valid posture change. Keep
        # the PC window only if the board still sees one trusted target and
        # the independent YOLO pose passes Sequence's visibility checks.
        transitioning = care.get("quality") == "partial" and care.get("reason") in (
            "transition",
            "confirming",
        )
        blocked = (
            info.get("tooBright")
            or info.get("issue")
            or care.get("mount") == "moving"
            or care.get("people") != 1
            or care.get("pose") in ("multiple", "moving")
            or (
                not transitioning
                and (
                    care.get("quality") not in (None, "tracking")
                    or care.get("reason")
                    or care.get("pose")
                    not in ("standing", "sitting", "leaning", "lying")
                )
            )
        )
        if blocked or (
            self.track is not None and track is not None and self.track != track
        ):
            if not self.gated:
                self._invalidate()
        self.gated = bool(blocked)
        if track is not None:
            self.track = track
        self._poll(now)
        if blocked:
            status = "paused"
        elif self.failure:
            status = self.failure
        else:
            if not self.job:
                if self.pool is None:
                    self.pool = ThreadPoolExecutor(1, thread_name_prefix="care-onnx")
                self.pending_image = jpeg
                self.submitted, self.sent = self.generation, now
                self.job = self.pool.submit(
                    self._infer, self.sequence, jpeg, now, track
                )
            status = "loading"
        care["temporal"] = (
            dict(self.latest)
            if status == "loading" and self.latest and now - self.last_sample <= 0.8
            else dict(state=status, frames=0)
        )
        self.clips = {eid:self.clips[eid] for at,eid,*_ in self.events
                      if eid in self.clips and now-at<300}
        for stamp,eid,who,kind,title in self.events:
            if now-stamp >= 300:
                continue
            if kind=='temporal_fall' and any(e.get('kind')=='possible_fall'
                    and abs(now-e.get('age',999)-stamp)<10 for e in events):
                continue
            events.append(dict(id=eid, at=round(stamp,3), age=int(now-stamp),
                               kind=kind, trackId=who, source='pc_lstm', title=title))
        care['events'] = sorted(events, key=lambda e:e.get('age',0), reverse=True)
