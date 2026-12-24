import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


import pytest


@pytest.fixture(scope="session")
def pinned_models():
    from fall_vision import Models, weights_dir

    if not weights_dir().is_dir():
        pytest.skip("Optional upstream exports not installed")
    pytest.importorskip("onnxruntime")
    return Models(weights_dir())


@pytest.fixture(scope="session")
def demo_video():
    from fall_vision import weights_dir

    pytest.importorskip("cv2")
    path = weights_dir().parent.parent / "output" / "test_result.avi"
    if not path.is_file():
        pytest.skip("Optional upstream replay not installed")
    return path
