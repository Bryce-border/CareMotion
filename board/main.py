"""PineSight on-device application hub; it does not open a camera itself."""
import time
import hub_profile
from PIL import Image, ImageDraw, ImageFont
WIDTH, HEIGHT = 640,480
FONT="/maixapp/share/font/SourceHanSansCN-Regular.otf"
APP_ID="pinesight"
ALIAS={"greenloop":"青投 · 垃圾分类","caremotion":"CareMotion 居家观察","signlink":"灵语桥 SignLink","cooker":"COOKer 智能厨房","pine_kitchen":"松果小厨","map_vision_cam2":"MiniCPM-V 视觉理解","map_omni_cam2":"MiniCPM-o 多模态","map_ocr_cam2":"MiniCPM OCR","human_pose":"人体姿态","human_pose_classifier":"人体姿态分类","imu_ahrs":"IMU 传感器","camera":"相机","settings":"系统设置","pine_shell":"松林桌面"}
PRIORITY=["caremotion","signlink","cooker","greenloop","pine_kitchen","human_pose","human_pose_classifier","map_vision_cam2","map_omni_cam2","imu_ahrs"]

def installed_apps(api):
    rows=[]
    try:
        for info in api.get_apps_info(True,False):
            aid=getattr(info,"id","")
            if aid and aid not in {APP_ID,"launcher"}: rows.append((aid,ALIAS.get(aid,getattr(info,"names",{}).get("zh",info.name))))
    except Exception: pass
    rows.sort(key=lambda x:(PRIORITY.index(x[0]) if x[0] in PRIORITY else len(PRIORITY),x[1].lower()))
    return rows

class Hub:
    def __init__(self,screen,touch,api):
        self.screen,self.touch,self.api=screen,touch,api;self.profile=hub_profile.load();self.apps=installed_apps(api);self.apps.sort(key=lambda a:a[0]!=self.profile.get("app"));self.page=0;self.pressed=False;self.toast="";self.toast_until=0
        self.font=ImageFont.truetype(FONT,18);self.small=ImageFont.truetype(FONT,13)
    def render(self):
        im=Image.new("RGB",(WIDTH,HEIGHT),"#f2f5fb");d=ImageDraw.Draw(im)
        d.rectangle((0,0,640,77),fill="#162a50");d.rounded_rectangle((22,16,65,59),14,fill="#527cf5")
        d.ellipse((33,27,54,48),outline="white",width=3);d.ellipse((40,34,47,41),fill="white")
        d.text((79,17),"PineSight 松果视界",font=ImageFont.truetype(FONT,22),fill="white")
        d.text((80,48),(self.profile.get("label","设备应用中心")[:15]+" · "+self.profile.get("role","点选应用打开")),font=self.small,fill="#bed0f2")
        d.rounded_rectangle((493,20,620,58),18,fill="#263e68");d.ellipse((506,33,517,44),fill="#47d9a5");d.text((524,29),"通用预览",font=self.small,fill="white")
        d.text((25,91),"我的软件",font=ImageFont.truetype(FONT,19),fill="#1b2b47")
        d.text((25,119),"应用在本机启动；选用相机的软件会独占相机，退出后自动释放。",font=self.small,fill="#77859b")
        page_size=6;pages=max(1,(len(self.apps)+page_size-1)//page_size);self.page=min(self.page,pages-1);rows=self.apps[self.page*6:(self.page+1)*6]
        colors=["#e8edff","#ffefdf","#e3f7ef","#f2e9ff","#e2f2fb","#fff1e9"]
        for i,(aid,name) in enumerate(rows):
            col=i%2;row=i//2;x=22+col*302;y=151+row*91
            d.rounded_rectangle((x,y,x+286,y+78),16,fill="white",outline="#e2e8f2",width=1);d.rounded_rectangle((x+12,y+13,x+64,y+65),14,fill=colors[i%len(colors)])
            if aid=="caremotion":
                d.ellipse((x+28,y+21,x+49,y+42),outline="#5174d5",width=3);d.line((x+38,y+42,x+38,y+57),fill="#5174d5",width=4);d.line((x+38,y+47,x+26,y+54),fill="#5174d5",width=3);d.line((x+38,y+47,x+50,y+53),fill="#5174d5",width=3)
            elif aid=="signlink": d.text((x+21,y+20),"手",font=ImageFont.truetype(FONT,27),fill="#5174d5")
            elif aid=="cooker":
                d.ellipse((x+24,y+23,x+51,y+50),outline="#e98b4b",width=4);d.line((x+29,y+54,x+47,y+54),fill="#e98b4b",width=3)
            else:
                d.ellipse((x+25,y+24,x+51,y+50),outline="#5479d6",width=3);d.ellipse((x+33,y+32,x+43,y+42),fill="#5479d6")
            d.text((x+76,y+18),name[:12],font=ImageFont.truetype(FONT,16),fill="#263956")
            desc="已置顶 · 点按打开" if aid==self.profile.get("app") else "姿态辅助观察 · 手机可查看" if aid=="caremotion" else ("手语交流" if aid=="signlink" else "打开已安装应用")
            d.text((x+76,y+47),desc,font=self.small,fill="#8390a5");d.rounded_rectangle((x+239,y+25,x+274,y+55),10,fill="#edf2ff")
            d.polygon([(x+252,y+34),(x+252,y+46),(x+263,y+40)],fill="#527cf5")
        d.rounded_rectangle((22,435,618,468),12,fill="#e7edf8");d.text((37,443),f"‹ 返回桌面     {len(self.apps)} 个应用",font=self.small,fill="#61728f");d.text((278,443),f"{self.page+1} / {pages}",font=self.small,fill="#61728f")
        if self.page>0:d.rounded_rectangle((520,439,558,465),9,fill="white");d.text((532,440),"‹",font=ImageFont.truetype(FONT,20),fill="#526b9c")
        if self.page<pages-1:d.rounded_rectangle((568,439,610,465),9,fill="white");d.text((582,440),"›",font=ImageFont.truetype(FONT,20),fill="#526b9c")
        if self.toast and time.monotonic()<self.toast_until:d.rounded_rectangle((130,202,510,260),16,fill="#172a4e");d.text((155,218),self.toast,font=self.font,fill="white")
        return im
    def run(self):
        from maix import image
        last_page=None
        while not self.api.need_exit():
            if last_page!=self.page:
                canvas=self.render()
                self.screen.show(image.from_bytes(WIDTH,HEIGHT,image.Format.FMT_RGB888,canvas.tobytes()))
                last_page=self.page
            while self.touch.available():
                x,y,pressed=self.touch.read();tap=pressed and not self.pressed;self.pressed=bool(pressed)
                if not tap:continue
                if 493<=x<=620 and 18<=y<=62:
                    self.api.switch_app('caremotion',-1,'preview');return
                if y>=435:
                    if x<160:return
                    if x>=568:self.page+=1
                    elif x>=520:self.page=max(0,self.page-1)
                    continue
                if 151<=y<424:
                    row=(y-151)//91;col=0 if x<320 else 1;idx=self.page*6+row*2+col
                    if not (22<=x-col*302<=308 and (y-151)%91<79):continue
                    if idx<len(self.apps):self.api.switch_app(self.apps[idx][0]);return
            time.sleep(.04)

def main():
    from maix import app,display,touchscreen,image
    image.load_font("pinehub",FONT,size=26);image.set_default_font("pinehub")
    screen=display.Display(width=WIDTH,height=HEIGHT);touch=touchscreen.TouchScreen()
    try:Hub(screen,touch,app).run()
    finally:screen.close()
if __name__=="__main__":main()
