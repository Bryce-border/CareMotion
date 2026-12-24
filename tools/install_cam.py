"""Windows-friendly PineSight installer. No PowerShell or third-party Python packages."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OPTIONS = ['-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=6']
STAGE = re.compile(r'/root/pinesight-v3-stage\.[a-zA-Z0-9]{6}')


def files(root=ROOT):
    # The legacy launcher contains the shared file mapping. Read only literal pairs,
    # never evaluate or pass PowerShell code to a shell.
    source = (root/'install-board-v3.ps1').read_text(encoding='utf-8-sig')
    pairs = re.findall(r"From='([a-zA-Z0-9_]+\.[a-z]+)'; To='((?:pinesight|caremotion)/[a-zA-Z0-9_]+\.[a-z]+)'", source)
    if len(pairs) != 24 or len(set(dst for _,dst in pairs)) != 24:
        raise ValueError('Unexpected 0.8.0 upload manifest. Re-extract the full release.')
    result = [('board/'+src, dst) for src,dst in pairs]
    result.extend([('tools/care_smoke.py','care_smoke.py'),('board/deploy-v3.sh','deploy-v3.sh')])
    for src,_ in result:
        if not (root/src).is_file() or not (root/src).stat().st_size:
            raise ValueError('Missing installation file: '+src)
    folder = Path(os.getenv('PINE_FALL_MODELS') or root.parent/'work/fall-detection-vison/models/exports').resolve()
    for name in ('fall_detector.onnx', 'fall_detector.onnx.data'):
        if not (folder/name).is_file():
            raise ValueError(f'Missing {name}. Set PINE_FALL_MODELS to your authorized ONNX exports folder.')
        result.append((str(folder/name),'caremotion/'+name))
    return result


def deploy(device, check=False, runner=subprocess.run, care_only=False):
    remote = 'root@'+str(ipaddress.IPv4Address(device))
    manifest = files()
    ssh,scp = shutil.which('ssh'),shutil.which('scp')
    if not ssh or not scp:
        raise ValueError('Windows OpenSSH Client is required (ssh.exe and scp.exe).')
    if check:
        print(f'Offline check OK: {len(manifest)} files, SSH and SCP available. No network request.')
        return

    def connect(command, capture=False):
        return runner([ssh,'-T',*OPTIONS,remote,command], check=True,
                      stdout=subprocess.PIPE if capture else None, cwd=ROOT)

    print('Checking host identity, installed applications and camera availability...',flush=True)
    preflight = ("test -f /maixapp/apps/gen_app_info.py && test -f /maixapp/apps/app.info "
                 "&& test -x /usr/local/bin/python3 || { echo 'Unexpected device layout. Aborting.' >&2; exit 1; }; "
                 "if [ -e /maixapp/modelbest/run/busy ] || [ -e /run/pinesight.sock ]; then "
                 "echo 'CAM busy. Stop sharing and return to the CAM desktop.' >&2; exit 1; fi; "
                 "mktemp -d /root/pinesight-v3-stage.XXXXXX")
    stage = connect(preflight, True).stdout.decode('ascii').strip()
    if not STAGE.fullmatch(stage):
        raise ValueError('Invalid staging directory. No apps were replaced.')
    connect(f"mkdir '{stage}/pinesight' '{stage}/caremotion'")
    for i,(src,dst) in enumerate(manifest,1):
        print(f'[{i}/{len(manifest)}] {dst}',flush=True)
        runner([scp,*OPTIONS,src,f'{remote}:{stage}/{dst}'],cwd=ROOT,check=True)
    print('Running offline tests, backing up apps and installing...',flush=True)
    scope = 'care' if care_only else 'all'
    connect(f"sh '{stage}/deploy-v3.sh' '{stage}' '{scope}'")
    # Only clean up the exact files uploaded in the verified, freshly made stage.
    names = ' '.join(f"'{stage}/{dst}'" for _,dst in manifest)
    try:
        connect(f"rm -f {names} && rmdir '{stage}/pinesight' '{stage}/caremotion' '{stage}'")
    except (OSError,subprocess.CalledProcessError):
        print('Installed, but could not clean up staging directory:',stage)
    print('Installation reported success. Check Hub and CareMotion in the device catalog.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--device',required=True)
    parser.add_argument('--check',action='store_true',help='Only validate local files and SSH tools')
    parser.add_argument('--care-only',action='store_true',help='Only replace CareMotion, not Hub')
    args=parser.parse_args()
    try:
        deploy(args.device,args.check,care_only=args.care_only)
    except subprocess.CalledProcessError as exc:
        if exc.returncode==255:
            print('SSH connection failed. Check the IP, trusted host fingerprint and your authorized SSH key.')
        print('Installation not confirmed. See the error above.',file=sys.stderr)
        sys.exit(1)
    except (OSError,ValueError) as exc:
        print('Installer error:',exc,file=sys.stderr)
        sys.exit(1)
