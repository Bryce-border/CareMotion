"""Narrow board configuration interface. Never return the Harness document to the host."""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

STORE = Path('/var/lib/pinesight')
MODEL_DIR = Path('/root/models')
OFFICIAL = Path('/root/o5_config.json')
TEMPLATE = Path('/maixapp/modelbest/current/apps/map_omni_cam2/config.example.json')
MODELS = {'objects':'yolo11n.mud', 'pose':'yolo11n_pose.mud'}
DEFAULT = dict(engine='motion', confidence=45, interval=3, target='all', draw=True)
VOICES = ('zh-female-bright','zh-female-calm','zh-male-deep','zh-male-young','ref_minicpm_signature_fix')
PRESETS = {
    'brief':'请用简短中文回答，先说结论，再说明画面依据。',
    'kitchen':'关注食材和烹饪操作，每次只提示下一步，不凭画面判断温度和熟度。',
    'describe':'先描述画面中的主要物品，再描述位置关系；不确定时明确说明。',
    'pets':'关注宠物的位置、活动及可见变化，不根据画面作健康诊断。',
}
PREFIX = '\n\n【PineSight 补充说明】\n'


class Invalid(Exception):
    pass


def need(ok, message='配置参数无效'):
    if not ok:
        raise Invalid(message)


def validate(c):
    need(type(c) is dict and set(c) == set(DEFAULT))
    need(c['engine'] in ('objects','pose','motion') and c['target'] in ('all','people','pets','food'))
    need(type(c['confidence']) is int and 15 <= c['confidence'] <= 90)
    need(type(c['interval']) is int and c['interval'] in (1, 2, 3, 5, 10))
    need(type(c['draw']) is bool)
    return c


def installed(engine):
    if engine == 'motion':
        return True
    import configparser
    spec = configparser.ConfigParser()
    spec.read(MODEL_DIR/MODELS[engine])
    return any((MODEL_DIR / spec.get('basic',key,fallback='missing')).is_file() for key in ('model_npu','model_vnpu'))


def read_local():
    path = STORE/'profile.json'
    return validate(json.loads(path.read_bytes())) if path.exists() else DEFAULT.copy()


