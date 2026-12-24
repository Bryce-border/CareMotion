"""Run after npm run build with a Playwright Chromium install. No camera, server, or real notifications."""

from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

DIST = Path(__file__).resolve().parents[1] / "web" / "dist-hub"


def check(browser, owner):
    page = browser.new_page(viewport={"width": 1200 if owner else 375, "height": 820})
    page.set_default_timeout(5100)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    state = dict(
        consoleVersion="0.8.0",
        temporalEnabled=True,
        temporalStatus="idle",
        device="客厅 CAM",
        owner=owner,
        state="waiting",
        scene="general",
        meta=None,
        seq=0,
    )
    if owner:
        state.update(host="test-cam", hosts=["test-cam"])
    o5 = dict(
        profile="cooker",
        hasTemplate=True,
        savedCooker=False,
        rev="test",
        presets={},
        busy=False,
        legacy=False,
    )

    def respond(route):
        path = urlparse(route.request.url).path
        if path.startswith('/api/care/proof/'):
            from PIL import Image,ImageDraw
            import io
            i=int(path.split('/')[-1]); img=Image.new('RGB',(320,240),'#bed4de')
            d=ImageDraw.Draw(img);d.rectangle((0,156,320,240),fill='#95adb7')
            d.rectangle((26,40,106,107),fill='#f4f8f5');d.rectangle((200,96,286,154),fill='#687d81')
            x=90+i;d.ellipse((x-23,169,x,192),fill='#31435d');d.line((x,180,x+65,185,x+115,175),fill='#31435d',width=14)
            d.text((8,218),f'SYNTHETIC / {i+1:02}',fill='white');out=io.BytesIO();img.save(out,'JPEG')
            route.fulfill(body=out.getvalue(),content_type='image/jpeg');return
        if path.startswith("/api/"):
            data = {
                "state": state,
                "events": [],
                "catalog": {"apps": [], "current": ""},
            }
            if path == "/api/board/o5/apply":
                assert owner
                profile = route.request.post_data_json["changes"]["harnessProfile"]
                o5.update(profile=profile, savedCooker=profile == "official")
            data.update(
                {
                    "board/o5/read": o5,
                    "board/o5/apply": o5,
                    "board/edge/read": dict(
                        profile=dict(
                            engine="motion",
                            interval=1,
                            target="all",
                            confidence=45,
                            draw=True,
                        ),
                        available=["motion"],
                    ),
                }
            )
            route.fulfill(json=data.get(path[5:], {}))
        else:
            route.fulfill(path=DIST / (path.strip("/") or "index.html"))

    page.route("**/*", respond)
    page.route_web_socket("**/stream", lambda ws: None)
    page.add_init_script(
        """window.sent=[];window.chimes=0;
      const osc=AudioContext.prototype.createOscillator;
      AudioContext.prototype.createOscillator=function(){window.chimes++;return osc.call(this)};
      window.Notification=class {
      static async requestPermission(){return 'granted'}
      constructor(title, options){window.sent.push([title,options.body])}
      close(){}
    }"""
    )
    page.goto("http://127.0.0.1:8898/" if owner else "http://192.168.10.17:8898/")

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    alert = page.get_by_role("alertdialog")
    button("CareMotion").click()
    expect(page.get_by_text("模型已加载 · 等待 CareMotion 共享画面")).to_be_visible()
    if owner:
        button("开启桌面通知").click()
    else:
        expect(button("开启桌面通知")).to_have_count(0)
    button("开启提示音").click()
    expect(button("关闭提示音")).to_be_visible()
    button("测试提醒").click()
    expect(alert).to_contain_text("非真实事件")
    button("结束测试").click()
    button("应用中心").click()

    def event(kind, at, age=1):
        return {"id": 1, "kind": kind, "at": at, "age": age, "title": "模拟数据"}

    events = [event("possible_fall", 20, 90)]
    state.update(
        state="live",
        meta={
            "app": "caremotion",
            "care": {"events": events, "pose": "lying", "people": 1},
            "motion": 0,
            "light": 50,
        },
    )
    page.wait_for_timeout(1450)
    expect(alert).to_have_count(0)
    events.extend([event("posture_warning", 120), event("possible_fall", 121)])
    expect(alert).to_contain_text("疑似跌倒")
    expect(alert).to_contain_text("另有 1 条")
    events[-1]["review"] = {
        "state": "done",
        "model": "MiniCPM-V-4.7-1B",
        "text": "疑似在床或沙发上休息",
    }
    expect(alert).to_contain_text("疑似在床或沙发上休息")
    expect(alert).to_contain_text("请立即核实")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    button("我已读").click()
    expect(alert).to_contain_text("横卧或倾斜已满 15 秒")
    button("查看观察页").click()
    expect(button("测试提醒")).to_be_visible()
    page.wait_for_timeout(1300)
    expect(alert).to_have_count(0)
    if owner:
        assert len(page.evaluate("window.sent")) == 3
    page.reload()
    expect(button("测试提醒")).to_be_visible()
    expect(alert).to_have_count(0)
    # Simulate both a 0.2 board above and an upgraded 0.3 board below.
    care = state["meta"]["care"]
    care.update(
        quality="tracking",
        score=94,
        validPoints=15,
        fps=23.7,
        shareFps=9.6,
        inferenceMs=17.4,
        trackSeconds=34.6,
        lostSeconds=0,
        elapsed=2,
        rises=1,
    )
    panel = page.get_by_role("region", name="感知质量")
    expect(panel).to_contain_text("姿态已确认")
    panel.locator("summary").click()
    for value in ("94%", "15 / 17", "23.7 fps", "9.6 fps", "17.4 ms", "34.6 s"):
        expect(panel.get_by_text(value, exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    care["temporal"] = {"state":"warming", "frames":17}
    panel_model = page.get_by_role("region", name="开源时序跌倒分析")
    expect(panel_model).to_contain_text("电脑端 ONNX · 不上传")
    expect(panel_model).to_contain_text("仅限本地实验分析")
    expect(panel_model).to_contain_text("17/30 帧")
    care["temporal"] = dict(state="ready", label="normal", score=.9917, frames=30, ms=42.7)
    expect(panel_model).to_contain_text("正常动作")
    expect(panel_model).to_contain_text("42.7 ms")
    panel_model.get_by_text("模型来源与设备范围").click()
    expect(panel_model).to_contain_text("fall-detection-vison")
    expect(panel_model).to_contain_text("未经 CareMotion 真实家庭验证")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    state["meta"]["care"]["temporal"] = {"state": "paused", "frames": 0}
    page.wait_for_timeout(1100)
    expect(panel_model).to_contain_text("暂停模型")
    expect(panel_model).not_to_contain_text("正常动作")
    events.append({**event("temporal_fall",155), "id":-155})
    expect(alert).to_contain_text("时序模型疑似跌倒")
    button("我已读").click()
    expect(alert).to_have_count(0)
    care["boardTemporal"] = dict(source="cam", state="ready", label="falling", score=.96, frames=30, windowSeconds=1.23, ms=15.3)
    expect(panel_model).to_contain_text("松果 CAM 本机")
    expect(panel_model).to_contain_text("30 秒红色警报")
    expect(panel_model).to_contain_text("15.3 ms")
    expect(panel_model).to_contain_text("覆盖 1.23 秒")
    events.append({**event("possible_fall",158), "id":158, "source":"cam_lstm"})
    expect(alert).to_contain_text("CAM 疑似跌倒")
    button("我已读").click()
    expect(alert).to_have_count(0)
    care.update(people=2,trackId=7,tracks=[
        dict(trackId=7,pose="lying",quality="tracking",elapsed=8,rises=0,validPoints=16,boardTemporal=care["boardTemporal"]),
        dict(trackId=12,pose="standing",quality="tracking",elapsed=0,rises=1,validPoints=17,boardTemporal=dict(state="warming",frames=21))])
    tracks=page.get_by_role("region",name="逐人观察")
    expect(tracks).to_contain_text("#7 · 横卧")
    expect(tracks).to_contain_text("#12 · 站立")
    expect(tracks).to_contain_text("21/30 帧")
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    events.append({**event("long_posture",159), "id":159,"trackId":7,"review":{"state":"skipped"}})
    expect(alert).to_contain_text("轨迹 #7")
    expect(alert).to_contain_text("未发送画面")
    button("我已读").click()
    if owner:
        button('开启桌面通知').click()
        expect(button('关闭桌面通知')).to_be_visible()
    button('开启提示音').click()
    expect(button('关闭提示音')).to_be_visible()
    proof=dict(key='a'*24,total=30,received=30)
    events.append({**event('motion_low',159.1),'id':401,'trackId':12,'proof':proof})
    expect(alert).to_contain_text('CareMotion')
    expect(alert).to_contain_text('黄色预警')
    expect(alert).to_contain_text('疑似低位姿态')
    expect(alert.locator('img')).to_have_attribute('src','/api/care/proof/'+'a'*24+'/29')
    expect(alert).to_contain_text('30/30 帧')
    assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    alert.locator('img').evaluate('(img)=>img.decode()')
    alert.screenshot(path=str(DIST.parents[1]/'local'/('warning-desktop.png' if owner else 'warning-mobile.png')))
    button('回放').click()
    expect(button('暂停')).to_be_visible()
    expect(alert).to_contain_text('事件回放')
    expect(alert).to_contain_text('触发截图',timeout=8500)
    events.append({**event('posture_warning',159.2),'id':402,'trackId':12,'proof':dict(proof,total=1,received=1)})
    expect(alert).to_contain_text('15 秒')
    events.append({**event('long_posture',159.3),'id':403,'trackId':12,'proof':dict(proof,total=1,received=1)})
    expect(alert.locator('.careAlertHead')).to_contain_text('严重警报')
    expect(alert).to_have_class('careAlertDialog urgent')
    expect(alert).to_contain_text('30 秒')
    expect(alert).not_to_contain_text('另有')
    alert.locator('img').evaluate('(img)=>img.decode()')
    alert.screenshot(path=str(DIST.parents[1]/'local'/('alarm-desktop.png' if owner else 'alarm-mobile.png')))
    button('我已读').click()
    expect(alert).to_have_count(0)
    before=page.evaluate("[window.sent.length,window.chimes]")
    care['tracks'][0].update(dwellLevel='warning',dwellSeconds=3600,dwellSince=12)
    events.append({**event('dwell_warning',160),'trackId':7,'id':160,'dwellSince':12})
    expect(page.locator('.dwellNotice')).to_contain_text('轨迹 #7')
    expect(tracks).to_contain_text('1 小时 0 分钟')
    expect(alert).to_have_count(0)
    assert page.evaluate("[window.sent.length,window.chimes]")==before
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    button('知道了').click()
    care['tracks'][0].update(dwellLevel='alarm',dwellSeconds=7200)
    events.append({**event('dwell_alarm',161),'trackId':7,'id':161,'dwellSince':12})
    expect(alert).to_contain_text('原地停留已满 2 小时')
    expect(alert).to_contain_text('请立即核实')
    expect(alert).to_contain_text('轨迹 #7')
    expect(alert).not_to_contain_text('另有')
    button('我已读').click()
    care['tracks'][0].update(dwellLevel='normal',dwellSeconds=0,dwellSince=8000)
    expect(tracks).to_contain_text('原地停留')
    expect(alert).to_have_count(0)
    assert page.evaluate('window.chimes')>before[1]
    assert len(page.evaluate('window.sent'))==before[0]+int(owner)
    care.pop("tracks"); care.pop("trackId");care["people"]=1
    care.pop("boardTemporal")
    care["activity"] = dict(
        period=300,
        periodic=True,
        samples=1,
        nextIn=170,
        sampleStatus="done",
        rows=[
            dict(
                index=1,
                at=1798000000,
                standing=12,
                sitting=44,
                leaning=0,
                lying=0,
                unknown=8,
                sample=dict(at=1798000001, code="READ", state="done"),
            )
        ],
    )
    log = page.get_by_role("region", name="本次活动记录")
    expect(log).to_contain_text("阅读")
    expect(log).to_contain_text("坐姿 44.0 秒")
    if owner:
        with page.expect_download() as downloaded:
            button("导出 CSV").click()
        assert "阅读" in downloaded.value.path().read_text("utf8")
    else:
        expect(button("导出 CSV")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    care.update(
        quality="temporarily_lost",
        reason="no_target",
        pose="unknown",
        people=0,
        score=None,
        validPoints=0,
        lostSeconds=0.4,
    )
    expect(panel).to_contain_text("短暂丢失")
    expect(panel).to_contain_text("0.4 s")
    expect(page.locator(".careHeader .live")).to_have_count(0)
    care.update(quality="partial", reason="weak", score=42)
    expect(panel).to_contain_text("仅尝试关联已有轨迹")
    expect(panel).to_contain_text("42%")
    care.update(quality="blocked", reason="multiple", pose="multiple", people=2)
    expect(panel).to_contain_text("检测到多人")
    expect(page.locator(".careHeader .live")).to_have_count(0)
    events.append(event("repeated_rise", 180))
    expect(alert).to_contain_text("反复起身")
    events.append(event("possible_fall", 181))
    expect(alert).to_contain_text("疑似跌倒")
    state.update(state="waiting", meta=None)
    expect(alert).to_contain_text("实时连接已中断")
    button("我已读").click()
    button("我已读").click()
    expect(alert).to_have_count(0)
    if owner:
        button("设备配置").click()
        page.get_by_role("button", name="官方 O5 模型").click()
        page.on("dialog", lambda d: d.accept())
        button("使用官方默认配置").click()
        expect(button("恢复 COOKer 配置")).to_be_visible()
        expect(button("应用 O5 设置")).to_be_disabled()
        button("恢复 COOKer 配置").click()
        expect(button("使用官方默认配置")).to_be_visible()
    assert not errors, errors
    page.close()
    print(("desktop" if owner else "mobile"), "PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        import os

        browser = pw.chromium.launch(executable_path=os.getenv("TEST_CHROMIUM"))
        for owner in (True, False):
            check(browser, owner)
        browser.close()
