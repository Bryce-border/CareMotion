from concurrent.futures import Future
import pytest
from fall_vision import FallChannel, Sequence, weights_dir


def read_frame(path, index=0):
    import cv2

    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, index)
    ok, image = cap.read()
    cap.release()
    assert ok
    image = cv2.resize(image, (640, 338), interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])
    assert ok
    return data.tobytes()


def test_yolo_and_lstm_cpu_smoke(pinned_models, demo_video):
    models = pinned_models
    people, height = models.detect(read_frame(demo_video))
    assert len(people) >= 2 and height == 338
    assert models.classify([[0.01, 0.50, 0, 0.4, 0.9]] * 30)[0] == "normal"


def test_temporal_sequence_resets_on_gaps_and_never_fills_missing_frames(
    pinned_models, demo_video
):
    models = pinned_models
    seq = Sequence()
    path = demo_video
    data = read_frame(path)
    people, height = models.detect(data)
    assert len(people) >= 2
    assert seq.observe(models, people, height, 0, None)["state"] == "multiple"
    # Multiple people cannot start a sequence, even when the source model detects both.
    assert seq.observe(models, people, height, 0.1, None)["frames"] == 0
    assert seq.observe(models, [], height, 0.2, None)["state"] == "missing"


def test_sequence_association_survives_horizontal_fall_box():
    from fall_vision import overlap

    upright = (100.0, 100.0, 160.0, 280.0)
    lying = (70.0, 190.0, 250.0, 250.0)
    assert overlap(upright, lying) > 0.45
    seq = Sequence()
    seq.last = 1.0
    seq.box = upright
    assert overlap(seq.box, lying) > 0.45


def test_fall_channel_alerts_once_as_advisory(monkeypatch):
    monkeypatch.setenv("PINE_FALL_ENABLED", "1")
    channel = FallChannel(weights_dir())

    class Immediate:
        def submit(self, fn, *args):
            future = Future()
            future.set_result(fn(*args))
            return future

        def shutdown(self, **kwargs):
            pass

    channel.pool = Immediate()
    channel._infer = lambda *args: dict(
        state="ready", frames=30, label="fallen", score=0.99, candidate=True, ms=1
    )

    def info():
        return dict(
            app="caremotion",
            care=dict(
                quality="tracking", people=1, pose="sitting", trackId=1, events=[]
            ),
        )

    first = info()
    channel.update(first, b"jpeg", 0)
    assert not first["care"]["events"]
    second = info()
    channel.update(second, b"jpeg", 0.1)
    assert [e["kind"] for e in second["care"]["events"]] == ["temporal_fall"]
    third = info()
    channel.update(third, b"jpeg", 0.2)
    assert len(third["care"]["events"]) == 1
    paused = info()
    paused["care"].update(
        quality="blocked", reason="multiple", people=2, pose="multiple"
    )
    channel.update(paused, b"jpeg", 0.3)
    assert paused["care"]["temporal"]["state"] == "paused"
    channel.close()


def test_channel_and_real_lstm_with_synthetic_keypoints(pinned_models, monkeypatch):
    # Only the pose detector is simulated. Exercise feature extraction, pinned
    # LSTM, executor polling, board transitions, and delivery to bridge metadata.
    import server

    monkeypatch.setenv("PINE_FALL_ENABLED", "1")
    bridge = server.Bridge()

    def detect(frame):
        f = min(1.0, max(0.0, (int(frame) - 29) / 7))
        y = 240 + 148 * f
        h, w = 360 - 250 * f, 144 + 120 * f
        p = [[150, y, 0.90 - 0.12 * f] for _ in range(17)]
        p[0] = [150 + 100 * f, y - 110 * (1 - f), 0.90 - 0.12 * f]
        return [((150 - w / 2, y - h / 2, 150 + w / 2, y + h / 2), p)], 480

    monkeypatch.setattr(pinned_models, "detect", detect)
    bridge.fall.models = pinned_models
    stamps = set()
    labels = set()
    try:
        for i in range(46):
            c = dict(
                quality="tracking",
                people=1,
                pose="standing" if i < 30 else "lying",
                trackId=5,
                events=[],
            )
            if 30 <= i <= 34:
                c.update(quality="partial", pose="unknown", reason="confirming")
            info = dict(app="caremotion", care=c)
            bridge.fall.update(info, str(i).encode(), i / 10)
            bridge.fall.job.result(timeout=3)
            stamps.update(e["id"] for e in c["events"] if e["kind"] == "temporal_fall")
            labels.add(c["temporal"].get("label"))
        assert {"normal", "falling"} <= labels
        assert len(stamps) == 1
        signs=[e for e in c['events'] if e['kind']=='motion_falling']
        assert signs and signs[0]['trackId']==5
        for event in c['events']:
            frames=list(map(int,bridge.fall.clips[event['id']]))
            assert len(frames)==30 and frames==list(range(frames[0],frames[0]+30))
        bridge.clear("waiting")
        assert not bridge.fall.events and not bridge.fall.sequence.rows
    finally:
        bridge.fall.close()


@pytest.mark.parametrize("bad_file,expected", [(False, "weights"), (True, "mismatch")])
def test_missing_or_changed_weights_preserve_board_alert(
    tmp_path, monkeypatch, bad_file, expected
):
    from concurrent.futures import wait

    monkeypatch.setenv("PINE_FALL_ENABLED", "1")
    if bad_file:
        (tmp_path / "fall_detector.onnx").write_bytes(b"wrong version")
    channel = FallChannel(tmp_path)
    board = dict(kind="possible_fall", age=1, id=1, at=10)

    def data():
        return dict(
            app="caremotion", care=dict(people=1, pose="standing", events=[board])
        )

    try:
        channel.update(data(), b"", 0)
        wait([channel.job], timeout=3)
        info = data()
        channel.update(info, b"", 0.1)
        assert info["care"]["temporal"]["state"] == expected
        assert info["care"]["events"] == [board]
    finally:
        channel.close()


def test_disabled_and_other_apps_never_submit_frames(monkeypatch):
    monkeypatch.setenv("PINE_FALL_ENABLED", "0")
    channel = FallChannel()
    info = dict(app="caremotion", care=dict(people=1, pose="standing"))
    channel.update(info, b"", 0)
    assert info["care"]["temporal"]["state"] == "off" and channel.pool is None
    channel.enabled = True
    channel.update(dict(app="preview"), b"", 1)
    assert channel.pool is None
