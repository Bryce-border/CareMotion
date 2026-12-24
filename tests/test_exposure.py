"""Camera-free exposure regression tests, including delayed sensor readback."""
from types import SimpleNamespace
import sys
from PIL import Image
from board.pinesight_sdk import approved_camera, ExposureControl


class Sensor:
    def __init__(self):
        self.mode = 1
        self.time = 10000
        self.next_time = None

    def exp_mode(self, mode=None):
        if mode is not None:
            self.mode = mode
        return self.mode

    def exposure(self, value=None):
        if value is not None:
            self.next_time = value
        return self.time


modes = SimpleNamespace(Auto=0, Manual=1)


def test_uses_sensor_timing_then_auto_and_skips_first_frames(monkeypatch):
    sensor = Sensor()
    maix = SimpleNamespace(camera=SimpleNamespace(Camera=lambda w,h,f: sensor),
                           image=SimpleNamespace(Format=SimpleNamespace(FMT_RGB888=1)))
    monkeypatch.setitem(sys.modules, 'maix', maix)
    ctl = ExposureControl(approved_camera(640, 480), modes)
    assert sensor.mode == modes.Auto
    assert [ctl.warming() for _ in range(11)] == [True]*10 + [False]


def test_manual_exposure_checks_readback_after_sensor_settles_and_resets():
    sensor = Sensor()
    ctl = ExposureControl(sensor, modes)
    ctl.dim()
    assert sensor.next_time == 6500 and sensor.mode == modes.Manual
    assert ctl.warming()
    sensor.time = sensor.next_time
    assert [ctl.warming() for _ in range(5)] == [True]*4 + [False]
    assert ctl.label == '6.50 ms'
    ctl.auto()
    assert sensor.mode == modes.Auto and ctl.label == '自动曝光'


def test_manual_unsupported_or_silently_ignored_restores_auto():
    sensor = Sensor()
    ctl = ExposureControl(sensor, modes)
    ctl.dim()
    for _ in range(5):
        assert ctl.warming()
    assert sensor.mode == modes.Auto and ctl.label == '调暗未生效'
    sensor.time = -1
    ctl.dim()
    assert sensor.mode == modes.Auto and ctl.pending is None


def test_highlight_warning_requires_sustained_clipping(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'board'))
    from caremotion_main import Motion
    motion = Motion()
    white = Image.new('RGB',(640,480),'white')
    scene = Image.new('RGB',(640,480),'gray')
    scene.paste('white',(0,0,100,480))
    assert not any(motion.measure(scene)['tooBright'] for _ in range(4))
    assert [motion.measure(white)['tooBright'] for _ in range(3)] == [False,False,True]
    assert not motion.measure(scene)['tooBright']
