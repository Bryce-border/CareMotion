"""Validate the pinned ONNX interface and temporal gating against synthetic inputs."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fall_vision import Sequence


class Falling:
    def classify(self, rows):
        x = rows[-1]
        return ("falling", 0.995) if x[0] > 0.25 and x[3] > 1.05 else ("normal", 0.995)


def upright():
    points = [[0.0, 0.0, 0.0] for _ in range(17)]
    for i, (x, y) in {
        0: (160, 160),
        5: (150, 190),
        6: (170, 190),
        11: (155, 220),
        12: (165, 220),
        13: (152, 265),
        14: (168, 265),
    }.items():
        points[i] = [float(x), float(y), 0.9]
    return (130.0, 150.0, 190.0, 330.0), points


def horizontal():
    points = [[0.0, 0.0, 0.0] for _ in range(17)]
    for i, (x, y) in {
        0: (220, 290),
        5: (120, 278),
        6: (140, 278),
        11: (155, 340),
        12: (165, 340),
        13: (190, 350),
        14: (200, 350),
    }.items():
        points[i] = [float(x), float(y), 0.9]
    return (70.0, 270.0, 250.0, 390.0), points


def interpolate(a, b, fraction):
    return tuple((x + (y - x) * fraction for x, y in zip(a[0], b[0]))), [
        [x + (y - x) * fraction for x, y in zip(pa, pb)] for pa, pb in zip(a[1], b[1])
    ]


def replay(sequence, poses, track=7, interval=0.1):
    results = []
    for i, people in enumerate(poses):
        results.append(sequence.observe(Falling(), people, 480, i * interval, track))
    return results


def test_window_gates_and_static_positions_do_not_alert():
    for pose in (upright(), horizontal()):
        seq = Sequence()
        results = replay(seq, [[pose]] * 31)
        assert results[28]["state"] == "warming" and results[28]["frames"] == 29
        assert results[29]["state"] == "ready"
        assert results[29]["label"] == ("normal" if pose == upright() else "falling")
        assert not any(r.get("candidate") for r in results)


def test_fast_descent_to_horizontal_becomes_one_candidate_then_expires():
    seq = Sequence()
    start = upright()
    end = horizontal()
    poses = (
        [[start]] * 25
        + [[interpolate(start, end, i / 5)] for i in range(1, 6)]
        + [[end]] * 12
    )
    results = replay(seq, poses)
    candidates = [i for i, r in enumerate(results) if r.get("candidate")]
    assert candidates and len(candidates) == 1
    assert results[-1]["label"] == "falling" and not results[-1]["candidate"]


def test_missing_multiple_track_change_and_low_quality_reset_fail_closed():
    seq = Sequence()
    person = upright()
    assert replay(seq, [[person]] * 10)[-1]["frames"] == 10
    assert seq.observe(Falling(), [], 480, 1.0, 7) == {"state": "missing", "frames": 0}
    assert seq.observe(Falling(), [person, person], 480, 1.1, 7) == {
        "state": "multiple",
        "frames": 0,
    }
    assert seq.observe(Falling(), [person], 480, 1.2, 7)["frames"] == 1
    assert seq.observe(Falling(), [person], 480, 1.3, 8)["frames"] == 1
    broken = (person[0], [[0.0, 0.0, 0.0] for _ in range(17)])
    assert seq.observe(Falling(), [broken], 480, 1.4, 8)["state"] == "partial"
    assert seq.observe(Falling(), [person], 480, 1.5, 8)["frames"] == 1
    assert seq.observe(Falling(), [person], 480, 2.4, 8)["frames"] == 1


def test_demo_video_requires_no_fall_event_in_ambiguous_scenes(
    pinned_models, demo_video
):
    import cv2

    source = demo_video
    cap = cv2.VideoCapture(str(source))
    fps = cap.get(cv2.CAP_PROP_FPS)
    assert cap.isOpened() and fps > 0
    m = pinned_models
    s = Sequence()
    results = []
    index = 0
    while cap.grab():
        index += 1
        if (index - 1) % 3:
            continue
        ok, image = cap.retrieve()
        assert ok
        image = cv2.resize(image, (640, 338), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])
        assert ok
        people, height = m.detect(buf.tobytes())
        results.append(s.observe(m, people, height, index / fps, None))
    cap.release()
    assert len(results) == 61 and any(r["state"] == "multiple" for r in results)
    assert not any(r.get("candidate") for r in results)


def test_second_descent_on_same_track_after_recovery():
    poses = [[upright()]] * 32 + [[horizontal()]] * 12
    result = replay(Sequence(), poses * 2)
    assert sum(bool(row.get("candidate")) for row in result) == 2


def test_sitting_down_and_incomplete_face_are_not_falls():
    box, pts = upright()
    sitting = (box, [[x, y + 90, c] for x, y, c in pts])
    result = replay(Sequence(), [[upright()]] * 32 + [[sitting]] * 10)
    assert not any(row.get("candidate") for row in result)
    pts[0][2] = 0
    # A missing nose is a zero-angle upstream fallback, not proof of standing.
    result = replay(Sequence(), [[(box, pts)]] * 32 + [[horizontal()]] * 10)
    assert not any(row.get("candidate") for row in result)
