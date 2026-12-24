"""CPU-only motion classifier fed from native 640x480 Maix pose measurements."""
from pathlib import Path
import time

if __package__:
    from .fall_core import Classifier, Sequence, WeightMismatch
else:
    from fall_core import Classifier, Sequence, WeightMismatch


class BoardMotion:
    def __init__(self, folder=None):
        self.model = None
        self.failure = None
        try:
            self.model = Classifier(folder or Path(__file__).resolve().parent)
        except FileNotFoundError:
            self.failure = 'weights'
        except WeightMismatch:
            self.failure = 'mismatch'
        except ImportError:
            self.failure = 'runtime'
        except Exception:
            self.failure = 'error'
        self.reset('idle')

    def reset(self, reason='paused'):
        self.seq = Sequence()
        self.result = dict(source='cam', state=self.failure or reason, frames=0)

    def observe(self, ob, points, t):
        if self.failure:
            return False
        try:
            # Maix exposes thresholded xy, not per-joint probabilities. Use box
            # confidence for visible joints and zero for missing ones, never (0,0)
            # as a valid observation. Do not mix smoothed and raw trajectories.
            score = min(1., ob['score']/100.)
            joints = [(*p, score) if p else (0.,0.,0.) for p in points]
            x,y,w,h = ob['rect']
            box = (x,y,x+w,y+h)
            start = time.monotonic()
            # PersonTracker already resets us on discontinuity. A geometrically
            # consistent, sudden aspect-ratio change can renumber ByteTrack IDs.
            result = self.seq.observe(self.model, [(box,joints)], 480, t, None)
            elapsed = time.monotonic()-start
            if elapsed > .8:
                self.reset()
                return False
            self.result = dict(result, source='cam', ms=round(elapsed*1000,1))
            return result.get('candidate',False)
        except Exception:
            self.failure = 'error'
            self.model = None
            self.reset()
            return False


def badge(data):
    state = data['state']
    if state == 'warming':
        return 'LSTM %d/30' % data['frames']
    if state == 'ready':
        return 'LSTM · ' + {'normal':'常态','falling':'下降','fallen':'低位'}[data['label']]
    return '规则回退' if state in ('error','weights','runtime','mismatch') else 'LSTM 等待'
