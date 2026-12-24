import {useEffect, useRef, useState} from 'react'
import {BellRing, Volume2, VolumeX, Monitor, TriangleAlert, Video, Check, Bell, Play, Pause, Camera, Activity} from 'lucide-react'
import './care-alerts.css'

type Review={state:'pending'|'done'|'limited'|'skipped'|'error', text?:string, model?:string}
export function ReviewLine({review}:{review?:Review}){
  if(!review)return null
  const result={skipped:'多人或轨迹不明确，本次仅在 CAM 本机判断，未发送画面。',pending:'正在复核单帧，请勿等待结果再联系家人',done:review.text||'无法判断',limited:'本次因限频或额度上限未发送',error:'复核未完成，请检查 CAM 联网和官方服务'}[review.state]
  return <div className="reviewLine"><strong>{review.model||'MiniCPM-V'} · 单帧参考</strong><div>{result}</div></div>
}
type Proof={key:string,total:number,received:number}
export type CareEvent = {proof?:Proof,dwellSince?:number,trackId?:number,source?:string,review?:Review,id:number, kind:string, title:string, age:number, at:number}
type Alert = {trackId?:number,key:string, kind:string, device:string, time:number, test?:boolean}
export type Dwell = {trackId?:number,dwellLevel?:'normal'|'warning'|'alarm',dwellSeconds?:number,dwellSince?:number,dwellPaused?:boolean}
export function DwellLine({row}:{row:Dwell}){
  if(row.dwellSeconds==null)return null
  const mins=Math.floor(row.dwellSeconds/60)
  const label=row.dwellLevel==='alarm'?'警报 · 请核实':row.dwellLevel==='warning'?'预警 · 提醒活动':'原地停留'
  return <div className={'dwellLine '+row.dwellLevel}><strong>{label}</strong><span>{mins>=60?`${Math.floor(mins/60)} 小时 `:''}{mins%60} 分钟 {row.dwellSeconds%60} 秒{row.dwellPaused?' · 暂停':''}</span></div>
}
type Props = {
  tracks?:Dwell[],
  device:string, deviceKey:string, owner:boolean, live:boolean, controls:boolean,
  events?:CareEvent[], view:()=>void
}
const rules:Record<string,{title:string,detail:string}> = {
  motion_falling:{title:'疑似跌倒动作',detail:'30 帧时序模型首次识别到下降动作，请查看回放。尚不能确认跌倒。'},
  motion_low:{title:'疑似低位姿态',detail:'30 帧时序模型发现低位迹象，可能是坐下或正常休息，请查看画面。'},
  posture_warning:{title:'横卧或倾斜已满 15 秒',detail:'请留意对方是否需要帮助。持续满 30 秒将升级为严重警报。'},
  dwell_alarm:{title:'原地停留已满 2 小时',detail:'同一轨迹长时间停留在相近位置，可能正在休息，无法判断是否需要帮助。'},
  cam_lstm:{title:'CAM 疑似跌倒',detail:'设备端 LSTM 检测到快速下降及横卧变化，请人工核实。'},
  possible_fall:{title:'疑似跌倒',detail:'从站立快速下降后转为横卧。'},
  temporal_fall:{title:'时序模型疑似跌倒',detail:'独立电脑端研究模型检测到持续动作变化，请人工核实。'},
  long_posture:{title:'持续横卧或倾斜',detail:'这一姿态已持续至少 30 秒，也可能是正常休息。'},
  repeated_rise:{title:'短时间内反复起身',detail:'90 秒内至少出现 3 次从坐姿到站立的变化。'}
}
const recentSeconds=60
const storageKey='pinesight.care.read.v1'
function readKeys():string[]{
  try {
    const keys=JSON.parse(sessionStorage.getItem(storageKey)||'[]')
    return Array.isArray(keys)?keys.filter(k=>typeof k==='string').slice(-80):[]
  } catch {return []}
}
function priority(a:Alert){return a.test?2:(a.kind==='cam_lstm'||a.kind==='possible_fall'||a.kind==='temporal_fall'||a.kind==='dwell_alarm'||a.kind==='long_posture')?0:1}
const eventKey=(deviceKey:string,e:CareEvent)=>e.kind==='dwell_alarm'&&e.dwellSince!=null?
  'dwell:'+JSON.stringify([deviceKey,e.trackId,e.dwellSince]):JSON.stringify([deviceKey,e.at,e.id,e.kind])

