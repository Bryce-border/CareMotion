"""Package the deployable Hub, keeping local settings, caches and recordings out."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import re

root = Path(__file__).resolve().parents[1]
target = root.parent / 'PineSight松果视界-v0.8.0.zip'
files = set('''.gitignore BOARD.md MEDIA.md README.md THIRD_PARTY_FALL_MODEL.md requirements.txt requirements-fall.txt fall_vision.py server.py start.cmd start.ps1
install-board-v3.ps1 update-cam.cmd tools/install_cam.py tools/package_hub.py tools/care_smoke.py tools/cam_benchmark.py tools/pose_filter_probe.py tools/fall_probe.py local/.env.example web/index.html web/tsconfig.json
web/package.json web/package-lock.json board/deploy-v3.sh'''.split())
installer = (root / 'install-board-v3.ps1').read_text(encoding='utf8')
files.update('board/'+name for name in re.findall(r"From='([^']+)'", installer))
for pattern in ('tests/*.py','web/src/*.tsx','web/src/*.css','web/public/*','web/dist-hub/*','web/dist-hub/assets/*'):
    files.update(p.relative_to(root).as_posix() for p in root.glob(pattern) if p.is_file())
assert {'fall_vision.py','requirements-fall.txt','THIRD_PARTY_FALL_MODEL.md','tests/test_fall_onnx.py','tests/test_fall_runtime.py','board/hub_profile.py','board/activity.py','board/pose_track.py','board/caremotion_main.py','tests/test_bridge.py','tests/test_exposure.py'} <= files
stage = target.with_suffix('.zip.tmp')
with ZipFile(stage, 'w', compression=ZIP_DEFLATED) as z:
    for name in sorted(files):
        assert not re.search(r'(^|/)(node_modules|__pycache__|\.venv|\.env|\.pytest_cache)(/|$)|\.(pyc|sqlite|db.*)$', name)
        z.write(root/name,'PineSight/'+name)
with ZipFile(stage) as z:
    assert z.testzip() is None
    assert not any(n.endswith(('.onnx','.onnx.data','.pt','.pth')) for n in z.namelist())
    assets = re.findall(r'"(/assets/[^" ]+)"', z.read('PineSight/web/dist-hub/index.html').decode())
    assert assets and all('PineSight/web/dist-hub'+asset in z.namelist() for asset in assets)
stage.replace(target)
print(target, len(files), 'files, archive verified')

