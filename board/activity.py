"""Per-session, anonymous 5-minute activity bins. No pictures, IDs or file writes."""
from collections import deque
import time

PERIOD = 300
POSES = ('standing', 'sitting', 'lying', 'leaning')


class Activity:
    def __init__(self, start, wall=None):
        self.start = self.last = start
        self.wall = int(time.time() if wall is None else wall)
        self.previous = 'unknown'
        self.bins = deque(maxlen=13)
        self._append(0)

    def _append(self, index):
        self.bins.append(dict(index=index, at=self.wall + index*PERIOD,
                              **dict.fromkeys((*POSES, 'unknown'), 0.)))

    def update(self, care, now):
        current = care.get('pose') if care.get('quality') == 'tracking' and care.get('people') == 1 else None
        if current not in POSES:
            current = 'unknown'
        # Never extrapolate through a stream stall, occlusion or unconfirmed transition.
        kind = current if current == self.previous and 0 < now-self.last <= 1.2 else 'unknown'
        index = int((now-self.start)//PERIOD)
        cursor = self.last
        if index - self.bins[-1]['index'] >= self.bins.maxlen:
            self.bins.clear()
            self._append(index-self.bins.maxlen+1)
            cursor = self.start + self.bins[0]['index']*PERIOD
        while self.bins[-1]['index'] < index:
            next_index = self.bins[-1]['index']+1
            end = self.start + next_index*PERIOD
            self.bins[-1][kind] += end-cursor
            self._append(next_index)
            cursor = end
        self.bins[-1][kind] += now-cursor
        self.previous, self.last = current, now
        care['activity'] = dict(rows=[{k:round(v,1) if isinstance(v,float) else v for k,v in b.copy().items()}
                                      for b in self.bins], period=PERIOD)
