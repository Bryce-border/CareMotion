import './activity-log.css'
const kinds = ['standing','sitting','leaning','lying','unknown'] as const
const titles = ['站立','坐姿','倾斜','横卧','无法判断']
const labels:Record<string,string> = {MEAL:'进食或喝水',READ:'阅读',SCREEN:'使用手机或电脑',SEATED:'坐着',UPRIGHT:'站立',RECLINED:'躺卧',UNKNOWN:'无法判断'}
const states:Record<string,string> = {pending:'分析中',skipped:'上次跳过',error:'上次未完成',waiting:'等待取样',done:'已返回'}
type Row = Record<typeof kinds[number],number> & {at:number,index:number,sample?:{at:number,code:string,state:string}}
export type ActivityData = {rows:Row[],period:number,periodic:boolean,samples:number,sampleStatus:string,nextIn:number|null}
const time = (at:number)=>new Date(at*1000).toLocaleTimeString('zh-CN',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'})
const action = (r:Row)=>r.sample?(r.sample.state==='error'?'分析未完成':labels[r.sample.code]||'无法判断'):''
function save(rows:Row[]){
  const lines = [['时段开始(UTC)', ...titles.map(n=>n+'秒'),'单帧采样(UTC)','单帧参考'],...rows.map(r=>[
    new Date(r.at*1000).toISOString(),...kinds.map(k=>Number(r[k]).toFixed(1)),
    r.sample?new Date(r.sample.at*1000).toISOString():'',action(r)])]
  const link=document.createElement('a')
  link.href=URL.createObjectURL(new Blob(['\ufeff'+lines.map(row=>row.join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
  link.download=`CareMotion-${rows[0].at}.csv`;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)
}
export function ActivityLog({data:d,owner}:{data:ActivityData,owner:boolean}){
  if(!d.rows.length)return null
  return <section className="activityLog panel" aria-label="本次活动记录">
    <div className="activityTop"><h2>本次活动记录</h2>{owner&&<button className="outline" onClick={()=>save(d.rows)}>导出 CSV</button>}</div>
    <p>每 5 分钟汇总单人姿态；多人时段归入「无法判断」，不合并不同人的活动时长。最多显示最近 12 个完整时段和当前时段；停止后清空，导出文件除外。</p>
    <div className="activityMode">{d.periodic?`MiniCPM-V 定时单帧 · ${d.samples}/6 · ${states[d.sampleStatus]||'等待'} · ${d.nextIn==null?'已达上限':`下次检查 ${Math.ceil(d.nextIn/60)} 分钟内`}`:'定时云分析已关闭 · 仅统计本地姿态'}</div>
    <div className="activityList">{[...d.rows].reverse().map((r,i)=><div key={r.index} className="activityRow">
      <b>{time(r.at)}{i===0?' 起 · 进行中':' 起'}</b>
      <div className="activityTrack" aria-hidden>{kinds.map(k=><i className={k} key={k} style={{width:`${r[k]/d.period*100}%`}}/>)}</div>
      <div className="activityValues">{kinds.map((k,j)=>r[k]>0&&<span key={k}><i className={k}/>{titles[j]} {r[k].toFixed(1)} 秒</span>)}</div>
      {r.sample&&<small>单帧参考 · {time(r.sample.at)} · {action(r)}（不代表整个时段）</small>}
    </div>)}</div>
  </section>
}
