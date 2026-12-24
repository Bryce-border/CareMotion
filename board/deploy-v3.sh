#!/bin/sh
set -eu

stage=${1:?staging directory required}
scope=${2:-all}
apps=/maixapp/apps
backup="/root/pinesight-backup-$(date +%Y%m%d-%H%M%S)"
pid=$$
new_p="$apps/.pinesight-v3-new-$pid"
new_c="$apps/.caremotion-v3-new-$pid"
committed=0

fail() { echo "ERROR: $*" >&2; exit 1; }
[ "$scope" = care ] || [ "$scope" = all ] || fail 'unrecognized installation scope'
[ -d "$apps" ] || fail 'Maix app directory was not found'
[ -f "$apps/gen_app_info.py" ] || fail 'app index generator was not found'
[ -d "$stage/pinesight" ] && [ -d "$stage/caremotion" ] || fail 'incomplete upload'

# Refuse to replace or remove an app while it is running; never kill unrelated workloads.
[ ! -e /maixapp/modelbest/run/busy ] || fail 'CAM is busy; close the active camera/NPU app and retry'
/usr/local/bin/python3 - "$apps" "$scope" <<'PY'
import glob, sys, os
apps=sys.argv[1]
needles=[(apps+'/'+x+'/').encode() for x in ('pinesight','pinesight_studio','caremotion')]
if sys.argv[2]=='care': needles=[needles[-1]]
found=[]
for path in glob.glob('/proc/[0-9]*/cmdline'):
    try: cmd=open(path,'rb').read()
    except OSError: continue
    try: cwd = (os.readlink(os.path.dirname(path)+'/cwd')+'/').encode()
    except OSError: cwd=b''
    if cwd in needles or any(n in cmd for n in needles): found.append(path.split('/')[2])
if found:
    print('PineSight-related app process is active: '+','.join(found), file=sys.stderr)
    raise SystemExit(1)
PY

# Validate imports and draw the Hub without opening the camera or starting NPU inference.
PYTHONPATH="$stage/pinesight:$stage/caremotion" /usr/local/bin/python3 -B - "$stage" <<'PY'
import sys
stage=sys.argv[1]
sys.path.insert(0,stage+'/pinesight')
import main, profiles, vision, pull, catalog
from PIL import Image
class API:
    def get_apps_info(self,*args): return []
    def need_exit(self): return True
    def switch_app(self,*args): pass
hub=main.Hub(None,None,API())
from maix import image,app
hub=main.Hub(None,None,app)
assert hub.apps
screen=image.from_bytes(640,480,image.Format.FMT_RGB888,hub.render().tobytes())
assert screen.width()==640
sys.path.insert(0,stage+'/caremotion')
import caremotion, pinesight_sdk, importlib.util
spec=importlib.util.spec_from_file_location('caremotion_main',stage+'/caremotion/main.py')
cm=importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)
assert callable(cm.main)
from PIL import ImageFont
fonts={s:ImageFont.truetype(cm.FONT,s) for s in (18,22,25,30)}
assert cm.screen(fonts,timed=True).size==(640,480)
assert cm.screen(fonts).size==(640,480)
from types import SimpleNamespace
control=SimpleNamespace(label='自动曝光')
assert cm.screen(fonts, exposure=control).size==(640,480)
assert cm.screen(fonts, Image.new('RGB',(640,480)),exposure=control,cloud=True).size==(640,480)
assert cm.screen(fonts, preview_mode=True).size==(640,480)
assert cm.screen(fonts, Image.new('RGB',(640,480)),exposure=control).size==(640,480)
# Exercise the new output thread before replacing the on-device application.
import time, threading
sent=threading.Event()
sink=SimpleNamespace(connected=True,send=lambda frame,meta:sent.set())
worker=cm.OutputWorker(fonts,sink,False)
try:
    worker.submit(Image.new('RGB',(640,480)),{'draw':False},'合成测试',control.label,False,'',False)
    assert sent.wait(2) and len(worker.take())==640*480*3
finally:
    worker.close()
assert not worker.worker.is_alive()
Image.open(stage+'/pinesight/icon.png').verify()
Image.open(stage+'/caremotion/icon.png').verify()
print('imports + offline Hub render: PASS')
PY

