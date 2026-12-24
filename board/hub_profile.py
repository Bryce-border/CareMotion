"""Store one operator-selected hub label and pinned app. Never launch a process."""
from pathlib import Path
import json, re, sys
from profiles import STORE, write

PATH = STORE / 'hub.json'


def load():
    try:
        data = json.loads(PATH.read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data):
    label, role, app = (data[k] for k in ('label', 'role', 'app'))
    if not all(isinstance(s, str) and s.isprintable() and 0 < len(s) <= 24 for s in (label, role)):
        raise ValueError('invalid label')
    if app and (not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', app) or app in ('launcher','pinesight') or
                not (Path('/maixapp/apps') / app / 'app.yaml').is_file()):
        raise ValueError('app not installed')
    STORE.mkdir(exist_ok=True, mode=0o700, parents=True)
    write(PATH, dict(label=label, role=role, app=app))


if __name__ == '__main__':
    save(json.loads(sys.stdin.buffer.read(1024)))
    print('OK')
