import {ActivityLog, type ActivityData} from './ActivityLog'
import {useEffect,useRef,useState, type ReactNode} from 'react'
import {createRoot} from 'react-dom/client'
import {Video,History,Cctv,LayoutGrid,Settings2,Settings,Smartphone,ChevronDown,ChevronRight,Plus,Clock3,ArrowUp,Pause,Play,Scan,Maximize,Minimize,Camera,ZoomIn,ZoomOut,X,Sparkles,ChefHat,ScanEye,Leaf,PawPrint,Check,Monitor,Wifi,Trash2,ArrowRight,Download,RefreshCw,SlidersHorizontal,Activity,EyeOff,ShieldCheck,Sun,Box,PersonStanding,Bookmark,Radio,Focus,CircleHelp,Cpu,Link2,Unplug,Utensils,Flame,BookOpen,LoaderCircle,Search,Image as ImageIcon,Ellipsis,CheckCircle2,Info} from 'lucide-react'
import './style.css'
import {FallPanel, type TemporalData} from './FallPanel'
import {CareAlerts, EvidenceHistory, DwellLine, type Dwell, ReviewLine, type CareEvent} from './CareAlerts'
import {PoseQuality, qualityLabel, type Quality} from './PoseQuality'
import {BoardStudio} from './BoardStudio'

