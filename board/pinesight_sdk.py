"""Minimal PineSight plugin API for MaixPy apps. Streaming starts only on user action."""
import io,json,socket,struct,threading,base64,secrets
from pathlib import Path
from collections import deque
import time

DEFAULT_SOCKET='/run/pinesight.sock'

class Evidence:
    """Capture at analysis rate, never from the lossy display queue. RAM only."""
    def __init__(self):
        self.ring = deque(maxlen=30)
        self.pending = deque(maxlen=12)
        self.last_id = 0
        self.lock = threading.Lock()

    def clear(self):
        with self.lock:
            self.ring.clear()
            self.pending.clear()

    def capture(self, frame, care, connected):
        fresh = [e for e in care['events'] if e['id'] > self.last_id]
        if fresh:
            self.last_id = fresh[-1]['id']
        if not connected or not care['tracks']:
            self.ring.clear()
            return
        try:
            out = io.BytesIO()
            frame.reduce(2).save(out,'JPEG',quality=72)
            jpeg = out.getvalue()
        except Exception:
            self.ring.clear()
            return
        with self.lock:
            self.ring.append(jpeg)
            if not fresh:
                return
            # Different tracks can trigger on the same exposure; send it once.
            ids = [e['id'] for e in fresh if e['kind'] != 'dwell_warning']
            if not ids:
                return
            motion = any(e['source'] in ('cam_sign','cam_lstm') for e in fresh)
            frames = tuple(self.ring) if motion else (jpeg,)
            # Prioritize the trigger image of a new alarm over earlier replays.
            if len(self.pending)==self.pending.maxlen:
                self.pending.popleft()
            self.pending.appendleft([secrets.token_hex(12), ids, frames, len(frames)])

    def attach(self, packet):
        # Only the socket writer consumes chunks, so dropping preview frames
        # never silently drops a slice of the model window. Newest image first.
        with self.lock:
            if not self.pending:
                return packet
            key, ids, frames, end = self.pending[0]
            start = max(0,end-6)
            data = dict(key=key, ids=ids, total=len(frames), start=start,
                        jpg=[base64.b64encode(x).decode('ascii') for x in frames[start:end]])
            extra = b'"_evidence":'+json.dumps(data,separators=(',',':')).encode()+b','
            if len(packet)+len(extra)>1024*1024:
                self.pending.popleft()
                return packet
            if start:
                self.pending[0][3] = start
                self.pending.rotate(-1)
            else:
                self.pending.popleft()
            return struct.pack('!I',len(packet)-4+len(extra))+b'{'+extra+packet[5:]


class FrameChannel:
    def __init__(self,path=DEFAULT_SOCKET):
        self.evidence = Evidence()
        self.fps = None
        self.path=Path(path);self.cv=threading.Condition();self.latest=None;self.stopped=False;self.connected=False
        self.sock=socket.socket(socket.AF_UNIX);self.sock.bind(str(self.path));self.path.chmod(0o600);self.sock.listen(1);self.sock.settimeout(.3)
        self.worker=threading.Thread(target=self._serve,daemon=True);self.worker.start()
    def send(self,frame,meta):
        payload=encode_packet(frame,meta)
        with self.cv:self.latest=payload;self.cv.notify()
    def _serve(self):
        while not self.stopped:
            try:
                conn,_=self.sock.accept()
                with conn:
                    sent = deque(maxlen=32)
                    conn.settimeout(1)
                    with self.cv:
                        self.latest = seen = None
                        self.connected = True
                    while not self.stopped:
                        with self.cv:
                            self.cv.wait_for(lambda:self.stopped or self.latest is not seen)
                            if self.stopped:return
                            seen=self.latest
                        conn.sendall(self.evidence.attach(seen))
                        now = time.monotonic()
                        sent.append(now)
                        while len(sent)>1 and now-sent[0]>2:
                            sent.popleft()
                        self.fps = round((len(sent)-1)/(now-sent[0]),1) if now>sent[0] else None
            except OSError:pass
            finally:
                self.connected = False
                self.evidence.clear()
                self.fps = None
    def close(self):
        with self.cv:self.stopped=True;self.latest=None;self.cv.notify_all()
        self.sock.close();self.worker.join(1.5);self.evidence.clear();self.path.unlink(missing_ok=True)
    def __enter__(self):return self
    def __exit__(self,*_):self.close()

def encode_packet(frame,meta,quality=78):
    out=io.BytesIO();frame.save(out,'JPEG',quality=quality)
    payload=json.dumps(meta,separators=(',',':'),ensure_ascii=False).encode()+b'\n'+out.getvalue()
    return struct.pack('!I',len(payload))+payload

def approved_camera(width=512,height=384,fps=None):
    """Call only after a local UI confirms capture; raises on camera contention."""
    from maix import camera,image
    stream=camera.Camera(width,height,image.Format.FMT_RGB888)
    # Keep default sensor timing; throttle inference in the caller instead.
    if fps is not None:
        try:
            stream.set_fps(fps)
        except Exception:
            stream.close()
            raise
    return stream


class ExposureControl:
    """Adjust the sensor, not just the preview. Settings last for one session."""
    def __init__(self, stream, modes):
        self.stream = stream
        self.modes = modes
        self.auto()

    def auto(self):
        self.remaining = 10
        self.pending = None
        try:
            self.stream.exp_mode(self.modes.Auto)
            if self.stream.exp_mode() != self.modes.Auto:
                raise ValueError('AE not active')
            self.label = '自动曝光'
        except Exception:
            self.label = '自动未确认'

    def dim(self):
        # Do not guess manual settings when the driver cannot read exposure time.
        try:
            before = self.stream.exposure()
            if before <= 0:
                raise ValueError('no exposure reading')
            target = max(100, round(before * .65))
            if target >= before:
                self.label = '已到下限'
                return
            self.stream.exp_mode(self.modes.Manual)
            self.stream.exposure(target)
            # Some drivers only apply settings on the next sensor frame.
            self.pending = before
            self.remaining = 5
        except Exception:
            self._fallback()

    def _fallback(self):
        self.auto()
        if self.label == '自动曝光':
            self.label = '调暗未生效'

    def warming(self):
        if self.remaining <= 0:
            return False
        self.remaining -= 1
        if not self.remaining and self.pending is not None:
            try:
                actual = self.stream.exposure()
                if self.stream.exp_mode() != self.modes.Manual or not 0 < actual < self.pending:
                    raise ValueError('driver did not reduce exposure')
                self.pending = None
                self.label = f'{actual/1000:.2f} ms'
            except Exception:
                self._fallback()
        return True
