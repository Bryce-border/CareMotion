"""Read-only app catalog for the PineSight host console."""
import json,re,os
from pathlib import Path
from maix import app

def clean(value,limit=96):
    return str(value or "")[:limit].replace("\x00","")

def main():
    result=[]
    for info in app.get_apps_info(True,False):
        aid=clean(getattr(info,"id",""),64)
        if not re.fullmatch(r"[A-Za-z0-9_-]+",aid):continue
        path=Path(app.get_app_path(aid)).resolve()
        row={"id":aid,"name":clean(getattr(info,"names",{}).get("zh",getattr(info,"name",aid))),
             "version":clean(getattr(info,"version",""),32),"category":"other","capabilities":[],"studio":False}
        manifest=path/"pinesight_app.json"
        if manifest.is_file() and manifest.stat().st_size<8192:
            try:
                m=json.loads(manifest.read_text(encoding="utf-8"))
                if m.get("id")==aid:
                    row.update(name=clean(m.get("name") or row["name"]),category=clean(m.get("category","other"),24),capabilities=[clean(x,32) for x in m.get("capabilities",[])[:8]],studio=True)
            except Exception:pass
        result.append(row)
    current=""
    marker=Path("/maixapp/modelbest/run/busy")
    if marker.exists():
        try:
            pid=int(marker.read_text().strip());cwd=Path(os.readlink(f"/proc/{pid}/cwd")).resolve()
            if cwd.parent==Path("/maixapp/apps"):
                current=cwd.name
        except Exception:pass
    print(json.dumps({"apps":result,"current":current},ensure_ascii=True,separators=(",",":")))
if __name__=="__main__":main()