type PersonTrack=Quality & Dwell & {trackId:number,pose:string,elapsed:number,rises:number,boardTemporal?:TemporalData}
type Meta={modelName?:string,exposure?:string,whitePct?:number,tooBright?:boolean,motion:number,light:number,box:number[]|null,app?:string,engine?:string,issue?:string,objects?:Array<{name:string,score:number,rect:number[],points?:number[]}>,care?:Quality & Dwell & {tracks?:PersonTrack[],ambiguous?:number,overflow?:number,capacity?:number,activity?:ActivityData,cloud?:boolean,reviewCount?:number,tracker?:string,trackId?:number,mount?:string,pose:string,people:number,elapsed:number,rises:number,classification?:string,events:CareEvent[],boardTemporal?:TemporalData,temporal?:TemporalData}}
type State={consoleVersion?:string,temporalEnabled?:boolean,temporalStatus?:string,device?:string,owner:boolean,state:string,scene:string,host:string,hosts:string[],model:string,provider:string,auto:boolean,sharing:boolean,canConfigure:boolean,sensitivity:number,meta:Meta|null,seq:number}
type SceneEvent={id:number,ts:number,title:string,detail:string,scene:string}
type Phone={observation?:boolean,url:string,ips:string[],qr:string,paired:boolean,left:number,canConfigure:boolean}
const scenes=[{id:'general',name:'通用观察',desc:'查看场景明暗和移动范围，追踪画面变化。',icon:ScanEye,s:5},{id:'kitchen',name:'智能厨房',desc:'关注食材、烹饪动作与操作台的变化。',icon:ChefHat,s:8},{id:'pets',name:'宠物陪伴',desc:'对小范围移动更敏感，可询问宠物的活动。',icon:PawPrint,s:2},{id:'sort',name:'垃圾分类',desc:'观察镜头前的物品，可询问材质与分类。',icon:Leaf,s:6}]
const pages=[['实时监控',Video],['事件中心',History],['设备管理',Cctv],['场景模式',LayoutGrid],['设备配置',Cpu],['应用中心',LayoutGrid],['CareMotion',Activity]] as const
const sample=[['煎蛋完成装盘','将煎蛋盛到白色餐盘，操作从炉灶转到餐台。',42911,Utensils],['锅中加热','煎锅放在炉灶上，蛋液逐渐凝固。',42910,Flame],['蛋液倒入煎锅','一只手将碗中的蛋液倒入平底锅。',42909,ChefHat],['准备食材','正在用小碗搅拌鸡蛋，旁边放有蛋托。',42906,Box]] as const
const now=Date.now()/1000
const demoEvents:SceneEvent[]=sample.map(([title,detail],i)=>({id:-1-i,ts:now-[63,196,356,571][i],title,detail,scene:'kitchen'}))
const src=(e:SceneEvent)=>e.id<0?`/${sample[-e.id-1][2]}.jpg`:`/api/events/${e.id}`
const fmt=(d:Date)=>d.toTimeString().slice(0,8)
const day=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
const status:Record<string,string>={idle:'未连接',waiting:'等待设备共享',connecting:'正在连接',live:'实时在线',error:'连接异常'}
async function api(url:string,body?:object,method=body?'POST':'GET'){
 const r=await fetch('/api/'+url,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,cache:'no-store'})
 if(!r.ok){const err=await r.json().catch(()=>({})); throw Error(typeof err.detail==='string'?err.detail:r.status===403?'当前访问已结束，请在电脑重新配对。':'操作失败，请检查连接')}
 return r.json()
}
function Btn({title,children,onClick,active=false}:{title:string,children:ReactNode,onClick:()=>void,active?:boolean}){return <button title={title} aria-label={title} className={'icon '+(active?'active':'')} onClick={onClick}>{children}</button>}
function Switch({value,onChange,label}:{value:boolean,onChange:()=>void,label:string}){return <button role="switch" aria-label={label} aria-checked={value} className={'switch '+(value?'on':'')} onClick={onChange}><i/></button>}
function Modal({title,children,close}:{title:string,children:ReactNode,close:()=>void}){
 const dialog=useRef<HTMLDialogElement>(null)
 useEffect(()=>{const d=dialog.current!;d.showModal();return()=>d.close()},[])
 return <dialog ref={dialog} onCancel={close} onClick={e=>{if(e.target===dialog.current)close()}}><div className="dialogInner"><div className="between"><h2>{title}</h2><Btn title="关闭" onClick={close}><X/></Btn></div>{children}</div></dialog>
}
function PhoneShare({notify}:{notify:(s:string)=>void}){
 const [info,set]=useState<Phone>(),[ip,pick]=useState(''),[long,setLong]=useState(false)
 useEffect(()=>{let alive=true;const read=()=>api('share').then(d=>{if(alive){set(d);pick(p=>p||d.ips[0]||'')}}).catch(()=>{});read();const t=setInterval(read,1800);return()=>{alive=false;clearInterval(t)}},[])
 async function change(host:string){try{set(await api('share',{host,observation:long}))}catch(e){notify((e as Error).message)}}
 if(!info)return <p>正在读取共享状态…</p>
 return info.left>0?<><div className="pairbox">{info.paired?<><CheckCircle2 size={54}/><h3>手机已配对</h3></>:<><img src={info.qr}/><h3>用手机浏览器扫描一次性配对码</h3></>}<p>{info.paired?'共享':'配对码'}剩余 {Math.ceil(info.left/60)} 分钟 · {info.observation?'3 小时只读观察':'仅限本次观看'}</p></div><p>请使用同一可信 Wi-Fi，保持电脑服务运行。关闭此窗口不会停止共享。</p>{!info.observation&&<label className="shareEdit"><input type="checkbox" checked={info.canConfigure} onChange={async e=>{try{const d=await api('share/edit',{allow:e.target.checked});set({...info,canConfigure:d.canConfigure})}catch(err){notify((err as Error).message)}}}/><span><b>允许手机配置板端离线模型</b><small>不含官方 O5、API 密钥或设备凭证；停止共享后自动撤销。</small></span></label>}<button className="wide danger" onClick={()=>change('')}>立即停止共享</button></>:<><p>让一部手机只读查看演示或当前共享画面。选择电脑在同一 Wi-Fi 下的地址，手机无需安装应用。</p><label>电脑局域网地址<select value={ip} onChange={e=>pick(e.target.value)}>{info.ips.map(i=><option key={i}>{i}</option>)}</select></label><div className="notice">仅在可信私有网络使用。临时开启 8732 端口，局域网 HTTP 未加密，配对码限一台浏览器、30 分钟内有效。默认共享 30 分钟。勿在公共网络共享隐私画面。</div>{info.observation!=null?<label className="shareEdit"><input type="checkbox" checked={long} onChange={e=>setLong(e.target.checked)}/><span><b>配对后只读观察 3 小时</b><small>适合接收原地停留提醒。手机需保持网页在前台，锁屏不保证送达。</small></span></label>:<p>重启新版电脑服务可启用 3 小时只读观察。</p>}<button disabled={!ip} className="primary wide" onClick={()=>change(ip)}>{ip?'生成配对码':'未找到局域网地址'}</button></>
}
function Viewer({s,demo,notify,retry,snap}:{s:State,demo:boolean,notify:(s:string)=>void,retry:()=>void,snap:()=>void}){
 const el=useRef<HTMLDivElement>(null),vid=useRef<HTMLVideoElement>(null),img=useRef<HTMLImageElement>(null)
 const [paused,pause]=useState(false),[mark,setMark]=useState(true),[zoom,setZoom]=useState(false),[full,setFull]=useState(false),[date,setDate]=useState(new Date()),[ready,setReady]=useState(false)
 const live=s.state==='live',meta=s.meta
 useEffect(()=>{const t=setInterval(()=>{if(!paused)setDate(new Date())},1000);return()=>clearInterval(t)},[paused]);
 useEffect(()=>{function sync(){setFull(!!document.fullscreenElement)}document.addEventListener('fullscreenchange',sync);return()=>document.removeEventListener('fullscreenchange',sync)},[])
 useEffect(()=>{if(demo||!live||paused)return
 let url='',done=false,ws:WebSocket,t:number
 function open(){ws=new WebSocket(`ws://${location.host}/stream`);ws.onmessage=e=>{if(done||!img.current)return;URL.revokeObjectURL(url);url=URL.createObjectURL(e.data);img.current.src=url;setReady(true)};ws.onclose=()=>{if(!done){setReady(false);t=window.setTimeout(open,1500)}}}
 open();return()=>{done=true;clearTimeout(t);ws.close();URL.revokeObjectURL(url)}},[demo,live,paused])
 function play(){if(demo){if(paused)void vid.current?.play();else vid.current?.pause()}pause(!paused)}
 function capture(){const target=demo?vid.current:img.current;if(!target)return;const c=document.createElement('canvas');c.width=demo?1280:640;c.height=demo?720:480;try{c.getContext('2d')!.drawImage(target,0,0,c.width,c.height);const a=document.createElement('a');a.href=c.toDataURL('image/jpeg',.93);a.download=`PineSight-${Date.now()}.jpg`;a.click();notify('当前画面已下载')}catch{notify('暂时没有画面')}}
 async function fullscreen(){if(document.fullscreenElement)await document.exitFullscreen();else if(el.current?.requestFullscreen)await el.current.requestFullscreen();else setFull(!full)}
 const rect=meta?.box
 return <div ref={el} className={'viewer '+(full?'full':'')}><div className={"viewport "+(!demo&&live?"liveFrame":"")}>
 {!demo&&!live?<div className="offline"><div className="bigicon"><Cctv size={36}/></div><h2>{status[s.state]}</h2><p>{s.state==='error'?'请检查 USB 连接、授权和板端应用。':'在 CAM 打开 CareMotion，选择本地识别或云复核并共享。'}</p>{s.owner&&<button className="outline" onClick={retry}>连接设置</button>}</div>:<>
 <div className={'frame '+(zoom?'zoom':'')}>
 {demo?<video muted loop autoPlay playsInline poster="/42908.jpg" src="/kitchen.mp4" ref={vid} onPause={()=>pause(true)} onPlay={()=>pause(false)}/>:<img ref={img} alt=""/>}
 {mark&&demo&&<><div className="bounding person"><span>人员 98%</span></div><div className="bounding egg"><span>鸡蛋 94%</span></div></>}
 {mark&&!demo&&!paused&&rect&&meta!.motion>=s.sensitivity&&<div className="bounding" style={{left:`${rect[0]/64*100}%`,top:`${rect[1]/48*100}%`,width:`${(rect[2]-rect[0])/64*100}%`,height:`${(rect[3]-rect[1])/48*100}%`}}><span style={{top:0}}>画面变化</span></div>}
 </div><div className="osd"><span className="stamp"><i/>{paused?'已暂停':demo?'演示视频':ready?'实时':'接收中'}</span><span>{day(date)}　{fmt(date)}</span></div>
 {paused&&<button className="resume" onClick={play} aria-label="继续播放"><Play fill="white"/></button>}
 <div className="controls"><Btn title={paused?'继续播放':'暂停画面'} onClick={play}>{paused?<Play fill="currentColor"/>:<Pause fill="currentColor"/>}</Btn><Btn title="下载截图" onClick={capture}><Camera/></Btn>{!demo&&s.owner&&!paused&&<Btn title="抓拍到事件中心" onClick={snap}><Bookmark/></Btn>}<Btn title={zoom?'还原画面':'放大画面'} onClick={()=>setZoom(!zoom)}>{zoom?<ZoomOut/>:<ZoomIn/>}</Btn><b/><button className={'annot '+(mark?'checked':'')} onClick={()=>setMark(!mark)}><Scan/>AI 标注</button><span className="quality">{demo?'720P':'实时'}</span><Btn title={full?'退出全屏':'全屏查看'} onClick={fullscreen}>{full?<Minimize/>:<Maximize/>}</Btn></div></>}
 </div></div>
}
function Assistant({s,demo,scene,settings}:{s:State,demo:boolean,scene:typeof scenes[number],settings:()=>void}){
 const [q,setQ]=useState(''),[answer,respond]=useState(''),[loading,load]=useState(false),[confirm,askConsent]=useState('')
 const m=s.meta,live=s.state==='live',motion=m&&m.motion>=s.sensitivity
 const desc=demo?'画面中有 1 人正在厨房操作台前搅拌蛋液，台面上可见鸡蛋、面包和蔬菜。':m?`${motion?'检测到明显的画面变化':'当前画面相对稳定'}。相邻帧变化 ${m.motion}%，平均亮度 ${m.light}%。${m.light<20?'光线较暗，建议增加照明。':''}`:'连接后将显示松果 CAM 传来的画面变化和亮度信息。'
 const quick=demo?['正在做什么？','有哪些食材？']:s.model&&s.owner?['概括当前画面','有哪些变化？']:['画面亮度如何？','有移动吗？']
 async function send(question:string,consent=false){const text=question.trim();if(!text||loading)return;setQ('');
 if(demo){respond(/食材|物品|什么东西|鸡蛋/.test(text)?'操作台上有鸡蛋、吐司面包和一盒绿叶蔬菜，手里还有一只白色小碗。':/人|正在|动作|做什么/.test(text)?'一位穿粉色上衣的人正在用餐具搅拌碗里的蛋液。':'这是预置演示，可询问人物动作或食材。接入真机并配置视觉模型后可自由提问。');return}
 if(!s.model||!s.owner){respond(/亮|光/.test(text)?`当前平均亮度为 ${m?.light}%。`:/动|变化/.test(text)?`相邻帧变化 ${m?.motion}%，${motion?'超过':'未超过'}当前阈值。`:'本地模式支持查询亮度和移动。自由问答需在电脑端配置视觉模型。');return}
 if(!consent){askConsent(text);return}askConsent('');load(true);try{respond((await api('ask',{question:text,consent})).answer)}catch(e){respond((e as Error).message)}finally{load(false)}}
 return <aside className="assistant panel"><div className="aihead"><div className="between"><h2><Sparkles color="#416afa" fill="#416afa"/> AI 视觉助手</h2>{s.owner&&<Btn title="分析设置" onClick={settings}><SlidersHorizontal/></Btn>}</div><div className="sub"><span className="green"/>{demo?'演示分析':live?'本地分析中':'等待画面'}<em/> {scene.name}</div></div>
 <div className="aiBody"><div className="between"><h3>{answer?'助手回复':'场景摘要'}</h3>{answer?<button className="link" onClick={()=>respond('')}>返回摘要</button>:<span className="muted">{demo?'样例':m?'实时更新':'未开始'}</span>}</div><div className="summary" aria-live="polite">{loading?'正在分析这一帧…':answer||desc}</div>
 {!answer&&<div className="tags">{demo?<><span><PersonStanding/>人员 1</span><span><Box/>鸡蛋</span><span><Utensils/>餐具</span></>:m?<><span><Activity/>变化 {m.motion}%</span><span><Sun/>亮度 {m.light}%</span></>:null}</div>}
 <div className="spacer"/><div className="suggestions">{quick.map(t=><button key={t} disabled={loading||(!demo&&!live)} onClick={()=>send(t)}>{t}</button>)}</div>
 <form onSubmit={e=>{e.preventDefault();send(q)}}><input placeholder="问问当前画面…" aria-label="询问画面" disabled={!demo&&!live} maxLength={280} value={q} onChange={e=>setQ(e.target.value)}/><button title="发送" disabled={loading||!q.trim()}>{loading?<LoaderCircle/>:<ArrowUp/>}</button></form></div>
 {confirm&&<Modal title="发送单帧到视觉模型？" close={()=>askConsent('')}><p>将当前一帧和问题「{confirm}」发到 {s.provider} 的 {s.model}，可能产生费用。请确认画面不含隐私且已获许可。</p><button className="primary wide" onClick={()=>send(confirm,true)}>同意并分析一次</button></Modal>}
 </aside>
}
type CatalogRow={id:string,name:string,version:string,category:string,capabilities:string[],studio:boolean}
type DeviceProfile={host:string,label:string,role:string,app:string}
function FleetPanel({current,onConnect}:{current:string,onConnect:(host:string)=>void}){
 const [profiles,setProfiles]=useState<DeviceProfile[]>([]),[catalog,setCatalog]=useState<Record<string,CatalogRow[]>>({}),[msg,message]=useState(''),[busy,setBusy]=useState(false)
 async function refresh(){setBusy(true);try{
  const d=await api('devices');setProfiles(d.devices);message('');setCatalog({})
  await Promise.all(d.devices.map(async(p:DeviceProfile)=>{try{const r=await api(`catalog?host=${encodeURIComponent(p.host)}`);setCatalog(old=>({...old,[p.host]:r.apps}))}catch{setCatalog(old=>({...old,[p.host]:[]}))}}))
 }catch(e){message((e as Error).message)}finally{setBusy(false)}}
 useEffect(()=>{refresh()},[])
 function edit(p:DeviceProfile){setProfiles(a=>a.map(x=>x.host===p.host?p:x));message('')}
 async function save(p:DeviceProfile){setBusy(true);try{await api('devices/profile',p);message('已同步到 '+p.label+'，下次打开松果视界时生效。')}catch(e){message((e as Error).message)}finally{setBusy(false)}}
 return <div className="fleet"><div className="studioHero"><div><h2>设备与分工</h2><p>每台 CAM 可设置不同的名称、角色和置顶应用。点按设备屏幕才会启动软件。</p></div><button disabled={busy} className="outline" onClick={refresh}><RefreshCw/>刷新设备</button></div>
 {msg&&<p role="status" className="notice">{msg}</p>}<div className="fleetGrid">{profiles.map((p,i)=><article className={'panel fleetCard '+(p.host===current?'selected':'')} key={p.host}>
 <div className="between"><b>CAM {i+1} · {p.host}</b><span className="fleetNo">{p.host===current?'当前目标':'已登记'}</span></div>
 <label>设备名称<input maxLength={24} value={p.label} onChange={e=>edit({...p,label:e.target.value})}/></label>
 <label>设备角色<select value={p.role} onChange={e=>edit({...p,role:e.target.value})}>{['居家观察','厨房教练','无障碍沟通','通用巡检','自定义'].map(x=><option key={x}>{x}</option>)}</select></label>
 <label>置顶应用<select value={p.app} onChange={e=>edit({...p,app:e.target.value})}><option value="">未指定</option>{(catalog[p.host]||[]).filter(a=>a.id!=='pinesight').map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></label>
 <p className="fleetHost">{!catalog[p.host]?'读取设备中…':catalog[p.host].length?`${catalog[p.host].length} 个应用`:'无法读取目录，请检查授权和设备连接'}</p>
 <div className="fleetFooter"><button className="outline" disabled={busy||!p.label.trim()||!catalog[p.host]?.length} onClick={()=>save(p)}>同步到 CAM</button><button className="primary" disabled={busy} onClick={()=>onConnect(p.host)}>{p.host===current?'连接画面':'切换至此设备'}<ChevronRight/></button></div></article>)}</div>
 <p className="studioFootnote"><Info/>在电脑 local/.env 的 PINE_CAM_IPS 中填写每台 CAM 的独立地址。一次观察一路，切换设备前请先停止手机共享。</p></div>
}
const featured=['caremotion','cooker','signlink','greenloop','pine_kitchen','pine_shell','pinesight']
const icons:Record<string,typeof Activity>={caremotion:Activity,cooker:ChefHat,signlink:PersonStanding,greenloop:Leaf,pine_kitchen:Utensils,pine_shell:LayoutGrid,pinesight:ScanEye}
function AppCatalog({s,open}:{s:State,open:(i:number)=>void}){
 const [apps,setApps]=useState<CatalogRow[]>([]),[current,setCurrent]=useState(''),[err,setErr]=useState(''),[pending,setPending]=useState(true),[q,query]=useState(''),[all,toggle]=useState(false)
 async function read(){setPending(true);try{const d=await api('catalog');setApps(d.apps);setCurrent(d.current);setErr('')}catch(e){setErr((e as Error).message);setApps([])}finally{setPending(false)}}
 useEffect(()=>{read()},[s.host]);const active=s.state==='live'?s.meta?.app:current
 const mine=apps.filter(a=>a.studio||featured.includes(a.id)).sort((a,b)=>featured.indexOf(a.id)-featured.indexOf(b.id))
 const visible=q?apps.filter(a=>(a.name+a.id).toLowerCase().includes(q.toLowerCase())):all?apps:mine
 return <div className="catalog"><div className="hubLine"><div><h2>{s.device||'松果 CAM'}{s.owner?' · '+s.host:''}</h2><p>{pending?'正在读取真机应用…':err||`已安装 ${apps.length} 个应用。请在 CAM 屏幕上点按启动，网页只打开观察面板。`}</p></div><button className="outline" onClick={read} disabled={pending}><RefreshCw/>刷新目录</button></div>
 <div className="hubFilter"><div><button className={!all?'chosen':''} onClick={()=>{toggle(false);query('')}}>我的应用 {mine.length}</button><button className={all?'chosen':''} onClick={()=>{toggle(true);query('')}}>全部 {apps.length}</button></div><label><Search size={16}/><input value={q} placeholder="搜索应用名或 ID" onChange={e=>query(e.target.value)}/></label></div>
 <div className="catalogGrid">{visible.map(a=>{const Icon=icons[a.id]||Box;return <article className="panel catalogCard" key={a.id}><div className="appTitle"><i className={'appIcon '+a.id}><Icon/></i><div><h3>{a.name}</h3><small>{a.id} · v{a.version}</small></div></div>
 <p>{a.id==='caremotion'?'实时姿态、起身次数与待确认的变化':a.id==='pinesight'?'设备上点「通用预览」使用板端模型':a.studio?a.capabilities.join(' · '):'在 CAM 上打开，尚未接入实时调试。'}</p>
 <div className="between"><span className={'hubBadge '+(active===a.id?'running':'')}>{active===a.id?'运行中':a.studio?'已接入':'设备应用'}</span>{a.studio&&<button className="more" onClick={()=>open(a.id==='caremotion'?6:0)}>{a.id==='caremotion'?'打开观察页':'查看画面'}<ChevronRight/></button>}</div></article>})}</div>
 {!pending&&!err&&!visible.length&&<p className="notice">没有匹配的应用</p>}</div>
}
function CarePanel({s,demo,notify,retry,snap}:{s:State,demo:boolean,notify:(v:string)=>void,retry:()=>void,snap:()=>void}){
 const live=s.state==='live'&&s.meta?.app==='caremotion',c=live?s.meta?.care:undefined
 const meta=live?s.meta:null
 const blocked=!!(meta?.issue||meta?.tooBright)
 const multi=!!c?.tracks&&c.people>1
 const confirmed=!!c&&!blocked&&(c.quality?c.quality==='tracking':!['unknown','multiple','moving'].includes(c.pose))
 const statusLabel=blocked?'暂停判断':!live?'等待设备启动 CareMotion':confirmed?'实时观察中':(c&&qualityLabel(c))||'暂无可靠姿态'
 const names:Record<string,string>={moving:'机身晃动，暂停判断',unknown:'未识别 / 关键点不足',multiple:'多人画面，暂停行为判断',standing:'站立',sitting:'坐姿',leaning:'倾斜',lying:'横卧'}
 const title=meta?.tooBright?'画面过亮':blocked?'姿态识别不可用':multi?`多人观察 · 跟踪 ${c?.tracks?.length}/${c?.people} 人`:c?names[c.pose]||c.pose:'暂无姿态数据'
 return <div className="carePage">
 <div className="careHeader"><div><h2>CareMotion · 居家异常行为辅助观察</h2><p>基于设备姿态关键点的本地规则，不是医疗诊断或可靠的紧急报警系统。</p></div>
 <span className={'state '+(confirmed?'live':'')}><i/>{statusLabel}</span></div>
 {meta?.tooBright&&<div className="careLightAlert" role="alert"><Sun/><div><b>画面过亮，已暂停姿态判断</b><p>请在 CAM 右侧点「调暗」，或让镜头避开亮窗。光线恢复后会继续判断。</p></div></div>}
 <div className="mainGrid">{s.state==='live'&&!live?<div className="panel empty"><p>当前正在共享其他应用，请在 CAM 切换至 CareMotion。</p></div>:<Viewer key={s.state} s={s} demo={false} notify={notify} retry={retry} snap={snap}/>}
 <aside className="panel careAside"><h3>{s.device||'当前观察'}</h3><h2>{title}</h2>
 {multi&&c&&<section className="personList" aria-label="逐人观察">
  {c.tracks?.map(r=>{
   const m=r.boardTemporal
   const action=m?.state==='ready'?({normal:'常态',falling:'下降动作',fallen:'低位姿态'} as Record<string,string>)[m.label||'']:m?.state==='warming'?`${m.frames}/30 帧`:['weights','mismatch','runtime','error'].includes(m?.state||'')?'规则回退':'等待有效姿态'
   return <article key={r.trackId} className={r.pose==='lying'||r.pose==='leaning'?'low':''}>
    <div><b>#{r.trackId} · {r.quality==='tracking'?names[r.pose]:'姿态待确认'}</b><span>LSTM · {action}</span></div>
    <small>横卧 / 倾斜 {r.elapsed} 秒 · 起身 {r.rises} 次 · 关键点 {r.validPoints??0}/17</small>
    <DwellLine row={r}/>
   </article>})}
  {!!c.ambiguous&&<p>{c.ambiguous} 人重叠或匹配不明确，暂不判断这些人。</p>}
  {!!c.overflow&&<p>已达 {c.capacity} 人上限，另有 {c.overflow} 人未跟踪。</p>}
  <small>编号仅对应本次临时轨迹，遮挡后可能改变。多人时不自动发送云复核。</small>
 </section>}
 {multi&&c?.trackId!=null&&<p>下方指标对应轨迹 #{c.trackId}</p>}
 {!multi&&c&&<DwellLine row={c}/>}
 {c?.dwellSeconds!=null&&<p className="dwellGuide">原地 1 小时预警，2 小时警报。换姿势不重计，离开或断轨后重新计时。</p>}
 {c&&<PoseQuality data={c}/>}
 {confirmed&&c?.classification&&<p className="poseClass">官方人体姿态分类参考：{c.classification}</p>}
 <div className="careStats">
 <div><strong>{blocked||c?.quality==='lost'||c?.quality==='temporarily_lost'||c?.reason==='weak'?'—':c?.people??'—'}</strong><small>可见人数</small></div>
 <div><strong>{confirmed?c?.elapsed??'—':'—'}</strong><small>横卧 / 倾斜秒数</small></div>
 <div><strong>{confirmed?c?.rises??'—':'—'}</strong><small>90 秒起身次数</small></div></div>
 {meta?.exposure&&<div className="careLight"><div><Sun size={18}/><b>{meta.exposure}</b><span>近白区域 {meta.whitePct??'—'}%</span></div>
 <meter min={0} max={100} value={meta.whitePct??0} aria-label="近白区域占比"/>
 <small>{meta.exposure.endsWith(' ms')?'当前为手动曝光。光线变暗后，请在 CAM 点「自动」。':'在 CAM 上点「调暗」可缩短曝光时间。'}</small></div>}
 {(!meta?.tooBright||meta.issue&&!meta.issue.startsWith('大面积过亮'))&&<p>{meta?.issue||(c?.tracks?'最多同时观察 4 人。遮挡、交叉或正常休息可能造成误判或漏报。':'当前版本仅对单人姿态作辅助观察。')}</p>}
 {live&&c&&<div className="careModels">
   <div><span>板端姿态</span><b>{meta?.modelName?.replace('yolo11','YOLO11').replace('_pose',' Pose')|| (meta?.engine==='pose'?'YOLO11 Pose':'不可用')}</b></div>
   <div><span>人体跟踪</span><b>{c.tracker==='ByteTrack'?'ByteTrack'+(c.trackId!=null?' · #'+c.trackId:''):'基础规则'}</b></div>
   <div><span>MiniCPM-V</span><b>{multi?'多人仅本机判断':c.cloud?`事件复核 · ${c.reviewCount??0}/12`:'未启用'}</b></div>
   <small>{multi?'仅单人画面且已在设备上授权时，才会自动发送事件或定时采样。':c.cloud?'异常时向面壁 MAP 发一张图；如另选定时分析，每 5 分钟最多额外发一张，最多 6 张。结果不取消提醒。':'如需单帧复核，请在 CAM 启动时选「同意云复核并共享」。'}</small>
 </div>}
 {live&&<p>机身 IMU：{c?.mount==='stable'?'稳定':c?.mount==='moving'?'移动中，已暂停判断':'不可用，仅看姿态'}</p>}
 <p className="careDisclaimer">本功能不是医疗设备或紧急报警；请保留人工联系和照护方案。</p></aside></div>
 {c?.activity&&<ActivityLog data={c.activity} owner={s.owner}/>}
 {multi&&c?.trackId!=null&&<h2>轨迹 #{c.trackId} · 时序详情</h2>}
 <FallPanel board={live?c?.boardTemporal:undefined} data={live?c?.temporal:{state:s.temporalStatus||(s.temporalEnabled===false?'off':'unavailable')}}/>
 <section><h2>观察提醒与警报</h2><div className="careEvents">{c?.events?.length?[...c.events].reverse().map(e=><div className="panel" key={e.id}><Activity/><div><b>{e.title}</b><p>{e.age} 秒前 · {e.kind==='dwell_warning'?'日常活动提醒，非警报':'请直接联系家人核实情况'}</p>{e.proof&&<EvidenceHistory proof={e.proof}/>}<ReviewLine review={e.review}/></div></div>):<div className="panel empty"><ShieldCheck/><p>{live?'本次连接暂未收到事件，不代表环境安全。':'在 CAM 的松果视界打开 CareMotion，选择共享方式，然后在电脑连接。'}</p></div>}</div></section></div>
}
function App(){
 const first=useRef(true)
 const [s,set]=useState<State>(),[page,go]=useState(5),[modal,show]=useState(''),[msg,notify]=useState(''),[error,fail]=useState(''),[chosen,choose]=useState(''),[events,store]=useState<SceneEvent[]>([]),[item,select]=useState<SceneEvent>(),[search,filter]=useState(''),[source,setSource]=useState(''),[sceneId,setScene]=useState('kitchen')
 const owner=s?.owner??false,demo=s?.state==='idle',live=s?.state==='live',scene=scenes.find(a=>a.id===(demo?sceneId:s?.scene))||scenes[0]
 async function refresh(){const d:State=await api('state');if(first.current){go(d.meta?.app==='caremotion'?6:d.state==='live'?0:!d.owner?6:5);first.current=false}set(d);fail('');choose(h=>h||d.host)}
 async function history(){store(await api('events'))}
 useEffect(()=>{let timer:number;async function tick(){try{await refresh()}catch(e){set(undefined);fail((e as Error).message)}timer=window.setTimeout(tick,400)}
 async function init(){const code=location.hash.match(/^#pair=([a-zA-Z0-9_-]+)$/)?.[1];if(code){window.history.replaceState(null,'','/');await api('pair',{code}).catch(()=>{})}await tick()}init();return()=>clearTimeout(timer)},[])
 useEffect(()=>{if(!owner)return;const pull=()=>history().catch(()=>{});pull();const t=setInterval(pull,3500);return()=>clearInterval(t)},[owner]);
 useEffect(()=>{if(!msg)return;const t=setTimeout(()=>notify(''),2900);return()=>clearTimeout(t)},[msg]);
 async function action(path:string,b:object={},message='',method='POST'){
 try{await api(path,b,method);await refresh();await history();if(message)notify(message);return true}catch(e){notify((e as Error).message);return false}}
 async function connect(){if(await action('connect',{host:chosen})){show('');go(page===6?6:0)}}
 async function disconnect(){if(await action('disconnect',{},'电脑已断开。请在设备上停止共享。')){show('');go(0)}}
 function navigate(i:number){go(i);filter('');setSource(demo?'demo':'cam');show('')}
 async function apply(a:typeof scenes[number]){if(await action('config',{scene:a.id,sensitivity:a.s},`已切换为${a.name}`)){setScene(a.id);show('');go(0)}}
 const modes=<div className="modes">{scenes.map(a=><button key={a.id} onClick={()=>apply(a)} className={a.id===scene.id?'selected':''}><i><a.icon/></i><div><h3>{a.name}</h3><p>{a.desc}</p></div>{a.id===scene.id?<Check/>:<ChevronRight/>}</button>)}</div>
 if(!s)return <div className="loader"><img src="/pine.svg"/><h2>PineSight 松果视界</h2><p>{error||'正在连接本地服务…'}</p>{error&&<p>请确认电脑端已启动，或重新扫码配对。</p>}</div>
 const list=(page===1?(source==='demo'?demoEvents:events):demo?demoEvents:events.slice(0,4)).filter(e=>!search||(e.title+e.detail).includes(search))
 const eventList=list.length?<div className="eventGrid">{list.map(e=>{const Icon=e.id<0?sample[-e.id-1][3]:e.title==='手动抓拍'?Camera:Activity;return <button key={e.id} className="event panel" onClick={()=>select(e)}><div className="thumbnail"><img loading="lazy" src={src(e)} alt=""/><span>{page===1&&day(new Date(e.ts*1000))+' '}{fmt(new Date(e.ts*1000))}</span></div><div className="eventName"><Icon/>{e.title}<ChevronRight/></div></button>})}</div>:<div className="empty panel"><History/><p>{search?'没有匹配的事件。':'暂无记录。可在实时画面抓拍，或在设置中开启动态事件保存。'}</p></div>
 const settings=()=>show('平台设置'),devices=()=>{choose(s.host);show('接入设备')}
 return <><header><nav><button className="brand" onClick={()=>navigate(5)}><img src="/pine.svg"/>PineSight <span>松果视界</span></button>
 {<div className="navTabs">{(owner?[5,6,0,1,2,3,4]:s.canConfigure?[6,0,5,4]:[6,0,5]).map(i=>{const [name,Icon]=pages[i];return <button onClick={()=>navigate(i)} key={name} className={page===i?'current':''}><Icon/>{name}</button>})}</div>}
 <div className="utilities">{owner?<><span className="local"><span className="green"/>{s.sharing?'手机共享中':live?'CAM 实时调试':'本地服务'}</span><Btn title="平台设置" onClick={settings}><Settings/></Btn><button className="avatar" onClick={()=>show('关于松果视界')} aria-label="关于松果视界"><img src="/ridge.svg"/></button></>:<span className="local guest"><ShieldCheck/>只读观看</span>}</div></nav></header>
 <main><div className="pageTop"><div className="pageTitle"><h1>{page===0?<button onClick={()=>owner&&show('选择画面')} disabled={!owner}>{demo?'厨房摄像头':'松果 CAM'}{owner&&<ChevronDown/>}</button>:pages[page][0]}</h1>{page===0&&<span className={'state '+(live?'live':'')}><i/>{demo?'演示模式':status[s.state]}</span>}</div>
 {owner&&<div className="buttons">{[0,5,6].includes(page)&&<button className="outline" onClick={()=>show('手机观看')}><Smartphone/>手机观看</button>}{[0,2,5,6].includes(page)&&<button className="primary" onClick={devices}>{demo?<Plus/>:<Settings2/>}{demo?'接入设备':'连接管理'}</button>}</div>}</div>
 <CareAlerts key={s.host||s.device} device={s.device||'松果 CAM'} deviceKey={s.host||s.device||'CAM'} owner={owner}
   controls={page===6} live={live&&s.meta?.app==='caremotion'} events={s.meta?.care?.events} tracks={s.meta?.care?.tracks}
   view={()=>{select(undefined);navigate(6);window.scrollTo(0,0)}}/>
 {page===0&&<><div className="mainGrid"><Viewer key={s.state} s={s} demo={demo} notify={notify} retry={devices} snap={()=>action('snapshot',{},'已保存到事件中心')}/><Assistant key={s.state+scene.id} s={s} demo={demo} scene={scene} settings={()=>show('分析设置')}/></div>
 {owner&&<section><div className="between"><h2>最近事件{demo&&<small>演示</small>}</h2><button className="more" onClick={()=>navigate(1)}>查看全部<ChevronRight/></button></div>{eventList}</section>}</>}
 {[0,6].includes(page)&&live&&<details className="diagnostics"><summary>应用调试 · {s.meta?.app||'CAM'} · 帧 #{s.seq}</summary><pre>{JSON.stringify(s.meta,null,2)}</pre></details>}
 {page===1&&<><div className="filters"><div>{['真机记录','演示事件'].map((name,i)=><button key={name} className={(source==='demo')===!!i?'selected':''} onClick={()=>setSource(i?'demo':'cam')}>{name}</button>)}</div><label><Search/><input placeholder="搜索事件" value={search} onChange={e=>filter(e.target.value)}/></label></div>{eventList}</>}
 {page===2&&<FleetPanel current={s.host} onConnect={async h=>{choose(h);if(await action('connect',{host:h},'已切换目标设备'))navigate(0)}}/>}
 {page===3&&<><p className="intro">切换场景会更新移动阈值与视觉模型的提问方式。演示视频和样例标注不会随之改变。</p>{modes}</>}
 {page===5&&<AppCatalog s={s} open={navigate}/>}
 {page===6&&<CarePanel s={s} demo={demo} notify={notify} retry={devices} snap={()=>action('snapshot',{},'已保存到事件中心')}/>}
 {page===4&&<BoardStudio key={s.host} owner={owner} canConfigure={s.canConfigure} host={s.host} notify={notify}/>}
 </main>
 {modal&&<Modal title={modal} close={()=>show('')}>
 {modal==='手机观看'&&<PhoneShare notify={notify}/>}
 {modal==='选择画面'&&<div className="modes"><button onClick={()=>demo?show(''):disconnect()}><i><Video/></i><div><h3>厨房摄像头</h3><p>演示视频 · 预设分析与标注</p></div>{demo&&<Check/>}</button><button onClick={devices}><i><Cctv/></i><div><h3>松果 CAM</h3><p>{s.host} · {status[s.state]}</p></div><ChevronRight/></button></div>}
 {modal==='接入设备'&&<><p>在 CAM 的 CareMotion 选择本地识别或云复核，或在通用预览点「开始共享」。电脑通过已授权的 SSH 读取画面，不会远程打开摄像头。</p><label>设备地址<select value={chosen} onChange={e=>choose(e.target.value)}>{s.hosts.map(h=><option key={h}>{h}</option>)}</select></label><p className="notice">{s.state==='error'?'连接失败。请确认主机指纹已登记、SSH 密钥已授权，且已安装板端应用。':'默认仅在本机查看，不保存画面。切换至其他 CAM 前请先停止手机共享。'}</p><button className="primary wide" onClick={connect}><Link2/>{demo?'连接摄像头':'重新连接'}</button>{!demo&&<button className="wide danger" onClick={disconnect}>断开并返回演示</button>}</>}
 {modal==='分析设置'&&<>{modes}<button className="outline wide" onClick={settings}>模型与隐私设置<ChevronRight/></button></>}
 {modal==='平台设置'&&<><div className="setting"><div><h3>保存动态事件</h3><p>真机触发时在电脑保留最多 100 张图片，每 15 秒最多一次。</p></div><Switch label="保存动态事件" value={s.auto} onChange={()=>action('config',{auto:!s.auto})}/></div><div className="setting"><div><h3>画面变化阈值</h3><p>变化像素占比达到此值时标记为动态。</p></div><select aria-label="画面变化阈值" value={s.sensitivity} onChange={e=>action('config',{sensitivity:+e.target.value})}>{[2,4,5,6,8,12,20].map(v=><option key={v} value={v}>{v}%</option>)}</select></div><div className="setting"><div><h3>视觉问答 · {s.model||'本地模式'}</h3><p>{s.model?`使用 ${s.provider}。每次发送单帧前都会询问。`:'当前仅分析亮度和移动。要启用图像问答，在电脑 local/.env 中配置视觉模型后重启。'}</p></div></div><button className="outline wide" onClick={()=>show('手机观看')}><Smartphone/>{s.sharing?'管理手机共享':'开启手机观看'}</button></>}
 {modal==='关于松果视界'&&<><p>PineSight 松果视界 · 控制台 {s.consoleVersion||'旧版'}</p><p>相机通过 SSH 连接电脑。CareMotion 的基础姿态识别在 CAM 上运行，时序辅助模型在电脑 CPU 上运行。演示视频来自 Mixkit，标注、摘要与事件均为演示样例。</p><button className="outline wide" onClick={settings}>平台设置</button></>}
 </Modal>}
 {item&&<Modal title={item.title} close={()=>select(undefined)}><img className="large" src={src(item)}/><p>{item.id<0?'演示事件':'真机事件'}　{new Date(item.ts*1000).toLocaleString('zh-CN')}</p><p>{item.detail}</p><div className="buttons"><a className="outline" download={`PineSight-${item.id}.jpg`} href={src(item)}><Download/>下载图片</a>{item.id>0&&<button className="danger" onClick={async()=>{if(confirm('删除此事件和图片？')&&await action(`events/${item.id}`,{},'事件已删除','DELETE'))select(undefined)}}><Trash2/>删除</button>}</div></Modal>}
 {msg&&<div role="status" className="toast">{msg}</div>}
 </>
}
createRoot(document.getElementById('root')!).render(<App/>)