export function EvidenceView({proof}:{proof:Proof}){
  const [frame,seek]=useState(proof.total-1)
  const [playing,play]=useState(false),[failed,fail]=useState(false),[loaded,mark]=useState(-1)
  const complete=proof.received===proof.total
  useEffect(()=>{
    if(!playing||failed||loaded!==frame)return
    if(frame===proof.total-1){play(false);return}
    const timer=window.setTimeout(()=>seek(i=>i+1),125)
    return ()=>clearTimeout(timer)
  },[playing,failed,frame,loaded,proof.total])
  if(failed)return <div className="proofLost">截图已失效或当前配对无权查看，请核实实时画面。</div>
  return <div className="proofBox">
    <div className="proofImage"><img key={frame} src={`/api/care/proof/${proof.key}/${frame}`} alt="事件触发画面" onLoad={()=>mark(frame)} onError={()=>fail(true)}/>
      <span><Camera size={13}/>{frame===proof.total-1?'触发截图':'事件回放'}</span></div>
    {proof.total>1&&<div className="proofControls">
      <button disabled={!complete} onClick={()=>{if(!playing&&frame===proof.total-1)seek(0);play(!playing)}}>
        {playing?<Pause size={15}/>:<Play size={15}/>}{!complete?'接收中':playing?'暂停':'回放'}</button>
      <input type="range" disabled={!complete} aria-label="逐帧查看" value={frame} min={0} max={proof.total-1} onChange={e=>{play(false);seek(Number(e.target.value))}}/>
      <span>{complete?frame+1:proof.received}/{proof.total} 帧</span>
    </div>}
    {proof.total>1&&<small>逐帧回放 · 8 帧/秒，非原速{proof.total<30?' · 仅收到部分窗口':''}</small>}
  </div>
}

export function EvidenceHistory({proof}:{proof:Proof}){
  const [open,toggle]=useState(false)
  return <details className="proofHistory" onToggle={e=>toggle(e.currentTarget.open)}>
    <summary>查看截图{proof.total>1?`与 ${proof.total} 帧回放`:''}</summary>
    {open&&<EvidenceView key={proof.key} proof={proof}/>}
  </details>
}
const postureSigns=['posture_warning','motion_falling','motion_low']
const urgentFalls=['long_posture','possible_fall','temporal_fall','cam_lstm']
function mergeAlerts(previous:Alert[],arrivals:Alert[]){
  const queue=previous.filter(a=>!a.test)
  for(const item of arrivals){
    // A red alert supersedes a pending warning for this track, never a neighbour.
    if(item.trackId!=null&&(postureSigns.includes(item.kind)||urgentFalls.includes(item.kind))){
      if(postureSigns.includes(item.kind)&&queue.some(a=>a.trackId===item.trackId&&urgentFalls.includes(a.kind)&&Math.abs(a.time-item.time)<35_000))continue
      for(let i=queue.length-1;i>=0;i--){
        const a=queue[i]
        if(a.trackId===item.trackId&&postureSigns.includes(a.kind)&&Math.abs(a.time-item.time)<35_000)queue.splice(i,1)
      }
    }
    queue.push(item)
  }
  return queue.sort((a,b)=>priority(a)-priority(b)||a.time-b.time)
}
function chime(context:AudioContext){
  for(const [i,hz] of [660,880,660].entries()){
    const start=context.currentTime+i*.24
    const tone=context.createOscillator(), gain=context.createGain()
    tone.frequency.value=hz
    gain.gain.setValueAtTime(0,start)
    gain.gain.linearRampToValueAtTime(.12,start+.025)
    gain.gain.exponentialRampToValueAtTime(.001,start+.21)
    tone.connect(gain).connect(context.destination)
    tone.start(start);tone.stop(start+.22)
  }
}