def revision(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()[:20]


def write(path, obj):
    data = json.dumps(obj,ensure_ascii=False,indent=2).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        need(json.loads(tmp.read_bytes())==obj)
        os.chmod(tmp,0o600)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def harness_active():
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            if path.read_text().strip().startswith('o5-harness'):
                return True
        except OSError:
            continue
    return False


def source():
    return OFFICIAL if OFFICIAL.exists() else TEMPLATE


def fields(fg):
    return {k:fg[k] for k in ('mode','voice','taskPrompt') if k in fg}


def patch(fg,changes):
    need(set(changes)=={'mode','voice','preset','note'})
    mode,voice,preset,note = (changes[k] for k in ('mode','voice','preset','note'))
    need(mode in ('keep','omni','audio') and voice in ('keep',*VOICES))
    need(preset in ('keep','custom',*PRESETS))
    need(isinstance(note,str) and len(note)<=400 and PREFIX.strip() not in note and '\x00' not in note)
    if mode!='keep': fg['mode']=mode
    if voice!='keep': fg['voice']='builtin:'+voice
    if preset!='keep':
        extra = note.strip() if preset=='custom' else PRESETS[preset]
        need(extra,'请填写补充说明')
        old = fg.get('taskPrompt','')
        # Only replace our own final block, never the existing persona or tools.
        if PREFIX in old:
            base,_,tail = old.rpartition(PREFIX)
            need(tail.endswith('\n【/PineSight】'),'已有补充说明被其他应用修改，请先在板端核对')
            old = base
        fg['taskPrompt'] = old+PREFIX+extra+'\n【/PineSight】'


def cooker_profile(doc):
    tools = doc.get('tools')
    if not isinstance(tools, dict): return False
    items = tools.get('custom', {}).get('http', [])
    names = {item.get('name') for item in items if isinstance(item, dict)}
    prompt = doc.get('foreground', {}).get('taskPrompt', '')
    return '锅仔' in prompt and {'cooker_recipe','cooker_step'} <= names


def parked():
    # Remains on the device, on the same filesystem as the active override.
    return OFFICIAL.with_name('.pinesight-cooker-o5.json')


def harness_profile(doc):
    if not OFFICIAL.exists(): return 'official'
    return 'cooker' if cooker_profile(doc) else 'custom'


def switch_profile(target, doc, raw):
    need(target in ('official','cooker'))
    need(not harness_active() and not Path('/run/pinesight.sock').exists() and
         not Path('/maixapp/modelbest/run/busy').exists(), '请先停止共享并退出 Harness 和 COOKer')
    need(TEMPLATE.is_file(), '缺少官方默认模板，不切换')
    template = json.loads(TEMPLATE.read_bytes())
    need(str(template['foreground'].get('protocolVersion'))=='5' and not cooker_profile(template),
         '未识别到独立的官方 v5 模板')
    if target=='official':
        need(harness_profile(doc)=='cooker','只允许暂存已识别的 COOKer 配置')
        src,dest = OFFICIAL,parked()
    else:
        need(harness_profile(doc)=='official','已有其他配置，保留原文件')
        src,dest = parked(),OFFICIAL
    need(src.is_file() and not src.is_symlink() and not dest.exists() and not dest.is_symlink(),
         '配置缺失或目标文件已存在，未覆盖')
    saved = src.read_bytes()
    saved_doc = json.loads(saved)
    need(cooker_profile(saved_doc) and str(saved_doc['foreground'].get('protocolVersion'))=='5',
         '暂存文件不是已识别的 COOKer v5 配置')
    need(not harness_active() and source().read_bytes()==raw, '设备状态变化，请重新读取')
    # A hard link fails instead of replacing a newly created destination. Only remove
    # the source name after verifying both names point to the very same file.
    os.chmod(src,0o600)
    os.link(src,dest)
    need(src.samefile(dest) and dest.read_bytes()==saved, '配置发生变化，请手动核对')
    src.unlink()
    result=handle({'target':'o5','op':'read'})
    need(result.get('profile')==target, '切换后状态变化，请重新读取')
    return result


def handle(cmd):
    target = cmd['target']
    need(target in ('edge','o5') and cmd['op'] in ('read','apply','undo'))
    backup = STORE/(target+'.previous.json')
    if target=='edge':
        before = read_local()
        token = revision(before)
    else:
        need(source().is_file(),'未找到 O5 Harness 配置或官方模板')
        raw = source().read_bytes()
        doc = json.loads(raw)
        fg = doc['foreground']
        need(str(fg.get('protocolVersion'))=='5','仅适配 O5 协议 v5，请核对套件版本')
        before = fields(fg)
        token = revision(before)
    undo = json.loads(backup.read_bytes()) if backup.is_file() else None
    can_undo = bool(undo and undo['after']==token and (target=='edge' or OFFICIAL.is_file()))
    if cmd['op']=='read':
        status = dict(rev=token,undo=can_undo,legacy=Path('/run/pinesight.sock').exists())
        if target=='edge':
            status.update(profile=before,available=[m for m in ['motion',*MODELS] if installed(m)])
        else:
            voice = str(fg.get('voice','')).removeprefix('builtin:')
            status.update(profile=harness_profile(doc), savedCooker=parked().is_file(),
                          hasTemplate=TEMPLATE.is_file(), busy=harness_active(),mode=fg.get('mode') if fg.get('mode') in ('omni','audio') else '',
                          voice=voice if voice in VOICES else '',extra=PREFIX in fg.get('taskPrompt',''),
                          personal=bool(fg.get('apiKey')),presets=PRESETS)
        return status
    need(cmd['rev']==token,'配置已变更，请重新读取后再应用')
    if target=='o5' and cmd['op']=='apply' and set(cmd.get('changes') or {})=={'harnessProfile'}:
        return switch_profile(cmd['changes']['harnessProfile'],doc,raw)
    if cmd['op']=='undo':
        need(can_undo,'没有可安全撤销的版本，请重新读取')
    if target=='o5' and cmd['op']!='read':
        need(OFFICIAL.is_file(),'只允许修改设备当前运行配置，不会改写模板文件')
    if target=='edge':
        after = validate(undo['before'] if cmd['op']=='undo' else cmd['changes'])
        need(installed(after['engine']),'设备缺少所选模型的权重')
        need(read_local()==before,'板端配置发生变化，请重新读取')
        path,obj = STORE/'profile.json',after
    else:
        need(not harness_active(),'请先退出设备上的 O5 Harness，再重新读取')
        if cmd['op']=='undo':
            for k in ('mode','voice','taskPrompt'):
                fg.pop(k,None)
            fg.update(undo['before'])
        else:
            patch(fg,cmd['changes'])
        after = fields(fg)
        path,obj = OFFICIAL,doc
    need(before!=after,'所选设置与板端一致，无需写入')
    if target=='o5':
        need(not harness_active() and source().read_bytes()==raw,'官方应用状态变化，请重新读取')
    previous = {'before':before,'after':revision(after)}
    write(backup,previous)
    try:
        if target=='o5':
            need(not harness_active() and source().read_bytes()==raw,'官方配置发生变化，请重新读取')
        write(path,obj)
    except Exception:
        if undo: write(backup,undo)
        else: backup.unlink(missing_ok=True)
        raise
    check = handle({'target':target,'op':'read'})
    need(check['rev']==previous['after'],'写入后回读不一致，请手动核对')
    return check


def main():
    import fcntl
    os.umask(0o077)
    STORE.mkdir(exist_ok=True,mode=0o700)
    with (STORE/'settings.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            result = handle(json.loads(sys.stdin.buffer.read(8192)))
        except Invalid as exc:
            result = {'error':str(exc)}
        except Exception:
            result = {'error':'无法解析板端配置，请核对文件与套件版本'}
        print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':
    main()