# Use synthetic joints, the pinned CPU classifier and no camera or network. Abort before touching installed apps.
PYTHONPATH="$stage/caremotion" /usr/local/bin/python3 -B "$stage/care_smoke.py" --lstm "$stage/caremotion"

if [ "$scope" = care ]; then
    [ -d "$apps/caremotion" ] && [ -f "$apps/pinesight/hub_profile.py" ] || fail 'Install the Hub and CareMotion first'
    [ ! -e /maixapp/modelbest/run/busy ] || fail 'CAM became busy'
    [ ! -e /run/pinesight.sock ] || fail 'Live stream in progress'
    mkdir -m 700 "$backup"
    cp -p "$apps/app.info" "$backup/app.info"
    cp -a "$stage/caremotion" "$new_c"
    mv "$apps/caremotion" "$backup/caremotion"
    restore_care() {
        if [ "$committed" -ne 1 ]; then
            if [ -d "$apps/caremotion" ]; then mv "$apps/caremotion" "$backup/failed"; fi
            mv "$backup/caremotion" "$apps/caremotion"
            cp -p "$backup/app.info" "$apps/app.info"
        fi
    }
    trap restore_care EXIT
    trap 'exit 1' HUP INT TERM
    mv "$new_c" "$apps/caremotion"
    /usr/local/bin/python3 "$apps/gen_app_info.py" "$apps"
    grep -Fq '[caremotion]' "$apps/app.info" || fail 'CareMotion index missing'
    grep -Fq '[pinesight]' "$apps/app.info" || fail 'Hub index missing'
    grep -A6 '^\[caremotion\]$' "$apps/app.info" | grep -Fxq 'version=0.8.0' || fail 'CareMotion version missing'
    committed=1
    trap - EXIT HUP INT TERM
    echo "Updated only CareMotion 0.8.0; backup: $backup"
    exit 0
fi

mkdir -m 700 "$backup"
cp -p "$apps/app.info" "$backup/app.info"
mkdir "$new_p" "$new_c"
cp -a "$stage/pinesight/." "$new_p/"
cp -a "$stage/caremotion/." "$new_c/"

rollback() {
    rc=$?
    if [ "$rc" -ne 0 ] && [ "$committed" -ne 1 ]; then
        for name in pinesight caremotion; do
            if [ -d "$backup/$name" ]; then
                if [ -d "$apps/$name" ]; then mv "$apps/$name" "$backup/failed-$name"; fi
                mv "$backup/$name" "$apps/$name"
            elif [ -f "$backup/absent-$name" ] && [ -d "$apps/$name" ]; then
                mv "$apps/$name" "$backup/failed-$name"
            fi
        done
        cp -p "$backup/app.info" "$apps/app.info"
        echo 'Deployment failed; previous apps/index restored.' >&2
    fi
    exit "$rc"
}
[ ! -e /maixapp/modelbest/run/busy ] || fail 'busy before switch'
[ ! -e /run/pinesight.sock ] || fail 'Live stream in progress'
trap rollback EXIT
trap 'exit 1' HUP INT TERM
for name in pinesight caremotion; do
    if [ -d "$apps/$name" ]; then mv "$apps/$name" "$backup/$name"; else touch "$backup/absent-$name"; fi
done
mv "$new_p" "$apps/pinesight"
mv "$new_c" "$apps/caremotion"
/usr/local/bin/python3 "$apps/gen_app_info.py" "$apps"
/usr/local/bin/python3 - "$apps/app.info" <<'PY'
import sys
text=open(sys.argv[1],encoding='utf-8').read()
for section in ('[pinesight]','[caremotion]'):
    if section not in text: raise SystemExit('missing app registry section '+section)
from pathlib import Path
for name,version in [('pinesight','0.4.0'),('caremotion','0.8.0')]:
    assert 'version: '+version in (Path(sys.argv[1]).parent/name/'app.yaml').read_text()
PY
committed=1
trap - EXIT HUP INT TERM
printf 'Installed PineSight Hub 0.4.0 and CareMotion 0.8.0.\nBackup: %s\n' "$backup"