// Keep this mounted across every tab. Acknowledgement is local, never a remote all-clear.
export function CareAlerts({device,deviceKey,owner,live,controls,events,tracks,view}:Props){
  const [hidden,setHidden]=useState<string[]>([])
  const zoneKey=(r:Dwell)=>JSON.stringify([deviceKey,r.trackId,r.dwellSince])
  const warnings=live?tracks?.filter(r=>r.dwellLevel==='warning'&&!hidden.includes(zoneKey(r))):undefined
  const [queue,setQueue]=useState<Alert[]>([])
  const [seen]=useState(()=>new Set(readKeys()))
  const [sound,setSound]=useState(false),[desktop,setDesktop]=useState(false)
  const [notice,setNotice]=useState('')
  const audio=useRef<AudioContext|null>(null)
  const box=useRef<HTMLDialogElement>(null)
  const active=queue[0]
  const event=live&&active&&!active.test?events?.find(e=>eventKey(deviceKey,e)===active.key):undefined
  const review=event?.review
  const supported=owner && window.isSecureContext && 'Notification' in window
  const available=!!active

  useEffect(()=>{
    if(!live)return
    const arrivals:Alert[]=[]
    // Also surface an ongoing alarm on reconnect after the event log has expired.
    for(const r of tracks||[]){
      if(r.dwellLevel!=='alarm'||r.dwellSince==null)continue
      const key='dwell:'+zoneKey(r)
      if(seen.has(key))continue
      seen.add(key)
      arrivals.push({key,trackId:r.trackId,kind:'dwell_alarm',device,time:Date.now()})
    }
    for(const e of events||[]){
      if(!Object.hasOwn(rules,e.kind)||!Number.isFinite(e.age)||e.age<0||e.age>recentSeconds||!Number.isFinite(e.at))continue
      // at is a board monotonic timestamp; sequence numbers restart on every capture.
      const key=eventKey(deviceKey,e)
      if(seen.has(key))continue
      seen.add(key)
      arrivals.push({key,trackId:e.trackId,kind:e.kind==='possible_fall'&&e.source==='cam_lstm'?'cam_lstm':e.kind,device,time:Date.now()-e.age*1000})
    }
    if(arrivals.length)setQueue(prev=>mergeAlerts(prev,arrivals))
  },[live,events,tracks,device,deviceKey,seen])

  useEffect(()=>()=>{void audio.current?.close()},[])
  useEffect(()=>{
    if(!available)return
    const dialog=box.current!
    dialog.showModal()
    return ()=>dialog.close()
  },[available])
  useEffect(()=>{
    if(!active)return
    const ctx=audio.current
    if(sound&&ctx)void ctx.resume().then(()=>chime(ctx)).catch(()=>setNotice('提示音未能播放，请检查浏览器声音权限。'))
    if(!desktop||!supported)return
    try {
      const notification=new Notification(active.test?'CareMotion · 测试提醒':priority(active)===0?'CareMotion · 严重警报':'CareMotion · 黄色预警',{
        body:active.test?'本次为演练，没有真实事件。':'请打开 CareMotion 核实情况。',
        tag:'pinesight-care',icon:'/pine.png',silent:true
      })
      notification.onclick=()=>{window.focus();notification.close()}
      notification.onerror=()=>setNotice('桌面通知未能送达，请检查系统通知设置。')
      return ()=>notification.close()
    } catch {setDesktop(false);setNotice('桌面通知不可用，页面弹窗仍可用。')}
  },[active,sound,desktop,supported])

  async function toggleSound(){
    setNotice('')
    if(sound){setSound(false);return}
    try {
      const ctx=audio.current??(audio.current=new AudioContext())
      await ctx.resume();chime(ctx);setSound(true)
    } catch {setNotice('此浏览器未允许声音，页面弹窗仍可用。')}
  }
  async function toggleDesktop(){
    setNotice('')
    if(desktop){setDesktop(false);return}
    try {
      const permission=await Notification.requestPermission()
      if(permission==='granted'){setDesktop(true);return}
    } catch { /* leave in-page alerts active */ }
    setNotice('未获得桌面通知权限，请检查浏览器设置。页面弹窗仍可用。')
  }
  function dismiss(){
    if(!active)return
    if(!active.test){
      try {sessionStorage.setItem(storageKey,JSON.stringify([...new Set([...readKeys(),active.key])].slice(-80)))}catch{/* memory-only */}
    }
    setQueue(prev=>prev.filter(item=>item.key!==active.key))
  }
  function test(){
    setQueue(prev=>prev.length?prev:[{key:'test',kind:'possible_fall',device,time:Date.now(),test:true}])
  }
  return <>
    {controls&&<section className="careAlertBar" aria-label="观察提醒">
      <div className="careAlertIntro"><BellRing size={20}/><div><b>CareMotion · 应用内通知已开启</b>
        <p>{live?'正在接收本台 CAM 的事件。':'等待 CareMotion 实时连接。'}{owner?'请保持网页运行。':'请保持前台观看，锁屏或配对到期后无法保证提醒。'}</p></div></div>
      <div className="careAlertActions">
        <button aria-pressed={sound} onClick={toggleSound}>{sound?<Volume2/>:<VolumeX/>}{sound?'关闭提示音':'开启提示音'}</button>
        {supported&&<button aria-pressed={desktop} onClick={toggleDesktop}><Monitor/>{desktop?'关闭桌面通知':'开启桌面通知'}</button>}
        <button onClick={test}><Bell/>测试提醒</button>
      </div>
      {notice&&<p role="status">{notice}</p>}
    </section>}
    {warnings?.map(r=><section key={zoneKey(r)} role="status" className="dwellNotice">
      <div><b>停留预警 · {device} · 轨迹 #{r.trackId}</b><p>已在原地停留 1 小时以上，可以提醒对方适当活动。</p></div>
      <button onClick={()=>setHidden(old=>[...old.slice(-39),zoneKey(r)])}>知道了</button>
    </section>)}
    {active&&<dialog ref={box} role="alertdialog" aria-labelledby="care-alert-title" aria-describedby="care-alert-body"
        className={'careAlertDialog '+(active.test?'exercise':priority(active)===0?'urgent':'watch')}
        onCancel={e=>e.preventDefault()}>
      <div className="careBrand"><Activity size={18}/> CareMotion <span>居家观察</span></div>
      <div className="careAlertHead"><TriangleAlert size={23}/>{active.test?'测试提醒 · 非真实事件':priority(active)===0?'严重警报 · 请立即核实':'黄色预警 · 请留意'}
        {queue.length>1&&<small>另有 {queue.length-1} 条</small>}</div>
      <div className="careAlertBody" key={active.key} aria-live="assertive">
        <h2 id="care-alert-title">{active.test?'模拟 · ':''}{rules[active.kind].title}</h2>
        <div className="careAlertSource">{active.device}{active.trackId!=null?` · 轨迹 #${active.trackId}`:''} · 约 {new Date(active.time).toLocaleTimeString('zh-CN',{hour12:false})}</div>
        {!active.test&&(event?.proof?<EvidenceView key={event.proof.key} proof={event.proof}/>:<div className="proofLost">{live&&event&&event.age<5?'正在等待事件截图…':'未收到可用截图，请直接核实。'}</div>)}
        <p id="care-alert-body">{active.test?'这是本机弹窗演练，不会通知其他设备，也不会触发求助。':rules[active.kind].detail+(priority(active)===0?' 请直接联系家人或请附近的人核实情况。':'')}</p>
        <ReviewLine review={review}/>
        {!live&&!active.test&&<p className="careAlertLost">实时连接已中断，无法确认当前情况。</p>}
        {!active.test&&<small>这是辅助判断，未自动呼救。「已读」仅关闭本页提醒，不代表风险解除。</small>}
        <div className="careAlertButtons">
          <button onClick={dismiss}><Check size={18}/>{active.test?'结束测试':'我已读'}</button>
          {!active.test&&<button onClick={()=>{dismiss();view()}}><Video size={18}/>查看观察页</button>}
        </div>
      </div>
    </dialog>}
  </>
}
